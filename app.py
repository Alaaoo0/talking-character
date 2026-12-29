import asyncio
import os
import re
import time
from pathlib import Path
from aiohttp import web, ClientSession
import edge_tts

PORT = int(os.getenv("PORT", "10000"))
AUDIO_FILE = Path("latest_audio.mp3")
CHAR_FILE = Path("character_media")
VIDEO_FILE = Path("latest_talk.mp4")
DEFAULT_VOICE = "ar-EG-SalmaNeural"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL").strip()

REPLICATE_API_TOKEN = os.getenv("REPLICATE_API_TOKEN", "").strip()
LIPSYNC_MODEL = os.getenv("LIPSYNC_MODEL", "sync/lipsync-2").strip()  # أو lucataco/live-portrait أو bytedance/omni-human

# لازم رابط Render العام عشان موديل الـ Lipsync يقدر يسحب الصورة والصوت
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

state = {
    "ts": 0,
    "audio_ts": 0,
    "video_ts": 0,
    "char_ts": 0,
    "char_type": "svg",
    "text": "",
    "voice": DEFAULT_VOICE,
    "status": "idle",
    "error": "",
}

SLANG_MAP = {
    "لايكات": "likes", "لايك": "like", "شير": "share", "فولو": "follow",
    "كومنت": "comment", "كومنتات": "comments", "تيك توك": "TikTok",
    "تيكتوك": "TikTok", "لايف": "live", "ريلز": "Reels", "اكسبلور": "explore",
    "سبسكرايب": "subscribe", "اونلاين": "online", "جيف": "GIF", "ميم": "meme",
    "ترند": "trend", "باسورد": "password", "بوكس": "box",
}

def normalize_text_for_tts(text: str) -> str:
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[^\w\s\u0600-\u06FF،.!?]", " ", text)
    for ar, en in SLANG_MAP.items():
        text = re.sub(rf"\b{re.escape(ar)}\b", en, text)
    return re.sub(r"\s+", " ", text).strip()

async def synthesize_tts(text: str, voice: str, out_path: Path):
    clean = normalize_text_for_tts(text)
    if not clean:
        raise ValueError("النص فاضي")

    if ELEVENLABS_API_KEY:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
        headers = {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}
        payload = {
            "text": clean,
            "model_id": "eleven_multilingual_v2",
            "voice_settings": {"stability": 0.35, "similarity_boost": 0.8, "style": 0.45},
        }
        async with ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"ElevenLabs {resp.status}: {await resp.text()}")
                out_path.write_bytes(await resp.read())
        return

    if OPENAI_API_KEY:
        url = "https://api.openai.com/v1/audio/speech"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4o-mini-tts",
            "voice": "nova",
            "input": clean,
            "instructions": "Speak like a lively, casual Arab TikTok streamer. Natural fast warm tone.",
            "response_format": "mp3",
        }
        async with ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"OpenAI TTS {resp.status}: {await resp.text()}")
                out_path.write_bytes(await resp.read())
        return

    communicate = edge_tts.Communicate(clean, voice, rate="+10%", pitch="+3Hz")
    await communicate.save(str(out_path))

async def run_replicate_lipsync(image_url: str, audio_url: str, out_video: Path):
    if not REPLICATE_API_TOKEN:
        return False

    headers = {
        "Authorization": f"Bearer {REPLICATE_API_TOKEN}",
        "Content-Type": "application/json",
        "Prefer": "wait=60",
    }

    # يدعم الموديلات اللي بتاخد صورة + صوت (LivePortrait / Sync / OmniHuman)
    payload = {
        "input": {
            "image": image_url,
            "image_url": image_url,
            "source_image": image_url,
            "audio": audio_url,
            "audio_url": audio_url,
            "mp3": audio_url,
        }
    }

    url = f"https://api.replicate.com/v1/models/{LIPSYNC_MODEL}/predictions"
    async with ClientSession() as session:
        async with session.post(url, json=payload, headers=headers) as resp:
            data = await resp.json()
            if resp.status >= 400:
                raise RuntimeError(f"Replicate error {resp.status}: {data}")

            pred = data
            poll_url = pred.get("urls", {}).get("get")
            if poll_url and pred.get("status") not in ("succeeded", "failed", "canceled"):
                while True:
                    await asyncio.sleep(3)
                    async with session.get(poll_url, headers={"Authorization": f"Bearer {REPLICATE_API_TOKEN}"}) as pr:
                        pred = await pr.json()
                    if pred.get("status") in ("succeeded", "failed", "canceled"):
                        break

            if pred.get("status") != "succeeded":
                raise RuntimeError(f"Lipsync failed: {pred.get('error') or pred.get('status')}")

            output = pred.get("output")
            video_url = None
            if isinstance(output, str):
                video_url = output
            elif isinstance(output, list) and output:
                video_url = output[0]
            elif isinstance(output, dict):
                video_url = output.get("video") or output.get("url")

            if not video_url:
                raise RuntimeError(f"No video in output: {output}")

            async with session.get(video_url) as vr:
                if vr.status != 200:
                    raise RuntimeError("Failed downloading result video")
                out_video.write_bytes(await vr.read())
            return True

async def process_speak(text: str, voice: str):
    state["status"] = "tts"
    state["error"] = ""

    tmp_audio = Path(f"tmp_audio_{int(time.time()*1000)}.mp3")
    await synthesize_tts(text, voice, tmp_audio)
    tmp_audio.replace(AUDIO_FILE)

    state["audio_ts"] = int(time.time() * 1000)
    state["text"] = text
    state["voice"] = voice

    if REPLICATE_API_TOKEN and CHAR_FILE.exists() and PUBLIC_BASE_URL:
        state["status"] = "lipsync"
        image_url = f"{PUBLIC_BASE_URL}/character?ts={state['char_ts']}"
        audio_url = f"{PUBLIC_BASE_URL}/audio?ts={state['audio_ts']}"
        try:
            await run_replicate_lipsync(image_url, audio_url, VIDEO_FILE)
            state["video_ts"] = int(time.time() * 1000)
            state["status"] = "ready_video"
        except Exception as e:
            state["error"] = str(e)
            state["status"] = "fallback_audio"
            print(f"⚠️ Lipsync فشل: {e}", flush=True)
    else:
        state["status"] = "ready_audio"

    state["ts"] = int(time.time() * 1000)

HTML_DISPLAY = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>الشخصية الحقيقية</title>
<style>
  body {
    margin: 0; height: 100vh; overflow: hidden;
    background: #07060a; color: #fff; font-family: system-ui, sans-serif;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
  }
  #gate {
    position: fixed; inset: 0; background: rgba(5,5,10,0.96);
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    z-index: 50; gap: 16px; text-align: center; padding: 20px;
  }
  #gate button {
    padding: 18px 36px; font-size: 22px; font-weight: bold;
    background: #e11d48; color: #fff; border: none; border-radius: 16px;
    cursor: pointer; box-shadow: 0 0 30px #e11d4888;
  }
  #stage {
    position: relative; width: 420px; max-width: 92vw; aspect-ratio: 9/16;
    border-radius: 24px; overflow: hidden; border: 3px solid #ec4899;
    box-shadow: 0 0 60px #ec489966; background: #150e20;
  }
  #talkVideo, #customImg {
    width: 100%; height: 100%; object-fit: cover; display: none;
  }
  #subtitle {
    margin-top: 18px; font-size: 24px; font-weight: bold;
    color: #f9a8d4; text-align: center; max-width: 85vw;
    min-height: 36px;
  }
</style>
</head>
<body>
<div id="gate">
  <h2>اضغط لتشغيل الشخصية الحقيقية يا boss man</h2>
  <button id="startBtn">🚀 تشغيل</button>
</div>

<div id="stage">
  <video id="talkVideo" playsinline autoplay></video>
  <img id="customImg" alt="character" />
</div>
<div id="subtitle">جاهزة...</div>
<audio id="player"></audio>

<script>
let currentCharTs = 0, currentVideoTs = 0, currentAudioTs = 0;
const video = document.getElementById('talkVideo');
const img = document.getElementById('customImg');
const player = document.getElementById('player');
const subtitle = document.getElementById('subtitle');

function startShow() {
  document.getElementById('gate').style.display = 'none';
  poll();
}

function showCharacter(ts) {
  img.src = '/character?ts=' + ts;
  img.style.display = 'block';
  video.style.display = 'none';
}

async function poll() {
  try {
    const res = await fetch('/status?t=' + Date.now());
    const d = await res.json();

    if (d.char_ts && d.char_ts !== currentCharTs) {
      currentCharTs = d.char_ts;
      showCharacter(d.char_ts);
    }

    if (d.video_ts && d.video_ts !== currentVideoTs) {
      currentVideoTs = d.video_ts;
      img.style.display = 'none';
      video.style.display = 'block';
      video.src = '/video?ts=' + d.video_ts;
      video.play().catch(()=>{});
      subtitle.textContent = d.text;
    } else if (d.audio_ts && d.audio_ts !== currentAudioTs && !d.video_ts) {
      currentAudioTs = d.audio_ts;
      subtitle.textContent = d.text;
      player.src = '/audio?ts=' + d.audio_ts;
      player.play().catch(()=>{});
    }
  } catch(e) {}
  setTimeout(poll, 800);
}

document.getElementById('startBtn').addEventListener('click', startShow);
window.startShow = startShow;
</script>
</body>
</html>"""

HTML_REMOTE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ريموت boss man</title>
<style>
  body { margin: 0; padding: 24px; background: #0f0b17; color: #fff; font-family: system-ui, sans-serif; text-align: center; }
  h1 { font-size: 24px; color: #f472b6; }
  textarea { width: 92%; height: 100px; border-radius: 14px; padding: 14px; font-size: 20px; border: 2px solid #ec4899; background: #1a1226; color: #fff; }
  select { width: 92%; padding: 12px; margin-top: 10px; border-radius: 12px; font-size: 16px; background: #1a1226; color: #fff; border: 1px solid #444; }
  button { width: 92%; padding: 16px; margin-top: 12px; font-size: 20px; font-weight: bold; border: none; border-radius: 14px; background: #e11d48; color: #fff; cursor: pointer; }
  .box { margin-top: 20px; padding: 14px; border: 1px dashed #ec4899; border-radius: 14px; }
  input[type=file] { margin-top: 10px; color: #fff; }
</style>
</head>
<body>
  <h1>🎮 ريموت boss man</h1>
  <div class="box">
    <div>📸 ارفع صورة الشخصية الحقيقية</div>
    <input type="file" id="file" accept="image/*" onchange="uploadChar()" />
  </div>

  <textarea id="txt" placeholder="اكتب الكلام..."></textarea>
  <select id="voice">
    <option value="ar-LB-LaylaNeural">لبناني بنت (Layla)</option>
    <option value="ar-EG-SalmaNeural">مصري بنت (Salma)</option>
    <option value="ar-SY-AmanyNeural">سوري بنت (Amany)</option>
    <option value="ar-SA-ZariyahNeural">سعودي بنت (Zariyah)</option>
    <option value="ar-IQ-RanaNeural">عراقي بنت (Rana)</option>
  </select>
  <button onclick="speak()">🔊 خليها تحكي</button>

<script>
async function speak() {
  const text = document.getElementById('txt').value.trim();
  if (!text) return;
  const voice = document.getElementById('voice').value;
  await fetch('/api/speak', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({ text, voice })
  });
}
async function uploadChar() {
  const f = document.getElementById('file').files[0];
  if (!f) return;
  const fd = new FormData();
  fd.append('file', f);
  await fetch('/api/upload', { method: 'POST', body: fd });
}
</script>
</body>
</html>"""

async def handle_display(request):
    return web.Response(text=HTML_DISPLAY, content_type="text/html")

async def handle_remote(request):
    return web.Response(text=HTML_REMOTE, content_type="text/html")

async def handle_status(request):
    return web.json_response(state)

async def handle_audio(request):
    if not AUDIO_FILE.exists():
        return web.Response(status=404, text="No audio")
    return web.FileResponse(AUDIO_FILE)

async def handle_video(request):
    if not VIDEO_FILE.exists():
        return web.Response(status=404, text="No video")
    return web.FileResponse(VIDEO_FILE, headers={"Content-Type": "video/mp4"})

async def handle_character(request):
    if not CHAR_FILE.exists():
        return web.Response(status=404, text="No character")
    ctype = "image/jpeg"
    return web.FileResponse(CHAR_FILE, headers={"Content-Type": ctype})

async def handle_speak(request):
    data = await request.json()
    text = (data.get("text") or "").strip()
    voice = data.get("voice") or DEFAULT_VOICE
    if not text:
        return web.json_response({"ok": False, "error": "empty"}, status=400)

    asyncio.create_task(process_speak(text, voice))
    return web.json_response({"ok": True})

async def handle_upload(request):
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        return web.json_response({"ok": False, "error": "no file"}, status=400)
    filename = (field.filename or "").lower()
    data = await field.read(decode=False)
    if not filename.endswith((".png", ".jpg", ".jpeg", ".webp")):
        return web.json_response({"ok": False, "error": "image only"}, status=400)
    CHAR_FILE.write_bytes(data)
    state["char_type"] = "image"
    state["char_ts"] = int(time.time() * 1000)
    return web.json_response({"ok": True, "char_ts": state["char_ts"]})

async def main():
    app = web.Application(client_max_size=50 * 1024 * 1024)
    app.router.add_get("/", handle_display)
    app.router.add_get("/remote", handle_remote)
    app.router.add_get("/status", handle_status)
    app.router.add_get("/audio", handle_audio)
    app.router.add_get("/video", handle_video)
    app.router.add_get("/character", handle_character)
    app.router.add_post("/api/speak", handle_speak)
    app.router.add_post("/api/upload", handle_upload)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"🔥 Real talking character live on {PORT}", flush=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())

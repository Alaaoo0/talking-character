import asyncio
import os
import re
import shutil
import time
from pathlib import Path
from aiohttp import web
import edge_tts
from gradio_client import Client, handle_file

PORT = int(os.getenv("PORT", "10000"))
AUDIO_FILE = Path("latest_audio.mp3")
CHAR_FILE = Path("character_media")
VIDEO_FILE = Path("latest_talk.mp4")
DEFAULT_VOICE = "ar-EG-SalmaNeural"

HF_SPACE_ID = os.getenv("HF_SPACE_ID", "vinthony/SadTalker").strip()
HF_TOKEN = os.getenv("HF_TOKEN", "").strip()
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL").strip()

state = {
    "ts": 0,
    "audio_ts": 0,
    "video_ts": 0,
    "char_ts": 0,
    "char_type": "image",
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
        from aiohttp import ClientSession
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
        from aiohttp import ClientSession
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

def call_hf_sadtalker(image_path: Path, audio_path: Path, out_video: Path):
    kwargs = {}
    if HF_TOKEN:
        kwargs["token"] = HF_TOKEN
    client = Client(HF_SPACE_ID, **kwargs)

    # نحاول نقرأ أسماء البارامترات من الـ API عشان نشتغل مع أي نسخة من الـ Space
    try:
        api_info = client.view_api(return_format="dict")
        endpoints = api_info.get("named_endpoints", {})
        if not endpoints:
            endpoints = api_info.get("unnamed_endpoints", {})
        ep = next(iter(endpoints.values()))
        params = ep.get("parameters", [])
        call_kwargs = {}
        for p in params:
            name = (p.get("parameter_name") or p.get("name") or "").lower()
            if any(k in name for k in ("source", "image", "photo", "img")):
                call_kwargs[p.get("parameter_name") or p.get("name")] = handle_file(str(image_path))
            elif any(k in name for k in ("audio", "driven", "wav", "voice")):
                call_kwargs[p.get("parameter_name") or p.get("name")] = handle_file(str(audio_path))
            elif "preprocess" in name:
                call_kwargs[p.get("parameter_name") or p.get("name")] = "full"
            elif "still" in name:
                call_kwargs[p.get("parameter_name") or p.get("name")] = False
            elif "enhancer" in name:
                call_kwargs[p.get("parameter_name") or p.get("name")] = "gfpgan"
        result = client.predict(**call_kwargs)
    except Exception:
        # fallback مباشر لأشهر تواقيع SadTalker
        result = client.predict(
            handle_file(str(image_path)),
            handle_file(str(audio_path)),
            "full",
            False,
            "gfpgan",
            api_name="/test",
        )

    video_src = None
    if isinstance(result, str):
        video_src = result
    elif isinstance(result, (list, tuple)):
        for item in result:
            if isinstance(item, str) and item.lower().endswith((".mp4", ".webm", ".mov")):
                video_src = item
                break
        if not video_src:
            video_src = result[0]
    elif isinstance(result, dict):
        video_src = result.get("video") or result.get("path") or result.get("name")

    if not video_src or not Path(video_src).exists():
        raise RuntimeError(f"ما رجع فيديو صالح من الـ Space: {result}")

    shutil.copyfile(video_src, out_video)
    return out_video

async def process_speak(text: str, voice: str):
    state["status"] = "tts"
    state["error"] = ""

    tmp_audio = Path(f"tmp_audio_{int(time.time()*1000)}.mp3")
    await synthesize_tts(text, voice, tmp_audio)
    tmp_audio.replace(AUDIO_FILE)

    state["audio_ts"] = int(time.time() * 1000)
    state["text"] = text
    state["voice"] = voice

    if not CHAR_FILE.exists():
        state["status"] = "no_character"
        state["error"] = "ارفع صورة الشخصية أولاً من الريموت"
        state["ts"] = int(time.time() * 1000)
        return

    state["status"] = "lipsync"
    try:
        await asyncio.to_thread(call_hf_sadtalker, CHAR_FILE, AUDIO_FILE, VIDEO_FILE)
        state["video_ts"] = int(time.time() * 1000)
        state["status"] = "ready_video"
    except Exception as e:
        state["error"] = str(e)
        state["status"] = "error"
        print(f"❌ SadTalker HF error: {e}", flush=True)

    state["ts"] = int(time.time() * 1000)

HTML_DISPLAY = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>الشخصية الحقيقية</title>
<style>
  body { margin:0; height:100vh; overflow:hidden; background:#07060a; color:#fff; font-family:system-ui,sans-serif; display:flex; flex-direction:column; align-items:center; justify-content:center; }
  #gate { position:fixed; inset:0; background:rgba(5,5,10,.96); display:flex; flex-direction:column; align-items:center; justify-content:center; z-index:50; gap:16px; text-align:center; padding:20px; }
  #gate button { padding:18px 36px; font-size:22px; font-weight:bold; background:#e11d48; color:#fff; border:none; border-radius:16px; cursor:pointer; box-shadow:0 0 30px #e11d4888; }
  #stage { position:relative; width:420px; max-width:92vw; aspect-ratio:9/16; border-radius:24px; overflow:hidden; border:3px solid #ec4899; box-shadow:0 0 60px #ec489966; background:#150e20; }
  #talkVideo, #customImg { width:100%; height:100%; object-fit:cover; display:none; }
  #status { margin-top:10px; font-size:14px; color:#f472b6; }
  #subtitle { margin-top:14px; font-size:24px; font-weight:bold; color:#f9a8d4; text-align:center; max-width:85vw; min-height:36px; }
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
<div id="status">جاهزة...</div>
<div id="subtitle"></div>

<script>
let currentCharTs = 0, currentVideoTs = 0;
const video = document.getElementById('talkVideo');
const img = document.getElementById('customImg');
const subtitle = document.getElementById('subtitle');
const statusEl = document.getElementById('status');

function startShow() {
  document.getElementById('gate').style.display = 'none';
  poll();
}

async function poll() {
  try {
    const res = await fetch('/status?t=' + Date.now());
    const d = await res.json();

    if (d.char_ts && d.char_ts !== currentCharTs) {
      currentCharTs = d.char_ts;
      img.src = '/character?ts=' + d.char_ts;
      img.style.display = 'block';
      video.style.display = 'none';
    }

    statusEl.textContent = d.status === 'lipsync' ? '🎬 عم يولّد الفيديو...' :
                           d.status === 'tts' ? '🔊 عم يجهز الصوت...' :
                           d.error ? ('⚠️ ' + d.error) : 'جاهزة';

    if (d.video_ts && d.video_ts !== currentVideoTs) {
      currentVideoTs = d.video_ts;
      img.style.display = 'none';
      video.style.display = 'block';
      video.src = '/video?ts=' + d.video_ts;
      video.play().catch(()=>{});
      subtitle.textContent = d.text;
    }
  } catch(e) {}
  setTimeout(poll, 1000);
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
  body { margin:0; padding:24px; background:#0f0b17; color:#fff; font-family:system-ui,sans-serif; text-align:center; }
  h1 { font-size:24px; color:#f472b6; }
  textarea { width:92%; height:100px; border-radius:14px; padding:14px; font-size:20px; border:2px solid #ec4899; background:#1a1226; color:#fff; }
  select { width:92%; padding:12px; margin-top:10px; border-radius:12px; font-size:16px; background:#1a1226; color:#fff; border:1px solid #444; }
  button { width:92%; padding:16px; margin-top:12px; font-size:20px; font-weight:bold; border:none; border-radius:14px; background:#e11d48; color:#fff; cursor:pointer; }
  .box { margin-top:20px; padding:14px; border:1px dashed #ec4899; border-radius:14px; }
  input[type=file] { margin-top:10px; color:#fff; }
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
    return web.FileResponse(CHAR_FILE, headers={"Content-Type": "image/jpeg"})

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
    print(f"🔥 HF SadTalker bridge live on {PORT}", flush=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())

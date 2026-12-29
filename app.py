import asyncio
import os
import re
import time
from pathlib import Path
from aiohttp import web, ClientSession
import edge_tts

PORT = int(os.getenv("PORT", "10000"))
AUDIO_FILE = Path("latest.mp3")
CHAR_FILE = Path("character_media")
DEFAULT_VOICE = "ar-EG-SalmaNeural"

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "").strip()
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "EXAVITQu4vr4xnSDxMaL").strip()

state = {
    "ts": 0,
    "text": "",
    "voice": DEFAULT_VOICE,
    "char_type": "svg",
    "char_ts": 0,
}

# قاموس نطق الكلمات الأجنبية والترندات عشان ما تنطق غلط
SLANG_MAP = {
    "لايكات": "likes",
    "لايك": "like",
    "شير": "share",
    "فولو": "follow",
    "كومنت": "comment",
    "كومنتات": "comments",
    "تيك توك": "TikTok",
    "تيكتوك": "TikTok",
    "لايف": "live",
    "ريلز": "Reels",
    "اكسبلور": "explore",
    "سبسكرايب": "subscribe",
    "اونلاين": "online",
    "جيف": "GIF",
    "ميم": "meme",
    "ترند": "trend",
    "باسورد": "password",
    "بوكس": "box",
}

def normalize_text_for_tts(text: str) -> str:
    # شيل الإيموجي والرموز الغريبة اللي بتخرب النطق
    text = re.sub(r"[\U00010000-\U0010ffff]", "", text)
    text = re.sub(r"[^\w\s\u0600-\u06FF،.!?]", " ", text)
    for ar, en in SLANG_MAP.items():
        text = re.sub(rf"\b{re.escape(ar)}\b", en, text)
    text = re.sub(r"\s+", " ", text).strip()
    return text

async def synthesize_tts(text: str, voice: str, out_path: Path):
    clean = normalize_text_for_tts(text)
    if not clean:
        raise ValueError("النص فاضي بعد التنظيف")

    # 1) ElevenLabs إذا موجود مفتاح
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
                    raise RuntimeError(f"ElevenLabs error {resp.status}: {await resp.text()}")
                out_path.write_bytes(await resp.read())
        return

    # 2) OpenAI TTS إذا موجود مفتاح (بشري جداً)
    if OPENAI_API_KEY:
        url = "https://api.openai.com/v1/audio/speech"
        headers = {"Authorization": f"Bearer {OPENAI_API_KEY}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-4o-mini-tts",
            "voice": "nova",
            "input": clean,
            "instructions": (
                "Speak like a lively, casual Arab TikTok live streamer. "
                "Natural fast pace, warm energetic tone, natural Arabic pronunciation, "
                "and pronounce English words like like, share, follow correctly."
            ),
            "response_format": "mp3",
        }
        async with ClientSession() as session:
            async with session.post(url, json=payload, headers=headers) as resp:
                if resp.status != 200:
                    raise RuntimeError(f"OpenAI TTS error {resp.status}: {await resp.text()}")
                out_path.write_bytes(await resp.read())
        return

    # 3) الافتراضي المجاني: Edge TTS مع ضبط النبرة والسرعة
    communicate = edge_tts.Communicate(
        clean,
        voice,
        rate="+10%",
        pitch="+3Hz",
    )
    await communicate.save(str(out_path))

HTML_DISPLAY = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>الشخصية المتحركة</title>
<style>
  * { box-sizing: border-box; }
  body {
    margin: 0; height: 100vh; overflow: hidden;
    background: radial-gradient(circle at center, #1b102b 0%, #07060a 100%);
    color: #fff; font-family: system-ui, sans-serif;
    display: flex; flex-direction: column; align-items: center; justify-content: center;
  }
  #gate {
    position: fixed; inset: 0; background: rgba(5,5,10,0.95);
    display: flex; flex-direction: column; align-items: center; justify-content: center;
    z-index: 50; gap: 16px; text-align: center; padding: 20px;
  }
  #gate button {
    padding: 18px 36px; font-size: 22px; font-weight: bold;
    background: #e11d48; color: #fff; border: none; border-radius: 16px;
    cursor: pointer; box-shadow: 0 0 30px #e11d4888;
  }
  #stage {
    position: relative; width: 360px; height: 360px;
    display: flex; align-items: center; justify-content: center;
  }
  #glow {
    position: absolute; inset: -30px; border-radius: 50%;
    background: radial-gradient(circle, #ec489955 0%, transparent 70%);
    transform: scale(0.8); transition: transform 0.08s;
    z-index: 0;
  }
  #avatarWrap {
    position: relative; z-index: 1;
    width: 320px; height: 320px; border-radius: 50%;
    overflow: hidden; border: 4px solid #ec4899;
    box-shadow: 0 0 50px #ec489966; background: #150e20;
    display: flex; align-items: center; justify-content: center;
    transition: transform 0.08s;
  }
  #avatarWrap img, #avatarWrap video {
    width: 100%; height: 100%; object-fit: cover; display: none;
  }
  #svgChar { width: 100%; height: 100%; display: block; }
  #mouth { transition: ry 0.05s, transform 0.05s; transform-origin: 160px 175px; }
  #subtitle {
    margin-top: 24px; font-size: 28px; font-weight: bold;
    color: #f9a8d4; text-align: center; max-width: 85vw;
    min-height: 40px; text-shadow: 0 0 15px #ec4899;
  }
</style>
</head>
<body>

<div id="gate">
  <h2>اضغط لتفعيل الصوت والشخصية يا boss man</h2>
  <button onclick="startShow()">🚀 تشغيل العرض</button>
</div>

<div id="glow"></div>
<div id="stage">
  <div id="avatarWrap">
    <img id="customImg" alt="character" />
    <video id="customVid" autoplay loop muted playsinline></video>
    <svg id="svgChar" viewBox="0 0 320 320">
      <defs>
        <radialGradient id="bg" cx="50%" cy="50%" r="50%">
          <stop offset="0%" stop-color="#3b0764"/>
          <stop offset="100%" stop-color="#0f071a"/>
        </radialGradient>
      </defs>
      <circle cx="160" cy="160" r="160" fill="url(#bg)"/>
      <path d="M60 320 Q160 230 260 320" fill="#ec4899"/>
      <rect x="145" y="195" width="30" height="40" rx="12" fill="#fbcfe8"/>
      <g id="headGroup">
        <ellipse cx="160" cy="135" rx="76" ry="86" fill="#fce7f3"/>
        <path d="M82 125 Q85 30 160 35 Q235 30 238 125 Q220 65 160 62 Q100 65 82 125Z" fill="#4c1d95"/>
        <ellipse cx="130" cy="132" rx="13" ry="16" fill="#1e1b4b"/>
        <circle cx="134" cy="127" r="4.5" fill="#fff"/>
        <ellipse cx="190" cy="132" rx="13" ry="16" fill="#1e1b4b"/>
        <circle cx="194" cy="127" r="4.5" fill="#fff"/>
        <circle cx="108" cy="158" r="12" fill="#f472b6" opacity="0.45"/>
        <circle cx="212" cy="158" r="12" fill="#f472b6" opacity="0.45"/>
        <ellipse id="mouth" cx="160" cy="175" rx="18" ry="6" fill="#be123c"/>
      </g>
    </svg>
  </div>
</div>

<div id="subtitle">جاهزة تسمع كلامك...</div>
<audio id="player"></audio>

<script>
let audioCtx, analyser, dataArray, currentTs = 0, currentCharTs = 0, speaking = false;
const player = document.getElementById('player');
const mouth = document.getElementById('mouth');
const head = document.getElementById('headGroup');
const wrap = document.getElementById('avatarWrap');
const glow = document.getElementById('glow');
const subtitle = document.getElementById('subtitle');
const customImg = document.getElementById('customImg');
const customVid = document.getElementById('customVid');
const svgChar = document.getElementById('svgChar');

function startShow() {
  document.getElementById('gate').style.display = 'none';
  if (!audioCtx) {
    audioCtx = new (window.AudioContext || window.webkitAudioContext)();
    const src = audioCtx.createMediaElementSource(player);
    analyser = audioCtx.createAnalyser();
    analyser.fftSize = 256;
    src.connect(analyser);
    analyser.connect(audioCtx.destination);
    dataArray = new Uint8Array(analyser.frequencyBinCount);
  }
  audioCtx.resume();
  poll();
  requestAnimationFrame(animate);
}

function applyCharacter(d) {
  if (d.char_type === 'video' && d.char_ts) {
    svgChar.style.display = 'none';
    customImg.style.display = 'none';
    customVid.style.display = 'block';
    customVid.src = '/character?ts=' + d.char_ts;
  } else if (d.char_type === 'image' && d.char_ts) {
    svgChar.style.display = 'none';
    customVid.style.display = 'none';
    customImg.style.display = 'block';
    customImg.src = '/character?ts=' + d.char_ts;
  } else {
    customImg.style.display = 'none';
    customVid.style.display = 'none';
    svgChar.style.display = 'block';
  }
}

function animate() {
  if (speaking && analyser) {
    analyser.getByteTimeDomainData(dataArray);
    let sum = 0;
    for (let i = 0; i < dataArray.length; i++) {
      const v = (dataArray[i] - 128) / 128;
      sum += v * v;
    }
    const rms = Math.sqrt(sum / dataArray.length);
    const level = Math.min(1, rms * 5);
    mouth.setAttribute('ry', 5 + level * 28);
    mouth.setAttribute('rx', 16 + level * 10);
    head.style.transform = `translateY(${-level * 8}px) rotate(${(level-0.3)*6}deg)`;
    wrap.style.transform = `scale(${1 + level * 0.07})`;
    glow.style.transform = `scale(${0.85 + level * 0.5})`;
  } else {
    mouth.setAttribute('ry', 6);
    mouth.setAttribute('rx', 18);
    head.style.transform = 'translateY(0) rotate(0deg)';
    wrap.style.transform = 'scale(1)';
    glow.style.transform = 'scale(0.8)';
  }
  requestAnimationFrame(animate);
}

async function poll() {
  try {
    const res = await fetch('/status?t=' + Date.now());
    const d = await res.json();
    if (d.char_ts !== currentCharTs) {
      currentCharTs = d.char_ts;
      applyCharacter(d);
    }
    if (d.ts > currentTs && d.ts > 0) {
      currentTs = d.ts;
      subtitle.textContent = d.text;
      player.src = '/audio?ts=' + d.ts;
      player.onplay = () => { speaking = true; };
      player.onended = () => { speaking = false; };
      player.play().catch(()=>{});
    }
  } catch(e) {}
  setTimeout(poll, 500);
}
</script>
</body>
</html>"""

HTML_REMOTE = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ريموت الشخصية</title>
<style>
  body { margin: 0; padding: 24px; background: #0f0b17; color: #fff; font-family: system-ui, sans-serif; text-align: center; }
  h1 { font-size: 24px; color: #f472b6; }
  textarea { width: 92%; height: 100px; border-radius: 14px; padding: 14px; font-size: 20px; border: 2px solid #ec4899; background: #1a1226; color: #fff; }
  select { width: 92%; padding: 12px; margin-top: 10px; border-radius: 12px; font-size: 16px; background: #1a1226; color: #fff; border: 1px solid #444; }
  button { width: 92%; padding: 16px; margin-top: 12px; font-size: 20px; font-weight: bold; border: none; border-radius: 14px; background: #e11d48; color: #fff; cursor: pointer; }
  .box { margin-top: 20px; padding: 14px; border: 1px dashed #ec4899; border-radius: 14px; }
  input[type=file] { margin-top: 10px; color: #fff; }
  .quick { display: flex; flex-wrap: wrap; gap: 8px; justify-content: center; margin-top: 14px; }
  .quick button { width: auto; padding: 10px 16px; font-size: 16px; background: #312e81; margin: 0; }
</style>
</head>
<body>
  <h1>🎮 ريموت boss man</h1>
  <textarea id="txt" placeholder="اكتب أي شي بدك الشخصية تحكيه..."></textarea>
  <select id="voice">
    <option value="ar-EG-SalmaNeural">مصري بنت (Salma) — طبيعي</option>
    <option value="ar-LB-LaylaNeural">لبناني بنت (Layla)</option>
    <option value="ar-SY-AmanyNeural">سوري بنت (Amany)</option>
    <option value="ar-SA-ZariyahNeural">سعودي بنت (Zariyah)</option>
    <option value="ar-IQ-RanaNeural">عراقي بنت (Rana)</option>
    <option value="ar-LB-RamiNeural">لبناني شب (Rami)</option>
  </select>
  <button onclick="speak()">🔊 خليها تحكي</button>

  <div class="quick">
    <button onclick="quick('مرحبا كيفك')">مرحبا</button>
    <button onclick="quick('اعمل لايك وشير وفولو يا شباب')">لايك وشير</button>
    <button onclick="quick('أنا جاهز للبث')">جاهز للبث</button>
    <button onclick="quick('اكتبوا كومنتات حلوة')">كومنتات</button>
  </div>

  <div class="box">
    <div>📸 غيّر الشخصية من جهازك (صورة أو فيديو mp4)</div>
    <input type="file" id="file" accept="image/*,video/mp4,video/webm" onchange="uploadChar()" />
    <button style="background:#059669;" onclick="resetSvg()">↩️ رجّع الشخصية الافتراضية</button>
  </div>

<script>
function quick(t) { document.getElementById('txt').value = t; speak(); }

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

async function resetSvg() {
  await fetch('/api/reset-char', { method: 'POST' });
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

async def handle_character(request):
    if not CHAR_FILE.exists():
        return web.Response(status=404, text="No character")
    ctype = "video/mp4" if state["char_type"] == "video" else "image/jpeg"
    return web.FileResponse(CHAR_FILE, headers={"Content-Type": ctype})

async def handle_speak(request):
    data = await request.json()
    text = (data.get("text") or "").strip()
    voice = data.get("voice") or DEFAULT_VOICE
    if not text:
        return web.json_response({"ok": False, "error": "empty text"}, status=400)

    tmp = Path(f"tmp_{int(time.time()*1000)}.mp3")
    await synthesize_tts(text, voice, tmp)
    tmp.replace(AUDIO_FILE)

    state["ts"] = int(time.time() * 1000)
    state["text"] = text
    state["voice"] = voice
    return web.json_response({"ok": True, "ts": state["ts"]})

async def handle_upload(request):
    reader = await request.multipart()
    field = await reader.next()
    if field is None or field.name != "file":
        return web.json_response({"ok": False, "error": "no file"}, status=400)

    filename = (field.filename or "").lower()
    data = await field.read(decode=False)

    if filename.endswith((".mp4", ".webm")):
        state["char_type"] = "video"
    elif filename.endswith((".png", ".jpg", ".jpeg", ".webp", ".gif")):
        state["char_type"] = "image"
    else:
        return web.json_response({"ok": False, "error": "unsupported type"}, status=400)

    CHAR_FILE.write_bytes(data)
    state["char_ts"] = int(time.time() * 1000)
    return web.json_response({"ok": True, "type": state["char_type"], "ts": state["char_ts"]})

async def handle_reset_char(request):
    state["char_type"] = "svg"
    state["char_ts"] = int(time.time() * 1000)
    if CHAR_FILE.exists():
        CHAR_FILE.unlink()
    return web.json_response({"ok": True})

async def main():
    app = web.Application(client_max_size=50 * 1024 * 1024)
    app.router.add_get("/", handle_display)
    app.router.add_get("/remote", handle_remote)
    app.router.add_get("/status", handle_status)
    app.router.add_get("/audio", handle_audio)
    app.router.add_get("/character", handle_character)
    app.router.add_post("/api/speak", handle_speak)
    app.router.add_post("/api/upload", handle_upload)
    app.router.add_post("/api/reset-char", handle_reset_char)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()
    print(f"🔥 Character server live on port {PORT}", flush=True)
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())

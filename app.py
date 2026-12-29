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
        raise ValueError("النص فاضي بعد التنظيف")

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

    communicate = edge_tts.Communicate(clean, voice, rate="+10%", pitch="+3Hz")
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
  #customCanvas, #customVid {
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
    <canvas id="customCanvas" width="480" height="480"></canvas>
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

<script type="module">
import { FaceLandmarker, FilesetResolver } from "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14";

const W = 480, H = 480;
let audioCtx, analyser, dataArray, currentTs = 0, currentCharTs = 0, speaking = false;
let faceLandmarker = null;
let visionReady = false;

const player = document.getElementById('player');
const mouthSvg = document.getElementById('mouth');
const head = document.getElementById('headGroup');
const wrap = document.getElementById('avatarWrap');
const glow = document.getElementById('glow');
const subtitle = document.getElementById('subtitle');
const customCanvas = document.getElementById('customCanvas');
const customVid = document.getElementById('customVid');
const svgChar = document.getElementById('svgChar');
const ctx = customCanvas.getContext('2d');

// أوف سكرين للصورة الأصلية بعد الرسم بـ cover
const baseCanvas = document.createElement('canvas');
baseCanvas.width = W;
baseCanvas.height = H;
const bctx = baseCanvas.getContext('2d');

let charImage = null;
let faceData = null;
let fallbackMode = false;
let skinColor = "#f0c8a8";
let blinkTimer = 0;
let nextBlinkAt = 2500;
let blinkValue = 0;

async function initVision() {
  if (visionReady) return;
  try {
    const vision = await FilesetResolver.forVisionTasks(
      "https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.14/wasm"
    );
    faceLandmarker = await FaceLandmarker.createFromOptions(vision, {
      baseOptions: {
        modelAssetPath: "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
        delegate: "GPU"
      },
      runningMode: "IMAGE",
      numFaces: 1
    });
    visionReady = true;
    console.log("✅ FaceLandmarker ready");
  } catch (e) {
    console.warn("⚠️ FaceLandmarker فشل، هنستخدم fallback:", e);
  }
}

function mapPoint(lmPt) {
  if (!charImage) return { x: W / 2, y: H / 2 };
  const iw = charImage.naturalWidth, ih = charImage.naturalHeight;
  const scale = Math.max(W / iw, H / ih);
  const dw = iw * scale, dh = ih * scale;
  const ox = (W - dw) / 2, oy = (H - dh) / 2;
  return { x: ox + lmPt.x * dw, y: oy + lmPt.y * dh };
}

function dist(a, b) {
  return Math.hypot(a.x - b.x, a.y - b.y);
}

function prepareImage(url) {
  const img = new Image();
  img.crossOrigin = "anonymous";
  img.onload = async () => {
    charImage = img;
    bctx.clearRect(0, 0, W, H);
    const iw = img.naturalWidth, ih = img.naturalHeight;
    const scale = Math.max(W / iw, H / ih);
    const dw = iw * scale, dh = ih * scale;
    const ox = (W - dw) / 2, oy = (H - dh) / 2;
    bctx.drawImage(img, ox, oy, dw, dh);

    // عيّنة لون البشرة من الخد الأيسر تقريباً
    try {
      const sample = bctx.getImageData(W * 0.35, H * 0.55, 1, 1).data;
      skinColor = `rgb(${sample[0]},${sample[1]},${sample[2]})`;
    } catch(e) {}

    await initVision();
    faceData = null;
    fallbackMode = false;

    if (faceLandmarker) {
      try {
        const res = faceLandmarker.detect(img);
        if (res && res.faceLandmarks && res.faceLandmarks.length > 0) {
          const lm = res.faceLandmarks[0];
          const upperLip = mapPoint(lm[13]);
          const lowerLip = mapPoint(lm[14]);
          const leftCorner = mapPoint(lm[61]);
          const rightCorner = mapPoint(lm[291]);

          const lEyeOuter = mapPoint(lm[33]);
          const lEyeInner = mapPoint(lm[133]);
          const lEyeTop = mapPoint(lm[159]);
          const lEyeBot = mapPoint(lm[145]);

          const rEyeInner = mapPoint(lm[362]);
          const rEyeOuter = mapPoint(lm[263]);
          const rEyeTop = mapPoint(lm[386]);
          const rEyeBot = mapPoint(lm[374]);

          const mouthW = dist(leftCorner, rightCorner);

          faceData = {
            mouthCx: (upperLip.x + lowerLip.x) / 2,
            mouthTopY: upperLip.y,
            mouthBotY: lowerLip.y,
            mouthW: Math.max(30, mouthW),
            lEye: {
              x: (lEyeOuter.x + lEyeInner.x + lEyeTop.x + lEyeBot.x) / 4,
              y: (lEyeOuter.y + lEyeInner.y + lEyeTop.y + lEyeBot.y) / 4,
              w: dist(lEyeOuter, lEyeInner) * 1.15,
              h: Math.max(8, dist(lEyeTop, lEyeBot))
            },
            rEye: {
              x: (rEyeOuter.x + rEyeInner.x + rEyeTop.x + rEyeBot.x) / 4,
              y: (rEyeOuter.y + rEyeInner.y + rEyeTop.y + rEyeBot.y) / 4,
              w: dist(rEyeOuter, rEyeInner) * 1.15,
              h: Math.max(8, dist(rEyeTop, rEyeBot))
            }
          };
          console.log("🎯 تم اكتشاف الوجه بنجاح!", faceData);
        }
      } catch(e) {
        console.warn("فشل اكتشاف الوجه:", e);
      }
    }

    if (!faceData) {
      fallbackMode = true;
      faceData = {
        mouthCx: W * 0.5,
        mouthTopY: H * 0.64,
        mouthBotY: H * 0.67,
        mouthW: W * 0.24,
        lEye: { x: W * 0.38, y: H * 0.42, w: W * 0.13, h: H * 0.055 },
        rEye: { x: W * 0.62, y: H * 0.42, w: W * 0.13, h: H * 0.055 }
      };
      console.log("⚠️ Fallback mode شغال (ما اكتشف وجه)");
    }

    svgChar.style.display = 'none';
    customVid.style.display = 'none';
    customCanvas.style.display = 'block';
    drawFace(0);
  };
  img.src = url;
}

function drawFace(level) {
  if (!charImage) return;
  ctx.clearRect(0, 0, W, H);
  ctx.drawImage(baseCanvas, 0, 0);

  const fd = faceData;
  if (!fd) return;

  const delta = level * fd.mouthW * 0.42;

  // 1) تشويه الفك السفلي (نزول الشفة السفلى والذقن مع الصوت)
  if (delta > 0.4) {
    const warpStartY = Math.max(0, Math.floor(fd.mouthBotY - 1));
    const warpEndY = Math.min(H, Math.floor(fd.mouthBotY + fd.mouthW * 1.6));
    const stripH = 2;
    const totalH = Math.max(1, warpEndY - warpStartY);

    for (let y = warpStartY; y < warpEndY; y += stripH) {
      const t0 = (y - warpStartY) / totalH;
      const t1 = Math.min(1, (y + stripH - warpStartY) / totalH);
      const e0 = t0 * t0 * (3 - 2 * t0);
      const e1 = t1 * t1 * (3 - 2 * t1);
      const shift0 = delta * e0;
      const shift1 = delta * e1;
      const sh = Math.min(stripH, H - y);
      ctx.drawImage(
        baseCanvas,
        0, y, W, sh,
        0, y + shift0, W, sh + (shift1 - shift0)
      );
    }
  }

  // 2) تجويف الفم الداخلي بين الشفتين
  const mouthGapH = Math.max(1.5, (fd.mouthBotY - fd.mouthTopY) + delta);
  const mcx = fd.mouthCx;
  const mcy = fd.mouthTopY + mouthGapH / 2;
  const mw = fd.mouthW * 0.72;

  if (delta > 0.6 || mouthGapH > 4) {
    ctx.save();
    ctx.beginPath();
    ctx.ellipse(mcx, mcy, mw / 2, mouthGapH / 2, 0, 0, Math.PI * 2);
    ctx.fillStyle = "#240508";
    ctx.fill();

    // لسان صغير بأسفل الفم
    if (mouthGapH > 6) {
      ctx.beginPath();
      ctx.ellipse(mcx, fd.mouthTopY + mouthGapH * 0.78, mw * 0.26, Math.max(2, mouthGapH * 0.22), 0, 0, Math.PI * 2);
      ctx.fillStyle = "#9f1239";
      ctx.fill();
    }

    // حدود شفايف ناعمة
    ctx.strokeStyle = "rgba(136, 19, 55, 0.75)";
    ctx.lineWidth = Math.max(2, fd.mouthW * 0.025);
    ctx.beginPath();
    ctx.ellipse(mcx, mcy, mw / 2, mouthGapH / 2, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
  }

  // 3) رمشة العيون
  if (blinkValue > 0.05) {
    for (const eye of [fd.lEye, fd.rEye]) {
      ctx.save();
      const rx = eye.w * 0.52;
      const ry = eye.h * 0.45 * blinkValue + 1.5;
      ctx.beginPath();
      ctx.ellipse(eye.x, eye.y, rx, ry, 0, 0, Math.PI * 2);
      ctx.fillStyle = skinColor;
      ctx.fill();

      ctx.beginPath();
      ctx.moveTo(eye.x - rx * 0.8, eye.y);
      ctx.quadraticCurveTo(eye.x, eye.y + ry * 0.6, eye.x + rx * 0.8, eye.y);
      ctx.strokeStyle = "#2a1515";
      ctx.lineWidth = Math.max(2, eye.h * 0.14);
      ctx.stroke();
      ctx.restore();
    }
  }
}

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
  initVision();
  poll();
  requestAnimationFrame(animate);
}

function applyCharacter(d) {
  if (d.char_type === 'video' && d.char_ts) {
    svgChar.style.display = 'none';
    customCanvas.style.display = 'none';
    customVid.style.display = 'block';
    customVid.src = '/character?ts=' + d.char_ts;
  } else if (d.char_type === 'image' && d.char_ts) {
    prepareImage('/character?ts=' + d.char_ts);
  } else {
    customCanvas.style.display = 'none';
    customVid.style.display = 'none';
    svgChar.style.display = 'block';
    charImage = null;
    faceData = null;
  }
}

let lastFrame = performance.now();
function animate(now) {
  const dt = now - lastFrame;
  lastFrame = now;

  let level = 0;
  if (speaking && analyser) {
    analyser.getByteTimeDomainData(dataArray);
    let sum = 0;
    for (let i = 0; i < dataArray.length; i++) {
      const v = (dataArray[i] - 128) / 128;
      sum += v * v;
    }
    const rms = Math.sqrt(sum / dataArray.length);
    level = Math.min(1, rms * 5.2);
  }

  // حركة الرمش
  blinkTimer += dt;
  if (blinkTimer > nextBlinkAt) {
    blinkValue = 1;
    if (blinkTimer > nextBlinkAt + 130) {
      blinkValue = 0;
      blinkTimer = 0;
      nextBlinkAt = 2200 + Math.random() * 3000;
    }
  } else {
    blinkValue *= 0.8;
  }

  // حركة SVG الافتراضي
  if (svgChar.style.display !== 'none') {
    if (speaking && analyser) {
      mouthSvg.setAttribute('ry', 5 + level * 28);
      mouthSvg.setAttribute('rx', 16 + level * 10);
      head.style.transform = `translateY(${-level * 8}px) rotate(${(level-0.3)*6}deg)`;
    } else {
      mouthSvg.setAttribute('ry', 6);
      mouthSvg.setAttribute('rx', 18);
      head.style.transform = 'translateY(0) rotate(0deg)';
    }
  }

  // حركة الصورة على الكانفاس
  if (customCanvas.style.display !== 'none' && charImage) {
    drawFace(level);
  }

  // اهتزاز ونبض الحاوية والهالة مع الصوت
  if (speaking) {
    wrap.style.transform = `scale(${1 + level * 0.07}) translateY(${-level * 6}px) rotate(${(level-0.3)*3}deg)`;
    glow.style.transform = `scale(${0.85 + level * 0.5})`;
  } else {
    wrap.style.transform = 'scale(1) translateY(0) rotate(0deg)';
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
  setTimeout(poll, 450);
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

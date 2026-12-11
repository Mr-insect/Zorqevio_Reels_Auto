import asyncio
import glob
import hashlib
import json
import math
import os
import random
import re
import time
import wave
import edge_tts
from moviepy.editor import AudioFileClip, VideoClip
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import requests


def get_secret(name: str) -> str:
  val = os.environ.get(name, "").strip()
  if not val:
    raise RuntimeError(f"Missing or empty environment variable/secret: {name}")
  return val


GEMINI_API_KEY = get_secret("GEMINI_API_KEY")
IG_USER_ID = get_secret("IG_USER_ID")
IG_ACCESS_TOKEN = get_secret("IG_ACCESS_TOKEN")

WEBSITE_URL = "zorqevio.vercel.app"
IG_HANDLE = "zorqevio.co"

CHARACTER_STYLES = [
    {
        "name": "Amber Studio Creator",
        "skin": (226, 166, 126),
        "skin_shadow": (196, 134, 96),
        "hair": (28, 24, 22),
        "shirt": (217, 119, 6),
        "jacket": (45, 52, 68),
        "accent": (251, 191, 36),
        "bg_top": (20, 19, 17),
        "bg_glow": (180, 115, 42, 72),
    },
    {
        "name": "Cyber Indigo Strategist",
        "skin": (214, 154, 116),
        "skin_shadow": (182, 122, 86),
        "hair": (20, 22, 34),
        "shirt": (56, 189, 248),
        "jacket": (30, 41, 59),
        "accent": (56, 189, 248),
        "bg_top": (15, 20, 32),
        "bg_glow": (37, 99, 235, 72),
    },
    {
        "name": "Emerald Growth Director",
        "skin": (232, 176, 138),
        "skin_shadow": (200, 142, 104),
        "hair": (42, 28, 22),
        "shirt": (16, 185, 129),
        "jacket": (34, 42, 38),
        "accent": (52, 211, 153),
        "bg_top": (14, 24, 20),
        "bg_glow": (16, 185, 129, 68),
    },
    {
        "name": "Crimson Media Producer",
        "skin": (218, 158, 120),
        "skin_shadow": (186, 126, 90),
        "hair": (24, 20, 24),
        "shirt": (244, 63, 94),
        "jacket": (48, 34, 42),
        "accent": (251, 113, 133),
        "bg_top": (26, 16, 20),
        "bg_glow": (225, 29, 72, 68),
    },
]


def build_run_seed() -> int:
  raw = f"{os.environ.get('GITHUB_RUN_ID', '')}-{os.environ.get('GITHUB_RUN_NUMBER', '')}-{time.time_ns()}"
  digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
  return int(digest[:8], 16)


def safe_json_response(resp: requests.Response, context: str) -> dict:
  try:
    data = resp.json()
  except Exception as exc:
    snippet = resp.text[:250] if getattr(resp, "text", None) else ""
    raise RuntimeError(
        f"{context} returned non-JSON (HTTP {resp.status_code}): {snippet}"
    ) from exc
  if not isinstance(data, dict):
    raise RuntimeError(f"{context} returned unexpected JSON type: {type(data)}")
  return data


def clean_narration_text(text: str) -> str:
  cleaned = re.sub(r"[\\r\\n\\t]+", " ", text or "")
  cleaned = re.sub(r"\\.\\.\\.+|…+|—+|–+", ", ", cleaned)
  cleaned = re.sub(r"[*_`#]+", "", cleaned)
  cleaned = re.sub(r"\\s*,\\s*,+", ", ", cleaned)
  cleaned = re.sub(r"\\s+", " ", cleaned).strip()
  if not cleaned:
    return (
        "Aap Instagram par roz post kar rahe ho, Reels bhi daal rahe ho, phir bhi customers nahi aa rahe? Toh problem posting ki quantity nahi, strategy ki ho sakti hai. Sirf content upload karne se brand grow nahi hota. Right content, strong branding aur consistency zaroori hai. ZORQEVIO aapke Instagram ko ek proper business profile banane mein help karta hai. Profile makeover, bio aur highlights setup, content planning, professional Reels editing, captions, hashtags aur smart posting calendar, sab ek hi jagah. Har post ka ek purpose hota hai, attention grab karna, trust build karna, aur audience ko customers banne ke closer lana. Aur growth sirf Instagram tak limited nahi. Website development, WhatsApp automation, CRM systems aur Google Business Profile optimization bhi available hai. Toh random posting band karo. Apne brand ko ek strong digital identity do. Follow karo @zorqevio.co, aur visit karo zorqevio.vercel.app. ZORQEVIO, your digital growth, all in one place."
    )
  return cleaned


def load_font(size: int, devanagari: bool = False) -> ImageFont.ImageFont:
  noto = "/usr/share/fonts/truetype/noto"
  dejavu = "/usr/share/fonts/truetype/dejavu"
  font_paths = [f"{noto}/NotoSans-Bold.ttf", f"{dejavu}/DejaVuSans-Bold.ttf"]
  if devanagari:
    font_paths.insert(0, f"{noto}/NotoSansDevanagari-Bold.ttf")
  for path in font_paths:
    if os.path.exists(path):
      return ImageFont.truetype(path, size=size)
  return ImageFont.load_default(size=size)


def split_runs(text: str, font: ImageFont.ImageFont) -> list:
  parts = re.findall(
      r"[\u0900-\u097F]+(?: +[\u0900-\u097F]+)*|[^\u0900-\u097F]+", text
  )
  hindi_font = load_font(int(font.size), devanagari=True)
  return [
      (part, hindi_font if "\u0900" <= part[0] <= "\u097F" else font)
      for part in parts
  ]


def safe_text_size(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont
) -> tuple[int, int]:
  width = sum(draw.textlength(part, font=f) for part, f in split_runs(text, font))
  return max(1, int(width)), int(font.size)


def draw_text(
    draw: ImageDraw.ImageDraw,
    xy: tuple[float, float],
    text: str,
    font: ImageFont.ImageFont,
    fill,
) -> None:
  x, y = xy
  baseline = y + font.size
  for part, f in split_runs(text, font):
    draw.text((x, baseline), part, font=f, fill=fill, anchor="ls")
    x += draw.textlength(part, font=f)


def fit_font(
    draw: ImageDraw.ImageDraw, text: str, size: int, max_width: int
) -> ImageFont.ImageFont:
  font = load_font(size)
  while size > 18 and safe_text_size(draw, text, font)[0] > max_width:
    size -= 2
    font = load_font(size)
  return font


def safe_rounded_rectangle(
    draw: ImageDraw.ImageDraw,
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: int = 10,
    fill=None,
    outline=None,
    width: int = 1,
) -> None:
  left = int(min(x0, x1))
  top = int(min(y0, y1))
  right = int(max(x0, x1))
  bottom = int(max(y0, y1))
  if right <= left:
    right = left + 1
  if bottom <= top:
    bottom = top + 1
  max_r = max(1, min((right - left) // 2, (bottom - top) // 2))
  r = max(1, min(int(radius), max_r))
  draw.rounded_rectangle(
      (left, top, right, bottom),
      radius=r,
      fill=fill,
      outline=outline,
      width=max(1, int(width)),
  )


def get_reel_content(run_seed: int) -> dict:
  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/"
      f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
  )
  prompt = (
      f"Create a 60-70 second Instagram Reel for ZORQEVIO. "
      f"TOPIC MUST REMAIN: Social Media Management and Instagram Growth. "
      f"Write the voiceover in natural spoken HINGLISH using Roman script "
      f"(Hindi + everyday English), not formal Hindi and not English-only. "
      f"Target 145-155 spoken words.\n"
      f"VOICE STYLE: energetic Indian creator, confident, warm, expressive, "
      f"quick natural conversational delivery. Use short connected phrases, "
      f"natural contractions and varied sentence lengths. No robotic pauses, "
      f"no slow motivational delivery, no repeated filler, no ellipses.\n"
      f"HOOK: Open immediately with a relatable business-owner problem. "
      f"Explain that random posting is not a strategy.\n"
      f"MAIN SERVICES: Instagram profile makeover, bio and highlights setup, "
      f"content planning, professional Reels editing, captions, hashtags, "
      f"and a smart posting calendar. Briefly mention website development, "
      f"WhatsApp automation, CRM and Google Business Profile optimization.\n"
      f"BRAND: Mention ZORQEVIO, @{IG_HANDLE}, and {WEBSITE_URL} naturally "
      f"in the CTA. Keep the main focus on social media management. "
      f"No fake guarantees. Seed: {run_seed}.\n"
      f"Return ONLY valid JSON with exact keys: "
      f'"series_tag" (short uppercase tag), "pill_cta" (max 34 chars), '
      f'"hook_main" (max 6 words), "services" (exactly 4 objects with '
      f'"title" and "desc", covering Profile Makeover, Content Planning, '
      f'Reels Editing, Posting Strategy), "voice" (145-155 words natural '
      f'Hinglish in Roman script, one paragraph), and "caption" (Hinglish '
      f'caption with @{IG_HANDLE}, {WEBSITE_URL}, 4 service bullets starting '
      f'with ✅, DM CTA and 5 relevant hashtags). No unescaped double quotes.'
  )
  payload = {
      "contents": [{"parts": [{"text": prompt}]}],
      "generationConfig": {"responseMimeType": "application/json"},
  }

  res = None
  for attempt in range(5):
    try:
      resp = requests.post(url, json=payload, timeout=35)
      res = safe_json_response(resp, "Gemini API")
    except Exception as exc:
      if attempt == 4:
        raise RuntimeError(f"Gemini request failed after retries: {exc}") from exc
      time.sleep(3 * (attempt + 1))
      continue

    if isinstance(res, dict) and "candidates" in res and res["candidates"]:
      break

    err_code = (
        res.get("error", {}).get("code") if isinstance(res, dict) else None
    )
    if err_code in (429, 500, 502, 503, 504) and attempt < 4:
      time.sleep(4 * (attempt + 1))
      continue

    raise RuntimeError(f"Gemini API error: {res}")

  try:
    raw_text = res["candidates"][0]["content"]["parts"][0]["text"].strip()
  except (KeyError, IndexError, TypeError) as exc:
    raise RuntimeError(f"Gemini API error: {res}") from exc

  start = raw_text.find("{")
  end = raw_text.rfind("}") + 1
  if start == -1 or end == 0:
    raise RuntimeError(f"Invalid JSON returned by Gemini: {raw_text}")

  json_str = raw_text[start:end]
  try:
    data = json.loads(json_str)
  except json.JSONDecodeError:
    cleaned = json_str.replace("\r\n", " ").replace("\n", " ")
    data = json.loads(cleaned)

  voice = clean_narration_text(str(data.get("voice", "")))
  word_count = len(re.findall(r"\b[\w']+\b", voice))
  print(f"Generated Hinglish narration: {word_count} words (target: 145-155 for 60-70 seconds)")
  if not 140 <= word_count <= 165:
    print("WARNING: narration word count is outside the preferred range.")
  caption = str(data.get("caption", "")).strip()
  if not caption:
    caption = (
        "Random posting nahi, smart social media strategy chahiye? 🚀\\n"
        "ZORQEVIO helps your brand build a stronger digital presence.\\n"
        "✅ Instagram profile makeover & optimization\\n"
        "✅ Content planning, captions & hashtags\\n"
        "✅ Professional Reels editing\\n"
        "✅ Consistent posting strategy\\n"
        f"DM @{IG_HANDLE} or visit {WEBSITE_URL}.\\n"
        "#Zorqevio #InstagramGrowth #SocialMediaManagement "
        "#ContentStrategy #DigitalMarketing"
    )

  default_services = [
      {"title": "Profile Makeover", "desc": "Clean bio & brand identity"},
      {"title": "Highlight & Link Setup", "desc": "Organized story highlights & links"},
      {"title": "Video Editing", "desc": "Hook-driven Reels & cuts"},
      {"title": "Content Calendar", "desc": "Planned daily posts at best price"},
  ]
  raw_services = data.get("services")
  services = []
  if isinstance(raw_services, list):
    for item in raw_services[:4]:
      if isinstance(item, dict):
        t = str(item.get("title", "")).strip()
        d = str(item.get("desc", "")).strip()
        if t:
          services.append({"title": t[:26], "desc": d[:38]})
  while len(services) < 4:
    services.append(default_services[len(services)])

  return {
      "series_tag": str(data.get("series_tag", "ZORQEVIO · SOCIAL MEDIA")).strip(),
      "pill_cta": str(data.get("pill_cta", f"@{IG_HANDLE} · {WEBSITE_URL}")).strip(),
      "hook_main": str(
          data.get("hook_main", "Complete Social Media Handling")
      ).strip(),
      "services": services,
      "voice": voice,
      "caption": caption,
  }


def _valid_audio_file(path: str) -> bool:
  return os.path.exists(path) and os.path.getsize(path) > 1024


async def _try_edge_tts_once(text: str, voice: str, path: str) -> None:
  if os.path.exists(path):
    os.remove(path)
  # Faster, lively conversational delivery; avoid the previous slow robotic pace.
  communicate = edge_tts.Communicate(text, voice, rate="+8%")
  await asyncio.wait_for(communicate.save(path), timeout=60)
  if not _valid_audio_file(path):
    raise RuntimeError(f"Generated audio file is empty or too small: {path}")


def _try_gtts_fallback(text: str, path: str) -> bool:
  try:
    from gtts import gTTS  # type: ignore
  except ImportError:
    return False
  try:
    if os.path.exists(path):
      os.remove(path)
    tts = gTTS(text=text, lang="en", slow=False)
    tts.save(path)
    return _valid_audio_file(path)
  except Exception:
    return False


async def make_audio(text: str, path: str = "voice.mp3") -> None:
  narration = clean_narration_text(text)
  voices = [
      "en-IN-PrabhatNeural",
      "en-IN-NeerjaNeural",
      "en-US-GuyNeural",
      "en-US-JennyNeural",
  ]
  errors = []

  for voice in voices:
    for attempt in range(2):
      try:
        await _try_edge_tts_once(narration, voice, path)
        print(f"TTS audio generated with {voice}")
        return
      except Exception as exc:
        errors.append(f"{voice} (try {attempt + 1}): {exc}")
        if os.path.exists(path):
          try:
            os.remove(path)
          except OSError:
            pass
        await asyncio.sleep(2 * (attempt + 1))

  if _try_gtts_fallback(narration, path):
    print("TTS audio generated with gTTS fallback")
    return

  raise RuntimeError("All TTS attempts failed -> " + " | ".join(errors[-6:]))


def extract_speech_envelope(audio_path: str, duration: float) -> tuple[np.ndarray, float]:
  """Audio se per-0.05s energy envelope nikaalta hai taaki lip-sync time-to-time match kare."""
  step = 0.05
  n_bins = max(1, int(math.ceil(duration / step)))
  wav_tmp = "_lip_sync_probe.wav"
  try:
    probe_clip = AudioFileClip(audio_path)
    probe_clip.write_audiofile(
        wav_tmp, fps=16000, nbytes=2, codec="pcm_s16le", logger=None
    )
    probe_clip.close()
    with wave.open(wav_tmp, "rb") as wf:
      sr = wf.getframerate()
      n_frames = wf.getnframes()
      raw = wf.readframes(n_frames)
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    if len(samples) > 0:
      peak = float(np.max(np.abs(samples)))
      if peak > 0:
        samples = samples / peak
      samples_per_bin = max(1, int(sr * step))
      env = np.zeros(n_bins, dtype=np.float32)
      for i in range(n_bins):
        s0 = i * samples_per_bin
        s1 = min(len(samples), s0 + samples_per_bin)
        if s0 < s1:
          env[i] = float(np.sqrt(np.mean(samples[s0:s1] ** 2)))
      # Smooth slight jitter while preserving syllable peaks
      kernel = np.array([0.2, 0.6, 0.2], dtype=np.float32)
      env = np.convolve(env, kernel, mode="same")
      mx = float(np.max(env))
      if mx > 0:
        env = np.clip(env / mx, 0.0, 1.0)
      return env, step
  except Exception:
    pass
  finally:
    for p in (wav_tmp,):
      if os.path.exists(p):
        try:
          os.remove(p)
        except OSError:
          pass
  t_arr = np.arange(n_bins) * step
  fallback = np.clip(0.55 + 0.35 * np.sin(t_arr * 9.5), 0.0, 1.0)
  return fallback, step


def character_visibility_factor(t: float, duration: float) -> float:
  """Character har waqt nahi, balki 3 specific windows mein smoothly enter/exit karta hai."""
  windows = [
      (0.4, min(9.0, duration * 0.22)),
      (duration * 0.42, min(duration * 0.64, duration - 10.0)),
      (max(duration * 0.74, duration - 9.5), duration - 0.5),
  ]
  fade = 0.45
  best = 0.0
  for start_w, end_w in windows:
    if end_w <= start_w + 0.8:
      continue
    if start_w <= t <= end_w:
      in_f = min(1.0, max(0.0, (t - start_w) / fade))
      out_f = min(1.0, max(0.0, (end_w - t) / fade))
      # Smoothstep
      val = min(in_f, out_f)
      val = val * val * (3.0 - 2.0 * val)
      if val > best:
        best = val
  return best


def lip_openness_at(
    t: float, envelope: np.ndarray, step: float, vis: float
) -> float:
  if vis <= 0.05:
    return 0.0
  idx = min(len(envelope) - 1, max(0, int(t / step)))
  amp = float(envelope[idx])
  # Syllable modulation + audio amplitude so mouth moves cleanly with speech
  syllable = 0.5 + 0.5 * abs(math.sin(t * 11.5 + amp * 3.0))
  openness = amp * (0.45 + 0.55 * syllable)
  return 0.0 if openness < 0.16 else min(1.0, (openness - 0.16) / 0.84)


def draw_expressive_character(
    img: Image.Image,
    cx: int,
    cy: int,
    t: float,
    lip_open: float,
    style: dict,
    vis: float,
) -> Image.Image:
  if vis <= 0.01:
    return img

  slide_offset_x = int((1.0 - vis) * 260)
  cx_eff = cx + slide_offset_x

  layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
  draw = ImageDraw.Draw(layer)

  nod = int(math.sin(t * 3.2) * 4 * vis)
  head_cx = cx_eff + int(math.sin(t * 2.0) * 4 * vis)
  head_cy = cy - 75 + nod

  # Shoulders & jacket
  draw.pieslice(
      (cx_eff - 170, cy + 45, cx_eff + 170, cy + 315),
      180,
      360,
      fill=style["jacket"] + (255,),
  )
  # Inner shirt / collar
  draw.polygon(
      [(cx_eff - 58, cy + 62), (cx_eff + 58, cy + 62), (cx_eff, cy + 190)],
      fill=style["shirt"] + (255,),
  )

  # Neck
  draw.rectangle(
      (head_cx - 28, head_cy + 58, head_cx + 28, cy + 74),
      fill=style["skin_shadow"] + (255,),
  )

  # Head
  draw.ellipse(
      (head_cx - 86, head_cy - 88, head_cx + 86, head_cy + 72),
      fill=style["skin"] + (255,),
      outline=style["accent"] + (150,),
      width=2,
  )

  # Hair
  draw.pieslice(
      (head_cx - 90, head_cy - 96, head_cx + 90, head_cy - 10),
      180,
      360,
      fill=style["hair"] + (255,),
  )

  # Brows & eyes
  blink_cycle = t % 3.2
  is_blinking = blink_cycle > 3.10
  eye_y = head_cy - 8
  left_ex = head_cx - 36
  right_ex = head_cx + 36
  brow_lift = -int(6 * lip_open)

  draw.line(
      (left_ex - 20, eye_y - 22 + brow_lift, left_ex + 16, eye_y - 26 + brow_lift),
      fill=style["hair"] + (255,),
      width=6,
  )
  draw.line(
      (right_ex - 16, eye_y - 26 + brow_lift, right_ex + 20, eye_y - 22 + brow_lift),
      fill=style["hair"] + (255,),
      width=6,
  )

  if is_blinking:
    draw.line(
        (left_ex - 16, eye_y, left_ex + 16, eye_y),
        fill=(25, 22, 20, 255),
        width=5,
    )
    draw.line(
        (right_ex - 16, eye_y, right_ex + 16, eye_y),
        fill=(25, 22, 20, 255),
        width=5,
    )
  else:
    for ex in (left_ex, right_ex):
      draw.ellipse(
          (ex - 16, eye_y - 16, ex + 16, eye_y + 16),
          fill=(255, 255, 255, 255),
      )
      draw.ellipse(
          (ex - 8, eye_y - 8, ex + 8, eye_y + 8), fill=(24, 24, 28, 255)
      )
      draw.ellipse(
          (ex - 4, eye_y - 10, ex + 2, eye_y - 4),
          fill=style["accent"] + (255,),
      )

  # Time-to-time audio-synced mouth
  mouth_y = head_cy + 35
  if lip_open > 0.08:
    mw = int(24 + lip_open * 16)
    mh = int(6 + lip_open * 20)
    draw.ellipse(
        (head_cx - mw // 2, mouth_y - mh // 2, head_cx + mw // 2, mouth_y + mh // 2),
        fill=(153, 44, 48, 255),
        outline=(255, 215, 198, 255),
        width=2,
    )
  else:
    draw.arc(
        (head_cx - 24, mouth_y - 7, head_cx + 24, mouth_y + 13),
        10,
        170,
        fill=(48, 28, 24, 255),
        width=4,
    )

  if vis < 0.999:
    alpha = layer.getchannel("A").point(lambda a: int(a * vis))
    layer.putalpha(alpha)

  return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def render_story_frame(
    data: dict,
    t: float,
    duration: float,
    envelope: np.ndarray,
    step: float,
    style: dict,
    run_seed: int,
    width: int = 1080,
    height: int = 1920,
) -> np.ndarray:
  """Kinetic typography + cinematic 2.5D device scenes inspired by the supplied Reel."""
  accent = (255, 91, 38)
  white = (247, 244, 238)
  muted = (154, 154, 160)
  img = Image.new("RGB", (width, height), (8, 8, 11))

  # Warm cinematic glow and subtle technical grid.
  glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  gd = ImageDraw.Draw(glow)
  drift = int(math.sin(t * 0.55) * 90)
  gd.ellipse((210 + drift, 520, 1030 + drift, 1420), fill=(255, 76, 26, 65))
  gd.ellipse((-330 - drift, 1180, 470 - drift, 1960), fill=(255, 104, 42, 28))
  glow = glow.filter(ImageFilter.GaussianBlur(115))
  img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")
  d = ImageDraw.Draw(img)
  for x in range(40, width, 90):
    d.line((x, 0, x, height), fill=(18, 19, 23), width=1)
  for y in range(260, height, 110):
    d.line((0, y, width, y), fill=(15, 16, 20), width=1)

  # Header / timeline.
  d.text((62, 68), "ZORQEVIO  /  SOCIAL GROWTH", font=load_font(25), fill=(215, 211, 205))
  d.text((width - 190, 68), f"{int(t // 1):02d} / {int(duration):02d}", font=load_font(23), fill=muted)
  safe_rounded_rectangle(d, 62, 119, width - 62, 128, 4, fill=(48, 47, 49))
  safe_rounded_rectangle(d, 62, 119, 62 + int((width - 124) * min(1, t / max(duration, 1))), 128, 4, fill=accent)

  # Scene timing: rapid but readable visual chapters.
  scene = min(5, int((t / max(duration, 0.1)) * 6))
  phase = (t / max(duration, 0.1)) * 6 - scene
  ease = 1 - (1 - min(1, max(0, phase))) ** 3
  headlines = [
      ("POST KAR RAHE HO?", "CUSTOMERS KYUN NAHI?"),
      ("RANDOM POSTS", "GROWTH NAHI DETE"),
      ("BUILD A STRONG", "INSTAGRAM BRAND"),
      ("CONTENT JO", "CONNECT KARE"),
      ("ONE PLACE.", "COMPLETE GROWTH."),
      ("YOUR BRAND.", "OUR STRATEGY."),
  ]
  sublines = [
      "Views aa rahe hain, enquiries nahi?",
      "Aapko chahiye strategy, sirf uploads nahi.",
      "Profile makeover  /  Bio  /  Highlights",
      "Reels  /  Captions  /  Hashtags  /  Calendar",
      "Website  /  WhatsApp Automation  /  CRM",
      "@zorqevio.co  •  zorqevio.vercel.app",
  ]
  line1, line2 = headlines[scene]
  yoff = int((1 - ease) * 55)
  d.text((62, 205 + yoff), line1, font=fit_font(d, line1, 76, width - 124), fill=white)
  d.text((62, 300 + yoff), line2, font=fit_font(d, line2, 83, width - 124), fill=accent)
  d.text((66, 415), sublines[scene], font=fit_font(d, sublines[scene], 30, width - 130), fill=(208, 205, 199))

  # Floating 3D-style device stage: perspective laptop + tilted phone.
  # Draw blurred shadow first for depth.
  shadow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  sd = ImageDraw.Draw(shadow)
  sd.ellipse((130, 1310, 1000, 1600), fill=(0, 0, 0, 190))
  shadow = shadow.filter(ImageFilter.GaussianBlur(48))
  img = Image.alpha_composite(img.convert("RGBA"), shadow).convert("RGB")
  d = ImageDraw.Draw(img)

  bob = int(math.sin(t * 2.2) * 18)
  # Laptop body, side thickness and screen.
  screen = [(155, 700 + bob), (825, 655 + bob), (900, 1110 + bob), (205, 1165 + bob)]
  d.polygon([(x + 18, y + 28) for x, y in screen], fill=(7, 7, 9), outline=(92, 93, 101))
  d.polygon(screen, fill=(28, 30, 36), outline=(184, 184, 190), width=5)
  inner = [(185, 735 + bob), (795, 695 + bob), (852, 1072 + bob), (230, 1118 + bob)]
  d.polygon(inner, fill=(12, 14, 19), outline=(73, 76, 84), width=3)
  # Screen content changes by scene.
  if scene in (0, 1, 2, 3):
    d.text((255, 770 + bob), "INSTAGRAM  /  BUSINESS", font=load_font(22), fill=(180, 181, 190))
    safe_rounded_rectangle(d, 255, 820 + bob, 740, 895 + bob, 12, fill=(34, 37, 46), outline=(78, 80, 88), width=2)
    d.ellipse((280, 837 + bob, 330, 887 + bob), fill=accent)
    d.text((350, 837 + bob), "YOUR BRAND", font=load_font(27), fill=white)
    # Content tiles.
    for i in range(3):
      x = 255 + i * 165
      safe_rounded_rectangle(d, x, 930 + bob, x + 145, 1050 + bob, 8,
                             fill=[(84, 39, 30), (39, 43, 56), (93, 48, 28)][i])
      d.rectangle((x + 13, 947 + bob, x + 132, 962 + bob), fill=accent if i == 0 else (170, 170, 177))
      d.rectangle((x + 13, 980 + bob, x + 105, 989 + bob), fill=(115, 116, 125))
  else:
    d.text((260, 775 + bob), "ZORQEVIO  /  DIGITAL HUB", font=load_font(24), fill=accent)
    d.text((260, 850 + bob), "WEBSITE  •  CRM", font=load_font(38), fill=white)
    d.text((260, 915 + bob), "WHATSAPP AUTOMATION", font=load_font(28), fill=(190, 190, 197))
    for i in range(4):
      safe_rounded_rectangle(d, 260 + i * 125, 985 + bob, 360 + i * 125, 1035 + bob,
                             10, fill=(39, 42, 50), outline=accent, width=2)
  # Laptop keyboard/base in perspective.
  base = [(205, 1165 + bob), (900, 1110 + bob), (1000, 1190 + bob), (300, 1260 + bob)]
  d.polygon(base, fill=(108, 111, 120), outline=(204, 204, 209), width=3)
  d.polygon([(270, 1175 + bob), (860, 1128 + bob), (930, 1180 + bob), (340, 1235 + bob)],
            fill=(48, 50, 57))
  d.line((440, 1202 + bob, 720, 1180 + bob), fill=(130, 132, 140), width=4)

  # 3D phone floating on the right/left with rotating tilt illusion.
  px = 735 if scene % 2 == 0 else 115
  py = 1040 - bob
  phone = [(px + 35, py - 35), (px + 250, py - 5), (px + 220, py + 420), (px, py + 380)]
  d.polygon([(x + 16, y + 20) for x, y in phone], fill=(0, 0, 0))
  d.polygon(phone, fill=(27, 28, 32), outline=(214, 214, 220), width=5)
  inner_phone = [(px + 52, py + 2), (px + 230, py + 25), (px + 205, py + 350), (px + 22, py + 330)]
  d.polygon(inner_phone, fill=(12, 13, 17))
  d.rounded_rectangle((px + 105, py + 12, px + 172, py + 22), radius=5, fill=(70, 72, 78))
  d.text((px + 72, py + 70), "ZQ", font=load_font(48), fill=accent)
  d.text((px + 62, py + 140), "GROW", font=load_font(28), fill=white)
  d.text((px + 62, py + 183), "YOUR", font=load_font(28), fill=white)
  d.text((px + 62, py + 226), "BRAND", font=load_font(28), fill=accent)
  # Growth chart / 3D bars.
  chart_y = 1580 + int(math.sin(t * 2.7) * 8)
  for i, h in enumerate((72, 115, 165, 225)):
    x = 160 + i * 78
    d.polygon([(x, chart_y), (x + 36, chart_y - 13), (x + 36, chart_y - h - 13), (x, chart_y - h)],
              fill=(160, 55, 31))
    d.polygon([(x + 36, chart_y - 13), (x + 54, chart_y - 25), (x + 54, chart_y - h - 25), (x + 36, chart_y - h - 13)],
              fill=(255, 105, 53))
  d.line((150, 1570, 500, 1320), fill=accent, width=7)
  d.polygon([(500, 1320), (468, 1328), (489, 1350)], fill=accent)

  # Bottom caption strip with a quick kinetic CTA.
  safe_rounded_rectangle(d, 62, 1690, width - 62, 1800, 20,
                         fill=(23, 24, 29), outline=(89, 52, 42), width=2)
  footer = ["STOP POSTING RANDOMLY.", "STRATEGY FIRST.", "MAKE YOUR PROFILE WORK.",
            "CONTENT WITH A PURPOSE.", "ALL YOUR DIGITAL TOOLS.", "LET'S GROW TOGETHER."]
  ftxt = footer[scene]
  d.text((92, 1720), ftxt, font=fit_font(d, ftxt, 38, width - 180), fill=white)
  d.text((92, 1770), f"@{IG_HANDLE}   |   {WEBSITE_URL}", font=load_font(25), fill=accent)

  # Gentle camera push-in and subtle grain-like particles.
  arr = np.asarray(img.convert("RGB"))
  zoom = 1.0 + 0.012 * math.sin(t * 1.1)
  if zoom != 1.0:
    nw, nh = int(width * zoom), int(height * zoom)
    frame = Image.fromarray(arr).resize((nw, nh), Image.Resampling.LANCZOS)
    left, top = (nw - width) // 2, (nh - height) // 2
    arr = np.asarray(frame.crop((left, top, left + width, top + height)))
  return arr


def cleanup_temp_files() -> None:
  for temp_path in glob.glob("*TEMP_MPY_*"):
    try:
      os.remove(temp_path)
    except OSError:
      pass


def make_video(
    data: dict,
    style: dict,
    run_seed: int,
    audio_path: str = "voice.mp3",
    out_path: str = "reel.mp4",
) -> None:
  if not _valid_audio_file(audio_path):
    raise RuntimeError(
        f"Audio file missing or invalid before video build: {audio_path}"
    )

  audio = AudioFileClip(audio_path)
  dur = max(4.0, float(audio.duration or 0.0) + 0.4)
  envelope, step = extract_speech_envelope(audio_path, dur)

  clip = VideoClip(
      lambda t: render_story_frame(
          data, t, dur, envelope, step, style, run_seed
      ),
      duration=dur,
  )
  final_video = clip.set_audio(audio)
  try:
    final_video.write_videofile(
        out_path,
        fps=24,
        codec="libx264",
        audio_codec="aac",
        logger=None,
    )
  finally:
    final_video.close()
    clip.close()
    audio.close()
    cleanup_temp_files()

  if not os.path.exists(out_path) or os.path.getsize(out_path) < 10240:
    raise RuntimeError(f"Rendered video is missing or too small: {out_path}")


def upload_to_github_release(path: str = "reel.mp4") -> str:
  gh_token = os.environ.get("GITHUB_TOKEN", "").strip()
  repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
  if not gh_token or not repo:
    raise RuntimeError("GITHUB_TOKEN or GITHUB_REPOSITORY is missing")

  headers = {
      "Authorization": f"Bearer {gh_token}",
      "Accept": "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
  }
  tag = "latest-reel"
  api_base = f"https://api.github.com/repos/{repo}"

  rel_res = requests.get(
      f"{api_base}/releases/tags/{tag}", headers=headers, timeout=30
  )
  if rel_res.status_code == 200:
    release = safe_json_response(rel_res, "GitHub release lookup")
    for asset in release.get("assets", []):
      if asset.get("name") == os.path.basename(path):
        requests.delete(
            f"{api_base}/releases/assets/{asset['id']}",
            headers=headers,
            timeout=30,
        )
  else:
    create_res = requests.post(
        f"{api_base}/releases",
        headers=headers,
        json={
            "tag_name": tag,
            "name": "Latest Automated Reel Asset",
            "body": "Temporary hosting asset for Instagram Reels API.",
            "draft": False,
            "prerelease": False,
        },
        timeout=30,
    )
    if create_res.status_code not in (200, 201):
      raise RuntimeError(
          f"Release creation failed: {create_res.status_code} "
          f"{create_res.text[:200]}"
      )
    release = safe_json_response(create_res, "GitHub release creation")

  upload_url = release["upload_url"].split("{")[0]
  filename = os.path.basename(path)
  with open(path, "rb") as f:
    up_res = requests.post(
        upload_url,
        params={"name": filename},
        headers={
            "Authorization": f"Bearer {gh_token}",
            "Content-Type": "video/mp4",
        },
        data=f,
        timeout=120,
    )

  if up_res.status_code not in (200, 201):
    raise RuntimeError(
        f"Asset upload failed: {up_res.status_code} {up_res.text[:200]}"
    )

  asset_json = safe_json_response(up_res, "GitHub asset upload")
  download_url = str(asset_json.get("browser_download_url", "")).strip()
  if not download_url.startswith("https://"):
    raise RuntimeError(f"Invalid browser_download_url: {asset_json}")
  return download_url


def post_reel(video_url: str, caption: str) -> None:
  api = f"https://graph.facebook.com/v21.0/{IG_USER_ID}"

  create_resp = requests.post(
      f"{api}/media",
      data={
          "media_type": "REELS",
          "video_url": video_url,
          "caption": caption,
          "access_token": IG_ACCESS_TOKEN,
      },
      timeout=60,
  )
  create_res = safe_json_response(create_resp, "IG container creation")

  if "id" not in create_res:
    raise RuntimeError(f"Container creation failed: {create_res}")

  container_id = create_res["id"]

  status = None
  for _ in range(30):
    time.sleep(10)
    try:
      status_resp = requests.get(
          f"https://graph.facebook.com/v21.0/{container_id}",
          params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
          timeout=30,
      )
      status_res = safe_json_response(status_resp, "IG container status")
    except Exception:
      continue

    status = status_res.get("status_code")
    if status == "FINISHED":
      break
    if status == "ERROR":
      raise RuntimeError(f"Instagram video processing error: {status_res}")

  if status != "FINISHED":
    raise RuntimeError(f"Instagram processing not finished in time: {status}")

  publish_res = None
  for attempt in range(3):
    try:
      publish_resp = requests.post(
          f"{api}/media_publish",
          data={"creation_id": container_id, "access_token": IG_ACCESS_TOKEN},
          timeout=60,
      )
      publish_res = safe_json_response(publish_resp, "IG media publish")
      if "id" in publish_res:
        break
    except Exception as exc:
      if attempt == 2:
        raise RuntimeError(f"Reel publish failed after retries: {exc}") from exc
      time.sleep(5 * (attempt + 1))

  if not isinstance(publish_res, dict) or "id" not in publish_res:
    raise RuntimeError(f"Reel publish failed: {publish_res}")

  print("POSTED:", publish_res)


def main() -> None:
  run_seed = build_run_seed()
  style = CHARACTER_STYLES[run_seed % len(CHARACTER_STYLES)]
  data = get_reel_content(run_seed)
  asyncio.run(make_audio(data["voice"]))
  narration_audio = AudioFileClip("voice.mp3")
  print(f"Final narration audio duration: {narration_audio.duration:.2f} seconds")
  narration_audio.close()
  make_video(data, style=style, run_seed=run_seed)
  url = upload_to_github_release("reel.mp4")
  post_reel(url, data["caption"])


if __name__ == "__main__":
  main()

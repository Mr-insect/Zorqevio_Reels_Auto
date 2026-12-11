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
  cleaned = re.sub(r"[\r\n\t]+", " ", text or "")
  cleaned = re.sub(r"\.\.\.+|…+|—+|–+", ", ", cleaned)
  cleaned = re.sub(r"[*_`#]+", "", cleaned)
  cleaned = re.sub(r"\s*,\s*,+", ", ", cleaned)
  cleaned = re.sub(r"\s+", " ", cleaned).strip()
  if not cleaned:
    return (
        "Posting every day but still not getting customers? Your business does not "
        "need more random posts. It needs a clear social media strategy. "
        "An outdated profile, inconsistent content, and weak engagement can make "
        "people scroll past your business. ZORQEVIO helps you build a stronger "
        "Instagram presence, starting with a profile makeover, a polished bio, "
        "highlights, and a smart link setup. We plan your content, create scroll "
        "stopping Reels, write engaging captions, choose relevant hashtags, and "
        "help you stay consistent with a practical posting calendar. Every post "
        "should have a purpose, whether that is building trust, starting a "
        "conversation, or bringing customers closer to your business. And when "
        "you are ready to grow beyond Instagram, we can also help with website "
        "development, WhatsApp automation, CRM systems, and Google Business "
        "Profile optimization. Stop guessing what to post next. Build your digital "
        f"presence with ZORQEVIO. Follow @{IG_HANDLE} and visit {WEBSITE_URL}. "
        "Let's make your online presence work smarter."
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
      f"Create an approximately 70-second Instagram Reel for ZORQEVIO, "
      f"a digital agency. The voiceover must be natural, fluent ENGLISH only. "
      f"Target 150-160 spoken words so the finished narration is close to "
      f"70 seconds at a clear, conversational pace.\n"
      f"TOPIC: Social Media Management and Instagram Growth.\n"
      f"OPENING HOOK: The first sentence must grab attention immediately. "
      f"Use an original punchy hook such as the idea: 'Posting every day, "
      f"but still getting no customers?' Do not copy it word for word.\n"
      f"STORY FLOW: Start with the business owner's problem, explain why "
      f"random posting is not a strategy, introduce ZORQEVIO, explain the "
      f"solution, and finish with a memorable call to action.\n"
      f"MAIN SERVICES: Profile makeover, bio and highlight optimization, "
      f"content planning, professional Reels editing, captions, relevant "
      f"hashtags, and a consistent posting strategy.\n"
      f"ADDITIONAL SERVICES: Briefly mention website development, WhatsApp "
      f"automation, CRM systems, and Google Business Profile optimization. "
      f"Keep the main focus on social media management.\n"
      f"STYLE: Short punchy sentences, confident but conversational, "
      f"human-sounding, persuasive, clear transitions, no robotic wording, "
      f"no exaggerated guarantees. Avoid ellipses and long dashes.\n"
      f"Include Instagram handle '@{IG_HANDLE}' and website '{WEBSITE_URL}' "
      f"naturally in the final call to action.\n"
      f"Seed: {run_seed}.\n"
      f"Return ONLY valid JSON with these exact keys:\n"
      f'- "series_tag": short uppercase series title\n'
      f'- "pill_cta": short CTA, maximum 34 characters\n'
      f'- "hook_main": punchy visual headline, maximum 6 words\n'
      f'- "services": array of exactly 4 objects with "title" (maximum 3 words) '
      f'and "desc" (maximum 5 words), covering Profile Makeover, Content '
      f'Planning, Reels Editing, and Posting Strategy\n'
      f'- "voice": 150-160 words of natural English narration, one paragraph\n'
      f'- "caption": English caption with a strong first line, @{IG_HANDLE}, '
      f'{WEBSITE_URL}, four concise service bullets starting with ✅, a DM call '
      f'to action, and 5 relevant hashtags. No unescaped double quotes.'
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
  print(f"Generated English narration: {word_count} words (target: 150-160 for ~70 seconds)")
  caption = str(data.get("caption", "")).strip()
  if not caption:
    caption = (
        f"Your business needs more than random posts. It needs a strategy. "
        f"Build a stronger digital presence with ZORQEVIO.\n"
        "✅ Instagram profile makeover and optimization\n"
        "✅ Content planning, captions, and hashtags\n"
        "✅ Professional Reels editing and creative content\n"
        "✅ Consistent posting strategy and content calendar\n"
        f"DM @{IG_HANDLE} to get started or visit {WEBSITE_URL}.\n"
        "#Zorqevio #SocialMediaManagement #InstagramGrowth "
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
  # Slightly slower delivery helps the 150-160 word script land near 70 seconds.
  communicate = edge_tts.Communicate(text, voice, rate="-5%")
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
  img = Image.new("RGB", (width, height), style["bg_top"])

  # Animated ambient glow
  glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  gdraw = ImageDraw.Draw(glow)
  gx = int(math.sin(t * 0.7) * 140)
  gy = int(math.cos(t * 0.5) * 90)
  gdraw.ellipse(
      (160 + gx, 700 + gy, 920 + gx, 1480 + gy), fill=style["bg_glow"]
  )
  glow = glow.filter(ImageFilter.GaussianBlur(75))
  img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

  # Animated floating particles
  p_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  pdraw = ImageDraw.Draw(p_layer)
  rng = random.Random(run_seed)
  for idx in range(28):
    px = rng.randint(60, width - 60)
    py_base = rng.randint(140, height - 160)
    py = int((py_base - t * (18 + (idx % 4) * 7)) % (height - 180)) + 90
    r = 2 + (idx % 3)
    alpha_val = 80 + (idx % 4) * 28
    pdraw.ellipse(
        (px - r, py - r, px + r, py + r), fill=style["accent"] + (alpha_val,)
    )
  img = Image.alpha_composite(img.convert("RGBA"), p_layer).convert("RGB")
  draw = ImageDraw.Draw(img)

  # Top progress bar
  safe_rounded_rectangle(draw, 70, 115, width - 70, 124, radius=4, fill=(65, 62, 56))
  progress_w = int(70 + (width - 140) * min(1.0, t / max(0.1, duration)))
  safe_rounded_rectangle(
      draw, 70, 115, max(85, progress_w), 124, radius=4, fill=style["accent"]
  )

  tag_font = load_font(26)
  pill_font = load_font(31)
  hook_font = load_font(66)
  sec_title_font = load_font(42)
  sec_desc_font = load_font(30)
  footer_font = load_font(32)

  # Header badge + IG handle
  badge = f"@{IG_HANDLE}"
  badge_w, _ = safe_text_size(draw, badge, tag_font)
  safe_rounded_rectangle(
      draw, 70, 152, 108 + badge_w, 198, radius=8, fill=(38, 42, 50)
  )
  draw_text(draw, (89, 160), badge, tag_font, style["accent"])

  series_str = data["series_tag"].upper()[:28]
  series_font = fit_font(draw, series_str, 26, width - 70 - 130 - badge_w)
  stw, _ = safe_text_size(draw, series_str, series_font)
  draw_text(
      draw,
      (width - 70 - stw, 160),
      series_str,
      font=series_font,
      fill=(228, 220, 205),
  )

  # Top pill CTA
  pill_text = data["pill_cta"][:38]
  pw_txt, _ = safe_text_size(draw, pill_text, pill_font)
  pw = min(width - 110, pw_txt + 70)
  ph = 70
  px0 = (width - pw) // 2
  py0 = 222
  safe_rounded_rectangle(
      draw,
      px0,
      py0,
      px0 + pw,
      py0 + ph,
      radius=ph // 2,
      fill=style["accent"],
      outline=(255, 250, 235),
      width=2,
  )
  draw_text(
      draw,
      (px0 + (pw - pw_txt) // 2, py0 + 15),
      pill_text,
      font=pill_font,
      fill=(20, 22, 26),
  )

  # Hook headline
  hook_text = data["hook_main"][:36]
  hook_font = fit_font(draw, hook_text, 64, width - 80)
  hw, _ = safe_text_size(draw, hook_text, hook_font)
  bob = int(math.sin(t * 2.4) * 5)
  draw_text(
      draw,
      (max(40, (width - hw) // 2), 328 + bob),
      hook_text,
      font=hook_font,
      fill=(252, 248, 240),
  )

  # Main animated services stage (4 cards highlighting services one by one)
  services = data["services"]
  active_idx = int((t / max(0.1, duration)) * len(services)) % len(services)

  for idx, srv in enumerate(services):
    card_top = 465 + idx * 245
    is_active = idx == active_idx
    pulse = int(math.sin(t * 5.0) * 6) if is_active else 0
    cx0 = 90 - pulse
    cx1 = width - 90 + pulse
    cy1 = card_top + 210

    bg_col = (44, 50, 62) if is_active else (28, 30, 36)
    border_col = style["accent"] if is_active else (72, 76, 86)
    safe_rounded_rectangle(
        draw,
        cx0,
        card_top,
        cx1,
        cy1,
        radius=20,
        fill=bg_col,
        outline=border_col,
        width=3 if is_active else 2,
    )

    # Number badge
    num_badge = f"0{idx + 1}"
    safe_rounded_rectangle(
        draw,
        cx0 + 26,
        card_top + 28,
        cx0 + 96,
        card_top + 82,
        radius=12,
        fill=style["accent"] if is_active else (55, 60, 72),
    )
    draw_text(
        draw,
        (cx0 + 38, card_top + 36),
        num_badge,
        tag_font,
        (20, 22, 26) if is_active else (220, 224, 232),
    )

    title_str = srv["title"]
    desc_str = srv["desc"]
    t_font = fit_font(draw, title_str, 42, (cx1 - cx0) - 160)
    draw_text(
        draw,
        (cx0 + 118, card_top + 28),
        title_str,
        font=t_font,
        fill=(255, 255, 255) if is_active else (210, 214, 222),
    )
    draw_text(
        draw,
        (cx0 + 118, card_top + 102),
        desc_str,
        font=sec_desc_font,
        fill=style["accent"] if is_active else (165, 170, 180),
    )

  # Intermittent character (appears only in specific windows + time-to-time lip-sync)
  vis = character_visibility_factor(t, duration)
  lip_open = lip_openness_at(t, envelope, step, vis)
  img = draw_expressive_character(
      img,
      cx=width - 210,
      cy=1635,
      t=t,
      lip_open=lip_open,
      style=style,
      vis=vis,
  )
  draw = ImageDraw.Draw(img)

  # Bottom handle + website bar
  safe_rounded_rectangle(
      draw, 90, 1735, width - 90, 1825, radius=18, fill=(32, 35, 42), outline=style["accent"], width=2
  )
  bottom_txt = f"@{IG_HANDLE}  •  {WEBSITE_URL}"
  b_font = fit_font(draw, bottom_txt, 32, width - 220)
  bw, _ = safe_text_size(draw, bottom_txt, b_font)
  draw_text(
      draw,
      ((width - bw) // 2, 1762),
      bottom_txt,
      font=b_font,
      fill=(254, 243, 199),
  )

  return np.array(img.convert("RGB"))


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
  make_video(data, style=style, run_seed=run_seed)
  url = upload_to_github_release("reel.mp4")
  post_reel(url, data["caption"])


if __name__ == "__main__":
  main()

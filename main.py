import asyncio
import glob
import json
import math
import os
import random
import re
import time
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
  cleaned = re.sub(r"[*_`#]+", "", cleaned)
  cleaned = re.sub(r"\s+", " ", cleaned).strip()
  if not cleaned:
    return (
        f"Website services, social media handling, ads management, ya wedding "
        f"aur event shoots—sab ek jagah {WEBSITE_URL} par. Apne brand aur "
        "khas palon ko next level par le jao. Aaj hi zorqevio.vercel.app "
        "check karo."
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
  # Hindi aur English ke liye alag font chahiye, isliye text ko tukdon me todo
  parts = re.findall(r"[\u0900-\u097F]+(?: +[\u0900-\u097F]+)*|[^\u0900-\u097F]+", text)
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


def get_reel_content() -> dict:
  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/"
      f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
  )
  prompt = (
      f"Create a 22-second promotional Instagram Reel script promoting the "
      f"website '{WEBSITE_URL}' (Zorqevio — which provides website services, "
      "social media handling, ads management, and wedding & event shoots) in "
      "natural Hinglish with occasional punchy Devanagari words where "
      "natural.\n"
      "Focus ONLY on websites, social media handling, ads management, and "
      "wedding/event shoots.\n"
      "Return ONLY valid single-line JSON with exact keys:\n"
      '- "series_tag": short uppercase tag like "ZORQEVIO · CREATIVE & WEB"\n'
      f'- "pill_cta": short CTA mentioning {WEBSITE_URL} or booking (max 34 chars)\n'
      '- "hook_main": punchy hook max 5 words (e.g. "Web, Ads और Shoots एक साथ")\n'
      '- "desk_label": short studio tag max 3 words (e.g. "ZORQEVIO STUDIO")\n'
      '- "popup_1_top": short badge 1-2 words (e.g. "SERVICES")\n'
      '- "popup_1_main": bold callout max 3 words (e.g. "WEB · ADS · SHOOTS")\n'
      '- "popup_2_top": short badge 1-2 words (e.g. "BOOK NOW")\n'
      f'- "popup_2_main": bold callout max 3 words (e.g. "{WEBSITE_URL}")\n'
      f'- "voice": 42-50 words engaging Hinglish narration promoting {WEBSITE_URL}, '
      "no newlines\n"
      f'- "caption": hook line promoting {WEBSITE_URL} + 3 bullet lines '
      f'starting with ✅ covering web/social/ads/shoots + CTA + 5 hashtags, '
      "no unescaped double quotes"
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
  caption = str(data.get("caption", "")).strip()
  if not caption:
    caption = (
        f"Apne business aur shoots ko next level par le jao — {WEBSITE_URL}\n"
        "✅ Website design & development services\n"
        "✅ Social media handling & paid ads management\n"
        "✅ Wedding & event photography/video shoots\n"
        f"Visit {WEBSITE_URL} today!\n"
        "#Zorqevio #WebsiteDesign #SocialMediaMarketing #AdsManagement #WeddingShoot"
    )

  return {
      "series_tag": str(data.get("series_tag", "ZORQEVIO · STUDIO")).strip(),
      "pill_cta": str(
          data.get("pill_cta", f"Explore {WEBSITE_URL} ->")
      ).strip(),
      "hook_main": str(
          data.get("hook_main", "Web, Ads और Shoots एक साथ")
      ).strip(),
      "desk_label": str(data.get("desk_label", "ZORQEVIO STUDIO")).strip(),
      "popup_1_top": str(data.get("popup_1_top", "ALL-IN-ONE")).strip(),
      "popup_1_main": str(
          data.get("popup_1_main", "WEB · ADS · SHOOTS")
      ).strip(),
      "popup_2_top": str(data.get("popup_2_top", "OFFICIAL SITE")).strip(),
      "popup_2_main": str(data.get("popup_2_main", WEBSITE_URL)).strip(),
      "voice": voice,
      "caption": caption,
  }


def _valid_audio_file(path: str) -> bool:
  return os.path.exists(path) and os.path.getsize(path) > 1024


async def _try_edge_tts_once(text: str, voice: str, path: str) -> None:
  if os.path.exists(path):
    os.remove(path)
  communicate = edge_tts.Communicate(text, voice)
  await asyncio.wait_for(communicate.save(path), timeout=45)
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
    tts = gTTS(text=text, lang="hi", slow=False)
    tts.save(path)
    return _valid_audio_file(path)
  except Exception:
    return False


async def make_audio(text: str, path: str = "voice.mp3") -> None:
  narration = clean_narration_text(text)
  voices = [
      "hi-IN-MadhurNeural",
      "hi-IN-SwaraNeural",
      "en-IN-PrabhatNeural",
      "en-IN-NeerjaNeural",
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


def popup_scale(t: float, start_t: float, end_t: float) -> float:
  if t < start_t or t > end_t:
    return 0.0
  local_t = t - start_t
  remain = end_t - t
  if local_t < 0.35:
    p = local_t / 0.35
    return min(1.08, 1.0 - math.exp(-7.5 * p) + 0.12 * math.sin(p * math.pi))
  if remain < 0.25:
    return max(0.0, remain / 0.25)
  return 1.0 + 0.025 * math.sin(local_t * 4.5)


def build_popup_card(
    top_text: str,
    main_text: str,
    bg_rgba: tuple[int, int, int, int],
    border_rgba: tuple[int, int, int, int],
    top_font: ImageFont.ImageFont,
    main_font: ImageFont.ImageFont,
    scale: float,
    tilt_deg: float,
) -> Image.Image | None:
  if scale <= 0.03:
    return None

  base_w, base_h = 520, 215
  card = Image.new("RGBA", (base_w, base_h), (0, 0, 0, 0))
  cdraw = ImageDraw.Draw(card)

  safe_rounded_rectangle(
      cdraw, 16, 18, base_w - 6, base_h - 4, radius=24, fill=(0, 0, 0, 115)
  )
  safe_rounded_rectangle(
      cdraw,
      10,
      10,
      base_w - 12,
      base_h - 10,
      radius=24,
      fill=bg_rgba,
      outline=border_rgba,
      width=3,
  )

  t_str = top_text.upper()[:18]
  m_str = main_text[:24]
  main_font = fit_font(cdraw, m_str, int(main_font.size), base_w - 60)
  tbw, _ = safe_text_size(cdraw, t_str, top_font)
  mbw, _ = safe_text_size(cdraw, m_str, main_font)

  draw_text(
      cdraw,
      ((base_w - tbw) // 2, 30),
      t_str,
      font=top_font,
      fill=(255, 245, 225, 255),
  )
  draw_text(
      cdraw,
      ((base_w - mbw) // 2, 86),
      m_str,
      font=main_font,
      fill=(255, 255, 255, 255),
  )

  sw = max(1, int(base_w * scale))
  sh = max(1, int(base_h * scale))
  scaled = card.resize((sw, sh), resample=Image.BICUBIC)
  return scaled.rotate(tilt_deg, resample=Image.BICUBIC, expand=True)


def draw_expressive_character(
    img: Image.Image, cx: int, cy: int, t: float, excited: bool
) -> Image.Image:
  layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
  draw = ImageDraw.Draw(layer)

  nod = int(math.sin(t * 3.0) * 5)
  head_cx = cx + int(math.sin(t * 1.8) * 4)
  head_cy = cy - 75 + nod

  draw.pieslice(
      (cx - 165, cy + 45, cx + 165, cy + 310),
      180,
      360,
      fill=(45, 52, 68, 255),
  )
  draw.polygon(
      [(cx - 56, cy + 62), (cx + 56, cy + 62), (cx, cy + 185)],
      fill=(217, 119, 6, 255),
  )

  draw.rectangle(
      (head_cx - 28, head_cy + 58, head_cx + 28, cy + 72),
      fill=(214, 154, 116, 255),
  )
  draw.ellipse(
      (head_cx - 86, head_cy - 88, head_cx + 86, head_cy + 72),
      fill=(226, 166, 126, 255),
      outline=(248, 200, 165, 140),
      width=2,
  )

  draw.pieslice(
      (head_cx - 90, head_cy - 96, head_cx + 90, head_cy - 12),
      180,
      360,
      fill=(28, 24, 22, 255),
  )

  blink_cycle = t % 3.1
  is_blinking = blink_cycle > 3.02
  eye_y = head_cy - 8
  left_ex = head_cx - 36
  right_ex = head_cx + 36

  brow_lift = -7 if excited and (int(t * 2) % 2 == 0) else -2
  draw.line(
      (
          left_ex - 20,
          eye_y - 22 + brow_lift,
          left_ex + 16,
          eye_y - 26 + brow_lift,
      ),
      fill=(28, 24, 22, 255),
      width=6,
  )
  draw.line(
      (
          right_ex - 16,
          eye_y - 26 + brow_lift,
          right_ex + 20,
          eye_y - 22 + brow_lift,
      ),
      fill=(28, 24, 22, 255),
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
          (ex - 4, eye_y - 10, ex + 2, eye_y - 4), fill=(251, 191, 36, 255)
      )

  mouth_y = head_cy + 34
  talk_phase = abs(math.sin(t * 8.8))
  if talk_phase > 0.35:
    mh = int(6 + talk_phase * 14)
    draw.ellipse(
        (head_cx - 18, mouth_y - mh // 2, head_cx + 18, mouth_y + mh // 2),
        fill=(153, 44, 48, 255),
        outline=(255, 215, 198, 255),
        width=2,
    )
  else:
    draw.arc(
        (head_cx - 24, mouth_y - 8, head_cx + 24, mouth_y + 14),
        10,
        170,
        fill=(48, 28, 24, 255),
        width=4,
    )

  return Image.alpha_composite(img.convert("RGBA"), layer).convert("RGB")


def render_story_frame(
    data: dict,
    t: float,
    duration: float = 20.0,
    width: int = 1080,
    height: int = 1920,
) -> np.ndarray:
  img = Image.new("RGB", (width, height), (20, 19, 17))

  glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  gdraw = ImageDraw.Draw(glow)
  gdraw.ellipse((170, 720, 910, 1480), fill=(180, 115, 42, 65))
  glow = glow.filter(ImageFilter.GaussianBlur(72))
  img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

  p_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  pdraw = ImageDraw.Draw(p_layer)
  rng = random.Random(77)
  for idx in range(28):
    px = rng.randint(60, width - 60)
    py_base = rng.randint(120, height - 140)
    py = int((py_base - t * (17 + (idx % 4) * 7)) % (height - 160)) + 80
    r = 2 + (idx % 3)
    alpha_val = 85 + (idx % 4) * 28
    pdraw.ellipse(
        (px - r, py - r, px + r, py + r), fill=(245, 195, 110, alpha_val)
    )
  img = Image.alpha_composite(img.convert("RGBA"), p_layer).convert("RGB")
  draw = ImageDraw.Draw(img)

  safe_rounded_rectangle(draw, 70, 120, width - 70, 129, radius=4, fill=(68, 62, 52))
  progress_w = int(70 + (width - 140) * min(1.0, t / duration))
  safe_rounded_rectangle(
      draw, 70, 120, max(85, progress_w), 129, radius=4, fill=(245, 185, 75)
  )

  tag_font = load_font(27)
  pill_font = load_font(33)
  hook_font = load_font(70)
  desk_font = load_font(32)
  pop_sm_font = load_font(28)
  pop_lg_font = load_font(44)

  badge = "AGENCY SPOTLIGHT"
  badge_w, _ = safe_text_size(draw, badge, tag_font)
  safe_rounded_rectangle(
      draw, 70, 158, 106 + badge_w, 204, radius=8, fill=(46, 39, 28)
  )
  draw_text(draw, (88, 166), badge, tag_font, (251, 191, 36))

  series_str = data["series_tag"].upper()[:28]
  series_font = fit_font(draw, series_str, 27, width - 70 - 130 - badge_w)
  stw, _ = safe_text_size(draw, series_str, series_font)
  draw_text(
      draw,
      (width - 70 - stw, 166),
      series_str,
      font=series_font,
      fill=(228, 214, 186),
  )

  pill_text = data["pill_cta"][:38]
  pw_txt, _ = safe_text_size(draw, pill_text, pill_font)
  pw = min(width - 110, pw_txt + 72)
  ph = 74
  px0 = (width - pw) // 2
  py0 = 232
  safe_rounded_rectangle(
      draw,
      px0,
      py0,
      px0 + pw,
      py0 + ph,
      radius=ph // 2,
      fill=(232, 188, 104),
      outline=(254, 240, 195),
      width=2,
  )
  draw_text(
      draw,
      (px0 + (pw - pw_txt) // 2, py0 + 16),
      pill_text,
      font=pill_font,
      fill=(26, 22, 16),
  )

  hook_text = data["hook_main"][:30]
  hook_font = fit_font(draw, hook_text, 70, width - 80)
  hw, _ = safe_text_size(draw, hook_text, hook_font)
  bob = int(math.sin(t * 2.4) * 5)
  draw_text(
      draw,
      (max(40, (width - hw) // 2), 348 + bob),
      hook_text,
      font=hook_font,
      fill=(252, 248, 240),
  )

  panel_x0, panel_y0, panel_x1, panel_y1 = 140, 585, 940, 1525
  safe_rounded_rectangle(
      draw,
      panel_x0,
      panel_y0,
      panel_x1,
      panel_y1,
      radius=24,
      fill=(42, 34, 27),
      outline=(104, 82, 58),
      width=3,
  )

  sign_text = data["desk_label"].upper()[:22]
  sw_txt, _ = safe_text_size(draw, sign_text, desk_font)
  sw = min(560, max(320, sw_txt + 64))
  sx0 = (width - sw) // 2
  safe_rounded_rectangle(
      draw, sx0, 628, sx0 + sw, 692, radius=12, fill=(180, 83, 9)
  )
  draw_text(
      draw,
      (sx0 + (sw - sw_txt) // 2, 642),
      sign_text,
      font=desk_font,
      fill=(255, 251, 235),
  )

  draw.rectangle((205, 845, 875, 860), fill=(118, 86, 56))
  safe_rounded_rectangle(draw, 245, 765, 365, 845, radius=10, fill=(38, 42, 48))
  draw.ellipse(
      (282, 782, 328, 828),
      fill=(24, 28, 34),
      outline=(245, 158, 11),
      width=4,
  )
  for i in range(4):
    bh = max(12, 26 + i * 16 + int(math.sin(t * 3 + i) * 5))
    bx = 640 + i * 48
    safe_rounded_rectangle(
        draw, bx, 845 - bh, bx + 32, 845, radius=5, fill=(245, 158, 11)
    )

  img = draw_expressive_character(
      img, cx=width // 2 + 75, cy=1055, t=t, excited=True
  )
  draw = ImageDraw.Draw(img)

  safe_rounded_rectangle(
      draw, 175, 1175, 905, 1212, radius=8, fill=(154, 110, 68)
  )
  safe_rounded_rectangle(
      draw,
      198,
      1212,
      882,
      1495,
      radius=14,
      fill=(112, 78, 46),
      outline=(86, 58, 34),
      width=3,
  )
  url_w, _ = safe_text_size(draw, WEBSITE_URL, desk_font)
  draw_text(
      draw,
      ((width - url_w) // 2, 1320),
      WEBSITE_URL,
      font=desk_font,
      fill=(254, 243, 199),
  )

  s1 = popup_scale(t, start_t=0.35, end_t=6.2)
  p1 = build_popup_card(
      top_text=data["popup_1_top"],
      main_text=data["popup_1_main"],
      bg_rgba=(217, 72, 48, 248),
      border_rgba=(254, 202, 202, 235),
      top_font=pop_sm_font,
      main_font=pop_lg_font,
      scale=s1,
      tilt_deg=-6.5,
  )

  s2 = popup_scale(t, start_t=5.8, end_t=duration + 1.0)
  p2 = build_popup_card(
      top_text=data["popup_2_top"],
      main_text=data["popup_2_main"],
      bg_rgba=(21, 128, 61, 248),
      border_rgba=(187, 247, 208, 235),
      top_font=pop_sm_font,
      main_font=pop_lg_font,
      scale=s2,
      tilt_deg=4.5,
  )

  base_rgba = img.convert("RGBA")
  if p1 is not None:
    base_rgba.alpha_composite(p1, (270, 1190 + bob))
  if p2 is not None:
    base_rgba.alpha_composite(p2, (270, 1190 - bob))

  return np.array(base_rgba.convert("RGB"))  # MoviePy ko numpy array chahiye


def cleanup_temp_files() -> None:
  for temp_path in glob.glob("*TEMP_MPY_*"):
    try:
      os.remove(temp_path)
    except OSError:
      pass


def make_video(
    data: dict,
    audio_path: str = "voice.mp3",
    out_path: str = "reel.mp4",
) -> None:
  if not _valid_audio_file(audio_path):
    raise RuntimeError(
        f"Audio file missing or invalid before video build: {audio_path}"
    )

  audio = AudioFileClip(audio_path)
  dur = max(4.0, float(audio.duration or 0.0) + 0.5)
  clip = VideoClip(lambda t: render_story_frame(data, t, dur), duration=dur)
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
  data = get_reel_content()
  asyncio.run(make_audio(data["voice"]))
  make_video(data)
  url = upload_to_github_release("reel.mp4")
  post_reel(url, data["caption"])


if __name__ == "__main__":
  main()

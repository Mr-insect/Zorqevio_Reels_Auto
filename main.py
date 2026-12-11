import asyncio
import json
import math
import os
import random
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


def load_font(size: int, bold: bool = False) -> ImageFont.ImageFont:
  font_paths = [
      (
          "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
          if bold
          else "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf"
      ),
      (
          "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
          if bold
          else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
      ),
      "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
      "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
  ]
  for path in font_paths:
    if os.path.exists(path):
      try:
        return ImageFont.truetype(path, size=size)
      except Exception:
        continue
  return ImageFont.load_default()


def safe_text_size(
    draw: ImageDraw.ImageDraw, text: str, font: ImageFont.ImageFont
) -> tuple[int, int]:
  try:
    bbox = draw.textbbox((0, 0), text, font=font)
    return max(1, bbox[2] - bbox[0]), max(1, bbox[3] - bbox[1])
  except Exception:
    w, h = draw.textsize(text, font=font)
    return max(1, w), max(1, h)


def get_reel_content() -> dict:
  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/"
      f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
  )
  prompt = (
      "Create a 22-second Instagram Reel story script in natural Hinglish"
      " (with Hindi words in Devanagari where punchy, like '₹1,80,000 उधार...')"
      " about business, tech, AI, scams, or cybersecurity.\n"
      "Return ONLY valid single-line JSON with exact keys:\n"
      '- "series_tag": short uppercase series tag like "ZORQEVIO FILES · Ep 1"\n'
      '- "pill_cta": short CTA like "Comment DEMO -> free guide"\n'
      '- "hook_main": punchy short hook max 5 words (e.g. "₹1,80,000 नुकसान...")\n'
      '- "shop_label": short label max 3 words (e.g. "ZORQEVIO DESK")\n'
      '- "badge_top": short uppercase tag 1-2 words (e.g. "ALERT" or "LOSS")\n'
      '- "badge_main": short bold stat/value max 2 words (e.g. "₹1,80,000")\n'
      '- "voice": 42-50 words engaging narration in Hinglish, no newlines\n'
      '- "caption": short hook line + 3 bullet lines starting with ✅ +'
      " callout + 5 hashtags, no unescaped double quotes"
  )
  payload = {
      "contents": [{"parts": [{"text": prompt}]}],
      "generationConfig": {"responseMimeType": "application/json"},
  }

  res = None
  for attempt in range(5):
    try:
      resp = requests.post(url, json=payload, timeout=35)
      res = resp.json()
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

  voice = str(data.get("voice", "")).strip()
  if not voice:
    voice = (
        "Ek chhoti si galti se ₹1,80,000 ka नुकसान ho sakta hai. "
        "Aaj hi apna security check aur backup complete karo taaki "
        "tumhara data aur paisa dono safe rahein."
    )

  caption = str(data.get("caption", "")).strip()
  if not caption:
    caption = (
        "Ek chhoti si laprwahi bada loss kara sakti hai!\n"
        "✅ Strong passwords aur 2FA on rakho\n"
        "✅ Suspicious links par click mat karo\n"
        "✅ Regular backup zaroor lo\n"
        "Comment GUIDE -> free checklist\n"
        "#CyberSecurity #AI #TechTips #DigitalSafety #Zorqevio"
    )

  return {
      "series_tag": str(data.get("series_tag", "ZORQEVIO FILES · Ep 1")).strip(),
      "pill_cta": str(data.get("pill_cta", "Comment GUIDE -> free guide")).strip(),
      "hook_main": str(data.get("hook_main", "₹1,80,000 नुकसान...")).strip(),
      "shop_label": str(data.get("shop_label", "ZORQEVIO DESK")).strip(),
      "badge_top": str(data.get("badge_top", "ALERT")).strip(),
      "badge_main": str(data.get("badge_main", "₹1,80,000")).strip(),
      "voice": voice,
      "caption": caption,
  }


async def make_audio(text: str, path: str = "voice.mp3") -> None:
  communicate = edge_tts.Communicate(text, "hi-IN-MadhurNeural")
  await communicate.save(path)


def render_story_frame(
    data: dict, t: float, width: int = 1080, height: int = 1920
) -> np.ndarray:
  img = Image.new("RGB", (width, height), (24, 23, 19))

  # Soft warm glow behind counter scene
  glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  ImageDraw.Draw(glow).ellipse((190, 760, 890, 1460), fill=(92, 62, 34, 65))
  glow = glow.filter(ImageFilter.GaussianBlur(70))
  img = Image.alpha_composite(img.convert("RGBA"), glow).convert("RGB")

  # Subtle floating particles
  p_layer = Image.new("RGBA", (width, height), (0, 0, 0, 0))
  pdraw = ImageDraw.Draw(p_layer)
  rng = random.Random(42)
  for idx in range(28):
    px = rng.randint(60, width - 60)
    py_base = rng.randint(120, height - 140)
    py = int((py_base - t * (16 + (idx % 4) * 7)) % (height - 160)) + 80
    r = 2 + (idx % 3)
    alpha_val = 95 + (idx % 4) * 30
    pdraw.ellipse(
        (px - r, py - r, px + r, py + r), fill=(235, 200, 120, alpha_val)
    )
  img = Image.alpha_composite(img.convert("RGBA"), p_layer).convert("RGB")
  draw = ImageDraw.Draw(img)

  # Top progress bar
  draw.rounded_rectangle(
      (70, 125, width - 70, 134), radius=4, fill=(75, 72, 62)
  )
  progress_w = int(70 + (width - 140) * min(1.0, t / 20.0))
  draw.rounded_rectangle(
      (70, 125, max(85, progress_w), 134), radius=4, fill=(224, 214, 182)
  )

  tag_font = load_font(28, bold=True)
  pill_font = load_font(34, bold=True)
  hook_font = load_font(76, bold=True)
  shop_font = load_font(34, bold=True)
  badge_sm_font = load_font(30, bold=True)
  badge_lg_font = load_font(54, bold=True)

  # Story tag + series title
  draw.rounded_rectangle((70, 165, 285, 212), radius=8, fill=(44, 41, 33))
  draw.text((88, 173), "EXAMPLE STORY", font=tag_font, fill=(235, 224, 190))

  series_str = data["series_tag"].upper()[:30]
  stw, _ = safe_text_size(draw, series_str, tag_font)
  draw.text(
      (width - 70 - stw, 173),
      series_str,
      font=tag_font,
      fill=(215, 205, 175),
  )

  # Top CTA pill bar
  pill_text = data["pill_cta"][:40]
  pw_txt, _ = safe_text_size(draw, pill_text, pill_font)
  pw = min(width - 120, pw_txt + 72)
  ph = 76
  px0 = (width - pw) // 2
  py0 = 242
  draw.rounded_rectangle(
      (px0, py0, px0 + pw, py0 + ph),
      radius=ph // 2,
      fill=(212, 192, 138),
      outline=(240, 224, 176),
      width=2,
  )
  draw.text(
      (px0 + (pw - pw_txt) // 2, py0 + 16),
      pill_text,
      font=pill_font,
      fill=(28, 25, 18),
  )

  # Main Hook line
  hook_text = data["hook_main"][:32]
  hw, _ = safe_text_size(draw, hook_text, hook_font)
  bob = int(math.sin(t * 2.4) * 5)
  draw.text(
      (max(40, (width - hw) // 2), 365 + bob),
      hook_text,
      font=hook_font,
      fill=(252, 250, 242),
  )

  # Illustrated shop / desk background panel
  panel_x0, panel_y0, panel_x1, panel_y1 = 155, 620, 925, 1520
  draw.rounded_rectangle(
      (panel_x0, panel_y0, panel_x1, panel_y1),
      radius=20,
      fill=(58, 45, 34),
      outline=(92, 74, 56),
      width=3,
  )

  # Sign board
  sign_text = data["shop_label"].upper()[:22]
  sw_txt, _ = safe_text_size(draw, sign_text, shop_font)
  sw = min(640, max(320, sw_txt + 64))
  sx0 = (width - sw) // 2
  draw.rounded_rectangle(
      (sx0, 675, sx0 + sw, 742), radius=10, fill=(38, 86, 138)
  )
  draw.text(
      (sx0 + (sw - sw_txt) // 2, 690),
      sign_text,
      font=shop_font,
      fill=(245, 250, 255),
  )

  # Shelves & items
  box_colors = [
      (188, 146, 104),
      (225, 225, 225),
      (176, 134, 94),
      (235, 185, 55),
      (65, 125, 205),
  ]
  for shelf_y in (820, 935):
    draw.rectangle((210, shelf_y, 870, shelf_y + 14), fill=(116, 84, 56))
    for i in range(5):
      bx = 240 + i * 125
      draw.rounded_rectangle(
          (bx, shelf_y - 68, bx + 86, shelf_y),
          radius=6,
          fill=box_colors[i % len(box_colors)],
      )

  # Illustrated character behind counter
  char_bob = int(math.sin(t * 2.0) * 4)
  cx = width // 2 + 35
  cy = 965 + char_bob

  draw.pieslice(
      (cx - 145, cy + 75, cx + 145, cy + 320),
      180,
      360,
      fill=(242, 244, 248),
  )
  draw.polygon(
      [(cx - 48, cy + 92), (cx + 48, cy + 92), (cx, cy + 205)],
      fill=(42, 86, 148),
  )
  draw.rectangle((cx - 28, cy + 45, cx + 28, cy + 98), fill=(214, 152, 112))
  draw.ellipse((cx - 82, cy - 82, cx + 82, cy + 68), fill=(224, 162, 120))
  draw.pieslice(
      (cx - 84, cy - 88, cx + 84, cy - 18), 180, 360, fill=(32, 28, 26)
  )
  draw.ellipse((cx - 34, cy + 12, cx + 34, cy + 30), fill=(32, 28, 26))
  draw.ellipse((cx - 42, cy - 22, cx - 22, cy - 2), fill=(25, 22, 20))
  draw.ellipse((cx + 22, cy - 22, cx + 42, cy - 2), fill=(25, 22, 20))
  draw.line((cx - 48, cy - 34, cx - 18, cy - 30), fill=(32, 28, 26), width=5)
  draw.line((cx + 18, cy - 30, cx + 48, cy - 34), fill=(32, 28, 26), width=5)

  # Foreground counter
  draw.rectangle((185, 1140, 895, 1175), fill=(154, 110, 68))
  draw.rectangle((205, 1175, 875, 1495), fill=(118, 82, 48))
  for p in range(4):
    px = 232 + p * 162
    draw.rectangle(
        (px, 1205, px + 126, 1465),
        outline=(92, 62, 35),
        width=4,
        fill=(108, 74, 42),
    )

  # Tilted callout card on the left
  card = Image.new("RGBA", (470, 210), (0, 0, 0, 0))
  cdraw = ImageDraw.Draw(card)
  cdraw.rounded_rectangle(
      (10, 10, 460, 200),
      radius=22,
      fill=(218, 82, 52, 255),
      outline=(255, 175, 145, 220),
      width=3,
  )
  top_txt = data["badge_top"].upper()[:18]
  main_txt = data["badge_main"][:15]
  tbw, _ = safe_text_size(cdraw, top_txt, badge_sm_font)
  mbw, _ = safe_text_size(cdraw, main_txt, badge_lg_font)
  cdraw.text(
      ((470 - tbw) // 2, 28),
      top_txt,
      font=badge_sm_font,
      fill=(255, 235, 225),
  )
  cdraw.text(
      ((470 - mbw) // 2, 82),
      main_txt,
      font=badge_lg_font,
      fill=(255, 255, 255),
  )

  angle = -7.5 + math.sin(t * 2.2) * 1.5
  rotated_card = card.rotate(angle, resample=Image.BICUBIC, expand=True)
  base_rgba = img.convert("RGBA")
  base_rgba.alpha_composite(rotated_card, (120, 880 + bob))
  return base_rgba.convert("RGB")


def make_video(
    data: dict,
    audio_path: str = "voice.mp3",
    out_path: str = "reel.mp4",
) -> None:
  audio = AudioFileClip(audio_path)
  dur = max(4.0, audio.duration + 0.5)
  clip = VideoClip(lambda t: render_story_frame(data, t), duration=dur)
  final_video = clip.set_audio(audio)
  final_video.write_videofile(
      out_path,
      fps=24,
      codec="libx264",
      audio_codec="aac",
      logger=None,
  )
  audio.close()
  clip.close()
  final_video.close()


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
    release = rel_res.json()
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
    release = create_res.json()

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

  download_url = up_res.json().get("browser_download_url", "").strip()
  if not download_url.startswith("https://"):
    raise RuntimeError(f"Invalid browser_download_url: {up_res.text[:200]}")
  return download_url


def post_reel(video_url: str, caption: str) -> None:
  api = f"https://graph.facebook.com/v21.0/{IG_USER_ID}"

  create_res = requests.post(
      f"{api}/media",
      data={
          "media_type": "REELS",
          "video_url": video_url,
          "caption": caption,
          "access_token": IG_ACCESS_TOKEN,
      },
      timeout=60,
  ).json()

  if "id" not in create_res:
    raise RuntimeError(f"Container creation failed: {create_res}")

  container_id = create_res["id"]

  for _ in range(24):
    time.sleep(10)
    status_res = requests.get(
        f"https://graph.facebook.com/v21.0/{container_id}",
        params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
        timeout=30,
    ).json()
    status = status_res.get("status_code")
    if status == "FINISHED":
      break
    if status == "ERROR":
      raise RuntimeError(f"Instagram video processing error: {status_res}")

  publish_res = requests.post(
      f"{api}/media_publish",
      data={"creation_id": container_id, "access_token": IG_ACCESS_TOKEN},
      timeout=60,
  ).json()

  if "id" not in publish_res:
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

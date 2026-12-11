import asyncio
import json
import os
import time
import edge_tts
from moviepy.editor import AudioFileClip, ColorClip, CompositeVideoClip, TextClip
import requests


def get_secret(name: str) -> str:
  val = os.environ.get(name, "").strip()
  if not val:
    raise RuntimeError(f"Missing or empty GitHub secret: {name}")
  return val


GEMINI_API_KEY = get_secret("GEMINI_API_KEY")
IG_USER_ID = get_secret("IG_USER_ID")
IG_ACCESS_TOKEN = get_secret("IG_ACCESS_TOKEN")


def get_reel_content() -> dict:
  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent"
      f"?key={GEMINI_API_KEY}"
  )
  prompt = (
      "Write a 20-second Instagram Reel script in Hinglish about tech, AI, or"
      " cybersecurity. Return ONLY valid single-line JSON with keys: "
      '"hook" (max 6 words), "voice" (40-50 words, no newlines), "caption"'
      ' (short caption + 5 hashtags, no newlines). Do not use unescaped double'
      " quotes inside values."
  )
  res = requests.post(
      url,
      json={
          "contents": [{"parts": [{"text": prompt}]}],
          "generationConfig": {"responseMimeType": "application/json"},
      },
      timeout=30,
  ).json()

  try:
    raw_text = res["candidates"][0]["content"]["parts"][0]["text"].strip()
  except (KeyError, IndexError):
    raise RuntimeError(f"Gemini API error: {res}")

  start = raw_text.find("{")
  end = raw_text.rfind("}") + 1
  if start == -1 or end == 0:
    raise RuntimeError(f"Invalid JSON returned by Gemini: {raw_text}")

  json_str = raw_text[start:end]
  try:
    return json.loads(json_str)
  except json.JSONDecodeError:
    cleaned = json_str.replace("\r\n", " ").replace("\n", " ")
    try:
      return json.loads(cleaned)
    except json.JSONDecodeError as exc:
      raise RuntimeError(
          f"Invalid JSON returned by Gemini: {raw_text}"
      ) from exc


async def make_audio(text: str, path: str = "voice.mp3") -> None:
  communicate = edge_tts.Communicate(text, "en-IN-PrabhatNeural")
  await communicate.save(path)


def build_text_clip(
    text: str,
    fontsize: int,
    color: str,
    size: tuple,
    pos: tuple,
    duration: float,
) -> TextClip:
  for font_name in ["DejaVu-Sans-Bold", "DejaVu-Sans", None]:
    try:
      kwargs = {
          "fontsize": fontsize,
          "color": color,
          "size": size,
          "method": "caption",
      }
      if font_name:
        kwargs["font"] = font_name
      return TextClip(text, **kwargs).set_position(pos).set_duration(duration)
    except Exception:
      continue
  raise RuntimeError("Failed to create TextClip with ImageMagick")


def make_video(
    hook: str,
    voice: str,
    audio_path: str = "voice.mp3",
    out_path: str = "reel.mp4",
) -> None:
  audio = AudioFileClip(audio_path)
  dur = audio.duration + 0.4

  bg = ColorClip(size=(1080, 1920), color=(15, 23, 42), duration=dur)
  hook_txt = build_text_clip(
      text=hook.upper(),
      fontsize=64,
      color="#38BDF8",
      size=(920, None),
      pos=("center", 320),
      duration=dur,
  )
  body_txt = build_text_clip(
      text=voice,
      fontsize=48,
      color="white",
      size=(900, None),
      pos=("center", 760),
      duration=dur,
  )

  final_video = CompositeVideoClip([bg, hook_txt, body_txt]).set_audio(audio)
  final_video.write_videofile(
      out_path, fps=24, codec="libx264", audio_codec="aac"
  )


def upload_video_free(path: str = "reel.mp4") -> str:
  with open(path, "rb") as f:
    res = requests.post(
        "https://litterbox.catbox.moe/resources/internals/api.php",
        data={"reqtype": "fileupload", "time": "1h"},
        files={"fileToUpload": ("reel.mp4", f, "video/mp4")},
        timeout=60,
    )
  video_url = res.text.strip()
  if not video_url.startswith("https://"):
    raise RuntimeError(f"Free video upload failed: {video_url}")
  return video_url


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
  ).json()

  if "id" not in create_res:
    raise RuntimeError(f"Container creation failed: {create_res}")

  container_id = create_res["id"]

  for _ in range(20):
    time.sleep(10)
    status_res = requests.get(
        f"https://graph.facebook.com/v21.0/{container_id}",
        params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
    ).json()
    status = status_res.get("status_code")
    if status == "FINISHED":
      break
    if status == "ERROR":
      raise RuntimeError(f"Instagram video processing error: {status_res}")

  publish_res = requests.post(
      f"{api}/media_publish",
      data={"creation_id": container_id, "access_token": IG_ACCESS_TOKEN},
  ).json()

  if "id" not in publish_res:
    raise RuntimeError(f"Reel publish failed: {publish_res}")

  print("POSTED:", publish_res)


def main() -> None:
  data = get_reel_content()
  asyncio.run(make_audio(data["voice"]))
  make_video(data["hook"], data["voice"])
  url = upload_video_free("reel.mp4")
  post_reel(url, data["caption"])


if __name__ == "__main__":
  main()

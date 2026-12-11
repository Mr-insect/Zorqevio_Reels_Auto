import asyncio
import json
import os
import time
import anthropic
import cloudinary
import cloudinary.uploader
import edge_tts
from moviepy.editor import AudioFileClip, ColorClip, CompositeVideoClip, TextClip
import requests


def get_secret(name: str) -> str:
  val = os.environ.get(name, "").strip()
  if not val:
    raise RuntimeError(f"Missing or empty GitHub secret: {name}")
  return val


ANTHROPIC_API_KEY = get_secret("ANTHROPIC_API_KEY")
IG_USER_ID = get_secret("IG_USER_ID")
IG_ACCESS_TOKEN = get_secret("IG_ACCESS_TOKEN")

CLOUDINARY_CLOUD_NAME = get_secret("CLOUDINARY_CLOUD_NAME")
CLOUDINARY_API_KEY = get_secret("CLOUDINARY_API_KEY")
CLOUDINARY_API_SECRET = get_secret("CLOUDINARY_API_SECRET")

cloudinary.config(
    cloud_name=CLOUDINARY_CLOUD_NAME,
    api_key=CLOUDINARY_API_KEY,
    api_secret=CLOUDINARY_API_SECRET,
    secure=True,
)


def get_reel_content() -> dict:
  client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)
  res = client.messages.create(
      model="claude-3-5-haiku-latest",
      max_tokens=350,
      messages=[{
          "role": "user",
          "content": (
              "Write a 20-second Instagram Reel script in Hinglish about tech,"
              " AI, or cybersecurity. Return ONLY valid JSON with keys:"
              ' "hook" (max 6 words), "voice" (40-50 words), "caption" (short'
              " caption + 5 hashtags)."
          ),
      }],
  )
  raw_text = res.content[0].text.strip()
  start = raw_text.find("{")
  end = raw_text.rfind("}") + 1
  if start == -1 or end == 0:
    raise RuntimeError(f"Invalid JSON returned by Claude: {raw_text}")
  return json.loads(raw_text[start:end])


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


def upload_video(path: str = "reel.mp4") -> tuple[str, str]:
  up = cloudinary.uploader.upload(path, resource_type="video")
  return up["secure_url"], up["public_id"]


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
  url, pid = upload_video("reel.mp4")
  try:
    post_reel(url, data["caption"])
  finally:
    cloudinary.uploader.destroy(pid, resource_type="video")


if __name__ == "__main__":
  main()

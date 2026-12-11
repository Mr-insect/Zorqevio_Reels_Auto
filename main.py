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

ANTHROPIC_API_KEY = os.environ["ANTHROPIC_API_KEY"]
IG_USER_ID = os.environ["IG_USER_ID"]
IG_ACCESS_TOKEN = os.environ["IG_ACCESS_TOKEN"]

cloudinary.config(
    cloud_name=os.environ["CLOUDINARY_CLOUD_NAME"],
    api_key=os.environ["CLOUDINARY_API_KEY"],
    api_secret=os.environ["CLOUDINARY_API_SECRET"],
    secure=True,
)


def get_reel_content():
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
  text = res.content[0].text.strip()
  return json.loads(text[text.find("{") : text.rfind("}") + 1])


async def make_audio(text, path="voice.mp3"):
  await edge_tts.Communicate(text, "en-IN-PrabhatNeural").save(path)


def make_video(hook, voice, audio_path="voice.mp3", out_path="reel.mp4"):
  audio = AudioFileClip(audio_path)
  dur = audio.duration + 0.4
  bg = ColorClip(size=(1080, 1920), color=(15, 23, 42), duration=dur)
  hook_txt = (
      TextClip(
          hook.upper(),
          fontsize=64,
          color="#38BDF8",
          font="DejaVu-Sans-Bold",
          size=(920, None),
          method="caption",
      )
      .set_position(("center", 320))
      .set_duration(dur)
  )
  body_txt = (
      TextClip(
          voice,
          fontsize=48,
          color="white",
          font="DejaVu-Sans",
          size=(900, None),
          method="caption",
      )
      .set_position(("center", 760))
      .set_duration(dur)
  )
  CompositeVideoClip([bg, hook_txt, body_txt]).set_audio(audio).write_videofile(
      out_path, fps=24, codec="libx264", audio_codec="aac"
  )


def upload_video(path="reel.mp4"):
  up = cloudinary.uploader.upload(path, resource_type="video")
  return up["secure_url"], up["public_id"]


def post_reel(video_url, caption):
  api = f"https://graph.facebook.com/v21.0/{IG_USER_ID}"
  r = requests.post(
      f"{api}/media",
      data={
          "media_type": "REELS",
          "video_url": video_url,
          "caption": caption,
          "access_token": IG_ACCESS_TOKEN,
      },
  ).json()
  cid = r["id"]

  for _ in range(15):
    time.sleep(10)
    st = requests.get(
        f"https://graph.facebook.com/v21.0/{cid}",
        params={"fields": "status_code", "access_token": IG_ACCESS_TOKEN},
    ).json().get("status_code")
    if st == "FINISHED":
      break
    if st == "ERROR":
      raise RuntimeError("Instagram video processing failed")

  pub = requests.post(
      f"{api}/media_publish",
      data={"creation_id": cid, "access_token": IG_ACCESS_TOKEN},
  ).json()
  print("POSTED:", pub)


if __name__ == "__main__":
  data = get_reel_content()
  asyncio.run(make_audio(data["voice"]))
  make_video(data["hook"], data["voice"])
  url, pid = upload_video()
  try:
    post_reel(url, data["caption"])
  finally:
    cloudinary.uploader.destroy(pid, resource_type="video")
import asyncio
import json
import os
import re
import time
import edge_tts
from moviepy.editor import AudioFileClip, ColorClip, CompositeVideoClip, TextClip
import requests


def get_secret(name: str) -> str:
  val = os.environ.get(name, "").strip()
  if not val:
    raise RuntimeError(f"Missing or empty environment variable/secret: {name}")
  return val


GEMINI_API_KEY = get_secret("GEMINI_API_KEY")
IG_USER_ID = get_secret("IG_USER_ID")
IG_ACCESS_TOKEN = get_secret("IG_ACCESS_TOKEN")


def get_reel_content() -> dict:
  url = (
      "https://generativelanguage.googleapis.com/v1beta/models/"
      f"gemini-3.5-flash-lite:generateContent?key={GEMINI_API_KEY}"
  )
  prompt = (
      "Write a 20-second Instagram Reel script in Hinglish about tech, AI, or"
      " cybersecurity. Return ONLY valid single-line JSON with keys: "
      '"hook" (max 6 words), "voice" (40-50 words, no newlines), "caption"'
      ' (short caption + 5 hashtags, no newlines). Do not use unescaped double'
      " quotes inside values."
  )
  payload = {
      "contents": [{"parts": [{"text": prompt}]}],
      "generationConfig": {"responseMimeType": "application/json"},
  }

  res = None
  for attempt in range(4):
    try:
      resp = requests.post(url, json=payload, timeout=30)
      res = resp.json()
    except Exception as exc:
      if attempt == 3:
        raise RuntimeError(f"Gemini request failed after retries: {exc}") from exc
      time.sleep(3 * (attempt + 1))
      continue

    if isinstance(res, dict) and "candidates" in res and res["candidates"]:
      break

    err_code = res.get("error", {}).get("code") if isinstance(res, dict) else None
    if err_code in (429, 500, 502, 503, 504) and attempt < 3:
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


def upload_video_free(path: str = "reel.mp4") -> str:
  errors = []

  try:
    return upload_to_github_release(path)
  except Exception as exc:
    errors.append(f"GH Release: {exc}")

  headers = {
      "User-Agent": (
          "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
      ),
  }

  try:
    with open(path, "rb") as f:
      res = requests.post(
          "https://tmpfiles.org/api/v1/upload",
          files={"file": ("reel.mp4", f, "video/mp4")},
          headers=headers,
          timeout=60,
      )
    if res.status_code == 200:
      page_url = res.json().get("data", {}).get("url", "")
      if page_url:
        direct_url = page_url.replace("tmpfiles.org/", "tmpfiles.org/dl/", 1)
        if direct_url.startswith("https://"):
          return direct_url
    errors.append(f"tmpfiles ({res.status_code}): {res.text[:150]}")
  except Exception as exc:
    errors.append(f"tmpfiles exc: {exc}")

  try:
    with open(path, "rb") as f:
      res = requests.put(
          "https://bashupload.com/reel.mp4",
          data=f,
          headers=headers,
          timeout=60,
      )
    match = re.search(r"https://bashupload\.com/reel\.mp4\S*", res.text)
    if res.status_code == 200 and match:
      return match.group(0).strip()
    errors.append(f"bashupload ({res.status_code}): {res.text[:150]}")
  except Exception as exc:
    errors.append(f"bashupload exc: {exc}")

  raise RuntimeError("Video upload failed -> " + " | ".join(errors))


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

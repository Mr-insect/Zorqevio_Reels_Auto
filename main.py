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

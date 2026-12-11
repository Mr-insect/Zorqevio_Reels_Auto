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

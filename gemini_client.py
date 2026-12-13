"""Minimal Gemini REST client used by cloud.py and attack_strong.py.

The API key is read from the environment variable GEMINI_API_KEY
(or from a local .env file next to this script, which is git-ignored).

Retry policy (same as the one used for the published numbers):
  - HTTP 429 (rate limit): wait 20 s, retry once
  - HTTP 503 (overloaded): wait 3 s, retry once
  - anything else: give up on that model and try the next one in `models`
"""
import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models"


def _key():
    k = os.environ.get("GEMINI_API_KEY")
    if k:
        return k.strip()
    env = Path(__file__).with_name(".env")
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if line.startswith("GEMINI_API_KEY="):
                return line.split("=", 1)[1].strip().strip('"')
    raise RuntimeError("GEMINI_API_KEY is not set (environment variable or .env)")


def _call(model, prompt, key, temperature, max_tokens, timeout):
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
    }).encode()
    req = urllib.request.Request(
        f"{ENDPOINT}/{model}:generateContent",
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    d = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode())
    cands = d.get("candidates") or []
    if not cands:
        return ""
    return "".join(p.get("text", "") for p in (cands[0].get("content") or {}).get("parts", []))


def ask(prompt, models, temperature=0.0, max_tokens=8192, timeout=240, retries=1):
    """Return the text of the first model that answers. Raise RuntimeError if none does."""
    key = _key()
    why = []
    for m in models:
        for attempt in range(retries + 1):
            try:
                t = _call(m, prompt, key, temperature, max_tokens, timeout)
            except urllib.error.HTTPError as e:
                why.append(f"{m}=HTTP{e.code}")
                if e.code == 429 and attempt < retries:
                    time.sleep(20)
                    continue
                if e.code == 503 and attempt < retries:
                    time.sleep(3)
                    continue
                break
            except Exception as e:
                why.append(f"{m}={type(e).__name__}")
                break
            if not t.strip():
                why.append(f"{m}=empty")
                break
            return t
    raise RuntimeError("no Gemini model answered: " + ", ".join(why))

"""Run from backend/:  python -m scripts.check_gemini"""

import asyncio
import sys

from google import genai
from google.genai.errors import APIError

from app.config import get_settings


async def main() -> int:
    s = get_settings()
    key = s.gemini_api_key.get_secret_value()
    if not key:
        print("GEMINI_API_KEY is not set (check backend/.env)")
        return 1
    client = genai.Client(api_key=key)

    print("Flash-family models visible to this key:")
    try:
        async for m in await client.aio.models.list():
            if "flash" in (m.name or "") and "generateContent" in (m.supported_actions or []):
                print("  ", m.name)
    except APIError as exc:
        print("  list failed:", type(exc).__name__, str(exc)[:200])

    print("\nConfigured models:")
    for model in (s.gemini_primary_model, s.gemini_fallback_model):
        try:
            r = await asyncio.wait_for(
                client.aio.models.generate_content(model=model, contents="Reply with the word OK"),
                timeout=20,
            )
            print(f"  {model}: OK -> {(r.text or '').strip()[:40]!r}")
        except APIError as exc:
            code = getattr(exc, "code", "")
            print(f"  {model}: FAILED {type(exc).__name__} {code} {str(exc)[:160]}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
#!/usr/bin/env python3
"""
yt2md.py — Pull a YouTube video's transcript + metadata,
send it to OpenAI, and save a clean themed Markdown file.

Usage:
    python yt2md.py <youtube_url> [--lang en] [--model gpt-4o] [--out ./notes]
"""

import argparse
import os
import re
import sys
import tempfile
import textwrap
import time
from pathlib import Path

# ── load .env if present ─────────────────────────────────────────────────────
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    sys.exit("Missing python-dotenv.  Run: pip install python-dotenv")

# ── third-party (pip install yt-dlp youtube-transcript-api openai) ──────────
try:
    import yt_dlp
except ImportError:
    sys.exit("Missing yt-dlp.  Run: pip install yt-dlp")

try:
    from youtube_transcript_api import YouTubeTranscriptApi, NoTranscriptFound, TranscriptsDisabled
except ImportError:
    sys.exit("Missing youtube-transcript-api.  Run: pip install youtube-transcript-api")

try:
    from openai import OpenAI
except ImportError:
    sys.exit("Missing openai.  Run: pip install openai")


# ── language code normalization ──────────────────────────────────────────────
# Maps user-friendly aliases → BCP-47 codes YouTube actually uses
LANG_ALIASES = {
    "ua": "uk",   # Ukrainian
    "cn": "zh",   # Chinese (Simplified)
    "jp": "ja",   # Japanese
    "kr": "ko",   # Korean
    "br": "pt",   # Brazilian Portuguese
    "cz": "cs",   # Czech
}

def normalize_lang(lang: str) -> str:
    code = lang.lower().strip()
    return LANG_ALIASES.get(code, code)


# ── helpers ──────────────────────────────────────────────────────────────────

def extract_video_id(url: str) -> str:
    patterns = [
        r"(?:v=|youtu\.be/|embed/|shorts/)([A-Za-z0-9_-]{11})",
    ]
    for p in patterns:
        m = re.search(p, url)
        if m:
            return m.group(1)
    sys.exit(f"Could not extract video ID from: {url}")


def fetch_metadata(url: str) -> dict:
    opts = {"quiet": True, "no_warnings": True, "skip_download": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    return {
        "title": info.get("title", ""),
        "channel": info.get("uploader", ""),
        "upload_date": info.get("upload_date", ""),   # YYYYMMDD
        "duration": info.get("duration", 0),
        "description": (info.get("description") or "").strip(),
        "url": url,
    }


def fetch_transcript(video_id: str, lang: str) -> tuple[str, str]:
    """Returns (transcript_text, actual_language_code)."""
    api = YouTubeTranscriptApi()
    fetched = None
    actual_lang = lang

    try:
        fetched = api.fetch(video_id, languages=[lang, "en"])
        actual_lang = lang
    except NoTranscriptFound:
        # Fall back: try every available transcript, prefer generated ones
        try:
            listing = api.list(video_id)
            available = list(listing)
            print(f"[warn] No '{lang}' transcript. Available: {[t.language_code for t in available]}")
            # prefer manual over generated if exists, else take first available
            transcript_obj = listing.find_generated_transcript(
                [t.language_code for t in available]
            )
            fetched = transcript_obj.fetch()
            actual_lang = transcript_obj.language_code
        except Exception as e:
            print(f"[warn] Could not fetch any transcript: {e}")
            return "", ""
    except TranscriptsDisabled:
        print("[warn] Transcripts are disabled — using description only.")
        return "", ""

    lines = []
    for seg in fetched:
        text = (seg.text if hasattr(seg, "text") else seg.get("text", ""))
        text = text.replace("\n", " ").strip()
        if text:
            lines.append(text)
    return " ".join(lines), actual_lang


def whisper_transcribe(url: str, lang: str, whisper_model_size: str) -> tuple[str, str]:
    """Download audio with yt-dlp and transcribe locally with openai-whisper."""
    try:
        import whisper as local_whisper
    except ImportError:
        sys.exit("Missing openai-whisper.  Run: pip install openai-whisper")

    with tempfile.TemporaryDirectory() as tmp:
        audio_path = os.path.join(tmp, "audio.m4a")
        opts = {
            "quiet": True,
            "no_warnings": True,
            "format": "bestaudio[ext=m4a]/bestaudio",
            "outtmpl": audio_path,
        }
        print("[info] Downloading audio …")
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.download([url])

        candidates = list(Path(tmp).glob("audio*"))
        if not candidates:
            sys.exit("[error] Audio download failed")
        actual = str(candidates[0])

        size_mb = os.path.getsize(actual) / 1_048_576
        print(f"[info] Audio: {size_mb:.1f} MB — loading Whisper model '{whisper_model_size}' …")
        model = local_whisper.load_model(whisper_model_size)

        print("[info] Transcribing locally …")
        result = model.transcribe(actual, language=lang)
        return result["text"].strip(), lang


def slugify(text: str, max_len: int = 60) -> str:
    text = text.lower()
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"[\s_]+", "-", text).strip("-")
    return text[:max_len]


SYSTEM_PROMPT = textwrap.dedent("""\
    You are an expert note-taker, linguist, and technical writer.
    You receive raw YouTube transcript text (possibly auto-generated and noisy) plus video metadata.

    TRANSCRIPT QUALITY WARNING:
    Auto-generated transcripts often contain severe speech-to-text errors: mangled words, missing
    punctuation, wrong transliterations, run-on sentences, garbled proper nouns.
    Your job is to RECONSTRUCT the speaker's actual intended meaning from context.
    Treat it like a damaged document — piece together the real content from what you can read.

    YOUR JOB:
    1. Identify the main THEMES (up to 5) and write a descriptive title in English.
    2. Produce a COMPLETE, dense Markdown document. Do NOT summarize or skip anything —
       capture EVERY piece of information: all rules, all examples, all exceptions, all vocabulary,
       all exercises, all nuances the speaker explained.
    3. Structure:
       - HTML comment slug on line 1: <!-- slug: your-chosen-slug -->
       - # Title (English)
       - One-paragraph executive summary
       - ## and ### sections covering every topic discussed
       - Tables for grammar rules, vocabulary lists, conjugations, comparisons
       - All examples from the video with translations if relevant
       - Bold key terms on first use
       - ## Key Takeaways at the end (bullet list)
       - ## Source footer with YouTube URL and upload date
    4. Clean all noise: remove [Music], [Applause], filler sounds, broken fragments.
       But keep ALL factual content, grammar explanations, examples, and vocabulary.
    5. Do NOT invent anything not in the source. Do NOT skip or compress real content.
    6. Slug: ≤ 60 chars, lowercase, hyphen-separated English words.
""")


def ask_openai(meta: dict, transcript: str, transcript_lang: str, model: str, client: OpenAI, clean_transcript: bool = False) -> str:
    date_fmt = ""
    if meta["upload_date"]:
        d = meta["upload_date"]
        date_fmt = f"{d[:4]}-{d[4:6]}-{d[6:]}"

    if clean_transcript:
        lang_note = f"Whisper transcription, language: {transcript_lang} — high quality, trust it fully"
    elif transcript_lang:
        lang_note = f"YouTube auto-generated captions, language: {transcript_lang} — MAY CONTAIN HEAVY STT ERRORS, reconstruct meaning from context"
    else:
        lang_note = "unavailable"

    user_content = textwrap.dedent(f"""\
        ## Video Metadata
        - Title: {meta['title']}
        - Channel: {meta['channel']}
        - Upload date: {date_fmt}
        - Duration: {meta['duration']} seconds
        - URL: {meta['url']}

        ## Description
        {meta['description'] or '(no description)'}

        ## Transcript ({lang_note})
        {transcript or '(no transcript available)'}
    """)

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        temperature=0.3,
    )
    return response.choices[0].message.content


def save_markdown(content: str, out_dir: Path, fallback_title: str) -> Path:
    # extract slug from first line comment if present
    slug = None
    first_line = content.split("\n", 1)[0].strip()
    m = re.search(r"<!--\s*slug:\s*([\w-]+)\s*-->", first_line)
    if m:
        slug = m.group(1)
        # strip the comment line from content
        content = content.split("\n", 1)[1].lstrip("\n")

    if not slug:
        slug = slugify(fallback_title) or "youtube-notes"

    out_dir.mkdir(parents=True, exist_ok=True)
    filepath = out_dir / f"{slug}.md"

    # avoid overwriting existing file
    counter = 1
    while filepath.exists():
        filepath = out_dir / f"{slug}-{counter}.md"
        counter += 1

    filepath.write_text(content, encoding="utf-8")
    return filepath


# ── main ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Convert a YouTube video to a themed Markdown note via OpenAI."
    )
    parser.add_argument("url", nargs="?", help="YouTube video URL")
    parser.add_argument("--lang", default="en", help="Preferred transcript language (default: en)")
    parser.add_argument("--model", default=None, help="Model name (default: gpt-4o or first available)")
    parser.add_argument("--out", default="./notes", help="Output directory (default: ./notes)")
    parser.add_argument(
        "--base-url",
        default=None,
        help="Custom API base URL, e.g. http://192.168.1.10:11434/v1 (overrides OPENAI_BASE_URL)",
    )
    parser.add_argument("--list-models", action="store_true", help="List models available on the gateway and exit")
    parser.add_argument(
        "--whisper", action="store_true",
        help="Transcribe locally with openai-whisper instead of YouTube auto-captions",
    )
    parser.add_argument(
        "--whisper-model", default="small",
        help="Local Whisper model size: tiny/base/small/medium/large (default: small)",
    )
    args = parser.parse_args()

    api_key = os.environ.get("OPENAI_API_KEY", "local")
    base_url = args.base_url or os.environ.get("OPENAI_BASE_URL")

    client_kwargs = {"api_key": api_key}
    if base_url:
        client_kwargs["base_url"] = base_url

    client = OpenAI(**client_kwargs)

    if args.list_models:
        try:
            models = client.models.list()
            ids = sorted(m.id for m in models.data)
            print(f"Models available at {base_url or 'api.openai.com'}:")
            for mid in ids:
                print(f"  {mid}")
        except Exception as e:
            sys.exit(f"[error] Could not fetch models: {e}")
        sys.exit(0)

    if not args.url:
        parser.error("url is required unless --list-models is used")

    # zsh glob-escapes ? and = as \? and \= — strip those backslashes
    url = re.sub(r"\\([?=&#+])", r"\1", args.url)

    if base_url:
        print(f"[info] Gateway : {base_url}")

    # pick model: explicit flag → env var → default
    model = args.model or os.environ.get("OPENAI_MODEL", "gpt-4o")
    print(f"[info] Model   : {model}")
    out_dir = Path(args.out)

    def tick(label: str, t0: float) -> float:
        elapsed = time.time() - t0
        print(f"[{elapsed:5.1f}s] {label}")
        return time.time()

    start = time.time()
    t = start

    print(f"[  0.0s] Fetching metadata for: {url}")
    meta = fetch_metadata(url)
    t = tick(f"Title: {meta['title']}  |  Channel: {meta['channel']}", t)

    video_id = extract_video_id(url)
    lang = normalize_lang(args.lang)

    if args.whisper:
        print(f"[{time.time()-start:5.1f}s] Transcribing with local Whisper '{args.whisper_model}' (lang={lang}) …")
        transcript, transcript_lang = whisper_transcribe(url, lang, args.whisper_model)
    else:
        print(f"[{time.time()-start:5.1f}s] Fetching transcript (lang={lang}) …")
        transcript, transcript_lang = fetch_transcript(video_id, lang)

    word_count = len(transcript.split())
    src = f"whisper-{args.whisper_model}" if args.whisper else (transcript_lang or "n/a")
    t = tick(f"Transcript: {word_count} words  (source: {src})", t)

    if not transcript and not meta["description"]:
        sys.exit("[error] No transcript and no description found — nothing to process.")

    print(f"[{time.time()-start:5.1f}s] Sending to {base_url or 'OpenAI'} ({model}) …")
    md_content = ask_openai(meta, transcript, transcript_lang, model, client, clean_transcript=args.whisper)
    t = tick("OpenAI response received", t)

    out_path = save_markdown(md_content, out_dir, meta["title"])
    total = time.time() - start
    print(f"\n[done] Saved → {out_path.resolve()}")
    print(f"[done] Total time: {total:.1f}s")


if __name__ == "__main__":
    main()

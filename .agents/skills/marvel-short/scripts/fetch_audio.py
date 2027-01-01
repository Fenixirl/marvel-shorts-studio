#!/usr/bin/env python3
import argparse
import os
import shutil
import subprocess
import sys

# Ensure Deno (if installed in ~/.deno/bin) is on PATH for yt-dlp JS challenges
os.environ["PATH"] = f"{os.path.expanduser('~/.deno/bin')}:{os.environ.get('PATH', '')}"

YT_CLIENT_STRATEGIES = [
    [],
    ["--extractor-args", "youtube:player_client=tv_samsung"],
    ["--extractor-args", "youtube:player_client=visionos"],
    ["--extractor-args", "youtube:player_client=web_embedded"],
]


def ensure_ytdlp():
    if not shutil.which("yt-dlp"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp"], check=False)


def audio_duration(path: str) -> float:
    res = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True
    )
    try:
        return float(res.stdout.strip())
    except ValueError:
        return 0.0


def search_urls(prefix: str, query: str, count: int):
    res = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--print", "webpage_url", f"{prefix}{count}:{query}"],
        capture_output=True, text=True
    )
    return [line.strip() for line in res.stdout.splitlines() if line.strip().startswith("http")]


def download_audio(url: str, out_mp3: str, extra_args=None) -> tuple[bool, str]:
    extra_args = extra_args or []
    base = os.path.splitext(out_mp3)[0]
    if os.path.exists(out_mp3):
        os.remove(out_mp3)

    cmd = [
        "yt-dlp",
        *extra_args,
        "-x", "--audio-format", "mp3", "--audio-quality", "0",
        "--no-playlist",
        "-o", f"{base}.%(ext)s",
        url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode == 0 and os.path.exists(out_mp3) and os.path.getsize(out_mp3) > 20000:
        return True, ""
    return False, res.stderr.strip()


def main():
    p = argparse.ArgumentParser(description="Auto-fetch edit music (SoundCloud first, YouTube fallback).")
    p.add_argument("--query", help="Song + edit style query (e.g. 'Memory Reboot slowed reverb')")
    p.add_argument("--url", help="Direct audio URL (optional)")
    p.add_argument("--out", default="work/audio.mp3", help="Output mp3 path")
    p.add_argument("--min-duration", type=float, default=35.0,
                   help="Minimum duration in seconds to skip 30s SoundCloud Go+ previews")
    args = p.parse_args()

    ensure_ytdlp()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)

    # Direct URL path
    if args.url:
        for extra in YT_CLIENT_STRATEGIES:
            ok, err = download_audio(args.url, args.out, extra)
            if ok:
                print(f"Saved audio ({audio_duration(args.out):.1f}s): {args.out}")
                return
        print(f"ERROR: Failed to download {args.url}\n{err}", file=sys.stderr)
        sys.exit(1)

    if not args.query:
        p.error("Provide --query or --url")

    # 1. SoundCloud first (less cloud-IP blocking, rich library of slowed/edit tracks)
    sc_urls = search_urls("scsearch", args.query, 5)
    fallback_short_url = None
    for url in sc_urls:
        print(f"Trying SoundCloud: {url}")
        ok, _ = download_audio(url, args.out)
        if ok:
            dur = audio_duration(args.out)
            if dur >= args.min_duration:
                print(f"Saved SoundCloud audio ({dur:.1f}s): {args.out}")
                return
            if dur >= 20.0 and not fallback_short_url:
                fallback_short_url = url
            print(f"Skipping short preview ({dur:.1f}s), checking next track...")

    # 2. YouTube fallback
    yt_urls = search_urls("ytsearch", f"{args.query} audio", 3)
    last_err = ""
    for url in yt_urls:
        for extra in YT_CLIENT_STRATEGIES:
            print(f"Trying YouTube: {url}")
            ok, err = download_audio(url, args.out, extra)
            if ok and audio_duration(args.out) >= 20.0:
                print(f"Saved YouTube audio ({audio_duration(args.out):.1f}s): {args.out}")
                return
            last_err = err

    # 3. Last resort: accept a >=20s SoundCloud clip if nothing longer worked
    if fallback_short_url:
        ok, _ = download_audio(fallback_short_url, args.out)
        if ok:
            print(f"Saved fallback audio ({audio_duration(args.out):.1f}s): {args.out}")
            return

    print(f"ERROR: Could not auto-fetch audio for '{args.query}'.\n{last_err}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()

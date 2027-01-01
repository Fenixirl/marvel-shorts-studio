#!/usr/bin/env python3
import argparse
import os
import shutil
import subprocess
import sys

os.environ["PATH"] = f"{os.path.expanduser('~/.deno/bin')}:{os.environ.get('PATH', '')}"

CLIENT_STRATEGIES = [
    [],
    ["--extractor-args", "youtube:player_client=tv_samsung"],
    ["--extractor-args", "youtube:player_client=visionos"],
    ["--extractor-args", "youtube:player_client=web_embedded"],
]


def ensure_ytdlp():
    if not shutil.which("yt-dlp"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "yt-dlp"], check=False)


def seconds_from_ts(ts: str) -> float:
    parts = [float(p) for p in ts.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def search_candidates(query: str, count: int = 3):
    res = subprocess.run(
        ["yt-dlp", "--flat-playlist", "--print", "webpage_url", f"ytsearch{count}:{query}"],
        capture_output=True, text=True
    )
    urls = [line.strip() for line in res.stdout.splitlines() if line.strip().startswith("http")]
    return urls


def try_download(url: str, start_sec: float, end_sec: float, out_path: str):
    last_err = ""
    for extra_args in CLIENT_STRATEGIES:
        cmd = [
            "yt-dlp",
            *extra_args,
            "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
            "--download-sections", f"*{start_sec:.2f}-{end_sec:.2f}",
            "--force-keyframes-at-cuts",
            "--merge-output-format", "mp4",
            "--no-playlist",
            "-o", out_path,
            url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
            return True, ""
        last_err = res.stderr.strip()
    return False, last_err


def main():
    p = argparse.ArgumentParser(description="Auto-fetch MCU scenepack clip slice with retries.")
    p.add_argument("--query", help="YouTube search query")
    p.add_argument("--url", help="Direct video URL")
    p.add_argument("--start", default="00:00:02", help="Start timestamp HH:MM:SS or seconds")
    p.add_argument("--duration", type=float, default=4.0, help="Clip duration in seconds")
    p.add_argument("--out", required=True, help="Output mp4 path")
    p.add_argument("--contact-sheet", action="store_true", help="Save a 4-frame contact sheet jpg")
    args = p.parse_args()

    ensure_ytdlp()
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    start_sec = seconds_from_ts(args.start)
    end_sec = start_sec + args.duration

    candidates = [args.url] if args.url else search_candidates(args.query, count=3)
    if not candidates:
        print(f"ERROR: No YouTube results found for query: {args.query}", file=sys.stderr)
        sys.exit(1)

    last_err = ""
    for url in candidates:
        print(f"Trying {url} [{start_sec:.1f}s - {end_sec:.1f}s]")
        ok, err = try_download(url, start_sec, end_sec, args.out)
        if ok:
            if args.contact_sheet:
                sheet = os.path.splitext(args.out)[0] + "_sheet.jpg"
                fps_val = max(0.5, 4.0 / max(args.duration, 1.0))
                subprocess.run([
                    "ffmpeg", "-y", "-i", args.out,
                    "-vf", f"fps={fps_val:.2f},scale=320:-1,tile=2x2",
                    "-frames:v", "1", sheet
                ], capture_output=True, text=True)
                print(f"Contact sheet saved: {sheet}")
            print(f"Saved clip: {args.out}")
            return
        last_err = err

    print(f"ERROR: All download attempts failed.\n{last_err}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
import argparse
import glob
import os
import shutil
import subprocess
import sys
import time

os.environ["PATH"] = f"{os.path.expanduser('~/.deno/bin')}:{os.environ.get('PATH', '')}"

CLIENT_STRATEGIES = [
    ["--extractor-args", "youtube:player_client=android_vr;player_skip=webpage"],
    ["--extractor-args", "youtube:player_client=tv_downgraded;player_skip=webpage"],
    ["--extractor-args", "youtube:player_client=web_creator,android_vr;player_skip=webpage"],
    ["--extractor-args", "youtube:player_client=ios;player_skip=webpage"],
]


def ensure_ytdlp():
    if not shutil.which("yt-dlp"):
        subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-U", "yt-dlp"], check=False)


def seconds_from_ts(ts: str) -> float:
    parts = [float(p) for p in ts.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def make_contact_sheet(video_path: str, duration: float):
    sheet = os.path.splitext(video_path)[0] + "_sheet.jpg"
    fps_val = max(0.5, 4.0 / max(duration, 1.0))
    subprocess.run([
        "ffmpeg", "-y", "-i", video_path,
        "-vf", f"fps={fps_val:.2f},scale=320:-1,tile=2x2",
        "-frames:v", "1", sheet
    ], capture_output=True, text=True)
    print(f"Contact sheet saved: {sheet}")


def find_local_match(query: str, library_dir: str):
    if not query or not os.path.isdir(library_dir):
        return None
    tokens = [w.lower() for w in query.split() if len(w) > 3]
    for path in glob.glob(os.path.join(library_dir, "*.mp4")):
        name = os.path.basename(path).lower()
        if any(t in name for t in tokens):
            return path
    return None


def search_candidates(query: str, count: int = 3, cookies_arg=None):
    cookies_arg = cookies_arg or []
    res = subprocess.run(
        [
            "yt-dlp", "--force-ipv4", "--flat-playlist", "--print", "webpage_url",
            *cookies_arg, f"ytsearch{count}:{query}"
        ],
        capture_output=True, text=True
    )
    return [line.strip() for line in res.stdout.splitlines() if line.strip().startswith("http")]


def try_download(url: str, start_sec: float, end_sec: float, out_path: str, cookies_arg=None):
    cookies_arg = cookies_arg or []
    last_err = ""
    for extra_args in CLIENT_STRATEGIES:
        if os.path.exists(out_path):
            os.remove(out_path)
        cmd = [
            "yt-dlp",
            "--force-ipv4",
            "--remote-components", "ejs:github",
            "--sleep-requests", "2",
            "--no-playlist",
            *cookies_arg,
            *extra_args,
            "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080]+bestaudio/best[height<=1080]/best",
            "--download-sections", f"*{start_sec:.2f}-{end_sec:.2f}",
            "--force-keyframes-at-cuts",
            "--merge-output-format", "mp4",
            "-o", out_path,
            url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 10000:
            return True, ""
        last_err = res.stderr.strip()
        time.sleep(1.5)
    return False, last_err


def main():
    p = argparse.ArgumentParser(description="Auto-fetch MCU scenepack clip slice with cloud-safe retries.")
    p.add_argument("--query", help="YouTube search query")
    p.add_argument("--url", help="Direct video URL")
    p.add_argument("--start", default="00:00:02", help="Start timestamp HH:MM:SS or seconds")
    p.add_argument("--duration", type=float, default=4.0, help="Clip duration in seconds")
    p.add_argument("--out", required=True, help="Output mp4 path")
    p.add_argument("--library", default="work/library", help="Optional local/Drive scenepack folder to check first")
    p.add_argument("--cookies", default="work/cookies.txt", help="Optional Netscape cookies.txt path")
    p.add_argument("--contact-sheet", action="store_true", help="Save a 4-frame contact sheet jpg")
    args = p.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    start_sec = seconds_from_ts(args.start)
    end_sec = start_sec + args.duration

    # 1. Reuse matching local/Drive library clip if available (100% immune to YouTube IP blocks)
    local_src = find_local_match(args.query, args.library)
    if local_src and not args.url:
        print(f"Using library scenepack: {local_src} [{start_sec:.1f}s - {end_sec:.1f}s]")
        res = subprocess.run([
            "ffmpeg", "-y", "-ss", f"{start_sec:.2f}", "-t", f"{args.duration:.2f}",
            "-i", local_src, "-c:v", "libx264", "-preset", "fast", "-crf", "18", "-an", args.out
        ], capture_output=True, text=True)
        if res.returncode == 0 and os.path.exists(args.out):
            if args.contact_sheet:
                make_contact_sheet(args.out, args.duration)
            print(f"Saved clip from library: {args.out}")
            return

    ensure_ytdlp()
    cookies_arg = ["--cookies", args.cookies] if args.cookies and os.path.exists(args.cookies) else []

    candidates = [args.url] if args.url else search_candidates(args.query, count=3, cookies_arg=cookies_arg)
    if not candidates:
        print(f"ERROR: No results found for query: {args.query}", file=sys.stderr)
        sys.exit(1)

    last_err = ""
    for url in candidates:
        print(f"Trying {url} [{start_sec:.1f}s - {end_sec:.1f}s]")
        ok, err = try_download(url, start_sec, end_sec, args.out, cookies_arg)
        if ok:
            if args.contact_sheet:
                make_contact_sheet(args.out, args.duration)
            print(f"Saved clip: {args.out}")
            return
        last_err = err

    print(f"ERROR: All download attempts failed.\n{last_err}", file=sys.stderr)
    sys.exit(1)


if __name__ == "__main__":
    main()

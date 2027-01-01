#!/usr/bin/env python3
import argparse
import os
import subprocess
import sys


def run(cmd):
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        sys.exit(res.returncode)
    return res.stdout.strip()


def seconds_from_ts(ts: str) -> float:
    parts = [float(p) for p in ts.split(":")]
    if len(parts) == 3:
        return parts[0] * 3600 + parts[1] * 60 + parts[2]
    if len(parts) == 2:
        return parts[0] * 60 + parts[1]
    return parts[0]


def main():
    p = argparse.ArgumentParser(description="Auto-fetch MCU scenepack clip slice.")
    p.add_argument("--query", help="YouTube search query (e.g. 'Tony Stark Endgame snap scenepack 4k')")
    p.add_argument("--url", help="Direct video URL (skips search)")
    p.add_argument("--start", default="00:00:02", help="Start timestamp HH:MM:SS or seconds")
    p.add_argument("--duration", type=float, default=4.0, help="Clip duration in seconds")
    p.add_argument("--out", required=True, help="Output mp4 path")
    p.add_argument("--contact-sheet", action="store_true", help="Save a 4-frame contact sheet jpg for visual check")
    args = p.parse_args()

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    target = args.url if args.url else f"ytsearch1:{args.query}"

    start_sec = seconds_from_ts(args.start)
    end_sec = start_sec + args.duration

    cmd = [
        "yt-dlp",
        "-f", "bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]/best[height<=1080][ext=mp4]/best",
        "--download-sections", f"*{start_sec:.2f}-{end_sec:.2f}",
        "--force-keyframes-at-cuts",
        "--merge-output-format", "mp4",
        "--no-playlist",
        "-o", args.out,
        target,
    ]
    print(f"Fetching: {target} [{start_sec:.1f}s - {end_sec:.1f}s]")
    run(cmd)

    if args.contact_sheet:
        sheet = os.path.splitext(args.out)[0] + "_sheet.jpg"
        fps_val = max(0.5, 4.0 / max(args.duration, 1.0))
        run([
            "ffmpeg", "-y", "-i", args.out,
            "-vf", f"fps={fps_val:.2f},scale=320:-1,tile=2x2",
            "-frames:v", "1", sheet
        ])
        print(f"Contact sheet saved: {sheet}")

    print(f"Saved clip: {args.out}")


if __name__ == "__main__":
    main()

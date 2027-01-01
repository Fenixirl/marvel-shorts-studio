#!/usr/bin/env python3
import argparse
import json
import os
import subprocess
import sys
import textwrap
import numpy as np


CC_PRESETS = {
    "moody": (
        "eq=contrast=1.20:brightness=-0.03:saturation=1.10,"
        "curves=master='0/0 0.22/0.16 0.5/0.50 0.78/0.86 1/1',"
        "colorbalance=rs=-0.04:gs=-0.01:bs=0.06:rm=0.01:bm=0.03,"
        "unsharp=5:5:0.75:5:5:0.0"
    ),
    "cold": (
        "eq=contrast=1.22:brightness=-0.04:saturation=0.92,"
        "curves=master='0/0 0.25/0.18 0.5/0.49 0.8/0.88 1/1',"
        "colorbalance=rs=-0.08:gs=0.00:bs=0.11:rh=-0.03:bh=0.05,"
        "unsharp=5:5:0.8:5:5:0.0"
    ),
    "purple": (
        "eq=contrast=1.24:brightness=-0.04:saturation=1.18,"
        "curves=master='0/0 0.24/0.17 0.5/0.49 0.8/0.87 1/1',"
        "colorbalance=rs=0.09:gs=-0.09:bs=0.14:rm=0.06:gm=-0.06:bm=0.10,"
        "unsharp=5:5:0.8:5:5:0.0"
    ),
    "warm": (
        "eq=contrast=1.15:brightness=-0.01:saturation=1.08,"
        "colorbalance=rs=0.06:gs=0.02:bs=-0.05:rm=0.04:bm=-0.03,"
        "unsharp=5:5:0.65:5:5:0.0"
    ),
}


def find_font():
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    return candidates[0]


def escape_drawtext(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(":", "\\:")
        .replace("'", "'\\\\\\''")
        .replace("%", "\\%")
    )


def analyze_audio(audio_path: str, target_duration: float = 15.0):
    import librosa

    y, sr = librosa.load(audio_path, sr=22050, mono=True)
    onset_env = librosa.onset.onset_strength(y=y, sr=sr)
    tempo, beat_frames = librosa.beat.beat_track(onset_envelope=onset_env, sr=sr)
    beat_times = librosa.frames_to_time(beat_frames, sr=sr)

    rms = librosa.feature.rms(y=y)[0]
    rms_times = librosa.frames_to_time(np.arange(len(rms)), sr=sr)
    window = max(1, int(2.0 / (rms_times[1] - rms_times[0]))) if len(rms_times) > 1 else 10

    best_score = -1.0
    drop_time = min(7.0, len(y) / sr * 0.45)
    for i in range(window, len(rms) - window):
        before = np.mean(rms[i - window : i])
        after = np.mean(rms[i : i + window])
        score = after - before
        if score > best_score and rms_times[i] > 6.0:
            best_score = score
            drop_time = float(rms_times[i])

    drop_offset = round(target_duration * 0.47, 2)
    music_start = max(0.0, round(drop_time - drop_offset, 2))
    window_beats = [
        round(float(t - music_start), 2)
        for t in beat_times
        if music_start <= t <= music_start + target_duration
    ]

    result = {
        "bpm": round(float(np.atleast_1d(tempo)[0]), 1),
        "detected_drop_in_track_sec": round(drop_time, 2),
        "recommended_music_start_sec": music_start,
        "drop_in_short_sec": round(drop_time - music_start, 2),
        "target_duration_sec": target_duration,
        "beat_grid_sec": window_beats,
    }
    print(json.dumps(result, indent=2))


def render_project(project_path: str, output_path: str):
    with open(project_path, "r", encoding="utf-8") as f:
        cfg = json.load(f)

    clips = cfg["clips"]
    captions = cfg.get("captions", [])
    audio_path = cfg["audio"]
    music_start = float(cfg.get("music_start", 0.0))
    flash_dur = float(cfg.get("flash_duration", 0.10))
    font_path = find_font()

    cmd = ["ffmpeg", "-y"]
    for clip in clips:
        cmd += ["-ss", str(clip.get("start", 0.0)), "-t", str(clip["duration"]), "-i", clip["path"]]
    audio_idx = len(clips)
    cmd += ["-ss", str(music_start), "-i", audio_path]

    filters = []
    for i, clip in enumerate(clips):
        preset = CC_PRESETS.get(clip.get("cc_preset", "moody"), CC_PRESETS["moody"])
        filters.append(
            f"[{i}:v]scale=1080:608:force_original_aspect_ratio=increase,"
            f"crop=1080:608,setsar=1,fps=30,format=yuv420p,{preset}[v{i}]"
        )

    if len(clips) == 1:
        last_v = "v0"
        total_dur = float(clips[0]["duration"])
    else:
        running_dur = float(clips[0]["duration"])
        prev_label = "v0"
        for i in range(1, len(clips)):
            use_flash = clips[i].get("flash", True)
            trans_dur = flash_dur if use_flash else 0.02
            trans_type = "fadewhite" if use_flash else "fade"
            offset = max(0.05, running_dur - trans_dur)
            out_label = f"xf{i}"
            filters.append(
                f"[{prev_label}][v{i}]xfade=transition={trans_type}:"
                f"duration={trans_dur:.3f}:offset={offset:.3f}[{out_label}]"
            )
            running_dur = offset + float(clips[i]["duration"])
            prev_label = out_label
        last_v = prev_label
        total_dur = running_dur

    filters.append(f"[{last_v}]pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black[canvas]")
    cur_label = "canvas"

    for idx, cap in enumerate(captions):
        lines = textwrap.wrap(cap["text"].strip(), width=26)
        start_t = float(cap["start"])
        end_t = float(cap["end"])
        base_y = 445 - (len(lines) - 1) * 34
        for line_i, line in enumerate(lines):
            next_label = f"txt_{idx}_{line_i}"
            esc = escape_drawtext(line)
            y_pos = base_y + line_i * 68
            filters.append(
                f"[{cur_label}]drawtext=fontfile='{font_path}':text='{esc}':"
                f"fontcolor=white:fontsize=54:x=(w-text_w)/2:y={y_pos}:"
                f"enable='between(t,{start_t:.2f},{end_t:.2f})'[{next_label}]"
            )
            cur_label = next_label

    fade_start = max(0.0, total_dur - 0.65)
    filters.append(
        f"[{audio_idx}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,"
        f"loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=out:st={fade_start:.3f}:d=0.65[aout]"
    )

    os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
    cmd += [
        "-filter_complex", ";".join(filters),
        "-map", f"[{cur_label}]",
        "-map", "[aout]",
        "-c:v", "libx264", "-preset", "medium", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        "-t", f"{total_dur:.3f}",
        output_path,
    ]

    print(f"Rendering {total_dur:.2f}s Short -> {output_path}")
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        print(res.stderr, file=sys.stderr)
        sys.exit(res.returncode)
    print("Render complete.")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--analyze-audio", help="Path to audio file to detect BPM and beat drop")
    p.add_argument("--duration", type=float, default=15.0, help="Target Short length in seconds")
    p.add_argument("--project", help="Path to project.json")
    p.add_argument("--output", default="work/final_short.mp4", help="Output mp4 path")
    args = p.parse_args()

    if args.analyze_audio:
        analyze_audio(args.analyze_audio, args.duration)
    elif args.project:
        render_project(args.project, args.output)
    else:
        p.error("Pass either --analyze-audio or --project")


if __name__ == "__main__":
    main()

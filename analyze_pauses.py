#!/usr/bin/env python3
"""分析访谈音频中的长停顿，生成「保留片段」清单（keep-list）。

用 ffmpeg 的 silencedetect 找出超过阈值时长的静音段，反推出应该保留的
说话片段，输出 JSON 供 make_roughcut_draft.py 生成剪映粗剪草稿。

用法示例：
    python analyze_pauses.py cuts.json clip1.mp3 clip2.mp3
    python analyze_pauses.py --noise-db -40 --min-silence 0.5 cuts.json a.wav

音频文件按时间线顺序传入。每个音频对应的视频文件名默认由音频文件名
推导（同名、扩展名换成 --clip-ext，默认 .mp4），也可以用 --clip-names
逐个指定。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Optional

# 默认参数：针对人声访谈录音调校过的值。
DEFAULT_NOISE_DB = -35.0    # 静音判定阈值（dB），低于此电平视为静音
DEFAULT_MIN_SILENCE = 0.7   # 只切掉至少这么长的停顿（秒）
DEFAULT_PAD = 0.15          # 说话前后各保留的气口（秒）
DEFAULT_MIN_KEEP = 0.35     # 短于此的保留片段直接丢弃（秒）
DEFAULT_MERGE_GAP = 0.25    # 相邻保留片段间隔小于此则合并（秒）


def probe_duration(path: str) -> float:
    """用 ffprobe 读取媒体文件时长（秒）。"""
    try:
        out = subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            text=True, stderr=subprocess.PIPE)
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(
            f"ffprobe 读取失败：{path}\n{exc.stderr.strip()}") from exc
    try:
        return float(out.strip())
    except ValueError as exc:
        raise RuntimeError(f"无法解析 {path} 的时长：{out.strip()!r}") from exc


def detect_silences(path: str, noise_db: float,
                    min_silence: float) -> list[tuple[float, Optional[float]]]:
    """用 ffmpeg silencedetect 找出静音段，返回 [(开始, 结束), ...]。

    若静音一直持续到文件结尾，结束时间为 None。
    """
    proc = subprocess.run(
        ["ffmpeg", "-i", path, "-af",
         f"silencedetect=noise={noise_db:g}dB:d={min_silence:g}",
         "-f", "null", "-"],
        capture_output=True, text=True)
    starts = [float(x) for x in
              re.findall(r"silence_start: ([\d.]+)", proc.stderr)]
    ends = [float(x) for x in
            re.findall(r"silence_end: ([\d.]+)", proc.stderr)]
    return [(s, ends[i] if i < len(ends) else None)
            for i, s in enumerate(starts)]


def keep_ranges(duration: float,
                silences: list[tuple[float, Optional[float]]],
                pad: float = DEFAULT_PAD,
                min_keep: float = DEFAULT_MIN_KEEP,
                merge_gap: float = DEFAULT_MERGE_GAP) -> list[tuple[float, float]]:
    """由静音段反推保留片段。

    每段静音向内收缩 pad 秒作为气口后切掉；短于 min_keep 的保留片段
    丢弃；间隔小于 merge_gap 的相邻保留片段合并，避免切得太碎。
    返回 [(开始, 结束), ...]，单位秒，保留 3 位小数。
    """
    cuts = []
    for start, end in silences:
        cut_start = start + pad
        cut_end = (end if end is not None else duration) - pad
        if cut_end > cut_start:
            cuts.append((cut_start, cut_end))

    keeps: list[tuple[float, float]] = []
    cursor = 0.0
    for cut_start, cut_end in cuts:
        if cut_start > cursor:
            keeps.append((cursor, min(cut_start, duration)))
        cursor = max(cursor, cut_end)
    if cursor < duration:
        keeps.append((cursor, duration))

    keeps = [(round(a, 3), round(b, 3)) for a, b in keeps
             if b - a >= min_keep]

    merged: list[tuple[float, float]] = []
    for start, end in keeps:
        if merged and start - merged[-1][1] < merge_gap:
            merged[-1] = (merged[-1][0], end)
        else:
            merged.append((start, end))
    return merged


def derive_clip_name(audio_path: str, clip_ext: str) -> str:
    """由音频文件名推导对应的视频文件名（同名换扩展名）。"""
    stem = os.path.splitext(os.path.basename(audio_path))[0]
    if clip_ext and not clip_ext.startswith("."):
        clip_ext = "." + clip_ext
    return stem + clip_ext


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="分析音频长停顿，生成保留片段清单 JSON。")
    parser.add_argument("output", help="输出 JSON 路径，如 cuts.json")
    parser.add_argument("audios", nargs="+",
                        help="音频文件（按时间线顺序，可多个）")
    parser.add_argument("--noise-db", type=float, default=DEFAULT_NOISE_DB,
                        help=f"静音阈值 dB（默认 {DEFAULT_NOISE_DB:g}）")
    parser.add_argument("--min-silence", type=float,
                        default=DEFAULT_MIN_SILENCE,
                        help=f"只切至少这么长的停顿，秒"
                             f"（默认 {DEFAULT_MIN_SILENCE:g}）")
    parser.add_argument("--pad", type=float, default=DEFAULT_PAD,
                        help=f"说话前后保留的气口，秒（默认 {DEFAULT_PAD:g}）")
    parser.add_argument("--min-keep", type=float, default=DEFAULT_MIN_KEEP,
                        help=f"短于此的保留片段丢弃，秒"
                             f"（默认 {DEFAULT_MIN_KEEP:g}）")
    parser.add_argument("--merge-gap", type=float, default=DEFAULT_MERGE_GAP,
                        help=f"间隔小于此的相邻片段合并，秒"
                             f"（默认 {DEFAULT_MERGE_GAP:g}）")
    parser.add_argument("--clip-ext", default=".mp4",
                        help="由音频名推导视频名时用的扩展名（默认 .mp4）")
    parser.add_argument("--clip-names", nargs="+", default=None,
                        metavar="NAME",
                        help="逐个指定每个音频对应的视频文件名，"
                             "数量须与音频一致；不指定则由音频名推导")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)

    for tool in ("ffmpeg", "ffprobe"):
        if shutil.which(tool) is None:
            print(f"错误：找不到 {tool}，请先安装 ffmpeg 并确保在 PATH 中。",
                  file=sys.stderr)
            return 2
    if args.clip_names is not None and len(args.clip_names) != len(args.audios):
        print(f"错误：--clip-names 给了 {len(args.clip_names)} 个，"
              f"但音频有 {len(args.audios)} 个，数量必须一致。",
              file=sys.stderr)
        return 2
    for audio in args.audios:
        if not os.path.isfile(audio):
            print(f"错误：音频文件不存在：{audio}", file=sys.stderr)
            return 2

    clips = []
    for i, audio in enumerate(args.audios):
        try:
            duration = probe_duration(audio)
            silences = detect_silences(audio, args.noise_db, args.min_silence)
        except RuntimeError as exc:
            print(f"错误：{exc}", file=sys.stderr)
            return 1
        keeps = keep_ranges(duration, silences, pad=args.pad,
                            min_keep=args.min_keep, merge_gap=args.merge_gap)
        kept = round(sum(b - a for a, b in keeps), 2)
        clip_name = (args.clip_names[i] if args.clip_names
                     else derive_clip_name(audio, args.clip_ext))
        clips.append({
            "clip": clip_name,
            "audio": audio,
            "duration_s": round(duration, 2),
            "keep": keeps,
            "kept_s": kept,
            "removed_s": round(duration - kept, 2),
        })
        print(f"{clip_name}: {duration:.1f}s -> 保留 {kept:.1f}s，"
              f"{len(keeps)} 个片段，切掉 {duration - kept:.1f}s 停顿")

    with open(args.output, "w", encoding="utf-8") as fh:
        json.dump({"clips": clips}, fh, ensure_ascii=False, indent=2)
    print(f"已写入 {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

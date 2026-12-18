#!/usr/bin/env python3
"""根据保留片段清单生成无字幕的剪映粗剪草稿。

时间线结构：片头卡（可选）→ 各视频的保留片段依次拼接 → 片尾卡（可选）。
额外素材卡（如问题卡、关键词卡）只登记进草稿的素材库，不上时间线，
等粗剪确认后再在剪映里手动定点插入。不生成任何文本/字幕轨。

用法示例：
    python make_roughcut_draft.py cuts.json --video-dir /path/to/videos \\
        --draft-name interview-roughcut \\
        --head-card cards/head.png --tail-card cards/tail.png \\
        --extra-cards cards/q1.png cards/q2.png

生成的草稿在 --out-dir/<草稿名>/ 下。把整个草稿文件夹拷进剪映的草稿
目录后，在剪映里打开微调。若草稿最终要放在某个固定的剪映草稿根目录，
可用 --draft-root 指定该根目录的绝对路径，脚本会同步改写
draft_meta_info.json 里的路径字段。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from typing import Optional

try:
    import pyJianYingDraft as draft
    from pyJianYingDraft import TrackSpec, TrackType, trange_seconds
except ImportError:
    print("错误：缺少 pyJianYingDraft，请先安装：pip install -r requirements.txt",
          file=sys.stderr)
    raise SystemExit(2)

# 图片素材在素材库里登记的占位时长（秒）。剪映对图片素材要求一个时长，
# 给一个足够大的值，实际使用时长由时间线上的片段决定。
PHOTO_PLACEHOLDER_DURATION_S = 10800


def manual_material(path: str, duration_s: float, width: int, height: int,
                    material_type: str = "video") -> "draft.VideoMaterial":
    """手工构造一个素材对象，不实际读取媒体文件。

    这样可以在素材文件不在本机（例如在另一台电脑的移动硬盘上）时，
    先把草稿结构生成好，路径写的是素材最终所在的位置。
    """
    material = object.__new__(draft.VideoMaterial)
    material.material_name = os.path.basename(path)
    material.material_id = uuid.uuid4().hex
    material.path = path
    material.crop_settings = draft.CropSettings()
    material.local_material_id = ""
    material.material_type = material_type
    material.duration = int(duration_s * 1_000_000)  # 微秒
    material.width, material.height = width, height
    return material


def resolve_clip_path(clip_name: str, video_dir: str) -> str:
    """把清单里的视频文件名解析成草稿中记录的路径。"""
    if os.path.isabs(clip_name):
        return clip_name
    return os.path.join(video_dir, clip_name)


def load_cuts(path: str) -> list[dict]:
    """读取并校验 analyze_pauses.py 输出的保留片段清单。"""
    if not os.path.isfile(path):
        raise ValueError(f"清单文件不存在：{path}")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    clips = data.get("clips")
    if not isinstance(clips, list) or not clips:
        raise ValueError(f"{path} 里没有 clips 列表，"
                         "请先用 analyze_pauses.py 生成。")
    for clip in clips:
        for key in ("clip", "duration_s", "keep"):
            if key not in clip:
                raise ValueError(f"清单中某个片段缺少字段 {key!r}：{clip!r}")
        for pair in clip["keep"]:
            if len(pair) != 2 or pair[1] <= pair[0]:
                raise ValueError(f"保留片段区间不合法：{pair!r}"
                                 f"（视频 {clip['clip']}）")
    return clips


def build_draft(clips: list[dict], args: argparse.Namespace) -> dict:
    """按参数生成草稿，返回汇总信息。"""
    os.makedirs(args.out_dir, exist_ok=True)
    folder = draft.DraftFolder(args.out_dir)
    script = folder.create_draft(args.draft_name, args.width, args.height,
                                 fps=args.fps, allow_replace=True)
    main_track = script.append_track(TrackSpec(TrackType.video, name="主轨"))

    t = 0.0
    card_segments = 0

    def add_card(card_path: str) -> None:
        nonlocal t, card_segments
        material = manual_material(card_path, PHOTO_PLACEHOLDER_DURATION_S,
                                   args.width, args.height, "photo")
        script.add_segment(
            draft.VideoSegment(material,
                               trange_seconds(t, duration=args.card_duration)),
            track=main_track)
        t += args.card_duration
        card_segments += 1

    if args.head_card:
        add_card(args.head_card)

    kept_segments = 0
    for clip in clips:
        material = manual_material(
            resolve_clip_path(clip["clip"], args.video_dir),
            clip["duration_s"], args.width, args.height)
        for start, end in clip["keep"]:
            length = end - start
            script.add_segment(
                draft.VideoSegment(
                    material,
                    trange_seconds(t, duration=length),
                    source_timerange=trange_seconds(start, duration=length)),
                track=main_track)
            t += length
            kept_segments += 1

    if args.tail_card:
        add_card(args.tail_card)

    for card in args.extra_cards:
        script.add_material(manual_material(
            card, PHOTO_PLACEHOLDER_DURATION_S,
            args.width, args.height, "photo"))

    script.save()

    draft_dir = os.path.join(args.out_dir, args.draft_name)
    if args.draft_root:
        meta_path = os.path.join(draft_dir, "draft_meta_info.json")
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        meta.update(
            draft_name=args.draft_name,
            draft_fold_path=os.path.join(args.draft_root, args.draft_name),
            draft_root_path=args.draft_root)
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump(meta, fh, ensure_ascii=False, indent="\t")

    return {
        "draft": args.draft_name,
        "draft_dir": draft_dir,
        "kept_segments": kept_segments,
        "card_segments": card_segments,
        "extra_cards": len(args.extra_cards),
        "total_s": round(t, 2),
    }


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="根据保留片段清单生成无字幕剪映粗剪草稿。")
    parser.add_argument("cuts", help="analyze_pauses.py 输出的 JSON 清单")
    parser.add_argument("--draft-name", default="roughcut",
                        help="草稿名（默认 roughcut）")
    parser.add_argument("--out-dir", default="drafts",
                        help="草稿输出目录（默认 ./drafts）")
    parser.add_argument("--video-dir", default=".",
                        help="视频文件所在目录，清单里的相对文件名"
                             "会拼到这个目录下（默认当前目录）")
    parser.add_argument("--width", type=int, default=1920,
                        help="画布宽（默认 1920）")
    parser.add_argument("--height", type=int, default=1080,
                        help="画布高（默认 1080）")
    parser.add_argument("--fps", type=int, default=30,
                        help="帧率（默认 30）")
    parser.add_argument("--head-card", default=None,
                        help="片头卡图片路径（可选）")
    parser.add_argument("--tail-card", default=None,
                        help="片尾卡图片路径（可选）")
    parser.add_argument("--card-duration", type=float, default=3.0,
                        help="片头/片尾卡时长，秒（默认 3）")
    parser.add_argument("--extra-cards", nargs="*", default=[],
                        metavar="IMG",
                        help="只登记进素材库、不上时间线的图片卡（可多个）")
    parser.add_argument("--draft-root", default=None,
                        help="草稿最终所在的剪映草稿根目录绝对路径；"
                             "指定后会改写 draft_meta_info.json 的路径字段")
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    try:
        clips = load_cuts(args.cuts)
    except (ValueError, json.JSONDecodeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2
    summary = build_draft(clips, args)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

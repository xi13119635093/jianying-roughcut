# jianying-roughcut

把访谈类长视频的「删停顿粗剪」自动化：分析音频里的长停顿，生成保留片段清单，再直接生成一个可在剪映里打开的无字幕粗剪草稿。粗剪完你只需要通看一遍、微调切点，不用从零一刀一刀剪。

## 工作流

1. **导出音频**：把每段原始视频的音频导出成 mp3/wav（可用 ffmpeg，见下面示例），文件名与视频同名、只换扩展名，放在同一目录或任意目录。
2. **分析停顿**：`analyze_pauses.py` 用 ffmpeg 的 `silencedetect` 找出长停顿，反推保留片段，输出 `cuts.json`。
3. **生成草稿**：`make_roughcut_draft.py` 读取 `cuts.json`，用 [pyJianYingDraft](https://github.com/GuanYixuan/pyJianYingDraft) 生成剪映草稿：片头卡（可选）→ 保留片段依次拼接 → 片尾卡（可选）。问题卡/关键词卡等额外图片只登记进素材库，不上时间线，粗剪确认后再手动定点插入。
4. **剪映打开微调**：把生成的草稿文件夹拷进剪映的草稿目录，在剪映里打开，检查切点、插入卡片、加字幕（如需要）。

## 依赖

- Python 3.10+
- [ffmpeg](https://ffmpeg.org/)（含 ffprobe，需在 PATH 中）
- pyJianYingDraft（见 `requirements.txt`，已在 0.3.1 上验证）

## 安装

```bash
git clone <仓库地址>
cd jianying-roughcut
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
ffmpeg -version                  # 确认 ffmpeg 可用
```

## 完整示例

假设有两段访谈视频 `interview-part1.mp4`、`interview-part2.mp4`，在 `/path/to/videos/` 下。

```bash
# 1. 导出音频（与视频同名）
ffmpeg -i /path/to/videos/interview-part1.mp4 -vn -q:a 2 interview-part1.mp3
ffmpeg -i /path/to/videos/interview-part2.mp4 -vn -q:a 2 interview-part2.mp3

# 2. 分析停顿，生成保留片段清单
python analyze_pauses.py cuts.json interview-part1.mp3 interview-part2.mp3
# 输出示例：
# interview-part1.mp4: 612.4s -> 保留 303.7s，3 个片段，切掉 308.7s 停顿
# 已写入 cuts.json

# 3. 生成剪映草稿（带片头/片尾卡，问题卡只进素材库）
python make_roughcut_draft.py cuts.json \
    --video-dir /path/to/videos \
    --draft-name interview-roughcut \
    --head-card cards/head.png \
    --tail-card cards/tail.png \
    --extra-cards cards/q1.png cards/q2.png
# 草稿生成在 ./drafts/interview-roughcut/

# 4. 把 drafts/interview-roughcut 整个文件夹拷进剪映草稿目录后打开
```

`cuts.json` 的结构见 [`examples/cuts.example.json`](examples/cuts.example.json)，也可以手工编辑后再生成草稿（比如删掉某段不想要的保留片段）。

## 参数调校

`analyze_pauses.py` 的默认值针对人声访谈调校过，录音环境不同可调整（`--help` 看全部）：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--noise-db` | -35 | 静音判定阈值（dB）。环境吵、底噪高时调高（如 -30）；录音很干净时可调低（如 -45） |
| `--min-silence` | 0.7 | 只切至少这么长的停顿（秒）。想剪得更紧凑调小（如 0.5） |
| `--pad` | 0.15 | 说话前后各保留的气口（秒），太小会切掉字头字尾 |
| `--min-keep` | 0.35 | 短于此的保留片段丢弃（秒），过滤咳嗽、碰麦等碎片 |
| `--merge-gap` | 0.25 | 间隔小于此的相邻片段合并（秒），避免切太碎 |
| `--clip-names` | — | 逐个指定音频对应的视频文件名；不指定则由音频名同名换扩展名推导（`--clip-ext`，默认 `.mp4`） |

`make_roughcut_draft.py` 常用参数：`--draft-name`、`--out-dir`、`--video-dir`、`--width/--height/--fps`（默认 1920×1080、30fps）、`--head-card/--tail-card`、`--card-duration`（默认 3 秒）、`--extra-cards`、`--draft-root`（草稿最终所在的剪映草稿根目录，指定后会同步改写 `draft_meta_info.json` 的路径字段）。

## 限制（先说清）

- **只能删停顿**：靠静音检测切点，删不掉重说、口误和「嗯、啊」等语气词，那些仍需人工处理。
- **切点是粗剪级别**：阈值不合适时可能切掉轻声的开头或留下过长气口，生成后务必在剪映里通看微调。
- **新版剪映草稿加密**：较新版本的剪映对草稿文件做了加密/校验，第三方生成的明文草稿不保证在所有版本都能打开。**请先在你本地的剪映版本上验证能打开，再投入正式剪辑**；若打不开，可尝试旧版剪映或查阅 pyJianYingDraft 项目的兼容性说明。
- 素材路径按你传入的 `--video-dir` 和卡片路径原样写入草稿；素材文件挪位置后需在剪映里重新链接。

## 测试

```bash
python -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)

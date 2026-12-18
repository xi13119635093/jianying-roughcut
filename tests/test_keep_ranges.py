"""keep_ranges 与 clip 名推导的单元测试。

运行：python -m unittest discover -s tests -v
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from analyze_pauses import derive_clip_name, keep_ranges  # noqa: E402


class TestKeepRanges(unittest.TestCase):
    def test_no_silence_keeps_everything(self):
        self.assertEqual(keep_ranges(10.0, []), [(0.0, 10.0)])

    def test_single_pause_is_cut_with_pad(self):
        # 静音 4.0–5.0，两侧各留 0.15 气口 → 切掉 4.15–4.85
        self.assertEqual(
            keep_ranges(10.0, [(4.0, 5.0)]),
            [(0.0, 4.15), (4.85, 10.0)])

    def test_silence_until_end(self):
        # 静音持续到结尾（结束时间为 None），尾部小碎片被丢弃
        self.assertEqual(
            keep_ranges(6.0, [(4.0, None)]),
            [(0.0, 4.15)])

    def test_short_fragment_dropped(self):
        # 开头只剩 0.25s 的碎片，短于 min_keep=0.35，丢弃
        self.assertEqual(
            keep_ranges(5.0, [(0.1, 2.0)]),
            [(1.85, 5.0)])

    def test_close_neighbours_merged(self):
        # pad 较大时切口只剩 0.2s，间隔小于 merge_gap=0.25，合并
        self.assertEqual(
            keep_ranges(5.0, [(2.0, 2.8)], pad=0.3),
            [(0.0, 5.0)])

    def test_all_silence_keeps_nothing(self):
        self.assertEqual(keep_ranges(5.0, [(0.0, None)]), [])

    def test_custom_min_keep(self):
        # min_keep 放宽到 0.1 后，开头 0.25s 碎片保留
        self.assertEqual(
            keep_ranges(5.0, [(0.1, 2.0)], min_keep=0.1),
            [(0.0, 0.25), (1.85, 5.0)])

    def test_multiple_pauses(self):
        self.assertEqual(
            keep_ranges(20.0, [(3.0, 4.0), (10.0, 12.0)]),
            [(0.0, 3.15), (3.85, 10.15), (11.85, 20.0)])


class TestDeriveClipName(unittest.TestCase):
    def test_same_stem_new_extension(self):
        self.assertEqual(
            derive_clip_name("/tmp/audio/interview1.mp3", ".mp4"),
            "interview1.mp4")

    def test_extension_without_dot(self):
        self.assertEqual(derive_clip_name("a.wav", "mov"), "a.mov")


if __name__ == "__main__":
    unittest.main()

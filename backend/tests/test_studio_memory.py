import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from studio_memory import select_sources


class SelectSourcesTests(unittest.TestCase):
    def test_word_chapter_boundaries_and_nonblank_paragraph_numbers(self):
        prior_text = (
            "序章 薄雾\r\r石桥下涨了水。\r老船夫将银锁塞进桨柄。\r"
            "第二章 雨夜\r\n阿槿在门外停住。\r\n"
            "# 第三章 雪路\n驿卒带来了旧地图。\n"
            "Chapter 4: After Dawn\nThe gate opens."
        )

        self.assertEqual(
            select_sources(prior_text, "银锁 旧地图 gate"),
            [
                "[第三章 雪路 · 第1段] 驿卒带来了旧地图。",
                "[Chapter 4: After Dawn · 第1段] The gate opens.",
                "[序章 薄雾 · 第2段] 老船夫将银锁塞进桨柄。",
            ],
        )

    def test_chinese_name_and_item_outrank_isolated_mention(self):
        prior_text = (
            "第一章 寻钥\n阿槿把银锁藏在了槐树下。\n"
            "第二章 买卖\n铁匠新打了一把银锁。\n"
            "第三章 午后\n几匹马从官道经过。"
        )

        sources = select_sources(prior_text, "阿槿寻找银锁")

        self.assertEqual(sources[0], "[第一章 寻钥 · 第1段] 阿槿把银锁藏在了槐树下。")
        self.assertEqual(len(sources), 2)
        self.assertNotIn("午后", " ".join(sources))

    def test_long_paragraph_preserves_the_match_and_its_location(self):
        prefix = "远处山色渐青" * 132
        suffix = "天光从檐角落下" * 700
        prior_text = "第十二章 月色\r" + prefix + "夜莺铜哨挂在东窗下。" + suffix

        sources = select_sources(prior_text, "夜莺铜哨")

        self.assertEqual(len(sources), 1)
        self.assertTrue(sources[0].startswith("[第十二章 月色 · 第1段] …"))
        self.assertTrue(sources[0].endswith("…"))
        self.assertIn("夜莺铜哨挂在东窗下", sources[0])
        self.assertLess(len(sources[0]), 400)

    def test_only_currently_supplied_prose_can_be_returned(self):
        prior_text = "第一章 翡翠令\n馆里的典籍由九名守卫轮流照看。"

        self.assertEqual(select_sources(prior_text, "翡翠令"), [])
        self.assertEqual(select_sources(prior_text, "失传的青铜钥匙"), [])
        self.assertEqual(select_sources(prior_text, "他们 于是 继续"), [])
        self.assertEqual(
            select_sources(prior_text, "典籍"),
            ["[第一章 翡翠令 · 第1段] 馆里的典籍由九名守卫轮流照看。"],
        )

    def test_empty_inputs_and_limits(self):
        prior_text = "\n".join(f"银锁挂在第 {index} 户门前。" for index in range(20))

        self.assertEqual(select_sources("", "银锁"), [])
        self.assertEqual(select_sources(prior_text, ""), [])
        self.assertEqual(select_sources(prior_text, "银锁", limit=0), [])
        self.assertEqual(len(select_sources(prior_text, "银锁", limit=2)), 2)
        self.assertEqual(len(select_sources(prior_text, "银锁", limit=50)), 8)

    def test_duplicate_excerpts_keep_latest_source_and_whole_english_words(self):
        prior_text = "The Stonecutters convened.\nA stone rolled.\n\nA stone  rolled."

        self.assertEqual(select_sources(prior_text, "stone"), ["[正文 · 第3段] A stone rolled."])


if __name__ == "__main__":
    unittest.main()

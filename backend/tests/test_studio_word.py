"""Tests for capturing and applying candidates without opening Word."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from studio_word import capture


class FakeRange:
    def __init__(self, document, start, end, story_type=1):
        self.Document = document
        self.Start = start
        self.End = end
        self.StoryType = story_type

    @property
    def Text(self):
        return self.Document.text[self.Start:self.End]

    def Select(self):
        self.Document.selected = (self.Start, self.End)


class FakeDocument:
    def __init__(self, text, path=r"D:\稿件\第一章.docx"):
        self.text = text
        self.FullName = path
        self.selected = None

    @property
    def Content(self):
        return self.Range(0, len(self.text))

    def Range(self, start, end):
        return FakeRange(self, start, end)


def make_word(document, start, end=None, story_type=1):
    end = start if end is None else end
    return SimpleNamespace(
        ActiveDocument=document,
        Selection=SimpleNamespace(Range=FakeRange(document, start, end, story_type)),
    )


def write_candidate(target, original, text, label):
    if target.Text != original:
        return False
    document = target.Document
    text = text.replace("\n", "\r")
    document.text = document.text[:target.Start] + text + document.text[target.End:]
    return True


class ManuscriptTests(unittest.TestCase):
    def test_capture_separates_older_manuscript_from_adjacent_context(self):
        document = FakeDocument("更早的正文邻近正文选中文字后续正文\r")
        word = make_word(document, 9, 13)

        manuscript = capture(word, selection=True, before_chars=4, after_chars=2)

        self.assertEqual(manuscript.doc_path, document.FullName)
        self.assertEqual((manuscript.start, manuscript.end), (9, 13))
        self.assertEqual(manuscript.prior_text, "更早的正文")
        self.assertEqual(manuscript.context_before, "邻近正文")
        self.assertEqual(manuscript.original, "选中文字")
        self.assertEqual(manuscript.context_after, "后续")

    def test_selection_replacement_preserves_trailing_paragraph_breaks(self):
        document = FakeDocument("旧段落\r\r后续正文\r")
        word = make_word(document, 0, 5)
        manuscript = capture(word, selection=True)

        self.assertEqual(manuscript.original, "旧段落")
        self.assertTrue(manuscript.apply(word, "新的一段", "改写", write_candidate))
        self.assertEqual(document.text, "新的一段\r\r后续正文\r")
        self.assertEqual(document.selected, (4, 4))

    def test_insertion_uses_saved_selection_end_after_cursor_moves(self):
        document = FakeDocument("起始以后\r")
        word = make_word(document, 0, 2)
        manuscript = capture(word)
        word.Selection.Range = document.Range(0, 0)

        self.assertTrue(manuscript.apply(word, "插入\n第二段", "续写", write_candidate))
        self.assertEqual(document.text, "起始插入\r第二段以后\r")
        self.assertEqual(document.selected, (8, 8))

    def test_empty_document_supports_insertion_before_final_paragraph(self):
        document = FakeDocument("\r")
        word = make_word(document, 1)
        manuscript = capture(word)

        self.assertEqual((manuscript.start, manuscript.end), (0, 0))
        self.assertTrue(manuscript.apply(word, "开头", "续写", write_candidate))
        self.assertEqual(document.text, "开头\r")

    def test_edits_outside_captured_context_reject_application(self):
        document = FakeDocument("作者写下的旧稿还有后文\r")
        word = make_word(document, 10)
        manuscript = capture(word, before_chars=1, after_chars=1)
        document.text = "今日改过的旧稿还有后文\r"
        apply_to_range = Mock()

        with self.assertRaisesRegex(ValueError, "正文已变化"):
            manuscript.apply(word, "新稿", "续写", apply_to_range)
        apply_to_range.assert_not_called()

    def test_modified_selection_rejects_replacement(self):
        document = FakeDocument("作者已经选好文字\r")
        word = make_word(document, 4, 8)
        manuscript = capture(word, selection=True)
        document.text = "作者已经改了文字\r"

        with self.assertRaisesRegex(ValueError, "正文已变化"):
            manuscript.checked_range(word)

    def test_active_document_reopened_with_identical_path_and_text_is_rejected(self):
        document = FakeDocument("原稿\r")
        word = make_word(document, 2)
        manuscript = capture(word)
        word.ActiveDocument = FakeDocument(document.text, document.FullName)

        with self.assertRaisesRegex(ValueError, "重新打开"):
            manuscript.checked_range(word)

    def test_closed_document_cannot_be_used(self):
        document = FakeDocument("原稿\r")
        word = make_word(document, 2)
        manuscript = capture(word)
        del word.ActiveDocument

        with self.assertRaisesRegex(ValueError, "已关闭"):
            manuscript.checked_range(word)

    def test_save_as_changes_document_path(self):
        document = FakeDocument("原稿\r")
        word = make_word(document, 2)
        manuscript = capture(word)
        document.FullName = r"D:\稿件\改名.docx"

        with self.assertRaisesRegex(ValueError, "路径已变化"):
            manuscript.checked_range(word)

    def test_rejects_header_or_footnote_ranges(self):
        document = FakeDocument("正文\r")

        with self.assertRaisesRegex(ValueError, "正文"):
            capture(make_word(document, 0, 1, story_type=2), selection=True)

    def test_rejects_table_boundary_and_empty_selection(self):
        document = FakeDocument("甲\r\x07乙\r")

        with self.assertRaisesRegex(ValueError, "单元格边界"):
            capture(make_word(document, 0, 4), selection=True)
        with self.assertRaisesRegex(ValueError, "单元格边界"):
            capture(make_word(document, 3))
        with self.assertRaisesRegex(ValueError, "选择要处理的文字"):
            capture(make_word(document, 0), selection=True)


if __name__ == "__main__":
    unittest.main()

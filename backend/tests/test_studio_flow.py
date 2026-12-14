"""写作台的状态转换与撤销保护，使用内存中的稿件，不创建窗口。"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

project = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(project), str(project / "backend")]

import word_ai
from studio_word import capture
from writing_panel import WritingPanel


class Document:
    FullName = r"D:\小说\来信.docx"
    Path = r"D:\小说"

    def __init__(self, text):
        self.text = text

    @property
    def Content(self):
        return self.Range(0, len(self.text))

    def Range(self, start, end):
        return SimpleNamespace(
            Document=self, StoryType=1, Start=start, End=end, Text=self.text[start:end],
        )


class FlowTests(unittest.TestCase):
    def setUp(self):
        self.doc = Document("上一章\r信还没拆。\r")
        end = len(self.doc.text) - 1
        self.word = SimpleNamespace(
            ActiveDocument=self.doc,
            Selection=SimpleNamespace(Range=self.doc.Range(end, end)),
        )

    def make_panel(self):
        panel = WritingPanel.__new__(WritingPanel)
        panel.word = self.word
        panel.mode = "续写"
        panel.anchor = capture(self.word)
        panel.intents = {"续写": "别拆信"}
        panel.length = Mock()
        panel.length.get.return_value = ""
        panel.jobs = Mock(active=None)
        panel.candidate = Mock()
        panel.candidate.get.return_value = "林舟把信烧了。"
        panel.intent = Mock()
        panel.intent.get.return_value = "别拆信"
        panel.direction = panel.previous_draft = ""
        panel.excluded = []
        panel.directions = []
        panel.choice = Mock()
        panel.choice.get.return_value = 1
        panel._begin_busy = Mock()
        panel._end_busy = Mock()
        panel._show_home = Mock()
        panel._show_candidate = Mock()
        panel.set_status = Mock()
        panel.apply_text = Mock()
        panel.streaming = Mock(return_value=False)
        return panel

    def test_change_course_preserves_author_edit_and_uses_selected_direction(self):
        panel = self.make_panel()
        panel.plan()
        stage, body, complete, _ = panel.jobs.start.call_args.args
        self.assertEqual(stage, "plan")
        self.assertEqual(body["text"], "")
        self.assertEqual(body["direction"], "")
        self.assertIn("把信烧了", body["excluded"][0])
        directions = [
            {"title": name, "event": "来信", "choice": name, "consequence": "天亮了"}
            for name in ("藏好", "退信", "报警")
        ]
        complete({"directions": directions})
        self.assertIsNone(panel.candidate)
        self.assertEqual(panel.previous_draft, "林舟把信烧了。")
        panel.draft()
        stage, body, complete, _ = panel.jobs.start.call_args.args
        self.assertEqual(stage, "draft")
        self.assertIn("退信", body["direction"])
        self.assertIn("把信烧了", body["excluded"][0])
        complete({"text": "林舟把信递回去。"})
        panel._show_candidate.assert_called_once_with("林舟把信递回去。")
        panel.apply_text.assert_not_called()

    def test_failed_replan_keeps_current_candidate(self):
        panel = self.make_panel()
        old = panel.candidate
        panel.plan()
        panel.jobs.start.call_args.args[3](ValueError("没有可用的方向"))
        self.assertIs(panel.candidate, old)
        self.assertEqual(panel.excluded, [])
        self.assertEqual(panel.previous_draft, "")
        panel.apply_text.assert_not_called()

    def test_manual_edit_blocks_both_replanning_and_writing(self):
        panel = self.make_panel()
        self.doc.text = "新" + self.doc.text[1:]
        panel.plan()
        panel.jobs.start.assert_not_called()
        panel.apply()
        panel.apply_text.assert_not_called()
        self.assertIsNotNone(panel.candidate)
        self.assertIn("正文已变化", panel.set_status.call_args.args[0])

    def test_undo_rejects_other_document_same_path_whitespace_edits_and_live_stream(self):
        with patch.multiple(
            word_ai, word_app=self.word, _last_ai_op=None, _status=Mock(),
            _continue_state=None, _undo_open=False, _begin_undo=Mock(),
        ):
            self.doc.text = "新稿 \r"
            word_ai._record_op(self.doc.FullName, 0, 3, "旧稿", "新稿 ", "润色", document=self.doc)
            self.word.ActiveDocument = Document(self.doc.text)
            word_ai.do_undo_last()
            self.word.ActiveDocument = self.doc
            self.doc.text = "新稿\t\r"
            word_ai.do_undo_last()
            self.doc.text = "新稿 \r"
            word_ai._continue_state = {"active": True}
            word_ai.do_undo_last()
            word_ai._begin_undo.assert_not_called()
            self.assertIsNotNone(word_ai._last_ai_op)

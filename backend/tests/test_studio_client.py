"""面板异步任务和文档偏好回归测试，无需 Word 或模型。"""
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

project = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(project), str(project / "backend")]

import studio_client as client


class ProfileTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.db_dir = Path(directory)
        self.enterContext(patch.object(client, "DB_DIR", self.db_dir))

    def test_work_profiles_are_isolated_and_legacy_tags_survive(self):
        with closing(sqlite3.connect(self.db_dir / "summaries.db")) as db, db:
            db.execute("CREATE TABLE style_tags(doc_path TEXT PRIMARY KEY, tags_json TEXT)")
            db.execute("INSERT INTO style_tags VALUES (?,?)", ("甲.docx", '["克制"]'))
        self.assertEqual(client.read_profile("甲.docx")["style_tags"], ["克制"])
        client.save_profile("甲.docx", "短句", "我转过身。")
        client.save_profile("乙.docx", "第三人称", "她站在窗前。")
        self.assertEqual(client.read_profile("甲.docx"), {
            "style": "短句", "sample": "我转过身。", "style_tags": ["克制"],
        })
        self.assertEqual(client.read_profile("乙.docx")["style_tags"], [])
        client.save_profile("甲.docx", "", "")
        self.assertEqual(client.read_profile("甲.docx")["sample"], "")
        self.assertEqual(client.read_profile("乙.docx")["sample"], "她站在窗前。")
        self.assertEqual(client.read_profile("")["sample"], "")

    def test_invalid_style_cannot_replace_existing_profile(self):
        client.save_profile("甲.docx", "短句", "示例")
        with self.assertRaises(ValueError):
            client.save_profile("甲.docx", "", "a" * 4001)
        self.assertEqual(client.read_profile("甲.docx")["sample"], "示例")

    def test_cancel_rejects_stale_success_and_error_during_new_job(self):
        scheduled = []
        post = Mock(return_value={"text": "备选"})
        jobs = client.StudioJobs(lambda *args: scheduled.append(args), post)
        ok = Mock()
        err = Mock()
        jobs.start("draft", {"profile_path": ""}, ok, err)
        work, first_ok, first_error = scheduled.pop()
        response = work()
        first_id = post.call_args.args[1]["request_id"]
        jobs.cancel()
        cancel, _, _ = scheduled.pop()
        cancel()
        self.assertEqual(post.call_args.args, ("/api/studio/cancel", {"request_id": first_id}))
        jobs.start("draft", {"profile_path": ""}, ok, err)
        first_ok(response)
        first_error(RuntimeError("迟到的任务"))
        self.assertTrue(jobs.active)
        ok.assert_not_called()
        err.assert_not_called()
        work, done, _ = scheduled.pop()
        done(work())
        self.assertNotEqual(post.call_args.args[1]["request_id"], first_id)
        self.assertIsNone(jobs.active)
        ok.assert_called_once_with({"text": "备选"})

    def test_exclusions_are_bounded_and_deduplicated(self):
        directions = [{"title": f"走向{i}", "event": "起因", "choice": "选择", "consequence": "结果"}
                      for i in range(13)]
        excluded = client.exclude_directions([], directions)
        self.assertEqual(len(excluded), 12)
        self.assertEqual(client.exclude_directions(excluded, directions[-1:]), excluded)
        self.assertIn("选择", excluded[-1])

    def test_free_draft_exclusion_keeps_only_bounded_excerpt(self):
        draft = "开头" + "旧情节" * 400 + "中段" + "旧情节" * 400 + "结局"
        excluded = client.exclude_directions([], [], rejected_draft=draft)
        self.assertEqual(len(excluded), 1)
        self.assertLessEqual(len(excluded[0]), 1000)
        self.assertIn("开头", excluded[0])
        self.assertIn("结局", excluded[0])
        self.assertNotIn("中段", excluded[0])
        self.assertEqual(client.exclude_directions([], [], rejected_draft=" "), [])

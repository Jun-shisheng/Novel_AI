"""工作台 API 的离线回归测试。"""
import asyncio
import json
import sys
import unittest
from collections import OrderedDict
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from main import app


def direction(title, event, choice, consequence):
    return {"title": title, "event": event, "choice": choice, "consequence": consequence}


DIRECTIONS = [
    direction("追问", "守门人交出可疑票据", "林遥当面质问", "旧盟友拒绝帮忙"),
    direction("撤退", "涨潮冲毁港口道路", "林遥独自寻找渡口", "同伴困在仓库"),
    direction("交易", "商贩认出失踪者的印章", "林遥用自己的信物交换情报", "身世开始暴露"),
]


class StudioTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.model = self.enterContext(patch("studio.chat_completion", new_callable=AsyncMock))
        self.config = self.enterContext(patch("studio.load_config", return_value={"memory_enabled": True}))
        self.memory = self.enterContext(patch("studio.select_sources", return_value=["[第二章 · 第1段] 铜钥匙留在仓库。 "]))

    async def post(self, endpoint, **fields):
        return await self.client.post("/api/studio/" + endpoint, json={"request_id": uuid4().hex, **fields})

    def model_data(self):
        return json.loads(self.model.await_args.args[0][1]["content"])

    async def test_plan_repairs_same_plot_with_different_title(self):
        duplicate = {**DIRECTIONS[0], "title": "对峙"}
        self.model.side_effect = [
            json.dumps({"directions": [DIRECTIONS[0], duplicate, DIRECTIONS[1]]}),
            json.dumps({"directions": DIRECTIONS}),
        ]
        response = await self.post("plan", intent="让林遥找到可靠的线索")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"directions": DIRECTIONS, "sources": []})
        self.assertEqual(self.model.await_count, 2)
        self.assertIn("上次返回", self.model.await_args.args[0][0]["content"])

    async def test_plan_rejects_excluded_paths_and_bad_structure(self):
        blocked = "追问：守门人交出可疑票据，林遥当面质问，旧盟友拒绝帮忙。"
        self.model.side_effect = ['{"directions": []}', json.dumps({"directions": DIRECTIONS})]
        response = await self.post("plan", excluded=[blocked])
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.model.await_count, 2)
        self.assertEqual(self.model_data()["排除的剧情路线"], [blocked])

    async def test_plan_repairs_excessive_title_and_rejects_excessive_beat(self):
        long_title = {**DIRECTIONS[0], "title": "标题" * 7}
        long_beat = {**DIRECTIONS[0], "choice": "很长的选择" * 11}
        self.model.side_effect = [
            json.dumps({"directions": [long_title, *DIRECTIONS[1:]]}),
            json.dumps({"directions": DIRECTIONS}),
            json.dumps({"directions": [long_beat, *DIRECTIONS[1:]]}),
            json.dumps({"directions": [long_beat, *DIRECTIONS[1:]]}),
        ]
        self.assertEqual((await self.post("plan")).json()["directions"], DIRECTIONS)
        self.assertEqual((await self.post("plan")).status_code, 502)

    async def test_draft_uses_direction_style_and_selected_local_sources(self):
        self.model.return_value = "林遥收起船票，往渡口走去。"
        response = await self.post(
            "draft", doc_path="D:/小说/渡口.docx", prior_text="未检索到的早期正文。铜钥匙留在仓库。",
            context_before="涨潮了。", direction="独自找渡口", intent="让林遥暂时离开同伴",
            style="避免密集比喻", sample="她停了一下。", target_length=180, style_tags=["克制"],
            excluded=["向守门人追问"],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["text"], self.model.return_value)
        self.assertEqual(response.json()["sources"], self.memory.return_value)
        self.assertEqual(self.memory.call_args.args[0], "未检索到的早期正文。铜钥匙留在仓库。")
        model_data = self.model_data()
        self.assertEqual(model_data["已选剧情方向"], "独自找渡口")
        self.assertEqual(model_data["排除的剧情路线"], ["向守门人追问"])
        self.assertEqual(model_data["作者风格说明"], "避免密集比喻")
        self.assertEqual(model_data["作品已有风格标签"], ["克制"])
        self.assertEqual(model_data["目标字数（约）"], 180)
        self.assertNotIn("未检索到的早期正文", self.model.await_args.args[0][1]["content"])

    async def test_free_draft_without_memory(self):
        self.config.return_value = {"memory_enabled": False}
        self.model.return_value = "风把纸吹过门槛。"
        response = await self.post("draft", prior_text="已有长文", style_tags=["冷峻"])
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])
        self.memory.assert_not_called()

    async def test_memory_limit_respects_config_and_recovers_invalid_values(self):
        self.model.return_value = "风把纸吹过门槛。"
        for configured, expected in ((2, 2), (500, 8), ("无效", 4), (0, 0)):
            with self.subTest(configured=configured):
                self.config.return_value = {"memory_retrieve_top_k": configured}
                self.memory.reset_mock()
                response = await self.post("draft", prior_text="已有长文")
                self.assertEqual(response.status_code, 200)
                if expected:
                    self.assertEqual(self.memory.call_args.kwargs["limit"], expected)
                else:
                    self.memory.assert_not_called()
                    self.assertEqual(response.json()["sources"], [])

    async def test_draft_edit_modes_require_and_use_original(self):
        self.model.return_value = "她推开门。"
        for mode, verb in (("polish", "润色"), ("rewrite", "改写")):
            with self.subTest(mode=mode):
                empty = await self.post("draft", action=mode, text="   ")
                self.assertEqual(empty.status_code, 400)
                response = await self.post("draft", action=mode, text="她开门了。")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.model_data()["选中原文"], "她开门了。")
                self.assertIn(verb, self.model.await_args.args[0][0]["content"])
                self.assertIn("保留原文的剧情事件和叙事视角", self.model.await_args.args[0][0]["content"])

    async def test_review_returns_only_results_with_supplied_evidence(self):
        valid = {"issues": [{"detail": "钥匙的位置与前文冲突", "evidence": "铜钥匙留在仓库。"}],
                 "suggestion": "交代她何时回去取了钥匙。"}
        uncited = {**valid, "issues": [{"detail": "钥匙的位置与前文冲突", "evidence": "书房有备用钥匙。"}]}
        self.model.side_effect = [json.dumps(valid), json.dumps(uncited), '{"issues":[]}',
                                  '{"issues":[],"suggestion":""}']
        args = {"text": "林遥拿着铜钥匙登船。", "prior_text": "铜钥匙留在仓库。"}
        response = await self.post("review", **args)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {**valid, "sources": self.memory.return_value})
        for _ in range(2):
            malformed = await self.post("review", **args)
            self.assertEqual(malformed.status_code, 502)
        clean = await self.post("review", **args)
        self.assertEqual(clean.json()["issues"], [])

    async def test_review_edit_uses_and_can_cite_the_original_selection(self):
        self.model.return_value = json.dumps({
            "issues": [{"detail": "候选改变了原文叙事视角", "evidence": "我看见林遥登上渡船。"}],
            "suggestion": "恢复第一人称视角。",
        })
        args = {"text": "他看见林遥登上渡船。", "original_text": "我看见林遥登上渡船。"}
        for action in ("polish", "rewrite"):
            with self.subTest(action=action):
                response = await self.post("review", action=action, **args)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self.model_data()["选中原文"], args["original_text"])
                self.assertIn("是否改变事件、因果或叙事视角", self.model.await_args.args[0][0]["content"])
        self.assertEqual((await self.post("review", **args)).status_code, 502)
        self.assertNotIn("选中原文", self.model_data())

    async def test_cancel_is_per_request_and_cleans_up(self):
        entered = asyncio.Event()
        other_entered = asyncio.Event()
        release = asyncio.Event()

        async def generate(messages, **_):
            data = json.loads(messages[1]["content"])
            if data["作者本次意图"] == "第一篇":
                entered.set()
            else:
                other_entered.set()
            await release.wait()
            return "正文"

        self.model.side_effect = generate
        first_id = uuid4().hex
        second_id = uuid4().hex
        first = asyncio.create_task(self.post("draft", request_id=first_id, intent="第一篇"))
        second = asyncio.create_task(self.post("draft", request_id=second_id, intent="第二篇"))
        try:
            await asyncio.wait_for(asyncio.gather(entered.wait(), other_entered.wait()), timeout=2)
            duplicate = await self.post("draft", request_id=first_id.upper())
            self.assertEqual(duplicate.status_code, 409)
            cancelled = await self.post("cancel", request_id=first_id.upper())
            self.assertEqual(cancelled.json(), {"cancelled": True})
            self.assertEqual((await asyncio.wait_for(first, timeout=2)).status_code, 409)
            self.assertFalse(second.done())
            self.assertEqual((await self.post("cancel", request_id=first_id)).json(), {"cancelled": False})
        finally:
            release.set()
            await asyncio.gather(first, second, return_exceptions=True)
        self.assertEqual(second.result().status_code, 200)
        self.assertEqual((await self.post("draft", request_id=first_id)).status_code, 200)

    async def test_cancel_before_request_registration_avoids_model_call(self):
        request_id = uuid4().hex
        self.assertEqual((await self.post("cancel", request_id=request_id)).json(), {"cancelled": True})
        response = await self.post("draft", request_id=request_id)
        self.assertEqual(response.status_code, 409)
        self.model.assert_not_awaited()
        self.assertEqual((await self.post("cancel", request_id=request_id)).json(), {"cancelled": False})

    async def test_cancel_history_expires_and_has_a_fixed_size(self):
        self.model.return_value = "正文"
        oldest = uuid4().hex
        recent = uuid4().hex
        expiring = uuid4().hex
        with (
            patch("studio._recent", OrderedDict()),
            patch("studio._RECENT_LIMIT", 1),
            patch("studio.monotonic", return_value=100.0) as now,
        ):
            await self.post("cancel", request_id=oldest)
            await self.post("cancel", request_id=recent)
            self.assertEqual((await self.post("draft", request_id=oldest)).status_code, 200)
            self.assertEqual((await self.post("cancel", request_id=oldest)).json(), {"cancelled": False})
            await self.post("cancel", request_id=expiring)
            now.return_value = 170.0
            self.assertEqual((await self.post("draft", request_id=expiring)).status_code, 200)

    async def test_invalid_input_does_not_reach_model(self):
        self.assertEqual((await self.post("plan", request_id="invalid")).status_code, 422)
        self.assertEqual((await self.post("draft", target_length=5001)).status_code, 422)
        self.assertEqual((await self.post("review", original_text="长" * 24001)).status_code, 422)
        self.assertEqual((await self.post("review", text="\n")).status_code, 400)
        self.model.assert_not_awaited()

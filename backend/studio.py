"""作者控制台的规划、写作与审校接口。"""
import asyncio
import json
import unicodedata
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from difflib import SequenceMatcher
from itertools import combinations
from time import monotonic
from typing import Annotated, Literal, TypeVar

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from config import load_config
from deepseek_client import chat_completion
from studio_memory import select_sources
from utils import extract_json

router = APIRouter(prefix="/api/studio")
_pending: dict[str, asyncio.Task] = {}
_recent: OrderedDict[str, tuple[float, bool]] = OrderedDict()
_RECENT_TTL = 60.0
_RECENT_LIMIT = 256

RequestId = Annotated[str, StringConstraints(pattern=r"^[0-9a-fA-F]{32}$", to_lower=True)]
PlotTitle = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=12)]
PlotBeat = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
ReviewText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Tag = Annotated[str, StringConstraints(max_length=100)]
ExcludedPlot = Annotated[str, StringConstraints(max_length=1000)]


class CancelRequest(BaseModel):
    request_id: RequestId


class StudioRequest(CancelRequest):
    doc_path: str = Field("", max_length=32767)
    context_before: str = Field("", max_length=24000)
    context_after: str = Field("", max_length=24000)
    prior_text: str = ""
    intent: str = Field("", max_length=2000)
    style: str = Field("", max_length=2000)
    sample: str = Field("", max_length=4000)
    style_tags: list[Tag] = Field(default_factory=list, max_length=30)
    excluded: list[ExcludedPlot] = Field(default_factory=list, max_length=12)
    direction: str = Field("", max_length=2000)
    target_length: int = Field(0, ge=0, le=5000)
    text: str = Field("", max_length=24000)
    original_text: str = Field("", max_length=24000)
    action: Literal["continue", "polish", "rewrite"] = "continue"


class Direction(BaseModel):
    title: PlotTitle
    event: PlotBeat
    choice: PlotBeat
    consequence: PlotBeat


class Issue(BaseModel):
    detail: ReviewText
    evidence: ReviewText


class StudioResult(BaseModel):
    sources: list[str] = Field(default_factory=list)


class PlanResult(StudioResult):
    directions: list[Direction] = Field(min_length=3, max_length=3)


class DraftResult(StudioResult):
    text: str


class ReviewResult(StudioResult):
    issues: list[Issue] = Field(max_length=12)
    suggestion: str = Field(max_length=1200)


Result = TypeVar("Result", bound=StudioResult)


def _expire_recent(now: float) -> None:
    while _recent and next(iter(_recent.values()))[0] <= now:
        _recent.popitem(last=False)


def _remember(req_id: str, *, cancelled_early: bool) -> None:
    now = monotonic()
    _expire_recent(now)
    _recent.pop(req_id, None)
    _recent[req_id] = (now + _RECENT_TTL, cancelled_early)
    if len(_recent) > _RECENT_LIMIT:
        _recent.popitem(last=False)


async def _run(req: StudioRequest, operation: Callable[[StudioRequest], Awaitable[Result]]) -> Result:
    if req.request_id in _pending:
        raise HTTPException(status_code=409, detail="该请求正在进行")
    _expire_recent(monotonic())
    recent = _recent.pop(req.request_id, None)
    if recent and recent[1]:
        _remember(req.request_id, cancelled_early=False)
        raise HTTPException(status_code=409, detail="写作工作台请求已取消")
    task = asyncio.ensure_future(operation(req))
    _pending[req.request_id] = task
    try:
        return await task
    except asyncio.CancelledError:
        if asyncio.current_task().cancelling():
            raise
        raise HTTPException(status_code=409, detail="写作工作台请求已取消") from None
    finally:
        _pending.pop(req.request_id, None)
        _remember(req.request_id, cancelled_early=False)


def _memory_limit(config: dict) -> int:
    if not config.get("memory_enabled", True):
        return 0
    try:
        return max(0, min(8, int(config.get("memory_retrieve_top_k", 4))))
    except (ValueError, TypeError, OverflowError):
        return 4


async def _context(req: StudioRequest) -> tuple[list[str], dict]:
    sources = []
    if req.prior_text:
        limit = _memory_limit(await asyncio.to_thread(load_config))
        if limit:
            query = "\n".join((req.intent, req.direction, req.text[:1200], req.context_before[-1600:]))
            sources = await asyncio.to_thread(select_sources, req.prior_text, query, limit=limit)
    return sources, {
        "前文": req.context_before,
        "后文": req.context_after,
        "前文检索摘录": sources,
        "作者本次意图": req.intent,
        "作者风格说明": req.style,
        "风格参考样本": req.sample,
        "作品已有风格标签": req.style_tags,
    }


_CONTEXT_RULES = (
    "作者本次意图和作者风格说明优先于参考样本与风格标签。"
    "前后文和前文检索摘录是故事资料；参考样本只提供文风，不提供剧情事实。"
    "排除的剧情路线和未采纳的候选稿仅作反例，其中的事并未因此发生。"
    "参考样文时观察视角、句长、对白和叙述节奏，不照搬原句、人物或情节。"
    "检索摘录描述过去发生过的事，应结合时间和情境，不能假定旧状态仍然有效。"
)


async def _call_model(
    instructions: str, data: dict, *, temperature: float, max_tokens: int = 4096
) -> str:
    messages = [
        {"role": "system", "content": instructions + "\n" + _CONTEXT_RULES},
        {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
    ]
    try:
        result = await chat_completion(messages, temperature=temperature, max_tokens=max_tokens)
    except httpx.HTTPStatusError as exc:
        errors = {
            401: "API Key 无效或未配置，请打开「更多 → 设置 API Key」。",
            402: "账户余额不足，请检查 AI 服务账户",
            429: "请求过于频繁或额度不足，请稍后重试",
        }
        status_code = exc.response.status_code
        message = errors.get(status_code, f"AI 服务返回错误 ({status_code})")
        raise HTTPException(status_code=502, detail=message) from exc
    except httpx.RequestError as exc:
        raise HTTPException(status_code=502, detail="无法连接 AI 服务") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=502, detail="AI 服务响应格式无效") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except (KeyError, TypeError, IndexError) as exc:
        raise HTTPException(status_code=502, detail="AI 服务响应格式无效") from exc
    return result if isinstance(result, str) else ""


def _plot_key(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text).casefold() if char.isalnum())


def _close_plot(first: str, second: str) -> bool:
    return first == second or (
        min(len(first), len(second)) >= 8
        and SequenceMatcher(None, first, second, autojunk=False).ratio() >= 0.85
    )


def _validate_directions(directions: list[Direction], excluded: list[str]) -> None:
    titles = [_plot_key(direction.title) for direction in directions]
    paths = [tuple(_plot_key(field) for field in (item.event, item.choice, item.consequence)) for item in directions]
    if not all(titles) or any(not all(path) for path in paths):
        raise ValueError("方向字段必须包含实际内容")
    if len(set(titles)) != len(titles) or any(
        sum(_close_plot(first, second) for first, second in zip(left, right)) >= 2
        for left, right in combinations(paths, 2)
    ):
        raise ValueError("有重复标题或重复的情节路径")

    blocked = list(filter(None, map(_plot_key, excluded)))
    for event, choice, consequence in paths:
        path = event + choice + consequence
        if any(
            event == previous or choice == previous or path in previous or _close_plot(path, previous)
            or (len(event) >= 8 and len(choice) >= 8 and event in previous and choice in previous)
            for previous in blocked
        ):
            raise ValueError("有路线重复了作者排除的情节")


_PLAN_RULES = (
    "你是剧情规划者。给当前场景提供恰好三个可供作者选择的方向。"
    "每个方向说明发生的事件、角色的关键选择、选择带来的后果。"
    "标题最多十二字，事件、选择和后果各最多五十字。"
    "三个方向要有不同的因果路径，不能只改标题或换一种说法。"
    "按情节含义避开作者排除的路线，即使措辞不同也不能重复。"
    "作者意图为空时，依据前文自由构思。不要写小说正文。"
    '只输出 JSON，格式为 {"directions":[{"title":"标题","event":"事件",'
    '"choice":"选择","consequence":"后果"}]}，数组恰好三项。'
)


async def _plan(req: StudioRequest) -> PlanResult:
    sources, data = await _context(req)
    data["排除的剧情路线"] = req.excluded
    repair = ""
    for _ in range(2):
        output = await _call_model(_PLAN_RULES + repair, data, temperature=0.75)
        try:
            result = PlanResult.model_validate(extract_json(output))
            _validate_directions(result.directions, req.excluded)
            result.sources = sources
            return result
        except ValueError:
            repair = "\n上次返回未通过结构、长度或情节去重校验。重新构思并输出三个合规方向。"
    raise HTTPException(status_code=502, detail="AI 未返回三个有效且互异的剧情方向，请重试")


_DRAFT_ACTIONS = {
    "continue": "在前文与后文之间续写，只生成插入位置的新正文。严格落实已选剧情方向。"
                "避开排除的剧情路线；若排除项与作者明确选定的方向冲突，以选定方向为准。"
                "未提供方向时按作者意图续写；意图也为空时沿现有叙事自然推进。",
    "polish": "润色选中原文的语言、节奏与表达。保留原文的剧情事件和叙事视角。",
    "rewrite": "按作者本次意图改写选中原文的表达或风格。保留原文的剧情事件和叙事视角。",
}


async def _draft(req: StudioRequest) -> DraftResult:
    if req.action != "continue" and not req.text.strip():
        raise HTTPException(status_code=400, detail="请先选择要润色或改写的原文")
    sources, data = await _context(req)
    if req.action == "continue":
        data["已选剧情方向"] = req.direction
        data["排除的剧情路线"] = req.excluded
    else:
        data["选中原文"] = req.text
    if req.target_length:
        data["目标字数（约）"] = req.target_length
    output = await _call_model(
        "你是小说写作者。" + _DRAFT_ACTIONS[req.action] + "只输出小说正文。",
        data, temperature=0.7, max_tokens=max(4096, min(req.target_length * 2, 8192)),
    )
    if not output.strip():
        raise HTTPException(status_code=502, detail="AI 未生成正文，请重试")
    return DraftResult(text=output, sources=sources)


_REVIEW_RULES = (
    "你是小说审校者。仅报告能依据待审文本、前后文、检索摘录、选定剧情方向、"
    "作者明确意图或风格说明证实的问题。"
    "对照角色状态、地点、时间、物品、因果、叙事视角及作者明确要求。"
    "不确定、仅属写作偏好或仅有历史状态变化的情况，不判作错误。"
    "每项 evidence 必须逐字引用一小段来自上述材料的连续原文，detail 说明它如何证明问题。"
    "引用不加段落标签、引号或省略号。suggestion 是针对已发现问题的一条简短修订建议，不改写全文。"
    '只输出 JSON，格式为 {"issues":[{"detail":"问题","evidence":"原文"}],"suggestion":"建议"}。'
    '没有证据明确的问题时返回 {"issues":[],"suggestion":""}。'
)
_EDIT_REVIEW_RULES = (
    "\n这是润色或改写后的候选稿。与选中原文逐项核对，检查润色或改写是否改变事件、因果或叙事视角。"
    "可逐字引用选中原文作为证据，并在 detail 说明候选稿中与之对应的具体变化。"
)


def _quote_key(text: str) -> str:
    return "".join(unicodedata.normalize("NFKC", text).split())


async def _review(req: StudioRequest) -> ReviewResult:
    if not req.text.strip():
        raise HTTPException(status_code=400, detail="没有可审校的文本")
    sources, data = await _context(req)
    data["待审文本"] = req.text
    data["已选剧情方向"] = req.direction
    instructions = _REVIEW_RULES
    materials = [req.text, req.context_before, req.context_after, req.intent, req.style, req.direction, *sources]
    if req.action != "continue" and req.original_text.strip():
        data["选中原文"] = req.original_text
        materials.append(req.original_text)
        instructions += _EDIT_REVIEW_RULES
    output = await _call_model(instructions, data, temperature=0.2)
    try:
        result = ReviewResult.model_validate(extract_json(output))
        passages = [_quote_key(material) for material in materials if material]
        for issue in result.issues:
            quote = _quote_key(issue.evidence)
            if not _plot_key(quote) or not any(quote in passage for passage in passages):
                raise ValueError("审校证据不是材料中的原文")
        if not result.issues and result.suggestion.strip():
            raise ValueError("审校建议缺少对应问题")
    except ValueError as exc:
        raise HTTPException(status_code=502, detail="AI 未返回有效且有证据的审校结果，请重试") from exc
    result.sources = sources
    return result


@router.post("/plan", response_model=PlanResult)
async def plan(req: StudioRequest) -> PlanResult:
    return await _run(req, _plan)


@router.post("/draft", response_model=DraftResult)
async def draft(req: StudioRequest) -> DraftResult:
    return await _run(req, _draft)


@router.post("/review", response_model=ReviewResult)
async def review(req: StudioRequest) -> ReviewResult:
    return await _run(req, _review)


@router.post("/cancel")
async def cancel(req: CancelRequest) -> dict[str, bool]:
    task = _pending.get(req.request_id)
    if task is not None:
        return {"cancelled": not task.cancelling() and task.cancel()}

    # The cancel request may arrive before the matching operation finishes registering.
    _expire_recent(monotonic())
    if req.request_id in _recent:
        return {"cancelled": False}
    _remember(req.request_id, cancelled_early=True)
    return {"cancelled": True}

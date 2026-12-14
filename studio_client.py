"""写作台本地偏好和请求生命周期。此模块不访问 Word COM。"""
import json
import sqlite3
import threading
import uuid
from contextlib import closing

from database import DB_DIR


def read_profile(path: str) -> dict:
    """只读取本书的作者样文、规则和旧版风格标签，不引入全文剧情概要。"""
    profile = {"style": "", "sample": "", "style_tags": []}
    db_path = DB_DIR / "summaries.db"
    if not path or not db_path.exists():
        return profile
    with closing(sqlite3.connect(db_path, timeout=1)) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "writing_profiles" in tables:
            row = db.execute(
                "SELECT style, sample FROM writing_profiles WHERE doc_path = ?", (path,)
            ).fetchone()
            if row:
                profile.update(style=row[0], sample=row[1])
        if "style_tags" in tables:
            row = db.execute("SELECT tags_json FROM style_tags WHERE doc_path = ?", (path,)).fetchone()
            if row:
                try:
                    tags = json.loads(row[0])
                except (ValueError, TypeError):
                    tags = []
                if isinstance(tags, list):
                    profile["style_tags"] = [tag[:100] for tag in tags if isinstance(tag, str)][:30]
    return profile


def save_profile(path: str, style: str, sample: str) -> None:
    if not path or path == "default":
        raise ValueError("请先保存 Word 文档，再设置本书风格。")
    if len(style) > 2000 or len(sample) > 4000:
        raise ValueError("风格说明限 2000 字，样文限 4000 字。")
    with closing(sqlite3.connect(DB_DIR / "summaries.db", timeout=1)) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS writing_profiles ("
            "doc_path TEXT PRIMARY KEY, style TEXT NOT NULL, sample TEXT NOT NULL)"
        )
        if style or sample:
            db.execute(
                "INSERT OR REPLACE INTO writing_profiles (doc_path, style, sample) VALUES (?,?,?)",
                (path, style, sample),
            )
        else:
            db.execute("DELETE FROM writing_profiles WHERE doc_path = ?", (path,))


def direction_text(item: dict) -> str:
    return f"{item['title']}：{item['event']} → {item['choice']} → {item['consequence']}"


def exclude_directions(previous: list[str], directions: list[dict], *, rejected_draft: str = "") -> list[str]:
    """换组时只排除本场的因果走向，不把它们当成已经发生的情节。"""
    combined = previous + [direction_text(item)[:1000] for item in directions]
    if rejected_draft.strip():
        # 直接起草没有结构化路线。仅提供开头和结尾作为反例，避免把全文重复发给模型。
        snippet = rejected_draft.strip()
        if len(snippet) > 960:
            snippet = snippet[:470] + "…" + snippet[-490:]
        combined.append("未采纳的候选稿（避开其中的事件和结果）：" + snippet)
    return list(dict.fromkeys(combined))[-12:]


class StudioJobs:
    """每次操作只允许当前请求的回调更新预览，包括取消后马上再次发起的情况。"""

    def __init__(self, submit, post):
        self.submit = submit
        self.post = post
        self.active = None

    def start(self, stage: str, payload: dict, on_success, on_error):
        if self.active:
            raise ValueError("请先等待当前任务完成，或点击停止。")
        request_id = uuid.uuid4().hex
        cancelled = threading.Event()
        body = dict(payload)
        profile_path = body.pop("profile_path")
        self.active = (request_id, cancelled)

        def work():
            profile = read_profile(profile_path)
            if cancelled.is_set():
                return
            return self.post(
                "/api/studio/" + stage,
                {**body, **profile, "request_id": request_id},
                timeout=600,
            )

        def finish(callback, result):
            if cancelled.is_set():
                return
            self.active = None
            callback(result)

        self.submit(work, lambda result: finish(on_success, result), lambda exc: finish(on_error, exc))

    def cancel(self):
        if not self.active:
            return
        request_id, cancelled = self.active
        self.active = None
        cancelled.set()
        self.submit(
            lambda: self.post("/api/studio/cancel", {"request_id": request_id}, timeout=5),
            None,
            lambda _exc: None,
        )

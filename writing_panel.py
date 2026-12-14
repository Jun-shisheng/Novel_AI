"""Word 悬浮写作台。所有 Word 和 Tk 操作均由启动器主线程调用。"""
import sqlite3
import tkinter as tk
from pathlib import Path

import customtkinter as ctk
import pywintypes

from studio_client import (
    StudioJobs,
    direction_text,
    exclude_directions,
    read_profile,
    save_profile,
)
from studio_word import capture

FONT = ("Microsoft YaHei UI", 13)
SMALL = ("Microsoft YaHei UI", 12)
BOLD = ("Microsoft YaHei UI", 14, "bold")
MUTED = ("#54667A", "#ADBBCD")
ACCENT = ("#2959A1", "#376FC3")
HOVER = ("#204986", "#2D5DA3")
SURFACE = ("#FFFFFF", "#242B36")
SOFT = ("#E9EFF8", "#303D50")
LINE = ("#D3DFEE", "#42526A")
INK = ("#20344F", "#E8EFFB")
MODES = {
    "续写": ("continue", "本场想怎么写？", "在光标处续写。有选区时从选区末尾接着写。"),
    "润色": ("polish", "哪些地方需要润色？", "在 Word 选中原文，润色时保留原意和事件。"),
    "改写": ("rewrite", "希望改成什么风格？", "在 Word 选中原文，可指定节奏、语气和表达方式。"),
    "审校": ("review", "想重点检查什么？", "选中文稿，检查情节、人物和本书风格。"),
}


def _frame(parent):
    return ctk.CTkFrame(parent, fg_color="transparent", corner_radius=0)


def _label(parent, text, *, muted=False, font=FONT, **kwargs):
    return ctk.CTkLabel(
        parent, text=text, font=font, text_color=MUTED if muted else INK,
        anchor="w", justify="left", height=23, **kwargs,
    )


def _button(parent, text, command, *, primary=False, width=76):
    return ctk.CTkButton(
        parent, text=text, command=command, width=width, height=34, font=FONT,
        fg_color=ACCENT if primary else SOFT, hover_color=HOVER if primary else LINE,
        text_color="white" if primary else INK, corner_radius=8,
    )


def _textbox(parent, height, value="", readonly=False):
    widget = ctk.CTkTextbox(
        parent, height=height, font=FONT, wrap="char", border_width=1, border_color=LINE,
        corner_radius=9, fg_color=SURFACE, text_color=INK, spacing3=3, undo=True,
    )
    widget.insert("1.0", value.replace("\r\n", "\n").replace("\r", "\n"))
    widget.edit_reset()
    if readonly:
        widget.configure(state="disabled")
    return widget


def _text(box):
    return box.get("1.0", "end-1c")


class WritingPanel:
    def __init__(self, root, word, *, post, submit, apply_text, tools, settings, streaming):
        self.root = root
        self.word = word
        self.jobs = StudioJobs(submit, post)
        self.apply_text = apply_text
        self.tools = tools
        self.settings = settings
        self.streaming = streaming
        self.anchor = None
        self.directions = []
        self.excluded = []
        self.direction = ""
        self.sources = []
        self.candidate = None
        self.previous_draft = ""
        self.scroll_host = None
        self.mode = "续写"
        self.intents = {name: "" for name in MODES}
        self.length = tk.StringVar(master=root, value="")
        self.pinned = tk.BooleanVar(master=root, value=True)

        root.title("Novel AI  ·  写作台")
        root.configure(fg_color=("#F6F9FD", "#1A202A"))
        root.minsize(380, 465)
        scale = root._get_window_scaling()
        width = 424
        height = min(510, max(465, int((root.winfo_screenheight() - 110) / scale)))
        left = max(0, root.winfo_screenwidth() - round(width * scale) - 36)
        root.geometry(f"{width}x{height}+{left}+36")
        root.attributes("-topmost", True)
        root.grid_columnconfigure(0, weight=1)
        root.grid_rowconfigure(2, weight=1)
        self._build_header()
        self.body = _frame(root)
        self.body.grid(row=2, column=0, sticky="nsew", padx=16, pady=(12, 0))
        self._build_footer()
        self._show_home()
        self.set_status("点「本书风格」可设置写作偏好和参考样文。")
        root.bind("<Escape>", self._escape)

    def _build_header(self):
        row = _frame(self.root)
        row.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 10))
        _label(row, "写作台", font=("Microsoft YaHei UI", 19, "bold")).pack(side="left")
        _button(row, "收起", self.toggle, width=54).pack(side="right")
        pin = ctk.CTkSwitch(
            row, text="置顶", variable=self.pinned, font=SMALL, width=76,
            switch_width=32, switch_height=18, progress_color=ACCENT,
            command=lambda: self.root.attributes("-topmost", self.pinned.get()),
        )
        pin.pack(side="right", padx=(0, 8))
        self.tabs = ctk.CTkSegmentedButton(
            self.root, values=list(MODES), command=self._switch_mode, height=36, font=FONT,
            selected_color=("#BFD7F9", "#385E8C"), selected_hover_color=("#B4CEF0", "#436894"), fg_color=SOFT,
            unselected_color=SOFT, unselected_hover_color=LINE, text_color=INK,
        )
        self.tabs.grid(row=1, column=0, sticky="ew", padx=16)
        self.tabs.set(self.mode)

    def _build_footer(self):
        footer = _frame(self.root)
        footer.grid(row=3, column=0, sticky="ew", padx=16, pady=(6, 14))
        self.message = _label(footer, "", muted=True, font=SMALL, wraplength=336)
        self.message.pack(fill="x", pady=(0, 8))
        row = _frame(footer)
        row.pack(fill="x")
        row.grid_columnconfigure((0, 1, 2, 3), weight=1, uniform="footer")
        self.menu = tk.Menu(self.root, tearoff=False, font=("Microsoft YaHei UI", 10))
        for title, command in self.tools.items():
            if title not in ("撤销", "故事记忆"):
                self.menu.add_command(label=title, command=command)
        actions = [
            ("本书风格", self._edit_profile), ("故事记忆", self.tools["故事记忆"]),
            ("撤销", self.tools["撤销"]), ("更多  ▾", self._open_menu),
        ]
        for i, (name, handler) in enumerate(actions):
            button = _button(row, name, handler, width=64)
            button.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 5, 0))
        self.more = button

    def _open_menu(self):
        try:
            self.menu.tk_popup(self.more.winfo_rootx(), self.more.winfo_rooty() + self.more.winfo_height())
        finally:
            self.menu.grab_release()

    def toggle(self):
        if self.root.state() in ("iconic", "withdrawn"):
            self.root.deiconify()
            self.root.lift()
        else:
            self.root.iconify()

    def _escape(self, _event):
        if self.jobs.active:
            self.cancel()
        elif self.root.state() == "normal":
            self.root.iconify()

    def set_status(self, message):
        self.message.configure(text=str(message).replace("\n", " ")[:100])

    def _clear_body(self):
        for widget in self.body.winfo_children():
            if widget is self.scroll_host:
                widget.pack_forget()
                for card in self.options.winfo_children():
                    card.destroy()
            else:
                widget.destroy()

    def _switch_mode(self, mode):
        if self.jobs.active or self.candidate is not None:
            self.tabs.set(self.mode)
            self.set_status("请先停止生成，或处理当前候选稿。")
        elif mode != self.mode:
            self.intents[self.mode] = _text(self.intent)
            self.mode = mode
            self._reset_scene()

    def _reset_scene(self):
        self.anchor = None
        self.directions = []
        self.excluded = []
        self.direction = ""
        self.sources = []
        self.candidate = None
        self.previous_draft = ""
        self._show_home()
        self.set_status("已就绪，操作时读取 Word 当前文档。")

    def _show_home(self):
        self._clear_body()
        action, heading, help_text = MODES[self.mode]
        bar = _frame(self.body)
        bar.pack(fill="x", pady=(0, 5))
        _label(bar, heading, font=BOLD).pack(side="left")
        if self.anchor:
            _button(bar, "重新定位", self._new_scene, width=82).pack(side="right")
        self._previous_button(bar)
        self.intent = _textbox(self.body, 56 if self.directions else 88, self.intents[self.mode])
        self.intent.pack(fill="x")
        if self.anchor:
            help_text = f"{Path(self.anchor.doc_path).name[:28]}  ·  插入点 {self.anchor.start + 1}"
        _label(self.body, help_text, muted=True, font=SMALL, wraplength=330).pack(fill="x", pady=(5, 6))

        controls = _frame(self.body)
        controls.pack(side="bottom", fill="x", pady=(8, 0))
        if action == "continue":
            self._continue_controls(controls)
        else:
            label = "审校选区" if action == "review" else f"预览{self.mode}结果"
            _button(controls, label, self._run_selected, primary=True).pack(fill="x")
        if self.directions:
            self._show_options()
        else:
            description = {
                "continue": "例如，让他察觉信被人动过，却装作毫不知情。先别让苏晚出场。",
                "polish": "例如，压缩重复的心理描写，保留对话里的停顿。",
                "rewrite": "例如，用更口语化的短句，保留叙述视角和对白信息。",
                "review": "例如，检查人物此刻是否已经知道信的下落。",
            }
            _label(self.body, description[action], muted=True, font=SMALL, wraplength=320).pack(
                fill="x", pady=(6, 0)
            )

    def _new_scene(self):
        self.intents[self.mode] = ""
        self._reset_scene()

    def _continue_controls(self, controls):
        options = _frame(controls)
        options.pack(fill="x", pady=(0, 8))
        _label(options, "目标字数", muted=True, font=SMALL).pack(side="left", padx=(0, 8))
        entry = ctk.CTkEntry(
            options, textvariable=self.length, width=88, height=30, font=FONT, border_width=1,
            fg_color=SURFACE, border_color=LINE,
        )
        entry.pack(side="left")
        if self.excluded:
            _button(options, f"清空排除 ({len(self.excluded)})", self._clear_exclusions, width=108).pack(
                side="right"
            )
        else:
            _label(options, "留空不限，最多 5000 字", muted=True, font=SMALL).pack(side="right")
        row = _frame(controls)
        row.pack(fill="x")
        row.grid_columnconfigure((0, 1), weight=1, uniform="write")
        more = bool(self.directions)
        _button(
            row, "换一组走向" if more else "找 3 个走向", self.plan, primary=not more
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))
        _button(
            row, "按选择起草" if more else "直接起草", self.draft, primary=more
        ).grid(row=0, column=1, sticky="ew", padx=(4, 0))

    def _show_options(self):
        # 预览三个走向时利用窗口下方的空间，小屏幕可滚动。
        scale = self.root._get_window_scaling()
        space = self.root.winfo_screenheight() - self.root.winfo_rooty() - 64
        height = min(680, int(space / scale))
        if self.root.state() == "normal" and height > round(self.root.winfo_height() / scale):
            self.root.geometry(f"{round(self.root.winfo_width() / scale)}x{height}")
        # CTkScrollableFrame 会向整个应用注册滚轮事件，换组时复用同一容器。
        if self.scroll_host is None:
            self.scroll_host = _frame(self.body)
            self.options = ctk.CTkScrollableFrame(self.scroll_host, fg_color="transparent", corner_radius=0)
            self.options.pack(fill="both", expand=True)
        self.scroll_host.pack(fill="both", expand=True)
        self.options.master.yview_moveto(0)
        self.choice = tk.IntVar(master=self.root, value=0)
        for index, item in enumerate(self.directions):
            card = ctk.CTkFrame(self.options, corner_radius=10, fg_color=SURFACE, border_color=LINE, border_width=1)
            card.pack(fill="x", pady=(0, 6))
            row = _frame(card)
            row.pack(fill="x", padx=12, pady=(5, 1))
            radio = ctk.CTkRadioButton(
                row, text=item["title"][:15], variable=self.choice, value=index,
                fg_color=ACCENT, font=BOLD, radiobutton_height=17, radiobutton_width=17,
            )
            radio.pack(side="left")
            if len(self.directions) > 1:
                ctk.CTkButton(
                    row, text="排除", font=SMALL, width=48, height=24,
                    fg_color="transparent", hover_color=SOFT, text_color=MUTED,
                    command=lambda i=index: self._reject(i),
                ).pack(side="right")
            detail = _label(
                card, f"{item['event']} → {item['choice']} → {item['consequence']}",
                wraplength=288, font=SMALL, muted=True,
            )
            detail.pack(fill="x", padx=(34, 12), pady=(0, 6))
            detail.bind("<Button-1>", lambda _e, i=index: self.choice.set(i))

    def _reject(self, index):
        selected = self.directions[self.choice.get()]
        rejected = self.directions.pop(index)
        self.excluded = exclude_directions(self.excluded, [rejected])
        self.intents[self.mode] = _text(self.intent)
        self._show_home()
        if selected is not rejected:
            self.choice.set(self.directions.index(selected))
        self.set_status("本场将避开已排除的情节，可继续选择或换一组。")

    def _clear_exclusions(self):
        self.excluded = []
        self.intents[self.mode] = _text(self.intent)
        self._show_home()
        self.set_status("已清空本场排除记录。")

    def _capture(self, selection=False):
        if self.streaming():
            raise ValueError("请先停止快捷键流式续写。")
        settings = self.settings()
        editing = self.mode in ("润色", "改写")
        prefix = "polish" if editing else "continue"
        return capture(
            self.word, selection=selection,
            before_chars=max(0, min(24000, int(settings.get(prefix + "_before_chars", 500 if editing else 3000)))),
            after_chars=max(0, min(24000, int(settings.get(prefix + "_after_chars", 200 if editing else 500)))),
        )

    def _payload(self, anchor, *, text="", direction="", excluded=None):
        style_path = anchor.doc_path if self.word.ActiveDocument.Path else ""
        length = self.length.get().strip() if self.mode == "续写" else ""
        if length and (not length.isdecimal() or len(length) > 4 or not 1 <= int(length) <= 5000):
            raise ValueError("目标字数请填 1 至 5000 的整数，或留空。")
        intent = self.intents[self.mode].strip()
        if len(intent) > 2000 or len(text) > 24000:
            raise ValueError("本次要求限 2000 字，选区或候选稿限 24000 字。")
        return {
            "profile_path": style_path, "doc_path": anchor.doc_path,
            "context_before": anchor.context_before, "context_after": anchor.context_after,
            "prior_text": anchor.prior_text, "intent": intent, "direction": direction,
            "target_length": int(length or 0), "excluded": excluded or [], "text": text,
        }

    def plan(self):
        self._start("plan")

    def draft(self):
        self._start("draft")

    def _run_selected(self):
        self._start("review" if self.mode == "审校" else "draft")

    def _start(self, stage):
        if self.jobs.active:
            return
        has_draft = self.candidate is not None
        if not has_draft:
            self.intents[self.mode] = _text(self.intent)
        try:
            if self.anchor:
                self.anchor.checked_range(self.word)
                anchor = self.anchor
            else:
                anchor = self._capture(selection=self.mode != "续写")
            action = MODES[self.mode][0]
            text = _text(self.candidate) if has_draft else anchor.original
            if stage == "review" and not text.strip():
                raise ValueError("请先选中正文，或填写候选稿。")
            excluded = self.excluded
            direction = self.direction if has_draft else ""
            if stage == "plan":
                excluded = exclude_directions(
                    self.excluded, self.directions, rejected_draft=text if has_draft and not direction else "",
                )
                direction = ""
            elif self.directions and not has_draft:
                direction = direction_text(self.directions[self.choice.get()])
            payload = self._payload(anchor, text="" if stage == "plan" else text, direction=direction, excluded=excluded)
            if stage == "draft":
                payload["action"] = action
            elif has_draft and anchor.original:
                payload["original_text"] = anchor.original
                payload["action"] = action
        except (ValueError, TypeError, pywintypes.com_error) as exc:
            self.set_status(str(exc) or "请先打开 Word 文档。")
            return

        def complete(result):
            self._end_busy()
            self.anchor = anchor
            self.sources = result.get("sources", [])
            if stage == "plan":
                if has_draft:
                    self.previous_draft = text
                    self.candidate = None
                    self.direction = ""
                self.excluded = excluded
                self.directions = result["directions"]
                self._show_home()
                self.set_status("选择一个走向，或换一组以排除当前走向。")
            elif stage == "draft":
                self.direction = direction
                self._show_candidate(result["text"])
                self.set_status("可直接编辑候选稿，采纳后写入 Word。")
            else:
                self._show_review(result)

        def failed(exc):
            self._end_busy()
            self.set_status(f"本次任务未完成 · {exc}")

        self.jobs.start(stage, payload, complete, failed)
        self._begin_busy({"plan": "正在构思不同走向…", "draft": "正在起草候选稿…", "review": "正在核对正文与前文…"}[stage])

    def _begin_busy(self, message):
        self.body.grid_remove()
        self.busy = _frame(self.root)
        self.busy.grid(row=2, column=0, sticky="nsew", padx=20)
        center = _frame(self.busy)
        center.place(relx=0.5, rely=0.5, anchor="center")
        _label(center, message, font=BOLD).pack(pady=(0, 12))
        self.progress = ctk.CTkProgressBar(center, mode="indeterminate", progress_color=ACCENT, height=5)
        self.progress.pack(pady=(0, 20))
        self.progress.start()
        _button(center, "停止", self.cancel).pack()
        self.set_status("此时改动正文会使原位置失效，候选稿仍可复制。")

    def _end_busy(self):
        self.progress.stop()
        self.busy.destroy()
        self.body.grid()

    def cancel(self):
        if self.jobs.active:
            self.jobs.cancel()
            self._end_busy()
            self.set_status("已停止，本次结果已丢弃。")

    def _previous_button(self, bar):
        if self.previous_draft:
            _button(
                bar, "看上一稿", lambda: self._show_text("上一稿", self.previous_draft), width=78,
            ).pack(side="right", padx=(0, 6))

    def _show_candidate(self, text):
        self._clear_body()
        apply_label = "采纳并插入" if self.mode == "续写" else "采纳并替换"
        _label(self.body, f"{self.mode}候选稿  ·  {Path(self.anchor.doc_path).name}", font=BOLD,
               wraplength=330).pack(fill="x")
        bar = _frame(self.body)
        bar.pack(side="bottom", fill="x", pady=(8, 0))
        _button(bar, apply_label, self.apply, primary=True, width=110).pack(side="right")
        _button(bar, "放弃", self._discard, width=64).pack(side="left")
        _button(bar, "复制", self._copy, width=64).pack(side="left", padx=6)
        _button(bar, "审校候选", lambda: self._start("review"), width=78).pack(side="left")
        if self.anchor.original:
            _button(self.body, "查看原文", lambda: self._show_text("原文", self.anchor.original)).pack(
                anchor="w", pady=(4, 0)
            )
        elif self.mode == "续写":
            alternatives = _frame(self.body)
            alternatives.pack(fill="x", pady=(4, 0))
            _button(alternatives, "换个思路", self.plan, width=84).pack(side="right")
            self._previous_button(alternatives)
        self.candidate = _textbox(self.body, 150, text)
        self.candidate.pack(fill="both", expand=True, pady=(8, 0))

    def _copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(_text(self.candidate))
        self.set_status("已复制候选稿。")

    def _discard(self):
        self.candidate = None
        if self.directions:
            self._show_home()
            self.set_status("已放弃候选稿，可选择其他走向。")
        else:
            self._reset_scene()

    def apply(self):
        if self.candidate is None or self.jobs.active:
            return
        text = _text(self.candidate)
        if not text.strip():
            self.set_status("候选稿为空。")
            return
        if self.streaming():
            self.set_status("请先停止快捷键流式续写。")
            return
        try:
            if not self.anchor.apply(self.word, text, self.mode, self.apply_text):
                self.set_status("写入未完成，可复制候选稿或重新定位。")
                return
        except (ValueError, pywintypes.com_error) as exc:
            self.set_status(str(exc) or "原文已变动，请复制候选稿后重新定位。")
            return
        self.intents[self.mode] = ""
        self._reset_scene()
        self.set_status("已写入 Word，可用下方「撤销」恢复。")

    def _show_review(self, result):
        issues = result["issues"]
        lines = []
        for i, item in enumerate(issues, 1):
            lines.append(f"{i}. {item['detail']}\n依据　{item['evidence']}")
        if result.get("suggestion"):
            lines.append(result["suggestion"])
        if not issues:
            lines.insert(0, "本次审校未发现有依据的明确问题。")
        self.set_status(f"审校完成 · 发现 {len(issues)} 个待核对问题。")
        self._show_text("审校结果", "\n\n".join(lines))
        if self.candidate is None:
            self.anchor = None

    def _window(self, title):
        win = ctk.CTkToplevel(self.root)
        win.title(title)
        win.transient(self.root)
        win.geometry("500x455")
        win.minsize(380, 380)
        win.bind("<Escape>", lambda _event: win.destroy())
        win.lift()
        return win

    def _show_text(self, title, content):
        win = self._window(title)
        _label(win, title, font=BOLD).pack(fill="x", padx=16, pady=(14, 6))
        text = _textbox(win, 140, content, readonly=True)
        text.pack(fill="both", expand=True, padx=16)
        _button(win, "关闭", win.destroy).pack(anchor="e", padx=16, pady=12)

    def show_sources(self):
        if self.sources:
            self._show_text("本次引用的前文", "\n\n".join(self.sources))
        else:
            self.set_status("本次尚无关联前文片段。")

    def _edit_profile(self):
        try:
            doc = self.word.ActiveDocument
            if not doc.Path:
                raise ValueError("请先保存当前 Word 文档，再设置本书风格。")
            path = str(doc.FullName)
            profile = read_profile(path)
        except (ValueError, sqlite3.Error, pywintypes.com_error, AttributeError) as exc:
            self.set_status(str(exc) if isinstance(exc, (ValueError, sqlite3.Error)) else "请先打开并保存 Word 文档。")
            return
        win = self._window("本书风格")
        _label(win, Path(path).name, font=BOLD, wraplength=345).pack(fill="x", padx=16, pady=(12, 4))
        _label(win, "写作偏好  ·  视角、语气、节奏、需要避免的写法", muted=True, font=SMALL).pack(
            fill="x", padx=16
        )
        style = _textbox(win, 78, profile["style"])
        style.pack(fill="x", padx=16, pady=(4, 10))
        bar = _frame(win)
        bar.pack(fill="x", padx=16)
        _label(bar, "本书参考样文", font=BOLD).pack(side="left")
        bottom = _frame(win)
        bottom.pack(side="bottom", fill="x", padx=16, pady=12)
        hint = _label(bottom, "", muted=True, font=SMALL, wraplength=220)
        hint.pack(side="left")
        sample = _textbox(win, 110, profile["sample"])
        sample.pack(fill="both", expand=True, padx=16, pady=(6, 0))

        def use_selection():
            try:
                if self.word.ActiveDocument.FullName != path:
                    raise ValueError("请切回这本书，再选择样文。")
                value = capture(self.word, selection=True).original
                if len(value) > 4000:
                    raise ValueError("请选取最多 4000 字的样文。")
                sample.delete("1.0", "end")
                sample.insert("1.0", value.replace("\r", "\n"))
                hint.configure(text="样文已填入，保存后生效。")
            except (ValueError, pywintypes.com_error, AttributeError) as exc:
                hint.configure(text=str(exc)[:60])

        def save():
            try:
                save_profile(path, _text(style).strip(), _text(sample).strip())
            except (sqlite3.Error, ValueError) as exc:
                hint.configure(text=str(exc)[:60])
                return
            win.destroy()
            self.set_status("已保存本书风格，下次生成时生效。")

        _button(bar, "从 Word 选区填入", use_selection, width=130).pack(side="right")
        _button(bottom, "保存", save, primary=True).pack(side="right")
        _button(bottom, "取消", win.destroy, width=60).pack(side="right", padx=(0, 8))

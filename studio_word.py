"""在 Word 主文档中捕获协作位置，并在写回前检查稿件是否变化。"""

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from hashlib import sha256

_MAIN_TEXT_STORY = 1
_END_OF_CELL = "\x07"
_ANCHOR_CHARS = 64


def _identity(document):
    if not hasattr(document, "_oleobj_"):
        return document

    import pythoncom

    return document._oleobj_.QueryInterface(pythoncom.IID_IUnknown)


def _same_document(identity, document) -> bool:
    if not hasattr(document, "_oleobj_"):
        return document is identity
    return _identity(document) == identity


def _range_text(document, start: int, end: int) -> str:
    return str(document.Range(start, end).Text or "")


def _version(content) -> tuple[int, int, bytes]:
    return (
        int(content.Start),
        int(content.End),
        sha256(str(content.Text or "").encode("utf-16-le", errors="surrogatepass")).digest(),
    )


def document_revision(document):
    """用于撤销检查。即使文件路径相同，重新打开的文档也属于不同实例。"""
    return _identity(document), _version(document.Content)


@dataclass(frozen=True)
class Manuscript:
    doc_path: str
    start: int
    end: int
    original: str
    prior_text: str
    context_before: str
    context_after: str
    _document_identity: object = field(repr=False, compare=False)
    _version: tuple[int, int, bytes] = field(repr=False)
    _anchor: str = field(repr=False)

    def checked_range(self, word_app):
        """返回原位置的 Word Range，捕获失败或稿件变化时抛出 ValueError。"""
        try:
            document = word_app.ActiveDocument
            if not _same_document(self._document_identity, document):
                raise ValueError("当前 Word 文档已切换或重新打开，无法在原位置写入。")
            if str(document.FullName) != self.doc_path:
                raise ValueError("稿件路径已变化，无法在原位置写入。")
            if _version(document.Content) != self._version:
                raise ValueError("稿件正文已变化，请重新生成候选稿。")
            first, last, _digest = self._version
            if _anchor_text(document, first, last - 1, self.start, self.end) != self._anchor:
                raise ValueError("原位置附近的正文已变化，请重新生成候选稿。")
            target = document.Range(self.start, self.end)
            if str(target.Text or "") != self.original:
                raise ValueError("原选区已变化，请重新生成候选稿。")
            return target
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError("原 Word 文档已关闭或无法访问，请重新捕获稿件。") from exc

    def apply(
        self,
        word_app,
        text: str,
        label: str,
        apply_to_range: Callable[[object, str, str, str], bool],
    ) -> bool:
        """验证后交给 WordAI 的现有写入函数和撤销记录。"""
        if not text.strip() or _END_OF_CELL in text:
            raise ValueError("候选稿为空或包含 Word 表格单元格标记，无法写入。")
        target = self.checked_range(word_app)
        document = target.Document
        if not apply_to_range(target, self.original, text, label):
            return False

        try:
            # Word 字符位置以原生 Range 为准，避免 Python 字符串长度与 Word 不一致。
            last = int(document.Content.End)
            cursor = min(self.end + last - self._version[1], last - 1)
            document.Range(cursor, cursor).Select()
        except Exception:
            logging.getLogger(__name__).debug("正文已写入，未能移动 Word 光标", exc_info=True)
        return True


def _anchor_text(document, first: int, last: int, start: int, end: int) -> str:
    return _range_text(document, max(first, start - _ANCHOR_CHARS), min(last, end + _ANCHOR_CHARS))


def capture(word_app, *, selection: bool = False, before_chars: int = 3000, after_chars: int = 500) -> Manuscript:
    """捕获正文选区或选区末端，前文分为相邻正文与更早的实时正文。"""
    try:
        document = word_app.ActiveDocument
        source = word_app.Selection.Range
        if int(source.StoryType) != _MAIN_TEXT_STORY:
            raise ValueError("请把光标放回 Word 正文，或选择正文中的文字。")

        identity = _identity(document)
        if not _same_document(identity, source.Document):
            raise ValueError("Word 文档已切换，请重新选择写作位置。")
        version = _version(document.Content)
        first, content_end, _digest = version
        last = content_end - 1  # 保留 Word 文档必需的最后一个段落标记。
        source_start = int(source.Start)
        source_end = int(source.End)
        end = min(source_end, last)
        start = min(source_start, end) if selection else end
        if start < first:
            raise ValueError("无法确定 Word 正文中的写作位置。")

        if selection:
            original = _range_text(document, start, end)
            if _END_OF_CELL in original:
                raise ValueError("选区跨过 Word 表格单元格边界，请重新选择正文。")
            core = original.rstrip("\r")
            if not core.strip():
                raise ValueError("请先在 Word 正文中选择要处理的文字。")
            end -= len(original) - len(core)
            original = core
        else:
            if _END_OF_CELL in _range_text(document, max(first, end - 1), min(last, end + 1)):
                raise ValueError("光标位于 Word 表格单元格边界，请先调整写作位置。")
            original = ""

        before_start = max(first, start - max(0, before_chars))
        after_end = min(last, end + max(0, after_chars))
        return Manuscript(
            doc_path=str(document.FullName),
            start=start,
            end=end,
            original=original,
            prior_text=_range_text(document, first, before_start),
            context_before=_range_text(document, before_start, start),
            context_after=_range_text(document, end, after_end),
            _document_identity=identity,
            _version=version,
            _anchor=_anchor_text(document, first, last, start, end),
        )
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法读取 Word 正文，请确认文档仍处于打开状态。") from exc

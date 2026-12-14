"""Select evidence from the live manuscript before the editor's nearby context."""

import re

from utils import normalize_newlines

_PARAGRAPH = re.compile(r"[^\r\n]+")
_WHITESPACE = re.compile(r"\s*")
_CHINESE = re.compile(r"[㐀-䶿一-鿿]+")
_WORD = re.compile(r"[A-Za-z0-9]+")
_MARKDOWN_HEADING = re.compile(r"#{1,6}[ \t]+(.+)")
_CHAPTER_HEADING = re.compile(
    r"(?:第[0-9０-９〇零一二两兩三四五六七八九十百千万]+[章节回卷篇部]|序章|楔子|终章|尾声)"
    r"[^。！？!?；;]*|chapter\s+(?:[0-9]+|[ivxlcdm]+)(?:[\s:.：·—–-].*)?",
    re.IGNORECASE,
)
_CHINESE_STOP = {
    "一个", "一下", "一次", "一起", "一样", "一些", "一点", "一边", "一直", "这个", "这些",
    "这样", "这里", "这段", "这一", "那个", "那些", "那样", "那里", "那段", "那一", "什么",
    "怎么", "为什么", "时候", "已经", "还是", "只是", "不是", "是否", "没有", "还有", "也有",
    "就是", "也是", "可以", "因为", "所以", "然后", "于是", "虽然", "但是", "如果", "可能",
    "应该", "他们", "我们", "你们", "自己", "现在", "之前", "之后", "看着", "说道", "继续",
    "续写", "改写", "润色", "小说",
}
_WORD_STOP = {
    "the", "and", "for", "that", "with", "this", "from", "was", "were", "are", "is",
    "of", "to", "in", "on", "at", "as", "by", "an", "or", "had", "has",
    "have", "then", "she", "her", "his", "him", "they", "them", "their", "you", "your",
    "our", "said", "rewrite", "continue", "revise",
}
_QUERY_CHARS = 4000
_EXCERPT_CHARS = 360
_OVERLAP_CHARS = 80
_MAX_RESULTS = 8


def _query_terms(query: str) -> tuple[set[str], set[str], set[str]]:
    query = normalize_newlines(query[:_QUERY_CHARS])
    pairs, triples = set(), set()
    for run in _CHINESE.findall(query):
        pairs.update(run[index:index + 2] for index in range(len(run) - 1))
        triples.update(run[index:index + 3] for index in range(len(run) - 2))
    words = {word for word in _WORD.findall(query.lower()) if len(word) >= 2}
    return pairs - _CHINESE_STOP, triples, words - _WORD_STOP


def _match_score(text: str, pairs: set[str], triples: set[str], words: set[str]) -> int:
    matched_pairs, matched_triples = set(), set()
    if pairs:
        for match in _CHINESE.finditer(text):
            run = match.group()
            for index in range(len(run) - 1):
                pair = run[index:index + 2]
                if pair in pairs:
                    matched_pairs.add(pair)
                    triple = run[index:index + 3]
                    if triple in triples:
                        matched_triples.add(triple)
    matched_words = words.intersection(_WORD.findall(text.lower())) if words else set()
    return 2 * len(matched_pairs) + 2 * len(matched_triples) + 3 * len(matched_words)


def _best_excerpt(
    prior_text: str, start: int, end: int, terms: tuple[set[str], set[str], set[str]],
) -> tuple[int, str]:
    best_score, excerpt = 0, ""
    for left in range(start, end, _EXCERPT_CHARS - _OVERLAP_CHARS):
        right = min(left + _EXCERPT_CHARS, end)
        window = prior_text[left:right]
        score = _match_score(window, *terms)
        if score > best_score:
            best_score = score
            excerpt = " ".join(window.split())
            if left > start:
                excerpt = "…" + excerpt
            if right < end:
                excerpt += "…"
        if right == end:
            break
    return best_score, excerpt


def select_sources(prior_text: str, query: str, limit: int = 4) -> list[str]:
    """Return ranked excerpts labeled by chapter and nonblank prose paragraph.

    The caller supplies only the live text preceding the nearby context. No
    stored summary, index, or later passage participates in selection.
    """
    limit = min(limit, _MAX_RESULTS)
    if not prior_text or limit <= 0:
        return []
    terms = _query_terms(query)
    if not any(terms):
        return []

    chapter, paragraph = "正文", 0
    ranked: dict[str, tuple[int, int, str]] = {}
    for match in _PARAGRAPH.finditer(prior_text):
        start = _WHITESPACE.match(prior_text, match.start(), match.end()).end()
        end = match.end()
        if start == end:
            continue
        if end - start <= 72:
            line = prior_text[start:end].strip()
            markdown = _MARKDOWN_HEADING.fullmatch(line)
            if markdown or _CHAPTER_HEADING.fullmatch(line):
                chapter = markdown.group(1) if markdown else line
                paragraph = 0
                continue

        paragraph += 1
        score, excerpt = _best_excerpt(prior_text, start, end, terms)
        if not score:
            continue
        key = excerpt.strip("…").casefold()
        candidate = (score, start, f"[{chapter} · 第{paragraph}段] {excerpt}")
        if key not in ranked or candidate > ranked[key]:
            ranked[key] = candidate
        if len(ranked) > limit:
            del ranked[min(ranked, key=ranked.__getitem__)]

    results = sorted(ranked.values(), reverse=True)
    if not results:
        return []
    best_score = results[0][0]
    return [label for score, _, label in results if score * 3 >= best_score]

"""KI-08：Spec §15 Evidence 检索的查询解析与错误契约。

实现要点：
- 中文长问句按 trigram 切分，不再作为强制精确短语。
- ASCII identifier / 英文词组安全引用，防 FTS5 语法字符注入。
- 短查询 (< 3 字符) 走 LIKE 子串回退，避免全库无界扫描。
- 解析失败、空查询与 FTS5 不可用通过 ``SearchError`` 显式抛出。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


class SearchError(Exception):
    """Spec §13 错误码 ``fts_query_invalid`` / ``fts_unavailable``。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class ParsedQuery:
    """``parse_query`` 的稳定输出。

    - ``mode == "empty"``：查询为空，调用方直接返回空结果。
    - ``mode == "fts"``：使用 ``match_expr`` 进入 FTS5 MATCH。
    - ``mode == "substring"``：使用 ``terms`` 走有上限的 LIKE 回退。
    """

    mode: str
    match_expr: str = ""
    terms: tuple[str, ...] = field(default_factory=tuple)
    original: str = ""


_FTS_SPECIAL_CHARS = re.compile(r'["\*\(\)\+:]+')
_ASCII_TOKEN_PATTERN = re.compile(r"(?:\.NET|C\+\+|C#|[A-Za-z0-9_]+(?:[-./][A-Za-z0-9_]+)*)", re.IGNORECASE)
_CJK_PATTERN = re.compile("[㐀-鿿豈-﫿぀-ヿ가-힯]")
_SUBSTRING_MAX_LEN = 64
_MAX_QUERY_CHARS = 500
_MAX_FTS_CLAUSES = 64


def parse_query(raw: str) -> ParsedQuery:
    original = raw or ""
    stripped = original[:_MAX_QUERY_CHARS].strip()
    if not stripped:
        return ParsedQuery(mode="empty", original=original)

    ascii_tokens = _extract_ascii_tokens(stripped)
    cjk_runs = re.findall(r"[㐀-鿿豈-﫿぀-ヿ가-힯]+", stripped)
    cjk_terms = _extract_cjk_trigrams(stripped)
    short_terms = [token for token in ascii_tokens if len(token) <= 2 or token.upper() in {"C++", "C#", ".NET"}]
    short_terms.extend(run for run in cjk_runs if len(run) <= 2)
    terms = list(dict.fromkeys((*ascii_tokens, *cjk_terms, *short_terms)))[:_MAX_FTS_CLAUSES]
    if not terms:
        return ParsedQuery(mode="substring", terms=(stripped[:_SUBSTRING_MAX_LEN],), original=original)

    fts_ascii = [token for token in ascii_tokens if len(token) >= 3 and token.upper() not in {"C++", "C#", ".NET"}]
    fts_cjk = cjk_terms
    match_expr = _build_match_expr(fts_ascii, fts_cjk)
    if not match_expr:
        return ParsedQuery(mode="substring", terms=tuple(terms), original=original)
    # Cap clauses before MATCH expression construction reaches SQLite.
    match_expr = " OR ".join(match_expr.split(" OR ")[:_MAX_FTS_CLAUSES])
    return ParsedQuery(mode="fts", match_expr=match_expr, terms=tuple(terms), original=original)


def _extract_ascii_tokens(text: str) -> list[str]:
    tokens: list[str] = []
    seen: set[str] = set()
    for match in _ASCII_TOKEN_PATTERN.finditer(text):
        token = match.group(0)
        if token.lower() not in seen:
            seen.add(token.lower())
            tokens.append(token)
    return tokens


def _extract_cjk_trigrams(text: str) -> list[str]:
    grams: list[str] = []
    seen: set[str] = set()
    for run in re.findall(r"[㐀-鿿豈-﫿぀-ヿ가-힯]+", text):
        if len(run) < 3:
            continue
        for index in range(len(run) - 2):
            gram = run[index:index + 3]
            if gram not in seen:
                seen.add(gram)
                grams.append(gram)
                if len(grams) >= _MAX_FTS_CLAUSES:
                    return grams
    return grams



def _build_match_expr(ascii_tokens: list[str], cjk_grams: list[str]) -> str:
    """构造 FTS5 MATCH 表达式。

    每个 token 用双引号包裹（防 FTS5 语法字符注入），并通过 ``OR`` 连接。
    Spec §15：不再把无空格中文整句作为一个强制精确短语。
    """
    parts: list[str] = []
    for token in ascii_tokens:
        cleaned = _FTS_SPECIAL_CHARS.sub(" ", token).strip()
        if cleaned:
            parts.append(f'"{cleaned}"')
    for gram in cjk_grams:
        cleaned = _FTS_SPECIAL_CHARS.sub(" ", gram).strip()
        if cleaned:
            parts.append(f'"{cleaned}"')
    return " OR ".join(parts)

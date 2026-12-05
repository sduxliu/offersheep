from __future__ import annotations

import json

from offerpilot.knowledge.extractor import MarkdownExtractor, _split_paragraph
from offerpilot.knowledge.search import parse_query


def test_chinese_long_paragraph_splits_only_after_chinese_sentence_endings() -> None:
    source = "甲" * 1800 + "。" + "乙" * 1800 + "！" + "丙" * 1800
    pieces = list(_split_paragraph(source, 0))

    assert "".join(piece[2] for piece in pieces) == source
    assert all(piece[2].endswith(("。", "！")) for piece in pieces[:-1])


def test_four_space_code_and_final_table_row_are_extracted_without_trailing_newline() -> None:
    source = "    final_code_value = 7\n\n| name | value |\n| --- | --- |\n| end_row | value |"
    drafts = MarkdownExtractor().extract(source).evidence_drafts

    code = next(item for item in drafts if item.block_kind == "code_block")
    row = next(item for item in drafts if item.block_kind == "table_row")
    assert "final_code_value" in code.canonical_excerpt
    assert row.canonical_excerpt == "| end_row | value |"


def test_query_parser_preserves_short_terms_and_technical_symbols_without_fake_cjk_grams() -> None:
    for query, expected in (
        ("Go 并发", "并发"),
        ("MySQL 索引", "索引"),
        ("缓存 穿透", "穿透"),
        ("C++", "C++"),
    ):
        parsed = parse_query(query)
        assert expected in parsed.terms

    assert parse_query("你好 abc 世界").terms.count("好世") == 0

def test_history_keeps_chinese_bigrams_after_many_ascii_terms() -> None:
    from offerpilot.context_projector.history import _terms

    terms = _terms(" ".join(f"word{index}" for index in range(600)) + " 中文召回")
    assert "中文" in terms
    assert "文召" in terms


def test_oversized_evidence_is_truncated_and_keeps_its_stable_id() -> None:
    from offerpilot.context_sources.contracts import ContributorPolicy
    from offerpilot.context_sources.loader import _contributor

    items = [{"kind": "evidence", "evidence_id": "ev_full_id", "excerpt": "正文" * 2000}]
    result, source = _contributor(
        "knowledge_context", ContributorPolicy(enabled=True, max_units=1024), items, query="正文"
    )
    assert result.status == "ready"
    assert source is not None
    selected = json.loads(source.canonical_content)[0]
    assert selected["evidence_id"] == "ev_full_id"
    assert selected["truncated"] is True
    assert len(str(selected["excerpt"])) < len(items[0]["excerpt"])


def test_long_chinese_note_and_evidence_both_fit_knowledge_context_budget() -> None:
    from offerpilot.context_sources.contracts import ContributorPolicy
    from offerpilot.context_sources.loader import _contributor

    items = [
        {"kind": "confirmed_note", "note_id": 4, "version_id": 2,
         "content": {"blocks": [{"block_id": "b", "text": "并发" * 600,
                                    "evidence_refs": [{"evidence_id": "ev"}]}]},
         "evidence": [{"kind": "evidence", "evidence_id": "ev", "excerpt": "索引" * 600}]},
        {"kind": "evidence", "evidence_id": "standalone", "excerpt": "并发" * 600},
    ]
    result, source = _contributor(
        "knowledge_context", ContributorPolicy(enabled=True, max_units=8192), items, query="并发 索引"
    )
    assert result.status == "ready"
    assert source is not None
    assert [item["kind"] for item in json.loads(source.canonical_content)] == ["confirmed_note", "evidence"]


def test_oversized_list_item_is_split_and_keeps_its_parent_path() -> None:
    source = "- " + "知识。" * 700
    drafts = MarkdownExtractor().extract(source).evidence_drafts
    pieces = [draft for draft in drafts if draft.block_kind == "list_item"]
    assert len(pieces) > 1
    assert all(draft.extra["list_path"] for draft in pieces)


def test_blockquote_does_not_swallow_following_sections_and_substring_score_order(app_client):
    from conftest import wait_for_extraction
    from offerpilot.knowledge.extractor import MarkdownExtractor

    md = "# Title\n\n> Quoted note.\n\nOutside paragraph.\n\n## Second Section\n\nBody text.\n"
    extraction = MarkdownExtractor().extract(md)
    kinds = [d.block_kind for d in extraction.evidence_drafts]
    excerpts = [d.canonical_excerpt.strip() for d in extraction.evidence_drafts]
    assert kinds == ["blockquote", "paragraph", "paragraph"]
    assert excerpts[0] == "> Quoted note."
    assert excerpts[1] == "Outside paragraph."
    assert excerpts[2] == "Body text."
    assert extraction.evidence_drafts[2].heading_path == ("Title", "Second Section")

    # 短词子串检索：标题命中的分数必须排在仅正文命中之前（score 越小越相关）
    low_resp = app_client.post(
        "/api/knowledge/sources",
        files={"file": ("other.md", "# 笔记\n\n这里提到了 Go 语言。\n".encode("utf-8"), "text/markdown")},
        data={"title_hint": "其他文档"},
    )
    assert low_resp.status_code in (200, 202)
    wait_for_extraction(app_client, low_resp.json()["source"]["id"])

    high_resp = app_client.post(
        "/api/knowledge/sources",
        files={"file": ("go.md", "# Go 入门\n\n深入 Go 并发模型。\n".encode("utf-8"), "text/markdown")},
        data={"title_hint": "Go 指南"},
    )
    assert high_resp.status_code in (200, 202)
    high_id = high_resp.json()["source"]["id"]
    wait_for_extraction(app_client, high_id)

    search = app_client.post("/api/knowledge/evidence/search", json={"query": "Go", "limit": 10})
    assert search.status_code == 200
    hits = search.json()["hits"]
    assert len(hits) >= 2
    assert hits[0]["source_id"] == high_id
    assert hits[0]["score"] < hits[1]["score"]

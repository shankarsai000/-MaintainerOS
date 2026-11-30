"""Text preprocessing and normalization utilities for GitHub issues."""

from __future__ import annotations

import re
import unicodedata

CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```", re.MULTILINE)
INLINE_CODE_RE = re.compile(r"`[^`]+`")
URL_RE = re.compile(r"https?://\S+")
HTML_TAG_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
TRACEBACK_RE = re.compile(r"(traceback|exception|error:|stack trace|segfault|panic:)", re.IGNORECASE)
CHECKBOX_RE = re.compile(r"-\s*\[[ xX]\]")


def normalize_text(text: str | None) -> str:
    if not text:
        return ""
    cleaned = unicodedata.normalize("NFKC", str(text))
    cleaned = HTML_TAG_RE.sub(" ", cleaned)
    cleaned = URL_RE.sub(" [URL] ", cleaned)
    cleaned = WHITESPACE_RE.sub(" ", cleaned)
    return cleaned.strip()


def extract_text_signals(title: str | None, body: str | None) -> dict[str, float | int]:
    """Extract deterministic, leak-free structural signals from initial issue text."""
    raw_title = str(title or "")
    raw_body = str(body or "")
    code_blocks = CODE_BLOCK_RE.findall(raw_body)
    body_without_blocks = CODE_BLOCK_RE.sub(" ", raw_body)
    inline_codes = INLINE_CODE_RE.findall(body_without_blocks)
    urls = URL_RE.findall(raw_body)
    has_traceback = 1 if TRACEBACK_RE.search(raw_body) or TRACEBACK_RE.search(raw_title) else 0
    has_checklist = 1 if CHECKBOX_RE.search(raw_body) else 0
    question_marks = raw_title.count("?") + raw_body.count("?")

    return {
        "title_length": len(raw_title.strip()),
        "title_word_count": len(raw_title.split()),
        "body_length": len(raw_body.strip()),
        "body_word_count": len(raw_body.split()),
        "code_block_count": len(code_blocks),
        "inline_code_count": len(inline_codes),
        "url_count": len(urls),
        "has_traceback": has_traceback,
        "has_checklist": has_checklist,
        "question_mark_count": question_marks,
    }


def build_model_text(title: str | None, body: str | None, labels: list[str] | None = None) -> str:
    """Combine normalized title, body, and optional initial labels for NLP modeling."""
    t = normalize_text(title)
    b = normalize_text(body)
    # Strip huge raw code dumps while keeping semantic context
    b_no_huge_code = CODE_BLOCK_RE.sub(" [CODE_BLOCK] ", b)
    parts = [f"Title: {t}"]
    if labels:
        parts.append("Labels: " + ", ".join(str(lbl) for lbl in labels))
    if b_no_huge_code:
        parts.append(f"Body: {b_no_huge_code[:3000]}")
    return "\n".join(parts)

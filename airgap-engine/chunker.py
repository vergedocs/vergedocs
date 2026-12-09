"""VergeDocs Airgap — Table-Preserving Token-Aware Semantic Chunker.

Deterministically splits extracted Markdown into RAG-ready chunks while:
- Never splitting Markdown tables (``| ... |`` header/separator/rows) mid-row,
  and repeating table headers/separators on multi-chunk table continuations.
- Preserving the active Markdown heading hierarchy (``section_path``).
- Attaching page, section, and row-range provenance metadata (``metadata``).
- Supporting configurable ``max_tokens`` and ``overlap_tokens`` with clean
  boundary handling.

Copyright (c) 2026 VergeDocs — https://vergedocs.com
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

_TOKEN_RE = re.compile(r"\w+|[^\w\s]")
_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^\|\s*:?-{2,}:?(?:\s*\|\s*:?-{2,}:?)*\s*\|?$")
_PAGE_NUM_RE = re.compile(r"^(?:Page|Slide)\s*(?::\s*)?(\d+)\b", re.IGNORECASE)


def estimate_tokens(text: str) -> int:
    """Deterministic zero-dependency token counter."""
    if not text or not text.strip():
        return 0
    return len(_TOKEN_RE.findall(text))


def _is_table_row_line(line: str) -> bool:
    stripped = line.strip()
    return stripped.startswith("|") and stripped.endswith("|") and len(stripped) >= 3


def _is_table_separator(line: str) -> bool:
    return bool(_TABLE_SEP_RE.match(line.strip()))


@dataclass
class _Block:
    kind: str  # "heading" | "table" | "code" | "prose"
    lines: list[str]
    header_lines: list[str] | None = None
    data_rows: list[str] | None = None


@dataclass
class _Section:
    section: str
    section_path: list[str]
    page: int | None
    blocks: list[_Block]


def _parse_blocks(lines: list[str]) -> list[_Block]:
    """Parse section lines into typed blocks (prose, fenced code, Markdown table)."""
    blocks: list[_Block] = []
    i = 0
    n = len(lines)

    while i < n:
        ln = lines[i]
        stripped = ln.strip()

        if not stripped:
            i += 1
            continue

        # Fenced code block
        if stripped.startswith("```"):
            code_lines = [ln]
            i += 1
            while i < n:
                code_lines.append(lines[i])
                if lines[i].strip().startswith("```"):
                    i += 1
                    break
                i += 1
            blocks.append(_Block(kind="code", lines=code_lines))
            continue

        # Markdown table (header + separator + 0..N rows)
        if _is_table_row_line(ln) and i + 1 < n and _is_table_separator(lines[i + 1]):
            header_lines = [ln.strip(), lines[i + 1].strip()]
            i += 2
            data_rows: list[str] = []
            while i < n and _is_table_row_line(lines[i]):
                data_rows.append(lines[i].strip())
                i += 1
            blocks.append(
                _Block(
                    kind="table",
                    lines=header_lines + data_rows,
                    header_lines=header_lines,
                    data_rows=data_rows,
                )
            )
            continue

        # Prose / list / blockquote paragraph until blank line, table, or code fence
        prose_lines: list[str] = []
        while i < n:
            cur = lines[i]
            cur_s = cur.strip()
            if not cur_s:
                break
            if cur_s.startswith("```"):
                break
            if _is_table_row_line(cur) and i + 1 < n and _is_table_separator(lines[i + 1]):
                break
            prose_lines.append(cur)
            i += 1
        if prose_lines:
            blocks.append(_Block(kind="prose", lines=prose_lines))

    return blocks


def _parse_sections(markdown: str) -> list[_Section]:
    """Split Markdown into hierarchical sections preserving heading stack & page provenance."""
    heading_stack: list[tuple[int, str]] = []
    current_path: list[str] = ["Document"]
    current_section = "Document"
    current_page: int | None = None
    in_fence = False
    section_lines: list[str] = []
    sections: list[_Section] = []
    page_counter = 0

    def _flush() -> None:
        nonlocal section_lines
        blocks = _parse_blocks(section_lines)
        if blocks:
            sections.append(
                _Section(
                    section=current_section,
                    section_path=list(current_path),
                    page=current_page,
                    blocks=blocks,
                )
            )
        section_lines = []

    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            section_lines.append(line)
            continue

        if not in_fence:
            m = _HEADING_RE.match(line)
            if m:
                _flush()
                level = len(m.group(1))
                title = m.group(2).strip()
                while heading_stack and heading_stack[-1][0] >= level:
                    heading_stack.pop()
                heading_stack.append((level, title))
                current_path = [t for _, t in heading_stack]
                current_section = title

                pm = _PAGE_NUM_RE.match(title)
                if pm:
                    current_page = int(pm.group(1))
                elif title.lower().startswith("page:"):
                    page_counter += 1
                    current_page = page_counter

                section_lines = [line]
                continue

        section_lines.append(line)

    _flush()
    return sections


def _trailing_overlap_text(text: str, overlap_tokens: int) -> str:
    """Extract clean trailing boundary-aligned text up to ``overlap_tokens``."""
    if overlap_tokens <= 0 or not text.strip():
        return ""
    # Split into sentences/lines first so overlap never cuts mid-word
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    # Exclude heading or table lines from generic prose overlap
    prose_lines = [
        ln for ln in lines if not _HEADING_RE.match(ln) and not _is_table_row_line(ln) and not _is_table_separator(ln)
    ]
    if not prose_lines:
        return ""
    words = " ".join(prose_lines).split()
    if not words:
        return ""
    kept: list[str] = []
    tok_sum = 0
    for w in reversed(words):
        wtok = estimate_tokens(w)
        if kept and tok_sum + wtok > overlap_tokens:
            break
        kept.append(w)
        tok_sum += wtok
        if tok_sum >= overlap_tokens:
            break
    return " ".join(reversed(kept)).strip()


def _split_prose_block(
    text: str,
    max_tokens: int,
    max_chars: int | None,
) -> list[str]:
    """Split an oversized prose block cleanly on line or sentence/word boundaries."""
    pieces: list[str] = []
    # Try line-level first, then sentence/word level
    units = text.splitlines()
    if len(units) == 1:
        units = re.split(r"(?<=[.!?])\s+", text)

    buf: list[str] = []
    for unit in units:
        candidate = ("\n".join(buf + [unit]) if "\n" in text else " ".join(buf + [unit])).strip()
        if buf and (
            estimate_tokens(candidate) > max_tokens
            or (max_chars is not None and len(candidate) > max_chars)
        ):
            pieces.append(("\n".join(buf) if "\n" in text else " ".join(buf)).strip())
            buf = []

        # If a single unit itself exceeds limits, split by words
        if estimate_tokens(unit) > max_tokens or (max_chars is not None and len(unit) > max_chars):
            words = unit.split()
            wbuf: list[str] = []
            for w in words:
                w_cand = " ".join(wbuf + [w])
                if wbuf and (
                    estimate_tokens(w_cand) > max_tokens
                    or (max_chars is not None and len(w_cand) > max_chars)
                ):
                    pieces.append(" ".join(wbuf))
                    wbuf = [w]
                else:
                    wbuf.append(w)
            if wbuf:
                buf.append(" ".join(wbuf))
        else:
            buf.append(unit)

    if buf:
        joined = ("\n".join(buf) if "\n" in text else " ".join(buf)).strip()
        if joined:
            pieces.append(joined)
    return pieces


def chunk_markdown(
    markdown: str,
    *,
    max_tokens: int = 512,
    overlap_tokens: int = 0,
    max_chars: int | None = None,
) -> list[dict[str, Any]]:
    """Split Markdown into deterministic, table-preserving, token-aware chunks."""
    text = (markdown or "").strip()
    if not text:
        return []

    max_tokens = max(32, int(max_tokens))
    overlap_tokens = max(0, min(int(overlap_tokens), max_tokens // 2))
    if max_chars is not None:
        max_chars = max(200, int(max_chars))

    sections = _parse_sections(text)
    chunks: list[dict[str, Any]] = []

    def _fits(candidate: str) -> bool:
        if estimate_tokens(candidate) > max_tokens:
            return False
        if max_chars is not None and len(candidate) > max_chars:
            return False
        return True

    def _emit(
        chunk_text: str,
        *,
        sec: _Section,
        has_table: bool = False,
        row_start: int | None = None,
        row_end: int | None = None,
        table_rows: int = 0,
    ) -> None:
        cleaned = chunk_text.strip()
        if not cleaned:
            return
        idx = len(chunks)
        chunks.append(
            {
                "id": f"chunk_{idx + 1:04d}",
                "index": idx,
                "section": sec.section,
                "section_path": list(sec.section_path),
                "text": cleaned,
                "char_count": len(cleaned),
                "token_count": estimate_tokens(cleaned),
                "metadata": {
                    "section": sec.section,
                    "section_path": list(sec.section_path),
                    "page": sec.page,
                    "has_table": has_table,
                    "row_start": row_start,
                    "row_end": row_end,
                    "table_rows": table_rows,
                },
            }
        )

    for sec in sections:
        buf_blocks: list[str] = []
        buf_has_table = False
        buf_row_start: int | None = None
        buf_row_end: int | None = None
        buf_table_rows = 0
        prev_prose_for_overlap = ""

        def _flush_buf() -> None:
            nonlocal buf_blocks, buf_has_table, buf_row_start, buf_row_end, buf_table_rows, prev_prose_for_overlap
            if not buf_blocks:
                return
            joined = "\n\n".join(buf_blocks).strip()
            _emit(
                joined,
                sec=sec,
                has_table=buf_has_table,
                row_start=buf_row_start,
                row_end=buf_row_end,
                table_rows=buf_table_rows,
            )
            prev_prose_for_overlap = _trailing_overlap_text(joined, overlap_tokens) if not buf_has_table else ""
            buf_blocks = []
            buf_has_table = False
            buf_row_start = None
            buf_row_end = None
            buf_table_rows = 0

        for blk in sec.blocks:
            blk_text = "\n".join(blk.lines).strip()
            if not blk_text:
                continue

            if blk.kind == "table" and blk.header_lines is not None and blk.data_rows is not None:
                row_count = len(blk.data_rows)
                candidate = "\n\n".join(buf_blocks + [blk_text]).strip() if buf_blocks else blk_text
                if _fits(candidate):
                    buf_blocks.append(blk_text)
                    buf_has_table = True
                    if row_count > 0:
                        buf_row_start = 1 if buf_row_start is None else buf_row_start
                        buf_row_end = row_count if buf_row_end is None else buf_row_end + row_count
                        buf_table_rows += row_count
                    continue

                # Flush preceding blocks if table alone fits or needs splitting
                if buf_blocks:
                    _flush_buf()

                if _fits(blk_text) or row_count == 0:
                    buf_blocks.append(blk_text)
                    buf_has_table = True
                    if row_count > 0:
                        buf_row_start = 1
                        buf_row_end = row_count
                        buf_table_rows = row_count
                    continue

                # Split oversized table strictly at complete row boundaries, repeating header + sep
                hdr = blk.header_lines
                cur_rows: list[str] = []
                cur_start = 1
                for r_idx, row_line in enumerate(blk.data_rows, start=1):
                    test_table = "\n".join(hdr + cur_rows + [row_line])
                    if cur_rows and not _fits(test_table):
                        _emit(
                            "\n".join(hdr + cur_rows),
                            sec=sec,
                            has_table=True,
                            row_start=cur_start,
                            row_end=r_idx - 1,
                            table_rows=len(cur_rows),
                        )
                        # Optional row-level overlap (at most 1 complete row if it fits)
                        if overlap_tokens > 0 and estimate_tokens(cur_rows[-1]) <= overlap_tokens:
                            prev_last = cur_rows[-1]
                            if _fits("\n".join(hdr + [prev_last, row_line])):
                                cur_rows = [prev_last, row_line]
                                cur_start = r_idx - 1
                                continue
                        cur_rows = [row_line]
                        cur_start = r_idx
                    else:
                        if not cur_rows:
                            cur_start = r_idx
                        cur_rows.append(row_line)

                if cur_rows:
                    _emit(
                        "\n".join(hdr + cur_rows),
                        sec=sec,
                        has_table=True,
                        row_start=cur_start,
                        row_end=cur_start + len(cur_rows) - 1,
                        table_rows=len(cur_rows),
                    )
                prev_prose_for_overlap = ""
                continue

            # Prose or code block
            candidate = "\n\n".join(buf_blocks + [blk_text]).strip() if buf_blocks else blk_text
            if _fits(candidate):
                if not buf_blocks and prev_prose_for_overlap and overlap_tokens > 0:
                    with_overlap = f"{prev_prose_for_overlap}\n\n{blk_text}".strip()
                    if _fits(with_overlap):
                        buf_blocks.append(with_overlap)
                        prev_prose_for_overlap = ""
                        continue
                buf_blocks.append(blk_text)
                continue

            if buf_blocks:
                _flush_buf()

            if _fits(blk_text):
                if prev_prose_for_overlap and overlap_tokens > 0:
                    with_overlap = f"{prev_prose_for_overlap}\n\n{blk_text}".strip()
                    if _fits(with_overlap):
                        buf_blocks.append(with_overlap)
                        prev_prose_for_overlap = ""
                        continue
                buf_blocks.append(blk_text)
                continue

            # Oversized single prose/code block
            if blk.kind == "code":
                # Split code block on line boundaries while keeping non-empty lines intact
                code_lines = blk.lines
                cbuf: list[str] = []
                for ln in code_lines:
                    test = "\n".join(cbuf + [ln])
                    if cbuf and not _fits(test):
                        _emit("\n".join(cbuf), sec=sec)
                        cbuf = [ln]
                    else:
                        cbuf.append(ln)
                if cbuf:
                    _emit("\n".join(cbuf), sec=sec)
            else:
                parts = _split_prose_block(blk_text, max_tokens=max_tokens, max_chars=max_chars)
                for p in parts:
                    if prev_prose_for_overlap and overlap_tokens > 0:
                        with_overlap = f"{prev_prose_for_overlap} {p}".strip()
                        if _fits(with_overlap):
                            _emit(with_overlap, sec=sec)
                            prev_prose_for_overlap = _trailing_overlap_text(p, overlap_tokens)
                            continue
                    _emit(p, sec=sec)
                    prev_prose_for_overlap = _trailing_overlap_text(p, overlap_tokens)

        _flush_buf()

    return chunks

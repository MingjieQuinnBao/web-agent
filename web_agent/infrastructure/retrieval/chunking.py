"""Section and paragraph-aware chunks with exact source line provenance."""

from __future__ import annotations

import re
from dataclasses import dataclass


HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


@dataclass(frozen=True)
class Chunk:
    ordinal: int
    heading: str
    line_start: int
    line_end: int
    text: str


def _units(lines: list[str]) -> list[tuple[str, int, int, str]]:
    """Make paragraph units, never carrying a block across a Markdown heading."""
    units: list[tuple[str, int, int, str]] = []
    heading_path: list[str] = []
    buffer: list[str] = []
    start = 0

    def flush(end: int) -> None:
        nonlocal buffer
        if buffer:
            units.append((" / ".join(heading_path), start, end, "\n".join(buffer)))
            buffer = []

    for line_number, line in enumerate(lines, 1):
        match = HEADING.match(line)
        if match:
            flush(line_number - 1)
            level = len(match.group(1))
            heading_path[:] = heading_path[:level - 1] + [match.group(2)]
            continue
        if not line.strip():
            flush(line_number - 1)
            continue
        if not buffer:
            start = line_number
        buffer.append(line)
    flush(len(lines))
    return units


def chunk_text(text: str, *, max_chars: int = 900, overlap_chars: int = 100) -> list[Chunk]:
    if not 200 <= max_chars <= 8000 or not 0 <= overlap_chars < max_chars // 2:
        raise ValueError("invalid chunk size or overlap")
    units = _units(text.splitlines())
    chunks: list[Chunk] = []
    group: list[tuple[str, int, int, str]] = []

    def emit() -> None:
        if group:
            chunks.append(Chunk(len(chunks), group[0][0], group[0][1], group[-1][2],
                                "\n\n".join(item[3] for item in group)))

    for heading, start, end, body in units:
        if len(body) > max_chars:
            emit()
            group = []
            # Oversized paragraphs are split by source lines, preserving exact ranges.
            paragraph_lines = body.splitlines()
            window: list[str] = []
            window_start = start
            window_end = start
            for offset, line in enumerate(paragraph_lines):
                pieces = [line[index:index + max_chars] for index in range(0, len(line), max_chars)] or [""]
                for piece in pieces:
                    if window and sum(map(len, window)) + len(piece) + len(window) > max_chars:
                        chunks.append(Chunk(len(chunks), heading, window_start, window_end,
                                            "\n".join(window)))
                        window = []
                        window_start = start + offset
                    window.append(piece)
                    window_end = start + offset
            if window:
                chunks.append(Chunk(len(chunks), heading, window_start, window_end, "\n".join(window)))
            continue
        if group and (group[0][0] != heading or
                      sum(len(item[3]) + 2 for item in group) + len(body) > max_chars):
            previous = group[-1] if group[0][0] == heading else None
            emit()
            group = [previous] if previous and len(previous[3]) <= overlap_chars else []
        group.append((heading, start, end, body))
    emit()
    return chunks

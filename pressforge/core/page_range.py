"""Page range and exclusion specification parser."""

from __future__ import annotations

import re


def parse_page_range(spec: str, total_pages: int) -> list[int]:
    """Parse specs like '1-5, 8, 10-end' into 0-based page indices.

    Preserves order and deduplicates repeated entries.
    Raises ValueError on malformed syntax or out-of-range indices.
    """
    if total_pages <= 0:
        return []
    if not spec or not spec.strip():
        return list(range(total_pages))

    cleaned = spec.strip().replace("،", ",").replace(" ", "")
    if not cleaned:
        return list(range(total_pages))

    result: list[int] = []
    seen: set[int] = set()

    for token in cleaned.split(","):
        if not token:
            continue
        if "-" in token:
            parts = token.split("-")
            if len(parts) != 2:
                raise ValueError(f"نطاق صفحات غير صالح: {token}")
            start_s, end_s = parts
            start = 1 if not start_s else _parse_pos_int(start_s, total_pages)
            end = total_pages if (not end_s or end_s.lower() == "end") else _parse_pos_int(end_s, total_pages)
            if start < 1 or end < 1 or start > total_pages or end > total_pages or start > end:
                raise ValueError(f"نطاق صفحات خارج الحدود (1..{total_pages}): {token}")
            for p in range(start - 1, end):
                if p not in seen:
                    seen.add(p)
                    result.append(p)
        else:
            p_num = _parse_pos_int(token, total_pages)
            if p_num < 1 or p_num > total_pages:
                raise ValueError(f"رقم الصفحة خارج الحدود (1..{total_pages}): {token}")
            idx = p_num - 1
            if idx not in seen:
                seen.add(idx)
                result.append(idx)

    return result


def parse_exclusion_set(spec: str, total_pages: int) -> set[int]:
    """Parse 1-based exclusion spec like '1,2,5-7' into a 0-based set (tolerant of bounds)."""
    if not spec or not spec.strip() or total_pages <= 0:
        return set()
    cleaned = spec.strip().replace("،", ",").replace(" ", "")
    excluded: set[int] = set()
    for token in cleaned.split(","):
        if not token:
            continue
        if "-" in token:
            parts = token.split("-")
            if len(parts) != 2:
                continue
            try:
                s = max(1, int(parts[0])) if parts[0] else 1
                e = total_pages if (not parts[1] or parts[1].lower() == "end") else min(total_pages, int(parts[1]))
            except ValueError:
                continue
            for p in range(s - 1, e):
                excluded.add(p)
        else:
            try:
                p_num = int(token)
                if 1 <= p_num <= total_pages:
                    excluded.add(p_num - 1)
            except ValueError:
                continue
    return excluded


def _parse_pos_int(token: str, total_pages: int) -> int:
    if token.lower() == "end":
        return total_pages
    if not re.fullmatch(r"\d+", token):
        raise ValueError(f"قيمة غير رقمية في نطاق الصفحات: {token}")
    return int(token)

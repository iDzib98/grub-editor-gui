from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class Rect:
    x: int
    y: int
    w: int
    h: int


_num_re = re.compile(r"([+-]?\d+(?:\.\d+)?)\s*(%)?")


def parse_value(expr: str | None, total: int) -> int | None:
    """Parse a GRUB-like dimension/position value.

    Supports: "20", "20%", "50%-200", "100%-87", "30%-30", "-10", "50%+10".
    Returns pixels (int) or None if empty/invalid.
    """
    if expr is None:
        return None
    s = str(expr).strip().strip('"').strip("'")
    if not s:
        return None
    # Simple fast path
    if re.fullmatch(r"[+-]?\d+", s):
        try:
            return int(s)
        except ValueError:
            return None
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?%", s):
        try:
            return int(round(float(s[:-1]) / 100.0 * total))
        except ValueError:
            return None

    # Expression: sum of terms like 50%, -200, +10%
    tokens = re.findall(r"[+-]?(?:\d+(?:\.\d+)?%?)", s.replace(" ", ""))
    if not tokens:
        return None
    # Validate that tokens reconstruct the expression reasonably
    if "".join(tokens) != s.replace(" ", ""):
        # fallback: try to parse anyway
        pass
    total_px = 0.0
    ok = False
    for tok in tokens:
        if not tok:
            continue
        if tok.endswith("%"):
            try:
                total_px += float(tok[:-1]) / 100.0 * total
                ok = True
            except ValueError:
                return None
        else:
            try:
                total_px += float(tok)
                ok = True
            except ValueError:
                return None
    if not ok:
        return None
    return int(round(total_px))


def resolve_rect(props: dict[str, str], canvas_w: int, canvas_h: int, parent: Rect | None = None) -> Rect:
    """Resolve left/top/width/height into a Rect within parent/canvas."""
    base = parent or Rect(0, 0, canvas_w, canvas_h)
    left = parse_value(props.get("left"), base.w)
    top = parse_value(props.get("top"), base.h)
    width = parse_value(props.get("width"), base.w)
    height = parse_value(props.get("height"), base.h)

    # Defaults
    if width is None:
        width = base.w // 2
    if height is None:
        height = base.h // 4
    if left is None:
        left = (base.w - width) // 2
    if top is None:
        top = (base.h - height) // 2

    x = base.x + left
    y = base.y + top
    return Rect(int(x), int(y), max(1, int(width)), max(1, int(height)))

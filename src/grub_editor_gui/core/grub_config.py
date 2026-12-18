from __future__ import annotations

import re
import shutil
from datetime import datetime
from pathlib import Path

GRUB_DEFAULT_PATH = Path("/etc/default/grub")
GRUB_THEME_KEY = "GRUB_THEME"


def read_config(path: Path = GRUB_DEFAULT_PATH) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def get_value(content: str, key: str) -> str | None:
    # Match lines like KEY="value" or KEY=value (last one wins).
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=\s*(.*)\s*$")
    value: str | None = None
    for line in content.splitlines():
        m = pattern.match(line)
        if not m:
            continue
        raw = m.group(1).strip()
        if len(raw) >= 2 and ((raw[0] == '"' and raw[-1] == '"') or (raw[0] == "'" and raw[-1] == "'")):
            value = raw[1:-1]
        else:
            value = raw
    return value


def set_value(content: str, key: str, value: str) -> str:
    """Return content with KEY set to "value". Preserves other lines.

    If the key exists (even commented-out occurrences are NOT replaced), the
    last active assignment is replaced. If no active assignment exists, the
    key is appended at the end.
    """
    lines = content.splitlines()
    pattern = re.compile(rf"^\s*{re.escape(key)}\s*=")
    new_line = f'{key}="{value}"'
    last_idx: int | None = None
    for i, line in enumerate(lines):
        if pattern.match(line):
            last_idx = i
    if last_idx is not None:
        lines[last_idx] = new_line
    else:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append(new_line)
    # Preserve trailing newline behavior: ensure single trailing newline.
    return "\n".join(lines) + "\n"


def backup_file(path: Path, backup_dir: Path | None = None) -> Path:
    """Copy `path` to a timestamped backup. Returns backup path."""
    if backup_dir is None:
        backup_dir = path.parent
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = backup_dir / f"{path.name}.bak.{ts}"
    shutil.copy2(path, backup)
    return backup


def ensure_grub_theme(content: str, theme_txt_path: str) -> str:
    return set_value(content, GRUB_THEME_KEY, theme_txt_path)


def get_system_theme_path(default_grub: Path = GRUB_DEFAULT_PATH) -> Path | None:
    """Return the currently configured GRUB_THEME theme.txt path, if any."""
    try:
        content = read_config(default_grub)
    except Exception:
        return None
    value = get_value(content, GRUB_THEME_KEY)
    if not value:
        return None
    p = Path(value)
    if not p.is_absolute():
        # Rare, but resolve relative to /boot/grub.
        p = Path("/boot/grub") / p
    return p


def get_system_theme_dir(default_grub: Path = GRUB_DEFAULT_PATH) -> Path | None:
    p = get_system_theme_path(default_grub)
    if p is None:
        return None
    # Usually points to .../theme.txt
    if p.name == "theme.txt":
        return p.parent
    # If it points to a dir, accept it.
    if p.is_dir():
        return p
    return p.parent

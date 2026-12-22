"""Parse GRUB menu entries from grub.cfg and generate a custom /etc/grub.d script.

This module never writes /boot/grub/grub.cfg directly: changes are applied by
the privileged helper, which stores the desired entry list in
/etc/grub-editor-gui/entries.json, installs /etc/grub.d/45_grub_editor_gui,
disables the stock menu-entry generators (with backups), keeps the GRUB
header/theme generators active, and runs update-grub.
"""
from __future__ import annotations

import json
import re
import shlex
from dataclasses import asdict, dataclass, field
from pathlib import Path

STATE_DIR = Path("/etc/grub-editor-gui")
STATE_FILE = STATE_DIR / "entries.json"
CUSTOM_SCRIPT = Path("/etc/grub.d/45_grub_editor_gui")
DEFAULT_GRUB = Path("/etc/default/grub")
GRUB_CFG = Path("/boot/grub/grub.cfg")
STOCK_GENERATOR_RE = re.compile(r"^\d{2}_[A-Za-z0-9_.-]+$")
# These emit the GRUB environment, terminal setup, and configured theme.
# The editor replaces menu-entry generators, but must leave these active.
BOOTSTRAP_GENERATORS = frozenset({"00_header", "05_debian_theme"})


@dataclass
class GrubEntry:
    title: str
    type: str = "menuentry"  # menuentry | submenu
    classes: list[str] = field(default_factory=list)
    entry_id: str = ""
    body: str = ""
    children: list["GrubEntry"] = field(default_factory=list)
    source: str = ""

    @property
    def primary_class(self) -> str:
        # Prefer a class that has a matching icon hint; os classes last.
        for c in self.classes:
            if c not in {"os", "gnu", "gnu-linux", "linux"}:
                return c
        return self.classes[0] if self.classes else ""


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and ((s[0] == "'" and s[-1] == "'") or (s[0] == '"' and s[-1] == '"')):
        return s[1:-1]
    return s


_QUOTED_RE = re.compile(r"""(['"])((?:\\.|(?!\1).)*)\1""")
_OPT_RE = lambda name: re.compile(rf"--{name}\s+(?:'([^']*)'|\"([^\"]*)\"|([^\s]+))")


def _header_info(header: str, kind: str) -> tuple[str, list[str], str]:
    # In GRUB headers the title is the first quoted string; a trailing
    # $menuentry_id_option '...' also contains a quoted string, so taking the
    # first one avoids confusing the two.
    m = _QUOTED_RE.search(header)
    title = _strip_quotes(m.group(0)) if m else ""
    classes = [a or b or c for a, b, c in _OPT_RE("class").findall(header)]
    idm = _OPT_RE("id").search(header)
    entry_id = next((g for g in idm.groups() if g), "") if idm else ""
    return title or "(sin título)", classes, entry_id


def _brace_delta(line: str) -> int:
    """Count braces outside quoted strings."""
    delta = 0
    quote = ""
    escaped = False
    for ch in line:
        if escaped:
            escaped = False
            continue
        if ch == "\\" and quote:
            escaped = True
            continue
        if quote:
            if ch == quote:
                quote = ""
            continue
        if ch in ("'", '"'):
            quote = ch
        elif ch == "{":
            delta += 1
        elif ch == "}":
            delta -= 1
    return delta


def parse_grub_cfg(content: str, source: str = "") -> list[GrubEntry]:
    """Parse top-level menuentry/submenu blocks from a grub.cfg-like text."""
    lines = content.splitlines()
    entries: list[GrubEntry] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^\s*(menuentry|submenu)\b(.*)$", lines[i])
        if not m:
            i += 1
            continue
        kind = m.group(1)
        header = m.group(2)
        # Accumulate header until opening '{'
        while "{" not in header and i + 1 < len(lines):
            i += 1
            header += " " + lines[i].strip()
        title, classes, entry_id = _header_info(header, kind)
        body_lines: list[str] = []
        depth = _brace_delta(header)
        i += 1
        while i < len(lines) and depth > 0:
            line = lines[i]
            delta = _brace_delta(line)
            if depth + delta == 0 and "}" in line:
                idx = line.rfind("}")
                if idx > 0:
                    body_lines.append(line[:idx])
                depth = 0
            else:
                body_lines.append(line)
                depth += delta
            i += 1
        entry = GrubEntry(
            title=title,
            type=kind,
            classes=classes,
            entry_id=entry_id,
            body="\n".join(body_lines).strip("\n"),
            source=source,
        )
        if kind == "submenu":
            entry.children = parse_grub_cfg(entry.body, source=source)
            if entry.children:
                entry.body = ""
        entries.append(entry)
    return entries


def flatten_entries(entries: list[GrubEntry], depth: int = 0) -> list[tuple[GrubEntry, int]]:
    out: list[tuple[GrubEntry, int]] = []
    for e in entries:
        out.append((e, depth))
        if e.children:
            out.extend(flatten_entries(e.children, depth + 1))
    return out


def _quote_grub(text: str) -> str:
    if "'" not in text:
        return "'" + text.replace("\\", "\\\\") + "'"
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _safe_token(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "", text or "")


def format_entry(entry: GrubEntry, indent: str = "") -> str:
    parts = [indent + f"{entry.type} {_quote_grub(entry.title)}"]
    for c in entry.classes:
        sc = _safe_token(c)
        if sc:
            parts.append(f"--class {_quote_grub(sc)}")
    if entry.entry_id:
        parts.append(f"--id {_quote_grub(_safe_token(entry.entry_id))}")
    header = " ".join(parts) + " {"
    body = "\n".join(((indent + "  " + l.lstrip()) if l.strip() else "") for l in entry.body.splitlines())
    children = "\n\n".join(format_entry(c, indent + "  ") for c in entry.children)
    body_all = "\n".join(x for x in (body, children) if x)
    return header + ("\n" + body_all if body_all else "") + "\n" + indent + "}"


def build_preview_cfg(entries: list[GrubEntry], *, timeout: int = 5) -> str:
    """Build a standalone grub.cfg for QEMU preview with the edited entry list."""
    body = "\n\n".join(format_entry(e) for e in entries)
    return f"set default=0\nset timeout={timeout}\n\n{body}\n"


def build_generator_script(entries: list[GrubEntry]) -> str:
    """Build the contents of /etc/grub.d/45_grub_editor_gui."""
    header = (
        "#!/bin/sh\n"
        "# Generated by grub-editor-gui. Do not edit manually.\n"
        "# Restaurar generadores del sistema desde la aplicación para volver atrás.\n"
        "cat <<'GRUB_EDITOR_GUI_EOF'\n"
    )
    body = "\n\n".join(format_entry(e) for e in entries)
    return header + body + "\nGRUB_EDITOR_GUI_EOF\n"


def load_state(path: Path = STATE_FILE) -> dict | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def state_from_entries(entries: list[GrubEntry]) -> dict:
    return {"version": 1, "entries": [asdict(e) for e in entries]}


def entries_from_state(state: dict) -> list[GrubEntry]:
    return [_dict_to_entry(d) for d in state.get("entries", [])]


def _dict_to_entry(d: dict) -> GrubEntry:
    return GrubEntry(
        title=d.get("title", ""),
        type=d.get("type", "menuentry"),
        classes=list(d.get("classes", [])),
        entry_id=d.get("entry_id", ""),
        body=d.get("body", ""),
        children=[_dict_to_entry(c) for c in d.get("children", [])],
        source=d.get("source", ""),
    )

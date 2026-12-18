from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable


THEME_TXT = "theme.txt"


@dataclass
class Component:
    kind: str
    # Properties as list to preserve order and allow duplicates rarely.
    properties: list[tuple[str, str]] = field(default_factory=list)
    # Raw inner/body text (best-effort) for advanced/unknown content.
    raw: str = ""


@dataclass
class ThemeModel:
    directory: Path
    text: str = ""
    globals: list[tuple[str, str]] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    parse_errors: list[str] = field(default_factory=list)

    @property
    def theme_txt_path(self) -> Path:
        return self.directory / THEME_TXT

    @property
    def name(self) -> str:
        return self.directory.name


def list_theme_files(directory: Path) -> list[Path]:
    if not directory.exists():
        return []
    files: list[Path] = []
    for p in sorted(directory.rglob("*")):
        if p.is_file():
            files.append(p)
    return files


def _strip_quotes(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and ((v[0] == '"' and v[-1] == '"') or (v[0] == "'" and v[-1] == "'")):
        return v[1:-1]
    return v


def _format_value(value: str) -> str:
    # Quote if contains spaces, '#', or special chars common in GRUB values.
    if value == "":
        return '""'
    if re.search(r"[\s#{}()]", value):
        escaped = value.replace('"', '\\"')
        return f'"{escaped}"'
    return value


# Accept both ':' and '=' as separators (GRUB uses ':' for globals, '=' inside components).
_prop_re = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*[:=]\s*(.*?)\s*$")
_component_start_re = re.compile(r"^\s*\+\s*([A-Za-z0-9_.-]+)\s*\{?\s*$")
_block_open_re = re.compile(r"^\s*\+\s*([A-Za-z0-9_.-]+)\s*\{\s*$")
_inline_block_re = re.compile(r"^\s*\+\s*([A-Za-z0-9_.-]+)\s*\{\s*\}\s*$")


def parse_theme_text(text: str) -> tuple[list[tuple[str, str]], list[Component], list[str]]:
    """Parse theme.txt into globals and top-level components.

    This is a pragmatic parser for the MVP. It understands:
    - global `key: value` lines
    - `+ component { ... }` blocks (one level deep nesting captured as raw)

    It is intentionally tolerant: unknown constructs are preserved as raw text
    inside the nearest component when possible, or ignored at top level with no
    error.
    """
    globals_out: list[tuple[str, str]] = []
    components: list[Component] = []
    errors: list[str] = []

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            i += 1
            continue

        m_block = _block_open_re.match(line)
        m_inline = _inline_block_re.match(line)
        if m_inline:
            components.append(Component(kind=m_inline.group(1)))
            i += 1
            continue
        if m_block:
            kind = m_block.group(1)
            comp = Component(kind=kind)
            depth = 1
            body_lines: list[str] = []
            i += 1
            while i < len(lines):
                inner = lines[i]
                # Track nested braces in a simple way.
                opens = inner.count("{")
                closes = inner.count("}")
                # Detect nested component start at depth 1.
                if depth == 1:
                    m_prop = _prop_re.match(inner)
                    m_nested = _block_open_re.match(inner)
                    m_nested_inline = _inline_block_re.match(inner)
                    if m_nested_inline:
                        # Keep nested components as raw for now.
                        body_lines.append(inner)
                        i += 1
                        continue
                    if m_nested:
                        # Consume nested block as raw.
                        body_lines.append(inner)
                        depth += opens - closes
                        i += 1
                        continue
                    if m_prop and not inner.lstrip().startswith("+"):
                        comp.properties.append((m_prop.group(1), m_prop.group(2).strip()))
                        body_lines.append(inner)
                        i += 1
                        continue
                    # comment/blank/unknown inside block
                    if stripped_inner := inner.strip():
                        if stripped_inner == "}" and depth == 1:
                            depth -= 1
                            i += 1
                            break
                        body_lines.append(inner)
                    else:
                        body_lines.append(inner)
                    depth += opens - closes
                    if depth <= 0:
                        i += 1
                        break
                    i += 1
                    continue
                else:
                    body_lines.append(inner)
                    depth += opens - closes
                    if depth <= 0:
                        i += 1
                        break
                    i += 1
                    continue
            else:
                errors.append(f"Bloque '{kind}' sin cierre '}}'.")
            comp.raw = "\n".join(body_lines)
            components.append(comp)
            continue

        m_prop = _prop_re.match(line)
        if m_prop and not stripped.startswith("+"):
            globals_out.append((m_prop.group(1), m_prop.group(2).strip()))
            i += 1
            continue

        # Unknown top-level line: ignore but do not fail hard.
        i += 1

    return globals_out, components, errors


def load_theme(directory: str | Path) -> ThemeModel:
    d = Path(directory)
    model = ThemeModel(directory=d)
    path = model.theme_txt_path
    if path.exists():
        model.text = path.read_text(encoding="utf-8", errors="replace")
        model.globals, model.components, model.parse_errors = parse_theme_text(model.text)
    else:
        model.text = ""
        model.parse_errors = [f"No se encontró {THEME_TXT} en {d}"]
    return model


def save_theme_text(directory: str | Path, text: str) -> Path:
    d = Path(directory)
    d.mkdir(parents=True, exist_ok=True)
    path = d / THEME_TXT
    # Normalize to trailing newline.
    normalized = text if text.endswith("\n") else text + "\n"
    path.write_text(normalized, encoding="utf-8")
    return path


def get_global(text: str, key: str) -> str | None:
    globals_out, _, _ = parse_theme_text(text)
    value: str | None = None
    for k, v in globals_out:
        if k == key:
            value = _strip_quotes(v)
    return value


def set_global(text: str, key: str, value: str) -> str:
    """Set/replace a global property in theme text (top-level only).

    If not present, inserts before the first component block or at end.
    """
    lines = text.splitlines()
    prop_pattern = re.compile(rf"^\s*{re.escape(key)}\s*:")
    comp_pattern = re.compile(r"^\s*\+\s*[A-Za-z0-9_.-]+\s*\{")
    last_idx: int | None = None
    first_comp_idx: int | None = None
    depth = 0
    for i, line in enumerate(lines):
        if depth == 0:
            if comp_pattern.match(line):
                if first_comp_idx is None:
                    first_comp_idx = i
                depth += line.count("{") - line.count("}")
                continue
            if prop_pattern.match(line):
                last_idx = i
        else:
            depth += line.count("{") - line.count("}")
            if depth < 0:
                depth = 0

    new_line = f"{key}: {_format_value(value)}"
    if last_idx is not None:
        lines[last_idx] = new_line
    elif first_comp_idx is not None:
        # Insert a blank line separation if needed.
        insert_at = first_comp_idx
        lines.insert(insert_at, new_line)
    else:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append(new_line)
    return "\n".join(lines) + "\n"


def get_component(text: str, kind: str, index: int = 0) -> Component | None:
    _, components, _ = parse_theme_text(text)
    found = [c for c in components if c.kind == kind]
    if index < 0 or index >= len(found):
        return None
    return found[index]


def get_component_property(text: str, kind: str, prop: str, index: int = 0) -> str | None:
    comp = get_component(text, kind, index=index)
    if comp is None:
        return None
    value: str | None = None
    for k, v in comp.properties:
        if k == prop:
            value = _strip_quotes(v)
    return value


def set_component_property(text: str, kind: str, prop: str, value: str, index: int = 0) -> str:
    """Set or insert a property inside the nth component of given kind.

    Pragmatic line-based replacement. Preserves other content.
    If the component does not exist, it is appended.
    """
    lines = text.splitlines()
    comp_start = re.compile(rf"^\s*\+\s*{re.escape(kind)}\s*\{{\s*$")
    prop_re_local = re.compile(rf"^(\s*){re.escape(prop)}\s*[:=]")
    found = -1
    i = 0
    while i < len(lines):
        if comp_start.match(lines[i]):
            found += 1
            if found == index:
                # Inside target component.
                depth = 1
                j = i + 1
                last_prop_idx: int | None = None
                indent = "  "
                while j < len(lines):
                    inner = lines[j]
                    if depth == 1:
                        m = prop_re_local.match(inner)
                        if m:
                            last_prop_idx = j
                            indent = m.group(1) or indent
                        # detect nested block
                    depth += inner.count("{") - inner.count("}")
                    if depth <= 0:
                        # j is the closing brace line
                        new_line = f"{indent}{prop} = {_format_value(value)}"
                        if last_prop_idx is not None:
                            lines[last_prop_idx] = new_line
                        else:
                            lines.insert(j, new_line)
                        return "\n".join(lines) + "\n"
                    j += 1
                # No closing brace; append.
                lines.append(f"  {prop} = {_format_value(value)}")
                lines.append("}")
                return "\n".join(lines) + "\n"
            else:
                # Skip this component.
                depth = 1
                j = i + 1
                while j < len(lines):
                    depth += lines[j].count("{") - lines[j].count("}")
                    j += 1
                    if depth <= 0:
                        break
                i = j
                continue
        i += 1

    # Component not found: append a new one.
    if lines and lines[-1].strip() != "":
        lines.append("")
    lines.append(f"+ {kind} {{")
    lines.append(f"  {prop} = {_format_value(value)}")
    lines.append("}")
    return "\n".join(lines) + "\n"


def basic_validate(text: str) -> list[str]:
    """Return a list of validation warnings/errors (best-effort)."""
    issues: list[str] = []
    # Brace balance
    opens = text.count("{")
    closes = text.count("}")
    if opens != closes:
        issues.append(f"Llaves desbalanceadas: {opens} '{{' vs {closes} '}}'.")
    # theme.txt should have at least boot_menu for a usable theme
    _, components, errors = parse_theme_text(text)
    issues.extend(errors)
    kinds = {c.kind for c in components}
    if "boot_menu" not in kinds:
        issues.append("Aviso: no se encontró un bloque '+ boot_menu { }' (el menú puede no mostrarse).")
    # Check referenced files exist? Can't here without directory; handled elsewhere.
    return issues


def resolve_theme_asset(theme_dir: Path, value: str | None) -> Path | None:
    if not value:
        return None
    # GRUB theme paths can be relative (to theme dir) or sometimes with prefixes.
    v = value.strip()
    if not v:
        return None
    p = Path(v)
    if p.is_absolute():
        return p
    return (theme_dir / p).resolve()

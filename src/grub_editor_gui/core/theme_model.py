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


# GRUB's theme.txt parser requires string literals to be quoted. Only numbers,
# geometry expressions (e.g. 50%, 50%-200) and booleans may appear bare;
# everything else (filenames, colors, fonts, align, patterns, @VARIABLE@, '*')
# must be wrapped in double quotes or gfxmenu fails to load the theme.
_BARE_VALUE_RE = re.compile(
    r"^(?:true|false|[0-9]+%?(?:[+-][0-9]+%?)*)$",
    re.IGNORECASE,
)


def _format_value(value: str) -> str:
    v = str(value).strip()
    if v == "":
        return '""'
    if _BARE_VALUE_RE.match(v):
        return v
    escaped = v.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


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

# ---------- Block surgery helpers (for UI) ----------

@dataclass
class ComponentRef:
    kind: str
    index: int          # index among same-kind components
    abs_index: int      # index among all top-level components
    start: int          # start line (0-based)
    end: int            # end line (0-based, inclusive)
    properties: list[tuple[str, str]] = field(default_factory=list)

    @property
    def label(self) -> str:
        props = {k: _strip_quotes(v) for k, v in self.properties}
        if self.kind == "label":
            text = props.get("text", "")
            if text:
                short = text if len(text) <= 28 else text[:27] + "…"
                return f'label: "{short}"'
            return "label"
        if self.kind == "image":
            return f"image: {props.get('file', '(sin archivo)')}"
        if self.kind == "boot_menu":
            return "boot_menu"
        if self.kind == "progress_bar":
            ident = props.get("id", "")
            return f"progress_bar: {ident}" if ident else "progress_bar"
        return self.kind


def _find_block_ranges(text: str) -> list[ComponentRef]:
    """Return top-level component block ranges in order."""
    lines = text.splitlines()
    refs: list[ComponentRef] = []
    kind_counts: dict[str, int] = {}
    i = 0
    abs_index = 0
    while i < len(lines):
        line = lines[i]
        m_inline = _inline_block_re.match(line)
        m_block = _block_open_re.match(line)
        if m_inline:
            kind = m_inline.group(1)
            idx = kind_counts.get(kind, 0)
            kind_counts[kind] = idx + 1
            refs.append(ComponentRef(kind=kind, index=idx, abs_index=abs_index, start=i, end=i, properties=[]))
            abs_index += 1
            i += 1
            continue
        if m_block:
            kind = m_block.group(1)
            start = i
            depth = 0
            props: list[tuple[str, str]] = []
            # scan block
            j = i
            while j < len(lines):
                inner = lines[j]
                opens = inner.count("{")
                closes = inner.count("}")
                if depth == 1:
                    m_prop = _prop_re.match(inner)
                    m_nested = _block_open_re.match(inner)
                    m_nested_inline = _inline_block_re.match(inner)
                    if m_prop and not m_nested and not m_nested_inline and not inner.lstrip().startswith("+"):
                        props.append((m_prop.group(1), m_prop.group(2).strip()))
                depth += opens - closes
                if depth <= 0:
                    end = j
                    idx = kind_counts.get(kind, 0)
                    kind_counts[kind] = idx + 1
                    refs.append(ComponentRef(kind=kind, index=idx, abs_index=abs_index, start=start, end=end, properties=props))
                    abs_index += 1
                    i = j + 1
                    break
                j += 1
            else:
                # Unclosed block: treat to EOF
                end = len(lines) - 1
                idx = kind_counts.get(kind, 0)
                kind_counts[kind] = idx + 1
                refs.append(ComponentRef(kind=kind, index=idx, abs_index=abs_index, start=start, end=end, properties=props))
                abs_index += 1
                i = len(lines)
            continue
        i += 1
    return refs


def list_components(text: str) -> list[ComponentRef]:
    return _find_block_ranges(text)


def get_component_by_abs_index(text: str, abs_index: int) -> ComponentRef | None:
    refs = _find_block_ranges(text)
    for r in refs:
        if r.abs_index == abs_index:
            return r
    return None


def get_component_block_text(text: str, abs_index: int) -> str | None:
    ref = get_component_by_abs_index(text, abs_index)
    if not ref:
        return None
    lines = text.splitlines()
    return "\n".join(lines[ref.start:ref.end + 1])


def delete_component_by_abs_index(text: str, abs_index: int) -> str:
    ref = get_component_by_abs_index(text, abs_index)
    if not ref:
        return text
    lines = text.splitlines()
    del lines[ref.start:ref.end + 1]
    # Also remove one trailing blank line if it leaves double blank lines.
    while ref.start < len(lines) and ref.start > 0 and lines[ref.start - 1].strip() == "" and (ref.start >= len(lines) or lines[ref.start].strip() == ""):
        # avoid over-deleting
        break
    return "\n".join(lines).rstrip("\n") + "\n"


def insert_component(text: str, kind: str, after_abs_index: int | None = None, template_props: list[tuple[str, str]] | None = None) -> str:
    lines = text.splitlines()
    block_lines = build_component_block(kind, template_props)
    refs = _find_block_ranges(text)

    insert_at = len(lines)  # default append
    if after_abs_index is not None:
        for r in refs:
            if r.abs_index == after_abs_index:
                insert_at = r.end + 1
                break
    else:
        # append after last component, or end of file
        if refs:
            insert_at = refs[-1].end + 1

    new_lines = lines[:insert_at]
    if new_lines and new_lines[-1].strip() != "":
        new_lines.append("")
    new_lines.extend(block_lines)
    if insert_at < len(lines):
        # keep separation
        rest = lines[insert_at:]
        if rest and rest[0].strip() != "":
            new_lines.append("")
        new_lines.extend(rest)
    return "\n".join(new_lines).rstrip("\n") + "\n"


def move_component(text: str, abs_index: int, direction: int) -> str:
    """Move component up (-1) or down (+1)."""
    refs = _find_block_ranges(text)
    pos = None
    for i, r in enumerate(refs):
        if r.abs_index == abs_index:
            pos = i
            break
    if pos is None:
        return text
    new_pos = pos + direction
    if new_pos < 0 or new_pos >= len(refs):
        return text
    # Rebuild by extracting blocks in new order.
    lines = text.splitlines()
    blocks = [lines[r.start:r.end + 1] for r in refs]
    block = blocks.pop(pos)
    blocks.insert(new_pos, block)

    # Preserve header (globals/comments) before first component.
    header = lines[:refs[0].start]
    # Strip trailing blanks from header; we'll add one.
    while header and header[-1].strip() == "":
        header.pop()

    out: list[str] = list(header)
    for b in blocks:
        if out and out[-1].strip() != "":
            out.append("")
        out.extend(b)
    # Preserve any trailing content after last component (rare)
    last_end = refs[-1].end
    tail = lines[last_end + 1:]
    # keep non-empty tail (comments after last block)
    if any(l.strip() for l in tail):
        out.extend(tail)
    return "\n".join(out).rstrip("\n") + "\n"


def build_component_block(kind: str, props: list[tuple[str, str]] | None = None) -> list[str]:
    if props is None:
        props = default_props_for_kind(kind)
    lines = [f"+ {kind} {{"]
    for k, v in props:
        lines.append(f"    {k} = {_format_value(v)}")
    lines.append("}")
    return lines


def default_props_for_kind(kind: str) -> list[tuple[str, str]]:
    if kind == "label":
        return [("text", "Nuevo label"), ("font", "DejaVu Sans Regular 16"), ("color", "#ffffff"), ("left", "10%"), ("top", "10%"), ("width", "80%"), ("height", "40"), ("align", "center")]
    if kind == "image":
        return [("file", ""), ("left", "10%"), ("top", "10%"), ("width", "100"), ("height", "100")]
    if kind == "boot_menu":
        return [("left", "15%"), ("top", "20%"), ("width", "70%"), ("height", "50%"), ("item_font", "DejaVu Sans Regular 16"), ("item_color", "#cccccc"), ("selected_item_color", "#ffffff"), ("item_height", "30"), ("item_spacing", "10"), ("icon_width", "32"), ("icon_height", "32")]
    if kind == "progress_bar":
        return [("id", "__timeout__"), ("left", "10%"), ("top", "90%"), ("width", "80%"), ("height", "20"), ("font", "DejaVu Sans Regular 14"), ("color", "#888888"), ("text_color", "#ffffff"), ("text", "@TIMEOUT_NOTIFICATION_LONG@"), ("align", "center")]
    if kind in ("hbox", "vbox", "canvas"):
        return []
    return [("id", "")]


def set_component_property_by_abs(text: str, abs_index: int, prop: str, value: str) -> str:
    """Set a property inside a component identified by absolute index."""
    ref = get_component_by_abs_index(text, abs_index)
    if not ref:
        return text
    lines = text.splitlines()
    # Work within range
    start, end = ref.start, ref.end
    prop_re_local = re.compile(rf"^(\s*){re.escape(prop)}\s*[:=]")
    last_prop_idx: int | None = None
    indent = "    "
    depth = 0
    for j in range(start, end + 1):
        inner = lines[j]
        if depth == 1:
            m = prop_re_local.match(inner)
            if m:
                last_prop_idx = j
                indent = m.group(1) or indent
        depth += inner.count("{") - inner.count("}")
    new_line = f"{indent}{prop} = {_format_value(value)}"
    if last_prop_idx is not None:
        lines[last_prop_idx] = new_line
    else:
        # insert before closing brace
        lines.insert(end, new_line)
    return "\n".join(lines) + ("\n" if text.endswith("\n") or True else "")


def get_component_prop_map(ref: ComponentRef) -> dict[str, str]:
    out: dict[str, str] = {}
    for k, v in ref.properties:
        out[k] = _strip_quotes(v)
    return out


def list_global_keys(text: str) -> list[tuple[str, str]]:
    globals_out, _, _ = parse_theme_text(text)
    return [(k, _strip_quotes(v)) for k, v in globals_out]

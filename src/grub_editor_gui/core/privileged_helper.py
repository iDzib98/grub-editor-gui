#!/usr/bin/env python3
"""Privileged helper for grub-editor-gui.

This script is intended to be executed via pkexec as root. It performs
narrowly-scoped GRUB, Plymouth, and menu-entry operations:

- backup /etc/default/grub
- back up and remove the Cutefish GRUB_THEME drop-in when it overrides the theme
- backup existing theme dir (if any)
- copy theme files into /boot/grub/themes/<name>
- set GRUB_THEME in /etc/default/grub
- run update-grub / grub-mkconfig

It reads a JSON job file passed as the first argument.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import shlex
import stat
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

# When executed directly by pkexec, sys.path does not include the site-packages
# or src directory containing the package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent.parent))
from grub_editor_gui.core import grub_entries  # noqa: E402

DEFAULT_GRUB_D = Path("/etc/default/grub.d")
CUTEFISH_THEME_DROPIN = "cutefish-plymouth-theme.cfg"
PLYMOUTH_THEMES_DIR = Path("/usr/share/plymouth/themes")
PLYMOUTH_CONFIG = Path("/etc/plymouth/plymouthd.conf")


def _log(msg: str) -> None:
    print(msg, flush=True)


def _unique_backup_path(backup_dir: Path, name: str) -> Path:
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    candidate = backup_dir / f"{name}.{ts}"
    n = 1
    while candidate.exists():
        candidate = backup_dir / f"{name}.{ts}-{n}"
        n += 1
    return candidate


def _backup_file(path: Path, backup_dir: Path) -> str:
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = _unique_backup_path(backup_dir, f"{path.name}.bak")
    shutil.copy2(path, backup)
    return str(backup)


def _backup_dir(path: Path, backup_dir: Path) -> str | None:
    if not path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = _unique_backup_path(backup_dir, f"{path.name}.dir.bak")
    shutil.copytree(path, backup)
    return str(backup)


def _set_grub_theme(default_grub: Path, theme_txt_path: str) -> None:
    content = default_grub.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    key = "GRUB_THEME"
    new_line = f'{key}="{theme_txt_path}"'
    last_idx = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith(key + "=") or line.lstrip().startswith(key + " ="):
            last_idx = i
    if last_idx is not None:
        lines[last_idx] = new_line
    else:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append(new_line)
    default_grub.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _sets_cutefish_theme(content: str) -> bool:
    assignment = re.compile(r"^\s*(?:export\s+)?GRUB_THEME\s*=\s*(.*?)\s*$")
    for line in content.splitlines():
        match = assignment.match(line)
        if not match:
            continue
        try:
            words = shlex.split(match.group(1), comments=True, posix=True)
        except ValueError:
            continue
        if not words:
            continue
        theme_path = Path(words[0])
        parts = {part.casefold() for part in theme_path.parts}
        if theme_path.name.casefold() == "theme.txt" and "cutefish" in parts:
            return True
    return False


def _backup_and_remove_cutefish_dropin(
    grub_defaults_dir: Path, backup_dir: Path
) -> str | None:
    """Remove only the known Cutefish drop-in when it selects Cutefish's theme."""
    dropin = grub_defaults_dir / CUTEFISH_THEME_DROPIN
    if not dropin.is_file():
        return None
    content = dropin.read_text(encoding="utf-8", errors="replace")
    if not _sets_cutefish_theme(content):
        _log(f"  - Se conserva {dropin}: no asigna el tema de Cutefish.")
        return None

    backup = _backup_file(dropin, backup_dir)
    try:
        dropin.unlink()
    except OSError as exc:
        raise RuntimeError(
            f"No se pudo retirar {dropin}; se conservó su backup en {backup}: {exc}"
        ) from exc
    _log(f"  - Drop-in de Cutefish retirado: {dropin}")
    _log(f"  - Backup del drop-in: {backup}")
    return backup


def _detect_update_cmd() -> list[str]:
    for name in (
        "/usr/local/sbin/update-grub",
        "/usr/sbin/update-grub",
        "/usr/bin/update-grub",
        "/sbin/update-grub",
        "update-grub",
        "/usr/local/sbin/update-grub2",
        "/usr/sbin/update-grub2",
        "/usr/bin/update-grub2",
        "/sbin/update-grub2",
        "update-grub2",
    ):
        p = shutil.which(name) if not os.path.isabs(name) else (name if os.path.exists(name) else None)
        if p and os.access(p, os.X_OK):
            return [p]
    for name in (
        "/usr/local/sbin/grub-mkconfig",
        "/usr/sbin/grub-mkconfig",
        "/usr/bin/grub-mkconfig",
        "/sbin/grub-mkconfig",
        "grub-mkconfig",
        "/usr/local/sbin/grub2-mkconfig",
        "/usr/sbin/grub2-mkconfig",
        "/usr/bin/grub2-mkconfig",
        "/sbin/grub2-mkconfig",
        "grub2-mkconfig",
    ):
        p = shutil.which(name) if not os.path.isabs(name) else (name if os.path.exists(name) else None)
        if p and os.access(p, os.X_OK):
            return [p, "-o", "/boot/grub/grub.cfg"]
    raise RuntimeError("No se encontró update-grub ni grub-mkconfig.")


def apply(job: dict) -> int:
    source_dir = Path(job["source_dir"]).resolve()
    theme_name = job["theme_name"].strip()
    if not theme_name or "/" in theme_name or theme_name in {".", ".."}:
        raise ValueError(f"Nombre de tema inválido: {theme_name!r}")
    target_root = Path(job.get("target_root", "/boot/grub/themes"))
    default_grub = Path(job.get("default_grub", "/etc/default/grub"))
    backup_dir = Path(job.get("backup_dir", "/var/backups/grub-editor-gui"))
    run_update = bool(job.get("run_update_grub", True))

    if not source_dir.is_dir():
        raise FileNotFoundError(f"El directorio fuente no existe: {source_dir}")
    theme_txt = source_dir / "theme.txt"
    if not theme_txt.is_file():
        raise FileNotFoundError(f"No se encontró theme.txt en: {source_dir}")

    target_dir = target_root / theme_name
    target_theme_txt = target_dir / "theme.txt"

    _log(f"[1/5] Preparando backups en {backup_dir}")
    if default_grub.exists():
        b = _backup_file(default_grub, backup_dir)
        _log(f"  - Backup de {default_grub}: {b}")
    else:
        _log(f"  - Aviso: {default_grub} no existe, se creará si es necesario.")

    if target_dir.exists():
        bdir = _backup_dir(target_dir, backup_dir)
        _log(f"  - Backup del tema existente: {bdir}")
    else:
        _log("  - No hay tema previo en destino (primera instalación).")

    _log(f"[2/5] Copiando tema a {target_dir}")
    target_root.mkdir(parents=True, exist_ok=True)
    # Copy to temp then replace for atomic-ish behavior.
    tmp_dir = target_dir.with_name(target_dir.name + ".tmp-install")
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    shutil.copytree(source_dir, tmp_dir)
    if target_dir.exists():
        shutil.rmtree(target_dir)
    tmp_dir.replace(target_dir)
    _log("  - Copia completada.")

    _log(f"[3/5] Actualizando {default_grub} (GRUB_THEME)")
    _set_grub_theme(default_grub, str(target_theme_txt))
    _log(f"  - GRUB_THEME=\"{target_theme_txt}\"")
    _backup_and_remove_cutefish_dropin(DEFAULT_GRUB_D, backup_dir)

    if run_update:
        _log("[4/5] Regenerando configuración de GRUB")
        cmd = _detect_update_cmd()
        _log(f"  - Ejecutando: {' '.join(cmd)}")
        proc = subprocess.run(cmd, text=True, capture_output=True)
        if proc.stdout:
            for line in proc.stdout.rstrip().splitlines():
                _log(f"    {line}")
        if proc.stderr:
            for line in proc.stderr.rstrip().splitlines():
                _log(f"    [err] {line}")
        if proc.returncode != 0:
            raise RuntimeError(f"El comando {' '.join(cmd)} falló con código {proc.returncode}")
        _log("  - Configuración regenerada.")
    else:
        _log("[4/5] Regeneración de GRUB omitida (según solicitud).")

    _log("[5/5] Tema aplicado correctamente.")
    _log(f"Tema activo: {target_theme_txt}")
    return 0


def _set_grub_value(default_grub: Path, key: str, value: str) -> None:
    if not re.match(r"^GRUB_[A-Z0-9_]+$", key):
        raise ValueError(f"Clave inválida en /etc/default/grub: {key!r}")
    content = default_grub.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    new_line = f'{key}="{value}"'
    last_idx = None
    for i, line in enumerate(lines):
        stripped = line.lstrip()
        if stripped.startswith(key + "=") or stripped.startswith(key + " ="):
            last_idx = i
    if last_idx is not None:
        lines[last_idx] = new_line
    else:
        if lines and lines[-1].strip() != "":
            lines.append("")
        lines.append(new_line)
    default_grub.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _run_update_grub() -> None:
    cmd = _detect_update_cmd()
    _log(f"  - Ejecutando: {' '.join(cmd)}")
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.stdout:
        for line in proc.stdout.rstrip().splitlines():
            _log(f"    {line}")
    if proc.stderr:
        for line in proc.stderr.rstrip().splitlines():
            _log(f"    [err] {line}")
    if proc.returncode != 0:
        raise RuntimeError(f"El comando {' '.join(cmd)} falló con código {proc.returncode}")


def read_grub_cfg(job: dict) -> int:
    dest = Path(job["dest"])
    src = Path(job.get("grub_cfg", "/boot/grub/grub.cfg"))
    if not src.is_file():
        raise FileNotFoundError(f"No se encontró {src}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Create a root-owned temporary file and atomically replace dest: on systems
    # with fs.protected_regular, root cannot write directly into a user-owned
    # file inside a world-writable sticky directory such as /tmp.
    fd, tmp = tempfile.mkstemp(prefix=".grub-cfg-", dir=str(dest.parent))
    os.close(fd)
    try:
        with open(src, "rb") as fin, open(tmp, "wb") as fout:
            shutil.copyfileobj(fin, fout)
        os.chmod(tmp, 0o644)
        os.replace(tmp, dest)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except Exception:
                pass
    _log(f"Copia legible de {src} creada en {dest}")
    return 0


def apply_entries(job: dict) -> int:
    state_dir = Path(job.get("state_dir", str(grub_entries.STATE_DIR)))
    custom_script = Path(job.get("custom_script", str(grub_entries.CUSTOM_SCRIPT)))
    default_grub = Path(job.get("default_grub", str(grub_entries.DEFAULT_GRUB)))
    backup_dir = Path(job.get("backup_dir", "/var/backups/grub-editor-gui"))
    grub_d = Path(job.get("grub_d", "/etc/grub.d"))
    run_update = bool(job.get("run_update_grub", True))
    overrides = job.get("default_grub_overrides", {}) or {}

    entries_data = job.get("entries")
    if not isinstance(entries_data, list):
        raise ValueError("Se requiere la lista 'entries'")
    entries = grub_entries.entries_from_state({"entries": entries_data})

    _log("[1/5] Creando backups del estado actual de GRUB")
    if default_grub.exists():
        _log(f"  - Backup {default_grub}: {_backup_file(default_grub, backup_dir)}")
    if grub_d.is_dir():
        for p in sorted(grub_d.iterdir()):
            if grub_entries.STOCK_GENERATOR_RE.match(p.name):
                _backup_file(p, backup_dir)
    if state_dir.is_dir():
        _backup_dir(state_dir, backup_dir)

    _log(f"[2/5] Guardando lista de entradas en {state_dir}")
    state_dir.mkdir(parents=True, exist_ok=True)
    state = grub_entries.state_from_entries(entries)
    (state_dir / "entries.json").write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.chmod(state_dir / "entries.json", 0o644)

    _log(f"[3/5] Instalando generador {custom_script}")
    custom_script.write_text(grub_entries.build_generator_script(entries), encoding="utf-8")
    os.chmod(custom_script, 0o755)

    # Keep the header/theme generators enabled: they initialize gfxterm and
    # load GRUB_THEME. Disable only stock menu-entry generators to avoid
    # duplicates while retaining the edited list.
    # Preserve modes recorded by earlier applies so repeated edits never lose
    # the original permissions needed for restoration.
    disabled: dict[str, int] = {}
    modes_file = state_dir / "disabled_modes.json"
    if modes_file.is_file():
        try:
            saved = json.loads(modes_file.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                disabled = {k: int(v) for k, v in saved.items()}
        except Exception:
            pass
    if grub_d.is_dir():
        for p in sorted(grub_d.iterdir()):
            if not grub_entries.STOCK_GENERATOR_RE.match(p.name):
                continue
            if p == custom_script:
                continue
            if p.name in grub_entries.BOOTSTRAP_GENERATORS:
                original_mode = disabled.pop(p.name, None)
                if original_mode is not None and p.exists():
                    os.chmod(p, int(original_mode))
                _log(f"  - Se conserva activo el generador base {p.name}")
                continue
            mode = stat.S_IMODE(p.stat().st_mode)
            if mode & 0o111:
                disabled[p.name] = mode
                os.chmod(p, mode & ~0o111)
    modes_file.write_text(json.dumps(disabled, indent=2) + "\n", encoding="utf-8")
    _log(f"  - Generadores desactivados: {', '.join(disabled) or '(ninguno)'}")

    if overrides:
        _log(f"[4/5] Aplicando ajustes en {default_grub}")
        for key, value in overrides.items():
            _set_grub_value(default_grub, str(key), str(value))
            _log(f"  - {key}=\"{value}\"")
    else:
        _log("[4/5] Sin cambios en /etc/default/grub")

    if run_update:
        _log("[5/5] Regenerando configuración de GRUB")
        _run_update_grub()
    else:
        _log("[5/5] Regeneración omitida (según solicitud)")
    return 0


def restore_generators(job: dict) -> int:
    state_dir = Path(job.get("state_dir", str(grub_entries.STATE_DIR)))
    custom_script = Path(job.get("custom_script", str(grub_entries.CUSTOM_SCRIPT)))
    backup_dir = Path(job.get("backup_dir", "/var/backups/grub-editor-gui"))
    run_update = bool(job.get("run_update_grub", True))
    grub_d = Path(job.get("grub_d", "/etc/grub.d"))

    _log("[1/3] Restaurando permisos de generadores del sistema")
    modes_file = state_dir / "disabled_modes.json"
    if modes_file.is_file():
        try:
            disabled = json.loads(modes_file.read_text(encoding="utf-8"))
        except Exception:
            disabled = {}
        for name, mode in disabled.items():
            p = grub_d / name
            if p.exists():
                os.chmod(p, int(mode))
                _log(f"  - Restaurado {p.name} ({oct(int(mode))})")

    if custom_script.exists():
        _backup_file(custom_script, backup_dir)
        custom_script.unlink()
        _log(f"  - Eliminado {custom_script}")
    if state_dir.is_dir():
        _backup_dir(state_dir, backup_dir)
        shutil.rmtree(state_dir)
        _log(f"  - Eliminado estado {state_dir}")

    if run_update:
        _log("[2/3] Regenerando configuración de GRUB")
        _run_update_grub()
    else:
        _log("[2/3] Regeneración omitida")
    _log("[3/3] Generadores originales restaurados.")
    return 0


def _detect_plymouth_set_default_theme() -> str:
    for candidate in (
        "/usr/local/sbin/plymouth-set-default-theme",
        "/usr/sbin/plymouth-set-default-theme",
        "/usr/bin/plymouth-set-default-theme",
        "/sbin/plymouth-set-default-theme",
        "plymouth-set-default-theme",
    ):
        path = shutil.which(candidate) if not os.path.isabs(candidate) else (
            candidate if os.path.isfile(candidate) else None
        )
        if path and os.access(path, os.X_OK):
            return path
    raise RuntimeError("No se encontró plymouth-set-default-theme.")


def apply_plymouth(job: dict) -> int:
    """Select an installed Plymouth theme and rebuild initramfs."""
    theme_name = str(job.get("theme_name", "")).strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", theme_name):
        raise ValueError(f"Nombre de tema Plymouth inválido: {theme_name!r}")

    themes_dir = Path(job.get("themes_dir", str(PLYMOUTH_THEMES_DIR)))
    config_file = Path(job.get("plymouth_config", str(PLYMOUTH_CONFIG)))
    backup_dir = Path(job.get("backup_dir", "/var/backups/grub-editor-gui"))
    source_value = job.get("source_dir")
    target_dir = themes_dir / theme_name
    staged_dir: Path | None = None
    setter = _detect_plymouth_set_default_theme()

    if source_value:
        if not theme_name.startswith("grub-editor-"):
            raise ValueError("Las copias personalizadas deben usar el prefijo 'grub-editor-'.")
        source_dir = Path(source_value).resolve()
        if not source_dir.is_dir() or not (source_dir / f"{theme_name}.plymouth").is_file():
            raise FileNotFoundError(
                f"No se encontró {theme_name}.plymouth en {source_dir}"
            )
        if not (source_dir / f"{theme_name}.script").is_file():
            raise FileNotFoundError(f"No se encontró {theme_name}.script en {source_dir}")
        if target_dir.is_symlink():
            raise RuntimeError(f"Se rechaza instalar sobre un enlace simbólico: {target_dir}")
        if target_dir.exists() and not target_dir.is_dir():
            raise RuntimeError(f"El destino del tema no es un directorio: {target_dir}")
        if target_dir.is_dir():
            is_ours = any(
                "Description=Tema creado con GRUB Theme Editor"
                in descriptor.read_text(encoding="utf-8", errors="replace")
                for descriptor in target_dir.glob("*.plymouth")
            )
            if not is_ours:
                raise RuntimeError(
                    f"Se rechazó reemplazar un tema Plymouth ajeno a la aplicación: {target_dir}"
                )
    elif not target_dir.is_dir():
        raise FileNotFoundError(f"No está instalado el tema Plymouth: {theme_name}")

    _log("[1/3] Respaldando la configuración actual de Plymouth")
    if config_file.is_file():
        backup = _backup_file(config_file, backup_dir)
        _log(f"  - Backup de {config_file}: {backup}")
    else:
        _log(f"  - Aviso: no existe {config_file}; Plymouth elegirá el tema por defecto.")

    if source_value:
        if target_dir.exists():
            backup = _backup_dir(target_dir, backup_dir)
            _log(f"  - Backup del tema existente: {backup}")
        themes_dir.mkdir(parents=True, exist_ok=True)
        staged_dir = themes_dir / f".{theme_name}.tmp-install"
        if staged_dir.exists():
            shutil.rmtree(staged_dir)
        shutil.copytree(source_dir, staged_dir)
        # Descriptors store absolute asset/script paths. Repoint these paths
        # into the installed copy so the active theme does not depend on the
        # user's home directory remaining available during boot.
        for descriptor in staged_dir.glob("*.plymouth"):
            content = descriptor.read_text(encoding="utf-8", errors="replace")
            content = content.replace(str(source_dir), str(target_dir))
            descriptor.write_text(content, encoding="utf-8")
        if target_dir.exists():
            if target_dir.is_dir():
                shutil.rmtree(target_dir)
            else:
                target_dir.unlink()
        staged_dir.replace(target_dir)
        _log(f"  - Tema personalizado instalado en {target_dir}")
    cmd = [setter, theme_name, "--rebuild-initrd"]
    _log("[2/3] Aplicando el tema y regenerando initramfs")
    _log(f"  - Ejecutando: {' '.join(cmd)}")
    proc = subprocess.run(cmd, text=True, capture_output=True)
    if proc.stdout:
        for line in proc.stdout.rstrip().splitlines():
            _log(f"    {line}")
    if proc.stderr:
        for line in proc.stderr.rstrip().splitlines():
            _log(f"    [err] {line}")
    if proc.returncode != 0:
        raise RuntimeError(
            f"plymouth-set-default-theme falló con código {proc.returncode}; "
            f"el backup de la configuración está en {backup_dir}."
        )
    _log("[3/3] Tema Plymouth aplicado correctamente.")
    _log(f"Tema activo: {theme_name}")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Uso: privileged_helper.py <job.json>", file=sys.stderr)
        return 2
    job_path = Path(argv[1])
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
        action = job.get("action", "apply_theme")
        if action == "apply_theme":
            return apply(job)
        if action == "apply_entries":
            return apply_entries(job)
        if action == "restore_generators":
            return restore_generators(job)
        if action == "read_grub_cfg":
            return read_grub_cfg(job)
        if action == "apply_plymouth":
            return apply_plymouth(job)
        raise ValueError(f"Acción desconocida: {action!r}")
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

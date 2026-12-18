#!/usr/bin/env python3
"""Privileged helper for grub-editor-gui.

This script is intended to be executed via pkexec as root. It performs only
the minimal operations required to install a GRUB theme safely:

- backup /etc/default/grub
- backup existing theme dir (if any)
- copy theme files into /boot/grub/themes/<name>
- set GRUB_THEME in /etc/default/grub
- run update-grub / grub-mkconfig

It reads a JSON job file passed as the first argument.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path


def _log(msg: str) -> None:
    print(msg, flush=True)


def _backup_file(path: Path, backup_dir: Path) -> str:
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = backup_dir / f"{path.name}.bak.{ts}"
    shutil.copy2(path, backup)
    return str(backup)


def _backup_dir(path: Path, backup_dir: Path) -> str | None:
    if not path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = backup_dir / f"{path.name}.dir.bak.{ts}"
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


def _detect_update_cmd() -> list[str]:
    for name in ("/usr/sbin/update-grub", "/usr/bin/update-grub", "/sbin/update-grub", "update-grub"):
        p = shutil.which(name) if not os.path.isabs(name) else (name if os.path.exists(name) else None)
        if p:
            return [p]
    for name in ("/usr/sbin/grub-mkconfig", "/usr/bin/grub-mkconfig", "/sbin/grub-mkconfig", "grub-mkconfig"):
        p = shutil.which(name) if not os.path.isabs(name) else (name if os.path.exists(name) else None)
        if p:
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


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("Uso: privileged_helper.py <job.json>", file=sys.stderr)
        return 2
    job_path = Path(argv[1])
    try:
        job = json.loads(job_path.read_text(encoding="utf-8"))
        return apply(job)
    except Exception as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))

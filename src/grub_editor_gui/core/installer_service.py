from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .system import which


@dataclass
class ApplyResult:
    ok: bool
    returncode: int | None
    command: list[str]
    output: str
    error: str | None = None


def _helper_path() -> Path:
    return Path(__file__).resolve().parent / "privileged_helper.py"


def build_apply_job(
    source_dir: str | Path,
    theme_name: str,
    *,
    target_root: str = "/boot/grub/themes",
    default_grub: str = "/etc/default/grub",
    backup_dir: str = "/var/backups/grub-editor-gui",
    run_update_grub: bool = True,
) -> dict:
    return {
        "source_dir": str(Path(source_dir).resolve()),
        "theme_name": theme_name,
        "target_root": target_root,
        "default_grub": default_grub,
        "backup_dir": backup_dir,
        "run_update_grub": run_update_grub,
    }


def can_use_pkexec() -> bool:
    return which("pkexec") is not None


def run_privileged_job(job: dict, on_line: Callable[[str], None] | None = None) -> ApplyResult:
    """Run an arbitrary job through the privileged helper via pkexec.

    Runs synchronously; call from a background thread.
    """
    helper = _helper_path()
    if not helper.exists():
        return ApplyResult(False, None, [], "", f"No se encontró el helper privilegiado: {helper}")
    if not can_use_pkexec():
        return ApplyResult(False, None, [], "", "No se encontró 'pkexec'. Instala polkit/pkexec.")

    # Write job to a temp file readable by root.
    fd, job_path = tempfile.mkstemp(prefix="grub-theme-job-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(job, f)
        os.chmod(job_path, 0o644)

        python = which("python3") or "/usr/bin/python3"
        cmd = ["pkexec", python, str(helper), job_path]
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
            )
        except Exception as e:
            return ApplyResult(False, None, cmd, "", str(e))

        lines: list[str] = []
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            if on_line:
                on_line(line)
        proc.wait()
        out = "".join(lines)
        ok = proc.returncode == 0
        if ok:
            return ApplyResult(ok=True, returncode=proc.returncode, command=cmd, output=out)

        # Build a helpful error message. Keep the job file for manual retry.
        detail = out.strip()
        manual = f"sudo {python} {helper} {job_path}"
        hint = ""
        lowered = detail.lower()
        if proc.returncode == 126 or "not authorized" in lowered or "permission denied" in lowered or "no authentication agent" in lowered or "dismissed" in lowered:
            hint = (
                "\n\nNo se pudo autorizar la acción mediante pkexec (¿no apareció el diálogo de contraseña?). "
                "Comprueba que haya un agente de Polkit activo en tu sesión gráfica.\n"
                f"Alternativa: ejecuta manualmente en una terminal:\n  {manual}\n"
                f"(El archivo de trabajo se conservó en: {job_path})"
            )
        elif proc.returncode == 127:
            hint = f"\n\nComando no encontrado. Prueba manualmente:\n  {manual}\n(Archivo de trabajo: {job_path})"
        else:
            hint = f"\n\nSi necesitas reintentar manualmente:\n  {manual}\n(Archivo de trabajo: {job_path})"

        err = f"El helper terminó con código {proc.returncode}."
        if detail:
            err += f"\n\nSalida:\n{detail}"
        err += hint
        return ApplyResult(ok=False, returncode=proc.returncode, command=cmd, output=out, error=err)
    finally:
        # Keep job file only on failure? We already returned on failure; this runs on success.
        try:
            if 'ok' in locals() and ok:
                os.unlink(job_path)
        except Exception:
            pass


def apply_theme(
    source_dir: str | Path,
    theme_name: str,
    *,
    run_update_grub: bool = True,
    on_line: Callable[[str], None] | None = None,
) -> ApplyResult:
    job = build_apply_job(source_dir, theme_name, run_update_grub=run_update_grub)
    return run_privileged_job(job, on_line=on_line)


def apply_plymouth_theme(
    theme_name: str,
    source_dir: str | Path | None = None,
    *,
    on_line: Callable[[str], None] | None = None,
) -> ApplyResult:
    job = {
        "action": "apply_plymouth",
        "theme_name": theme_name,
    }
    if source_dir is not None:
        job["source_dir"] = str(Path(source_dir).resolve())
    return run_privileged_job(job, on_line=on_line)


def stage_theme_source(
    source_dir: str | Path, theme_text: str
) -> tuple[tempfile.TemporaryDirectory, Path]:
    """Create a disposable writable copy containing the editor's current text.

    The caller owns the TemporaryDirectory and must clean it up after the
    privileged helper has finished reading the staged theme.
    """
    source = Path(source_dir).resolve()
    if not source.is_dir():
        raise FileNotFoundError(f"El directorio del tema no existe: {source}")

    temporary = tempfile.TemporaryDirectory(prefix="grub-editor-apply-")
    staged = Path(temporary.name) / source.name
    try:
        shutil.copytree(source, staged)
        normalized = theme_text if theme_text.endswith("\n") else theme_text + "\n"
        (staged / "theme.txt").write_text(normalized, encoding="utf-8")
    except Exception:
        temporary.cleanup()
        raise
    return temporary, staged


def read_grub_cfg(on_line: Callable[[str], None] | None = None) -> tuple[str | None, str | None]:
    """Read /boot/grub/grub.cfg via a privileged copy (returns text or error)."""
    fd, dest = tempfile.mkstemp(prefix="grub-cfg-read-", suffix=".cfg")
    os.close(fd)
    try:
        os.chmod(dest, 0o644)
        res = run_privileged_job({"action": "read_grub_cfg", "dest": dest}, on_line=on_line)
        if not res.ok:
            return None, res.error
        return Path(dest).read_text(encoding="utf-8", errors="replace"), None
    except Exception as e:
        return None, str(e)
    finally:
        try:
            os.unlink(dest)
        except Exception:
            pass


def apply_grub_entries(
    entries: list[dict],
    default_grub_overrides: dict[str, str] | None = None,
    on_line: Callable[[str], None] | None = None,
) -> ApplyResult:
    job = {
        "action": "apply_entries",
        "entries": entries,
        "default_grub_overrides": default_grub_overrides or {},
        "run_update_grub": True,
    }
    return run_privileged_job(job, on_line=on_line)


def restore_grub_generators(on_line: Callable[[str], None] | None = None) -> ApplyResult:
    return run_privileged_job({"action": "restore_generators", "run_update_grub": True}, on_line=on_line)

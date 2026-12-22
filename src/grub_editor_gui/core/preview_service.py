from __future__ import annotations

import os
import signal
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .system import detect_system, preview_backend_command


@dataclass
class PreviewResult:
    ok: bool
    returncode: int | None
    command: list[str]
    stdout: str
    stderr: str
    error: str | None = None


class PreviewService:
    def __init__(self) -> None:
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()

    def backend_status(self) -> tuple[bool, str]:
        info = detect_system()
        if not info.has_grub2_theme_preview:
            return (
                False,
                "No se encontró 'grub2-theme-preview'. Instálalo con:\n"
                "  python3 -m pip install --user grub2-theme-preview\n"
                "y asegúrate de que ~/.local/bin esté en tu PATH.",
            )
        if not info.has_qemu:
            return (
                False,
                "No se encontró 'qemu-system-x86_64'. Instala QEMU (paquete qemu-system-x86).",
            )
        if not info.has_mtools:
            return (
                False,
                "No se encontró 'mcopy' (mtools), necesario para grub2-theme-preview.\n"
                "Instálalo con: sudo apt install mtools",
            )
        # KVM is optional but nice.
        if not info.has_kvm:
            return (True, "Aviso: /dev/kvm no está disponible; la preview funcionará más lenta (sin KVM).")
        return (True, "Backend de preview disponible.")

    def is_running(self) -> bool:
        with self._lock:
            return self._process is not None and self._process.poll() is None

    def stop(self) -> None:
        with self._lock:
            proc = self._process
        if proc is None:
            return
        if proc.poll() is not None:
            return
        try:
            proc.send_signal(signal.SIGTERM)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def run_preview(
        self,
        theme_dir: str | Path,
        resolution: str | None = None,
        timeout: int | None = None,
        extra_args: list[str] | None = None,
        on_line: Callable[[str], None] | None = None,
    ) -> PreviewResult:
        """Run grub2-theme-preview and block until it exits. Call from a thread."""
        theme_dir = str(Path(theme_dir))
        cmd = preview_backend_command(theme_dir, resolution=resolution)
        if not cmd:
            return PreviewResult(
                ok=False,
                returncode=None,
                command=["grub2-theme-preview", theme_dir],
                stdout="",
                stderr="",
                error="grub2-theme-preview no está instalado.",
            )
        if extra_args:
            cmd.extend(extra_args)

        env = os.environ.copy()
        # Ensure ~/.local/bin is visible (common when launched from desktop).
        local_bin = str(Path.home() / ".local" / "bin")
        path = env.get("PATH", "")
        if local_bin not in path.split(":"):
            env["PATH"] = local_bin + ":" + path

        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                env=env,
            )
        except Exception as e:
            return PreviewResult(ok=False, returncode=None, command=cmd, stdout="", stderr="", error=str(e))

        with self._lock:
            self._process = proc

        output_lines: list[str] = []
        try:
            assert proc.stdout is not None
            for line in proc.stdout:
                output_lines.append(line)
                if on_line:
                    on_line(line)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
                output_lines.append("\n[Preview terminada por timeout]\n")
        finally:
            with self._lock:
                self._process = None

        out = "".join(output_lines)
        rc = proc.returncode
        error = None
        if rc != 0:
            error = f"El proceso terminó con código {rc}."
            if "mcopy" in out and "mtools" in out:
                error = (
                    "Falta 'mcopy' (paquete mtools), requerido por grub2-theme-preview.\n"
                    "Instálalo con: sudo apt install mtools"
                )
        return PreviewResult(
            ok=(rc == 0),
            returncode=rc,
            command=cmd,
            stdout=out,
            stderr="",
            error=error,
        )

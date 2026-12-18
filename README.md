# grub-editor-gui

Editor gráfico de temas GRUB2 con vista previa real (QEMU vía `grub2-theme-preview`).

## Estado

MVP en desarrollo. Ver `PLAN.md` para el alcance y la arquitectura.

## Requisitos

- Python 3 + PyGObject (`python3-gi`, GTK 3)
- Herramientas GRUB del sistema (`grub-mkconfig`/`update-grub`, `grub-mkfont`)
- `qemu-system-x86_64` (para vista previa real)
- `grub2-theme-preview` (backend de preview)

## Ejecutar (desde el código fuente)

```bash
PYTHONPATH=src python3 -m grub_editor_gui
```

## Vista previa

La vista previa usa `grub2-theme-preview`. Si no está instalado:

```bash
python3 -m pip install --user grub2-theme-preview
```

## Seguridad

La aplicación no modifica `grub.cfg` manualmente. Las operaciones privilegiadas
(copiar a `/boot/grub/themes/`, editar `/etc/default/grub`, ejecutar
`update-grub`) se realizan mediante un helper separado invocado con `pkexec`,
con backup previo.

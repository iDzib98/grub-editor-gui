# grub-editor-gui

Editor gráfico de temas GRUB2 con vista previa real (QEMU vía `grub2-theme-preview`).

## Estado

MVP en desarrollo. Ver `PLAN.md` para el alcance y la arquitectura.

## Requisitos

- Python 3 + PyGObject (`python3-gi`, GTK 3)
- Herramientas GRUB del sistema (`grub-mkconfig`/`update-grub`, `grub-mkfont`)
- `qemu-system-x86_64`, `mtools`, `xorriso` (para vista previa real)
- `grub2-theme-preview` (backend de preview)
- `librsvg2-common` / `librsvg2-bin` o `imagemagick` (opcional, para importar iconos SVG u otros formatos)

## Ejecutar (desde el código fuente)

```bash
PYTHONPATH=src python3 -m grub_editor_gui
```

## Vista previa

La vista previa usa `grub2-theme-preview`. Si no está instalado:

```bash
python3 -m pip install --user grub2-theme-preview
```

## Vista previa aproximada

El panel «Tema» incluye una vista previa aproximada dibujada con Cairo/Pango que
respeta la resolución GRUB, expresiones de geometría (`%`, `px`, `50%-200`),
fuentes `.pf2` (sin ajuste de línea, como GRUB), cajas nine-slice
(`boot_menu_*.png`, `item_*.png`, `select_*.png`, `slider_*.png`), iconos de
entradas y barra de desplazamiento. Puede colocarse **Abajo**, **Derecha** o en
**Ventana separada**.

## Gestor de iconos

La pestaña «Iconos» muestra la galería de `<tema>/icons/*.png`. Permite importar
iconos desde PNG, SVG, JPG u otros formatos (conversión a PNG conservando
transparencia), renombrarlos al `--class` de GRUB, eliminarlos, y elegir el
icono por defecto (`unknown.png`).

## Lista de sistemas (entradas GRUB)

La pestaña «Entradas GRUB» lee las entradas reales de `/boot/grub/grub.cfg` y
permite renombrar títulos, editar el cuerpo de cada `menuentry`, cambiar el
`--class` (icono), añadir/eliminar/reordenar entradas y ajustar
`GRUB_DEFAULT`, `GRUB_TIMEOUT`, `GRUB_DISTRIBUTOR` y `GRUB_DISABLE_SUBMENU`.

Al aplicar, el helper privilegiado guarda el estado en
`/etc/grub-editor-gui/entries.json`, genera `/etc/grub.d/45_grub_editor_gui`,
desactiva (con backups) los generadores originales de `/etc/grub.d` y ejecuta
`update-grub`. El botón «Restaurar generadores» revierte por completo este
cambio. La lista editada también se usa en la preview aproximada y en la
preview real (`--grub-cfg`).

## Seguridad

La aplicación no modifica `grub.cfg` manualmente. Las operaciones privilegiadas
(copiar a `/boot/grub/themes/`, editar `/etc/default/grub`, instalar el
generador de entradas y ejecutar `update-grub`) se realizan mediante un helper
separado invocado con `pkexec`, con backup previo.

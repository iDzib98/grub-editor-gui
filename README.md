# grub-editor-gui

Editor GTK 3 para temas GRUB2, entradas del menú de arranque y temas Plymouth.
Incluye vista previa aproximada y render real de GRUB con QEMU mediante
`grub2-theme-preview`.

## Estado

Versión **0.2.0**. Orientado a Debian y distribuciones derivadas con GRUB2.
Consulta `CHANGELOG.md` para los cambios de esta versión y `PLAN.md` para la
arquitectura y la hoja de ruta.

## Requisitos

- Python 3.10+, PyGObject (`python3-gi`) y GTK 3.
- GRUB2 (`grub-common`, `update-grub` o `grub-mkconfig`).
- `pkexec` y un agente Polkit activo para aplicar cambios al sistema.
- Opcional: `grub2-theme-preview`, `qemu-system-x86`, `mtools` y `xorriso` para
  la vista previa real.
- Plymouth instalado para gestionar el splash de arranque.
- `librsvg2-common`/`librsvg2-bin` o ImageMagick para importar formatos de imagen
  adicionales a los iconos PNG.

## Instalación y ejecución

Instala el paquete Debian:

```bash
sudo apt install ./dist/grub-editor-gui_0.2.0_all.deb
```

O ejecuta desde el código fuente:

```bash
PYTHONPATH=src python3 -m grub_editor_gui
```

## Editor GRUB

Las pestañas **Visual**, **Texto (theme.txt)**, **Iconos** y **Entradas GRUB**
están al mismo nivel. El editor conserva el texto y comentarios de `theme.txt`.
La vista previa aproximada respeta la resolución, expresiones de geometría
(`%`, `px`, `50%-200`), fuentes `.pf2`, cajas nine-slice, iconos y barra de
desplazamiento. Puede colocarse abajo, a la derecha o en una ventana separada.

La pestaña **Iconos** permite importar imágenes, convertirlas a PNG conservando
transparencia, asignarlas a clases de GRUB y elegir un icono por defecto.

La pestaña **Entradas GRUB** lee la configuración generada y permite renombrar,
editar, añadir, eliminar y reordenar entradas, además de ajustar opciones
compatibles de `/etc/default/grub`.

Al aplicar una lista personalizada, la app instala
`/etc/grub.d/45_grub_editor_gui`, desactiva con backups los generadores de
entradas que duplicarían el menú y conserva activos `00_header` y
`05_debian_theme`. Estos inicializan el entorno gráfico y cargan `GRUB_THEME`.
El botón **Restaurar generadores** retira el generador personalizado y recupera
los permisos anteriores.

## Temas Plymouth

La pestaña **Plymouth** lista los temas instalados y muestra las imágenes que
puede detectar para una vista previa orientativa. Permite seleccionar un tema
instalado o crear una copia basada en **Joy** con fondo y logo PNG propios. La
copia de trabajo queda en los datos del usuario; al aplicarla se instala con el
prefijo `grub-editor-`, sin modificar los temas originales.

Aplicar un tema Plymouth respalda `/etc/plymouth/plymouthd.conf` en
`/var/backups/grub-editor-gui/` y regenera el initramfs. Se necesita `pkexec`;
el cambio se verá en el siguiente arranque.

## Seguridad y recuperación

La aplicación nunca edita `/boot/grub/grub.cfg` manualmente. Las acciones
privilegiadas pasan por un helper separado ejecutado con `pkexec`, piden
confirmación y crean backups antes de cambiar configuraciones, generadores o
temas existentes. Los temas GRUB de solo lectura se aplican desde una copia
temporal; los originales permanecen intactos.

La aplicación no altera opciones de firmware ni Secure Boot. Conserva los
backups bajo `/var/backups/grub-editor-gui/` para facilitar la recuperación.

## Pruebas y paquete

Ejecuta las pruebas con:

```bash
python3 -m pytest
```

Construye el paquete Debian con:

```bash
bash scripts/build_deb.sh
```

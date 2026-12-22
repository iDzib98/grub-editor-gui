# grub-editor-gui — Estado y hoja de ruta

## Versión actual

**0.2.0** — editor GTK 3 para temas GRUB2, entradas del menú y temas Plymouth,
con previsualización y operaciones privilegiadas protegidas con backups.

## Funciones implementadas

- Abrir, crear, editar y guardar temas GRUB2, preservando el texto y comentarios
  de `theme.txt`.
- Editor visual y de texto, previsualización aproximada y render real mediante
  `grub2-theme-preview`/QEMU.
- Gestión e importación de iconos de entradas.
- Edición de títulos, orden, clases y contenido de entradas GRUB.
- Selector Plymouth para los temas instalados y creación de una copia de «Joy»
  con fondo y logo PNG propios.
- Aplicación privilegiada mediante `pkexec`, backups automáticos y regeneración
  mediante `update-grub` o `plymouth-set-default-theme --rebuild-initrd`.

## Arquitectura actual

- `src/grub_editor_gui/core/`: modelo de temas, lectura de GRUB, detección del
  sistema, staging temporal, Plymouth y helper privilegiado.
- `src/grub_editor_gui/ui/`: ventana GTK y pestañas Visual, Texto, Iconos,
  Entradas GRUB y Plymouth.
- `tests/`: pruebas unitarias del modelo, servicios, generadores, preview y
  aplicación privilegiada.
- `scripts/build_deb.sh`: construcción del paquete Debian `Architecture: all`.

El helper no escribe manualmente `/boot/grub/grub.cfg`: actualiza sus entradas
fuente y ejecuta el generador del sistema. Al aplicar una lista personalizada
mantiene activos `00_header` y `05_debian_theme`, que preparan el modo gráfico y
cargan `GRUB_THEME`; desactiva únicamente los generadores de entradas que
duplicarían el menú. Los temas Plymouth personalizados se instalan con el
prefijo `grub-editor-` y no reemplazan temas de paquetes.

## Compatibilidad y dependencias

Prioridad para Debian y derivados con GRUB2, Plymouth, GTK 3 y Polkit. La preview
real requiere `grub2-theme-preview`, QEMU y las utilidades que este backend
necesite. La aplicación básica funciona sin esas dependencias, aunque no tendrá
preview real.

## Siguientes mejoras

- Ampliar la previsualización Plymouth a más formatos y motores de tema.
- Añadir importación/exportación de temas y más controles visuales.
- Ejecutar la suite completa en CI para las versiones de Python y Debian
  soportadas.

## Límites deliberados

- No editar `grub.cfg` directamente.
- No modificar los archivos originales de temas Plymouth instalados por
  paquetes.
- Las operaciones sobre `/boot`, `/etc` e initramfs requieren autorización y
  deben conservar un backup recuperable.

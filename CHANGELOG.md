# Historial de cambios

## [0.2.0] - 2026-12-22

### Añadido

- Pestaña Plymouth para seleccionar temas instalados y personalizar una copia de
  «Joy» con fondo y logo PNG propios.
- Gestión de iconos de entradas y editor de entradas GRUB.
- Vista previa aproximada mejorada, con soporte de fuentes `.pf2`, geometría,
  cajas nine-slice, iconos y barra de desplazamiento.

### Corregido

- Se conservan activos `00_header` y `05_debian_theme` al aplicar una lista
  personalizada, para que GRUB pueda definir sus funciones gráficas y cargar
  `GRUB_THEME`. También se recuperan si una versión anterior los había
  desactivado.
- Se detectan las herramientas GRUB en rutas administrativas aunque no estén
  presentes en `PATH`.
- Se puede aplicar un tema GRUB de solo lectura desde una copia temporal sin
  modificar el original.
- El helper respalda y retira el drop-in conocido de Cutefish cuando este
  sobrescribe `GRUB_THEME`.

### Seguridad

- Las acciones privilegiadas crean backups y regeneran GRUB/initramfs mediante
  las herramientas del sistema; la aplicación no edita `grub.cfg` directamente.
- Las copias Plymouth personalizadas usan el prefijo `grub-editor-` y no
  reemplazan temas instalados por paquetes.

## [0.1.0] - Versión inicial

- Editor GTK para temas GRUB2 con edición visual/textual y preview real.

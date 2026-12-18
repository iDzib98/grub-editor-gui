# grub-editor-gui — Plan

## Resumen
Editor gráfico de GRUB (enfocado en temas) con **vista previa real** del menú.  
Nombre del proyecto: **grub-editor-gui**.

## Objetivo
Ofrecer una alternativa tipo Grub Customizer, pero con previsualización fiel del tema (render real de GRUB) y un flujo seguro para aplicar cambios.

## Distros objetivo (compatibilidad prioritaria)
- Debian
- Ubuntu
- Linux Mint
- Zorin OS
- Deepin

Todas base Debian/Ubuntu. Se prioriza compatibilidad sobre estética nativa.

## Stack elegido
- **Lenguaje:** Python 3
- **UI:** GTK 3 (PyGObject / `python3-gi`, `gir1.2-gtk-3.0`)
- **Preview real:** integración con `grub2-theme-preview` (render de GRUB vía QEMU/KVM) como backend principal
- **Privilegios:** `pkexec`/polkit para operaciones que escriben en `/boot` y ejecutan `update-grub`
- **Empaquetado objetivo:** `.deb` (con dependencias declaradas)

### Dependencias de runtime (previstas)
- `python3`, `python3-gi`, `gir1.2-gtk-3.0`
- `grub-common` (y herramientas GRUB del sistema)
- `qemu-system-x86` (para preview real)
- `ovmf` (recomendado para preview UEFI, según caso)
- `grub2-theme-preview` (backend de preview; empaquetado o dependencia documentada)
- Opcional: `grub-emu` como fallback limitado

## Alcance

### MVP (v1)
1. **Gestión de temas**
   - Abrir una carpeta de tema GRUB2 existente.
   - Crear un tema nuevo desde plantilla.
   - Listar archivos del tema (`theme.txt`, imágenes, fuentes `.pf2`).

2. **Editor de tema**
   - Editor de texto para `theme.txt` (con guardado).
   - Editor visual básico (formularios) para propiedades comunes:
     - fondo (desktop-image)
     - título/mensaje
     - tipografía (fuente .pf2)
     - boot_menu (posición, tamaño, colores de item seleccionado/normal)
     - progress_bar (visible, posición/tamaño)
   - Validación básica del formato/bloques de `theme.txt`.

3. **Vista previa real**
   - Botón "Previsualizar" que renderiza el tema con backend real (QEMU).
   - Selector de resolución (p. ej. 1024x768, 1366x768, 1920x1080, auto).
   - Auto-refresh opcional con debounce al guardar (no en cada pulsación).
   - Mostrar salida/errores de preview de forma legible.

4. **Aplicación segura**
   - Backup automático antes de aplicar (tema y `/etc/default/grub`).
   - Instalar/copiar tema a `/boot/grub/themes/<nombre>/`.
   - Actualizar `GRUB_THEME=` en `/etc/default/grub`.
   - Ejecutar `update-grub` (o `grub-mkconfig` según distro).
   - Confirmación clara antes de acciones privilegiadas.

5. **UX mínima**
   - Indicar ruta del tema actual.
   - Estado: "sin cambios / modificado / aplicado".
   - Mensajes de error claros (falta QEMU, permisos, parseo inválido, etc.).

### v2 (posterior)
- Gestión de configuración GRUB tipo Grub Customizer:
  - timeout, entrada por defecto, resolución GRUB
  - parámetros de kernel (`GRUB_CMDLINE_LINUX_DEFAULT`)
  - habilitar/deshabilitar recuperación
- Vista previa integrada embebida (si es viable) en lugar de ventana separada.
- Importar/exportar temas (zip/tar).
- Conversión de fuentes (`ttf/otf` -> `.pf2`) vía `grub-mkfont`.

### Fuera de alcance (por ahora)
- Edición manual directa de `/boot/grub/grub.cfg` como flujo principal.
- Soporte garantizado para BURG u otros bootloaders no-GRUB2.
- WYSIWYG pixel-perfect con drag-and-drop completo (complejidad alta para MVP).

## Arquitectura propuesta

```text
grub-editor-gui/
├── PLAN.md
├── README.md
├── pyproject.toml / setup.cfg
├── data/
│   ├── grub-editor-gui.desktop
│   ├── icons/
│   └── polkit/                 # policy para helper privilegiado
├── src/grub_editor_gui/
│   ├── __main__.py
│   ├── app.py                  # arranque Gtk.Application
│   ├── ui/
│   │   ├── main_window.py
│   │   ├── theme_editor.py     # panel visual + texto
│   │   ├── preview_panel.py
│   │   └── dialogs.py
│   ├── core/
│   │   ├── theme_model.py      # carga/parseo/serialización theme.txt
│   │   ├── preview_service.py  # integración grub2-theme-preview/QEMU
│   │   ├── installer_service.py# aplicar tema de forma segura
│   │   ├── grub_config.py      # lectura/edición controlada de /etc/default/grub
│   │   └── system.py           # detección distro/herramientas (update-grub/grub-mkconfig)
│   └── templates/
│       └── default_theme/      # plantilla base de tema
└── tests/
    ├── test_theme_model.py
    └── test_grub_config.py
```

## Diseño técnico clave

### 1) Modelo de tema (`theme_model`)
- Representar `theme.txt` como estructura (bloques + propiedades).
- Soportar: propiedades globales, `+ boot_menu {}`, `+ progress_bar {}`, `+ image {}`, `+ label {}` (mínimo necesario).
- Preservar comentarios cuando sea posible (si no, documentar limitación).
- Serializar de vuelta a `theme.txt` de forma determinista.

### 2) Preview real (`preview_service`)
- Backend principal: invocar `grub2-theme-preview <theme_dir> --resolution <WxH>`.
- Comprobar disponibilidad de QEMU/KVM y del backend antes de lanzar.
- Ejecutar en proceso aparte (no bloquear la UI); mostrar logs/código de salida.
- Estrategia "casi tiempo real": re-render al guardar + debounce (1-2 s).

### 3) Aplicación segura (`installer_service`)
- Flujo:
  1. Validar tema.
  2. Crear backup con timestamp (tema destino previo y `default/grub`).
  3. Copiar tema a `/boot/grub/themes/<nombre>/` (privilegiado).
  4. Escribir/actualizar `GRUB_THEME="..."` en `/etc/default/grub` (privilegiado).
  5. Ejecutar `update-grub` o `grub-mkconfig -o /boot/grub/grub.cfg`.
- No tocar `grub.cfg` manualmente.
- Reportar cada paso al usuario.

### 4) Privilegios
- La GUI corre como usuario normal.
- Solo un helper mínimo se ejecuta con privilegios (pkexec) para:
  - copiar a `/boot/grub/themes/`
  - modificar `/etc/default/grub`
  - regenerar configuración GRUB

## Riesgos y mitigaciones
- **Romper configuración de GRUB:** backups automáticos + confirmaciones + nunca editar `grub.cfg` directo.
- **Preview no disponible (sin QEMU/KVM):** detección previa y mensaje con instrucciones; degradar a modo "solo edición".
- **Diferencias entre distros (update-grub vs grub-mkconfig):** detectar comando disponible.
- **Formato theme.txt complejo:** MVP con subconjunto soportado + editor de texto libre como escape hatch.
- **Permisos/entornos (Secure Boot/EFI):** documentar límites; no modificar firmware.

## Criterios de aceptación (MVP)
- Abre un tema GRUB existente y muestra sus archivos.
- Permite editar `theme.txt` y guardar cambios.
- Genera una **vista previa real** del tema en una resolución elegida.
- Aplica el tema al sistema con backup y `update-grub` exitoso.
- Funciona en Debian/Ubuntu/Mint/Zorin (y arranca en Deepin) con GTK 3.

## Siguientes pasos (cuando se pase a implementación)
1. Crear esqueleto del proyecto Python + GTK3 (ventana principal).
2. Implementar `theme_model` con carga/guardado de `theme.txt`.
3. Integrar `preview_service` con `grub2-theme-preview`.
4. Implementar `installer_service` con helper privilegiado + backups.
5. Empaquetar `.deb` y probar en las distros objetivo.

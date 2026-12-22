#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PKG_NAME="grub-editor-gui"
VERSION="0.2.0"
ARCH="all"
BUILD_DIR="$ROOT/build/deb"
STAGE="$BUILD_DIR/${PKG_NAME}_${VERSION}_${ARCH}"
DIST="$ROOT/dist"

rm -rf "$STAGE"
mkdir -p "$STAGE/DEBIAN" \
         "$STAGE/usr/bin" \
         "$STAGE/usr/lib/python3/dist-packages" \
         "$STAGE/usr/share/applications" \
         "$STAGE/usr/share/doc/$PKG_NAME" \
         "$DIST"

# Control file
cat > "$STAGE/DEBIAN/control" <<EOF
Package: $PKG_NAME
Version: $VERSION
Section: utils
Priority: optional
Architecture: $ARCH
Maintainer: grub-editor-gui contributors <noreply@example.com>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-3.0, grub-common
Recommends: qemu-system-x86, mtools, xorriso, librsvg2-common, librsvg2-bin, pkexec | policykit-1
Suggests: grub2-theme-preview, imagemagick
Description: Editor gráfico de temas GRUB2, entradas y Plymouth
 grub-editor-gui es un editor GTK para temas GRUB2, entradas GRUB y Plymouth.
 Incluye previsualización, backups y aplicación segura mediante Polkit.
EOF

# Launcher
cat > "$STAGE/usr/bin/$PKG_NAME" <<'EOF'
#!/usr/bin/env python3
from grub_editor_gui.__main__ import main
raise SystemExit(main())
EOF
chmod 755 "$STAGE/usr/bin/$PKG_NAME"

# Python package
cp -r "$ROOT/src/grub_editor_gui" "$STAGE/usr/lib/python3/dist-packages/"
# Remove caches if any
find "$STAGE/usr/lib/python3/dist-packages/grub_editor_gui" -type d -name '__pycache__' -exec rm -rf {} + 2>/dev/null || true
find "$STAGE/usr/lib/python3/dist-packages/grub_editor_gui" -type f -name '*.pyc' -delete 2>/dev/null || true

# Desktop file
install -m 644 "$ROOT/data/grub-editor-gui.desktop" "$STAGE/usr/share/applications/$PKG_NAME.desktop"

# Docs
install -m 644 "$ROOT/README.md" "$STAGE/usr/share/doc/$PKG_NAME/README.md"
install -m 644 "$ROOT/PLAN.md" "$STAGE/usr/share/doc/$PKG_NAME/PLAN.md"
install -m 644 "$ROOT/CHANGELOG.md" "$STAGE/usr/share/doc/$PKG_NAME/CHANGELOG.md"

cat > "$STAGE/usr/share/doc/$PKG_NAME/copyright" <<'EOF'
Format: https://www.debian.org/doc/packaging-manuals/copyright-format/1.0/
Upstream-Name: grub-editor-gui
Source: local

Files: *
Copyright: 2026 grub-editor-gui contributors
License: GPL-3.0-or-later
 This package is free software; you can redistribute it and/or modify
 it under the terms of the GNU General Public License as published by
 the Free Software Foundation; either version 3 of the License, or
 (at your option) any later version.
 .
 On Debian systems, the complete text of the GNU General
 Public License version 3 can be found in "/usr/share/common-licenses/GPL-3".
EOF

# Ensure permissions
find "$STAGE" -type d -exec chmod 755 {} +
find "$STAGE/usr/lib/python3/dist-packages" -type f -exec chmod 644 {} +
find "$STAGE/usr/share" -type f -exec chmod 644 {} +

# Build
dpkg-deb --build --root-owner-group "$STAGE" "$DIST/${PKG_NAME}_${VERSION}_${ARCH}.deb"

echo "Built: $DIST/${PKG_NAME}_${VERSION}_${ARCH}.deb"

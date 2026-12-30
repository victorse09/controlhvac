#!/usr/bin/env bash
# ==============================================================================
# Build Debian/Ubuntu (.deb) package for ControlHVAC
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

VERSION="${1:-$(python3 -c "import re; m=re.search(r'APP_VERSION\s*=\s*\"([^\"]+)\"', open('$PROJECT_DIR/src/app/config.py').read()); print(m.group(1))")}"
PKG_NAME="controlhvac"
ARCH="all"
OUT_DIR="$PROJECT_DIR/dist/packages"
BUILD_ROOT="$PROJECT_DIR/build/deb_pkg/${PKG_NAME}_${VERSION}_${ARCH}"

echo "[INFO] Construyendo paquete .deb para ControlHVAC v${VERSION}..."

rm -rf "$BUILD_ROOT"
mkdir -p "$OUT_DIR"
mkdir -p \
    "$BUILD_ROOT/DEBIAN" \
    "$BUILD_ROOT/opt/controlhvac" \
    "$BUILD_ROOT/usr/bin" \
    "$BUILD_ROOT/usr/share/applications" \
    "$BUILD_ROOT/usr/share/metainfo" \
    "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps" \
    "$BUILD_ROOT/usr/share/icons/hicolor/256x256/apps"

# Copy application source & assets (excluding __pycache__ and .pyc)
cp -a "$PROJECT_DIR/src" "$BUILD_ROOT/opt/controlhvac/src"
cp -a "$PROJECT_DIR/assets" "$BUILD_ROOT/opt/controlhvac/assets"
cp "$PROJECT_DIR/requirements.txt" "$BUILD_ROOT/opt/controlhvac/requirements.txt"
find "$BUILD_ROOT/opt/controlhvac" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
find "$BUILD_ROOT/opt/controlhvac" -type f -name "*.py[co]" -delete 2>/dev/null || true

# Install launcher script (/usr/bin/controlhvac)
cat > "$BUILD_ROOT/usr/bin/controlhvac" <<'LAUNCHER'
#!/usr/bin/env bash
set -euo pipefail

APP_DIR="/opt/controlhvac"
VENV_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/controlhvac/venv"
PYTHON_CMD="python3"

if ! command -v "$PYTHON_CMD" >/dev/null 2>&1; then
    echo "[ERROR] python3 no encontrado. Instale Python 3.10 o superior." >&2
    exit 1
fi

PY_VER="$("$PYTHON_CMD" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")"

# Create or auto-upgrade per-user venv if system Python changed
NEED_UPGRADE=0
if [ -d "$VENV_DIR/bin" ]; then
    if [ ! -x "$VENV_DIR/bin/python" ]; then
        NEED_UPGRADE=1
    else
        VENV_VER="$("$VENV_DIR/bin/python" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || true)"
        if [ "$VENV_VER" != "$PY_VER" ]; then
            NEED_UPGRADE=1
        fi
    fi
fi

if [ ! -f "$VENV_DIR/bin/activate" ]; then
    mkdir -p "$(dirname "$VENV_DIR")"
    "$PYTHON_CMD" -m venv "$VENV_DIR"
elif [ "$NEED_UPGRADE" -eq 1 ]; then
    rm -f "$VENV_DIR/bin/python" "$VENV_DIR/bin/python3" "$VENV_DIR/bin/python3."*
    "$PYTHON_CMD" -m venv --upgrade "$VENV_DIR"
    TARGET_SITE="$VENV_DIR/lib/python${PY_VER}/site-packages"
    if [ -d "$TARGET_SITE" ]; then
        for OLD_SITE in "$VENV_DIR"/lib/python3.*/site-packages; do
            if [ -d "$OLD_SITE" ] && [ "$OLD_SITE" != "$TARGET_SITE" ]; then
                cp -rn "$OLD_SITE"/* "$TARGET_SITE"/ 2>/dev/null || true
            fi
        done
    fi
fi

if ! "$VENV_DIR/bin/python" -c "import PySide6, PIL, openpyxl, fpdf" >/dev/null 2>&1; then
    INSTALL_CMD="\"$VENV_DIR/bin/python\" -m pip install --upgrade pip --quiet && \"$VENV_DIR/bin/python\" -m pip install -r \"$APP_DIR/requirements.txt\""
    if [ -n "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ] && command -v zenity >/dev/null 2>&1; then
        (
            echo "# Instalando dependencias de ControlHVAC (solo primera ejecución)..."
            "$VENV_DIR/bin/python" -m pip install --upgrade pip --quiet 2>/dev/null || true
            "$VENV_DIR/bin/python" -m pip install -r "$APP_DIR/requirements.txt" --quiet
            echo "100"
        ) | zenity --progress --title="ControlHVAC" --text="Preparando entorno de ControlHVAC por primera vez..." --pulsate --auto-close --no-cancel || true
    else
        echo "[INFO] Instalando dependencias de ControlHVAC en $VENV_DIR..."
        "$VENV_DIR/bin/python" -m pip install --upgrade pip --quiet 2>/dev/null || true
        "$VENV_DIR/bin/python" -m pip install -r "$APP_DIR/requirements.txt"
    fi
fi

export PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"
export QT_LOGGING_RULES="kf.iconthemes.debug=false;kf.iconthemes.warning=false"
cd "$APP_DIR"
exec "$VENV_DIR/bin/python" -m src.main "$@"
LAUNCHER
chmod 0755 "$BUILD_ROOT/usr/bin/controlhvac"

# Install desktop entry, metainfo & icons
cp "$PROJECT_DIR/packaging/controlhvac.desktop" "$BUILD_ROOT/usr/share/applications/controlhvac.desktop"
cp "$PROJECT_DIR/packaging/com.hvacsystems.ControlHVAC.metainfo.xml" "$BUILD_ROOT/usr/share/metainfo/com.hvacsystems.ControlHVAC.metainfo.xml"
cp "$PROJECT_DIR/assets/icons/app_icon.svg" "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps/controlhvac.svg"
cp "$PROJECT_DIR/assets/icons/app_icon.png" "$BUILD_ROOT/usr/share/icons/hicolor/256x256/apps/controlhvac.png"

INSTALLED_SIZE=$(du -sk "$BUILD_ROOT" | awk '{print $1}')

# Create DEBIAN/control
cat > "$BUILD_ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: ${ARCH}
Installed-Size: ${INSTALLED_SIZE}
Depends: python3 (>= 3.10)
Recommends: python3-venv, python3-pip, libxcb-cursor0, libgl1, libegl1, libxkbcommon-x11-0, zenity
Maintainer: Victor <victorse09@gmail.com>
Homepage: https://github.com/victorse09/controlhvac
Description: ControlHVAC - CMMS de Climatización y Gestión de Activos HVAC
 Sistema de Gestión de Mantenimiento Computarizado (CMMS) de escritorio para
 ingeniería, contratos de mantenimiento e instalaciones de climatización
 (HVAC / BMS / Electromecánica), con catálogo de 18 tipos de equipos, órdenes
 de trabajo, averías, pañol, repuestos, librería técnica y sincronización
 multi-equipo vía ownCloud (WebDAV).
EOF

# Post-install & post-remove scripts to refresh desktop/icon caches
cat > "$BUILD_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 0755 "$BUILD_ROOT/DEBIAN/postinst"

cat > "$BUILD_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
EOF
chmod 0755 "$BUILD_ROOT/DEBIAN/postrm"

# Fix permissions (dpkg-deb requires DEBIAN dir to be 0755)
find "$BUILD_ROOT" -type d -exec chmod 0755 {} +
find "$BUILD_ROOT/opt/controlhvac" -type f -exec chmod 0644 {} +
chmod 0644 "$BUILD_ROOT/DEBIAN/control"
chmod 0755 "$BUILD_ROOT/DEBIAN/postinst" "$BUILD_ROOT/DEBIAN/postrm"
chmod 0755 "$BUILD_ROOT/usr/bin/controlhvac"
chmod 0644 "$BUILD_ROOT/usr/share/applications/controlhvac.desktop"
chmod 0644 "$BUILD_ROOT/usr/share/metainfo/com.hvacsystems.ControlHVAC.metainfo.xml"
chmod 0644 "$BUILD_ROOT/usr/share/icons/hicolor/scalable/apps/controlhvac.svg"
chmod 0644 "$BUILD_ROOT/usr/share/icons/hicolor/256x256/apps/controlhvac.png"

OUT_DEB="$OUT_DIR/${PKG_NAME}_${VERSION}_${ARCH}.deb"
dpkg-deb --root-owner-group --build "$BUILD_ROOT" "$OUT_DEB"

echo "[OK] Paquete .deb generado en: $OUT_DEB"

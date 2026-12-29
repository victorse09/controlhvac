#!/usr/bin/env bash
# ==============================================================================
# Build Flatpak bundle (.flatpak) for ControlHVAC
# Requires: flatpak, flatpak-builder, and org.freedesktop.Platform/Sdk//24.08
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

VERSION="${1:-$(python3 -c "import re; m=re.search(r'APP_VERSION\s*=\s*\"([^\"]+)\"', open('$PROJECT_DIR/src/app/config.py').read()); print(m.group(1))")}"
ARCH="$(uname -m)"
APP_ID="com.hvacsystems.ControlHVAC"
OUT_DIR="$PROJECT_DIR/dist/packages"
BUILD_DIR="$PROJECT_DIR/build/flatpak-build"
REPO_DIR="$PROJECT_DIR/build/flatpak-repo"
MANIFEST="$PROJECT_DIR/packaging/flatpak/${APP_ID}.yml"

echo "[INFO] Construyendo paquete Flatpak para ControlHVAC v${VERSION} (${ARCH})..."

if ! command -v flatpak-builder >/dev/null 2>&1; then
    echo "[ERROR] flatpak-builder no está instalado. Instálelo con: sudo apt install flatpak flatpak-builder" >&2
    exit 1
fi

mkdir -p "$OUT_DIR"
rm -rf "$BUILD_DIR" "$REPO_DIR"

flatpak-builder \
    --force-clean \
    --user \
    --install-deps-from=flathub \
    --repo="$REPO_DIR" \
    "$BUILD_DIR" \
    "$MANIFEST"

OUT_BUNDLE="$OUT_DIR/ControlHVAC-v${VERSION}-${ARCH}.flatpak"
flatpak build-bundle \
    "$REPO_DIR" \
    "$OUT_BUNDLE" \
    "$APP_ID" \
    --runtime-repo=https://flathub.org/repo/flathub.flatpakrepo

echo "[OK] Paquete Flatpak generado en: $OUT_BUNDLE"

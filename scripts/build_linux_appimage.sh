#!/usr/bin/env bash
# Optional: needs an installed appimagetool executable (not required for source).
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "$(uname -s)" != Linux ]]; then
  echo "AppImage packages must be created on Linux" >&2; exit 1
fi
if ! command -v appimagetool >/dev/null; then
  echo "Install appimagetool first; see README packaging instructions." >&2; exit 1
fi
BUNDLE="$ROOT/dist/Discrat"
[[ -x "$BUNDLE/Discrat" ]] || { echo "Build the PyInstaller bundle first" >&2; exit 1; }
APP="$ROOT/build/Discrat.AppDir"
rm -rf "$APP"
mkdir -p "$APP/usr/bin" "$ROOT/release"
cp -a "$BUNDLE/." "$APP/usr/bin/"
cp "$ROOT/packaging/discrat.desktop" "$APP/discrat.desktop"
cp "$ROOT/discrat/assets/discrat.png" "$APP/discrat.png"
cat > "$APP/AppRun" <<'EOF'
#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
exec "$HERE/usr/bin/Discrat" "$@"
EOF
chmod +x "$APP/AppRun"
VERSION="$(sed -n 's/^__version__ = "\([0-9.]*\)"$/\1/p' "$ROOT/discrat/__init__.py")"
[[ -n "$VERSION" ]] || { echo "Cannot determine app version" >&2; exit 1; }
ARCH=x86_64 appimagetool "$APP" "$ROOT/release/Discrat-v${VERSION}-linux-x86_64.AppImage"
sha256sum "$ROOT/release/Discrat-v${VERSION}-linux-x86_64.AppImage" > "$ROOT/release/SHA256SUMS-AppImage.txt"

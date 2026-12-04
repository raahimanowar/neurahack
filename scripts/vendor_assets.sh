#!/usr/bin/env bash
# Download pinned offline assets into web/vendor/ and record their checksums.
# Run from anywhere: bash scripts/vendor_assets.sh
set -euo pipefail

cd "$(dirname "$0")/.."
VENDOR="web/vendor"
mkdir -p "$VENDOR/fonts"

fetch() {
  local url="$1" dest="$2"
  echo "fetching $dest"
  curl -fsSL --retry 3 --max-time 180 "$url" -o "$dest"
}

fetch "https://unpkg.com/alpinejs@3.14.9/dist/cdn.min.js" "$VENDOR/alpine.min.js"
fetch "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js" "$VENDOR/maplibre-gl.js"
fetch "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" "$VENDOR/maplibre-gl.css"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1/files/inter-latin-400-normal.woff2" "$VENDOR/fonts/inter-latin-400-normal.woff2"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1/files/inter-latin-500-normal.woff2" "$VENDOR/fonts/inter-latin-500-normal.woff2"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1/files/jetbrains-mono-latin-400-normal.woff2" "$VENDOR/fonts/jetbrains-mono-latin-400-normal.woff2"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1/files/jetbrains-mono-latin-500-normal.woff2" "$VENDOR/fonts/jetbrains-mono-latin-500-normal.woff2"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1/files/noto-sans-bengali-bengali-400-normal.woff2" "$VENDOR/fonts/noto-sans-bengali-bengali-400-normal.woff2"
fetch "https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1/files/noto-sans-bengali-bengali-500-normal.woff2" "$VENDOR/fonts/noto-sans-bengali-bengali-500-normal.woff2"

{
  echo "# Vendored assets"
  echo
  echo "Pinned files committed to git. Regenerate with \`bash scripts/vendor_assets.sh\`."
  echo "The app never requests a CDN at runtime."
  echo
  echo "| File | Version | Source | License | SHA-256 |"
  echo "|---|---|---|---|---|"
  row() {
    local file="$1" version="$2" source="$3" license="$4"
    local sum
    sum=$(sha256sum "$VENDOR/$file" | awk '{print $1}')
    echo "| \`$file\` | $version | $source | $license | $sum |"
  }
  row "alpine.min.js" "3.14.9" "https://unpkg.com/alpinejs@3.14.9/dist/cdn.min.js" "MIT"
  row "maplibre-gl.js" "4.7.1" "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js" "BSD-3-Clause"
  row "maplibre-gl.css" "4.7.1" "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" "BSD-3-Clause"
  row "fonts/inter-latin-400-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1" "OFL-1.1"
  row "fonts/inter-latin-500-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1" "OFL-1.1"
  row "fonts/jetbrains-mono-latin-400-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1" "OFL-1.1"
  row "fonts/jetbrains-mono-latin-500-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1" "OFL-1.1"
  row "fonts/noto-sans-bengali-bengali-400-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1" "OFL-1.1"
  row "fonts/noto-sans-bengali-bengali-500-normal.woff2" "5.1.1" "https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1" "OFL-1.1"
  # built locally from an OSM extract (scripts/build_basemap.py), not downloaded by this script
  if [ -f "$VENDOR/dhaka-basemap.geojson" ]; then
    row "dhaka-basemap.geojson" "OSM extract 2026-12-04" "Overpass API (overpass-api.de), bbox 23.69,90.33,23.89,90.47; built with \`python scripts/build_basemap.py raw.json\`" "ODbL 1.0 · © OpenStreetMap contributors"
    echo
    echo "The basemap is built locally, not downloaded as-is: query and build steps in \`BASEMAP.md\`."
  fi
} > "$VENDOR/SOURCES.md"

echo "wrote $VENDOR/SOURCES.md"

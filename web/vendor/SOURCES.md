# Vendored assets

Pinned files committed to git. Regenerate with `bash scripts/vendor_assets.sh`.
The app never requests a CDN at runtime.

| File | Version | Source | License | SHA-256 |
|---|---|---|---|---|
| `alpine.min.js` | 3.14.9 | https://unpkg.com/alpinejs@3.14.9/dist/cdn.min.js | MIT | 3ed1eed252488921df65e363d6715deb04d7f92aaedb9e52199fdf73cb1e0ad3 |
| `maplibre-gl.js` | 4.7.1 | https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js | BSD-3-Clause | be9633c4d870e26fb37f1cfe5c5a77181667114003ea16207ac7850d8da8add1 |
| `maplibre-gl.css` | 4.7.1 | https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css | BSD-3-Clause | 576b085fdd9487a65a19215328c1e086c07ce5bf6da09b666b3806d3d008dae9 |
| `fonts/inter-latin-400-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1 | OFL-1.1 | dd05e326cf8eac3b55acecf29c842ed73e6e6dd06491cf47f7e8800680ab3e33 |
| `fonts/inter-latin-500-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/inter@5.1.1 | OFL-1.1 | b0e7558f4710a1e255b93e3deefe3aebb19f3bb41c150f685a74d3b1a1c79e87 |
| `fonts/jetbrains-mono-latin-400-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1 | OFL-1.1 | 14425ba9c695763c1547f48a206b7aa60350a33ae23de09f0407877f3fcd89eb |
| `fonts/jetbrains-mono-latin-500-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/jetbrains-mono@5.1.1 | OFL-1.1 | cb182feeed4d798ff6961d3c79f7026279448fca0676438aaecb21f3fc39553a |
| `fonts/noto-sans-bengali-bengali-400-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1 | OFL-1.1 | 2ce384d15dc802173341b593e2d3a36fb54139944f5a93533f0132f5c84241a6 |
| `fonts/noto-sans-bengali-bengali-500-normal.woff2` | 5.1.1 | https://cdn.jsdelivr.net/npm/@fontsource/noto-sans-bengali@5.1.1 | OFL-1.1 | e6eadd62bfdf1a881c6d97fbe96ddc1bbd097fde646a716708e327a52534ab73 |
| `dhaka-basemap.geojson` | OSM extract 2026-12-04 | Overpass API (overpass-api.de), bbox 23.69,90.33,23.89,90.47; built with `python scripts/build_basemap.py raw.json` | ODbL 1.0 · © OpenStreetMap contributors | 95786d36062f261b29dc5d2df7b03f0b4d7140c2625893ffb35a8ca7dd593ea3 |

The basemap is built locally, not downloaded as-is: query and build steps in `BASEMAP.md`.

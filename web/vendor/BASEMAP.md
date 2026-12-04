# Basemap (`dhaka-basemap.geojson`)

`dhaka-basemap.geojson` is the map's only geography (no tiles). It was built once, by hand, from
this Overpass query, then simplified (Douglas–Peucker, ~7–11 m), rounded to 5 decimals, clipped
to the bbox, with ponds under ~0.3 ha dropped (700 KB, 3 498 features: water, waterway, major
and minor roads, rail). The app loads it from disk; nothing is fetched at runtime. The map shows
"map data © OpenStreetMap contributors".

```
[out:json][timeout:120];
(way["highway"~"^(motorway|trunk|primary|secondary|tertiary)$"](23.69,90.33,23.89,90.47);
 way["railway"="rail"](23.69,90.33,23.89,90.47);
 way["waterway"~"^(river|canal)$"](23.69,90.33,23.89,90.47);
 way["natural"="water"](23.69,90.33,23.89,90.47);
 relation["natural"="water"](23.69,90.33,23.89,90.47););
out geom;
```

Rebuild: run the query at https://overpass-api.de/api/interpreter, save the JSON, then
`python scripts/build_basemap.py raw.json` (writes `web/vendor/dhaka-basemap.geojson`), then
`bash scripts/vendor_assets.sh` to refresh the checksum in `SOURCES.md`.

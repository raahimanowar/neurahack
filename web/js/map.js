/* B-14: offline ward map (DESIGN.md §4 Map, ARCHITECTURE.md §14.4).
   MapLibre with no basemap tiles: a background layer plus DMA layers from /api/v1/map.
   Polygons are filled by rank band; degraded DMAs get a hatch pattern made at runtime
   with map.addImage; DMAs without polygons are HTML circle markers labelled "approx".
   Labels are HTML markers, so no glyph files are needed. For a sense of place without
   tiles it draws a vendored OpenStreetMap extract of the area (web/vendor/dhaka-basemap.geojson:
   water, rivers, main roads, rail; built once by scripts/build_basemap.py, loaded from disk,
   never from the network), a faint 0.01° grid (about 1.1 km) and a metric scale bar, names each
   DMA by its landmark, and shows the data pack's critical sites once zoomed in far enough
   to tell them apart (the `context` member of /api/v1/map). */
(function () {
  "use strict";

  var BAND_OPACITY = { high: 0.6, medium: 0.4, normal: 0.2, low: 0.2, none: 0 };

  function cssVar(name, fallback) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (v && v.trim()) || fallback;
  }

  function hatchImage(color) {
    var size = 8;
    var canvas = document.createElement("canvas");
    canvas.width = canvas.height = size;
    var ctx = canvas.getContext("2d");
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(0, size);
    ctx.lineTo(size, 0);
    ctx.moveTo(-size / 2, size / 2);
    ctx.lineTo(size / 2, -size / 2);
    ctx.moveTo(size / 2, size * 1.5);
    ctx.lineTo(size * 1.5, size / 2);
    ctx.stroke();
    return ctx.getImageData(0, 0, size, size);
  }

  function centroid(feature) {
    var p = feature.properties || {};
    if (Array.isArray(p.centroid) && p.centroid.length === 2) return p.centroid;
    var g = feature.geometry;
    if (!g) return null;
    if (g.type === "Point") return g.coordinates;
    var ring = g.type === "Polygon" ? g.coordinates[0] : g.coordinates[0][0];
    var x = 0, y = 0;
    ring.forEach(function (c) { x += c[0]; y += c[1]; });
    return [x / ring.length, y / ring.length];
  }

  var GRID_STEP = 0.01; // degrees, about 1.1 km at Dhaka's latitude
  var SITE_GLYPH = { clinic: "+", hospital: "H", school: "S", other: "•" };
  var SITES_MIN_ZOOM = 13.5; // sites are 130–250 m from the DMA centres: a few px below this
  var DETAIL_MIN_ZOOM = 12.3; // below this the "approx · place" sub-labels would collide
  var BASEMAP_URL = "vendor/dhaka-basemap.geojson"; // static, same origin: works offline

  /* Grid lines covering the bounds plus a margin, snapped to GRID_STEP. */
  function gridLines(b) {
    var pad = 0.05;
    var w = Math.floor((b.getWest() - pad) / GRID_STEP) * GRID_STEP, e = b.getEast() + pad;
    var s = Math.floor((b.getSouth() - pad) / GRID_STEP) * GRID_STEP, n = b.getNorth() + pad;
    var lines = [], x, y;
    for (x = w; x <= e; x += GRID_STEP) lines.push([[x, s], [x, n]]);
    for (y = s; y <= n; y += GRID_STEP) lines.push([[w, y], [e, y]]);
    return {
      type: "FeatureCollection",
      features: lines.map(function (c) { return { type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: c } }; })
    };
  }

  function mount(containerId, onSelect) {
    var el = document.getElementById(containerId);
    if (!el || !window.maplibregl) return null;
    var map;
    try {
      map = new maplibregl.Map({
        container: el,
        style: {
          version: 8,
          sources: {},
          layers: [{ id: "bg", type: "background", paint: { "background-color": cssVar("--bg", "#0F1113") } }]
        },
        center: [90.4, 23.78],
        zoom: 11,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false
      });
    } catch (error) {
      el.innerHTML = '<div class="empty">Map unavailable in this browser (WebGL). The queue and case card still work.</div>';
      return null;
    }

    var legend = document.getElementById("map-legend");
    var state = { ready: false, data: null, selected: null, markers: {}, context: {}, fitted: false, lastJson: "", moved: false, gridded: false };

    /* Panels resize with the window; keep the canvas and the default view in step. */
    if (window.ResizeObserver) {
      new ResizeObserver(function () {
        map.resize();
        if (!state.moved) api.fit();
      }).observe(el);
    }
    map.on("dragstart", function () { state.moved = true; });
    function siteVisibility() {
      var z = map.getZoom();
      el.classList.toggle("show-sites", z >= SITES_MIN_ZOOM);
      el.classList.toggle("compact", z < DETAIL_MIN_ZOOM);
    }
    map.on("zoom", siteVisibility);

    function setup() {
      if (state.ready || !map.isStyleLoaded()) return;
      map.addImage("hatch", hatchImage(cssVar("--stale", "#D9A23A")), { pixelRatio: 2 });
      map.addSource("basemap", { type: "geojson", data: BASEMAP_URL });
      var kind = function (k) { return ["==", ["get", "kind"], k]; };
      map.addLayer({ id: "base-water", type: "fill", source: "basemap", filter: kind("water"),
        paint: { "fill-color": cssVar("--border", "#262A2E"), "fill-opacity": 1 } });
      map.addLayer({ id: "base-waterway", type: "line", source: "basemap", filter: kind("waterway"),
        paint: { "line-color": cssVar("--border", "#262A2E"), "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1.5, 15, 5] } });
      map.addLayer({ id: "base-minor", type: "line", source: "basemap", filter: kind("minor"),
        paint: { "line-color": cssVar("--border", "#262A2E"), "line-width": ["interpolate", ["linear"], ["zoom"], 11, 0.6, 15, 2.5] } });
      map.addLayer({ id: "base-rail", type: "line", source: "basemap", filter: kind("rail"),
        paint: { "line-color": cssVar("--text-3", "#6B7178"), "line-width": 1, "line-opacity": 0.5, "line-dasharray": [3, 3] } });
      map.addLayer({ id: "base-major", type: "line", source: "basemap", filter: kind("major"),
        paint: { "line-color": cssVar("--border-strong", "#3A3F45"), "line-width": ["interpolate", ["linear"], ["zoom"], 11, 1.2, 15, 4.5] } });
      map.addSource("grid", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      map.addLayer({
        id: "grid", type: "line", source: "grid",
        paint: { "line-color": cssVar("--border", "#262A2E"), "line-width": 1, "line-opacity": 0.25 }
      });
      map.addControl(new maplibregl.ScaleControl({ unit: "metric", maxWidth: 110 }), "top-right");
      map.addSource("dmas", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      var polygons = ["==", ["geometry-type"], "Polygon"];
      map.addLayer({
        id: "dma-fill", type: "fill", source: "dmas", filter: polygons,
        paint: {
          "fill-color": cssVar("--loss", "#E5484D"),
          "fill-opacity": ["match", ["get", "rank_band"], "high", BAND_OPACITY.high, "medium", BAND_OPACITY.medium,
            "normal", BAND_OPACITY.normal, "low", BAND_OPACITY.low, 0]
        }
      });
      map.addLayer({
        id: "dma-hatch", type: "fill", source: "dmas",
        filter: ["all", polygons, ["==", ["get", "degraded"], true]],
        paint: { "fill-pattern": "hatch", "fill-opacity": 0.9 }
      });
      map.addLayer({
        id: "dma-line", type: "line", source: "dmas", filter: polygons,
        paint: { "line-color": cssVar("--border-strong", "#3A3F45"), "line-width": 1 }
      });
      map.addLayer({
        id: "dma-sel", type: "line", source: "dmas", filter: ["all", polygons, ["==", ["get", "dma_id"], ""]],
        paint: { "line-color": cssVar("--accent", "#2F6FE4"), "line-width": 2 }
      });
      map.on("click", "dma-fill", function (e) {
        var f = e.features && e.features[0];
        if (f) onSelect(f.properties.dma_id);
      });
      map.on("mouseenter", "dma-fill", function () { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", "dma-fill", function () { map.getCanvas().style.cursor = ""; });
      state.ready = true;
      api.refresh(state.selected);
    }
    /* "load" waits for the first rendered frame, which a background tab may never draw;
       the style is inline, so set up as soon as it is parsed. */
    map.on("style.load", setup);
    map.on("load", setup);
    setTimeout(function () { setup(); map.triggerRepaint(); }, 50);

    function placeNames() {
      var names = {};
      ((state.data && state.data.context && state.data.context.landmarks) || []).forEach(function (l) {
        if (!names[l.dma_id]) names[l.dma_id] = l.name;
      });
      return names;
    }

    function drawMarkers(features) {
      var seen = {};
      var places = placeNames();
      features.forEach(function (f) {
        var p = f.properties;
        var at = centroid(f);
        if (!at) return;
        seen[p.dma_id] = true;
        var m = state.markers[p.dma_id];
        if (!m) {
          /* MapLibre owns the wrapper's classes and transform; we style only the inner node. */
          var wrap = document.createElement("div");
          var node = document.createElement("button");
          node.type = "button";
          node.addEventListener("click", function (ev) { ev.stopPropagation(); onSelect(p.dma_id); });
          wrap.appendChild(node);
          m = state.markers[p.dma_id] = { node: node, marker: new maplibregl.Marker(p.approx ? { element: wrap } : { element: wrap, anchor: "bottom", offset: [0, -10] }).setLngLat(at).addTo(map) };
        }
        m.marker.setLngLat(at);
        var short = p.dma_id.replace(/^DMA-/, "");
        var rank = p.rank ? "#" + p.rank + " " : "";
        if (p.approx) {
          m.node.className = "map-approx mono" + (p.rank_band === "high" ? " ranked" : "") +
            (p.degraded ? " degraded" : "") + (state.selected === p.dma_id ? " sel" : "");
          m.node.innerHTML = "";
          var code = document.createElement("span");
          code.className = "code";
          code.textContent = short;
          m.node.appendChild(code);
          var small = document.createElement("small");
          small.textContent = rank + "approx" + (p.degraded ? " · stale" : "") + (places[p.dma_id] ? " · " + places[p.dma_id] : "");
          m.node.appendChild(small);
        } else {
          m.node.className = "map-label mono" + (state.selected === p.dma_id ? " sel" : "");
          m.node.textContent = rank + short + (p.degraded ? " · stale" : "");
          if (places[p.dma_id]) {
            var place = document.createElement("small");
            place.textContent = places[p.dma_id];
            m.node.appendChild(place);
          }
        }
        m.node.title = (p.name || p.dma_id) + (p.approx ? " · approximate location" : "") +
          (p.degraded ? " · degraded feed" : "") + (p.confidence_label ? " · confidence " + p.confidence_label : "");
      });
      Object.keys(state.markers).forEach(function (id) {
        if (!seen[id]) { state.markers[id].marker.remove(); delete state.markers[id]; }
      });
    }

    /* Critical sites: static reference points, drawn once and kept; shown from SITES_MIN_ZOOM. */
    function drawContext(context) {
      if (!context) return;
      (context.sites || []).forEach(function (s) {
        if (state.context["s:" + s.id]) return;
        var wrap = document.createElement("div");
        var node = document.createElement("span");
        node.className = "map-site mono";
        node.textContent = SITE_GLYPH[s.type] || SITE_GLYPH.other;
        node.title = s.name + " · " + s.type + " · " + s.dma_id.replace(/^DMA-/, "");
        wrap.appendChild(node);
        state.context["s:" + s.id] = new maplibregl.Marker({ element: wrap }).setLngLat([s.lon, s.lat]).addTo(map);
      });
    }

    function bounds() {
      var b = new maplibregl.LngLatBounds();
      state.data.features.forEach(function (f) {
        var g = f.geometry;
        if (!g) return;
        if (g.type === "Point") b.extend(g.coordinates);
        else (g.type === "Polygon" ? g.coordinates[0] : g.coordinates[0][0]).forEach(function (c) { b.extend(c); });
      });
      var ctx = state.data.context || {};
      (ctx.sites || []).concat(ctx.landmarks || []).forEach(function (p) { b.extend([p.lon, p.lat]); });
      return b;
    }

    var api = {
      refresh: async function (selected) {
        state.selected = selected || state.selected;
        if (!state.ready) return;
        try {
          var data = await API.get("/map");
          var json = JSON.stringify(data);
          if (json !== state.lastJson) {
            state.lastJson = json;
            state.data = data;
            map.getSource("dmas").setData(data);
          }
        } catch (error) { /* keep the last drawn map */ }
        if (!state.data) return;
        map.setFilter("dma-sel", ["all", ["==", ["geometry-type"], "Polygon"], ["==", ["get", "dma_id"], state.selected || ""]]);
        drawMarkers(state.data.features || []);
        drawContext(state.data.context);
        if (!state.gridded && state.data.features.length) {
          map.getSource("grid").setData(gridLines(bounds()));
          state.gridded = true;
        }
        if (!state.fitted) {
          if (legend) legend.open = el.clientWidth >= 480; // laid out by now; keep a narrow map visible
          api.fit();
          state.fitted = true;
        }
        siteVisibility();
      },
      fit: function () {
        if (!state.data || !state.data.features.length) return;
        map.fitBounds(bounds(), { padding: 70, duration: 0, maxZoom: 14 });
      },
      reset: function () { state.moved = false; api.fit(); },
      zoom: function (step) { state.moved = true; map.zoomTo(map.getZoom() + step, { duration: 150 }); }
    };
    return api;
  }

  window.NHMap = { mount: mount };
})();

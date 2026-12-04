/* B-14: offline ward map (DESIGN.md §4 Map, ARCHITECTURE.md §14.4).
   MapLibre with no basemap tiles: a background layer plus DMA layers from /api/v1/map.
   Polygons are filled by rank band; degraded DMAs get a hatch pattern made at runtime
   with map.addImage; DMAs without polygons are HTML circle markers labelled "approx".
   Labels are HTML markers, so no glyph files are needed. Cuttable per TASKS.md. */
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

    var state = { ready: false, data: null, selected: null, markers: {}, fitted: false, lastJson: "", moved: false };

    /* Panels resize with the window; keep the canvas and the default view in step. */
    if (window.ResizeObserver) {
      new ResizeObserver(function () {
        map.resize();
        if (!state.moved) api.fit();
      }).observe(el);
    }
    map.on("dragstart", function () { state.moved = true; });

    function setup() {
      if (state.ready || !map.isStyleLoaded()) return;
      map.addImage("hatch", hatchImage(cssVar("--stale", "#D9A23A")), { pixelRatio: 2 });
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

    function drawMarkers(features) {
      var seen = {};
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
          m.node.appendChild(document.createTextNode(short));
          var small = document.createElement("small");
          small.textContent = rank + "approx" + (p.degraded ? " · stale" : "");
          m.node.appendChild(small);
        } else {
          m.node.className = "map-label mono" + (state.selected === p.dma_id ? " sel" : "");
          m.node.textContent = rank + short + (p.degraded ? " · stale" : "");
        }
        m.node.title = (p.name || p.dma_id) + (p.approx ? " · approximate location" : "") +
          (p.degraded ? " · degraded feed" : "") + (p.confidence_label ? " · confidence " + p.confidence_label : "");
      });
      Object.keys(state.markers).forEach(function (id) {
        if (!seen[id]) { state.markers[id].marker.remove(); delete state.markers[id]; }
      });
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
        if (!state.fitted) { api.fit(); state.fitted = true; }
      },
      fit: function () {
        if (!state.data || !state.data.features.length) return;
        var b = new maplibregl.LngLatBounds();
        state.data.features.forEach(function (f) {
          var g = f.geometry;
          if (!g) return;
          if (g.type === "Point") b.extend(g.coordinates);
          else (g.type === "Polygon" ? g.coordinates[0] : g.coordinates[0][0]).forEach(function (c) { b.extend(c); });
        });
        map.fitBounds(b, { padding: 70, duration: 0, maxZoom: 14 });
      },
      reset: function () { state.moved = false; api.fit(); },
      zoom: function (step) { state.moved = true; map.zoomTo(map.getZoom() + step, { duration: 150 }); }
    };
    return api;
  }

  window.NHMap = { mount: mount };
})();

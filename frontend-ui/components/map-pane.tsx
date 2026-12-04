'use client';

import { useEffect, useMemo, useRef, useState } from 'react';
import maplibregl, { type Map as MLMap } from 'maplibre-gl';
import { ChevronDown, Layers3, LocateFixed, Minus, Plus, Settings2 } from 'lucide-react';
import 'maplibre-gl/dist/maplibre-gl.css';
import type { DMA, OpsFlags, QueueItem } from '@/types';
import { shortDma, sinceLabel } from '@/lib/format';

interface Props {
  dmas: DMA[];
  queue: QueueItem[];
  degradedIds: Set<string>;
  selectedDma: string | null;
  opsFlags: OpsFlags;
  onSelect: (dmaId: string) => void;
}

const CARTO_STYLE = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json';

/** Offline fallback: DESIGN.md surface only — no invented geometry. */
const LOCAL_STYLE = {
  version: 8,
  name: 'Local dark surface',
  sources: {},
  layers: [{ id: 'bg', type: 'background', paint: { 'background-color': '#0E0F11' } }],
};

interface Projected {
  width: number;
  height: number;
  polygons: Array<{ dma: DMA; points: string; label: { x: number; y: number } }>;
  approx: Array<{ dma: DMA; x: number; y: number }>;
  sites: Array<{ name: string; glyph: string; x: number; y: number }>;
}

function siteGlyph(type: string): string {
  if (type === 'hospital') return '✚';
  if (type === 'school') return '◆';
  if (type === 'clinic') return '●';
  return '·';
}

export default function MapPane({ dmas, queue, degradedIds, selectedDma, opsFlags, onSelect }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const fallbackApplied = useRef(false);
  const [basemapFailed, setBasemapFailed] = useState(false);
  const [showLegend, setShowLegend] = useState(true);
  const [projected, setProjected] = useState<Projected>({ width: 0, height: 0, polygons: [], approx: [], sites: [] });

  const rankByDma = useMemo(() => new Map(queue.map((q) => [q.dma_id, q.rank])), [queue]);
  const stateByDma = useMemo(() => new Map(queue.map((q) => [q.dma_id, q])), [queue]);
  // Viewport is derived from the dataset centroids — no hard-coded coordinates.
  const center = useMemo<[number, number]>(() => {
    if (!dmas.length) return [0, 0];
    return [
      dmas.reduce((s, d) => s + d.centroid_lon, 0) / dmas.length,
      dmas.reduce((s, d) => s + d.centroid_lat, 0) / dmas.length,
    ];
  }, [dmas]);

  useEffect(() => {
    if (!containerRef.current || mapRef.current) return;
    const map = new maplibregl.Map({
      container: containerRef.current,
      style: CARTO_STYLE,
      center,
      zoom: 10.8,
      minZoom: 8,
      maxZoom: 16,
      attributionControl: false,
      dragRotate: false,
      pitchWithRotate: false,
    });
    mapRef.current = map;

    const reproject = () => {
      const box = map.getContainer();
      const width = box.clientWidth;
      const height = box.clientHeight;
      const pt = (lon: number, lat: number) => map.project([lon, lat]);

      const polygons = dmas.filter((d) => d.geometry).map((dma) => {
        const ring = dma.geometry!.coordinates[0];
        const points = ring.map(([lon, lat]) => { const p = pt(lon, lat); return `${p.x.toFixed(1)},${p.y.toFixed(1)}`; }).join(' ');
        const p = pt(dma.centroid_lon, dma.centroid_lat);
        return { dma, points, label: { x: p.x, y: p.y } };
      });
      const approx = dmas.filter((d) => d.geometry_type === 'approx_centroid').map((dma) => {
        const p = pt(dma.centroid_lon, dma.centroid_lat);
        return { dma, x: p.x, y: p.y };
      });
      const sites = dmas.flatMap((d) => d.critical_sites).map((s) => {
        const p = pt(s.lon, s.lat);
        return { name: `${s.name} (${s.site_type}) · ${s.dma_id}`, glyph: siteGlyph(s.site_type), x: p.x, y: p.y };
      });
      setProjected({ width, height, polygons, approx, sites });
    };

    map.on('move', reproject);
    map.on('zoom', reproject);
    map.on('resize', reproject);
    map.on('load', reproject);
    map.on('styledata', reproject);
    map.on('error', (e) => {
      if (fallbackApplied.current) return;
      if (/style|fetch|network|Failed|load/i.test(String(e?.error?.message ?? ''))) {
        fallbackApplied.current = true;
        setBasemapFailed(true);
        map.setStyle(LOCAL_STYLE as never);
      }
    });

    const ro = new ResizeObserver(() => { map.resize(); reproject(); });
    ro.observe(map.getContainer());
    window.addEventListener('resize', () => { map.resize(); reproject(); });
    const timer = window.setTimeout(() => {
      if (!fallbackApplied.current && !map.isStyleLoaded()) {
        fallbackApplied.current = true;
        setBasemapFailed(true);
        map.setStyle(LOCAL_STYLE as never);
      }
    }, 5000);
    requestAnimationFrame(() => { map.resize(); reproject(); });

    return () => {
      window.clearTimeout(timer);
      ro.disconnect();
      map.remove();
      mapRef.current = null;
      fallbackApplied.current = false;
    };
    // Mount-only; overlay props are read again through the projection callback below.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [center]);

  // Re-project when the derived state changes selection / degradation.
  useEffect(() => {
    const map = mapRef.current;
    if (!map) return;
    const box = map.getContainer();
    const pt = (lon: number, lat: number) => map.project([lon, lat]);
    setProjected((old) => ({
      ...old,
      width: box.clientWidth,
      height: box.clientHeight,
      polygons: dmas.filter((d) => d.geometry).map((dma) => {
        const points = dma.geometry!.coordinates[0]
          .map(([lon, lat]) => { const p = pt(lon, lat); return `${p.x.toFixed(1)},${p.y.toFixed(1)}`; }).join(' ');
        const p = pt(dma.centroid_lon, dma.centroid_lat);
        return { dma, points, label: { x: p.x, y: p.y } };
      }),
    }));
  }, [dmas, degradedIds, selectedDma, rankByDma, basemapFailed, opsFlags.modelFallback]);

  const fillOpacity = (dmaId: string) => {
    const rank = rankByDma.get(dmaId) ?? 9;
    return rank === 1 ? 0.28 : rank === 2 ? 0.22 : rank === 3 ? 0.16 : 0.10;
  };

  return (
    <section className="relative min-w-0 flex-1 overflow-hidden rounded-lg border border-border bg-surface" aria-label="Dhaka DMA map">
      {basemapFailed ? <div className="map-fallback" aria-hidden /> : null}
      <div ref={containerRef} className="absolute inset-0" style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }} />

      {/* Data-driven overlays from ui_dataset.json, projected through MapLibre. */}
      <svg
        className="pointer-events-none absolute inset-0 z-[3]"
        width={projected.width}
        height={projected.height}
        aria-label="DMA boundaries and centroid overlays"
      >
        <defs>
          <pattern id="hatch-stale" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" fill="transparent" />
            <line x1="0" y1="0" x2="0" y2="8" stroke="var(--stale)" strokeWidth="2" />
          </pattern>
          <pattern id="hatch-loss" width="8" height="8" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="8" height="8" fill="transparent" />
            <line x1="0" y1="0" x2="0" y2="8" stroke="var(--loss)" strokeWidth="1.5" />
          </pattern>
        </defs>

        {projected.polygons.map(({ dma, points, label }) => {
          const degraded = degradedIds.has(dma.dma_id);
          const selected = dma.dma_id === selectedDma;
          const stroke = degraded ? 'var(--stale)' : 'var(--loss)';
          return (
            <g key={dma.dma_id} className="pointer-events-auto cursor-pointer" onClick={() => onSelect(dma.dma_id)}>
              <title>{`${dma.dma_id} · ${dma.name}${stateByDma.get(dma.dma_id) ? ` · rank ${rankByDma.get(dma.dma_id)}` : ''}${degraded ? ` · ${stateByDma.get(dma.dma_id)?.feed_status} since ${sinceLabel(stateByDma.get(dma.dma_id)?.stale_since)}` : ''}`}</title>
              <polygon points={points} fill={stroke} fillOpacity={fillOpacity(dma.dma_id)} stroke={stroke} strokeWidth={selected ? 2 : 1.2} />
              <polygon points={points} fill={`url(#${degraded ? 'hatch-stale' : 'hatch-loss'})`} fillOpacity={degraded ? 0.45 : 0.25} />
              <text x={label.x} y={label.y} textAnchor="middle" dominantBaseline="middle" className="fill-text-2 font-sans text-[13px]" style={{ letterSpacing: '0.04em' }}>
                {shortDma(dma.dma_id)}
              </text>
            </g>
          );
        })}

        {projected.approx.map(({ dma, x, y }) => {
          const selected = dma.dma_id === selectedDma;
          const q = stateByDma.get(dma.dma_id);
          return (
            <g key={dma.dma_id} className="pointer-events-auto cursor-pointer" onClick={() => onSelect(dma.dma_id)}>
              <title>{`${dma.dma_id} · ${dma.name}${q ? ` · rank ${q.rank}` : ''}`}</title>
              <circle cx={x} cy={y} r="24" fill="var(--surface-2)" fillOpacity="0.62" stroke={selected ? 'var(--accent)' : 'var(--border-strong)'} />
              <text x={x} y={y} textAnchor="middle" dominantBaseline="middle" className="fill-text-2 font-sans text-[10px]">approx</text>
              <text x={x} y={y + 34} textAnchor="middle" className="fill-text-3 font-sans text-[8px]">{shortDma(dma.dma_id)}</text>
            </g>
          );
        })}

        {projected.sites.map((s, i) => (
          <g key={`${s.name}-${i}`}>
            <title>{s.name}</title>
            <circle cx={s.x} cy={s.y} r="9" fill="var(--surface)" stroke="var(--border-strong)" />
            <text x={s.x} y={s.y} textAnchor="middle" dominantBaseline="middle" className="fill-text-2 text-[9px]">{s.glyph}</text>
          </g>
        ))}
      </svg>

      <div className="absolute left-2.5 top-2.5 z-[5] inline-flex h-6 items-center gap-1.5 rounded-md border border-border bg-surface-2 px-2 text-[11px] text-text-2">
        <Layers3 size={12} /> {basemapFailed ? 'Local dark surface' : 'Carto Dark Matter'} <ChevronDown size={11} />
      </div>

      {showLegend ? (
        <div className="absolute bottom-[34px] left-2.5 z-[5] flex flex-col gap-1 rounded-md border border-border bg-surface px-2.5 py-2 text-[10px] text-text-3">
          <span className="flex items-center gap-1.5"><i className="inline-block h-2.5 w-2.5 rounded-[2px] border border-loss bg-loss opacity-40" /> rank band fill</span>
          <span className="flex items-center gap-1.5"><i className="hatch inline-block h-2.5 w-2.5 rounded-[2px] border border-stale" /> degraded / stale</span>
          <span className="flex items-center gap-1.5"><i className="inline-block h-2.5 w-2.5 rounded-full border border-border-strong bg-surface-2" /> approx centroid</span>
        </div>
      ) : null}

      <div className="absolute bottom-11 right-2.5 z-[5] flex flex-col gap-[5px]">
        <button type="button" title="Toggle legend" aria-label="Toggle legend" onClick={() => setShowLegend((v) => !v)} className="grid h-7 w-7 place-items-center rounded-md border border-border bg-surface-2 text-text-2 hover:text-text"><Layers3 size={14} /></button>
        <button type="button" title="Map options" aria-label="Map options" onClick={() => setShowLegend((v) => !v)} className="grid h-7 w-7 place-items-center rounded-md border border-border bg-surface-2 text-text-2 hover:text-text"><Settings2 size={14} /></button>
        <button type="button" title="Reset bearing" aria-label="Reset bearing" onClick={() => mapRef.current?.resetNorth()} className="grid h-7 w-7 place-items-center rounded-md border border-border bg-surface-2 text-text-2 hover:text-text"><LocateFixed size={14} /></button>
        <button type="button" title="Zoom in" aria-label="Zoom in" onClick={() => mapRef.current?.zoomIn()} className="grid h-7 w-7 place-items-center rounded-md border border-border bg-surface-2 text-text-2 hover:text-text"><Plus size={14} /></button>
        <button type="button" title="Zoom out" aria-label="Zoom out" onClick={() => mapRef.current?.zoomOut()} className="grid h-7 w-7 place-items-center rounded-md border border-border bg-surface-2 text-text-2 hover:text-text"><Minus size={14} /></button>
      </div>

      {basemapFailed ? null : (
        <div className="absolute bottom-0 right-2 z-[5] rounded-t-[3px] bg-bg px-1.5 py-0.5 text-[9px] text-text-3">© OpenStreetMap contributors · © CARTO</div>
      )}
    </section>
  );
}

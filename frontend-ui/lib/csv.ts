import type { Rejection } from '@/types';

const ISO_TS = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$/;
const FLAGS = new Set(['ok', 'estimated', 'stale', 'interpolated', 'billing_batch']);

export function parseCsv(text: string): Record<string, string>[] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = '';
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') { cell += '"'; i++; }
      else if (ch === '"') quoted = false;
      else cell += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') { row.push(cell); cell = ''; }
    else if (ch === '\n') { row.push(cell.replace(/\r$/, '')); rows.push(row); row = []; cell = ''; }
    else cell += ch;
  }
  if (cell || row.length) { row.push(cell.replace(/\r$/, '')); rows.push(row); }
  if (!rows.length) return [];
  const headers = rows[0].map((h) => h.trim());
  return rows.slice(1).filter((r) => r.some((c) => c.trim() !== '')).map((r) =>
    Object.fromEntries(headers.map((h, i) => [h, (r[i] ?? '').trim()])),
  );
}

export function detectEntity(text: string, rows: Record<string, string>[]): string {
  const trimmed = text.trim();
  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      const j = JSON.parse(trimmed);
      const o = Array.isArray(j) ? j[0] : j;
      if (o && typeof o === 'object') {
        if ('sensors' in o || 'global_ingest_status' in o) return 'pressure_feed_status';
        if ('wo_id' in o) return 'work_order_update';
        if ('dma_id' in o && 'night_flow_kl_h' in o) return 'dma_metrics';
        if ('report_id' in o) return 'citizen_reports';
      }
    } catch { /* fall through to header detection */ }
  }
  const keys = new Set(rows[0] ? Object.keys(rows[0]) : []);
  if (keys.has('metered_consumption_kl') && keys.has('night_flow_kl_h')) return 'dma_metrics';
  if (keys.has('report_id')) return 'citizen_reports';
  if (keys.has('wo_id')) return 'work_orders';
  if (keys.has('site_id')) return 'critical_sites';
  if (keys.has('crew_id')) return 'crews';
  if (keys.has('event_id')) return 'pressure_events';
  if (keys.has('landmark_id')) return 'landmark_gazetteer';
  return 'unknown';
}

export interface ValidationResult {
  entity: string;
  accepted: number;
  rejections: Rejection[];
  warnings: string[];
}

/** Client-side mirror of scripts/build_ui_dataset.py's dma_metrics validation. */
export function validateMetrics(rows: Record<string, string>[], file: string, validIds: Set<string>): ValidationResult {
  const rejections: Rejection[] = [];
  const warnings: string[] = [];
  let accepted = 0;

  rows.forEach((row, i) => {
    const line = i + 2;
    const dmaId = (row.dma_id ?? '').trim();
    const ts = (row.ts ?? '').trim();
    const rawCons = (row.metered_consumption_kl ?? '').trim();
    const rawFlags = (row.data_quality_flags ?? '').trim();

    if (!dmaId) return void rejections.push({ file, row: line, field: 'dma_id', value: '', reason: 'required field missing' });
    if (!validIds.has(dmaId)) return void rejections.push({ file, row: line, field: 'dma_id', value: dmaId, reason: `unknown DMA "${dmaId}"` });
    if (!ISO_TS.test(ts)) return void rejections.push({ file, row: line, field: 'ts', value: ts, reason: `invalid timestamp "${ts}"` });

    const cons = Number(rawCons);
    if (!rawCons || Number.isNaN(cons)) return void rejections.push({ file, row: line, field: 'metered_consumption_kl', value: rawCons, reason: `non-numeric value "${rawCons}"` });
    if (cons < 0) return void rejections.push({ file, row: line, field: 'metered_consumption_kl', value: cons, reason: `below minimum 0 (${cons})` });

    const flags = rawFlags.split('|').map((f) => f.trim()).filter(Boolean);
    const bad = flags.find((f) => !FLAGS.has(f));
    if (!flags.length || bad) {
      return void rejections.push({ file, row: line, field: 'data_quality_flags', value: rawFlags, reason: `invalid flag "${bad ?? ''}" not in enum` });
    }
    if (flags.length > 1) warnings.push(`row ${line}: data_quality_flags "${rawFlags}" split into ${flags.length} flags`);
    accepted++;
  });

  return { entity: 'dma_metrics', accepted, rejections, warnings };
}

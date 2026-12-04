/** UTC-first formatting helpers. All source timestamps are UTC (Z). */

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function utcTime(iso: string | null | undefined): string {
  return iso ? iso.slice(11, 16) : '—';
}

export function utcDay(iso: string | null | undefined): string {
  if (!iso) return '—';
  const [, m, d] = iso.slice(0, 10).split('-');
  return `${d} ${MONTHS[Number(m) - 1]}`;
}

export function shortDma(dmaId: string): string {
  return dmaId.replace(/^DMA-/, '');
}

export function sinceLabel(iso: string | null | undefined): string {
  return iso ? iso.slice(11, 16) : 'unknown';
}

export function num(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

export function fillRatio(value: number): number {
  return Math.max(0, Math.min(1, value / 100));
}

export type ChipTone = 'loss' | 'review' | 'stale' | 'artifact' | 'resolved' | 'neutral';

/** Chip tone derived from state wording — never from a bare colour. */
export function chipTone(label: string): ChipTone {
  const l = label.toLowerCase();
  if (l.includes('closed')) return 'resolved';
  if (l.includes('billing') || l.includes('demand surge') || l.includes('artifact')) return 'artifact';
  if (l.includes('stale') || l.includes('offline') || l.includes('degraded') || l.includes('down')) return 'stale';
  if (l.includes('needs verification') || l.includes('review')) return 'review';
  if (l.includes('suspected loss')) return 'loss';
  return 'neutral';
}

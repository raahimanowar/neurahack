'use client';

import { AlertCircle } from 'lucide-react';
import type { Confidence, Dataset, OpsFlags, QueueItem, RoleId, StateData } from '@/types';
import { Badge } from '@/components/ui/badge';
import { chipTone, fillRatio, sinceLabel } from '@/lib/format';
import { cn } from '@/lib/utils';

interface Props {
  stateData: StateData;
  dataset: Dataset;
  selectedDma: string | null;
  pulseIds: Set<string>;
  opsFlags: OpsFlags;
  onSelect: (dmaId: string) => void;
}

const ROLE_KEYS: RoleId[] = ['temporal_anomaly', 'hydraulic_stress', 'report_intel', 'impact_ranker'];

function ConfidenceTag({ item }: { item: QueueItem }) {
  const level = item.degraded && item.confidence_level > 2 ? 2 : item.confidence_level;
  const word: Confidence = item.degraded && item.confidence === 'high' ? 'medium' : item.confidence;
  const tone = word === 'high' ? 'bg-resolved' : word === 'medium' ? 'bg-stale' : 'bg-review';
  return (
    <span className="inline-flex shrink-0 items-center gap-1" title={`confidence ${word}${item.degraded ? ' · capped (degraded feed)' : ''}`}>
      <span className={cn('text-[10px]', word === 'high' ? 'text-resolved' : word === 'medium' ? 'text-stale' : 'text-review')}>{word}</span>
      <span className="inline-flex gap-[2px]">
        {[1, 2, 3].map((n) => (
          <i key={n} className={cn('block h-[7px] w-[9px] rounded-[1px] border', n <= level ? tone : 'border-border-strong bg-transparent', n <= level && 'border-transparent')} />
        ))}
      </span>
    </span>
  );
}

function FactorBar({ item, dataset, opsFlags }: { item: QueueItem; dataset: Dataset; opsFlags: OpsFlags }) {
  return (
    <span className="inline-flex shrink-0 items-center gap-[2px]" title={ROLE_KEYS.map((r) => {
      const role = dataset.meta.roles.find((x) => x.id === r);
      const down = r === 'hydraulic_stress' && opsFlags.hydraulicDown;
      return `${role?.label ?? r}: ${down ? 'unavailable' : item.role_scores[r].toFixed(1)} · weight ${Math.round((role?.weight ?? 0) * 100)}%`;
    }).join(' · ')}>
      {ROLE_KEYS.map((r, i) => {
        const down = r === 'hydraulic_stress' && opsFlags.hydraulicDown;
        const color = ['bg-f-anomaly', 'bg-f-hydraulic', 'bg-f-reports', 'bg-f-impact'][i];
        return (
          <span key={r} className="h-1 w-[14px] overflow-hidden rounded-[1px] bg-border" style={{ opacity: down ? 0.25 : 1 }}>
            <i className={cn('block h-full', color)} style={{ width: `${fillRatio(item.role_scores[r]) * 100}%` }} />
          </span>
        );
      })}
    </span>
  );
}

export default function PriorityQueue({ stateData, dataset, selectedDma, pulseIds, opsFlags, onSelect }: Props) {
  const selected = stateData.ranked_queue.find((q) => q.dma_id === selectedDma);
  const artifacts = stateData.unranked_artifacts;

  return (
    <section className="flex w-[380px] shrink-0 flex-col overflow-hidden rounded-lg border border-border bg-surface" aria-label="Priority queue">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-border px-3.5 text-[14px] font-medium">
        <span>Priority Queue</span>
        <span className="text-[11px] font-normal text-text-3">{stateData.ranked_queue.length} ranked · {artifacts.length} unranked</span>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto" role="listbox" aria-label="Ranked investigation queue">
        {stateData.ranked_queue.map((item) => {
          const isSelected = item.dma_id === selectedDma;
          const degradedLabel = item.feed_status !== 'live'
            ? `${item.feed_status} since ${sinceLabel(item.stale_since)}`
            : null;
          return (
            <div
              key={item.dma_id}
              role="option"
              aria-selected={isSelected}
              tabIndex={0}
              onClick={() => onSelect(item.dma_id)}
              onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') onSelect(item.dma_id); }}
              className={cn(
                'relative grid h-16 cursor-pointer grid-cols-[26px_1fr] grid-rows-[18px_18px_20px] gap-x-1.5 border-b border-border px-2.5 py-[7px] transition-colors hover:bg-surface-2',
                isSelected && 'bg-surface-2',
                pulseIds.has(item.dma_id) && 'pulse',
              )}
            >
              {isSelected ? <span className="absolute inset-y-0 left-0 w-[2px] bg-accent" /> : null}
              <span className="col-start-1 row-span-3 row-start-1 pt-px font-mono text-[11px] text-text-3">
                {String(item.rank).padStart(2, '0')}
              </span>

              <div className="col-start-2 row-start-1 flex items-center justify-between gap-2">
                <span className="font-mono text-[12.5px] text-text">{item.dma_id}</span>
                <ConfidenceTag item={item} />
              </div>

              <div className="col-start-2 row-start-2 flex min-w-0 items-center gap-1 overflow-hidden">
                {item.chips.slice(0, 2).map((chip) => (
                  <Badge key={chip} tone={chipTone(chip)} className="px-[5px] text-[10.5px]">{chip}</Badge>
                ))}
                <FactorBar item={item} dataset={dataset} opsFlags={opsFlags} />
                {degradedLabel ? <Badge tone="stale" hatch className="max-w-[86px] truncate px-[5px] text-[10px]">{degradedLabel}</Badge> : null}
                {item.review_required || item.confidence === 'low' ? <AlertCircle size={11} className="shrink-0 text-review" aria-label="review required" /> : null}
              </div>

              <div className="col-start-2 row-start-3 flex items-center gap-2 self-center overflow-hidden">
                <span className="truncate text-[10.5px] text-text-3" title={item.evidence_summary}>{item.evidence_summary}</span>
                {item.rank_delta ? <span className="shrink-0 font-mono text-[10px] text-stale">{item.rank_delta > 0 ? '↓' : '↑'} {Math.abs(item.rank_delta)}</span> : null}
              </div>
            </div>
          );
        })}
      </div>

      <div className="max-h-[190px] shrink-0 overflow-y-auto border-t border-border p-3">
        <div className="mb-2 text-[13px] font-medium">Unranked · Alternatives Considered</div>
        {artifacts.length ? artifacts.map((a) => (
          <div key={a.dma_id} className="mb-1.5 rounded-md border border-border bg-artifact-bg px-2.5 py-2">
            <div className="text-[12px] text-text"><code className="font-mono text-artifact">{a.dma_id}</code> · {a.pattern_label}</div>
            <div className="mt-0.5 truncate text-[10.5px] text-text-3" title={a.reason}>{a.reason}</div>
          </div>
        )) : (
          <div className="text-[11px] text-text-3">No suppressed artifacts in this replay · Replay A to inspect one.</div>
        )}
        {selected ? (
          <ul className="mt-1.5">
            {selected.case_card.alternatives_considered.map((alt) => (
              <li key={alt} className="relative pl-3 text-[10.5px] leading-snug text-text-3 before:absolute before:left-1 before:text-text-3 before:content-['·']">{alt}</li>
            ))}
          </ul>
        ) : null}
      </div>
    </section>
  );
}

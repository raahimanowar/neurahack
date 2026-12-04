'use client';

import { useMemo, type ReactNode } from 'react';
import { AlertTriangle, GitCommitHorizontal, MoreVertical, ShieldCheck } from 'lucide-react';
import { Line, LineChart, ResponsiveContainer } from 'recharts';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';
import type { CaseWorkflow, Confidence, OpsFlags, QueueItem } from '@/types';
import { num, sinceLabel, utcDay, utcTime } from '@/lib/format';
import { cn } from '@/lib/utils';

interface Props {
  item: QueueItem | null;
  lang: 'en' | 'bn';
  workflow: CaseWorkflow | null;
  opsFlags: OpsFlags;
  onLang: (lang: 'en' | 'bn') => void;
  onAction: (action: 'assign' | 'acknowledge' | 'escalate' | 'close') => void;
}

const ACTIONS = [
  { id: 'assign', label: 'Assign', primary: true },
  { id: 'acknowledge', label: 'Acknowledge', primary: false },
  { id: 'escalate', label: 'Escalate', primary: false },
  { id: 'close', label: 'Close', primary: false },
] as const;

function effectiveConfidence(item: QueueItem, opsFlags: OpsFlags): { word: Confidence; level: number; capped: boolean } {
  let level = item.confidence_level;
  let word: Confidence = item.confidence;
  let capped = false;
  if (item.degraded && level > 2) { level = 2; word = 'medium'; capped = true; }
  if (opsFlags.hydraulicDown && level > 2) { level = 2; word = 'medium'; capped = true; }
  if (opsFlags.modelFallback && level > 1) { level = 1; word = 'low'; capped = true; }
  return { word, level, capped };
}

export default function CaseCard({ item, lang, workflow, opsFlags, onLang, onAction }: Props) {
  const spark = useMemo(() => {
    if (!item) return [];
    const baseline = item.metrics_snapshot.baseline_28d_night_flow_kl_h;
    return item.metrics_snapshot.series_28d.slice(-14).map((r) => ({
      day: r.ts.slice(5, 10),
      baseline: Number(baseline.toFixed(2)),
      observedOriginal: r.source === 'original' ? r.night_flow_kl_h : null,
      observedGenerated: r.source === 'generated' ? r.night_flow_kl_h : null,
    }));
  }, [item]);

  if (!item) {
    return (
      <section className="flex w-[400px] shrink-0 flex-col overflow-hidden rounded-lg border border-border bg-surface">
        <div className="flex h-11 items-center border-b border-border px-3.5 text-[14px] font-medium">Case Card</div>
        <div className="grid flex-1 place-items-center text-[12px] text-text-3">Select a queue item to inspect evidence.</div>
      </section>
    );
  }

  const card = item.case_card;
  const conf = effectiveConfidence(item, opsFlags);
  const status = workflow?.status ?? card.status;
  const owner = workflow?.owner ?? card.owner;
  const audit = workflow?.audit ?? item.audit_history;
  const disagreement = card.signal_disagreement ?? (
    item.degraded && item.reports_summary.raw_count > 0
      ? `Reports ↑ (${item.reports_summary.raw_count} raw → ${item.reports_summary.unique_clusters} clusters) · pressure feed ${item.feed_status} since ${sinceLabel(item.stale_since)} → verification first`
      : null
  );
  const terminal = status === 'closed';

  return (
    <section className="flex w-[400px] shrink-0 flex-col overflow-hidden rounded-lg border border-border bg-surface" aria-label="Case card">
      <div className="flex h-11 shrink-0 items-center justify-between border-b border-border px-3.5 text-[14px] font-medium">
        <span>Case Card</span>
        <Button variant="ghost" size="icon" aria-label="Case options" title="Case options"><MoreVertical size={16} /></Button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {(opsFlags.hydraulicDown || opsFlags.modelFallback || opsFlags.dbReadOnly) ? (
          <div className="hatch mx-3.5 mt-3 flex items-start gap-2 rounded-md border border-stale px-2.5 py-2 text-[11px] leading-relaxed text-stale">
            <AlertTriangle size={12} className="mt-0.5 shrink-0" />
            <span>
              {opsFlags.modelFallback
                ? 'Model service unavailable — rule-based fallback ranker active; review required.'
                : opsFlags.hydraulicDown
                  ? 'Hydraulic role unavailable — fused 3 of 4 roles; confidence capped.'
                  : 'DB read-only — showing last cached snapshot. Case changes are not persisted.'}
            </span>
          </div>
        ) : null}

        <div className="p-3.5">
          <div className="mb-2.5 flex items-center justify-between gap-2">
            <span className="font-mono text-[16px] text-text">{item.dma_id}</span>
            <Tabs value={lang} onValueChange={(v) => onLang(v as 'en' | 'bn')}>
              <TabsList>
                <TabsTrigger value="en">EN</TabsTrigger>
                <TabsTrigger value="bn">বাংলা</TabsTrigger>
              </TabsList>
            </Tabs>
          </div>

          <div className="mb-2.5 flex flex-wrap items-center gap-1.5">
            <span className="text-[11.5px] text-text-2">confidence</span>
            <span className={cn('text-[12px] font-medium', conf.word === 'high' ? 'text-resolved' : conf.word === 'medium' ? 'text-stale' : 'text-review')}>{conf.word}</span>
            <span className="inline-flex items-center gap-[3px]" aria-label={`confidence ${conf.word}`}>
              {[1, 2, 3].map((n) => (
                <i
                  key={n}
                  className={cn(
                    'block h-[9px] w-[14px] rounded-[2px] border',
                    n <= conf.level
                      ? conf.word === 'high' ? 'border-resolved bg-resolved' : conf.word === 'medium' ? 'border-stale bg-stale' : 'border-review bg-review'
                      : 'border-border-strong',
                  )}
                />
              ))}
            </span>
            <span className="inline-flex h-[18px] items-center rounded border border-border bg-surface-2 px-1.5 text-[10px] text-text-3">
              score <b className="ml-1 font-mono font-medium text-text">{num(item.score)}</b>
            </span>
            {item.review_required || conf.capped ? <Badge tone="review">review required</Badge> : null}
          </div>

          {lang === 'en' ? (
            <div className="border-t border-border">
              <Row k="Pattern" v={card.pattern_en} />
              <Row k="Evidence" v={<span className="flex flex-wrap gap-x-0.5">{card.evidence_en.map((e, i) => <code key={i} className="text-[11.5px] text-text">{i > 0 ? ' · ' : ''}{e}</code>)}</span>} />
              <Row k="Impact" v={card.impact_en} />
              <Row k="Next step" v={card.next_step_en} />
              <Row k="Owner" v={<code className="text-text">{owner ?? 'unassigned'}</code>} />
              <Row k="Status" v={<><code className="text-text">{status}</code>{item.work_order ? ` · ${item.work_order.wo_id}` : ''}</>} />
            </div>
          ) : (
            <div className="border-t border-border">
              <Row k="প্যাটার্ন" v={card.pattern_en} bn />
              <Row k="প্রমাণ" v={<span className="flex flex-wrap gap-x-0.5">{card.evidence_en.map((e, i) => <code key={i} className="text-[11.5px] text-text">{i > 0 ? ' · ' : ''}{e}</code>)}</span>} bn />
              <Row k="প্রভাব" v={card.impact_en} bn />
              <Row k="পরবর্তী পদক্ষেপ" v={card.next_step_en} bn />
              <Row k="মালিক" v={<code className="text-text">{owner ?? 'unassigned'}</code>} bn />
              <Row k="অবস্থা" v={<code className="text-text">{status}</code>} bn />
              <Row k="সতর্কতা" v={card.alert_bn} bn />
            </div>
          )}

          <div className="mt-2.5">
            <div className="mb-0.5 flex justify-between text-[10px] text-text-3">
              <span>Night flow vs 28d baseline · solid = original · dashed = generated</span>
              <span className="font-mono">{num(item.metrics_snapshot.latest.night_flow_kl_h)} kL/h · {num(item.metrics_snapshot.night_flow_pct_vs_baseline)}%</span>
            </div>
            <ResponsiveContainer width="100%" height={32}>
              <LineChart data={spark} margin={{ top: 3, right: 2, bottom: 0, left: 2 }}>
                <Line type="monotone" dataKey="baseline" stroke="var(--border-strong)" strokeWidth={1} dot={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="observedGenerated" stroke="var(--f-reports)" strokeWidth={1} strokeDasharray="3 2" dot={false} connectNulls={false} isAnimationActive={false} />
                <Line type="monotone" dataKey="observedOriginal" stroke="var(--f-anomaly)" strokeWidth={1.5} dot={false} connectNulls={false} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>

          {card.caveat_en ? (
            <div className="mt-2.5 flex items-start gap-2 rounded-md border border-stale bg-stale-bg px-2.5 py-2 text-[11.5px] leading-relaxed text-stale">
              <AlertTriangle size={13} className="mt-0.5 shrink-0" /><span>{card.caveat_en}</span>
            </div>
          ) : null}

          {disagreement ? (
            <div className="mt-2 rounded-l-[3px] border-l-2 border-review bg-review-bg px-2.5 py-2 text-[11.5px] leading-relaxed text-text-2">
              <b className="font-medium text-review">Signal disagreement · </b>{disagreement}
            </div>
          ) : null}

          <div className="mt-2 truncate rounded-md border border-border px-2.5 py-1.5 text-[10.5px] text-text-2" title={card.human_decision_required}>
            <b className="font-medium text-text">Human decision required: </b>{card.human_decision_required}
          </div>

          <div className="mt-2 rounded-md border border-border px-2.5 py-1.5">
            <span className="text-[10px] font-medium text-text-2">Alternatives considered · </span>
            <span className="text-[10px] text-text-3" title={card.alternatives_considered.join(' | ')}>{card.alternatives_considered.join(' · ')}</span>
          </div>

        </div>
      </div>

      {/* Human actions stay visible regardless of how long the evidence is. */}
      <div className="shrink-0 border-t border-border px-3.5 py-2">
        <div className="flex gap-1.5">
          {ACTIONS.map((a) => (
            <Button
              key={a.id}
              variant={a.primary ? 'default' : 'outline'}
              className="flex-1 px-1.5"
              disabled={terminal}
              onClick={() => onAction(a.id)}
              title={a.id === 'close' ? 'Only a human may close a case' : undefined}
            >
              {a.label}
            </Button>
          ))}
        </div>
        <p className="mt-1.5 text-[10.5px] italic text-text-3">{card.suggested_only_note}</p>
      </div>

      <div className="max-h-[150px] shrink-0 overflow-y-auto border-t border-border p-3.5">
        <div className="mb-2 flex items-center gap-1.5 text-[13px] font-medium"><GitCommitHorizontal size={14} /> Audit timeline</div>
        <ul className="relative ml-1.5 border-l border-border pl-3.5">
          {audit.map((a, i) => (
            <li key={`${a.ts}-${i}`} className="relative pb-2 last:pb-0">
              <span className={cn(
                'absolute -left-[18px] top-[6px] h-[7px] w-[7px] rounded-full border',
                a.to_status === 'closed' ? 'border-resolved bg-resolved' : 'border-border-strong bg-surface',
              )} />
              <div className="font-mono text-[10px] text-text-3">{utcDay(a.ts)} · {utcTime(a.ts)}Z</div>
              <div className="text-[11px] text-text-2">
                {a.from_status ? <><code className="text-text">{a.from_status}</code> → <code className="text-text">{a.to_status}</code></> : <code className="text-text">{a.to_status}</code>}
                {' · '}<code className="text-text">{a.actor}</code>
                {a.resolution_code ? ` · ${a.resolution_code}` : ''}
              </div>
              {a.note ? <div className="mt-0.5 text-[10px] text-text-3">{a.note}</div> : null}
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[10px] text-text-3"><ShieldCheck size={11} className="mr-1 inline align-[-1px]" />Every transition is recorded · actor, time, from → to.</p>
      </div>
    </section>
  );
}

function Row({ k, v, bn = false }: { k: string; v: ReactNode; bn?: boolean }) {
  return (
    <div className="grid grid-cols-[76px_1fr] gap-2 border-b border-border py-[5px] text-[11.5px] leading-relaxed">
      <span className="pt-px text-[11px] text-text-3">{k}</span>
      <span className={cn('text-text-2', bn && 'bn text-[13px] text-text')}>{v}</span>
    </div>
  );
}

'use client';

import { AlertTriangle } from 'lucide-react';
import type { Dataset, OpsFlags, Page, StateData } from '@/types';
import { cn } from '@/lib/utils';

interface Props {
  stateData: StateData;
  dataset: Dataset;
  page: Page;
  opsFlags: OpsFlags;
  onPage: (page: Page) => void;
}

const TABS: Array<{ id: Page; label: string }> = [
  { id: 'command', label: 'Command' },
  { id: 'ingest', label: 'Ingest' },
  { id: 'ops', label: 'Ops' },
];

export default function StatusStrip({ stateData, dataset, page, opsFlags, onPage }: Props) {
  const s = stateData.status_strip;
  const degraded = s.pressure_degraded_count > 0;
  const rolesDown = opsFlags.hydraulicDown ? 'hydraulic' : null;
  const crew = s.active_crew;

  return (
    <header className="flex h-9 shrink-0 items-center gap-2 border-b border-border bg-bg px-5" aria-label="System status strip">
      <span className="inline-flex h-[22px] items-center rounded-md border border-border bg-surface px-2 text-[11.5px] text-text-2">
        Metrics · <span className="font-medium text-resolved">{s.metrics_status}</span>
      </span>

      <span
        className={cn(
          'inline-flex h-[22px] items-center gap-1.5 rounded-md border px-2 text-[11.5px]',
          degraded ? 'hatch border-stale' : 'border-border bg-surface text-text-2',
        )}
        title={degraded ? `${s.pressure_degraded_count} DMAs with delayed or offline pressure telemetry` : 'Pressure telemetry fresh'}
      >
        {degraded ? <AlertTriangle size={11} /> : null}
        <span>Pressure · {degraded ? `degraded (${s.pressure_degraded_count})` : s.pressure_status}</span>
      </span>

      <span className="inline-flex h-[22px] items-center rounded-md border border-border bg-surface px-2 text-[11.5px] text-text-2">
        Reports · <span className="font-medium text-resolved">{s.reports_status}</span>
      </span>

      <span className={cn('inline-flex h-[22px] items-center gap-1.5 rounded-md border px-2 text-[11.5px]', rolesDown ? 'hatch border-stale' : 'border-border bg-surface text-text-2')}>
        Roles {s.roles_active}/{s.roles_total}
        {rolesDown ? <span className="text-stale">· {rolesDown} down</span> : null}
      </span>

      <span className="inline-flex h-[22px] items-center rounded-md border border-border bg-surface px-2 text-[11.5px] text-text-2" title={`Computed policy: ${dataset.meta.policy_version}`}>
        policy <b className="font-medium text-text">{dataset.meta.policy_version}</b>
      </span>

      <span className="inline-flex h-[22px] items-center gap-1.5 rounded-md border border-border bg-surface px-2 text-[11.5px] text-text-2">
        {crew.crew_id}
        <span className={crew.assigned_jobs >= crew.max_jobs_per_shift ? 'text-stale' : 'text-text-3'}>
          {crew.assigned_jobs}/{crew.max_jobs_per_shift}
        </span>
      </span>

      {opsFlags.modelFallback ? (
        <span className="hatch inline-flex h-[22px] items-center rounded-md border border-stale px-2 text-[11.5px] text-stale">fallback ranker</span>
      ) : null}

      <nav className="ml-auto flex h-full items-stretch gap-[22px]" aria-label="Main navigation">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            aria-current={page === t.id ? 'page' : undefined}
            onClick={() => onPage(t.id)}
            className={cn(
              'relative border-0 bg-transparent px-0.5 text-[13px] text-text-3 transition-colors hover:text-text-2',
              page === t.id && 'text-text',
            )}
          >
            {t.label}
            {page === t.id ? <span className="absolute inset-x-0 bottom-0 h-[2px] bg-accent" /> : null}
          </button>
        ))}
      </nav>
    </header>
  );
}

'use client';

import { Activity, Database, Server, Workflow } from 'lucide-react';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import type { Dataset, OpsFlags, StateData } from '@/types';
import { cn } from '@/lib/utils';

interface Props {
  dataset: Dataset;
  stateData: StateData;
  opsFlags: OpsFlags;
  onFlags: (flags: OpsFlags) => void;
}

export default function OpsPage({ dataset, stateData, opsFlags, onFlags }: Props) {
  const services = [
    { name: 'API', meta: 'GET /api/queue', down: false, icon: Server },
    { name: 'Ingest', meta: 'schema validation', down: false, icon: Workflow },
    ...dataset.meta.roles.map((r) => ({
      name: r.label,
      meta: `weight ${Math.round(r.weight * 100)}%`,
      down: opsFlags.hydraulicDown && r.id === 'hydraulic_stress',
      icon: Activity,
    })),
    { name: 'Store', meta: 'case + audit state', down: opsFlags.dbReadOnly, icon: Database },
  ];

  const toggles = [
    {
      key: 'hydraulicDown' as const,
      label: 'Disable hydraulic role',
      desc: 'Fuse remaining 3 roles · renormalize weights · re-rank queue · cap confidence',
      checked: opsFlags.hydraulicDown,
    },
    {
      key: 'modelFallback' as const,
      label: 'Disable model → fallback ranker',
      desc: 'Rule-based ranker · review_required on every row · confidence ≤ low',
      checked: opsFlags.modelFallback,
    },
    {
      key: 'dbReadOnly' as const,
      label: 'Simulate DB read-only',
      desc: 'Serve cached snapshot · case transitions recorded in UI only',
      checked: opsFlags.dbReadOnly,
    },
  ];

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-5">
      <h1 className="text-[16px] font-medium">Ops</h1>
      <p className="mb-4 text-[11.5px] text-text-3">Resilience and observability demo. Toggles immediately re-derive the Command view; no crew is dispatched and no billing or valve action is possible.</p>

      <div className="mb-4 grid grid-cols-4 gap-3">
        {services.map((s) => {
          const Icon = s.icon;
          return (
            <Card key={s.name} className={cn('flex items-center gap-2.5 px-3.5 py-3', s.down && 'border-stale')}>
              <span className={cn('h-2 w-2 shrink-0 rounded-full', s.down ? 'bg-stale' : 'bg-resolved')} />
              <Icon size={14} className="shrink-0 text-text-3" />
              <div className="min-w-0">
                <div className="truncate text-[12.5px] text-text">{s.name}</div>
                <div className="text-[10.5px] text-text-3">{s.down ? 'unavailable · fused around gap' : s.meta}</div>
              </div>
              <span className={cn('ml-auto shrink-0 text-[11px]', s.down ? 'text-stale' : 'text-resolved')}>{s.down ? 'down' : 'ok'}</span>
            </Card>
          );
        })}
      </div>

      <div className="mb-4 grid grid-cols-[1.2fr_.8fr] gap-3.5">
        <Card>
          <CardHeader><span>Failure simulation</span><span className="text-[10.5px] font-normal text-text-3">demo controls</span></CardHeader>
          <CardContent className="px-3.5 py-1">
            {toggles.map((t) => (
              <div key={t.key} className="flex items-center justify-between gap-3 border-b border-border py-2.5 last:border-0">
                <div>
                  <div className="text-[12.5px] text-text">{t.label}</div>
                  <div className="mt-0.5 text-[10.5px] text-text-3">{t.desc}</div>
                </div>
                <Switch
                  checked={t.checked}
                  onCheckedChange={(v) => onFlags({ ...opsFlags, [t.key]: v })}
                  aria-label={t.label}
                />
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><span>Latest load test</span><span className="text-[10.5px] font-normal text-text-3">placeholder · GET /api/queue</span></CardHeader>
          <CardContent>
            <div className="grid grid-cols-4 gap-2">
              {[
                ['p50', '—', 'ms'],
                ['p95', '—', 'ms'],
                ['p99', '—', 'ms'],
                ['errors', '—', '%'],
              ].map(([label, value, unit]) => (
                <div key={label} className="rounded-md border border-border bg-bg px-2.5 py-2">
                  <div className="text-[10.5px] text-text-3">{label}</div>
                  <div className="mt-1 font-mono text-[20px] text-text">{value}<span className="ml-0.5 text-[10.5px] text-text-3">{unit}</span></div>
                </div>
              ))}
            </div>
            <p className="mt-3 text-[11px] leading-relaxed text-text-2">
              Reference placeholder — replace with the measured k6/locust report (concurrency, duration, p50/p95/p99, error %) from the load-test artifact.
            </p>
            <p className="mt-1 text-[10.5px] text-text-3">Load-test report: pending artifact</p>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader><span>Current derived state</span><span className="text-[10.5px] font-normal text-text-3">{stateData.label}</span></CardHeader>
        <CardContent className="flex flex-wrap items-center gap-2 text-[11.5px] text-text-2">
          <span>roles <code className="text-text">{stateData.status_strip.roles_active}/{stateData.status_strip.roles_total}</code></span>
          <span>policy <code className="text-text">{dataset.meta.policy_version}</code></span>
          <span>ranked <code className="text-text">{stateData.ranked_queue.length}</code></span>
          <span>degraded <code className="text-text">{stateData.status_strip.pressure_degraded_count}</code></span>
          <span>review_required <code className="text-text">{stateData.ranked_queue.filter((q) => q.review_required).length}</code></span>
          <span>ground truth used as feature: <code className="text-resolved">no</code></span>
        </CardContent>
      </Card>
    </div>
  );
}

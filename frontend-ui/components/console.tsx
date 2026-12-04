'use client';

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import dynamic from 'next/dynamic';
import CaseCard from '@/components/case-card';
import IngestPage from '@/components/ingest-page';
import OpsPage from '@/components/ops-page';
import PriorityQueue from '@/components/priority-queue';
import StatusStrip from '@/components/status-strip';
import Toasts from '@/components/toasts';
import { deriveState } from '@/lib/fusion';
import { replayMessage } from '@/lib/scenario';
import type { CaseWorkflow, Dataset, OpsFlags, Page, StateId, ToastData } from '@/types';

const MapPane = dynamic(() => import('@/components/map-pane'), {
  ssr: false,
  loading: () => (
    <div className="grid min-w-0 flex-1 place-items-center rounded-lg border border-border bg-[#101317] text-[11px] text-text-3">
      Loading Dhaka map…
    </div>
  ),
});

interface Props {
  dataset: Dataset;
}

export default function Console({ dataset }: Props) {
  const [page, setPage] = useState<Page>('command');
  // B + C reproduces the reference view: per-DMA degraded pressure plus the
  // verification-first report cluster, with GUL-014 selected.
  const [stateId, setStateId] = useState<StateId>('scenario_b_c');
  const [selectedDma, setSelectedDma] = useState<string | null>('DMA-GUL-014');
  const [lang, setLang] = useState<'en' | 'bn'>('en');
  const [workflows, setWorkflows] = useState<Record<string, CaseWorkflow>>({});
  const [opsFlags, setOpsFlags] = useState<OpsFlags>({ hydraulicDown: false, modelFallback: false, dbReadOnly: false });
  const [toasts, setToasts] = useState<ToastData[]>([]);
  const [pulseIds, setPulseIds] = useState<Set<string>>(new Set());
  const toastSeq = useRef(0);

  // Deep links for verification / demos: ?lang=bn&page=ingest
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const requestedLang = params.get('lang');
    if (requestedLang === 'bn' || requestedLang === 'en') setLang(requestedLang);
    const requestedPage = params.get('page');
    if (requestedPage === 'ingest' || requestedPage === 'ops') setPage(requestedPage);
  }, []);

  const stateData = useMemo(
    () => deriveState(dataset.states[stateId], dataset, opsFlags, workflows),
    [dataset, stateId, opsFlags, workflows],
  );
  const selectedItem = stateData.ranked_queue.find((q) => q.dma_id === selectedDma) ?? null;
  const selectedWorkflow = selectedDma ? workflows[selectedDma] ?? null : null;
  const degradedIds = useMemo(() => new Set(stateData.degraded_dmas.map((d) => d.dma_id)), [stateData]);

  const pushToast = useCallback((message: string, action?: ToastData['action'], kind: ToastData['kind'] = 'info') => {
    const id = ++toastSeq.current;
    setToasts((old) => [...old, { id, message, action, kind }]);
    window.setTimeout(() => setToasts((old) => old.filter((t) => t.id !== id)), 4000);
  }, []);

  const applyReplay = useCallback((id: StateId) => {
    setStateId(id);
    const st = dataset.states[id];
    const focus = id === 'scenario_a' ? 'DMA-JTR-002'
      : id === 'scenario_b' ? 'DMA-DHN-003'
        : id === 'scenario_d' ? 'DMA-MDP-007'
          : 'DMA-GUL-014';
    setSelectedDma(focus);
    setPulseIds(new Set(st.ranked_queue.map((q) => q.dma_id)));
    window.setTimeout(() => setPulseIds(new Set()), 800);
    const derived = deriveState(st, dataset, opsFlags, workflows);
    pushToast(replayMessage(derived), { label: 'Open Command →', page: 'command' });
  }, [dataset, opsFlags, workflows, pushToast]);

  const setFlags = useCallback((flags: OpsFlags) => {
    setOpsFlags(flags);
    const changed = Object.entries(flags).find(([k, v]) => v !== opsFlags[k as keyof OpsFlags]);
    pushToast(changed ? `${changed[0]} toggled · Command view re-derived` : 'Ops flags updated');
  }, [opsFlags, pushToast]);

  const handleAction = useCallback((action: 'assign' | 'acknowledge' | 'escalate' | 'close') => {
    if (!selectedItem) return;
    const dmaId = selectedItem.dma_id;
    const next: Record<string, string> = {
      assign: 'assigned',
      acknowledge: 'acknowledged',
      escalate: 'escalated',
      close: 'closed',
    };
    const notes: Record<string, string> = {
      assign: 'Human assigned the case to the available night crew.',
      acknowledge: 'Coordinator acknowledged the recommendation.',
      escalate: 'Escalated for human review — no crew dispatched automatically.',
      close: 'Closed by coordinator. No billing or valve action taken by the system.',
    };
    setWorkflows((old) => {
      const current = old[dmaId] ?? {
        status: selectedItem.case_card.status,
        owner: selectedItem.case_card.owner,
        audit: [...selectedItem.audit_history],
      };
      const owner = action === 'assign' ? (selectedItem.recommended_crew_id ? 'crew_lead_night' : current.owner) : current.owner;
      return {
        ...old,
        [dmaId]: {
          status: next[action],
          owner,
          audit: [...current.audit, {
            ts: new Date().toISOString().replace(/\.\d{3}Z$/, 'Z'),
            actor: 'coordinator',
            from_status: current.status,
            to_status: next[action],
            note: notes[action],
          }],
        },
      };
    });
    pushToast(`${action[0].toUpperCase()}${action.slice(1)} · ${dmaId} · audit entry recorded${opsFlags.dbReadOnly ? ' (UI only)' : ''}`);
  }, [selectedItem, opsFlags.dbReadOnly, pushToast]);

  const handleSelect = useCallback((dmaId: string) => setSelectedDma(dmaId), []);

  return (
    <div className="flex h-full min-w-[1100px] flex-col bg-bg">
      <StatusStrip stateData={stateData} dataset={dataset} page={page} opsFlags={opsFlags} onPage={setPage} />

      {page === 'command' ? (
        <main className="flex min-h-0 flex-1 gap-2.5 p-[10px_20px_20px]">
          <PriorityQueue
            stateData={stateData}
            dataset={dataset}
            selectedDma={selectedDma}
            pulseIds={pulseIds}
            opsFlags={opsFlags}
            onSelect={handleSelect}
          />
          <MapPane
            dmas={dataset.dmas}
            queue={stateData.ranked_queue}
            degradedIds={degradedIds}
            selectedDma={selectedDma}
            opsFlags={opsFlags}
            onSelect={handleSelect}
          />
          <CaseCard
            item={selectedItem}
            lang={lang}
            workflow={selectedWorkflow}
            opsFlags={opsFlags}
            onLang={setLang}
            onAction={handleAction}
          />
        </main>
      ) : page === 'ingest' ? (
        <IngestPage dataset={dataset} activeScenario={stateId} onReplay={applyReplay} />
      ) : (
        <OpsPage dataset={dataset} stateData={stateData} opsFlags={opsFlags} onFlags={setFlags} />
      )}

      <Toasts
        toasts={toasts}
        onDismiss={(id) => setToasts((old) => old.filter((t) => t.id !== id))}
        onAction={(t) => { if (t.action) setPage(t.action.page); }}
      />
    </div>
  );
}

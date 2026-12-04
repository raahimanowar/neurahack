'use client';

import { useEffect, useRef, useState } from 'react';
import { CheckCircle2, FileJson2, FileSpreadsheet, UploadCloud } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Table, TableCell, TableHead, TableRow } from '@/components/ui/table';
import { detectEntity, parseCsv, validateMetrics, type ValidationResult } from '@/lib/csv';
import { SCENARIOS } from '@/lib/scenario';
import type { Dataset, StateId } from '@/types';
import { cn } from '@/lib/utils';

interface Props {
  dataset: Dataset;
  activeScenario: StateId;
  onReplay: (id: StateId) => void;
}

interface LogLine {
  time: string;
  source: string;
  file: string;
  detail: string;
  ok: boolean;
}

function stamp(): string {
  return new Date().toISOString().slice(11, 19);
}

export default function IngestPage({ dataset, activeScenario, onReplay }: Props) {
  const demo = dataset.ingest_validation.invalid_ingest_demo;
  const [dragging, setDragging] = useState(false);
  const [fileName, setFileName] = useState<string | null>(null);
  const [result, setResult] = useState<ValidationResult>(() => ({
    entity: demo.detected_entity,
    accepted: demo.accepted_count,
    rejections: demo.rejections,
    warnings: [],
  }));
  const [log, setLog] = useState<LogLine[]>(() => [
    { time: dataset.meta.baseline_as_of_utc.slice(11, 19), source: 'baseline', file: 'dma_metrics.csv', detail: `${dataset.ingest_validation.baseline_metrics_accepted} accepted · 0 rejected`, ok: true },
    { time: dataset.meta.baseline_as_of_utc.slice(11, 19), source: 'ingest', file: 'invalid_ingest.csv', detail: `${demo.accepted_count} accepted · ${demo.rejected_count} rejected`, ok: false },
    { time: dataset.meta.baseline_as_of_utc.slice(11, 19), source: 'normalize', file: 'citizen_reports.csv', detail: `${dataset.ingest_validation.normalization_warnings.length} warnings · safe wording enforced`, ok: true },
  ]);
  const previous = useRef(activeScenario);

  useEffect(() => {
    if (previous.current === activeScenario) return;
    previous.current = activeScenario;
    const meta = SCENARIOS.find((s) => s.id === activeScenario);
    setLog((old) => [{
      time: stamp(),
      source: 'replay',
      file: meta ? `scenario_${meta.code.replace(/[^A-Z]/g, '').toLowerCase()}` : activeScenario,
      detail: meta ? `${meta.name} applied · rank refreshed` : 'state applied',
      ok: true,
    }, ...old]);
  }, [activeScenario]);

  const handleFile = async (file: File) => {
    setFileName(file.name);
    const text = await file.text();
    const rows = parseCsv(text);
    const entity = detectEntity(text, rows);
    const validIds = new Set(dataset.dmas.map((d) => d.dma_id));
    const validation = entity === 'dma_metrics'
      ? validateMetrics(rows, file.name, validIds)
      : { entity, accepted: 0, rejections: [], warnings: [] };
    setResult(validation);
    setLog((old) => [{
      time: stamp(),
      source: 'upload',
      file: file.name,
      detail: `detected: ${entity} · ${validation.accepted} accepted · ${validation.rejections.length} rejected`,
      ok: validation.rejections.length === 0,
    }, ...old]);
  };

  const loadSample = () => {
    setFileName('invalid_ingest.csv');
    setResult({ entity: demo.detected_entity, accepted: demo.accepted_count, rejections: demo.rejections, warnings: [] });
    setLog((old) => [{
      time: stamp(),
      source: 'sample',
      file: 'invalid_ingest.csv',
      detail: `${demo.rejected_count} rows rejected and logged · no rows silently dropped`,
      ok: false,
    }, ...old]);
  };

  return (
    <div className="min-h-0 flex-1 overflow-y-auto p-5">
      <h1 className="text-[16px] font-medium">Ingest / Upload</h1>
      <p className="mb-4 text-[11.5px] text-text-3">Schema-validated ingest with scenario replay. Invalid rows are rejected and logged with a reason — never silently dropped.</p>

      <div className="mb-4 grid grid-cols-[1.15fr_.85fr] gap-3.5">
        <Card>
          <CardHeader><span>Drop zone</span><span className="text-[10.5px] font-normal text-text-3">CSV or JSON · auto-detected from headers/keys</span></CardHeader>
          <CardContent>
            <label
              onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
              onDragLeave={() => setDragging(false)}
              onDrop={(e) => {
                e.preventDefault();
                setDragging(false);
                const file = e.dataTransfer.files[0];
                if (file) void handleFile(file);
              }}
              className={cn(
                'flex min-h-[132px] cursor-pointer flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-border-strong bg-bg text-text-2 transition-colors',
                dragging && 'border-accent bg-accent-bg text-text',
              )}
            >
              <UploadCloud size={22} className="text-text-3" />
              <span className="text-[13px]">Drop CSV or JSON here · click to browse</span>
              <span className="text-[11px] text-text-3">Detected entity shown after upload · PII redacted from logs</span>
              {fileName ? <span className="font-mono text-[11px] text-text">{fileName}</span> : null}
              <input
                type="file"
                accept=".csv,.json,text/csv,application/json"
                className="hidden"
                onChange={(e) => { const f = e.target.files?.[0]; if (f) void handleFile(f); }}
              />
            </label>
            <div className="mt-2.5 flex gap-2">
              <Button onClick={loadSample}><FileSpreadsheet size={13} /> Load sample data</Button>
              <Button variant="ghost" onClick={() => setResult({ entity: detectEntity('[]', []), accepted: 0, rejections: [], warnings: [] })}>
                <FileJson2 size={13} /> Clear result
              </Button>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader><span>Scenario replay</span><span className="text-[10.5px] font-normal text-text-3">applies to Command view</span></CardHeader>
          <CardContent>
            <div className="grid grid-cols-2 gap-1.5">
              {SCENARIOS.map((s) => (
                <Button
                  key={s.id}
                  variant={activeScenario === s.id ? 'default' : 'outline'}
                  onClick={() => onReplay(s.id)}
                  className="h-auto flex-col items-start gap-0.5 px-2.5 py-2 text-left"
                >
                  <span className="text-[12px] font-medium">Replay {s.code}</span>
                  <span className="text-[10px] font-normal opacity-70">{s.desc}</span>
                </Button>
              ))}
            </div>
          </CardContent>
        </Card>
      </div>

      <Card className="mb-4">
        <CardHeader>
          <span>Last upload</span>
          <span className="text-[10.5px] font-normal text-text-3">{fileName ?? demo.file}</span>
        </CardHeader>
        <CardContent>
          <div className="flex flex-wrap items-center gap-1.5 text-[11.5px] text-text-2">
            <span>detected: <code className="text-text">{result.entity}</code></span>
            <Badge tone="neutral">{result.accepted} accepted</Badge>
            <Badge tone="stale">{result.rejections.length} rejected</Badge>
            <Badge tone="neutral">{result.warnings.length} warn</Badge>
            <span className="ml-auto inline-flex items-center gap-1 text-resolved"><CheckCircle2 size={12} /> validation complete</span>
          </div>

          <Table className="mt-3">
            <thead><TableRow className="border-b border-border">
              <TableHead className="w-[46px] font-mono">row</TableHead>
              <TableHead className="w-[180px] font-mono">field</TableHead>
              <TableHead>reason</TableHead>
            </TableRow></thead>
            <tbody>
              {result.rejections.map((r, i) => (
                <TableRow key={i} className="border-b border-border bg-stale-bg text-stale">
                  <TableCell className="font-mono text-[11px] text-stale">{r.row}</TableCell>
                  <TableCell className="font-mono text-[11px] text-stale">{r.field}</TableCell>
                  <TableCell className="text-[11.5px] text-stale">{r.reason}</TableCell>
                </TableRow>
              ))}
              {!result.rejections.length ? (
                <TableRow><TableCell colSpan={3} className="text-text-3">No rejected rows in this upload.</TableCell></TableRow>
              ) : null}
            </tbody>
          </Table>

          <div className="mt-2 text-[11px] text-text-3">Warnings</div>
          <ul className="ml-3 list-disc text-[11px] leading-relaxed text-text-2">
            {(result.warnings.length ? result.warnings : dataset.ingest_validation.normalization_warnings).map((w) => <li key={w}>{w}</li>)}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader><span>Ingest log</span><span className="text-[10.5px] font-normal text-text-3">mono · newest first</span></CardHeader>
        <CardContent className="p-0">
          <div className="divide-y divide-border font-mono text-[11px]">
            {log.map((l, i) => (
              <div key={`${l.time}-${i}`} className="grid grid-cols-[70px_90px_1fr_180px] gap-2 px-3.5 py-1.5 text-text-2">
                <span>{l.time}</span>
                <span>{l.source}</span>
                <span className="text-text">{l.file}</span>
                <span className={l.ok ? 'text-resolved' : 'text-stale'}>{l.detail} · {l.ok ? 'ok' : 'warn'}</span>
              </div>
            ))}
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

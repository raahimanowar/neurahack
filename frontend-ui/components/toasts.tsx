'use client';

import { Info, TriangleAlert, X } from 'lucide-react';
import type { ToastData } from '@/types';
import { Button } from '@/components/ui/button';

interface Props {
  toasts: ToastData[];
  onDismiss: (id: number) => void;
  onAction: (toast: ToastData) => void;
}

export default function Toasts({ toasts, onDismiss, onAction }: Props) {
  if (!toasts.length) return null;
  return (
    <div className="toast-in fixed bottom-5 right-5 z-50 flex max-w-[380px] flex-col gap-2" aria-live="polite">
      {toasts.map((t) => (
        <div key={t.id} role="status" className="toast-in flex items-start gap-2 rounded-lg border border-border-strong bg-surface-2 px-3 py-2.5 text-[12px] text-text shadow-[0_8px_28px_rgba(0,0,0,.45)]">
          {t.kind === 'warn' ? <TriangleAlert size={14} className="mt-0.5 shrink-0 text-stale" /> : <Info size={14} className="mt-0.5 shrink-0 text-accent" />}
          <div className="leading-relaxed">
            {t.message}
            {t.action ? (
              <Button variant="ghost" size="sm" className="mt-1 h-auto px-0 text-accent" onClick={() => onAction(t)}>{t.action.label}</Button>
            ) : null}
          </div>
          <Button variant="ghost" size="icon" className="ml-auto h-5 w-5" onClick={() => onDismiss(t.id)} aria-label="Dismiss notification"><X size={13} /></Button>
        </div>
      ))}
    </div>
  );
}

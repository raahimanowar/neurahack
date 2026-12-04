import * as React from 'react';
import { cn } from '@/lib/utils';
import type { ChipTone } from '@/lib/format';

const toneClasses: Record<ChipTone, string> = {
  loss: 'bg-loss-bg text-loss',
  stale: 'bg-stale-bg text-stale',
  review: 'bg-review-bg text-review',
  artifact: 'bg-artifact-bg text-artifact',
  resolved: 'bg-resolved-bg text-resolved',
  neutral: 'bg-surface-2 text-text-2',
};

export interface BadgeProps extends React.HTMLAttributes<HTMLSpanElement> {
  tone?: ChipTone;
  hatch?: boolean;
}

export function Badge({ tone = 'neutral', hatch = false, className, ...props }: BadgeProps) {
  return (
    <span
      className={cn(
        'inline-flex h-[17px] shrink-0 items-center rounded px-[7px] text-[11px] leading-none',
        hatch ? 'hatch border border-stale text-stale' : toneClasses[tone],
        className,
      )}
      {...props}
    />
  );
}

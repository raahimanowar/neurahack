import type { CaseWorkflow, Confidence, Dataset, OpsFlags, RoleId, StateData } from '@/types';

const ROLE_KEYS: RoleId[] = [
  'temporal_anomaly',
  'hydraulic_stress',
  'report_intel',
  'impact_ranker',
];

/**
 * Applies the Ops failure toggles + human case transitions to a dataset state.
 * All four roles are identifiable; disabling one renormalizes the remaining
 * weights so the rank visibly changes. A disabled model switches to a
 * rule-based fallback ranker with review_required and capped confidence.
 * `ground_truth_tag` is never read.
 */
export function deriveState(
  base: StateData,
  dataset: Dataset,
  flags: OpsFlags,
  workflows: Record<string, CaseWorkflow>,
): StateData {
  const roles = dataset.meta.roles;
  const activeRoles = flags.hydraulicDown
    ? roles.filter((r) => r.id !== 'hydraulic_stress')
    : roles;
  const weightSum = activeRoles.reduce((sum, r) => sum + r.weight, 0) || 1;

  const rerank = flags.hydraulicDown || flags.modelFallback;

  const items = base.ranked_queue.map((q) => {
    let score: number;
    if (flags.modelFallback) {
      // Rule-based fallback: equal-weight mean of the still-available roles.
      score = activeRoles.reduce((sum, r) => sum + q.role_scores[r.id], 0) / (activeRoles.length || 1);
    } else {
      score = activeRoles.reduce((sum, r) => sum + r.weight * q.role_scores[r.id], 0) / weightSum;
    }
    score = Math.round(score * 10) / 10;

    let level = q.confidence_level;
    let confidence: Confidence = q.confidence;
    if (q.degraded && level > 2) { level = 2; confidence = 'medium'; }
    if (flags.hydraulicDown && level > 2) { level = 2; confidence = 'medium'; }
    if (flags.modelFallback && level > 1) { level = 1; confidence = 'low'; }

    const chips = [...q.chips];
    if (flags.hydraulicDown && !chips.some((c) => c.toLowerCase().includes('hydraulic'))) {
      chips.push('hydraulic down');
    }

    const wf = workflows[q.dma_id];
    const case_card = wf
      ? { ...q.case_card, status: wf.status, owner: wf.owner }
      : q.case_card;
    const work_order = wf && q.work_order
      ? { ...q.work_order, status: wf.status, assignee_role: wf.owner }
      : q.work_order;

    return {
      ...q,
      score,
      confidence,
      confidence_level: level,
      review_required: q.review_required || flags.hydraulicDown || flags.modelFallback,
      chips,
      case_card,
      work_order,
      audit_history: wf ? wf.audit : q.audit_history,
      factor_breakdown: ROLE_KEYS.reduce(
        (acc, r) => ({
          ...acc,
          [r]: activeRoles.some((ar) => ar.id === r)
            ? Math.round((q.role_scores[r] / 100) * 100) / 100
            : 0,
        }),
        {} as Record<RoleId, number>,
      ),
    };
  });

  if (rerank) {
    items.sort((a, b) => b.score - a.score || a.dma_id.localeCompare(b.dma_id));
  }

  const ranked_queue = items.map((q, i) => {
    const baseRank = base.ranked_queue.find((o) => o.dma_id === q.dma_id)?.rank ?? i + 1;
    return {
      ...q,
      rank: i + 1,
      rank_delta: baseRank - (i + 1),
      within_night_crew_capacity: i + 1 <= base.status_strip.active_crew.max_jobs_per_shift,
    };
  });

  return {
    ...base,
    ranked_queue,
    status_strip: {
      ...base.status_strip,
      roles_active: flags.hydraulicDown
        ? Math.max(1, base.status_strip.roles_total - 1)
        : base.status_strip.roles_active,
      pressure_status:
        base.status_strip.pressure_degraded_count > 0 ? 'degraded' : base.status_strip.pressure_status,
    },
  };
}

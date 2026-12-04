import type { StateData, StateId } from '@/types';

export interface ScenarioMeta {
  id: StateId;
  code: string;
  name: string;
  desc: string;
}

export const SCENARIOS: ScenarioMeta[] = [
  { id: 'scenario_a', code: 'A', name: 'Billing spike', desc: 'JTR-002 artifact → unranked' },
  { id: 'scenario_b', code: 'B', name: 'Report flood', desc: 'DHN-003 → verification-first' },
  { id: 'scenario_c', code: 'C', name: 'Stale pressure', desc: 'Per-DMA degraded (2)' },
  { id: 'scenario_b_c', code: 'B + C', name: 'Combined', desc: 'Report flood + stale pressure' },
  { id: 'scenario_d', code: 'D', name: 'Combined stress', desc: 'MDP-007 multi-cause' },
  { id: 'scenario_e', code: 'E', name: 'Case closure', desc: 'WO-8831 closed · rank refreshed' },
];

export function replayMessage(state: StateData): string {
  switch (state.state_id) {
    case 'scenario_a': {
      const a = state.unranked_artifacts[0];
      return `Scenario A applied · ${a ? `${a.dma_id} billing artifact · not ranked` : 'artifact suppressed'} · meter audit suggested`;
    }
    case 'scenario_b': {
      const d = state.ranked_queue.find((q) => q.dma_id === 'DMA-DHN-003');
      return `Scenario B applied · ${d ? `${d.reports_summary.raw_count} reports → ${d.reports_summary.unique_clusters} clusters` : 'reports deduplicated'} · verification first · rank updated`;
    }
    case 'scenario_c':
      return `Scenario C applied · ${state.degraded_dmas.length} DMAs degraded · confidence capped · ranks frozen`;
    case 'scenario_b_c':
      return `Scenario B + C applied · ${state.degraded_dmas.length} DMAs degraded · report cluster verification-first`;
    case 'scenario_d': {
      const d = state.ranked_queue.find((q) => q.dma_id === 'DMA-MDP-007');
      return `Scenario D applied · ${d ? d.pattern_label : 'multi-cause'} · demand surge + suspected loss`;
    }
    case 'scenario_e': {
      const e = state.ranked_queue.find((q) => q.dma_id === 'DMA-GUL-014');
      return `Scenario E applied · WO-8831 closed · ${e ? `GUL-014 rank ${e.rank}` : 'rank'} refreshed · owner preserved`;
    }
    default:
      return `${state.label} loaded · rank refreshed`;
  }
}

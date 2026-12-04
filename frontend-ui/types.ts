export type StateId =
  | 'baseline'
  | 'scenario_a'
  | 'scenario_b'
  | 'scenario_c'
  | 'scenario_b_c'
  | 'scenario_d'
  | 'scenario_e';

export type Page = 'command' | 'ingest' | 'ops';
export type Confidence = 'high' | 'medium' | 'low';
export type RoleId = 'temporal_anomaly' | 'hydraulic_stress' | 'report_intel' | 'impact_ranker';

export interface RoleMeta {
  id: RoleId;
  label: string;
  weight: number;
}

export interface MetricRow {
  dma_id: string;
  ts: string;
  metered_consumption_kl: number;
  night_flow_kl_h: number;
  inflow_kl: number;
  apparent_loss_kl: number;
  data_quality_flags: string[];
  source: 'original' | 'generated';
}

export interface AuditEntry {
  ts: string;
  wo_id?: string;
  actor: string;
  from_status: string | null;
  to_status: string;
  resolution_code?: string | null;
  note?: string;
}

export interface WorkOrder {
  wo_id: string;
  dma_id: string;
  opened_at: string;
  type: string;
  status: string;
  priority_hint: string;
  sla_hours_remaining: number;
  assignee_role: string | null;
  closed_at: string | null;
  resolution_code: string | null;
  notes: string | null;
  age_days: number;
}

export interface CriticalSite {
  site_id: string;
  name: string;
  site_type: string;
  dma_id: string;
  lat: number;
  lon: number;
}

export interface DMA {
  dma_id: string;
  name: string;
  zone_code: string;
  centroid_lat: number;
  centroid_lon: number;
  population_est: number;
  pipe_km_est: number;
  parent_dma_id: string | null;
  geometry_type: 'polygon' | 'approx_centroid';
  geometry: { type: 'Polygon'; coordinates: number[][][] } | null;
  critical_sites: CriticalSite[];
}

export interface CaseCardData {
  pattern_en: string;
  evidence_en: string[];
  impact_en: string;
  next_step_en: string;
  caveat_en: string | null;
  signal_disagreement: string | null;
  alternatives_considered: string[];
  human_decision_required: string;
  alert_bn: string;
  owner: string | null;
  status: string;
  suggested_only_note: string;
}

export interface QueueItem {
  dma_id: string;
  dma_name: string;
  zone_code: string;
  score: number;
  rank: number;
  rank_delta: number;
  within_night_crew_capacity: boolean;
  pattern: string;
  pattern_label: string;
  chips: string[];
  confidence: Confidence;
  confidence_level: number;
  review_required: boolean;
  degraded: boolean;
  feed_status: string;
  stale_since: string | null;
  rank_frozen_at: string | null;
  latest_observation_ts: string;
  data_quality_flags: string[];
  role_scores: Record<RoleId, number>;
  factor_breakdown: Record<RoleId, number>;
  evidence_summary: string;
  case_card: CaseCardData;
  metrics_snapshot: {
    latest: MetricRow;
    baseline_28d_night_flow_kl_h: number;
    baseline_28d_apparent_loss_kl: number;
    night_flow_pct_vs_baseline: number;
    series_28d: MetricRow[];
  };
  work_order: WorkOrder | null;
  audit_history: AuditEntry[];
  reports_summary: { raw_count: number; unique_clusters: number; ambiguous_count: number };
  recommended_crew_id: string | null;
}

export interface UnrankedArtifact {
  dma_id: string;
  dma_name: string;
  pattern: string;
  pattern_label: string;
  status_chip: string;
  apparent_loss_kl: number;
  reason: string;
  recommended_action: string;
  latest_ts: string;
}

export interface StatusStripData {
  metrics_status: string;
  pressure_status: string;
  pressure_degraded_count: number;
  global_ingest_status: string;
  reports_status: string;
  roles_active: number;
  roles_total: number;
  policy_version: string;
  active_crew: { crew_id: string; assigned_jobs: number; max_jobs_per_shift: number };
}

export interface StateData {
  state_id: StateId;
  label: string;
  description: string;
  as_of_utc: string;
  status_strip: StatusStripData;
  ranked_queue: QueueItem[];
  unranked_artifacts: UnrankedArtifact[];
  degraded_dmas: Array<{
    dma_id: string;
    sensor_id: string;
    feed_status: string;
    last_live_at: string;
    flags_applied_at: string;
  }>;
}

export interface Rejection {
  file: string;
  row: number;
  field: string;
  value: string | number;
  reason: string;
}

export interface IngestValidation {
  baseline_metrics_accepted: number;
  baseline_metrics_rejected: number;
  invalid_ingest_demo: {
    file: string;
    detected_entity: string;
    accepted_count: number;
    rejected_count: number;
    rejections: Rejection[];
  };
  normalization_warnings: string[];
}

export interface Dataset {
  meta: {
    project: string;
    policy_version: string;
    baseline_as_of_utc: string;
    roles: RoleMeta[];
    ground_truth_excluded: boolean;
    safe_wording_enforced: boolean;
    data_note: { baseline_window: string; augmentation_method: string; limitations: string };
  };
  dmas: DMA[];
  crews: Array<{
    crew_id: string;
    crew_name: string;
    assignee_role: string | null;
    status: string;
    max_jobs_per_shift: number;
  }>;
  critical_sites: CriticalSite[];
  landmark_gazetteer: unknown[];
  ingest_validation: IngestValidation;
  states: Record<StateId, StateData>;
}

export interface CaseWorkflow {
  status: string;
  owner: string | null;
  audit: AuditEntry[];
}

export interface OpsFlags {
  hydraulicDown: boolean;
  modelFallback: boolean;
  dbReadOnly: boolean;
}

export interface ToastData {
  id: number;
  message: string;
  kind?: 'info' | 'warn';
  action?: { label: string; page: Page };
}

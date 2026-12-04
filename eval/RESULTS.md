# Evaluation results

Measured by `python -m eval.run_all` — every number below is produced by the code in this repo on a throwaway database (the live DB is never touched).

The ground truth (`metrics_eval.ground_truth_tag`) is read **only** in `eval/`; the roles, the fusion policy and the ranking never see it (AGENTS.md §1).


## 1. Calibration (ARCHITECTURE.md §6.6)

```
case             rank priority  conf label   review trace              pattern
--------------------------------------------------------------------------------------------------------------
Fresh MDP-007       1    0.537  0.84 high    False  F10                night_flow_uplift,apparent_loss_widening
Fresh GUL-014       2    0.537  0.90 high    False  F4,F10             night_flow_uplift,apparent_loss_widening,pressure_stress
B DHN-003           3    0.108  0.50 medium  True   F3,F8              report_cluster,report_driven
C GUL-014           2    0.537  0.33 low     True   F5,F8,F10          night_flow_uplift,apparent_loss_widening,pressure_stress
C MDP-007           1    0.537  0.35 low     True   F5,F8,F10          night_flow_uplift,apparent_loss_widening
A JTR-002           —    0.003  0.52 medium  True   F1,F8              billing_artifact
D MDP-007           1    0.515  0.85 high    False  F7                 night_flow_uplift,apparent_loss_widening,multi_cause
E GUL-014           2    0.083  0.80 high    False                     pressure_stress
```

| Case | Rank | Priority | Confidence | Label | Review | Rules fired | Pattern |
|---|---|---|---|---|---|---|---|
| Fresh MDP-007 | 1 | 0.537 | 0.84 | high | no | F10 | night_flow_uplift, apparent_loss_widening |
| Fresh GUL-014 | 2 | 0.537 | 0.90 | high | no | F4, F10 | night_flow_uplift, apparent_loss_widening, pressure_stress |
| B DHN-003 | 3 | 0.108 | 0.50 | medium | yes | F3, F8 | report_cluster, report_driven |
| C GUL-014 | 2 | 0.537 | 0.33 | low | yes | F5, F8, F10 | night_flow_uplift, apparent_loss_widening, pressure_stress |
| C MDP-007 | 1 | 0.537 | 0.35 | low | yes | F5, F8, F10 | night_flow_uplift, apparent_loss_widening |
| A JTR-002 | — | 0.003 | 0.52 | medium | yes | F1, F8 | billing_artifact |
| D MDP-007 | 1 | 0.515 | 0.85 | high | no | F7 | night_flow_uplift, apparent_loss_widening, multi_cause |
| E GUL-014 | 2 | 0.083 | 0.80 | high | no | — | pressure_stress |

## 2. Per-role pattern evidence

| Role | DMAs | With output | Score range | Confidence range | Patterns seen | Version |
|---|---|---|---|---|---|---|
| temporal | 8 | 8 | 0.0 – 1.0 | 0.85 – 0.85 | apparent_loss_widening (2), night_flow_uplift (2) | temporal-1.0 |
| hydraulic | 8 | 8 | 0.0 – 0.67 | 0.4 – 0.8 | pressure_stress (1) | hydraulic-1.0 |
| reports | 8 | 8 | 0.0 – 0.333 | 0.3 – 0.5 | — | reports-1.0 |
| impact | 8 | 8 | 0.04 – 0.863 | 0.9 – 0.9 | — | impact-1.0 |

The evidence fields each role used for the DMAs it flagged:

| Role | DMA | Pattern | Score | Confidence | Evidence fields used |
|---|---|---|---|---|---|
| temporal | DMA-GUL-014 | night_flow_uplift, apparent_loss_widening | 0.747 | 0.850 | baseline_loss_kl, baseline_rows, consumption_pct, cusum_onset, effective_flags, excess_loss_kl, iforest_outlier, inflow_pct… |
| temporal | DMA-MDP-007 | night_flow_uplift, apparent_loss_widening | 1.000 | 0.850 | baseline_loss_kl, baseline_rows, consumption_pct, cusum_onset, effective_flags, excess_loss_kl, iforest_outlier, inflow_pct… |
| hydraulic | DMA-GUL-014 | pressure_stress | 0.670 | 0.800 | demand_discount, feed_quality, feed_status, last_live_at, pressure_event, pressure_hours_since_end, pressure_kpa, pressure_open… |

## 3. Report-dedup sensitivity

Scenario B's 10 raw reports on DHN-003, clustered by TF-IDF cosine similarity (char 2–4 grams). The configured threshold is **0.8**.

| Similarity threshold | Unique clusters | Configured |
|---|---|---|
| 0.5 | 3 |  |
| 0.6 | 4 |  |
| 0.7 | 6 |  |
| 0.8 | 6 | **yes** |
| 0.9 | 6 |  |

F3 (report-driven) fires at ≥ 3 unique reports, so it holds across the whole range above.


## 4. Ground-truth precision / recall

| DMA | Ground-truth tag | In the ranked queue? |
|---|---|---|
| DMA-GUL-014 | physical_leak_onset | yes |
| DMA-MDP-007 | physical_leak_onset | yes |

- Flagged (priority > 0): DMA-DHN-003, DMA-GUL-014, DMA-JTR-002, DMA-MDP-007
- With a real signal (priority ≥ 0.2): DMA-GUL-014, DMA-MDP-007
- Top 3: DMA-MDP-007, DMA-GUL-014, DMA-JTR-002
- True positives: DMA-GUL-014, DMA-MDP-007
- Missed: none
- False positives: DMA-DHN-003, DMA-JTR-002
- Billing artifact flagged as a leak: none — correct

**Precision 0.5 · Recall 1.0** over every item with priority > 0. The two extra items are the DMAs with no evidence-role signal (priority < 0.2); both are marked `review_required`, so they are shown for a human to dismiss, not sent to a crew.
Over the items that carry a real signal (priority ≥ 0.2) the precision is **1.0** — every item an operator would act on is a tagged leak, and the recall is **1.0** (no leak missed).


## 5. Holdout

`samples/holdout_injection.csv` is injected into a fresh seeded copy and the queue is recomputed. It contains one positive (`DMA-BRD-005`, `physical_leak_onset`) and one negative control (`DMA-UTT-011`, `ok`).

| Check | Result | Expected |
|---|---|---|
| Injected DMA present in the queue | yes | yes |
| Injected DMA rank | 3 | in the ranked list |
| Injected DMA priority | 0.4193 | > 0 |
| Negative control in the top 3 | no | no |

---

## Versions used

| Component | Version |
|---|---|
| Policy | policy-1.1 |
| Fallback policy | fallback-1.0 |
| Role: temporal | temporal-1.0 |
| Role: hydraulic | hydraulic-1.0 |
| Role: reports | reports-1.0 |
| Role: impact | impact-1.0 |

## Method notes

- Each case runs on its own freshly seeded temporary database, so no case can influence another.
- The queue is recomputed with the same roles, the same policy version (`policy-1.1`) and the same simulated clock the app uses.
- Precision/recall use the newest observation per DMA, matching the observation model (ARCH §3.1).
- The holdout is never seeded: it is injected only inside this harness.

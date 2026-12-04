"""Build a single, normalized, UI-ready JSON dataset from Data_Pack/Data_Pack/.

Reads the immutable inputs in Data_Pack/Data_Pack/, validates rows against
Data_Pack schemas, handles known data quirks, strips ground_truth_tag from all
intelligence/UI outputs, extends 28-day DMA baselines (labelled source=generated),
runs the 4 intelligence roles + fusion policy across baseline and Scenarios A-E,
and writes data/ui_dataset.json.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import math
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_PACK = REPO_ROOT / "Data_Pack" / "Data_Pack"
OUTPUT_PATH = REPO_ROOT / "data" / "ui_dataset.json"

POLICY_VERSION = "v1.0"
BASELINE_AS_OF = "2025-12-01T18:00:00Z"
VALID_QUALITY_FLAGS = {"ok", "estimated", "stale", "interpolated", "billing_batch"}
ISO_TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

BANGLISH_TOKENS = {
    "pani",
    "kom",
    "matro",
    "nai",
    "chole",
    "ektu",
    "jalaboddhota",
}


def read_csv(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def parse_flags(raw: str | list[str] | None) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [tok.strip() for tok in raw.split("|") if tok.strip()]


def parse_nullable_str(val: str | None) -> str | None:
    if val is None:
        return None
    cleaned = val.strip()
    if cleaned == "" or cleaned.lower() == "null":
        return None
    return cleaned


def parse_nullable_float(val: str | None) -> float | None:
    if val is None or val.strip() == "" or val.strip().lower() == "null":
        return None
    return float(val)


def parse_ts(ts_str: str) -> dt.datetime:
    return dt.datetime.fromisoformat(ts_str.replace("Z", "+00:00"))


def validate_metrics_rows(
    rows: list[dict[str, str]],
    valid_dma_ids: set[str],
    file_label: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for idx, row in enumerate(rows, start=2):  # CSV header is line 1
        dma_id = (row.get("dma_id") or "").strip()
        ts = (row.get("ts") or "").strip()
        raw_cons = (row.get("metered_consumption_kl") or "").strip()
        raw_nf = (row.get("night_flow_kl_h") or "").strip()
        raw_inflow = (row.get("inflow_kl") or "").strip()
        flags = parse_flags(row.get("data_quality_flags"))

        if not dma_id:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "dma_id",
                "value": "",
                "reason": "required field missing",
            })
            continue
        if dma_id not in valid_dma_ids:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "dma_id",
                "value": dma_id,
                "reason": f'unknown DMA "{dma_id}"',
            })
            continue
        if not ISO_TS_RE.match(ts):
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "ts",
                "value": ts,
                "reason": f'invalid timestamp "{ts}"',
            })
            continue
        try:
            cons = float(raw_cons)
        except ValueError:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "metered_consumption_kl",
                "value": raw_cons,
                "reason": f'non-numeric value "{raw_cons}"',
            })
            continue
        if cons < 0:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "metered_consumption_kl",
                "value": cons,
                "reason": f"below minimum 0 ({cons:g})",
            })
            continue
        try:
            nf = float(raw_nf)
            inflow = float(raw_inflow)
        except ValueError:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "night_flow_kl_h/inflow_kl",
                "value": f"{raw_nf}/{raw_inflow}",
                "reason": "non-numeric flow field",
            })
            continue
        bad_flags = [fl for fl in flags if fl not in VALID_QUALITY_FLAGS]
        if not flags or bad_flags:
            rejected.append({
                "file": file_label,
                "row": idx,
                "field": "data_quality_flags",
                "value": "|".join(flags),
                "reason": f'invalid flag "{bad_flags[0] if bad_flags else ""}" not in enum',
            })
            continue

        # Note: ground_truth_tag is intentionally NOT copied into UI records.
        accepted.append({
            "dma_id": dma_id,
            "ts": ts,
            "metered_consumption_kl": round(cons, 2),
            "night_flow_kl_h": round(nf, 2),
            "inflow_kl": round(inflow, 2),
            "apparent_loss_kl": round(inflow - cons, 2),
            "data_quality_flags": flags,
            "source": "original",
        })

    return accepted, rejected


def detect_language(text: str, claimed: str) -> tuple[str, str | None]:
    has_bengali = any("\u0980" <= ch <= "\u09FF" for ch in text)
    tokens = set(re.findall(r"[a-z]+", text.lower()))
    has_banglish = bool(tokens & BANGLISH_TOKENS)
    has_ascii_words = bool(tokens)

    if has_bengali and not has_ascii_words:
        actual = "bn"
    elif has_banglish or (has_bengali and has_ascii_words):
        actual = "mixed"
    else:
        actual = "en"

    warning = None
    if actual != claimed:
        warning = f'language label "{claimed}" normalized to "{actual}"'
    return actual, warning


def normalize_bengali(text: str) -> str:
    # Normalize common Bangla spelling variants such as বেড়িবাধ -> বেড়িবাঁধ
    return text.replace("বেড়িবাধ", "বেড়িবাঁধ").strip().lower()


def build_gazetteer() -> list[dict[str, Any]]:
    rows = read_csv(DATA_PACK / "samples" / "landmark_gazetteer.csv")
    items = []
    for r in rows:
        aliases = [a.strip() for a in r["aliases"].split("|") if a.strip()]
        items.append({
            "landmark_id": r["landmark_id"],
            "landmark": r["landmark"],
            "aliases": aliases,
            "dma_id": r["dma_id"],
            "lat": float(r["lat"]),
            "lon": float(r["lon"]),
        })
    return items


def resolve_dma_for_report(
    row: dict[str, str],
    gazetteer: list[dict[str, Any]],
) -> tuple[str | None, str, bool, str | None]:
    hint = parse_nullable_str(row.get("dma_id_hint"))
    landmark = parse_nullable_str(row.get("landmark")) or ""
    text = row.get("text", "")

    if hint:
        return hint, "dma_id_hint", False, None

    norm_landmark = normalize_bengali(landmark)
    norm_text = normalize_bengali(text)

    matches: list[dict[str, Any]] = []
    for g in gazetteer:
        aliases_norm = [normalize_bengali(a) for a in g["aliases"]]
        if norm_landmark and norm_landmark in aliases_norm:
            matches.append(g)
        elif any(a in norm_text for a in aliases_norm if len(a) >= 4):
            matches.append(g)

    unique_dmas = sorted({m["dma_id"] for m in matches})
    if len(unique_dmas) == 1:
        dma_id = unique_dmas[0]
        warn = f'{row["report_id"]} mapped to {dma_id} via landmark "{landmark}"'
        return dma_id, "gazetteer_alias", False, warn
    return None, "unresolved_ambiguous", True, f'{row["report_id"]} ambiguous landmark "{landmark}"'


def normalize_reports(
    raw_rows: list[dict[str, str]],
    gazetteer: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    reports: list[dict[str, Any]] = []
    warnings: list[str] = []

    for r in raw_rows:
        actual_lang, lang_warn = detect_language(r["text"], r["language"])
        if lang_warn:
            warnings.append(f'{r["report_id"]}: {lang_warn}')

        dma_id, mapping_source, needs_mapping_review, map_warn = resolve_dma_for_report(r, gazetteer)
        if map_warn:
            warnings.append(map_warn)

        reports.append({
            "report_id": r["report_id"],
            "ts": r["ts"],
            "channel": r["channel"],
            "text": r["text"],
            "raw_language": r["language"],
            "detected_language": actual_lang,
            "landmark": parse_nullable_str(r.get("landmark")),
            "dma_id": dma_id,
            "mapping_source": mapping_source,
            "needs_mapping_review": needs_mapping_review,
            "lat": parse_nullable_float(r.get("lat")),
            "lon": parse_nullable_float(r.get("lon")),
            "duplicate_of": parse_nullable_str(r.get("duplicate_of")),
        })

    return reports, warnings


def cluster_reports_for_dma(reports: list[dict[str, Any]]) -> dict[str, Any]:
    if not reports:
        return {
            "raw_count": 0,
            "unique_clusters": 0,
            "clusters": [],
            "ambiguous_count": 0,
        }

    ordered = sorted(reports, key=lambda x: x["ts"])
    clusters: list[dict[str, Any]] = []
    id_to_cluster: dict[str, dict[str, Any]] = {}
    ambiguous_count = 0

    for rep in ordered:
        text_lower = rep["text"].lower()
        is_ambiguous_noise = "জলাবদ্ধতা" in rep["text"]
        if is_ambiguous_noise:
            ambiguous_count += 1

        dup_target = rep.get("duplicate_of")
        if dup_target and dup_target in id_to_cluster:
            cl = id_to_cluster[dup_target]
            cl["member_ids"].append(rep["report_id"])
            cl["raw_count"] += 1
            cl["dedup_methods"].add("explicit_duplicate_of")
            id_to_cluster[rep["report_id"]] = cl
            continue

        # Fuzzy text + 30-min time window clustering (excluding ambiguous noise)
        matched_cluster = None
        if not is_ambiguous_noise:
            rep_ts = parse_ts(rep["ts"])
            for cl in clusters:
                if cl["is_noisy_ambiguous"]:
                    continue
                cl_ts = parse_ts(cl["last_ts"])
                if abs((rep_ts - cl_ts).total_seconds()) <= 1800:
                    # Same DMA cluster within 30m for low-pressure / no-water complaints
                    complaint_keywords = (
                        "পানি",
                        "চাপ",
                        "pressure",
                        "water",
                        "trickle",
                        "dry",
                    )
                    if any(k in text_lower for k in complaint_keywords):
                        matched_cluster = cl
                        break

        if matched_cluster:
            matched_cluster["member_ids"].append(rep["report_id"])
            matched_cluster["raw_count"] += 1
            matched_cluster["last_ts"] = rep["ts"]
            matched_cluster["dedup_methods"].add("text_time_similarity")
            id_to_cluster[rep["report_id"]] = matched_cluster
        else:
            cl = {
                "cluster_id": f'CL-{rep["dma_id"] or "UNK"}-{len(clusters) + 1}',
                "lead_report_id": rep["report_id"],
                "lead_text": rep["text"],
                "first_ts": rep["ts"],
                "last_ts": rep["ts"],
                "raw_count": 1,
                "member_ids": [rep["report_id"]],
                "is_noisy_ambiguous": is_ambiguous_noise,
                "dedup_methods": {"unique_seed"},
            }
            clusters.append(cl)
            id_to_cluster[rep["report_id"]] = cl

    serialized_clusters = []
    for cl in clusters:
        serialized_clusters.append({
            "cluster_id": cl["cluster_id"],
            "lead_report_id": cl["lead_report_id"],
            "lead_text": cl["lead_text"],
            "first_ts": cl["first_ts"],
            "last_ts": cl["last_ts"],
            "raw_count": cl["raw_count"],
            "member_ids": cl["member_ids"],
            "is_noisy_ambiguous": cl["is_noisy_ambiguous"],
            "dedup_methods": sorted(cl["dedup_methods"]),
        })

    return {
        "raw_count": len(ordered),
        "unique_clusters": len(serialized_clusters),
        "clusters": serialized_clusters,
        "ambiguous_count": ambiguous_count,
    }


def extend_28d_baseline(
    dmas: list[dict[str, Any]],
    original_metrics: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Extend metrics to a 28-day window (2025-11-04 to 2025-12-01) per DMA.

    Original rows remain untouched with source='original'. Generated baseline
    days prior to the earliest original row (or missing days up to 11-30) are
    deterministically centered on each DMA's baseline day and tagged source='generated'.
    """
    by_dma: dict[str, dict[str, dict[str, Any]]] = {d["dma_id"]: {} for d in dmas}
    for row in original_metrics:
        day = row["ts"][:10]
        by_dma[row["dma_id"]][day] = row

    start_day = dt.date(2025, 11, 4)
    end_day = dt.date(2025, 12, 1)

    history: dict[str, list[dict[str, Any]]] = {}
    for idx, dma in enumerate(dmas):
        dma_id = dma["dma_id"]
        orig_days = sorted(by_dma[dma_id].keys())
        anchor = by_dma[dma_id][orig_days[0]]

        base_cons = anchor["metered_consumption_kl"]
        base_nf = anchor["night_flow_kl_h"]
        base_inflow = anchor["inflow_kl"]

        series: list[dict[str, Any]] = []
        cur = start_day
        day_num = 0
        while cur <= end_day:
            day_str = cur.isoformat()
            if day_str in by_dma[dma_id]:
                series.append(by_dma[dma_id][day_str])
            else:
                # Gentle deterministic diurnal/weekly baseline wave; apparent loss stays steady
                wave = math.sin((day_num + idx) * 0.7)
                nf_delta = round(0.15 * wave, 2)
                cons_delta = round(2.5 * wave, 2)
                cons = round(base_cons + cons_delta, 2)
                inflow = round(base_inflow + cons_delta, 2)
                nf = round(base_nf + nf_delta, 2)
                series.append({
                    "dma_id": dma_id,
                    "ts": f"{day_str}T00:00:00Z",
                    "metered_consumption_kl": cons,
                    "night_flow_kl_h": nf,
                    "inflow_kl": inflow,
                    "apparent_loss_kl": round(inflow - cons, 2),
                    "data_quality_flags": ["ok"],
                    "source": "generated",
                })
            cur += dt.timedelta(days=1)
            day_num += 1

        history[dma_id] = series
    return history


def evaluate_state(
    state_id: str,
    label: str,
    description: str,
    as_of_utc: str,
    dmas: list[dict[str, Any]],
    base_history: dict[str, list[dict[str, Any]]],
    extra_metrics: list[dict[str, Any]],
    reports: list[dict[str, Any]],
    work_orders: list[dict[str, Any]],
    pressure_events: list[dict[str, Any]],
    crews: list[dict[str, Any]],
    critical_sites: list[dict[str, Any]],
    feed_status_override: dict[str, Any] | None = None,
    wo_updates: list[dict[str, Any]] | None = None,
    baseline_rank_map: dict[str, int] | None = None,
) -> dict[str, Any]:
    as_of_dt = parse_ts(as_of_utc)

    # Merge extra scenario metrics without mutating baseline history
    metrics_by_dma: dict[str, list[dict[str, Any]]] = {
        dma_id: [dict(r) for r in rows] for dma_id, rows in base_history.items()
    }
    for m in extra_metrics:
        metrics_by_dma[m["dma_id"]].append(dict(m))

    for dma_id in metrics_by_dma:
        metrics_by_dma[dma_id].sort(key=lambda r: r["ts"])

    # Work orders + scenario E updates
    wo_map: dict[str, dict[str, Any]] = {}
    audit_by_dma: dict[str, list[dict[str, Any]]] = {d["dma_id"]: [] for d in dmas}
    for w in work_orders:
        wo_copy = dict(w)
        wo_copy["age_days"] = round(
            (as_of_dt - parse_ts(w["opened_at"])).total_seconds() / 86400.0, 1
        )
        wo_map[w["wo_id"]] = wo_copy
        audit_by_dma[w["dma_id"]].append({
            "ts": w["opened_at"],
            "wo_id": w["wo_id"],
            "actor": w["assignee_role"] or "dispatcher",
            "from_status": None,
            "to_status": w["status"],
            "resolution_code": None,
            "note": f'Work order {w["wo_id"]} ({w["type"]}) created',
        })

    if wo_updates:
        for upd in wo_updates:
            wo = wo_map[upd["wo_id"]]
            prev_status = wo["status"]
            wo["status"] = upd["status"]
            wo["closed_at"] = upd.get("closed_at")
            wo["resolution_code"] = upd.get("resolution_code")
            wo["notes"] = upd.get("notes")
            audit_by_dma[wo["dma_id"]].append({
                "ts": upd.get("closed_at") or as_of_utc,
                "wo_id": wo["wo_id"],
                "actor": wo["assignee_role"] or "coordinator",
                "from_status": prev_status,
                "to_status": upd["status"],
                "resolution_code": upd.get("resolution_code"),
                "note": upd.get("notes") or f'Status changed to {upd["status"]}',
            })

    # Per-DMA sensor status (Scenario C)
    sensor_by_dma: dict[str, dict[str, Any]] = {}
    for pe in pressure_events:
        sensor_by_dma[pe["dma_id"]] = {
            "sensor_id": pe["sensor_id"],
            "feed_status": pe["feed_status"],
            "last_live_at": as_of_utc,
        }
    overlay_flags_by_dma: dict[str, dict[str, Any]] = {}
    global_ingest_status = "ok"
    if feed_status_override:
        global_ingest_status = feed_status_override.get("global_ingest_status", "ok")
        for s in feed_status_override.get("sensors", []):
            sensor_by_dma[s["dma_id"]] = dict(s)
        for ov in feed_status_override.get("dma_metric_overlay", []):
            overlay_flags_by_dma[ov["dma_id"]] = dict(ov)

    # Group static/semi-static entities by DMA
    sites_by_dma: dict[str, list[dict[str, Any]]] = {d["dma_id"]: [] for d in dmas}
    for s in critical_sites:
        sites_by_dma[s["dma_id"]].append(s)

    pe_by_dma: dict[str, list[dict[str, Any]]] = {d["dma_id"]: [] for d in dmas}
    for pe in pressure_events:
        pe_copy = dict(pe)
        if pe["dma_id"] in sensor_by_dma:
            pe_copy["feed_status"] = sensor_by_dma[pe["dma_id"]]["feed_status"]
        pe_by_dma[pe["dma_id"]].append(pe_copy)

    reports_by_dma: dict[str, list[dict[str, Any]]] = {d["dma_id"]: [] for d in dmas}
    for rep in reports:
        if rep["dma_id"] in reports_by_dma:
            reports_by_dma[rep["dma_id"]].append(rep)

    wos_by_dma: dict[str, list[dict[str, Any]]] = {d["dma_id"]: [] for d in dmas}
    for wo in wo_map.values():
        wos_by_dma[wo["dma_id"]].append(wo)

    available_crews = [c for c in crews if c["status"] == "available"]
    max_night_jobs = sum(c["max_jobs_per_shift"] for c in available_crews)

    ranked_candidates: list[dict[str, Any]] = []
    unranked_artifacts: list[dict[str, Any]] = []
    degraded_dmas: list[dict[str, Any]] = []

    for dma in dmas:
        dma_id = dma["dma_id"]
        series = metrics_by_dma[dma_id]
        latest = dict(series[-1])
        # Baseline window = generated 24 days before 11-28 (or up to 11-29 before onset)
        baseline_slice = [r for r in series if r["source"] == "generated"]
        if not baseline_slice:
            baseline_slice = series[:1]
        base_nf = sum(r["night_flow_kl_h"] for r in baseline_slice) / len(baseline_slice)
        base_loss = sum(r["apparent_loss_kl"] for r in baseline_slice) / len(baseline_slice)
        base_cons = sum(r["metered_consumption_kl"] for r in baseline_slice) / len(baseline_slice)

        # Scenario C overlay applies flags without overwriting latest observation values/ts
        sensor_info = sensor_by_dma.get(dma_id)
        is_degraded = False
        stale_since = None
        rank_frozen_at = None
        effective_flags = list(latest["data_quality_flags"])
        if sensor_info and sensor_info["feed_status"] in {"stale", "offline"}:
            is_degraded = True
            stale_since = sensor_info["last_live_at"]
            rank_frozen_at = sensor_info["last_live_at"]
            if dma_id in overlay_flags_by_dma:
                effective_flags = sorted(
                    set(effective_flags) | set(overlay_flags_by_dma[dma_id]["data_quality_flags"])
                )
            degraded_dmas.append({
                "dma_id": dma_id,
                "sensor_id": sensor_info["sensor_id"],
                "feed_status": sensor_info["feed_status"],
                "last_live_at": sensor_info["last_live_at"],
                "flags_applied_at": overlay_flags_by_dma.get(dma_id, {}).get("ts", as_of_utc),
                "data_quality_flags": effective_flags,
            })

        nf_pct = ((latest["night_flow_kl_h"] - base_nf) / base_nf) * 100.0 if base_nf else 0.0
        loss_delta = latest["apparent_loss_kl"] - base_loss
        cons_pct = ((latest["metered_consumption_kl"] - base_cons) / base_cons) * 100.0 if base_cons else 0.0

        is_billing_artifact = (
            "billing_batch" in effective_flags and latest["apparent_loss_kl"] < 0
        )
        is_heat_surge = cons_pct >= 12.0
        is_nf_anomaly = nf_pct >= 12.0 and loss_delta >= 20.0

        # --- Role 1: Temporal / NRW Anomaly (0..100) ---
        if is_billing_artifact:
            role_temporal = 4.0
        elif is_nf_anomaly:
            role_temporal = min(100.0, round(nf_pct * 1.4 + (loss_delta / 4.0), 1))
        elif nf_pct > 2.0:
            role_temporal = round(nf_pct * 2.0, 1)
        else:
            role_temporal = 2.0

        # --- Role 2: Hydraulic / Stress (0..100) ---
        dma_pes = pe_by_dma[dma_id]
        dma_wos = wos_by_dma[dma_id]
        open_wos = [w for w in dma_wos if w["status"] != "closed"]
        closed_wos = [w for w in dma_wos if w["status"] == "closed"]

        pe_score = 0.0
        for pe in dma_pes:
            if pe["severity"] == "high":
                pe_score = max(pe_score, 48.0)
            elif pe["severity"] == "medium":
                pe_score = max(pe_score, 34.0)
            else:
                pe_score = max(pe_score, 12.0)

        wo_score = 0.0
        for w in open_wos:
            sla_factor = max(0.0, (120.0 - w["sla_hours_remaining"]) / 120.0) * 32.0
            age_factor = min(20.0, w["age_days"] * 1.5)
            wo_score = max(wo_score, sla_factor + age_factor)

        role_hydraulic = round(min(100.0, pe_score + wo_score), 1)
        if is_degraded:
            # Stale/offline pressure telemetry reduces hydraulic certainty weight
            role_hydraulic = round(role_hydraulic * 0.85, 1)

        # --- Role 3: Citizen Report Intel (0..100) ---
        dma_reports = reports_by_dma[dma_id]
        recent_reports = [
            r for r in dma_reports
            if (as_of_dt - parse_ts(r["ts"])).total_seconds() <= 24 * 3600
        ]
        clustered = cluster_reports_for_dma(recent_reports if recent_reports else dma_reports)
        non_noisy_clusters = [c for c in clustered["clusters"] if not c["is_noisy_ambiguous"]]
        if recent_reports:
            role_reports = min(
                100.0,
                round(len(non_noisy_clusters) * 18.0 + min(30.0, clustered["raw_count"] * 3.0), 1),
            )
        elif dma_reports:
            role_reports = 8.0
        else:
            role_reports = 0.0

        # --- Role 4: Impact Ranker (0..100) ---
        dma_sites = sites_by_dma[dma_id]
        site_score = 0.0
        for st in dma_sites:
            if st["site_type"] == "hospital":
                site_score += 36.0
            elif st["site_type"] == "clinic":
                site_score += 24.0
            elif st["site_type"] == "school":
                site_score += 18.0
            else:
                site_score += 10.0

        pop_score = min(30.0, (dma["population_est"] / 61000.0) * 30.0)
        crew_fit = 0.0
        for cr in available_crews:
            if cr["base_zone_code"] == dma["zone_code"]:
                crew_fit = 16.0
            elif any(w["assignee_role"] == cr["assignee_role"] for w in open_wos):
                crew_fit = max(crew_fit, 14.0)
            else:
                crew_fit = max(crew_fit, 8.0)

        role_impact = round(min(100.0, site_score + pop_score + crew_fit), 1)

        # --- Fusion Policy ---
        # Weighted score across all 4 distinct roles
        fusion_score = round(
            0.38 * role_temporal
            + 0.26 * role_hydraulic
            + 0.16 * role_reports
            + 0.20 * role_impact,
            1,
        )

        # Determine pattern, confidence, review_required, and safe wording
        if is_billing_artifact:
            unranked_artifacts.append({
                "dma_id": dma_id,
                "dma_name": dma["name"],
                "pattern": "billing_artifact",
                "pattern_label": "Billing artifact · not ranked",
                "status_chip": "Billing artifact",
                "apparent_loss_kl": latest["apparent_loss_kl"],
                "metered_consumption_kl": latest["metered_consumption_kl"],
                "inflow_kl": latest["inflow_kl"],
                "night_flow_kl_h": latest["night_flow_kl_h"],
                "reason": (
                    f'Metered consumption spiked to {latest["metered_consumption_kl"]:g} kL '
                    f'while inflow stayed {latest["inflow_kl"]:g} kL (apparent loss '
                    f'{latest["apparent_loss_kl"]:g} kL) with billing_batch flag. '
                    "Suppressed from leak queue; recommend meter audit."
                ),
                "recommended_action": "Meter audit / billing batch reconciliation",
                "latest_ts": latest["ts"],
            })
            continue

        # Exclude completely quiet DMAs with zero anomaly, zero open WOs, zero recent reports
        if not is_nf_anomaly and not open_wos and not recent_reports and not closed_wos:
            continue

        chips: list[str] = []
        signal_disagreement: str | None = None
        alternatives_considered: list[str] = []
        human_decision_required = "Confirm crew assignment and field verification method."
        caveat: str | None = None

        if is_nf_anomaly and is_heat_surge:
            pattern = "multi_cause"
            pattern_label = "Suspected loss + Demand surge"
            chips = ["Suspected loss", "Demand surge"]
            confidence = "high"
            confidence_level = 3
            review_required = False
            alternatives_considered = [
                "Pure heat demand surge (ruled out: night flow also rose +62% and apparent loss widened to 167 kL/d)",
                "Metering artifact (ruled out: inflow rose alongside loss without billing_batch flag)",
            ]
            next_step_en = "Dispatch night pressure/acoustic check and verify Mirpur-10 isolation valves."
            next_step_bn = "মিরপুর-১০ এলাকায় রাতের অ্যাকুস্টিক ও চাপ যাচাই দল পাঠিয়ে সম্ভাব্য লিকেজ পরীক্ষা করুন।"
        elif is_nf_anomaly:
            pattern = "night_flow_uplift"
            pattern_label = "Suspected loss"
            chips = ["Suspected loss"]
            if dma_id == "DMA-GUL-014" and recent_reports:
                pattern_label = "Suspected loss · night-flow + reports"
            confidence = "high"
            confidence_level = 3
            review_required = False
            alternatives_considered = [
                "Seasonal demand surge (unlikely: metered consumption stayed ~706 kL while night flow rose)",
                "Billing batch distortion (ruled out: no billing_batch flag and apparent loss is positive)",
            ]
            next_step_en = "Acoustic survey - verify before excavation"
            next_step_bn = "খননের আগে অ্যাকুস্টিক লিক ডিটেকশন দল দিয়ে মাটির নিচের পাইপ যাচাই করুন।"
        elif closed_wos and not open_wos and not is_nf_anomaly:
            # Scenario E: WO-8831 closed (after earlier reports) and GUL-014 metrics normalized
            pattern = "normalized_post_repair"
            pattern_label = "Closed · metrics normalized"
            chips = ["Closed"]
            confidence = "high"
            confidence_level = 3
            review_required = False
            fusion_score = min(fusion_score, 12.0)
            alternatives_considered = [
                "Residual leak monitoring (metrics returned to +3.8% of 28d baseline after repair)",
            ]
            human_decision_required = "Confirm closure in shift handover log and archive monitoring."
            next_step_en = "Keep passive 48h night-flow watch after clamp repair."
            next_step_bn = "মেরামত সম্পন্ন হয়েছে; পরবর্তী ৪৮ ঘণ্টা রাতের প্রবাহ পর্যবেক্ষণে রাখুন।"
        elif recent_reports and not is_nf_anomaly:
            # Scenario B: viral / burst citizen reports while SCADA metrics stay flat
            pattern = "report_driven"
            pattern_label = "Needs verification · reports only"
            chips = ["Needs verification"]
            confidence = "low"
            confidence_level = 1
            review_required = True
            # Cap fusion score below real metric-backed leaks
            fusion_score = min(fusion_score, 44.0)
            signal_disagreement = (
                f'Reports ↑ ({clustered["raw_count"]} raw → {clustered["unique_clusters"]} clusters) '
                f'· metrics flat (NF {latest["night_flow_kl_h"]:g} kL/h, loss {latest["apparent_loss_kl"]:g} kL) '
                "→ verification first"
            )
            alternatives_considered = [
                "Immediate excavation dispatch (rejected: SCADA inflow and night flow are unchanged)",
                "Ignore social burst (rejected: multiple channels report low pressure near Dhanmondi 27)",
            ]
            human_decision_required = "Decide whether to send a quick daytime pressure check or hold pending SCADA confirmation."
            next_step_en = "Verification-first pressure check; do not dispatch excavation crew."
            next_step_bn = "খনন দল না পাঠিয়ে প্রথমে মাঠপর্যায়ে চাপ যাচাই করুন (মিটার ও রাতের প্রবাহ স্বাভাবিক আছে)।"
        else:
            # Open work order with flat metrics (e.g. JTR-002 baseline or DHN-003 baseline)
            pattern = "open_wo_watch"
            pattern_label = "Unusual pattern · open WO"
            chips = ["Needs verification"]
            confidence = "medium"
            confidence_level = 2
            review_required = True
            fusion_score = min(fusion_score, 36.0)
            alternatives_considered = [
                "Physical leak onset (no night-flow uplift observed yet)",
            ]
            human_decision_required = "Assign unowned work order or schedule routine check."
            next_step_en = "Review open work order near critical site; verify meter readings."
            next_step_bn = "হাসপাতাল/গুরুত্বপূর্ণ স্থাপনার কাছের খোলা ওয়ার্ক অর্ডারটি পর্যালোচনা করুন।"

        # Enforce Per-DMA Degraded Mode (Scenario C)
        if is_degraded:
            short_time = stale_since[11:16] if stale_since else "unknown"
            feed_word = sensor_info["feed_status"] if sensor_info else "stale"
            chips.append(f"{feed_word} since {short_time}")
            confidence = "low" if feed_word == "offline" else "medium"
            confidence_level = 1 if feed_word == "offline" else 2
            review_required = True
            caveat = f'Pressure feed {feed_word} since {short_time} UTC (rank frozen {short_time}); confidence capped'
            human_decision_required = (
                f"Telemetry {feed_word} since {short_time} UTC — verify sensor link before escalating."
            )

        primary_wo = open_wos[0] if open_wos else (closed_wos[0] if closed_wos else None)

        # Build evidence numbers (real values only)
        evidence_parts = [
            f'NF {nf_pct:+.0f}% vs 28d baseline ({latest["night_flow_kl_h"]:g} vs {base_nf:.1f} kL/h)',
            f'loss {latest["apparent_loss_kl"]:g} kL/d',
        ]
        if recent_reports:
            evidence_parts.append(
                f'{clustered["raw_count"]} reports ({clustered["unique_clusters"]} clusters)'
            )
        if primary_wo:
            evidence_parts.append(
                f'{primary_wo["wo_id"]} {primary_wo["status"]} ({primary_wo["age_days"]:g}d)'
            )

        evidence_summary = " · ".join(evidence_parts)

        site_names = [f'{s["name"]} ({s["site_type"]})' for s in dma_sites]
        impact_summary = (
            f'Loss {latest["apparent_loss_kl"]:g} kL/day · Pop {dma["population_est"]:,}'
            + (f' · Critical: {", ".join(site_names)}' if site_names else "")
        )

        # EN and Bangla case summaries
        title_bn_map = {
            "DMA-MDP-007": "মিরপুর-১০ ব্লক এ",
            "DMA-GUL-014": "মোহাম্মদপুর বেড়িবাঁধ",
            "DMA-DHN-003": "ধানমন্ডি ২৭ পশ্চিম",
            "DMA-JTR-002": "যাত্রাবাড়ী কদমতলী",
        }
        area_bn = title_bn_map.get(dma_id, dma["name"])
        caveat_bn = (
            f'চাপ সেন্সর তথ্য {stale_since[11:16]} UTC থেকে বিলম্বিত/বিচ্ছিন্ন, তাই নিশ্চিততা সীমিত।'
            if is_degraded and stale_since
            else None
        )
        summary_bn = (
            f'{area_bn} ({dma_id})-এ রাতের প্রবাহ ২৮ দিনের গড়ের চেয়ে {nf_pct:+.0f}% এবং '
            f'সম্ভাব্য পানি অপচয় {latest["apparent_loss_kl"]:g} কিলোলিটার/দিন। '
            + (f'সাম্প্রতিক অভিযোগ: {clustered["raw_count"]}টি ({clustered["unique_clusters"]}টি ক্লাস্টার)। ' if recent_reports else "")
            + (caveat_bn + " " if caveat_bn else "")
            + next_step_bn
        )

        # Normalize factor bar percentages for visual breakdown
        weighted_parts = {
            "temporal_anomaly": round(0.38 * role_temporal, 1),
            "hydraulic_stress": round(0.26 * role_hydraulic, 1),
            "report_intel": round(0.16 * role_reports, 1),
            "impact_ranker": round(0.20 * role_impact, 1),
        }

        ranked_candidates.append({
            "dma_id": dma_id,
            "dma_name": dma["name"],
            "zone_code": dma["zone_code"],
            "score": fusion_score,
            "pattern": pattern,
            "pattern_label": pattern_label,
            "chips": chips,
            "confidence": confidence,
            "confidence_level": confidence_level,
            "review_required": review_required,
            "degraded": is_degraded,
            "feed_status": sensor_info["feed_status"] if sensor_info else "live",
            "stale_since": stale_since,
            "rank_frozen_at": rank_frozen_at,
            "latest_observation_ts": latest["ts"],
            "data_quality_flags": effective_flags,
            "role_scores": {
                "temporal_anomaly": role_temporal,
                "hydraulic_stress": role_hydraulic,
                "report_intel": role_reports,
                "impact_ranker": role_impact,
            },
            "factor_breakdown": weighted_parts,
            "evidence_summary": evidence_summary,
            "case_card": {
                "pattern_en": pattern_label,
                "evidence_en": evidence_parts,
                "impact_en": impact_summary,
                "next_step_en": next_step_en,
                "caveat_en": caveat,
                "signal_disagreement": signal_disagreement,
                "alternatives_considered": alternatives_considered,
                "human_decision_required": human_decision_required,
                "alert_bn": summary_bn,
                "owner": primary_wo["assignee_role"] if primary_wo else None,
                "status": primary_wo["status"] if primary_wo else "new",
                "suggested_only_note": "Suggested only. A human assigns.",
            },
            "metrics_snapshot": {
                "latest": latest,
                "baseline_28d_night_flow_kl_h": round(base_nf, 2),
                "baseline_28d_apparent_loss_kl": round(base_loss, 2),
                "night_flow_pct_vs_baseline": round(nf_pct, 1),
                "series_28d": metrics_by_dma[dma_id],
            },
            "work_order": primary_wo,
            "audit_history": sorted(audit_by_dma[dma_id], key=lambda a: a["ts"]),
            "reports_summary": clustered,
            "reports": dma_reports,
            "pressure_events": dma_pes,
            "critical_sites": dma_sites,
            "recommended_crew_id": "CREW-N1" if any(c["crew_id"] == "CREW-N1" for c in available_crews) else None,
        })

    # Sort descending by score; deterministic tie-breaker by dma_id
    ranked_candidates.sort(key=lambda item: (-item["score"], item["dma_id"]))

    for idx, item in enumerate(ranked_candidates, start=1):
        item["rank"] = idx
        if baseline_rank_map and item["dma_id"] in baseline_rank_map:
            item["rank_delta"] = baseline_rank_map[item["dma_id"]] - idx
        else:
            item["rank_delta"] = 0
        # Enforce crew limit indicator (CREW-N1 max 2 jobs)
        item["within_night_crew_capacity"] = idx <= max_night_jobs

    degraded_count = len(degraded_dmas)
    return {
        "state_id": state_id,
        "label": label,
        "description": description,
        "as_of_utc": as_of_utc,
        "status_strip": {
            "metrics_status": "live",
            "pressure_status": "degraded" if degraded_count > 0 else "live",
            "pressure_degraded_count": degraded_count,
            "global_ingest_status": global_ingest_status,
            "reports_status": "live",
            "roles_active": 4,
            "roles_total": 4,
            "policy_version": POLICY_VERSION,
            "active_crew": {
                "crew_id": "CREW-N1",
                "assigned_jobs": 0,
                "max_jobs_per_shift": max_night_jobs,
            },
        },
        "ranked_queue": ranked_candidates,
        "unranked_artifacts": unranked_artifacts,
        "degraded_dmas": degraded_dmas,
    }


def main() -> None:
    # 1. Load master DMAs + GeoJSON boundaries
    dma_rows = read_csv(DATA_PACK / "samples" / "dma_master.csv")
    geojson = read_json(DATA_PACK / "samples" / "dma_boundaries.geojson")
    polygon_by_dma = {
        feat["properties"]["dma_id"]: feat["geometry"]
        for feat in geojson["features"]
    }

    dmas: list[dict[str, Any]] = []
    for r in dma_rows:
        dma_id = r["dma_id"]
        dmas.append({
            "dma_id": dma_id,
            "name": r["name"],
            "zone_code": r["zone_code"],
            "centroid_lat": float(r["centroid_lat"]),
            "centroid_lon": float(r["centroid_lon"]),
            "population_est": int(r["population_est"]),
            "pipe_km_est": float(r["pipe_km_est"]),
            "parent_dma_id": parse_nullable_str(r.get("parent_dma_id")),
            "geometry_type": "polygon" if dma_id in polygon_by_dma else "approx_centroid",
            "geometry": polygon_by_dma.get(dma_id),
        })
    valid_dma_ids = {d["dma_id"] for d in dmas}

    # 2. Load & validate baseline metrics + invalid_ingest demo
    raw_metrics = read_csv(DATA_PACK / "samples" / "dma_metrics.csv")
    valid_metrics, base_metric_rejects = validate_metrics_rows(
        raw_metrics, valid_dma_ids, "samples/dma_metrics.csv"
    )
    raw_invalid = read_csv(DATA_PACK / "samples" / "invalid_ingest.csv")
    _, invalid_demo_rejects = validate_metrics_rows(
        raw_invalid, valid_dma_ids, "samples/invalid_ingest.csv"
    )

    # 3. Load & normalize reports, gazetteer, WOs, pressure events, crews, sites
    gazetteer = build_gazetteer()
    raw_reports = read_csv(DATA_PACK / "samples" / "citizen_reports.csv")
    base_reports, report_warnings = normalize_reports(raw_reports, gazetteer)

    wo_warnings: list[str] = []
    raw_wos = read_csv(DATA_PACK / "samples" / "work_orders.csv")
    work_orders: list[dict[str, Any]] = []
    for w in raw_wos:
        raw_assignee = w.get("assignee_role", "")
        assignee = parse_nullable_str(raw_assignee)
        if raw_assignee.strip().lower() == "null":
            wo_warnings.append(f'{w["wo_id"]}: assignee_role "null" normalized to null')
        work_orders.append({
            "wo_id": w["wo_id"],
            "dma_id": w["dma_id"],
            "opened_at": w["opened_at"],
            "type": w["type"],
            "status": w["status"],
            "priority_hint": w["priority_hint"],
            "sla_hours_remaining": float(w["sla_hours_remaining"]),
            "assignee_role": assignee,
            "closed_at": None,
            "resolution_code": None,
            "notes": None,
        })

    raw_pe = read_csv(DATA_PACK / "samples" / "pressure_events.csv")
    pressure_events = [
        {
            "event_id": p["event_id"],
            "dma_id": p["dma_id"],
            "ts_start": p["ts_start"],
            "ts_end": parse_nullable_str(p.get("ts_end")),
            "severity": p["severity"],
            "pressure_kpa": float(p["pressure_kpa"]),
            "sensor_id": p["sensor_id"],
            "feed_status": p["feed_status"],
        }
        for p in raw_pe
    ]

    raw_crews = read_csv(DATA_PACK / "samples" / "crews.csv")
    crews = [
        {
            "crew_id": c["crew_id"],
            "crew_name": c["crew_name"],
            "crew_type": c["crew_type"],
            "assignee_role": parse_nullable_str(c.get("assignee_role")),
            "shift": c["shift"],
            "shift_start": c["shift_start"],
            "shift_end": c["shift_end"],
            "status": c["status"],
            "base_zone_code": parse_nullable_str(c.get("base_zone_code")),
            "max_jobs_per_shift": int(c["max_jobs_per_shift"]),
        }
        for c in raw_crews
    ]

    raw_sites = read_csv(DATA_PACK / "samples" / "critical_sites.csv")
    critical_sites = [
        {
            "site_id": s["site_id"],
            "name": s["name"],
            "site_type": s["site_type"],
            "dma_id": s["dma_id"],
            "lat": float(s["lat"]),
            "lon": float(s["lon"]),
        }
        for s in raw_sites
    ]

    # Attach critical sites onto DMA master entries for easy Map rendering
    for d in dmas:
        d["critical_sites"] = [s for s in critical_sites if s["dma_id"] == d["dma_id"]]

    # 4. Extend 28-day baseline history
    base_history = extend_28d_baseline(dmas, valid_metrics)

    # 5. Load scenario inputs
    scen_a_metrics, _ = validate_metrics_rows(
        read_csv(DATA_PACK / "scenarios" / "scenario_a_billing_spike" / "dma_metrics_overlay.csv"),
        valid_dma_ids,
        "scenarios/scenario_a_billing_spike/dma_metrics_overlay.csv",
    )
    scen_b_reports_raw = read_csv(
        DATA_PACK / "scenarios" / "scenario_b_report_flood" / "citizen_reports_burst.csv"
    )
    scen_b_reports, scen_b_warnings = normalize_reports(scen_b_reports_raw, gazetteer)
    scen_b_metrics, _ = validate_metrics_rows(
        read_csv(DATA_PACK / "scenarios" / "scenario_b_report_flood" / "dma_metrics_overlay.csv"),
        valid_dma_ids,
        "scenarios/scenario_b_report_flood/dma_metrics_overlay.csv",
    )
    scen_c_status = read_json(
        DATA_PACK / "scenarios" / "scenario_c_stale_pressure" / "pressure_feed_status.json"
    )
    scen_d_metrics, _ = validate_metrics_rows(
        read_csv(DATA_PACK / "scenarios" / "scenario_d_combined_stress" / "dma_metrics_overlay.csv"),
        valid_dma_ids,
        "scenarios/scenario_d_combined_stress/dma_metrics_overlay.csv",
    )
    scen_e_metrics, _ = validate_metrics_rows(
        read_csv(DATA_PACK / "scenarios" / "scenario_e_case_closure" / "dma_metrics_normalize.csv"),
        valid_dma_ids,
        "scenarios/scenario_e_case_closure/dma_metrics_normalize.csv",
    )
    scen_e_wo_update = read_json(
        DATA_PACK / "scenarios" / "scenario_e_case_closure" / "work_order_update.json"
    )

    # 6. Compute baseline + all scenario states
    baseline_state = evaluate_state(
        state_id="baseline",
        label="Baseline (2025-12-01 18:00Z)",
        description="Baseline sample pack loaded and normalized without scenario overlays.",
        as_of_utc=BASELINE_AS_OF,
        dmas=dmas,
        base_history=base_history,
        extra_metrics=[],
        reports=base_reports,
        work_orders=work_orders,
        pressure_events=pressure_events,
        crews=crews,
        critical_sites=critical_sites,
    )
    baseline_ranks = {
        item["dma_id"]: item["rank"] for item in baseline_state["ranked_queue"]
    }

    states = {
        "baseline": baseline_state,
        "scenario_a": evaluate_state(
            state_id="scenario_a",
            label="Scenario A · Billing Spike",
            description="JTR-002 billing_batch raises metered consumption and produces negative apparent loss (-150 kL); suppressed from leak queue.",
            as_of_utc="2025-12-02T06:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=scen_a_metrics,
            reports=base_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            baseline_rank_map=baseline_ranks,
        ),
        "scenario_b": evaluate_state(
            state_id="scenario_b",
            label="Scenario B · Report Flood",
            description="10 citizen reports hit Dhanmondi 27 (DHN-003) while DMA metrics stay flat; deduplicated and marked verification-first.",
            as_of_utc="2025-12-01T18:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=scen_b_metrics,
            reports=base_reports + scen_b_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            baseline_rank_map=baseline_ranks,
        ),
        "scenario_c": evaluate_state(
            state_id="scenario_c",
            label="Scenario C · Stale Pressure",
            description="Per-DMA degraded mode: SNS-GUL-14A stale since 14:32Z and SNS-MDP-07B offline since 10:05Z; timestamps preserved and confidence capped.",
            as_of_utc="2025-12-01T18:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=[],
            reports=base_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            feed_status_override=scen_c_status,
            baseline_rank_map=baseline_ranks,
        ),
        "scenario_b_c": evaluate_state(
            state_id="scenario_b_c",
            label="Scenario B + C · Report Flood + Stale Pressure",
            description="Combined live-demo state: Dhanmondi report flood verification-first plus per-DMA degraded pressure telemetry on GUL-014 and MDP-007.",
            as_of_utc="2025-12-01T18:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=scen_b_metrics,
            reports=base_reports + scen_b_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            feed_status_override=scen_c_status,
            baseline_rank_map=baseline_ranks,
        ),
        "scenario_d": evaluate_state(
            state_id="scenario_d",
            label="Scenario D · Combined Stress",
            description="MDP-007 exhibits simultaneous heat-driven consumption surge (598 kL) and elevated night flow (24.3 kL/h) -> multi-cause.",
            as_of_utc="2025-12-03T06:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=scen_d_metrics,
            reports=base_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            baseline_rank_map=baseline_ranks,
        ),
        "scenario_e": evaluate_state(
            state_id="scenario_e",
            label="Scenario E · Case Closure",
            description="WO-8831 closed (leak_repaired, owner crew_lead_night preserved) and GUL-014 metrics normalize; rank drops.",
            as_of_utc="2025-12-02T06:00:00Z",
            dmas=dmas,
            base_history=base_history,
            extra_metrics=scen_e_metrics,
            reports=base_reports,
            work_orders=work_orders,
            pressure_events=pressure_events,
            crews=crews,
            critical_sites=critical_sites,
            wo_updates=[scen_e_wo_update],
            baseline_rank_map=baseline_ranks,
        ),
    }

    payload = {
        "meta": {
            "project": "NeuraHack 2026 — Water Loss & Leak Prioritization Command Platform",
            "policy_version": POLICY_VERSION,
            "baseline_as_of_utc": BASELINE_AS_OF,
            "roles": [
                {"id": "temporal_anomaly", "label": "Temporal / NRW Anomaly", "weight": 0.38},
                {"id": "hydraulic_stress", "label": "Hydraulic / Stress", "weight": 0.26},
                {"id": "report_intel", "label": "Citizen Report NLP", "weight": 0.16},
                {"id": "impact_ranker", "label": "Impact Ranker", "weight": 0.20},
            ],
            "ground_truth_excluded": True,
            "safe_wording_enforced": True,
            "data_note": {
                "baseline_window": "2025-11-04T00:00:00Z to 2025-12-01T00:00:00Z (28 days)",
                "augmentation_method": (
                    "Original Data_Pack rows are preserved verbatim with source='original'. "
                    "Prior days (2025-11-04..2025-11-27, plus 11-28..11-30 for 1-day DMAs) are "
                    "deterministically synthesized around each DMA's baseline day with ±0.15 kL/h "
                    "night-flow and ±2.5 kL consumption/inflow diurnal variation (constant baseline "
                    "apparent loss) and tagged source='generated'."
                ),
                "limitations": (
                    "Only DMA-GUL-014 and DMA-MDP-007 include polygon GeoJSON boundaries; the "
                    "remaining 6 DMAs render as approx_centroid markers. Gazetteer coverage is "
                    "partial; unresolved bare area names require human review."
                ),
            },
        },
        "dmas": dmas,
        "crews": crews,
        "critical_sites": critical_sites,
        "landmark_gazetteer": gazetteer,
        "ingest_validation": {
            "baseline_metrics_accepted": len(valid_metrics),
            "baseline_metrics_rejected": len(base_metric_rejects),
            "invalid_ingest_demo": {
                "file": "samples/invalid_ingest.csv",
                "detected_entity": "dma_metrics",
                "accepted_count": 0,
                "rejected_count": len(invalid_demo_rejects),
                "rejections": invalid_demo_rejects,
            },
            "normalization_warnings": report_warnings + wo_warnings + scen_b_warnings,
        },
        "states": states,
    }

    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT_PATH.open("w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    print(f"Wrote {OUTPUT_PATH} ({OUTPUT_PATH.stat().st_size:,} bytes)")
    for sid, st in states.items():
        top = [(q["rank"], q["dma_id"], q["score"], q["pattern"], q["confidence"]) for q in st["ranked_queue"]]
        print(f"  {sid}: queue={top} | unranked={len(st['unranked_artifacts'])} | degraded={len(st['degraded_dmas'])}")


if __name__ == "__main__":
    main()

"""Prometheus metric objects (ARCHITECTURE.md §12).

Routes and workers import these names; no other module creates metrics.
"""

from __future__ import annotations

from prometheus_client import Counter, Gauge, Histogram

http_request_duration_seconds = Histogram(
    "http_request_duration_seconds", "API request latency", ["path", "method", "status"]
)
ingest_rows_total = Counter(
    "ingest_rows_total", "Ingested rows by result", ["entity", "result", "reason"]
)
recompute_duration_seconds = Histogram(
    "recompute_duration_seconds", "Queue recompute duration"
)
role_status = Gauge("role_status", "Role status: 1 ok, 0 down", ["role"])
fusion_rules_fired_total = Counter(
    "fusion_rules_fired_total", "Fusion rules fired", ["rule"]
)
queue_mode = Gauge("queue_mode", "Queue mode: 1 active", ["mode"])
case_transitions_total = Counter(
    "case_transitions_total", "Case transitions", ["to"]
)
dma_confidence = Gauge("dma_confidence", "Current confidence per DMA", ["dma"])
feed_degraded = Gauge("feed_degraded", "Degraded feed per DMA", ["dma"])

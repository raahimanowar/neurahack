"""Load test for the read path (B-16, ARCHITECTURE.md §13).

httpx AsyncClient, closed-loop workers: each of N workers sends its next request as
soon as the last one returns, for `--duration` seconds per level. Mix: 90 %
`GET /api/v1/queue`, 10 % `GET /api/v1/dma/{id}` (both served from memory).

Writes `results.json` (the Ops page reads it via `/api/v1/system/loadtest`) and,
with `--markdown`, the table for `docs/LOADTEST.md`. With `--fallback` and env
`ADMIN_TOKEN`, it reruns every level with `/api/v1/admin/fail/intel` active and
restores afterwards (bonus run).

    python -m loadtest.run --base http://127.0.0.1:8000 --levels 10,20,50 --duration 30 \\
        --out loadtest/results/results.json --fallback --markdown docs/LOADTEST.md
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import platform
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx

TARGET_P95_MS = 300.0
TARGET_ERROR_PCT = 1.0
QUEUE_SHARE = 0.9


def percentile(sorted_ms: list[float], pct: float) -> float | None:
    """Nearest-rank percentile of an already sorted list."""
    if not sorted_ms:
        return None
    rank = max(1, min(len(sorted_ms), round(pct / 100 * len(sorted_ms) + 0.5)))
    return sorted_ms[rank - 1]


def summarise(concurrency: int, latencies_ms: list[float], errors: int, elapsed_s: float) -> dict:
    total = len(latencies_ms) + errors
    ordered = sorted(latencies_ms)
    return {
        "concurrency": concurrency,
        "requests": total,
        "errors": errors,
        "error_pct": round(100 * errors / total, 3) if total else 0.0,
        "rps": round(total / elapsed_s, 1) if elapsed_s else 0.0,
        "p50_ms": _round(percentile(ordered, 50)),
        "p95_ms": _round(percentile(ordered, 95)),
        "p99_ms": _round(percentile(ordered, 99)),
        "max_ms": _round(ordered[-1] if ordered else None),
    }


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


async def _worker(client: httpx.AsyncClient, dma_ids: list[str], stop_at: float,
                  latencies: list[float], errors: list[int], rng: random.Random) -> None:
    while time.perf_counter() < stop_at:
        path = "/api/v1/queue" if rng.random() < QUEUE_SHARE or not dma_ids \
            else f"/api/v1/dma/{rng.choice(dma_ids)}"
        start = time.perf_counter()
        try:
            response = await client.get(path)
            ok = response.status_code == 200
        except httpx.HTTPError:
            ok = False
        if ok:
            latencies.append((time.perf_counter() - start) * 1000)
        else:
            errors.append(1)


async def run_level(base: str, concurrency: int, duration: float, dma_ids: list[str], seed: int) -> dict:
    latencies: list[float] = []
    errors: list[int] = []
    limits = httpx.Limits(max_connections=concurrency, max_keepalive_connections=concurrency)
    async with httpx.AsyncClient(base_url=base, timeout=10.0, limits=limits) as client:
        start = time.perf_counter()
        stop_at = start + duration
        await asyncio.gather(*(
            _worker(client, dma_ids, stop_at, latencies, errors, random.Random(seed + i))
            for i in range(concurrency)
        ))
        elapsed = time.perf_counter() - start
    return summarise(concurrency, latencies, len(errors), elapsed)


async def _levels(base: str, levels: list[int], duration: float, dma_ids: list[str], label: str) -> list[dict]:
    rows = []
    for n in levels:
        print(f"[{label}] concurrency {n} for {duration:.0f}s …", file=sys.stderr, flush=True)
        row = await run_level(base, n, duration, dma_ids, seed=n)
        print(f"[{label}]   {row['requests']} req · {row['rps']} rps · p95 {row['p95_ms']} ms · "
              f"errors {row['error_pct']}%", file=sys.stderr, flush=True)
        rows.append(row)
    return rows


def markdown(result: dict) -> str:
    """The results table for docs/LOADTEST.md."""
    head = ("| Run | Concurrency | Requests | RPS | p50 ms | p95 ms | p99 ms | Errors % | p95 < 300 ms |\n"
            "|-----|------------:|---------:|----:|-------:|-------:|-------:|---------:|:------------:|\n")
    lines = []
    for label, block in (("normal", result), ("fallback", result.get("fallback") or {})):
        for r in block.get("levels", []):
            ok = r["p95_ms"] is not None and r["p95_ms"] < TARGET_P95_MS and r["error_pct"] < TARGET_ERROR_PCT
            lines.append(f"| {label} | {r['concurrency']} | {r['requests']} | {r['rps']} | {r['p50_ms']} | "
                         f"{r['p95_ms']} | {r['p99_ms']} | {r['error_pct']} | {'yes' if ok else '**no**'} |")
    return head + "\n".join(lines) + "\n"


async def main_async(args: argparse.Namespace) -> dict:
    base = args.base.rstrip("/")
    levels = [int(x) for x in args.levels.split(",") if x.strip()]
    async with httpx.AsyncClient(base_url=base, timeout=30.0) as client:
        health = await client.get("/health")
        if health.status_code != 200:
            raise SystemExit(f"app not ready: /health → {health.status_code}")
        queue = (await client.get("/api/v1/queue")).json()
    dma_ids = [i["dma_id"] for i in queue.get("items", []) + queue.get("unranked", [])]

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "base": base,
        "duration_s": args.duration,
        "mix": "90% GET /api/v1/queue · 10% GET /api/v1/dma/{id}",
        "target_p95_ms": TARGET_P95_MS,
        "target_error_pct": TARGET_ERROR_PCT,
        "client": f"python {platform.python_version()} · httpx {httpx.__version__} · closed-loop workers",
        "levels": await _levels(base, levels, args.duration, dma_ids, "normal"),
        "fallback": None,
    }
    if args.fallback:
        token = os.getenv("ADMIN_TOKEN")
        if not token:
            print("skipping fallback run: ADMIN_TOKEN is not set", file=sys.stderr)
        else:
            headers = {"X-Admin-Token": token}
            async with httpx.AsyncClient(base_url=base, timeout=30.0) as client:
                (await client.post("/api/v1/admin/fail/intel", headers=headers)).raise_for_status()
            try:
                result["fallback"] = {"levels": await _levels(base, levels, args.duration, dma_ids, "fallback")}
            finally:
                async with httpx.AsyncClient(base_url=base, timeout=30.0) as client:
                    await client.post("/api/v1/admin/restore", headers=headers)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m loadtest.run", description="read-path load test")
    parser.add_argument("--base", default=os.getenv("APP_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--levels", default="10,20,50")
    parser.add_argument("--duration", type=float, default=30.0)
    parser.add_argument("--out", type=Path, default=Path("loadtest/results/results.json"))
    parser.add_argument("--fallback", action="store_true", help="bonus rerun with intelligence disabled")
    parser.add_argument("--markdown", type=Path, help="also print the table, and write it to this file's marker block")
    parser.add_argument("--render", type=Path, metavar="RESULTS_JSON",
                        help="no test: render an existing results.json into --markdown")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # Windows consoles default to a legacy codepage
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    if args.render:
        result = json.loads(args.render.read_text(encoding="utf-8"))
    else:
        result = asyncio.run(main_async(args))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    table = markdown(result)
    print(table)
    if args.markdown:
        write_table(args.markdown, table, result)
    return 0


START, END = "<!-- results:start -->", "<!-- results:end -->"


def write_table(path: Path, table: str, result: dict) -> None:
    """Replace the block between the result markers in the doc (keeps the prose)."""
    block = (f"{START}\nRun at {result['generated_at']} against `{result['base']}`, "
             f"{result['duration_s']:.0f} s per level, {result['client']}.\n\n{table}{END}")
    text = path.read_text(encoding="utf-8") if path.exists() else f"# Load test\n\n{START}\n{END}\n"
    if START in text and END in text:
        text = text[:text.index(START)] + block + text[text.index(END) + len(END):]
    else:
        text += "\n" + block + "\n"
    path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())

"""Command-line client for the running app (B-11, ARCHITECTURE.md §5.1, §14.2).

This is a thin **HTTP client**: the snapshot lives in the server process, so the
CLI never imports ingest or engine code (its DB writes would never reach the
server's memory). It talks to `APP_URL` (default http://127.0.0.1:8000) and
sends `X-Admin-Token` from env `ADMIN_TOKEN` where an endpoint needs it.

    python -m app.cli ingest <path>     upload a CSV/JSON file
    python -m app.cli replay <a|b|c|d|e>
    python -m app.cli reset             (admin)
    python -m app.cli clock [<iso>]     read, or move forward
    python -m app.cli health
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

TIMEOUT = 60.0


def _base() -> str:
    return os.getenv("APP_URL", "http://127.0.0.1:8000").rstrip("/")


def _admin_headers() -> dict[str, str]:
    token = os.getenv("ADMIN_TOKEN")
    return {"X-Admin-Token": token} if token else {}


def _show(response: httpx.Response) -> int:
    try:
        body = response.json()
    except ValueError:
        body = {"status": response.status_code, "text": response.text[:500]}
    print(json.dumps(body, indent=2, ensure_ascii=False))
    return 0 if response.is_success else 1


def _summary_ingest(response: httpx.Response) -> int:
    if not response.is_success:
        return _show(response)
    r = response.json()
    print(f"{r['file']} · detected: {r.get('entity')} · {r['accepted']} accepted · "
          f"{r['unchanged']} unchanged · {r['rejected']} rejected")
    for reject in r.get("rejects", []):
        print(f"  row {reject['row_no']:>3}  {reject.get('field') or '-':<24} {reject['reason']}")
    if r.get("error"):
        print(f"  error: {r['error']}")
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles default to a legacy codepage
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(prog="python -m app.cli", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_ingest = sub.add_parser("ingest", help="upload a CSV/JSON file")
    p_ingest.add_argument("path", type=Path)
    p_replay = sub.add_parser("replay", help="replay a scenario")
    p_replay.add_argument("scenario", choices=list("abcde"))
    sub.add_parser("reset", help="back to the seeded baseline (admin)")
    p_clock = sub.add_parser("clock", help="read or advance the simulated clock")
    p_clock.add_argument("as_of", nargs="?")
    sub.add_parser("health", help="GET /health")
    args = parser.parse_args(argv)

    try:
        with httpx.Client(base_url=_base(), timeout=TIMEOUT) as client:
            if args.command == "ingest":
                if not args.path.is_file():
                    print(f"no such file: {args.path}", file=sys.stderr)
                    return 2
                with args.path.open("rb") as handle:
                    response = client.post("/api/v1/ingest/upload",
                                           files={"file": (args.path.name, handle)})
                return _summary_ingest(response)
            if args.command == "replay":
                return _show(client.post(f"/api/v1/scenarios/{args.scenario}/replay"))
            if args.command == "reset":
                return _show(client.post("/api/v1/admin/reset", headers=_admin_headers()))
            if args.command == "clock":
                if args.as_of:
                    return _show(client.post("/api/v1/clock", json={"as_of": args.as_of}))
                return _show(client.get("/api/v1/clock"))
            return _show(client.get("/health"))
    except httpx.HTTPError as exc:
        print(f"cannot reach {_base()}: {type(exc).__name__}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    raise SystemExit(main())

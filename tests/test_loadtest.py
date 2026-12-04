"""loadtest/run.py: render mode never touches the network and keeps the doc prose (B-16)."""
import json

from loadtest import run


def _result():
    lvl = {"concurrency": 10, "requests": 100, "errors": 0, "error_pct": 0.0, "rps": 50.0,
           "p50_ms": 5.0, "p95_ms": 12.0, "p99_ms": 20.0, "max_ms": 30.0}
    return {"generated_at": "2026-12-04T00:00:00Z", "base": "http://app:8000", "duration_s": 30,
            "mix": {"queue": 0.9, "dma": 0.1}, "target_p95_ms": 300, "target_error_pct": 1.0,
            "client": "httpx", "levels": [lvl], "fallback": {"levels": [dict(lvl, p95_ms=400.0)]}}


def test_render_writes_marker_block_without_running(tmp_path, monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError("render must not run a test")
    monkeypatch.setattr(run, "main_async", boom)
    src = tmp_path / "results.json"
    src.write_text(json.dumps(_result()), encoding="utf-8")
    doc = tmp_path / "LOADTEST.md"
    doc.write_text("intro\n<!-- results:start -->\nNot run yet.\n<!-- results:end -->\noutro\n", encoding="utf-8")
    out = tmp_path / "untouched.json"
    assert run.main(["--render", str(src), "--markdown", str(doc), "--out", str(out)]) == 0
    text = doc.read_text(encoding="utf-8")
    assert text.startswith("intro\n") and text.rstrip().endswith("outro")
    assert "Not run yet." not in text and "| normal | 10 |" in text
    assert "| fallback | 10 |" in text and "**no**" in text  # a missed target is reported, not hidden
    assert not out.exists()

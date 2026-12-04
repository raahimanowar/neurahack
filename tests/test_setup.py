"""B-01 checks: repo skeleton, Docker/deploy files and hygiene rules."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

REQUIRED = [
    "Dockerfile",
    "docker-compose.yml",
    "Makefile",
    "requirements.txt",
    ".env.example",
    ".gitignore",
    ".gitattributes",
    ".dockerignore",
    "app/__init__.py",
    "app/main.py",
    "web/.gitkeep",
    "loadtest/__init__.py",
]


def _read(name: str) -> str:
    return (ROOT / name).read_text(encoding="utf-8")


def test_required_files_exist():
    missing = [name for name in REQUIRED if not (ROOT / name).is_file()]
    assert not missing, f"missing B-01 files: {missing}"


def test_dockerfile_builds_a_non_root_offline_service():
    text = _read("Dockerfile")
    assert "FROM python:3.12-slim" in text
    for directive in ("COPY requirements.txt", "COPY app/", "COPY web/", "COPY loadtest/",
                      "COPY tests/", "COPY eval/"):
        assert directive in text
    assert "USER app" in text
    assert "EXPOSE 8000" in text
    assert "HEALTHCHECK" in text
    assert "--workers\", \"1" in text


def test_compose_mounts_data_pack_read_only_and_uses_named_volume():
    text = _read("docker-compose.yml")
    assert "env_file: .env" in text
    assert "./Data_Pack/Data_Pack:/data_pack:ro" in text
    assert "app_data:/var/lib/neurahack" in text
    assert "profiles: [\"observe\"]" in text
    assert "profiles: [\"test\"]" in text
    assert "service_healthy" in text


def test_gitignore_keeps_secrets_databases_and_results_out():
    text = _read(".gitignore").splitlines()
    patterns = {line.strip() for line in text if line.strip() and not line.startswith("#")}
    for pattern in (".env", "*.db", "loadtest/results/"):
        assert pattern in patterns


def test_gitattributes_enforces_lf():
    text = _read(".gitattributes")
    assert "* text=auto eol=lf" in text
    for pattern in ("*.sh", "Makefile", "*.py"):
        assert f"{pattern} text eol=lf" in text


def test_env_example_has_all_runtime_keys():
    text = _read(".env.example")
    for key in (
        "APP_BIND=",
        "APP_PORT=",
        "AS_OF=",
        "SEED_ON_START=",
        "LOG_LEVEL=",
        "ADMIN_TOKEN=",
        "GRAFANA_ADMIN_PASSWORD=",
    ):
        assert key in text
    assert "STALE_AFTER_MIN=" in text


def test_makefile_has_all_runbook_targets_and_token_chain():
    text = _read("Makefile")
    for target in (
        "env:", "up:", "health:", "logs:", "reset:", "replay-a:", "replay-b:",
        "replay-c:", "replay-d:", "replay-e:", "invalid:", "test:", "loadtest:",
        "observe:", "down:", "clean:",
    ):
        assert target in text
    assert "docker compose up -d --build" in text
    assert "pytest -q $(PYTEST_K)" in text
    for fallback in ("openssl rand -hex 16", "python3 -c 'import secrets", "od -An -tx1 -N16 /dev/urandom"):
        assert fallback in text
    # Negative case: an existing .env must never be overwritten by make env.
    assert "if [ ! -f .env ]" in text


def test_requirements_are_pinned():
    text = _read("requirements.txt")
    for package in (
        "fastapi==", "uvicorn[standard]==", "pydantic==", "jsonschema==",
        "numpy==", "pandas==", "scikit-learn==", "prometheus-client==",
        "python-multipart==", "httpx==", "pytest==",
    ):
        assert package in text
    assert "==" in text and ".*" in text


def test_health_endpoint_responds(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from app.db import conn as db
    import app.fixtures as fixtures

    from app.main import app

    path = tmp_path / "clock.db"
    monkeypatch.setenv("DB_PATH", str(path))
    monkeypatch.setattr(fixtures, "ENGINE_FIXTURE", "fresh")
    own = db.connect(path)
    try:
        db.init_db(own)
    finally:
        own.close()
    response = TestClient(app).get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"
    assert response.json()["mode"] == "normal"


def test_unknown_path_is_a_clean_404():
    """T4 negative case: no crash, no stack trace, no high confidence."""
    from fastapi.testclient import TestClient

    from app.main import app

    response = TestClient(app).get("/definitely-not-a-route")
    assert response.status_code == 404
    assert "auto_dispatch" not in response.text

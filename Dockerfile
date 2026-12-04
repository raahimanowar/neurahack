FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1     PYTHONPATH=/srv

WORKDIR /srv
RUN useradd --create-home --uid 1000 app \
 && mkdir -p /var/lib/neurahack && chown app:app /var/lib/neurahack

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY app/ ./app/
COPY web/ ./web/
COPY loadtest/ ./loadtest/
COPY tests/ ./tests/
COPY eval/ ./eval/
# repo-root build files, so `make test` can run tests/test_setup.py inside the container
# (none holds a secret: .env stays excluded by .dockerignore)
COPY Dockerfile docker-compose.yml Makefile .env.example .gitignore .gitattributes .dockerignore ./

USER app
EXPOSE 8000

HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]

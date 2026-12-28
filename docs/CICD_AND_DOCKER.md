# CI/CD Pipeline & Docker Guide

## 1. Single Full-Stack CI/CD Pipeline

Defined in [`.github/workflows/ci-cd.yml`](../.github/workflows/ci-cd.yml). One unified workflow validates, builds, smoke-tests, publishes, and gates production deployment for both backend and frontend.

```mermaid
flowchart LR
    S["1. secret-hygiene"] --> D["4. docker-build-and-smoke"]
    B["2. backend-ci<br/>(compileall, pytest, cli_runner)"] --> D
    F["3. frontend-ci<br/>(npm ci, tsc, vite build)"] --> D
    D -->|"push to main"| P["5. publish-images<br/>(GHCR backend + frontend)"]
    P -->|"push to main"| DEP["6. deploy<br/>(production env gate)"]
```

### Pipeline Stages

| Job | Runs On | Checks / Actions |
| --- | --- | --- |
| `secret-hygiene` | All triggers | Fails if `.env` files are tracked or secret patterns (`sk-`, `AKIA`, private keys) appear in source, docs, or traces |
| `backend-ci` | All triggers | Python 3.11 + pip cache, `pip install -r requirements.txt`, `python -m compileall`, `pytest -v`, `python cli_runner.py`, JSON validation of `traces/trace_*.json`, uploads trace artifacts (14 days) |
| `frontend-ci` | All triggers | Node 20 + npm cache, `npm ci`, `npx tsc --noEmit`, `npm run build` (`VITE_API_URL=""`), uploads `dist/` artifact (14 days) |
| `docker-build-and-smoke` | Needs 1, 2, 3 | Validates `docker compose config`, builds backend & frontend images, boots full 3-service stack (`--wait`), runs live HTTP smoke tests (direct health, nginx `/healthz`, SPA HTML, proxied `/api/tasks` POST→GET→PATCH, graceful `503` on `/api/agent/chat`), dumps logs on failure, always tears down with `-v` |
| `publish-images` | `push` to `main` | Authenticates to `ghcr.io` with `GITHUB_TOKEN`, builds & pushes `backend` and `frontend` images tagged with `<sha>` and `latest` using GitHub Actions layer caching |
| `deploy` | `push` to `main` | Protected by GitHub `production` environment; posts release metadata to `DEPLOY_WEBHOOK_URL` secret when configured |

### Required / Optional GitHub Configuration
- **Zero secrets required** for CI (`secret-hygiene`, `backend-ci`, `frontend-ci`, `docker-build-and-smoke`) and GHCR publishing (`GITHUB_TOKEN` is automatic).
- **Optional:** Set `DEPLOY_WEBHOOK_URL` in the `production` GitHub Environment to trigger automated deployments after image publish.

## 2. Docker Architecture

### Services (`docker-compose.yml`)

| Service | Base Image | Internal Port | Default Host Port | Env Override | Healthcheck |
| --- | --- | --- | --- | --- | --- |
| `db` | `postgres:16-alpine` | `5432` | `5432` | `POSTGRES_PORT` | `pg_isready` |
| `backend` | `python:3.11-slim` (non-root `appuser`) | `8000` | `8000` | `BACKEND_PORT` | Python `urllib` → `/api/health` |
| `frontend` | `node:20-alpine` → `nginx:1.27-alpine` | `80` | `5173` | `FRONTEND_PORT` | `wget` → `/healthz` |

### Key Design Choices
- **Non-root backend execution:** Runs as dedicated `appuser` with write ownership only on `/app` and `/traces`.
- **Multi-stage frontend build:** Only compiled static assets (`dist/`) and `nginx.conf` ship in the runtime image.
- **Same-origin API proxy:** `frontend/nginx.conf` proxies `/api/*` to `http://backend:8000/api/*` so the browser never needs hardcoded backend hosts or cross-origin workarounds inside Docker.
- **Persistent volumes:** `pgdata` preserves PostgreSQL data across restarts; `./traces:/traces` exposes generated JSON trace files on the host.
- **Optional `.env`:** `env_file` uses `required: false`, so the stack boots cleanly even before an `OPENAI_API_KEY` is supplied.

## 3. Common Docker Commands

```bash
# Build and start full stack on default ports (5173, 8000, 5432)
docker compose up -d --build --wait

# Run with alternate host ports (avoids conflicts with other local stacks)
POSTGRES_PORT=5444 BACKEND_PORT=8004 FRONTEND_PORT=5175 docker compose up -d --build --wait

# Run backend tests inside the built container
docker compose run --rm --no-deps backend pytest -v

# Run deterministic CLI runner and write traces to host ./traces
docker compose run --rm --no-deps backend python cli_runner.py

# Inspect logs / status
docker compose ps
docker compose logs -f backend

# Stop and remove containers (keep DB volume)
docker compose down

# Stop and wipe DB volume cleanly
docker compose down -v --remove-orphans
```

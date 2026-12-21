# Deploying Fieldwise

Fieldwise is four parts: PostgreSQL, the API, a worker, and the workbench (static files). The repository builds two container images. CI builds both and starts the whole stack on every pull request (`images` job in `.github/workflows/pr.yml`), so the steps below are checked, not just written.

## On one machine

```bash
export FIELDWISE_GEMINI_API_KEY=...        # from your shell; never commit it
docker compose up --build
# open http://localhost:8080
```

The API runs the migrations when it starts. The database starts empty: upload a page from the workbench, or seed demo data with `uv run python -m evals.seed_demo` from `apps/api` against the compose database. The seeder needs the development tools and the dataset cache, so it runs on your machine, not in a container.

## On hosted services

Any host that runs a container and offers PostgreSQL 16 or later works. Free tiers change often, so check current limits before choosing; the requirements are:

| Part | Needs | Notes |
|---|---|---|
| PostgreSQL | 16 or later | A managed database. Its URL is a secret. |
| API | The `apps/api` image, port `$PORT` or 8000 | Runs migrations on start. |
| Worker | The same image, command `python -m fieldwise.jobs` | Or set `FIELDWISE_WORKER_ENABLED=true` on a single API instance instead. |
| Workbench | The `apps/web` image, or `npm run build` output on any static host | With a static host, build with `VITE_API_URL=https://<api host>` and add that origin to `FIELDWISE_CORS_ORIGINS`. |
| Page images | A persistent disk at `/data/pages` | Without one, images are lost on restart. An object-store adapter behind `FileStore` is the alternative. |

### Settings

| Variable | Required | Meaning |
|---|---|---|
| `FIELDWISE_DATABASE_URL` | yes | `postgresql+asyncpg://user:password@host:5432/db`. Secret. |
| `FIELDWISE_GEMINI_API_KEY` | for uploads | The model key. Secret. Without it the app runs and uploads fail with "no model key configured". |
| `FIELDWISE_ADMIN_TOKEN` | recommended in public | When set, uploads and webhooks need `Authorization: Bearer <token>`. Secret. |
| `FIELDWISE_ENV` | no | `production` (image default) requires `https` webhook URLs with public hosts. |
| `FIELDWISE_CORS_ORIGINS` | if the workbench is on another origin | JSON list, e.g. `["https://fieldwise.example"]`. |
| `FIELDWISE_OCR_ENGINE` | no | `rapidocr` (default, included in the image) or `none`. |
| `FIELDWISE_MAX_UPLOAD_BYTES` | no | Default 8 MB. |

Set secrets in the host's secret settings, never in files in this repository.

### Checklist before making it public

- [ ] `FIELDWISE_ADMIN_TOKEN` set, so strangers cannot spend the model quota.
- [ ] The workbench origin in `FIELDWISE_CORS_ORIGINS`, and nothing else.
- [ ] Persistent storage for page images, or accept losing them on restart.
- [ ] `GET /health` answers through the public URL; an upload goes from "Queued" to fields.
- [ ] The model provider's quota and billing alerts set.

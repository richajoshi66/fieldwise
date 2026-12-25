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
| Page images | A persistent disk at `/data/pages`, or `FIELDWISE_FILE_STORE=database` | Without either, images are lost on restart. The database store keeps them in a `page_images` table (about 200 KB a page). |

### Settings

| Variable | Required | Meaning |
|---|---|---|
| `FIELDWISE_DATABASE_URL` | yes | `postgresql+asyncpg://user:password@host:5432/db`. A provider's `postgresql://…?sslmode=require&channel_binding=require` URL is accepted as printed and rewritten for the async driver. Secret. |
| `FIELDWISE_GEMINI_API_KEY` | for uploads | The model key. Secret. Without it the app runs and uploads fail with "no model key configured". |
| `FIELDWISE_ADMIN_TOKEN` | recommended in public | When set, uploads and webhooks need `Authorization: Bearer <token>`. Secret. |
| `FIELDWISE_ENV` | no | `production` (image default) requires `https` webhook URLs with public hosts. |
| `FIELDWISE_CORS_ORIGINS` | if the workbench is on another origin | JSON list, e.g. `["https://fieldwise.example"]`. |
| `FIELDWISE_FILE_STORE` | no | `local` (default, a folder at `FIELDWISE_STORAGE_DIR`) or `database`. |
| `FIELDWISE_WORKER_ENABLED` | with one instance | `true` runs the job and webhook worker inside the API process. |
| `FIELDWISE_OCR_ENGINE` | no | `rapidocr` (default, included in the image) or `none`. |
| `FIELDWISE_MAX_UPLOAD_BYTES` | no | Default 8 MB. |

Set secrets in the host's secret settings, never in files in this repository.

## Published images (GitHub Container Registry)

Every commit on `main` that passes CI is published as two private images:

| Image | What |
|---|---|
| `ghcr.io/richajoshi66/fieldwise-api` | API and worker (the command chooses) |
| `ghcr.io/richajoshi66/fieldwise-web` | Workbench behind nginx |

Each has two tags: `sha-<short commit>`, which never changes and is what deploys and rollbacks should use, and `latest`.

**How they are published** (`.github/workflows/publish.yml`): the workflow starts when the `pr` workflow finishes on `main`. It goes on only if every CI job passed, and it builds the commit CI tested. It scans each image with Trivy and stops on any critical vulnerability that has a fix available, then pushes with an SBOM (the list of every package inside) and build provenance (which commit and workflow built it) attached. Pushing uses the workflow's own short-lived `GITHUB_TOKEN`, so no personal token is stored anywhere.

**Who can see them.** New packages on GHCR are private. The `org.opencontainers.image.source` label links each image to this repository, so it shares the repository's access: people who can read the repository can pull, and nobody else can. Keep the package visibility on **Private** under the repository's **Packages** settings.

**Pull them on your machine:**

1. On GitHub: **Settings → Developer settings → Personal access tokens → Tokens (classic)**. Create a token with only `read:packages` and a short expiry.
2. In your terminal, typing the token when asked (it is not saved in your shell history):

   ```bash
   docker login ghcr.io -u <github username>
   ```

3. Run the published stack, latest or a pinned version:

   ```bash
   docker compose pull && docker compose up                 # latest
   FIELDWISE_TAG=sha-06db30c docker compose up              # one exact version
   ```

`docker compose up --build` still builds from source and needs no login.

**Inspect what is inside an image:**

```bash
docker buildx imagetools inspect ghcr.io/richajoshi66/fieldwise-api:latest --format '{{ json .SBOM }}'
docker buildx imagetools inspect ghcr.io/richajoshi66/fieldwise-api:latest --format '{{ json .Provenance }}'
```

**In an organisation:** set `FIELDWISE_REGISTRY=ghcr.io/<org>` and give teams access to the packages, not individual people. People pull; only CI pushes, from protected `main`. Servers pull with a bot account's read-only token or from an internal mirror, never with a person's token.

## Free hosting: Neon and Render

This is the setup the public demo runs on, and it costs nothing. Neither service asks for a card on its free plan.

| Part | Where | Free-plan limits that matter |
|---|---|---|
| PostgreSQL | [Neon](https://neon.com/docs/introduction/free-plan) | 1 GB storage and 100 compute-hours a month per project; suspends after 5 minutes idle and wakes on the next query. |
| API and worker | [Render](https://render.com/docs/free) web service, Docker | 512 MB memory (the API peaks near 270 MB with OCR loaded); sleeps after 15 minutes without traffic and takes about a minute to wake; no persistent disk. |
| Workbench | Render static site | Served from a CDN; does not sleep. |

Why these: they are the free tiers that run a Docker image and a real PostgreSQL without expiring. Render's own free database is deleted after 30 days, so the database lives on Neon. The missing disk is why page images go into PostgreSQL (`FIELDWISE_FILE_STORE=database`), and the single instance is why the worker runs inside the API process. The cost of free: the first request after a quiet spell waits for the API to wake, and a page uploaded just before it sleeps is read when it next wakes.

### 1. Database (Neon)

1. Sign in at [neon.com](https://neon.com) with GitHub and create a project (PostgreSQL 17 or later, the region nearest the Render region you will pick).
2. Under **Connect**, turn **Connection pooling off** and copy the connection string. One long-lived app with a small connection pool does not need the pooler, and the direct endpoint avoids its limits on prepared statements.
3. Keep the string out of the repository and out of chat. It goes into Render's dashboard (step 2) and, for seeding, into one shell command (step 4).

### 2. API and workbench (Render)

1. Sign in at [render.com](https://render.com) with GitHub and allow it to read the `fieldwise` repository.
2. **New → Blueprint**, pick the repository. Render reads [`render.yaml`](../render.yaml) and proposes `fieldwise-api` and `fieldwise-web`.
3. Fill the values it asks for:

   | Service | Variable | Value |
   |---|---|---|
   | fieldwise-api | `FIELDWISE_DATABASE_URL` | the Neon connection string |
   | fieldwise-api | `FIELDWISE_GEMINI_API_KEY` | your Gemini key |
   | fieldwise-api | `FIELDWISE_ADMIN_TOKEN` | a long random string, e.g. from `python -c "import secrets; print(secrets.token_urlsafe(32))"` |
   | fieldwise-api | `FIELDWISE_CORS_ORIGINS` | `["https://fieldwise-web.onrender.com"]` (the workbench URL Render shows) |
   | fieldwise-web | `VITE_API_URL` | `https://fieldwise-api.onrender.com` (the API URL Render shows) |

   If Render gives the services different URLs, set the two URL values to match and redeploy the workbench (its API URL is fixed at build time).
4. Apply. The API image builds, runs the migrations against Neon, and starts. `https://<api>/health` answers `{"status":"ok",…}` when it is up.

### 3. Check it

- Open the workbench URL. The queue is empty until you upload or seed.
- Press **U**, choose a receipt or invoice image, and enter the admin token when asked. The page shows "Queued", then "Reading", then fields.
- The **Models** page shows the committed comparison.

### 4. Seed demo data (optional)

The seeder reads the datasets cached on your machine, so it runs locally and writes to Neon directly:

```bash
cd apps/api
FIELDWISE_DATABASE_URL='<neon connection string>' FIELDWISE_FILE_STORE=database \
  uv run python -m evals.seed_demo --source freight --limit 50
```

Type the URL into your own terminal; do not save it in `.env` or shell history files you share. Pages are stored in the `page_images` table, so the deployed API serves them.

### Checklist before making it public

- [ ] `FIELDWISE_ADMIN_TOKEN` set, so strangers cannot spend the model quota.
- [ ] The workbench origin in `FIELDWISE_CORS_ORIGINS`, and nothing else.
- [ ] Persistent storage for page images (a disk, or `FIELDWISE_FILE_STORE=database`).
- [ ] `GET /health` answers through the public URL; an upload goes from "Queued" to fields.
- [ ] The model provider's quota and billing alerts set.

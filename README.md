---
title: NL2SQL Data Analytics
emoji: 📊
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
---

# Crucible: Natural Language Data & SQL Analytics

Upload a CSV, Excel or SQLite file, ask questions in plain English, and get the generated SQL,
a data-grounded answer, a sortable/searchable table and interactive charts.

Stack: **FastAPI + SQLite + pandas** (backend), **React + Vite + Recharts** (frontend),
**Google Gemini** via the official `google-genai` SDK. In production a single container runs
FastAPI, which serves both the `/api/*` endpoints and the built React app on port 7860.

## Project structure

```
.
├── README.md                  # also the Hugging Face Space config (YAML header above)
├── Dockerfile                 # multi-stage: build React, then Python runtime
├── .dockerignore
├── .gitignore
├── .env.example
├── backend/
│   ├── requirements.txt
│   └── app/
│       ├── config.py          # settings, writable SQLITE_DIR, FRONTEND_DIST
│       ├── main.py            # /api routes, CORS, static + SPA fallback (registered last)
│       ├── models.py
│       └── services/
│           ├── db_manager.py  # upload validation, ingestion, schema, read-only execution
│           ├── sql_guard.py   # read-only SQL validator
│           └── gemini_service.py
└── frontend/
    ├── package.json  package-lock.json  vite.config.js  index.html
    └── src/ (App.jsx, api/client.js, components/*, styles/app.css, utils/sampleData.js)
```

## Deploy on Hugging Face Spaces (Docker)

1. Create a new Space, choose **Docker** as the SDK (a blank template is fine).
2. Push this repository to the Space (the root `README.md` already contains the required header).
3. In **Settings > Variables and secrets**, add a secret named `GEMINI_API_KEY`.
   Optionally add variables such as `GEMINI_PRIMARY_MODEL`, `GEMINI_FALLBACK_MODEL`, `MAX_UPLOAD_MB`.
4. The Space builds the image and starts `uvicorn` on `0.0.0.0:7860`.

Notes:
- The image runs as non-root user `user` (UID 1000). Session databases and temporary uploads live in
  `SQLITE_DIR` (`/tmp/nl2sql`), which is writable and **ephemeral**: data is lost when the Space
  restarts, and idle workspaces are deleted after `WORKSPACE_TTL_HOURS`. If the configured directory
  is ever unwritable, the app falls back to a fresh temp directory.
- The frontend calls relative `/api/...` URLs, so no CORS setup is needed in production.
- Interactive API docs remain available at `/docs` (and `/openapi.json`). To hide them, create
  `FastAPI(..., docs_url=None, redoc_url=None, openapi_url=None)` in `backend/app/main.py`.

Build and run the same image locally:

```bash
docker build -t nl2sql .
docker run --rm -p 7860:7860 -e GEMINI_API_KEY=your_key nl2sql
# open http://localhost:7860
```

## Local development

Prerequisites: Python 3.10+, Node.js 18+ (20 recommended), and a free Gemini key from
https://aistudio.google.com/apikey.

```bash
cp .env.example .env            # set GEMINI_API_KEY
```

**Terminal 1: backend (port 8000)**

```bash
cd backend
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

**Terminal 2: frontend (port 5173)**

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:5173. Vite proxies `/api` to `http://localhost:8000`, so the frontend uses the
same relative URLs as production. Overrides:

| Variable | Where | Purpose |
|---|---|---|
| `VITE_PROXY_TARGET` | frontend env | Dev proxy target if the backend is not on `localhost:8000` |
| `VITE_API_BASE_URL` | frontend env (build time) | Call a separate backend directly instead of same-origin |

**Production-style run without Docker:** `cd frontend && npm run build`, then start the backend; it
serves `frontend/dist` automatically at http://localhost:8000.

## Configuration

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | none | Required |
| `GEMINI_PRIMARY_MODEL` | `gemini-3.8-flash` | First model tried |
| `GEMINI_FALLBACK_MODEL` | `gemini-3.5-flash-lite` | Used on 429/5xx/unknown model |
| `MAX_UPLOAD_MB` | `25` | Upload size limit |
| `MAX_RESULT_ROWS` | `1000` | Rows returned per query |
| `QUERY_TIMEOUT_SECONDS` | `10` | Stops runaway queries |
| `SQLITE_DIR` | `<temp>/nl2sql` | Writable dir for session DBs and temp uploads |
| `WORKSPACE_TTL_HOURS` | `24` | Idle workspaces are deleted |
| `FRONTEND_DIST` | `<repo>/frontend/dist` | Built frontend served by FastAPI |
| `CORS_ORIGINS` | localhost dev origins | Extra allowed browser origins |

## API summary

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status, models, limits |
| POST | `/api/upload` | Upload file, returns workspace + schema |
| GET | `/api/workspaces/{id}/schema` | Tables, columns, types, sample rows |
| GET | `/api/workspaces/{id}/tables/{table}/preview` | First N rows of a table |
| POST | `/api/query` | `{workspace_id, question}` returns SQL, answer, columns, rows |
| DELETE | `/api/workspaces/{id}` | Delete a workspace |

## How it stays safe

1. **Upload checks**: extension allow-list, streamed size limit, magic-byte check, and the temporary
   upload is always deleted.
2. **Name sanitizing**: CSV/Excel table and column names become unique snake_case identifiers.
3. **SQL guard**: a single `SELECT`/`WITH` statement only; write, DDL and admin keywords are rejected.
4. **Database-level enforcement**: read-only connection, `query_only`, a SQLite authorizer allowing
   reads only, and a query time limit.
5. **Grounded answers**: the written answer is generated only from the returned rows.
6. **One retry**: a failing query is sent back to Gemini once with the error.

## Free-tier rate limits

Each question costs two Gemini calls (SQL, then the answer), plus one on a retry. On 429/5xx/404 the
backend tries the fallback model; if both are limited you get a clear message, so wait about a minute.

## Example prompts

- How many rows are in the table?
- Show total revenue by region, highest first
- What is the average order value per month?
- Which 5 customers spent the most?

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Cannot reach the backend" (local) | Start uvicorn on port 8000, or set `VITE_PROXY_TARGET` |
| Blank page / JSON "Frontend build not found" from the backend | Run `npm run build` in `frontend/` (not needed with Docker) |
| Header shows "API key missing" | Set `GEMINI_API_KEY` in `.env` (local) or as a Space secret |
| "rejected the API key" | Regenerate the key in AI Studio and update it |
| "model was not found" | Check `GEMINI_PRIMARY_MODEL` / `GEMINI_FALLBACK_MODEL` |
| "rate limit reached" | Wait a minute; free tier is limited per minute and per day |
| "Workspace not found or expired" | Space restarted or TTL passed; upload the file again |
| `.xls` upload fails | Ensure `xlrd` is installed (`pip install -r requirements.txt`) |
| Space stuck on "Building" | Check the build logs; confirm `sdk: docker` and `app_port: 7860` in this README header |

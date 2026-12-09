# Deploy: API on Render, web app on Vercel

## 1. API (Render Blueprint)
1. Render dashboard → **New** → **Blueprint** → connect this repository. It reads `render.yaml`.
2. When asked for environment values:

| Key | Value |
|---|---|
| `APP_ENV` | `demo` (see Modes below; `prod` or `production` will refuse the demo settings) |
| `DEMO_TODAY` | `2026-12-08` |
| `IDENTITY_ENC_KEY` | output of `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `DATABASE_URL` | leave empty at first (SQLite, reset on every restart), or a Postgres URL (step 4) |
| `ALLOWED_ORIGINS` | the Vercel URL from step 2 (set it afterwards) |
| `LLM_PROVIDER` | `none`, `anthropic` or `openai_compat`, with the matching key |
| `VOICE_PROVIDER_ORDER` | `gnani,sarvam,browser,mock` |
| `GNANI_API_KEY`, `SARVAM_API_KEY` | optional; see [INTEGRATIONS](INTEGRATIONS.md) |

`JWT_SECRET` is generated. Blank values fall back to the built-in defaults.
3. **Apply**, wait for the build, open `https://<api>.onrender.com/ready` and check `"ready": true`.

## 2. Web app (Vercel)
1. **Add New → Project** → import the repository.
2. **Root Directory:** `frontend`. Framework preset: **Vite** (`vercel.json` sets build and rewrites).
3. Environment variable `VITE_API_BASE_URL` = `https://<api>.onrender.com` (no trailing slash).
4. **Deploy**.

## 3. CORS
Back in Render set `ALLOWED_ORIGINS` = `https://<app>.vercel.app` (exact origin, no slash) and redeploy.

## 4. Postgres (optional)
Create a database on Neon or Render, copy its connection string into `DATABASE_URL` (`postgres://` forms are accepted).
Tables are created and seeded on startup.
For a pooled connection string (host containing `-pooler`) prepared statements are turned off automatically;
otherwise set `DB_DISABLE_PREPARED=true` if your pooler needs it. This has not been tried against a live pooler.

## 5. Check
```
python scripts/smoke_test.py https://<api>.onrender.com
```
Then open the web app, log in once as `aww-07` while online (this caches data for offline use), and put the live URLs in the README.

## Modes
| `APP_ENV` | Behaviour |
|---|---|
| `dev`, `demo` | Demo sign-in, data reset and failure switches are available while `DEMO_MODE=true` |
| `production` | The API will not start unless `JWT_SECRET` is at least 32 random bytes, `IDENTITY_ENC_KEY` is set, `DEMO_MODE=false`, `ALLOWED_ORIGINS` has no `*` or localhost, and any LLM provider is confirmed with `ALLOW_EXTERNAL_LLM=true` |

Production mode has no sign-in method yet, because the demo sign-in is switched off there. Use `demo` for the
hosted demonstration.

## Voice on a phone from your laptop
Browsers allow the microphone only on `https` or `localhost`. With the API running:

```powershell
cd frontend; $env:DEV_HTTPS = "1"; npm run dev
```

Open `https://<laptop-ip>:5173` on a phone on the same network and accept the self-signed certificate warning
once. Use this only on a network you trust.

## Startup and readiness
The build command also writes the demo database (`python -m poshan.core.seed --prebuild`), so a restart with
SQLite does not seed again. A service that was not created from `render.yaml` needs the same build command set in
its settings. A hosted database is never touched at build time. The data is seeded at startup if the file is
missing or does not match the seed, schema, model, identity key or `DEMO_TODAY`.

The port opens first; connecting, model loading and seeding follow in the background. `/health` answers 200 as
soon as the server listens. `/ready` answers 503 (with the current step) and API calls answer 503 with
`Retry-After` until seeding finishes. A database that cannot be reached is logged and retried.

Measured on a laptop with the process capped at a tenth of one CPU and SQLite: listening after about 36 s, ready
after about 4.5 minutes; uncapped, about 4 s and 7 s. Peak memory 171 MB. Seeding sends about 8,500 statements,
so put the database in the same region as the API. Those ready times are for seeding at startup. Seeding against a Postgres server has not been tested.

## Demo day
The free plan sleeps when idle. Open `/ready` and the app 10 minutes before, or switch `plan` to `starter`.
Reset demo data from **Responsible AI → Reset demo data** (admin).

## Troubleshooting
| Symptom | Fix |
|---|---|
| Browser shows CORS errors | `ALLOWED_ORIGINS` must equal the web origin exactly |
| App loads but login fails | `VITE_API_BASE_URL` missing; set it and redeploy Vercel |
| API build fails on the Python version | change `PYTHON_VERSION` in `render.yaml` and `backend/.python-version` to an available 3.12 release |

The pinned Python version and these steps have not been run on Render or Vercel yet.

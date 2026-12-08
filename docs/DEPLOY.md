# Deploy: API on Render, web app on Vercel

## 1. API (Render Blueprint)
1. Render dashboard → **New** → **Blueprint** → connect this repository. It reads `render.yaml`.
2. When asked for environment values:

| Key | Value |
|---|---|
| `APP_ENV` | `prod` |
| `DEMO_TODAY` | `2026-12-08` |
| `IDENTITY_ENC_KEY` | output of `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `DATABASE_URL` | leave empty at first (SQLite, reset on every restart), or a Postgres URL (step 4) |
| `ALLOWED_ORIGINS` | the Vercel URL from step 2 (set it afterwards) |
| `LLM_PROVIDER` | `none`, `anthropic` or `openai_compat`, with the matching key |
| `VOICE_PROVIDER_ORDER` | `sarvam,bhashini,browser`; add keys if you have them |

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

## 5. Check
```
python scripts/smoke_test.py https://<api>.onrender.com
```
Then open the web app, log in once as `aww-07` while online (this caches data for offline use), and put the live URLs in the README.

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

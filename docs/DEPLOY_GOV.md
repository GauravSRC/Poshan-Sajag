# Production deployment for government use: requirements

**This is a checklist of what a real deployment needs. It has not been built or tested.** The hosted demo on
Render and Vercel is for **synthetic data only**. No real child's data may be entered into it.

## Hosting
- Host the application, database, backups and logs in India, on infrastructure the department approves.
- Postgres, not SQLite. The configuration accepts a `postgres://` URL, including pooled hosts such as Neon, but
  seeding and load have **not** been tested against a Postgres server.
- TLS everywhere; narrow the web content security policy and `ALLOWED_ORIGINS` to the real addresses.

## Start-up guard that already exists
With `APP_ENV=production` the API refuses to start unless `JWT_SECRET` is at least 32 random bytes,
`IDENTITY_ENC_KEY` is set, `DEMO_MODE=false`, no origin is `*` or localhost, and any LLM provider is confirmed
with `ALLOW_EXTERNAL_LLM=true`.

## Missing before real data
- A real sign-in method. Production mode switches the demo PIN sign-in off and nothing replaces it yet.
- Database migrations. A schema change currently drops and reseeds the demo database; never point this version
  at real records.
- Key management and rotation, backups with restore tests, monitoring and a breach procedure.
- Vendor agreements for speech and LLM services, including where audio and text are processed.
- Legal review of [DPDP](DPDP.md), clinical review of thresholds and protocol text, and an independent
  security assessment.

See [known limitations](KNOWN_LIMITATIONS.md) and the [roadmap](ROADMAP.md).

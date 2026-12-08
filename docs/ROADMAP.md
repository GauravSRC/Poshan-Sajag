# Roadmap

Nothing on this page is built.

## Before any pilot
- Real authentication (OTP, short-lived and refresh tokens, offline PIN, device binding).
- Clinical review of thresholds and protocol text, with cited current sources, including the rule for children
  aged 60 to 72 months.
- One registry of every external figure with its source and date, and a check that screens and documents agree
  with it.
- Review of vendor data terms; legal review of [DPDP](DPDP.md); a breach procedure.
- Independent security review and penetration test.
- Test voice with real workers, real phones and real noise.

## Scale
- Database migrations, organisation hierarchy with scoped access, append-only measurement events, safe
  concurrent edits, Postgres row-level security and partitioning.
- Sync protocol with conflict handling and incremental download.
- Background jobs, response compression and caching, step-load and batch benchmarks, a capacity model based on
  measured throughput, shared rate limits across instances.

## Operations
- Containers, a deployment guide for government hosting, backups, monitoring, dependency and secret scanning in
  CI.

## Product
- Follow-up outcomes and whether the child improved; patterns across similar children.
- Centre catchment and linked health facilities.
- Fuller integrity monitoring (see [INTEGRITY](INTEGRITY.md)).
- A usability test kit and presentation material.
- Wider age groups and pregnant women, with their own validated models.

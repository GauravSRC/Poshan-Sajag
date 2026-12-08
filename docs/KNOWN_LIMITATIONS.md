# Known limitations

Read with the [model card](MODEL_CARD.md). All data is synthetic.

## Voice
- Gnani has not been run against the live service.
- No test with a human speaker, background noise or a real phone microphone. Browser tests use a synthetic
  microphone and a mock transcript.
- The phone's own recognition depends on the browser and may need internet.
- A child's name spoken aloud reaches the speech provider.

## Security and privacy
- Sign-in is a demo PIN. No OTP, refresh tokens, device binding or offline PIN.
- PIN lockout, rate limits, failure switches, circuit state and spend estimates are per process and lost on restart.
- The audit chain makes edits and deletions detectable, not impossible. Someone who can rewrite the whole table
  and the head row can forge it; there is no external anchor yet.
- All audit writes pass through one head row, which serialises them. Move to per-centre chains before large scale.
- Retention removes old audit rows from the start of the chain; the oldest remaining row is then taken on trust.
- No break-glass access for officers, no penetration test, no independent security review, no SBOM.
- `npm audit` reports 4 moderate advisories in build-time packages (through the service-worker generator).
- The content security policy allows any HTTPS API address. Narrow it to the real API host after deployment.

## Scale and operations
- One process with SQLite is what was measured. Postgres, the pooled-connection setting and several instances have
  not been load tested.
- No database migrations (a schema change reseeds the demo database), background jobs, statement timeout,
  response compression or caching headers on the API.
- Load-test results depend heavily on the machine: identical code on the same laptop measured a median of about
  50 ms in one session and several seconds in another when the machine was slow. See
  [the latest run](evidence/loadtest.json). The slowest requests are in the seconds even in the good run.
- Render, Vercel and the macOS/Linux start script have not been run.

## Product
- Source schemas, ration records and referral facilities are synthetic or assumed.
- Clinical thresholds and protocol text need review by a qualified person; some protocol sources are marked
  "to verify".
- Accessibility is checked automatically on ten screens only. No tap-target check and no usability testing with
  workers.

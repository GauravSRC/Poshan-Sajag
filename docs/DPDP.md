# DPDP mapping

> **For legal review.** This is an engineering mapping, not legal advice or a compliance claim.

Digital Personal Data Protection Act 2023; Rules notified 13–14 November 2025, most obligations phased in to 13 May 2027.

| Topic | Basis | In this prototype | Gap |
|---|---|---|---|
| Lawful use | §7(b): State processing to provide a subsidy, benefit or service | Purpose limited to nutrition services | Legal confirmation of the basis and the Data Fiduciary |
| Children's data | Fourth Schedule Part B: purpose-based exemption from §9(1)/(3) for benefits in the child's interest | No tracking or advertising; no automated denial (`tests/test_phase8.py::test_never_a_gate`) | Confirm the exemption applies |
| Notice and consent | Notice to users | Hindi/English notice at login, versioned record (`POST /consent`) | Notice for families; offline consent capture |
| Rule 6 safeguards | Reasonable security | Fernet encryption of identity (`privacy/crypto.py`), AES-GCM phone cache (`lib/offline/crypto.ts`), role scoping in queries (`api/security.py`), hash-chained audit of every child read and write (`core/audit.py`), access history per child, Aadhaar numbers refused in free text and personal data scrubbed from logs (`privacy/pii.py`), redaction before LLM calls (`assistant/redact.py`), rate limits | Real authentication, key management and rotation, TLS and backups at the host, security testing |
| Retention | Erase when no longer needed | Dry-run job (`privacy/retention.py`): assistant log detail blanked and sync receipts removed after 90 days, audit rows after 3 years (proposals) | Scheduling; agreed periods; child-record retention |
| Breach response | Notify Board and affected people | Request IDs and audit trail support investigation | **No breach procedure or tooling yet** |
| Data-principal rights | Access, correction, erasure, grievance | Measurement correction with history | **No access, erasure or grievance workflow yet** |
| Processors | Contracts with processors | Cloud speech and LLM are off unless keys are set. Speech audio goes to the speech provider when enabled | Processor agreements, data residency |

Never set real data on a deployment without `IDENTITY_ENC_KEY` (otherwise a public development key is used).

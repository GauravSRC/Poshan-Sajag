# External providers

Every provider is optional, called only from the server, and has a fallback. With no keys at all the app still
works: the phone's speech engine (or typing) replaces speech services, and fixed templates replace the LLM.

## What is wired

| Provider | Used for | Request shape checked against vendor docs | Run against the live service | Key variable |
|---|---|---|---|---|
| Gnani | Hindi speech-to-text, text-to-speech | 8 Dec 2026 | **No** (no key yet); mocked tests only | `GNANI_API_KEY` |
| Sarvam | Hindi speech-to-text, text-to-speech | Not re-checked | Yes, 8 Dec 2026 | `SARVAM_API_KEY` |
| Bhashini | Speech-to-text | Not re-checked | No (no credentials) | `BHASHINI_USER_ID`, `BHASHINI_ULCA_API_KEY` |
| OpenAI-compatible endpoint (Gemini) | Answers | Not re-checked | Yes, 8 Dec 2026 | `OPENAI_COMPAT_API_KEY` |
| Anthropic | Answers | Not re-checked | No | `ANTHROPIC_API_KEY` |
| mock | Tests and demos | Runs inside the API | Not applicable | none |

Keys go in `backend/.env` locally, or in the host's environment settings. They never reach the browser.

## Gnani

Checked on **8 Dec 2026**:

- Speech-to-text: <https://docs.gnani.ai/api/STT/speech-to-text>
- Text-to-speech: <https://docs.gnani.ai/api/TTS/tts-inference>
- Quick start and keys: <https://docs.gnani.ai/api/introduction/quick-start>
- Errors: <https://docs.gnani.ai/api/introduction/errors.md>
- Limits and billing: <https://docs.gnani.ai/resources/limits-and-billing.md>
- Voices: <https://docs.gnani.ai/api/TTS/available-voices.md>
- Per-API limits: <https://docs.gnani.ai/api/STT/limits.md>, <https://docs.gnani.ai/api/TTS/limits.md>

| | Speech-to-text | Text-to-speech |
|---|---|---|
| Endpoint | `POST https://api.vachana.ai/stt/v3` | `POST https://api.vachana.ai/api/v1/tts/inference` |
| Auth header | `X-API-Key-ID` | `X-API-Key-ID` |
| Body | multipart: `audio_file`, `language_code=hi-IN`, `model` | JSON: `text`, `model`, `voice`, `language=hi-IN`, `audio_config` |
| Audio | WAV, 16 kHz mono 16-bit from the browser | WAV, 22050 Hz mono 16-bit linear PCM |
| Defaults | `prisma-v3.0` | `timbre-v3.0`, voice `Shivani` |

To get a key: sign in at <https://app.gnani.ai/voice>, create an API key, and set `GNANI_API_KEY`. The docs do
not describe the sign-up steps and do not mention a sales contact. They state, as of the date above: free
credits at sign-up (5,000 credits, worth ₹5,000), ₹20 per audio hour for speech-to-text, ₹18 per 10,000
characters for text-to-speech (excluding GST), 1 request per second on free and pay-as-you-go plans, and 30 s of
audio per speech-to-text request. Check the billing page before relying on any of these.

Optional overrides: `GNANI_STT_MODEL`, `GNANI_TTS_MODEL`, `GNANI_TTS_VOICE`.

## Order and fallback

`VOICE_PROVIDER_ORDER` (default `gnani,sarvam,browser,mock`) is tried left to right. `browser` ends the server
chain: the app then uses the phone's own recognition or speech, and typing and the keypad always work.

| Limit | Value |
|---|---|
| Speech-to-text, whole chain | 7.5 s on the server, 8 s in the app |
| Text-to-speech, whole chain | 7.5 s on the server, 8 s in the app |
| Assistant answer | 13 s on the server, 15 s in the app |
| Recording | stops by itself at 15 s |
| Circuit breaker | 3 failures in a row skips the provider for 60 s |
| Daily spend | `PROVIDER_DAILY_BUDGET_INR` (default 200), estimated from published prices where recorded |

Spend and circuit state are held in memory, per process, and reset on restart. There are no automatic retries
with backoff in the speech chain. Sarvam prices in the estimate were not re-checked.

Outbound calls are restricted to HTTPS hosts in `PROVIDER_HOST_ALLOWLIST`. Status for signed-in users:
`GET /api/v1/providers/status`, also shown on the Responsible AI page.

## What leaves the server

- **Speech:** the audio the worker records, and answer text to be read aloud. A worker may say a child's name
  aloud, so audio can contain personal data. Agree terms with the vendor before any real use.
- **LLM:** the redacted question and de-identified facts. No names, phone numbers or exact birth dates.
- Every answer is checked: a number that is not in the facts or source text rejects the answer, and the
  template answer is shown instead.

Vendor data-retention and training terms have **not** been reviewed. Read them, in particular for free LLM
tiers, before sending anything derived from real records. Production mode requires `ALLOW_EXTERNAL_LLM=true`
before an LLM provider can be used at all.

## Live check, 8 Dec 2026

API level, synthetic child, speech input produced by text-to-speech (no human speaker, browser screens not
driven):

| Step | Result |
|---|---|
| Gnani | Skipped: no key |
| Sarvam speech-to-text and text-to-speech | Worked, 0.7 to 7.4 s |
| Spoken weight | Parsed as 8.1 kg |
| Model `gemini-flash-latest` | HTTP 429, quota exceeded; template answer shown |
| Model `gemini-flash-lite-latest` | Answered from the child's recorded reasons and passed the number check, 2.3 to 3.6 s |

The slowest speech call (7.4 s) is close to the 7.5 s limit, so expect occasional fallbacks.

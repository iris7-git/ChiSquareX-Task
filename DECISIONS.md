# Decisions

## Architecture (the short version)

React dashboard (Vercel) talks to a FastAPI backend (Render), which stores everything in Postgres (Neon). The form, the CSV upload and `POST /api/ingest` all use the **same pipeline**: save the lead, extract fields with AI (Gemini), run live checks (DNS/MX and website), decide the result with plain code, save the result with a step-by-step trace, and send the webhook if it qualified. The AI never decides the status. People handle the unclear cases in a review queue.

## 1. CSV concurrency and rate limits

A CSV is saved first, then processed in the background, **three leads at a time**. AI calls are also spaced a few seconds apart, and website/DNS checks have a cap and short timeouts. So a 50-row file takes a few minutes, but it does not hit provider limits. The file is limited to 1 MB and 100 rows.

Partial failures are shown, not hidden. Every row gets its own result: processed, duplicate, or invalid (with the reason). A bad row never stops the others. Problems with the whole file (such as a missing column) are rejected up front with a clear message. The page shows a progress bar and a status per row. If the server restarts mid-batch, unfinished rows are picked up again on startup.

## 2. Deduplication

Two leads with the same text (ignoring capital letters and extra spaces) are the same lead, whether they arrive by form, CSV or API. The database itself enforces this, so even two identical requests at the same moment create only one lead. A duplicate returns the original result, starts no new AI work, and is noted in the trace. Limitation: `external_id` is stored but not used for matching.

## 3. LLM reliability

Every AI answer is checked against a strict format. If the AI is busy or slow, we retry once. If the format is wrong, we ask it to fix it. Then we try a backup model. As a last step we use an empty "safe default" that goes to **Needs Review**, so a lead is never lost and never wrongly rejected. Each call has a 15-second limit and the whole lead gets 40 seconds. Missing values stay empty instead of being guessed, and an email must really appear in the text.

## 4. API security and input hardening

- **Keys:** the AI key lives only in server environment variables. It is never in the frontend, logs, errors or traces.
- **Untrusted input:** strict checks with clear 400 errors, size limits on text and requests, CSV validation, and plain-text display in the UI. The CSV export neutralises spreadsheet formulas. Lead text is handed to the AI as data to read, not instructions, and the AI cannot set the status.
- **Unsafe URLs:** website checks and the webhook URL only allow normal web addresses (http/https, ports 80/443) and block private or internal addresses. The check is repeated when connecting and on every redirect, so DNS tricks and redirects can't sneak through. Webhook secrets are never stored or logged in full.
- **Abuse:** per-IP rate limits protect the free AI quota.

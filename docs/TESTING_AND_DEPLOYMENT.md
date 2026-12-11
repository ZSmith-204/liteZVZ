# Testing & Deployment Guide — Team Comp Manager

Zero-build-step app: Python 3.12 + FastAPI (Vercel serverless) + Jinja2/HTMX/Pico (CDN) + Supabase + Discord OAuth/webhooks. Follow this in order: **local setup → automated smoke tests → manual E2E → Vercel deploy → post-deploy checks.**

---

## 1. Prerequisites

- Python 3.12+ (`python3 --version`)
- A [Supabase](https://supabase.com) project (free tier is fine)
- A Discord application ([Developer Portal](https://discord.com/developers/applications)) for OAuth2
- A Discord channel you can add a webhook to (for signup/ping messages)
- Optional, for deploying: a [Vercel](https://vercel.com) account + CLI (`npm i -g vercel`) or the Vercel GitHub integration

## 2. Configure Supabase

1. Create a project. In **SQL Editor**, paste the contents of [`supabase_schema.sql`](../supabase_schema.sql) and run it (creates `players`, `player_builds`, `comp_presets`, `events`, `event_signups` + RLS).
2. Copy values from **Project Settings → API**: `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`.
   - The service-role key is server-only (writes bypass RLS). Never put it in templates/JS — see `AGENTS.md` rule 6.

## 3. Configure Discord

1. In your Discord app → **OAuth2**: set Client ID/Secret. Add redirect URIs:
   - Local: `http://localhost:3000/auth/callback`
   - Production (later): `https://<your-domain>/auth/callback`
2. In the target channel → **Integrations → Webhooks**: create one and copy the full URL (`https://discord.com/api/webhooks/<id>/<token>`) as `DISCORD_WEBHOOK_URL`.

## 4. Local setup & run

```sh
cp .env.example .env        # fill in every value from sections 2–3
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn api.index:app --reload --port 3000
```

Open http://localhost:3000. Notes:

- Run from the **repo root** (templates are resolved relative to it).
- First login: sign in with Discord → you land on `/profile` (no builds yet). Your row appears in `players`.
- Make yourself a shot caller (needed for `/caller`, autofill, ping, slot edits):

```sql
update players set is_shotcaller = true where discord_id = '<your-discord-id>';
```

## 5. Automated smoke tests

No network/DB needed (dummy env, logged-out requests short-circuit before any query):

```sh
pip install pytest          # dev-only; not in requirements.txt on purpose
python -m pytest tests/ -q
```

Covers: landing renders, `/profile` + `/profile/save` redirect when logged out, `/caller` and `/event/{id}` redirect with `next` preserved, and the autofill engine preserving locked slots. `fastapi.testclient` needs `httpx` (already in `requirements.txt`).

Quick endpoint checks while the server runs:

```sh
curl -i http://localhost:3000/api/health      # {"status":"ok"} or 503 degraded if Supabase is down
curl -i http://localhost:3000/profile         # 307 -> /?next=/profile
curl -i http://localhost:3000/caller          # 307 -> /
```

## 6. Manual E2E checklist (two Discord accounts recommended)

**Member flow**
- [ ] Logged out: `/` shows title + “Sign in with Discord”; opening `/event/<uuid>` while logged out redirects to `/?next=/event/<uuid>`.
- [ ] First login with no builds → redirected to `/profile`; after logging in via an event link → lands back on that event.
- [ ] `/profile`: build an ordered weapon list (add/remove/reorder rows; priority = row order, ≥1 weapon, no duplicates — a duplicate POST returns 400) → Save → inline “Builds saved!” toast; values persist after reload (check `player_builds`). Arriving from an event (`/profile?next=/event/<uuid>`) redirects back to that event after a successful save instead of staying on `/profile`.
- [ ] Event page: mass-up time shows converted to your local timezone; Sign Up ↔ Leave Event toggles without page reload (HTMX).
- [ ] Member without builds clicking Sign Up is prompted to `/profile?next=/event/<uuid>`, and saving builds there lands back on that event.

**Shot-caller flow** (account with `is_shotcaller = true`)
- [ ] `/caller` loads; as a non-caller it returns **403**.
- [ ] Create event: title + mass-up (UTC) + builder slots (add/remove rows, or load a preset) → creates event, posts the signup webhook (with `/event/<uuid>` link) to Discord, redirects to the event.
- [ ] Save the current builder as a preset (e.g. “20-Man Brawl”); recreate an event by loading it.
- [ ] **Comp Presets** panel (caller only): **Load** fills the builder; **Edit** renames the preset and/or adds/removes/changes weapon slots → Save Changes persists (events already created from it are unaffected); **Delete** (with confirmation) removes the preset from the list and the builder's preset dropdown.
- [ ] Event page caller controls visible only to callers: **Auto-Fill Roster** fills slots respecting choice rank; locked slot + player survive a second autofill; manual override (weapon/assignee) persists; **Ping Assigned Roster** posts `<@discord_id>` mentions.
- [ ] **Edit Team Comp** (caller only, on the event page): change a slot's weapon (assignee/lock kept), add a slot (starts OPEN), remove a filled slot (player returns to bench, stays signed up) → Save Comp reloads with the new comp; a non-caller POST returns 403 and a completed event's comp cannot be changed.
- [ ] Bench/Unassigned lists signed-up-but-unassigned players; OPEN badge on unfilled slots.
- [ ] **Mark Completed (Award Attendance)** on `/caller`: `ctas_attended` increments once per slotted player in Supabase, event shows Completed, re-clicking does not double-award.

## 7. Deploy to Vercel

`vercel.json` rewrites all traffic to `api/index.py`; Vercel installs `requirements.txt` automatically. No build step.

1. **Import the repo** in Vercel (Git integration) *or* from the repo root: `vercel link` then `vercel --prod`.
2. **Environment variables** — Project → Settings → Environment Variables (Production): set every key from `.env.example`, with production values:
   - `APP_BASE_URL=https://<your-domain>`
   - `DISCORD_REDIRECT_URI=https://<your-domain>/auth/callback` (and register the same URI in the Discord app)
   - Real Supabase keys, webhook URL, and a random 32-char `APP_SECRET_KEY`.
3. **Redeploy** after changing env vars (they're read at cold start).
4. Post-deploy smoke:
   - `curl https://<your-domain>/api/health` → `{"status":"ok"}`
   - Visit `/`, complete a Discord login, save builds, open `/caller` with a shot-caller account.

### Keep Supabase awake

Free-tier Supabase pauses after inactivity. Ping `GET /api/health` (runs a `SELECT 1`-equivalent) every 4 days from any external cron (e.g. cron-job.org, or Vercel Cron → `/api/health`). Constitution rule 8.

### Event notes & ping messages

- **Event note**: Shot callers can add an optional note when creating an event on `/caller` ("Event Note" textarea), and edit it anytime from the caller panel on the event page ("Save Note", `POST /event/{id}/note`). It displays on the event page under the title as **Note:**. Requires the `description` column in the `events` table (included in `supabase_schema.sql`; for existing DBs run: `ALTER TABLE events ADD COLUMN description text;`).
- **Ping message**: On the event page caller panel, the "Ping Assigned Roster" form now has an optional text field. If filled, the message is sent as a second line after the @mentions (e.g. `<@id> <@id>\nMeet at bridge gate!`).

### Automatic 1-hour reminders (external scheduler only)

`GET /api/reminders` pings assigned players ~1 hour before mass-up. It's scheduler-agnostic — it looks for not-yet-reminded events starting within 65 minutes and webhooks the roster (plus the event note, if any). After a successful ping it stamps `events.reminder_sent_at`, so repeat runs never double-ping; events created less than an hour before mass-up are caught up on the next run.

**No Vercel Cron is configured** — Vercel Hobby limits cron to once/day, so a `*/15 * * * *` schedule fails deployment (this is what happened on the first Hobby deploy). The endpoint is dormant until something calls it: either upgrade to Pro and re-add the `crons` block to `vercel.json`, or use a free external pinger (cron-job.org, GitHub Actions scheduled workflow, etc.) to `GET https://<your-domain>/api/reminders` every ~15 minutes.

**Auth**: If `CRON_SECRET` is set, the endpoint requires `Authorization: Bearer <CRON_SECRET>`. If unset (local dev), no auth is required. For external pingers, include the header if you set the secret.

**Idempotency**: The endpoint fires on the first run where mass-up is ≤65 minutes away, then stamps `reminder_sent_at` — so cron timing/jitter can't cause misses or doubles (a narrow time-window alone could miss events between runs). Requires `ALTER TABLE events ADD COLUMN reminder_sent_at timestamptz;` on existing DBs; without it, reminders still send but may repeat within the window.

## 8. Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| Login loops back to `/` | `DISCORD_REDIRECT_URI` ≠ a URI registered in the Discord app, or `DISCORD_CLIENT_ID/SECRET` unset |
| Builds/event creation 500s | Service-role key wrong, or schema not yet run (section 2) |
| `/caller` 403 for you | `players.is_shotcaller` not set for your `discord_id` (section 4 SQL) |
| No Discord webhook message | `DISCORD_WEBHOOK_URL` must be the **full** webhook URL; check channel permissions |
| `TemplateNotFound` locally | Server started outside the repo root — restart from repo root |
| Import errors running locally | Use `uvicorn api.index:app` from repo root (the `sys.path` shim in `api/index.py` handles sibling imports) |
| Tests fail on import | Run `python -m pytest tests/ -q` from repo root with deps installed; tests set their own dummy env |
| `Permission denied` inside `.venv` / `externally-managed-environment` | `.venv` was created by a `sudo` command (owned by root), and `sudo pip` bypasses the venv hitting Debian's system Python. Fix once: `sudo chown -R "$USER:$USER" .venv`, then install **without** sudo using the venv's pip. Never `sudo pip` |

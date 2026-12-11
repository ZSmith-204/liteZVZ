# Project Specification: Team Comp Manager

## 1. Project Overview & Goals
A lightweight, mobile-first web application for Albion Online guilds to manage Call-to-Arms (CTA) signups, automatic party composition slotting, and Discord reminders.

* **Primary Goal:** Zero-training UX. Guild members log in once to save their weapons in priority order; shot callers create events, auto-fill rosters based on member preferences and attendance, and ping assigned players in Discord.
* **Scale & Budget:** Built to run at **$0.00/month** on serverless free tiers for ~20–100 guild members and 1–2 active shot callers.

---

## 2. Tech Stack & Architecture
* **Backend:** Python 3.12+ with **FastAPI** (deployed as Vercel Serverless Functions).
* **Frontend:** Server-rendered **Jinja2** templates + **HTMX** (via CDN) + **Pico CSS** (via CDN). Zero Node.js/npm build steps.
* **Database & Auth:** **Supabase** (PostgreSQL + Discord OAuth provider).
* **Notifications:** **Discord Webhooks** via `httpx` (stateless HTTP POSTs; no persistent bot WebSocket).
* **Hosting:** **Vercel** (`vercel.json` routing all requests to `api/index.py`).

### Directory Structure
```text
albion-comp-tool/
├── api/
│ ├── index.py # FastAPI entrypoint, routes, and dependency injection
│ ├── autofill.py # Pure Python scarcity-first weighted matching engine
│ ├── discord_webhook.py # Webhook formatting and HTTP POST helpers
│ └── weapons.py # Static catalog of Albion weapons, roles, and item IDs
├── templates/
│ ├── base.html # Pico CSS + HTMX CDN imports and minimal nav
│ ├── landing.html # Route 1: / (Discord Login)
│ ├── profile.html # Route 2: /profile (Member ordered weapon-list setup)
│ ├── event.html # Route 3: /event/{uuid} (Public signup & live roster)
│ ├── caller.html # Route 4: /caller (Create event & manage comps)
│ └── partials/
│ └── roster.html # HTMX swap fragment for live signup/autofill updates
├── supabase_schema.sql # Database tables and RLS policies
├── vercel.json # Rewrite all traffic to /api/index
├── requirements.txt # fastapi, jinja2, supabase, httpx, itsdangerous
└── AGENTS.md # Constitution & codebase rules for AI coding agents
```

---

## 3. Functional Requirements & User Flows (4-Page Limit)

### Page 1: `/` — Auth & Smart Redirect
* **Unauthenticated:** Displays guild title, 1-sentence purpose, and a single **"Sign in with Discord"** button.
* **Redirect Preservation:** Captures optional `?next=/event/{uuid}` query parameter before OAuth redirect so members clicking a Discord link land directly on that event after logging in.
* **Authenticated Redirect:**
  * If `next` param exists -> redirect to `next`.
  * Else if member has no saved weapons -> redirect to `/profile`.
  * Else if `is_shotcaller == True` -> redirect to `/caller`.
  * Else -> redirect to `/profile`.

### Page 2: `/profile` — Member Weapon Preferences
* **Access:** Any logged-in user.
* **UI:** A dynamic ordered list of searchable weapon pickers (`weapons.py` catalog): add/remove/reorder rows, row order is priority (`#1`, `#2`, …), at least 1 weapon, no duplicates (duplicates are blocked live in the UI and rejected with `400` by `POST /profile/save`), plus a **Save** button.
* **Behavior:** Updates `player_builds` in Supabase and displays an HTMX inline confirmation toast (`"Builds saved!"`). Shows a link back to any active event if one exists.

### Page 3: `/event/{uuid}` — Event Signup & Live Roster (Mobile-First)
* **Access:** Viewable by any logged-in user (or redirects to `/?next=/event/{uuid}` if logged out).
* **UI:**
  * Event Title, Mass-Up Time (rendered in UTC and auto-converted to viewer's local timezone via inline JS), and Description.
  * **Member Action:** One large **"Sign Up"** / **"Leave Event"** toggle button (HTMX swap). If user hasn't set weapons yet, prompts them to `/profile?next=/event/{uuid}` (ordered weapon list, at least 1, no duplicates).
  * **Live Roster Display:** Shows Party slots (Weapon Icon via Albion Render API, Role, Weapon Name, Assigned Player, and Choice Badge `#N` (priority rank) or `OPEN`) plus a **Bench / Unassigned** list below.
  * **Caller Controls (Shown ONLY if `user.is_shotcaller == True`):**
    * **"Auto-Fill Roster"** button (HTMX POST).
    * **"Ping Assigned Roster"** button (fires Discord webhook with `<@discord_id>` mentions).
    * Per-slot dropdown override + **Lock Slot** toggle so manual caller edits survive subsequent auto-fills.

### Page 4: `/caller` — Shot Caller Command Center
* **Access:** Restricted to users with `is_shotcaller == True` (returns `403 Forbidden` otherwise).
* **UI:**
  * **Create Event Form:** Title, Mass-Up UTC Datetime, Webhook Channel selector (if multiple webhooks configured), and Comp Builder (add/remove weapon slots or load a saved **Comp Preset**).
  * **Save Preset:** Option to save the current slot list as a reusable template (e.g., *"20-Man Brawl"*, *"10-Man Outpost"*).
  * **Submit Action:** Creates event in Supabase, fires initial **Event Signup Webhook** to Discord containing the `/event/{uuid}` link, and redirects to `/event/{uuid}`.
  * **Recent Events List:** Quick links to active/past events, plus a **"Mark Completed (Award Attendance)"** button that increments `ctas_attended` for all slotted players.

---

## 4. Database Schema (`supabase_schema.sql`)

```sql
-- 1. Players table (linked to Supabase Auth Discord provider)
create table players (
  discord_id text primary key,
  username text not null,
  avatar_url text,
  is_shotcaller boolean default false,
  ctas_attended int default 0,
  created_at timestamptz default now()
);

-- 2. Member preferred weapons: ordered list, index = priority (0 = top pick)
create table player_builds (
  discord_id text primary key references players(discord_id) on delete cascade,
  weapons text[] not null default '{}',
  updated_at timestamptz default now()
);

-- 3. Reusable comp templates
create table comp_presets (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  slots jsonb not null -- e.g. ["Heavy Mace", "Locus", "Hallowfall", "Permafrost"]
);

-- 4. CTA Events
create table events (
  id uuid primary key default gen_random_uuid(),
  title text not null,
  mass_time timestamptz not null,
  created_by text references players(discord_id),
  roster jsonb not null, -- list of dicts: {"slot_idx": 0, "weapon": "...", "discord_id": null, "locked": false}
  is_completed boolean default false,
  created_at timestamptz default now()
);

-- 5. Event Signups
create table event_signups (
  event_id uuid references events(id) on delete cascade,
  discord_id text references players(discord_id) on delete cascade,
  signed_up_at timestamptz default now(),
  primary key (event_id, discord_id)
);
```

---

## 5. Auto-Fill Algorithm Specification (`api/autofill.py`)

1. **Preserve Locked Slots:** Filter out slots where `locked == True` and remove their assigned `discord_id` from the available signup pool.
2. **Scarcity-First Ordering:** Sort remaining unlocked slots in ascending order by the number of available signed-up players who have that slot's `weapon` anywhere in their ordered `weapons` list. *(Ensures rare tanks/supports are filled before common DPS).*
3. **Weighted Scoring Formula:** For each candidate eligible for a slot:
   * `pref_weight`: `100` / `60` / `30` for ranks 1 / 2 / 3, then a flat `15` for every rank >= 4.
   * `attendance_bonus`: `min(ctas_attended * 2, 30)`.
   * `jitter`: `random.uniform(0.0, 1.0)`.
   * `total_score = pref_weight + attendance_bonus + jitter`.
4. **Assignment:** Assign the highest-scoring available player to the slot, record their `choice_rank` (1-based position in their weapon list), and remove them from the available pool. Mark slots with zero eligible candidates as `OPEN`.

---

## 6. Codebase Constitution & Standards (`AGENTS.md`)

> **Instructions for AI Coding Agents:** Adhere strictly to these rules on every change.

1. **Strict Scope & Route Cap:** Do NOT add extra pages, dashboards, market tools, or complex navigation bars. The entire app MUST remain strictly within the 4 defined routes (`/`, `/profile`, `/event/{uuid}`, `/caller`) plus `/auth/*` and `/partials/*` HTMX endpoints.
2. **Zero Node.js / Zero Build Step:** Never introduce `package.json`, `npm`, Webpack, Tailwind CLI, or React/Vue. All frontend interactivity must use **HTMX** attributes (`hx-post`, `hx-swap`, `hx-target`) and vanilla HTML/JS styled with **Pico CSS** via CDN.
3. **Lightweight Python Dependencies:** Keep `requirements.txt` minimal so Vercel cold starts remain under 1 second. Do not import heavy data-science libraries (`pandas`, `numpy`) or full Discord bot SDKs (`discord.py`). Use `httpx` for Discord webhooks.
4. **HTML-Over-The-Wire Pattern:** Mutation endpoints (`POST /event/{id}/signup`, `POST /event/{id}/autofill`, `POST /event/{id}/slot/{idx}`) must return rendered Jinja2 HTML fragments (`templates/partials/...`) rather than raw JSON whenever triggered by HTMX (`HX-Request` header present).
5. **Stateless Serverless Design:** Never store session state, active rosters, or rate-limit counters in global Python variables or local files. All state must live in Supabase or signed HTTP-only session cookies.
6. **Security & Role Enforcement:**
   * Never expose `SUPABASE_SERVICE_ROLE_KEY` or `DISCORD_WEBHOOK_URL` in HTML templates or client-side JavaScript.
   * Every `/caller` route and event-mutation endpoint (`autofill`, `ping`, `complete`, manual slot override) MUST verify `current_user.is_shotcaller is True` on the server side.
7. **Albion Asset Convention:** Render weapon icons directly via Albion's official CDN (`https://albiononline.com{ITEM_ID}.png?size=64`) rather than committing image binaries to the repository.
8. **Keep Supabase Awake:** Include a lightweight `GET /api/health` endpoint that executes a `SELECT 1` query against Supabase so an external cron ping every 4 days prevents free-tier database pausing.

---

Use code with caution.

7. Environment Variables (.env & Vercel Dashboard)

env SUPABASE_URL=https://supabase.co SUPABASE_ANON_KEY=your-anon-key SUPABASE_SERVICE_ROLE_KEY=your-service-role-key DISCORD_WEBHOOK_URL=https://discord.com... APP_SECRET_KEY=random-32-char-secret-for-session-cookies APP_BASE_URL=http://localhost:3000

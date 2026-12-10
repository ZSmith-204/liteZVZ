# Codebase Constitution & Standards

> **Instructions for AI Coding Agents:** Adhere strictly to these rules on every change.
> Source: `spec.md` section 6. Use code with caution.

1. **Strict Scope & Route Cap:** Do NOT add extra pages, dashboards, market tools, or complex navigation bars. The entire app MUST remain strictly within the 4 defined routes (`/`, `/profile`, `/event/{uuid}`, `/caller`) plus `/auth/*` and `/partials/*` HTMX endpoints.
2. **Zero Node.js / Zero Build Step:** Never introduce `package.json`, `npm`, Webpack, Tailwind CLI, or React/Vue. All frontend interactivity must use **HTMX** attributes (`hx-post`, `hx-swap`, `hx-target`) and vanilla HTML/JS styled with **Pico CSS** via CDN.
3. **Lightweight Python Dependencies:** Keep `requirements.txt` minimal so Vercel cold starts remain under 1 second. Do not import heavy data-science libraries (`pandas`, `numpy`) or full Discord bot SDKs (`discord.py`). Use `httpx` for Discord webhooks.
4. **HTML-Over-The-Wire Pattern:** Mutation endpoints (`POST /event/{id}/signup`, `POST /event/{id}/autofill`, `POST /event/{id}/slot/{idx}`) must return rendered Jinja2 HTML fragments (`templates/partials/...`) rather than raw JSON whenever triggered by HTMX (`HX-Request` header present).
5. **Stateless Serverless Design:** Never store session state, active rosters, or rate-limit counters in global Python variables or local files. All state must live in Supabase or signed HTTP-only session cookies.
6. **Security & Role Enforcement:**
   * Never expose `SUPABASE_SERVICE_ROLE_KEY` or `DISCORD_WEBHOOK_URL` in HTML templates or client-side JavaScript.
   * Every `/caller` route and event-mutation endpoint (`autofill`, `ping`, `complete`, manual slot override) MUST verify `current_user.is_shotcaller is True` on the server side.
7. **Albion Asset Convention:** Render weapon icons via the public Albion render API (`https://render.albiononline.com/v1/item/{ITEM_ID}.png?size=64`, item IDs from `api/weapons.py`) rather than committing image binaries to the repository. *(Supersedes the earlier `albiononline.com{ITEM_ID}.png` CDN convention at the project owner's request.)*
8. **Keep Supabase Awake:** Include a lightweight `GET /api/health` endpoint that executes a `SELECT 1` query against Supabase so an external cron ping every 4 days prevents free-tier database pausing.

## Layout

- `api/index.py` — single FastAPI entrypoint (all routes + auth dependencies); Vercel rewrites all traffic here.
- `api/weapons.py` — static weapon catalog (name + render-API item ID, no roles).
- `api/autofill.py` — pure-Python scarcity-first weighted matching engine (spec section 5).
- `api/discord_webhook.py` — stateless `httpx` webhook POST helpers.
- `templates/` — Jinja2 + HTMX + Pico CSS (CDN); `templates/partials/roster.html` is the HTMX swap fragment.
- `supabase_schema.sql` — tables + RLS (writes go through the service-role client).

## Running locally

See `docs/TESTING_AND_DEPLOYMENT.md`. Sibling imports in `api/index.py` rely on the
`sys.path` insertion at the top of that file — do not remove it.

"""
FastAPI entrypoint for Team Comp Manager.
Vercel Serverless Function - all traffic routed here via vercel.json.
"""
import os
import sys

# Allow sibling imports (weapons/autofill/discord_webhook) whether this module
# is run as `api.index` (uvicorn/Vercel package style) or as a loose file.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import httpx
from typing import Optional, Dict, Any
from fastapi import FastAPI, Request, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from supabase import create_client, Client
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------
SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
SUPABASE_SERVICE_ROLE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")
APP_SECRET_KEY = os.getenv("APP_SECRET_KEY", "dev-secret-change-me")
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:3000")
DISCORD_WEBHOOK_URL = os.getenv("DISCORD_WEBHOOK_URL", "")
DISCORD_CLIENT_ID = os.getenv("DISCORD_CLIENT_ID", "")
DISCORD_CLIENT_SECRET = os.getenv("DISCORD_CLIENT_SECRET", "")
DISCORD_REDIRECT_URI = os.getenv("DISCORD_REDIRECT_URI", f"{APP_BASE_URL}/auth/callback")
CRON_SECRET = os.getenv("CRON_SECRET", "")  # Vercel Cron sends it as Authorization: Bearer <value>

# ---------------------------------------------------------------------------
# Supabase clients
# ---------------------------------------------------------------------------
def _make_client(url: str, key: str):
    """Create a Supabase client, or None if env is missing/invalid.

    Never crash at import time: on Vercel a module-level exception turns
    every request into FUNCTION_INVOCATION_FAILED. With None clients the
    landing page still renders and /api/health reports degraded (503)
    instead of the whole function dying.
    """
    if not url or not key:
        return None
    try:
        return create_client(url, key)
    except Exception:
        return None


supabase: Client = _make_client(SUPABASE_URL, SUPABASE_ANON_KEY)
supabase_admin: Client = _make_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)

# ---------------------------------------------------------------------------
# Session serializer (signed, time-limited cookies)
# ---------------------------------------------------------------------------
session_serializer = URLSafeTimedSerializer(APP_SECRET_KEY)
SESSION_COOKIE_NAME = "session"
SESSION_MAX_AGE = 60 * 60 * 24 * 30  # 30 days

# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------
# Absolute path relative to this file (repo_root/templates): the relative
# "templates" only worked when CWD happened to be the repo root, and the
# directory must be bundled into the Vercel function (see vercel.json
# functions.includeFiles).
_BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
templates = Jinja2Templates(directory=os.path.join(_BASE_DIR, "templates"))

try:
    from weapons import get_item_id as _get_item_id

    templates.env.filters["weapon_item_id"] = _get_item_id
except Exception:  # pragma: no cover - weapons.py ships with the app
    pass

# ---------------------------------------------------------------------------
# FastAPI app
# ---------------------------------------------------------------------------
app = FastAPI(title="Team Comp Manager")

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def get_user_from_db(discord_id: str) -> Optional[Dict[str, Any]]:
    """Fetch a player record from Supabase by discord_id."""
    try:
        resp = supabase.table("players").select("*").eq("discord_id", discord_id).limit(1).execute()
        if resp.data:
            return resp.data[0]
    except Exception:
        pass
    return None


def get_player_builds(discord_id: str) -> list:
    """Fetch a player's ordered weapon list (index 0 = top priority).

    Returns [] when the player has no builds row (or the fetch fails), so
    callers can simply test truthiness. Normalisation (canonical names,
    legacy choice_1..3 fallback, dedupe) lives in _row_weapons.
    """
    try:
        resp = supabase.table("player_builds").select("*").eq("discord_id", discord_id).limit(1).execute()
        if resp.data:
            return _row_weapons(resp.data[0])
    except Exception:
        pass
    return []


def _rows(resp) -> list:
    return resp.data or []


def get_event_by_id(event_id: str) -> Optional[Dict[str, Any]]:
    try:
        resp = supabase.table("events").select("*").eq("id", event_id).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception:
        return None


def _safe_next_url(raw: Any, default: Optional[str] = "/profile") -> Optional[str]:
    """Normalise a user-supplied `?next=` to a local path, or `default`.

    Uses the login page's convention (`next=/event/{uuid}`): bare event
    UUIDs from legacy `/profile?next={uuid}` links map to `/event/{uuid}`,
    and absolute URLs (require_user sends str(request.url)) keep only
    their path+query, so an external host can never open-redirect.
    """
    if raw is None or not str(raw).strip():
        return default
    value = str(raw).strip()
    if any(ord(c) < 32 for c in value):
        return default
    import re
    from urllib.parse import urlparse

    if re.fullmatch(
        r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}",
        value,
    ):
        return f"/event/{value}"
    if value.startswith("//"):
        return default
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc:
        if parsed.path.startswith("/") and not parsed.path.startswith("//"):
            return parsed.path + (f"?{parsed.query}" if parsed.query else "")
        return default
    if value.startswith("/") and (len(value) == 1 or value[1] not in ("/", "\\")):
        return value
    return default


def _canonical_weapon_name(name: Any) -> Optional[str]:
    """Canonical catalog weapon name for user-submitted text, or None if unknown.

    Accepts case-insensitive exact names and legacy aliases (see
    weapons.LEGACY_WEAPON_ALIASES). Weapon pickers are now search inputs, so
    every endpoint receiving a weapon must canonicalise through here.
    """
    if not name or not str(name).strip():
        return None
    try:
        from weapons import get_weapon
        entry = get_weapon(str(name).strip())
    except Exception:
        return None
    return entry["name"] if entry else None


def _row_weapons(row: Any) -> list:
    """Normalise any builds shape to an ordered list of weapon names.

    Accepts the current player_builds row ({"weapons": [...]}, index =
    priority), a legacy row ({"choice_1"/"choice_2"/"choice_3"} from before
    the text[] migration — compacted in order, so gaps close up), a raw
    list, or None. Names are canonicalised when in the catalog (resolving
    legacy aliases), unknown names are kept as-is, and duplicates are
    dropped keep-first (case-insensitive) — read-side only; writes reject
    duplicates outright (see profile_save).
    """
    if row is None:
        return []
    if isinstance(row, (list, tuple)):
        values = list(row)
    elif isinstance(row, dict):
        values = list(row.get("weapons") or [])
        if not values:
            values = [row.get(k) for k in ("choice_1", "choice_2", "choice_3")]
    else:
        return []
    weapons, seen = [], set()
    for value in values:
        if not value or not str(value).strip():
            continue
        name = _canonical_weapon_name(value) or str(value).strip()
        key = name.lower()
        if key in seen:
            continue
        seen.add(key)
        weapons.append(name)
    return weapons


def _build_choice_rank(builds: Any, weapon: str) -> Optional[int]:
    """1-based priority rank of `weapon` in a builds list/row, or None."""
    if not weapon:
        return None
    for i, choice in enumerate(_row_weapons(builds), 1):
        if choice.lower() == weapon.lower():
            return i
    return None


def _summarize_comp(roster: list, viewer_builds: Optional[Dict[str, Any]] = None,
                    viewer_discord_id: Optional[str] = None) -> Dict[str, Any]:
    """Pure helper: intended-comp totals + per-weapon grouping for at-a-glance display.

    Input slots are enriched slots (weapon/item_id/icon_url/discord_id/locked
    plus viewer fields). Returns comp_total/comp_filled/comp_open/comp_locked/comp_flex,
    comp_summary (first-appearance order, duplicates grouped), and the
    viewer's own assigned/fitting weapons.
    """
    summary: Dict[str, Dict[str, Any]] = {}
    filled = locked = flex_total = 0
    viewer_assigned, viewer_fit, viewer_flex = [], [], []
    for slot in roster or []:
        weapon = slot.get("weapon", "")
        is_filled = bool(slot.get("discord_id"))
        filled += 1 if is_filled else 0
        locked += 1 if slot.get("locked") else 0
        is_flex = bool(is_filled and (slot.get("is_flex") or slot.get("flex")))
        flex_total += 1 if is_flex else 0
        rank = slot.get("viewer_choice_rank") or _build_choice_rank(viewer_builds, weapon)
        entry = summary.get(weapon)
        if entry is None:
            entry = summary[weapon] = {
                "weapon": weapon, "item_id": slot.get("item_id", ""),
                "icon_url": slot.get("icon_url", ""), "count": 0,
                "filled": 0, "open": 0, "flex": 0, "viewer_choice_rank": rank,
            }
        entry["count"] += 1
        entry["filled" if is_filled else "open"] += 1
        if is_flex:
            entry["flex"] += 1
        if entry["viewer_choice_rank"] is None and rank is not None:
            entry["viewer_choice_rank"] = rank
        if viewer_discord_id and slot.get("discord_id") == viewer_discord_id:
            if weapon not in viewer_assigned:
                viewer_assigned.append(weapon)
            if is_flex and weapon not in viewer_flex:
                viewer_flex.append(weapon)
        elif rank is not None and weapon not in viewer_fit:
            viewer_fit.append(weapon)
    total = len(roster or [])
    return {
        "comp_summary": list(summary.values()),
        "comp_total": total, "comp_filled": filled, "comp_open": total - filled,
        "comp_locked": locked, "comp_flex": flex_total,
        "viewer_assigned_weapons": viewer_assigned,
        "viewer_fit_weapons": viewer_fit, "viewer_flex_weapons": viewer_flex,
    }


def enrich_event(event: Dict[str, Any], viewer_builds: Optional[Dict[str, Any]] = None,
                 viewer_discord_id: Optional[str] = None) -> Dict[str, Any]:
    """Add signed_up_discord_ids, bench, slot display fields, and comp summary.

    Slot fields: icon_url, choice_rank (assignee's), viewer_choice_rank and
    viewer_is_assigned (for the person viewing /event/{id}). Comp fields from
    _summarize_comp() power the at-a-glance intended-comp strip.
    """
    from datetime import datetime
    from weapons import WEAPON_CATALOG, get_item_id, render_icon_url

    weapon_by_name = {w["name"].lower(): w for w in WEAPON_CATALOG}
    try:
        signup_rows = _rows(supabase.table("event_signups").select("discord_id")
                            .eq("event_id", event["id"]).execute())
    except Exception:
        signup_rows = []
    signed_ids = [r["discord_id"] for r in signup_rows if r.get("discord_id")]

    players, builds = {}, {}
    if signed_ids:
        try:
            players = {p["discord_id"]: p for p in _rows(
                supabase.table("players").select("*").in_("discord_id", signed_ids).execute())}
            builds = {b["discord_id"]: _row_weapons(b) for b in _rows(
                supabase.table("player_builds").select("*").in_("discord_id", signed_ids).execute())}
        except Exception:
            pass

    roster, assigned = [], set()
    for slot in event.get("roster") or []:
        slot = dict(slot)
        weapon = slot.get("weapon", "")
        info = weapon_by_name.get(weapon.lower(), {})
        slot["item_id"] = info.get("item_id") or get_item_id(weapon)
        slot["icon_url"] = render_icon_url(slot["item_id"])
        pid = slot.get("discord_id")
        slot["assigned_username"] = players.get(pid, {}).get("username") if pid else None
        rank = _build_choice_rank(builds.get(pid), weapon) if pid and pid in builds else None
        slot.setdefault("choice_rank", rank)
        slot["is_filled"] = bool(pid)
        slot["is_open"] = not pid
        slot["viewer_is_assigned"] = bool(viewer_discord_id and pid == viewer_discord_id)
        slot["viewer_choice_rank"] = _build_choice_rank(viewer_builds, weapon)
        # Flex = assigned a weapon that is not in the assignee's weapon list.
        slot["is_flex"] = bool(pid and slot.get("choice_rank") is None
                               and (slot.get("flex") or pid in builds))
        if pid:
            assigned.add(pid)
        roster.append(slot)

    raw_time = event.get("mass_time")
    try:
        mass_dt = raw_time if isinstance(raw_time, datetime) else datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
        mass_iso = mass_dt.isoformat()
    except Exception:
        mass_iso = str(raw_time or "")

    enriched = dict(event)
    enriched.update(roster=roster, mass_time_iso=mass_iso,
                    signed_up_discord_ids=signed_ids,
                    signed_players=[players[p] for p in signed_ids if p in players],
                    bench=[players[p] for p in signed_ids if p not in assigned and p in players])
    enriched.update(_summarize_comp(roster, viewer_builds, viewer_discord_id))
    return enriched


async def get_current_user(request: Request) -> Optional[Dict[str, Any]]:
    """Return the logged-in player dict (fresh from DB), or None."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        return None
    try:
        data = session_serializer.loads(token, max_age=SESSION_MAX_AGE)
        if not isinstance(data, dict) or "discord_id" not in data:
            return None
    except (BadSignature, SignatureExpired):
        return None
    return get_user_from_db(data["discord_id"])


async def require_user(request: Request) -> Dict[str, Any]:
    """Dependency that requires a logged-in user; redirects to /?next=... if missing."""
    user = await get_current_user(request)
    if not user:
        next_url = str(request.url)
        raise HTTPException(
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"location": f"/?next={next_url}"}
        )
    return user


async def require_shotcaller(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    """Dependency that requires a shot-caller flag on the user record."""
    if not user:
        raise HTTPException(
            status_code=status.HTTP_307_TEMPORARY_REDIRECT,
            headers={"location": "/"}
        )
    if not user.get("is_shotcaller"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Forbidden: shot-caller only")
    return user


def create_session_token(user: Dict[str, Any]) -> str:
    """Create a signed session token for a user dict."""
    return session_serializer.dumps(dict(user))


# ---------------------------------------------------------------------------
# Health endpoint (Keep Supabase awake)
# ---------------------------------------------------------------------------
@app.get("/api/health")
async def health():
    """Lightweight health check: SELECT 1 against Supabase (keeps free tier awake)."""
    try:
        supabase.table("players").select("discord_id").limit(1).execute()
        return {"status": "ok"}
    except Exception as exc:
        return JSONResponse({"status": "degraded", "error": str(exc)}, status_code=503)


# ---------------------------------------------------------------------------
# Discord OAuth helpers (httpx)
# ---------------------------------------------------------------------------
DISCORD_AUTH_URL = "https://discord.com/oauth2/authorize"
DISCORD_TOKEN_URL = "https://discord.com/api/oauth2/token"


async def discord_exchange_code(code: str) -> Dict[str, Any]:
    """Exchange an OAuth code for an access token, then fetch the user."""
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            DISCORD_TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "client_id": DISCORD_CLIENT_ID,
                "client_secret": DISCORD_CLIENT_SECRET,
                "code": code,
                "redirect_uri": DISCORD_REDIRECT_URI,
            },
        )
        resp.raise_for_status()
        token = resp.json().get("access_token")
        resp = await client.get(
            "https://discord.com/api/users/@me",
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()
        return resp.json()


# ---------------------------------------------------------------------------
# Route: / (auth & smart redirect)
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    user = await get_current_user(request)
    next_url = _safe_next_url(request.query_params.get("next"), default=None)

    if not user:
        # Unauthenticated: render landing (sign-in with Discord).
        return templates.TemplateResponse(
            request, "landing.html",
            {"user": None, "flash": None, "next_url": next_url},
        )

    # Authenticated redirect logic:
    # 1. next param -> redirect to next
    if next_url:
        return RedirectResponse(url=next_url)

    # 2. no saved weapons -> /profile
    builds = get_player_builds(user.get("discord_id"))
    if not builds:
        return RedirectResponse(url="/profile")

    # 3. is_shotcaller -> /caller
    if user.get("is_shotcaller"):
        return RedirectResponse(url="/caller")

    # 4. else -> /profile
    return RedirectResponse(url="/profile")


# ---------------------------------------------------------------------------
# Route: /profile - Member Weapon Preferences
# ---------------------------------------------------------------------------
@app.get("/profile", response_class=HTMLResponse)
async def profile(request: Request, user: Optional[Dict[str, Any]] = Depends(get_current_user)):
    """Show member's weapon preference builds."""
    # Same ?next= as the login page (e.g. next=/event/{uuid} from an event a
    # first-time user hasn't set builds for yet): carried through the save
    # form below so saving returns the user to that event, not /profile.
    next_url = _safe_next_url(request.query_params.get("next"), default=None)
    if not user:
        login_next = f"/profile?next={next_url}" if next_url and next_url != "/profile" else "/profile"
        return RedirectResponse(url=f"/?next={login_next}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    builds = get_player_builds(user["discord_id"])
    # Import weapons catalog here to avoid circular imports
    from weapons import WEAPON_CATALOG
    # Check for flash message in header or cookie
    flash = request.headers.get("X-Flash-Message")
    return templates.TemplateResponse(
        request, "profile.html",
        {
            "user": user,
            "builds": builds,
            "weapons": WEAPON_CATALOG,
            "flash": flash,
            "next_url": next_url,
        },
    )


@app.post("/profile/save", response_class=HTMLResponse)
async def profile_save(request: Request, user: Optional[Dict[str, Any]] = Depends(get_current_user)):
    """Save member's ordered weapon list (form order = priority)."""
    next_url = _safe_next_url(request.query_params.get("next"), default=None)
    if not user:
        login_next = f"/profile?next={next_url}" if next_url and next_url != "/profile" else "/profile"
        return RedirectResponse(url=f"/?next={login_next}", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
    form = await request.form()
    # ?next= rides on the form's action URL (as on the login page); also
    # accept the hidden form field so a plain submit keeps it too.
    next_url = _safe_next_url(next_url or form.get("next"), default="/profile")
    # One repeated `weapon` search input per row, in priority order (the
    # legacy choice_1..3 field names are still accepted as a fallback).
    # Canonicalise to catalog names; reject partial/unknown text.
    raw_choices = [c for c in form.getlist("weapon") if c and str(c).strip()]
    if not raw_choices:
        raw_choices = [form.get(k) for k in ("choice_1", "choice_2", "choice_3")
                       if form.get(k) and str(form.get(k)).strip()]
    choices = [_canonical_weapon_name(c) for c in raw_choices]
    # Duplicates are a client error, not a silent fix-up: the profile UI
    # blocks them live, so this only fires on manual/crafted requests.
    # Canonical names make case/alias variants collide here too.
    seen = set()
    for canon in choices:
        if canon and canon.lower() in seen:
            raise HTTPException(status_code=400, detail=f"Duplicate weapon: {canon}")
        if canon:
            seen.add(canon.lower())
    saved = False
    if any(canon is None for canon in choices):
        flash = "Save failed: choose weapons from the search suggestions."
    elif not choices:
        flash = "Save failed: pick at least one weapon."
    else:
        # Save to Supabase: one ordered array, index = priority.
        discord_id = user["discord_id"]
        try:
            # Service-role client: writes bypass RLS (anon key is read-only here).
            supabase_admin.table("player_builds").upsert({
                "discord_id": discord_id,
                "weapons": choices,
            }).execute()
            flash = "Builds saved!"
            saved = True
        except Exception as exc:
            flash = f"Save failed: {exc}"

    if request.headers.get("HX-Request"):
        # Toast fragment normally; when the user arrived from an event
        # (?next=/event/{uuid}) HX-Redirect sends them straight back there
        # now their builds exist, instead of stranding them on /profile.
        headers = {"HX-Redirect": next_url} if saved and next_url != "/profile" else None
        return HTMLResponse(f'<p class="toast">{flash}</p>', headers=headers)

    # 303, not 307: a POST->GET redirect must not replay the POST onto the
    # target (POST /event/{uuid} is not a route). On failure stay on
    # /profile (still carrying ?next=) so the user can retry.
    target = next_url if saved else (
        f"/profile?next={next_url}" if next_url != "/profile" else "/profile")
    return RedirectResponse(url=target, status_code=status.HTTP_303_SEE_OTHER)


# ---------------------------------------------------------------------------
# Route: /event/{uuid} — signup page & live roster (7a: GET only)
# ---------------------------------------------------------------------------
@app.get("/event/{event_id}", response_class=HTMLResponse)
async def event_page(request: Request, event_id: str,
                     user: Optional[Dict[str, Any]] = Depends(get_current_user)):
    if not user:
        return RedirectResponse(url=f"/?next=/event/{event_id}")
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    builds = get_player_builds(user["discord_id"])
    view_user = dict(user)
    view_user["has_builds"] = bool(builds)
    from weapons import WEAPON_CATALOG
    return templates.TemplateResponse(request, "event.html", {
        "user": view_user, "flash": None,
        "event": enrich_event(raw, viewer_builds=builds,
                              viewer_discord_id=user["discord_id"]),
        "weapons": WEAPON_CATALOG,
    })


def _save_roster(event_id: str, roster: list) -> None:
    supabase_admin.table("events").update({"roster": roster}).eq("id", event_id).execute()


def _roster_response(request: Request, event_id: str,
                       viewer: Optional[Dict[str, Any]] = None):
    # Viewer = the caller who triggered autofill/slot edit, so the swapped-in
    # comp strip keeps their viewer-fit highlights instead of going blank.
    viewer_builds = get_player_builds(viewer["discord_id"]) if viewer else None
    enriched = enrich_event(get_event_by_id(event_id), viewer_builds=viewer_builds,
                            viewer_discord_id=viewer["discord_id"] if viewer else None)
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(request, "partials/roster.html",
                                          {"event": enriched})
    return RedirectResponse(url=f"/event/{event_id}")


def _toggle_fragment(event_id: str, signed: bool) -> HTMLResponse:
    if signed:
        btn = f'<button type="submit" name="action" value="leave">Leave Event</button>'
    else:
        btn = f'<button type="submit" name="action" value="sign">Sign Up</button>'
    return HTMLResponse(
        f'<form hx-post="/event/{event_id}/signup" hx-target="#member-action" '
        f'hx-swap="innerHTML" style="display:inline">{btn}</form>')


@app.post("/event/{event_id}/signup")
async def event_signup(request: Request, event_id: str,
                       user: Optional[Dict[str, Any]] = Depends(get_current_user)):
    if not user:
        raise HTTPException(status_code=401, detail="Unauthorized")
    builds = get_player_builds(user["discord_id"])
    if not builds:
        return HTMLResponse(
            f'<p><a href="/profile?next=/event/{event_id}" class="button">Sign Up</a> — set your weapons first.</p>')
    form = await request.form()
    action = form.get("action", "sign")
    if action == "leave":
        supabase_admin.table("event_signups").delete().eq("event_id", event_id) \
            .eq("discord_id", user["discord_id"]).execute()
        signed = False
    else:
        supabase_admin.table("event_signups").upsert(
            {"event_id": event_id, "discord_id": user["discord_id"]}).execute()
        signed = True
    if request.headers.get("HX-Request"):
        return _toggle_fragment(event_id, signed)
    return RedirectResponse(url=f"/event/{event_id}")


def _autofill_options(form) -> tuple:
    """Parse autofill form fields into (allow_flex, preserve_assigned).

    - mode=flex_fill (the "Flex-Fill OPEN Slots Only" button): flex-fill on,
      keep every existing assignment untouched.
    - Main form: hidden flex_toggle=1 marks the new form; the allow_flex
      checkbox (absent when unchecked) then decides. Forms without the
      marker (older/direct callers) default to flex on, as the new button does.
    """
    if str(form.get("mode") or "") == "flex_fill":
        return True, True
    if form.get("flex_toggle"):
        return form.get("allow_flex") in ("on", "true", "True", True), False
    return True, False


@app.post("/event/{event_id}/autofill")
async def event_autofill(request: Request, event_id: str,
                         caller: Dict[str, Any] = Depends(require_shotcaller)):
    from autofill import AutofillEngine
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    try:
        signup_rows = _rows(supabase.table("event_signups").select("discord_id")
                            .eq("event_id", event_id).execute())
    except Exception:
        signup_rows = []
    signed_ids = [r["discord_id"] for r in signup_rows if r.get("discord_id")]
    builds, ctas = {}, {}
    if signed_ids:
        for b in _rows(supabase.table("player_builds").select("*").in_("discord_id", signed_ids).execute()):
            builds[b["discord_id"]] = _row_weapons(b)
        for p in _rows(supabase.table("players").select("*").in_("discord_id", signed_ids).execute()):
            ctas[p["discord_id"]] = p.get("ctas_attended") or 0
    roster = [{k: s.get(k) for k in ("slot_idx", "weapon", "discord_id", "locked", "flex")}
              for s in (raw.get("roster") or [])]
    form = await request.form()
    allow_flex, preserve_assigned = _autofill_options(form)
    result = AutofillEngine(ctas).run(roster, signed_ids, builds,
                                     allow_flex=allow_flex,
                                     preserve_assigned=preserve_assigned)
    _save_roster(event_id, result.assignments)
    return _roster_response(request, event_id, caller)


@app.post("/event/{event_id}/slot/{slot_idx}")
async def event_slot(request: Request, event_id: str, slot_idx: int,
                     caller: Dict[str, Any] = Depends(require_shotcaller)):
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    form = await request.form()
    roster = [dict(s) for s in (raw.get("roster") or [])]
    for slot in roster:
        if slot.get("slot_idx") == slot_idx:
            if form.get("weapon_override"):
                # Search input: only accept canonical catalog names (ignore partial text).
                canonical = _canonical_weapon_name(form["weapon_override"])
                if canonical:
                    slot["weapon"] = canonical
            if "discord_id" in form:
                slot["discord_id"] = form.get("discord_id") or None
            slot["locked"] = form.get("locked") in ("on", "true", "True", True)
            slot.pop("choice_rank", None)
            slot.pop("flex", None)  # enrich_event recomputes flex for the new assignee/weapon
    _save_roster(event_id, roster)
    return _roster_response(request, event_id, caller)


def _first_form_list(form, names) -> list:
    """First non-empty repeated field among `names` (primary + aliases)."""
    for name in names:
        values = form.getlist(name)
        if values:
            return values
    return []


def _rebuild_roster(old_roster: list, submitted: list) -> list:
    """Build the new roster from a retroactive comp edit.

    `submitted` is a list of (weapon, existing_slot_idx) pairs in the new
    slot order. A pair whose existing_slot_idx matches an old slot carries
    over that slot's assigned player and lock flag (the assignee stays even
    if the weapon changed, becoming flex if it no longer fits their builds);
    pairs with no/unknown/duplicate existing index start OPEN. When no
    existing indexes were submitted at all (`existing` is None for every
    pair), assignment is preserved positionally: new slot i inherits old
    slot i. Old slots not submitted are dropped — their players stay signed
    up and fall back to the bench. slot_idx is re-sequenced 0..n-1.
    """
    old = [dict(s) if isinstance(s, dict) else {"weapon": str(s)}
           for s in (old_roster or [])]
    old_by_idx = {}
    for pos, slot in enumerate(old):
        try:
            idx = int(slot.get("slot_idx", pos))
        except (TypeError, ValueError):
            idx = pos
        old_by_idx[idx] = slot
    explicit = any(existing not in (None, "") for _, existing in submitted)
    used_idx, used_players, roster = set(), set(), []
    for i, (weapon, existing) in enumerate(submitted):
        source = None
        if explicit:
            try:
                idx = int(existing)
            except (TypeError, ValueError):
                idx = None
            if idx is not None and idx in old_by_idx and idx not in used_idx:
                source = old_by_idx[idx]
                used_idx.add(idx)
        elif i < len(old):
            source = old[i]
        pid = source.get("discord_id") if source else None
        if pid and pid in used_players:
            pid = None
        if pid:
            used_players.add(pid)
        roster.append({
            "slot_idx": i, "weapon": weapon, "discord_id": pid,
            "locked": bool(source.get("locked")) if source else False,
        })
    return roster


@app.post("/event/{event_id}/comp")
@app.post("/caller/events/{event_id}/comp")
async def event_comp(request: Request, event_id: str,
                     caller: Dict[str, Any] = Depends(require_shotcaller)):
    """Retroactively replace an event's team comp (caller only).

    Form fields (same names as the /caller comp builder): repeated
    `slot_weapon` in slot order, plus a parallel repeated
    `existing_slot_idx` identifying which existing slot each row came from
    (blank for newly added slots). Submitted rows keep their assignee/lock;
    new rows start OPEN; omitted slots are dropped (player -> bench).
    Without `existing_slot_idx` fields, assignments carry over by position.
    """
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    if raw.get("is_completed"):
        raise HTTPException(status_code=400,
                            detail="Event is completed; its comp can no longer be changed.")
    form = await request.form()
    raw_weapons = _first_form_list(form, ("slot_weapon", "slot_weapons", "weapon"))
    raw_existing = _first_form_list(
        form, ("existing_slot_idx", "slot_existing_idx", "existing_idx", "slot_idx"))
    submitted = []
    for pos, value in enumerate(raw_weapons):
        if not value or not str(value).strip():
            continue
        canonical = _canonical_weapon_name(value)
        if not canonical:
            raise HTTPException(status_code=400, detail=f"Unknown weapon: {value}")
        existing = raw_existing[pos] if pos < len(raw_existing) else ""
        submitted.append((canonical, existing))
    if not submitted:
        raise HTTPException(status_code=400,
                            detail="At least one slot is required.")
    _save_roster(event_id, _rebuild_roster(raw.get("roster") or [], submitted))
    viewer_builds = get_player_builds(caller["discord_id"])
    enriched = enrich_event(get_event_by_id(event_id), viewer_builds=viewer_builds,
                            viewer_discord_id=caller["discord_id"])
    if request.headers.get("HX-Request"):
        # Roster fragment in the body, but HX-Redirect reloads the page so
        # the caller's per-slot cards (outside #roster) rebuild to match the
        # new comp size/weapons instead of going stale.
        resp = templates.TemplateResponse(request, "partials/roster.html",
                                          {"event": enriched})
        resp.headers["HX-Redirect"] = f"/event/{event_id}"
        return resp
    return RedirectResponse(url=f"/event/{event_id}", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/event/{event_id}/ping")
async def event_ping(request: Request, event_id: str,
                     caller: Dict[str, Any] = Depends(require_shotcaller)):
    from discord_webhook import post_webhook
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    assigned = [s.get("discord_id") for s in (raw.get("roster") or []) if s.get("discord_id")]
    mentions = " ".join(f"<@{pid}>" for pid in dict.fromkeys(assigned))
    if not mentions:
        return HTMLResponse("<p>No assigned players to ping.</p>")
    form = await request.form()
    message = str(form.get("message") or "").strip()[:500]
    content = f"{mentions}\n{message}" if message else mentions
    try:
        code, _ = await post_webhook({"content": content})
        msg = f"Pinged {len(set(assigned))} assigned player(s) (HTTP {code})."
    except Exception as exc:
        msg = f"Ping failed: {exc}"
    return HTMLResponse(f"<p>{msg}</p>")


@app.post("/event/{event_id}/note")
async def event_note(request: Request, event_id: str,
                     caller: Dict[str, Any] = Depends(require_shotcaller)):
    """Set/clear the event note (`description`), shown to everyone on the event page."""
    if not get_event_by_id(event_id):
        raise HTTPException(status_code=404, detail="Event not found")
    form = await request.form()
    note = str(form.get("description") or "").strip()[:2000] or None
    try:
        supabase_admin.table("events").update({"description": note}) \
            .eq("id", event_id).execute()
    except Exception:
        pass  # Un-migrated DB (no description column yet); page still reloads.
    return RedirectResponse(url=f"/event/{event_id}", status_code=status.HTTP_303_SEE_OTHER)


def _parse_dt(value) -> Optional[Any]:
    """Parse an ISO timestamp to an aware datetime (UTC), or None."""
    if not value:
        return None
    from datetime import datetime, timezone
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# Remind when mass-up is at most this many minutes away (and still future).
# With a frequent external schedule it fires on the first run inside the
# window (~1h before); events created late (<1h before mass) are caught up
# on the next run. (No Vercel Cron is configured: Hobby limits cron to
# once/day and a */15 schedule fails deployment.)
REMINDER_WITHIN_MINUTES = 65


def _due_reminders(events, now) -> list:
    """Pure filter: (event, mass_dt) pairs that should be reminded at `now`.

    Skips completed events, events already reminded (`reminder_sent_at`),
    past events, and events still more than REMINDER_WITHIN_MINUTES away.
    The sent-at flag makes this idempotent even if the cron fires twice or
    with jitter — no reliance on a narrow time window tiling exactly.
    """
    from datetime import timedelta
    due = []
    for event in events or []:
        if not event or event.get("is_completed") or event.get("reminder_sent_at"):
            continue
        mass_dt = _parse_dt(event.get("mass_time"))
        if mass_dt is None or not (now < mass_dt <= now + timedelta(minutes=REMINDER_WITHIN_MINUTES)):
            continue
        due.append((event, mass_dt))
    return due


def _reminder_content(event: Dict[str, Any], mass_dt, now) -> str:
    """Discord message for a 1-hour reminder (mentions + title + note)."""
    assigned = [s.get("discord_id") for s in (event.get("roster") or []) if s.get("discord_id")]
    mentions = " ".join(f"<@{pid}>" for pid in dict.fromkeys(assigned))
    title = event.get("title") or "Event"
    minutes = max(1, round((mass_dt - now).total_seconds() / 60))
    lines = [f"⏰ **{title}** starts in ~{minutes} minute(s)! Mass-up: {event.get('mass_time') or mass_dt.isoformat()}"]
    if event.get("description"):
        lines.append(f"Note: {event['description']}")
    if mentions:
        lines.append(mentions)
    return "\n".join(lines)


@app.get("/api/reminders")
async def event_reminders(request: Request):
    """Reminder endpoint: ping assigned players ~1 hour before event mass-up.

    No scheduler is configured in vercel.json (Vercel Hobby limits cron to
    once/day, so a */15 schedule fails deployment). Call this from a free
    external pinger (cron-job.org, GitHub Actions) every ~15 minutes, or
    manually; the reminder_sent_at stamp keeps repeat calls idempotent.

    Auth: if CRON_SECRET is set, requires Authorization: Bearer <CRON_SECRET>
    (an external pinger can send that header).

    Idempotency: after a successful ping the event's `reminder_sent_at` is
    stamped (service-role update), so repeat cron runs never re-ping. On an
    un-migrated DB without that column the stamp fails silently and a repeat
    run inside the window may re-ping — run the ALTER in supabase_schema.sql.
    """
    # Auth check
    if CRON_SECRET:
        auth = request.headers.get("Authorization", "")
        if auth != f"Bearer {CRON_SECRET}":
            raise HTTPException(status_code=401, detail="Unauthorized")

    from datetime import datetime, timedelta, timezone
    from discord_webhook import post_webhook

    now = datetime.now(timezone.utc)
    window_end = now + timedelta(minutes=REMINDER_WITHIN_MINUTES)

    try:
        events = _rows(supabase.table("events").select("*")
                       .gte("mass_time", now.isoformat())
                       .lte("mass_time", window_end.isoformat())
                       .execute())
    except Exception as exc:
        return {"ok": False, "error": str(exc), "checked": 0, "due": 0, "pinged": 0}

    due = _due_reminders(events, now)
    pinged_count = 0
    for event, mass_dt in due:
        if not any(s.get("discord_id") for s in (event.get("roster") or [])):
            continue  # Nobody assigned yet; leave unstamped so a later run can ping.
        try:
            await post_webhook({"content": _reminder_content(event, mass_dt, now)})
        except Exception:
            continue  # Don't stamp: next run retries.
        pinged_count += 1
        try:
            supabase_admin.table("events").update(
                {"reminder_sent_at": now.isoformat()}).eq("id", event.get("id")).execute()
        except Exception:
            pass  # Un-migrated DB (no reminder_sent_at column yet).

    return {"ok": True, "checked": len(events), "due": len(due), "pinged": pinged_count,
            "window": f"{now.isoformat()} to {window_end.isoformat()}"}


# ---------------------------------------------------------------------------
# Route: /caller — Shot Caller Command Center
# ---------------------------------------------------------------------------
@app.get("/caller", response_class=HTMLResponse)
async def caller_page(request: Request,
                      caller: Dict[str, Any] = Depends(require_shotcaller)):
    try:
        recent = _rows(supabase.table("events").select("*")
                       .order("created_at", desc=True).limit(20).execute())
    except Exception:
        recent = []
    try:
        presets = _rows(supabase.table("comp_presets").select("*")
                        .order("name").execute())
    except Exception:
        presets = []
    from weapons import WEAPON_CATALOG
    return templates.TemplateResponse(request, "caller.html", {
        "user": caller, "flash": None,
        "recent_events": recent, "presets": presets, "weapons": WEAPON_CATALOG,
    })


def _slot_names(slots) -> list:
    names = []
    for s in slots or []:
        name = s if isinstance(s, str) else (s.get("weapon") if isinstance(s, dict) else None)
        if name:
            names.append(name)
    return names


@app.post("/caller")
async def caller_create(request: Request,
                        caller: Dict[str, Any] = Depends(require_shotcaller)):
    import json as _json
    from datetime import datetime, timezone
    form = await request.form()
    title = (form.get("title") or "").strip()
    slot_weapons = [v for v in form.getlist("slot_weapon") if v]
    if not slot_weapons and form.get("preset_id"):
        try:
            resp = supabase.table("comp_presets").select("*") \
                .eq("id", form["preset_id"]).limit(1).execute()
            if resp.data:
                slot_weapons = _slot_names(resp.data[0].get("slots"))
        except Exception:
            pass
    # Search inputs (and preset names): keep only canonical catalog weapons.
    slot_weapons = [c for c in (_canonical_weapon_name(v) for v in slot_weapons) if c]
    if not title or not form.get("mass_time") or not slot_weapons:
        raise HTTPException(status_code=400,
                            detail="Title, mass-up time, and at least one slot are required.")
    try:
        mass_dt = datetime.fromisoformat(str(form["mass_time"]).replace("Z", "+00:00"))
        if mass_dt.tzinfo is None:
            mass_dt = mass_dt.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid mass-up time.")
    roster = [{"slot_idx": i, "weapon": w, "discord_id": None, "locked": False}
              for i, w in enumerate(slot_weapons)]
    note = str(form.get("description") or "").strip() or None
    payload = {
        "title": title, "mass_time": mass_dt.isoformat(),
        "created_by": caller["discord_id"], "roster": roster,
    }
    if note:
        payload["description"] = note
    try:
        resp = supabase_admin.table("events").insert(payload).execute()
    except Exception:
        if not note:
            raise
        # Un-migrated DB (no description column yet): create the event anyway
        # rather than failing. Run the ALTER TABLE in supabase_schema.sql to
        # start persisting notes.
        payload.pop("description", None)
        resp = supabase_admin.table("events").insert(payload).execute()
    if not resp.data:
        raise HTTPException(status_code=500, detail="Failed to create event.")
    event = resp.data[0]

    # Auto-signup the caller to their own event, then place them in a slot
    # matching their weapon build (if any) and lock that slot.
    try:
        supabase_admin.table("event_signups").upsert({
            "event_id": event["id"],
            "discord_id": caller["discord_id"],
        }).execute()
        caller_builds = get_player_builds(caller["discord_id"])
        if caller_builds:
            from autofill import AutofillEngine
            roster = [dict(s) for s in (event.get("roster") or [])]
            result = AutofillEngine({}).run(
                roster,
                [caller["discord_id"]],
                {caller["discord_id"]: caller_builds},
                allow_flex=False,
            )
            for a in result.assignments:
                if a.get("discord_id") == caller["discord_id"]:
                    for slot in roster:
                        if slot.get("slot_idx") == a["slot_idx"]:
                            slot["discord_id"] = a["discord_id"]
                            slot["locked"] = True
                    break
            _save_roster(event["id"], roster)
    except Exception:
        pass  # Event exists; auto-signup/assign is best-effort.

    event_link = f"{APP_BASE_URL}/event/{event['id']}"
    try:
        from discord_webhook import post_event_signup
        await post_event_signup({**event, "event_link": event_link})
    except Exception:
        pass  # Event exists; webhook failure must not block the redirect.
    return RedirectResponse(url=f"/event/{event['id']}", status_code=status.HTTP_303_SEE_OTHER)


def _parse_preset_form(form) -> tuple:
    """(name, canonical slots) from a save/edit-preset form, or raise 400.

    Slots come from repeated `slot_weapon` fields (the edit-preset form) or,
    when absent, the `slots_json` array the builder's save form posts.
    Names are canonicalised to catalog weapons (aliases resolve); a
    non-empty unknown/partial value is a 400 rather than a silently dropped
    slot. Duplicate weapons are kept — a comp may run multiples.
    """
    import json as _json
    name = str(form.get("name") or "").strip()
    raw = [v for v in form.getlist("slot_weapon") if v and str(v).strip()]
    if not raw:
        try:
            raw = _slot_names(_json.loads(form.get("slots_json") or "[]"))
        except Exception:
            raw = []
    slots = []
    for value in raw:
        if not value or not str(value).strip():
            continue
        canonical = _canonical_weapon_name(value)
        if not canonical:
            raise HTTPException(status_code=400, detail=f"Unknown weapon: {value}")
        slots.append(canonical)
    if not name or not slots:
        raise HTTPException(status_code=400, detail="Preset name and at least one slot are required.")
    return name, slots


def _get_preset_by_id(preset_id: str) -> Optional[Dict[str, Any]]:
    try:
        resp = supabase.table("comp_presets").select("*").eq("id", preset_id).limit(1).execute()
        return resp.data[0] if resp.data else None
    except Exception:
        return None


@app.post("/caller/presets")
async def caller_save_preset(request: Request,
                             caller: Dict[str, Any] = Depends(require_shotcaller)):
    form = await request.form()
    name, slots = _parse_preset_form(form)
    supabase_admin.table("comp_presets").insert({"name": name, "slots": slots}).execute()
    return RedirectResponse(url="/caller", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/caller/presets/{preset_id}")
@app.post("/caller/presets/{preset_id}/edit")
async def caller_update_preset(request: Request, preset_id: str,
                               caller: Dict[str, Any] = Depends(require_shotcaller)):
    """Rename and/or change the slots of a saved comp preset (caller only)."""
    if not _get_preset_by_id(preset_id):
        raise HTTPException(status_code=404, detail="Preset not found")
    form = await request.form()
    name, slots = _parse_preset_form(form)
    supabase_admin.table("comp_presets").update({"name": name, "slots": slots}) \
        .eq("id", preset_id).execute()
    return RedirectResponse(url="/caller", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/caller/presets/{preset_id}/delete")
async def caller_delete_preset(request: Request, preset_id: str,
                               caller: Dict[str, Any] = Depends(require_shotcaller)):
    """Remove a saved comp preset (caller only).

    Events already created from the preset keep their own roster copies —
    deleting the template has no effect on them.
    """
    if not _get_preset_by_id(preset_id):
        raise HTTPException(status_code=404, detail="Preset not found")
    supabase_admin.table("comp_presets").delete().eq("id", preset_id).execute()
    return RedirectResponse(url="/caller", status_code=status.HTTP_303_SEE_OTHER)


@app.post("/caller/events/{event_id}/complete")
async def caller_complete(request: Request, event_id: str,
                          caller: Dict[str, Any] = Depends(require_shotcaller)):
    raw = get_event_by_id(event_id)
    if not raw:
        raise HTTPException(status_code=404, detail="Event not found")
    if not raw.get("is_completed"):
        assigned = list(dict.fromkeys(
            s.get("discord_id") for s in (raw.get("roster") or []) if s.get("discord_id")))
        for pid in assigned:
            player = get_user_from_db(pid)
            if player:
                supabase_admin.table("players").update(
                    {"ctas_attended": (player.get("ctas_attended") or 0) + 1}) \
                    .eq("discord_id", pid).execute()
        supabase_admin.table("events").update({"is_completed": True}) \
            .eq("id", event_id).execute()
    return RedirectResponse(url="/caller", status_code=status.HTTP_303_SEE_OTHER)


# ---------------------------------------------------------------------------
# Auth routes: /auth/discord, /auth/callback, /auth/logout
# ---------------------------------------------------------------------------
@app.get("/auth/discord")
async def auth_discord(request: Request, next: Optional[str] = None):
    """Start the Discord OAuth flow, preserving the `next` parameter."""
    state = next or "landing"
    redirect_uri = DISCORD_REDIRECT_URI
    params = {
        "client_id": DISCORD_CLIENT_ID,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": "identify",
        "state": state,
        "prompt": "consent",
    }
    # Build the authorization URL.
    from urllib.parse import urlencode
    query = urlencode(params)
    return RedirectResponse(url=f"{DISCORD_AUTH_URL}?{query}")


@app.get("/auth/callback")
async def auth_callback(
    request: Request,
    code: str = None,
    state: str = None,
):
    """Handle the Discord OAuth callback; create a session and redirect."""
    if not code:
        return RedirectResponse(url="/auth/discord")

    try:
        user_info = await discord_exchange_code(code)
    except Exception as exc:
        return RedirectResponse(url=f"/?next=auth_error&error={exc}")

    discord_id = user_info.get("id")
    username = user_info.get("username") or user_info.get("display_name") or discord_id
    avatar_url = user_info.get("avatar")
    if avatar_url:
        avatar_url = f"https://cdn.discordapp.com/avatars/{discord_id}/{avatar_url}"

    # Load or create the player record in Supabase.
    player = get_user_from_db(discord_id)
    if not player:
        # Insert new player.
        try:
            supabase_admin.table("players").insert({
                "discord_id": discord_id,
                "username": username,
                "avatar_url": avatar_url,
                "is_shotcaller": False,
                "ctas_attended": 0,
            }).execute()
            player = {"discord_id": discord_id, "username": username, "avatar_url": avatar_url, "is_shotcaller": False, "ctas_attended": 0}
        except Exception as exc:
            return RedirectResponse(url=f"/?next=auth_error&error={exc}")

    # Create session cookie on the redirect itself (previously the cookie was
    # set on a discarded JSONResponse, so logins never persisted).
    token = create_session_token(player)
    target = _safe_next_url(state, default="/profile")
    resp = RedirectResponse(url=target)
    resp.headers.append(
        "Set-Cookie",
        f"{SESSION_COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax",
    )
    return resp


@app.get("/auth/logout")
async def auth_logout():
    """Clear the session cookie."""
    return Response(
        status_code=status.HTTP_303_SEE_OTHER,
        headers={"Set-Cookie": f"{SESSION_COOKIE_NAME}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax"},
    )


# ---------------------------------------------------------------------------
# Vercel serverless entrypoint
# ---------------------------------------------------------------------------
handler = app
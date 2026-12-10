"""Smoke tests: no network, no real Supabase/Discord.

Dummy env values let the Supabase client construct at import time; every
test below short-circuits before any DB/network call (no session cookie).
Run from the repo root:  python -m pytest tests/ -q
"""
import importlib.util
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.chdir(ROOT)
for key, val in {
    "SUPABASE_URL": "https://example.supabase.co",
    "SUPABASE_ANON_KEY": "test-anon-key",
    "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-key",
    "APP_SECRET_KEY": "test-secret",
    "APP_BASE_URL": "http://testserver",
}.items():
    os.environ.setdefault(key, val)
sys.path.insert(0, str(ROOT / "api"))

_spec = importlib.util.spec_from_file_location("litezvz_index", ROOT / "api" / "index.py")
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

from fastapi.testclient import TestClient  # noqa: E402

client = TestClient(_mod.app, raise_server_exceptions=False)
TEST_EVENT_ID = "00000000-0000-0000-0000-000000000001"


def test_landing_shows_discord_signin():
    r = client.get("/")
    assert r.status_code == 200
    assert "Sign in with Discord" in r.text
    assert "Team Comp Manager" in r.text  # current name (header, title, footer, hero)
    assert "Albion Guild CTA" not in r.text and "Albion CTA" not in r.text  # old branding gone


def test_profile_requires_login():
    r = client.get("/profile", follow_redirects=False)
    assert r.status_code == 307
    assert "/?next=/profile" in r.headers["location"]


def test_profile_save_requires_login():
    r = client.post("/profile/save", data={"choice_1": "X"}, follow_redirects=False)
    assert r.status_code == 307


def test_caller_requires_login():
    r = client.get("/caller", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/"


def test_event_requires_login_and_preserves_next():
    r = client.get(f"/event/{TEST_EVENT_ID}", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == f"/?next=/event/{TEST_EVENT_ID}"


def test_autofill_preserves_locked_slots():
    from autofill import AutofillEngine

    roster = [
        {"slot_idx": 0, "weapon": "Iron Sword", "discord_id": "lock1", "locked": True},
        {"slot_idx": 1, "weapon": "Iron Sword", "discord_id": None, "locked": False},
    ]
    builds = {
        "lock1": {"choice_1": "Iron Sword", "choice_2": None, "choice_3": None},
        "free1": {"choice_1": "Iron Sword", "choice_2": None, "choice_3": None},
    }
    result = AutofillEngine({}).run(roster, ["lock1", "free1"], builds)
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[0]["discord_id"] == "lock1" and by_idx[0]["locked"] is True
    assert by_idx[1]["discord_id"] == "free1"
    assert result.open_slots == []


def _icon(item_id):
    return f"https://render.albiononline.com/v1/item/{item_id}.png?size=64"


def test_summarize_comp_groups_counts_and_viewer_fit():
    roster = [
        {"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE",
         "icon_url": _icon("T4_2H_MACE"), "discord_id": "me", "locked": False},
        {"slot_idx": 1, "weapon": "Hallowfall", "item_id": "T4_MAIN_HOLYSTAFF_AVALON",
         "icon_url": _icon("T4_MAIN_HOLYSTAFF_AVALON"), "discord_id": "other", "locked": True},
        {"slot_idx": 2, "weapon": "Hallowfall", "item_id": "T4_MAIN_HOLYSTAFF_AVALON",
         "icon_url": _icon("T4_MAIN_HOLYSTAFF_AVALON"), "discord_id": None, "locked": False},
        {"slot_idx": 3, "weapon": "Malevolent Locus", "item_id": "T4_2H_ENIGMATICORB_MORGANA",
         "icon_url": _icon("T4_2H_ENIGMATICORB_MORGANA"), "discord_id": None, "locked": False},
    ]
    builds = {"choice_1": "Heavy Mace", "choice_2": "Hallowfall", "choice_3": None}
    s = _mod._summarize_comp(roster, viewer_builds=builds, viewer_discord_id="me")
    assert (s["comp_total"], s["comp_filled"], s["comp_open"], s["comp_locked"]) == (4, 2, 2, 1)
    assert [c["weapon"] for c in s["comp_summary"]] == ["Heavy Mace", "Hallowfall", "Malevolent Locus"]
    hallow = s["comp_summary"][1]
    assert (hallow["count"], hallow["filled"], hallow["open"]) == (2, 1, 1)
    assert hallow["viewer_choice_rank"] == 2
    assert s["viewer_assigned_weapons"] == ["Heavy Mace"]
    assert s["viewer_fit_weapons"] == ["Hallowfall"]


def test_roster_partial_shows_intended_comp_at_a_glance():
    slot_specs = [
        (0, "Heavy Mace", "T4_2H_MACE", "me", "Me", 1, False),
        (1, "Hallowfall", "T4_MAIN_HOLYSTAFF_AVALON", None, None, None, False),
        (2, "Hallowfall", "T4_MAIN_HOLYSTAFF_AVALON", None, None, None, False),
    ]
    builds = {"choice_1": "Heavy Mace", "choice_2": "Hallowfall", "choice_3": None}
    roster = []
    for idx, weapon, item_id, pid, username, rank, locked in slot_specs:
        roster.append({
            "slot_idx": idx, "weapon": weapon, "item_id": item_id,
            "icon_url": _icon(item_id), "discord_id": pid, "locked": locked,
            "assigned_username": username, "choice_rank": rank,
            "viewer_is_assigned": pid == "me",
            "viewer_choice_rank": _mod._build_choice_rank(builds, weapon),
        })
    event = {"roster": roster, "bench": []}
    event.update(_mod._summarize_comp(roster, builds, "me"))
    html = _mod.templates.get_template("partials/roster.html").render(event=event)
    assert "Intended Comp" in html
    assert _icon("T4_2H_MACE") in html  # glance strip icon (render API)
    assert "Hallowfall" in html and "×2" in html  # duplicate weapons grouped
    assert "You are assigned" in html and "Heavy Mace" in html
    assert "OPEN" in html  # unfilled intended slot stays visible


def test_caller_page_has_comp_builder_preview_and_recent_comp():
    from weapons import WEAPON_CATALOG
    html = _mod.templates.get_template("caller.html").render(
        user={"discord_id": "caller1", "username": "Caller", "is_shotcaller": True},
        flash=None, weapons=WEAPON_CATALOG, presets=[],
        recent_events=[{"id": TEST_EVENT_ID, "title": "Midnight Brawl",
                        "created_by": "caller1", "is_completed": False,
                        "roster": [{"weapon": "Heavy Mace"}, {"weapon": "Hallowfall"}]}],
    )
    assert "Intended comp preview" in html and 'id="comp-preview"' in html
    assert 'name="slot_weapon"' in html and "weapon-search" in html  # search input, not a <select>
    assert '<select name="slot_weapon"' not in html
    assert "MAX_SUGGESTIONS = 3" in html and ".slice(0, MAX_SUGGESTIONS)" in html  # top-3 autocomplete
    assert "render.albiononline.com/v1/item/" in html
    assert "caller-layout" in html and "100dvh" in html  # one-screen dashboard layout
    assert "2-slot comp" in html and "Heavy Mace" in html  # recent event shows its intended comp


def test_canonical_weapon_name_from_search_text():
    assert _mod._canonical_weapon_name("Heavy Mace") == "Heavy Mace"
    assert _mod._canonical_weapon_name("  heavy mace ") == "Heavy Mace"
    assert _mod._canonical_weapon_name("Locus") == "Malevolent Locus"  # legacy alias
    assert _mod._canonical_weapon_name("Heavy") is None  # partial text is not a weapon
    assert _mod._canonical_weapon_name("") is None
    assert _mod._canonical_weapon_name(None) is None


def test_profile_page_uses_weapon_search_inputs():
    from weapons import WEAPON_CATALOG
    html = _mod.templates.get_template("profile.html").render(
        user={"discord_id": "u1", "username": "U", "is_shotcaller": False},
        flash=None, weapons=WEAPON_CATALOG,
        builds={"choice_1": "Heavy Mace", "choice_2": None, "choice_3": "Hallowfall"},
    )
    for field in ("choice_1", "choice_2", "choice_3"):
        assert f'name="{field}"' in html and "weapon-search" in html
        assert f'<select name="{field}"' not in html
    assert "MAX_SUGGESTIONS = 3" in html
    assert _icon("T4_2H_MACE") in html  # saved 1st choice icon pre-filled


def test_event_page_slot_overrides_use_weapon_search():
    from weapons import WEAPON_CATALOG
    roster = [{"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE",
               "icon_url": _icon("T4_2H_MACE"), "discord_id": None, "locked": False,
               "assigned_username": None, "choice_rank": None,
               "viewer_is_assigned": False, "viewer_choice_rank": None}]
    event = {"id": TEST_EVENT_ID, "title": "Brawl", "mass_time_iso": "", "description": None,
             "roster": roster, "bench": [], "signed_players": [], "signed_up_discord_ids": []}
    event.update(_mod._summarize_comp(roster))
    html = _mod.templates.get_template("event.html").render(
        user={"discord_id": "c1", "username": "C", "is_shotcaller": True, "has_builds": True},
        flash=None, weapons=WEAPON_CATALOG, event=event,
    )
    assert 'name="weapon_override"' in html and "weapon-search" in html
    assert '<select name="weapon_override"' not in html
    assert 'name="discord_id"' in html  # player assignment remains a dropdown
    assert "MAX_SUGGESTIONS = 3" in html
    assert "caller-panel" in html and "slot-card" in html and "slot-grid" in html  # compact override cards
    assert "100dvh" in html  # one-screen layout


def test_post_webhook_returns_status_and_text(monkeypatch):
    """Regression: httpx `resp.text` is a property; calling it raised
    TypeError: 'str' object is not callable (surfaced as 'Ping failed: ...')."""
    import asyncio
    import discord_webhook

    captured = {}

    class FakeResp:
        status_code = 204
        text = ""  # property-style attribute, like httpx.Response.text

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc):
            return False

        async def post(self, url, data=None, headers=None):
            captured.update(url=url, data=data, headers=headers)
            return FakeResp()

    monkeypatch.setattr(discord_webhook, "DISCORD_WEBHOOK_URL",
                        "https://discord.com/api/webhooks/123/token")
    monkeypatch.setattr(discord_webhook.httpx, "AsyncClient", FakeAsyncClient)

    status, text = asyncio.run(discord_webhook.post_webhook({"content": "<@42>"}))
    assert (status, text) == (204, "")
    assert captured["url"] == "https://discord.com/api/webhooks/123/token"
    assert b"<@42>" in captured["data"]


def _flex_roster():
    return [
        {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": None, "locked": False},
        {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": None, "locked": False},
    ]


def _flex_builds():
    return {
        "a": {"choice_1": "Heavy Mace", "choice_2": None, "choice_3": None},
        # Neither of B's top 3 is in this comp at all.
        "b": {"choice_1": "Malevolent Locus", "choice_2": "Broadsword", "choice_3": "Longbow"},
    }


def test_autofill_flex_assigns_player_with_no_top3_match():
    from autofill import AutofillEngine
    result = AutofillEngine({}).run(_flex_roster(), ["a", "b"], _flex_builds())
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[0]["discord_id"] == "a" and by_idx[0]["choice_rank"] == 1 and by_idx[0]["flex"] is False
    assert by_idx[1]["discord_id"] == "b" and by_idx[1]["choice_rank"] is None and by_idx[1]["flex"] is True
    assert result.open_slots == [] and result.flex_slots == [1]


def test_autofill_without_flex_leaves_slot_open():
    from autofill import AutofillEngine
    result = AutofillEngine({}).run(_flex_roster(), ["a", "b"], _flex_builds(), allow_flex=False)
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[1]["discord_id"] is None and by_idx[1]["flex"] is False
    assert result.open_slots == [1] and result.flex_slots == []
    assert "b" not in {a["discord_id"] for a in result.assignments}  # B stays on the bench


def test_autofill_flex_preserve_assigned_keeps_existing_assignments():
    from autofill import AutofillEngine
    roster = [
        {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "a", "locked": False},
        {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": None, "locked": False},
    ]
    builds = {
        "a": {"choice_1": None, "choice_2": "Heavy Mace", "choice_3": None},
        "b": {"choice_1": "Heavy Mace", "choice_2": None, "choice_3": None},
    }
    # B would win slot 0 on preference/attendance in a normal run; preserve mode must not reshuffle A off it.
    result = AutofillEngine({"a": 0, "b": 99}).run(roster, ["a", "b"], builds, preserve_assigned=True)
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[0]["discord_id"] == "a" and by_idx[0]["choice_rank"] == 2 and by_idx[0]["flex"] is False
    assert by_idx[1]["discord_id"] == "b" and by_idx[1]["flex"] is True
    assert result.flex_slots == [1]


def test_autofill_options_parsing():
    assert _mod._autofill_options({}) == (True, False)  # old/direct callers default flex on
    assert _mod._autofill_options({"flex_toggle": "1", "allow_flex": "on"}) == (True, False)
    assert _mod._autofill_options({"flex_toggle": "1"}) == (False, False)  # unchecked checkbox
    assert _mod._autofill_options({"mode": "flex_fill"}) == (True, True)


def test_roster_partial_shows_flex_badge_and_counts():
    roster = [
        {"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE", "icon_url": _icon("T4_2H_MACE"),
         "discord_id": "me", "locked": False, "assigned_username": "Me", "choice_rank": None,
         "flex": True, "is_flex": True, "viewer_is_assigned": True, "viewer_choice_rank": None},
    ]
    event = {"roster": roster, "bench": []}
    event.update(_mod._summarize_comp(roster, viewer_discord_id="me"))
    assert event["comp_flex"] == 1 and event["comp_summary"][0]["flex"] == 1
    assert event["viewer_flex_weapons"] == ["Heavy Mace"]
    html = _mod.templates.get_template("partials/roster.html").render(event=event)
    assert "FLEX" in html and "not in your top 3" in html
    assert "1 flex" in html


def test_event_page_shows_note_and_ping_message_field():
    """Event note (description) displays; ping form has optional message field."""
    from weapons import WEAPON_CATALOG
    roster = [{"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE",
               "icon_url": _icon("T4_2H_MACE"), "discord_id": None, "locked": False,
               "assigned_username": None, "choice_rank": None,
               "viewer_is_assigned": False, "viewer_choice_rank": None}]
    event = {"id": TEST_EVENT_ID, "title": "Brawl", "mass_time_iso": "",
             "description": "Bring resistance sets!", "roster": roster, "bench": [],
             "signed_players": [], "signed_up_discord_ids": []}
    event.update(_mod._summarize_comp(roster))
    caller = {"discord_id": "c1", "username": "C", "is_shotcaller": True, "has_builds": True}
    html = _mod.templates.get_template("event.html").render(
        user=caller, flash=None, event=event, weapons=WEAPON_CATALOG)
    assert "Bring resistance sets!" in html  # note displayed
    assert "Description:" in html
    assert 'name="message"' in html  # optional ping message field
    assert "Optional message" in html


def test_reminders_endpoint_requires_auth_when_secret_set():
    """GET /api/reminders returns 401 without Bearer token when CRON_SECRET set."""
    import asyncio
    original = _mod.CRON_SECRET
    try:
        _mod.CRON_SECRET = "test-secret-123"
        # Mock request without auth header
        class FakeRequest:
            headers = {}
        try:
            asyncio.run(_mod.event_reminders(FakeRequest()))
            assert False, "should have raised"
        except Exception as e:
            assert "401" in str(e) or "Unauthorized" in str(e)
    finally:
        _mod.CRON_SECRET = original


def test_reminders_endpoint_no_auth_when_secret_unset():
    """GET /api/reminders works without auth when CRON_SECRET is empty (local dev)."""
    import asyncio
    original = _mod.CRON_SECRET
    original_sb = _mod.supabase
    try:
        _mod.CRON_SECRET = ""
        # Mock supabase to return no events
        class FakeResp:
            data = []
        class FakeTable:
            def select(self, *a, **k): return self
            def gte(self, *a, **k): return self
            def lte(self, *a, **k): return self
            def execute(self): return FakeResp()
        class FakeSB:
            def table(self, n): return FakeTable()
        _mod.supabase = FakeSB()

        class FakeRequest:
            headers = {}
        result = asyncio.run(_mod.event_reminders(FakeRequest()))
        assert result["ok"] is True
        assert result["checked"] == 0
        assert result["pinged"] == 0
    finally:
        _mod.CRON_SECRET = original
        _mod.supabase = original_sb

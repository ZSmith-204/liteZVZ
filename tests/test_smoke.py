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
    r = client.post("/profile/save", data={"weapon": "X"}, follow_redirects=False)
    assert r.status_code == 307


def test_caller_requires_login():
    r = client.get("/caller", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == "/"


def test_event_requires_login_and_preserves_next():
    r = client.get(f"/event/{TEST_EVENT_ID}", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == f"/?next=/event/{TEST_EVENT_ID}"


def test_safe_next_url_uses_login_page_convention():
    ev = f"/event/{TEST_EVENT_ID}"
    assert _mod._safe_next_url(ev) == ev
    assert _mod._safe_next_url(TEST_EVENT_ID) == ev  # legacy bare-uuid /profile links
    assert _mod._safe_next_url(f"http://testserver{ev}") == ev  # require_user absolute URLs: host dropped
    assert _mod._safe_next_url("/profile?next=/event/x") == "/profile?next=/event/x"
    assert _mod._safe_next_url(None) == "/profile"
    assert _mod._safe_next_url(None, default=None) is None
    assert _mod._safe_next_url("auth_error") == "/profile"
    assert _mod._safe_next_url("//evil.example/phish") == "/profile"
    assert _mod._safe_next_url("https://evil.example/phish") == "/phish"  # never leaves the app


def test_landing_next_points_at_event():
    r = client.get(f"/?next=/event/{TEST_EVENT_ID}")
    assert r.status_code == 200
    assert f"/auth/discord?next=/event/{TEST_EVENT_ID}" in r.text


def test_profile_with_next_requires_login_preserving_event():
    r = client.get(f"/profile?next=/event/{TEST_EVENT_ID}", follow_redirects=False)
    assert r.status_code == 307
    assert r.headers["location"] == f"/?next=/profile?next=/event/{TEST_EVENT_ID}"


def _override_user(monkeypatch=None, builds=None):
    user = {"discord_id": "u1", "username": "U", "is_shotcaller": False}
    _mod.app.dependency_overrides[_mod.get_current_user] = lambda: user
    if builds is not None:
        monkeypatch.setattr(_mod, "get_player_builds", lambda discord_id: builds)
    return user


def _fake_admin(captured):
    class FakeResp:
        data = []

    class FakeTable:
        def upsert(self, payload):
            captured.append(payload)
            return self

        def execute(self):
            return FakeResp()

    class FakeSB:
        def table(self, name):
            assert name == "player_builds"
            return FakeTable()

    return FakeSB()


def test_profile_page_carries_next_to_save_form(monkeypatch):
    _override_user(monkeypatch, builds=None)
    try:
        r = client.get(f"/profile?next=/event/{TEST_EVENT_ID}")
        assert r.status_code == 200
        assert f"/profile/save?next=/event/{TEST_EVENT_ID}" in r.text  # hx-post/action
        assert 'name="next"' in r.text  # hidden-field fallback
        plain = client.get("/profile")  # normal visit: nothing carried, stays on save
        assert "/profile/save?next=" not in plain.text and 'name="next"' not in plain.text
    finally:
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)


def test_profile_save_redirects_back_to_event_from_next(monkeypatch):
    """First-time user: event prompt -> /profile?next=/event/{id} -> save ->
    back on the event to sign up, without re-clicking the Discord link."""
    captured = []
    monkeypatch.setattr(_mod, "supabase_admin", _fake_admin(captured))
    _override_user(monkeypatch)
    try:
        hx = {"HX-Request": "true"}
        weapons = {"weapon": ["Heavy Mace", "Hallowfall"]}
        r = client.post(f"/profile/save?next=/event/{TEST_EVENT_ID}",
                        data=weapons, headers=hx, follow_redirects=False)
        assert r.status_code == 200 and "Builds saved!" in r.text
        assert r.headers.get("HX-Redirect") == f"/event/{TEST_EVENT_ID}"
        assert captured[0]["weapons"] == ["Heavy Mace", "Hallowfall"]  # form order = priority

        # Non-HTMX submit: 303 (POST->GET), not a 307 replaying the POST onto /event/{id}.
        r = client.post(f"/profile/save?next=/event/{TEST_EVENT_ID}",
                        data=weapons, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == f"/event/{TEST_EVENT_ID}"

        # No next: plain edit keeps the toast-on-profile behaviour.
        r = client.post("/profile/save", data=weapons, headers=hx)
        assert "Builds saved!" in r.text and "HX-Redirect" not in r.headers

        # Failed save (unknown weapon): stay put so the user can retry.
        r = client.post(f"/profile/save?next=/event/{TEST_EVENT_ID}",
                        data={"weapon": "Not A Weapon"}, headers=hx)
        assert "Save failed" in r.text and "HX-Redirect" not in r.headers

        # Blank rows are dropped, remaining order preserved.
        captured.clear()
        r = client.post("/profile/save", headers=hx,
                        data={"weapon": ["Hallowfall", "", "Heavy Mace"]})
        assert captured[0]["weapons"] == ["Hallowfall", "Heavy Mace"]

        # Legacy bare-uuid next (old event links) still lands on the event.
        r = client.post(f"/profile/save?next={TEST_EVENT_ID}",
                        data={"weapon": "Heavy Mace"}, headers=hx)
        assert r.headers.get("HX-Redirect") == f"/event/{TEST_EVENT_ID}"
    finally:
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)


def test_profile_save_duplicate_weapon_is_400(monkeypatch):
    """Duplicates are rejected outright (the UI blocks them live, so this
    needs a manual/crafted request); nothing is written."""
    captured = []
    monkeypatch.setattr(_mod, "supabase_admin", _fake_admin(captured))
    _override_user(monkeypatch)
    try:
        r = client.post("/profile/save", follow_redirects=False,
                        data={"weapon": ["Heavy Mace", "heavy mace"]})
        assert r.status_code == 400 and "Duplicate weapon" in r.text
        # Alias + canonical name of the same weapon collide too.
        r = client.post("/profile/save", follow_redirects=False,
                        data={"weapon": ["Locus", "Malevolent Locus"]})
        assert r.status_code == 400 and "Duplicate weapon" in r.text
        assert captured == []
    finally:
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)


def test_profile_save_requires_at_least_one_weapon(monkeypatch):
    captured = []
    monkeypatch.setattr(_mod, "supabase_admin", _fake_admin(captured))
    _override_user(monkeypatch)
    try:
        r = client.post(f"/profile/save?next=/event/{TEST_EVENT_ID}", headers={"HX-Request": "true"},
                        data={"weapon": ["", "  "]})
        assert "pick at least one weapon" in r.text
        assert "HX-Redirect" not in r.headers and captured == []
    finally:
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)


def test_row_weapons_normalises_new_and_legacy_shapes():
    assert _mod._row_weapons(None) == []
    assert _mod._row_weapons({"weapons": ["Heavy Mace", "Hallowfall"]}) == ["Heavy Mace", "Hallowfall"]
    assert _mod._row_weapons({"choice_1": "Heavy Mace", "choice_2": None,
                              "choice_3": "Hallowfall"}) == ["Heavy Mace", "Hallowfall"]
    assert _mod._row_weapons({"choice_2": "Hallowfall"}) == ["Hallowfall"]  # gaps compact
    assert _mod._row_weapons({"choice_1": "Heavy Mace", "choice_2": "heavy mace",
                              "choice_3": "Hallowfall"}) == ["Heavy Mace", "Hallowfall"]  # legacy dupes deduped
    assert _mod._row_weapons({"weapons": ["Old Weapon"]}) == ["Old Weapon"]  # unknown names kept at read
    deep = ["Broadsword", "Claymore", "Halberd", "Pike", "Heavy Mace"]
    assert _mod._build_choice_rank(deep, "heavy mace") == 5
    assert _mod._build_choice_rank(deep, "Longbow") is None


def test_signup_without_builds_links_to_profile_with_event_next(monkeypatch):
    _override_user(monkeypatch, builds=[])
    try:
        r = client.post(f"/event/{TEST_EVENT_ID}/signup", data={"action": "sign"})
        assert f"/profile?next=/event/{TEST_EVENT_ID}" in r.text
        assert f'/profile?next={TEST_EVENT_ID}"' not in r.text  # bare uuid was the bug
    finally:
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)


def test_event_page_without_builds_links_to_profile_with_event_next():
    from weapons import WEAPON_CATALOG
    roster = [{"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE",
               "icon_url": _icon("T4_2H_MACE"), "discord_id": None, "locked": False,
               "assigned_username": None, "choice_rank": None,
               "viewer_is_assigned": False, "viewer_choice_rank": None}]
    event = {"id": TEST_EVENT_ID, "title": "Brawl", "mass_time_iso": "", "description": None,
             "roster": roster, "bench": [], "signed_players": [], "signed_up_discord_ids": []}
    event.update(_mod._summarize_comp(roster))
    html = _mod.templates.get_template("event.html").render(
        user={"discord_id": "u1", "username": "U", "is_shotcaller": False, "has_builds": False},
        flash=None, weapons=WEAPON_CATALOG, event=event,
    )
    assert f'href="/profile?next=/event/{TEST_EVENT_ID}"' in html
    assert f'href="/profile?next={TEST_EVENT_ID}"' not in html  # bare uuid was the bug


def test_autofill_preserves_locked_slots():
    from autofill import AutofillEngine

    roster = [
        {"slot_idx": 0, "weapon": "Iron Sword", "discord_id": "lock1", "locked": True},
        {"slot_idx": 1, "weapon": "Iron Sword", "discord_id": None, "locked": False},
    ]
    builds = {
        "lock1": ["Iron Sword"],
        "free1": ["Iron Sword"],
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
    builds = ["Heavy Mace", "Hallowfall"]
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
    builds = ["Heavy Mace", "Hallowfall"]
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
        builds=["Heavy Mace", "Hallowfall"],
    )
    # One repeated `weapon` picker per saved weapon + blank trailing row
    # (+ the JS clone template's picker).
    assert html.count('name="weapon"') == 4
    assert "weapon-search" in html and '<select name="weapon"' not in html
    assert 'name="choice_1"' not in html and 'name="choice_2"' not in html
    assert "Priority #1" in html and "Priority #2" in html and "Add a weapon" in html
    assert "MAX_SUGGESTIONS = 3" in html
    assert _icon("T4_2H_MACE") in html  # top-priority weapon icon pre-filled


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
        "a": ["Heavy Mace"],
        # None of B's listed weapons is in this comp at all.
        "b": ["Malevolent Locus", "Broadsword", "Longbow"],
    }


def test_autofill_flex_assigns_player_with_no_list_match():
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


def test_pref_weight_preserves_top3_with_flat_tail():
    from autofill import pref_weight_for_rank
    assert [pref_weight_for_rank(r) for r in (1, 2, 3, 4, 5, 12)] == [100, 60, 30, 15, 15, 15]
    assert pref_weight_for_rank(None) == 0


def test_autofill_matches_weapon_beyond_top3_at_full_rank():
    """A weapon listed 5th is still a strict match (not flex), scored with
    the flat tail weight and recorded at its true rank."""
    from autofill import AutofillEngine
    roster = [{"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": None, "locked": False}]
    builds = {
        "deep": ["Broadsword", "Claymore", "Halberd", "Pike", "Heavy Mace"],  # rank 5
        "top": ["Heavy Mace"],                                                 # rank 1
    }
    # Top-ranked player wins the slot on preference alone (100 vs tail 15).
    result = AutofillEngine({}).run(roster, ["deep", "top"], builds)
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[0]["discord_id"] == "top" and by_idx[0]["choice_rank"] == 1
    # Alone, the deep-listed player still strict-matches at rank 5, not flex.
    result = AutofillEngine({}).run(roster, ["deep"], builds)
    by_idx = {a["slot_idx"]: a for a in result.assignments}
    assert by_idx[0]["discord_id"] == "deep" and by_idx[0]["choice_rank"] == 5
    assert by_idx[0]["flex"] is False


def test_autofill_flex_preserve_assigned_keeps_existing_assignments():
    from autofill import AutofillEngine
    roster = [
        {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "a", "locked": False},
        {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": None, "locked": False},
    ]
    builds = {
        "a": ["Hallowfall", "Heavy Mace"],  # Heavy Mace is priority #2
        "b": ["Heavy Mace"],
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
    assert "FLEX" in html and "not in your weapon list" in html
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
    assert "Note:" in html
    assert 'name="message"' in html  # optional ping message field
    assert "Optional message" in html
    assert 'action="/event/' + TEST_EVENT_ID + '/note"' in html  # caller note-edit form
    assert "Save Note" in html and "Bring resistance sets!" in html  # textarea prefilled


def test_reminder_due_filter_and_content():
    """_due_reminders: only future, uncompleted, not-yet-reminded events within
    the window are due; _reminder_content mentions roster + includes the note."""
    from datetime import datetime, timedelta, timezone
    now = datetime(2026, 12, 10, 19, 0, tzinfo=timezone.utc)

    def ev(id_, mins, **kw):
        base = {"id": id_, "title": f"E{id_}",
                "mass_time": (now + timedelta(minutes=mins)).isoformat(),
                "roster": [{"discord_id": "p1"}], "description": "Gate at bridge"}
        return {**base, **kw}

    events = [
        ev("due60", 60),                                            # due (~1h)
        ev("due30", 30),                                            # due (late-created catch-up)
        ev("toofar", 120),                                          # not yet
        ev("past", -5),                                             # already started
        ev("done", 60, is_completed=True),                         # completed
        ev("sent", 60, reminder_sent_at="2026-12-10T18:00:00+00:00"),  # already reminded
        {"id": "nodate", "mass_time": None, "roster": []},          # unparseable
    ]
    due = _mod._due_reminders(events, now)
    assert [e["id"] for e, _ in due] == ["due60", "due30"]

    content = _mod._reminder_content(due[0][0], due[0][1], now)
    assert "<@p1>" in content and "starts in ~60" in content
    assert "Note: Gate at bridge" in content  # event note rides along in the reminder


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


def test_caller_create_auto_signs_up_and_locks_matching_slot(monkeypatch):
    """Caller creates event -> auto signup -> autofill assigns to matching build slot -> locked."""
    captured = {"events": [], "event_signups": [], "roster_updates": []}

    class FakeResp:
        def __init__(self, data):
            self.data = data

    class FakeTable:
        def __init__(self, name):
            self.name = name
            self._pending = None

        def insert(self, payload):
            captured[self.name].append(payload)
            # Return the inserted payload with a generated id on execute().
            if self.name == "events":
                row = dict(payload)
                row["id"] = TEST_EVENT_ID
                self._pending = [row]
            else:
                self._pending = [payload]
            return self

        def upsert(self, payload):
            captured[self.name].append(payload)
            return self

        def update(self, payload):
            if self.name == "events":
                captured["roster_updates"].append(payload)
            return self

        def eq(self, *a, **k):
            return self

        def select(self, *a, **k):
            return self

        def limit(self, *a, **k):
            return self

        def execute(self):
            if self._pending is not None:
                return FakeResponse(self._pending)
            if self.name == "player_builds":
                return FakeResponse([{"discord_id": "caller1", "weapons": ["Heavy Mace", "Hallowfall"]}])
            if self.name == "events":
                return FakeResponse([{"id": TEST_EVENT_ID, "title": "Test", "roster": []}])
            return FakeResponse([])

    class FakeResponse:
        def __init__(self, data):
            self.data = [data] if isinstance(data, dict) else data

    class FakeSB:
        def table(self, name):
            assert name in ("events", "event_signups", "player_builds", "comp_presets", "players"), f"unexpected table {name}"
            return FakeTable(name)

    fake_sb = FakeSB()
    original_admin = _mod.supabase_admin
    original_sb = _mod.supabase
    try:
        _mod.supabase_admin = fake_sb
        _mod.supabase = fake_sb
        caller = {"discord_id": "caller1", "username": "Caller", "is_shotcaller": True}
        _mod.app.dependency_overrides[_mod.get_current_user] = lambda: caller
        _mod.app.dependency_overrides[_mod.require_shotcaller] = lambda: caller

        # Create an event with slots: Heavy Mace (matches caller #1 pick), Hallowfall (#2), Longbow (no match)
        r = client.post("/caller", data={
            "title": "Test Event",
            "mass_time": "2026-12-11T20:00:00",
            "slot_weapon": ["Heavy Mace", "Hallowfall", "Longbow"],
        }, follow_redirects=False)
        assert r.status_code == 303
        assert r.headers["location"] == f"/event/{TEST_EVENT_ID}"

        # Event was inserted
        assert len(captured["events"]) == 1
        assert captured["events"][0]["title"] == "Test Event"

        # Caller was auto-signed up (event_signups upsert called)
        assert len(captured["event_signups"]) == 1
        assert captured["event_signups"][0] == {"event_id": TEST_EVENT_ID, "discord_id": "caller1"}

        # Roster was updated with caller assigned to Heavy Mace slot (idx 0) and locked
        assert len(captured["roster_updates"]) == 1
        roster = captured["roster_updates"][0]["roster"]
        assert len(roster) == 3
        assert roster[0]["weapon"] == "Heavy Mace"
        assert roster[0]["discord_id"] == "caller1"
        assert roster[0]["locked"] is True
        # Other slots remain open and unlocked
        assert roster[1]["weapon"] == "Hallowfall"
        assert roster[1]["discord_id"] is None
        assert roster[1]["locked"] is False
        assert roster[2]["weapon"] == "Longbow"
        assert roster[2]["discord_id"] is None
    finally:
        _mod.supabase_admin = original_admin
        _mod.supabase = original_sb
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)
        _mod.app.dependency_overrides.pop(_mod.require_shotcaller, None)


def test_caller_create_without_builds_signs_up_but_no_assignment(monkeypatch):
    """Caller with no builds still gets auto-signed up, but no slot assignment/lock."""
    captured = {"events": [], "event_signups": [], "roster_updates": []}

    class FakeResp:
        def __init__(self, data):
            self.data = data

    class FakeTable:
        def __init__(self, name):
            self.name = name
            self._pending = None

        def insert(self, payload):
            captured[self.name].append(payload)
            if self.name == "events":
                row = dict(payload)
                row["id"] = TEST_EVENT_ID
                self._pending = [row]
            else:
                self._pending = [payload]
            return self

        def upsert(self, payload):
            captured[self.name].append(payload)
            return self

        def update(self, payload):
            if self.name == "events":
                captured["roster_updates"].append(payload)
            return self

        def eq(self, *a, **k):
            return self

        def select(self, *a, **k):
            return self

        def limit(self, *a, **k):
            return self

        def execute(self):
            if self._pending is not None:
                return FakeResponse(self._pending)
            if self.name == "player_builds":
                return FakeResponse([])  # no builds
            if self.name == "events":
                return FakeResponse([{"id": TEST_EVENT_ID, "title": "Test", "roster": []}])
            return FakeResponse([])

    class FakeResponse:
        def __init__(self, data):
            self.data = [data] if isinstance(data, dict) else data

    class FakeSB:
        def table(self, name):
            assert name in ("events", "event_signups", "player_builds", "comp_presets", "players")
            return FakeTable(name)

    fake_sb = FakeSB()
    original_admin = _mod.supabase_admin
    original_sb = _mod.supabase
    try:
        _mod.supabase_admin = fake_sb
        _mod.supabase = fake_sb
        caller = {"discord_id": "caller1", "username": "Caller", "is_shotcaller": True}
        _mod.app.dependency_overrides[_mod.get_current_user] = lambda: caller
        _mod.app.dependency_overrides[_mod.require_shotcaller] = lambda: caller

        r = client.post("/caller", data={
            "title": "Test Event",
            "mass_time": "2026-12-11T20:00:00",
            "slot_weapon": ["Heavy Mace"],
        }, follow_redirects=False)
        assert r.status_code == 303

        # Signed up even without builds
        assert len(captured["event_signups"]) == 1
        assert captured["event_signups"][0]["discord_id"] == "caller1"
        # No roster update (no assignment/lock when no builds)
        assert captured["roster_updates"] == []
    finally:
        _mod.supabase_admin = original_admin
        _mod.supabase = original_sb
        _mod.app.dependency_overrides.pop(_mod.get_current_user, None)
        _mod.app.dependency_overrides.pop(_mod.require_shotcaller, None)


# --- Retroactive comp edit: POST /event/{id}/comp (caller only) ---

def _comp_event(is_completed=False):
    return {
        "id": TEST_EVENT_ID, "title": "Brawl", "is_completed": is_completed,
        "mass_time": "2026-12-11T20:00:00+00:00",
        "roster": [
            {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "p1", "locked": True},
            {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": "p2", "locked": False},
            {"slot_idx": 2, "weapon": "Longbow", "discord_id": "p3", "locked": False},
        ],
    }


def _setup_comp_edit(monkeypatch, event, user):
    """Wire a mutable fake Supabase (events row only) + auth overrides."""
    captured = {"updates": []}

    class FakeResp:
        def __init__(self, data):
            self.data = data

    class FakeTable:
        def __init__(self, name):
            self.name = name

        def select(self, *a, **k):
            return self

        def eq(self, *a, **k):
            return self

        def limit(self, *a, **k):
            return self

        def in_(self, *a, **k):
            return self

        def update(self, payload):
            captured["updates"].append(payload)
            event.update(payload)
            return self

        def execute(self):
            return FakeResp([dict(event)] if self.name == "events" else [])

    class FakeSB:
        def table(self, name):
            return FakeTable(name)

    fake = FakeSB()
    monkeypatch.setattr(_mod, "supabase", fake)
    monkeypatch.setattr(_mod, "supabase_admin", fake)
    _mod.app.dependency_overrides[_mod.get_current_user] = lambda: user
    _mod.app.dependency_overrides[_mod.require_shotcaller] = lambda: user
    return captured


def _pop_auth_overrides():
    _mod.app.dependency_overrides.pop(_mod.get_current_user, None)
    _mod.app.dependency_overrides.pop(_mod.require_shotcaller, None)


_CALLER = {"discord_id": "c1", "username": "C", "is_shotcaller": True}


def test_rebuild_roster_preserves_by_existing_idx_and_never_double_assigns():
    old = [
        {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "p1", "locked": True},
        {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": "p2", "locked": False},
    ]
    # Duplicate existing idx: first row wins p1+lock, second starts OPEN.
    roster = _mod._rebuild_roster(old, [("Heavy Mace", "0"), ("Hallowfall", "0"),
                                        ("Longbow", "")])
    assert roster == [
        {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "p1", "locked": True},
        {"slot_idx": 1, "weapon": "Hallowfall", "discord_id": None, "locked": False},
        {"slot_idx": 2, "weapon": "Longbow", "discord_id": None, "locked": False},
    ]
    # No existing indexes at all: positional carry-over.
    roster = _mod._rebuild_roster(old, [("Broadsword", ""), ("Longbow", "")])
    assert [s["discord_id"] for s in roster] == ["p1", "p2"]
    assert roster[0]["locked"] is True


def test_event_comp_edit_keeps_assignees_locks_and_drops_removed_slots(monkeypatch):
    event = _comp_event()
    captured = _setup_comp_edit(monkeypatch, event, dict(_CALLER))
    try:
        hx = {"HX-Request": "true"}
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", headers=hx,
                        data={"slot_weapon": ["Broadsword", "Heavy Mace", "Longbow"],
                              "existing_slot_idx": ["1", "0", ""]},
                        follow_redirects=False)
        assert r.status_code == 200
        assert r.headers.get("HX-Redirect") == f"/event/{TEST_EVENT_ID}"
        assert "Broadsword" in r.text  # roster partial reflects the new comp
        roster = captured["updates"][0]["roster"]
        assert roster == [
            # Weapon changed in place: p2 stays (now flex), lock kept from old slot 1.
            {"slot_idx": 0, "weapon": "Broadsword", "discord_id": "p2", "locked": False},
            # Reordered row keeps old slot 0's player + lock.
            {"slot_idx": 1, "weapon": "Heavy Mace", "discord_id": "p1", "locked": True},
            # Brand-new slot starts OPEN; old slot 2 (p3) dropped -> bench.
            {"slot_idx": 2, "weapon": "Longbow", "discord_id": None, "locked": False},
        ]
        assert "p3" not in {s["discord_id"] for s in roster}

        # Non-HTMX submit: 303 to the event page.
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 303 and r.headers["location"] == f"/event/{TEST_EVENT_ID}"
        # No existing_slot_idx fields: positional fallback inherits slot 0 (p2/broadsword row).
        assert captured["updates"][1]["roster"] == [
            {"slot_idx": 0, "weapon": "Heavy Mace", "discord_id": "p2", "locked": False}]
    finally:
        _pop_auth_overrides()


def test_event_comp_edit_is_caller_only(monkeypatch):
    event = _comp_event()
    captured = _setup_comp_edit(
        monkeypatch, event, {"discord_id": "m1", "username": "M", "is_shotcaller": False})
    try:
        # Only get_current_user stays overridden: require_shotcaller runs for real.
        _mod.app.dependency_overrides.pop(_mod.require_shotcaller, None)
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 403  # logged-in non-caller
        assert captured["updates"] == []
        # Alias route is guarded too.
        r = client.post(f"/caller/events/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 403 and captured["updates"] == []
    finally:
        _pop_auth_overrides()

    # Logged out entirely: redirected to login, nothing written.
    captured2 = _setup_comp_edit(monkeypatch, _comp_event(), dict(_CALLER))
    _pop_auth_overrides()
    r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                    data={"slot_weapon": ["Heavy Mace"]})
    assert r.status_code == 307 and r.headers["location"] == "/"
    assert captured2["updates"] == []


def test_event_comp_edit_validation(monkeypatch):
    event = _comp_event()
    captured = _setup_comp_edit(monkeypatch, event, dict(_CALLER))
    try:
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Not A Weapon"]})
        assert r.status_code == 400 and "Unknown weapon" in r.text
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["", "  "]})
        assert r.status_code == 400 and "At least one slot" in r.text
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Heavy"]})  # partial text rejected
        assert r.status_code == 400
        assert captured["updates"] == []  # validation failures never write

        # Duplicate weapons are legal in a comp (multiple slots per weapon).
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Hallowfall", "hallowfall"]})
        assert r.status_code == 303
        assert [s["weapon"] for s in captured["updates"][0]["roster"]] == [
            "Hallowfall", "Hallowfall"]
    finally:
        _pop_auth_overrides()

    # Completed events are immutable.
    captured = _setup_comp_edit(monkeypatch, _comp_event(is_completed=True), dict(_CALLER))
    try:
        r = client.post(f"/event/{TEST_EVENT_ID}/comp", follow_redirects=False,
                        data={"slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 400 and captured["updates"] == []
    finally:
        _pop_auth_overrides()


def test_event_page_comp_editor_caller_only():
    from weapons import WEAPON_CATALOG
    roster = [{"slot_idx": 0, "weapon": "Heavy Mace", "item_id": "T4_2H_MACE",
               "icon_url": _icon("T4_2H_MACE"), "discord_id": None, "locked": False,
               "assigned_username": None, "choice_rank": None, "is_flex": False,
               "viewer_is_assigned": False, "viewer_choice_rank": None}]
    event = {"id": TEST_EVENT_ID, "title": "Brawl", "mass_time_iso": "", "description": None,
             "is_completed": False, "roster": roster, "bench": [], "signed_players": [],
             "signed_up_discord_ids": []}
    event.update(_mod._summarize_comp(roster))
    caller = {"discord_id": "c1", "username": "C", "is_shotcaller": True, "has_builds": True}
    html = _mod.templates.get_template("event.html").render(
        user=caller, flash=None, event=event, weapons=WEAPON_CATALOG)
    assert "Edit Team Comp" in html
    assert f'hx-post="/event/{TEST_EVENT_ID}/comp"' in html
    assert 'name="existing_slot_idx" value="0"' in html  # row identity for assignee carry-over
    assert 'id="add-comp-slot"' in html and "Save Comp" in html
    assert 'name="slot_weapon"' in html and "weapon-search" in html

    member = {"discord_id": "m1", "username": "M", "is_shotcaller": False, "has_builds": True}
    html = _mod.templates.get_template("event.html").render(
        user=member, flash=None, event=event, weapons=WEAPON_CATALOG)
    assert "Edit Team Comp" not in html and "/comp" not in html  # caller-only UI


# --- Preset edit/delete: POST /caller/presets/{id}[/edit|/delete] (caller only) ---

def _preset_store():
    return [
        {"id": "p1", "name": "Brawl", "slots": ["Heavy Mace", "Hallowfall"]},
        {"id": "p2", "name": "Gank", "slots": ["Longbow"]},
    ]


def _setup_presets(monkeypatch, store, user):
    """Wire a mutable fake Supabase (comp_presets only) + auth overrides."""
    class FakeResp:
        def __init__(self, data):
            self.data = data

    class FakeTable:
        def __init__(self, name):
            self.name = name
            self._filters, self._op, self._payload = [], None, None

        def select(self, *a, **k):
            return self

        def order(self, *a, **k):
            return self

        def insert(self, payload):
            self._op, self._payload = "insert", payload
            return self

        def update(self, payload):
            self._op, self._payload = "update", payload
            return self

        def delete(self):
            self._op = "delete"
            return self

        def eq(self, key, value):
            self._filters.append((key, value))
            return self

        def limit(self, *a, **k):
            return self

        def _matched(self):
            return [r for r in store
                    if all(r.get(k) == v for k, v in self._filters)]

        def execute(self):
            if self.name != "comp_presets":
                return FakeResp([])
            if self._op == "insert":
                row = dict(self._payload, id="p-new")
                store.append(row)
                return FakeResp([row])
            if self._op == "update":
                matched = self._matched()
                for row in matched:
                    row.update(self._payload)
                return FakeResp([dict(r) for r in matched])
            if self._op == "delete":
                for row in self._matched():
                    store.remove(row)
                return FakeResp([])
            return FakeResp([dict(r) for r in self._matched()])

    class FakeSB:
        def table(self, name):
            return FakeTable(name)

    fake = FakeSB()
    monkeypatch.setattr(_mod, "supabase", fake)
    monkeypatch.setattr(_mod, "supabase_admin", fake)
    _mod.app.dependency_overrides[_mod.get_current_user] = lambda: user
    _mod.app.dependency_overrides[_mod.require_shotcaller] = lambda: user
    return store


def test_preset_update_renames_and_replaces_slots(monkeypatch):
    store = _setup_presets(monkeypatch, _preset_store(), dict(_CALLER))
    try:
        # Edit-form shape: repeated slot_weapon fields, duplicates kept,
        # alias/case canonicalised.
        r = client.post("/caller/presets/p1",
                        data={"name": "Brawl 2.0",
                              "slot_weapon": ["Heavy Mace", "Longbow", "locus"]},
                        follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/caller"
        assert store[0] == {"id": "p1", "name": "Brawl 2.0",
                            "slots": ["Heavy Mace", "Longbow", "Malevolent Locus"]}
        assert store[1] == {"id": "p2", "name": "Gank", "slots": ["Longbow"]}  # untouched

        # /edit alias route works too.
        r = client.post("/caller/presets/p2/edit",
                        data={"name": "Gankers", "slot_weapon": ["Bow"]},
                        follow_redirects=False)
        assert r.status_code == 303
        assert store[1] == {"id": "p2", "name": "Gankers", "slots": ["Bow"]}
    finally:
        _pop_auth_overrides()


def test_preset_update_accepts_slots_json_and_validates(monkeypatch):
    import json as _json
    store = _setup_presets(monkeypatch, _preset_store(), dict(_CALLER))
    try:
        # Builder save-form shape: slots_json instead of slot_weapon fields.
        r = client.post("/caller/presets/p1",
                        data={"name": "Brawl", "slots_json": _json.dumps(["Hallowfall", "Hallowfall"])},
                        follow_redirects=False)
        assert r.status_code == 303
        assert store[0]["slots"] == ["Hallowfall", "Hallowfall"]  # duplicates kept

        before = [dict(p, slots=list(p["slots"])) for p in store]
        r = client.post("/caller/presets/p1", follow_redirects=False,
                        data={"name": "X", "slot_weapon": ["Not A Weapon"]})
        assert r.status_code == 400 and "Unknown weapon" in r.text
        r = client.post("/caller/presets/p1", follow_redirects=False,
                        data={"name": "X", "slot_weapon": ["Heavy"]})  # partial text
        assert r.status_code == 400
        r = client.post("/caller/presets/p1", follow_redirects=False,
                        data={"name": "", "slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 400 and "at least one slot" in r.text
        r = client.post("/caller/presets/p1", follow_redirects=False,
                        data={"name": "X", "slot_weapon": []})
        assert r.status_code == 400
        assert store == before  # validation failures never write

        # Save endpoint shares the parser: canonicalises slots_json too.
        r = client.post("/caller/presets", follow_redirects=False,
                        data={"name": "New", "slots_json": _json.dumps(["locus"])})
        assert r.status_code == 303
        assert store[-1] == {"id": "p-new", "name": "New", "slots": ["Malevolent Locus"]}
    finally:
        _pop_auth_overrides()


def test_preset_delete_removes_only_that_preset(monkeypatch):
    store = _setup_presets(monkeypatch, _preset_store(), dict(_CALLER))
    try:
        r = client.post("/caller/presets/p1/delete", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/caller"
        assert store == [{"id": "p2", "name": "Gank", "slots": ["Longbow"]}]

        # Deleting/updating a missing preset is a 404, not a silent no-op.
        r = client.post("/caller/presets/p1/delete", follow_redirects=False)
        assert r.status_code == 404
        r = client.post("/caller/presets/nope", follow_redirects=False,
                        data={"name": "X", "slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 404
        assert store == [{"id": "p2", "name": "Gank", "slots": ["Longbow"]}]
    finally:
        _pop_auth_overrides()


def test_preset_edit_delete_caller_only(monkeypatch):
    store = _setup_presets(
        monkeypatch, _preset_store(),
        {"discord_id": "m1", "username": "M", "is_shotcaller": False})
    try:
        # Only get_current_user stays overridden: require_shotcaller runs for real.
        _mod.app.dependency_overrides.pop(_mod.require_shotcaller, None)
        r = client.post("/caller/presets/p1", follow_redirects=False,
                        data={"name": "Hax", "slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 403  # logged-in non-caller
        r = client.post("/caller/presets/p1/delete", follow_redirects=False)
        assert r.status_code == 403
        r = client.post("/caller/presets", follow_redirects=False,
                        data={"name": "Hax", "slot_weapon": ["Heavy Mace"]})
        assert r.status_code == 403
        assert store == _preset_store()  # unchanged
    finally:
        _pop_auth_overrides()

    # Logged out entirely: redirected to login, nothing written.
    store = _setup_presets(monkeypatch, _preset_store(), dict(_CALLER))
    _pop_auth_overrides()
    r = client.post("/caller/presets/p1/delete", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/"
    assert store == _preset_store()


def test_caller_page_lists_presets_with_edit_and_delete():
    from weapons import WEAPON_CATALOG
    presets = [{"id": "p1", "name": "Brawl",
                "slots": ["Heavy Mace", {"weapon": "Hallowfall"}]}]
    html = _mod.templates.get_template("caller.html").render(
        user={"discord_id": "c1", "username": "C", "is_shotcaller": True},
        flash=None, weapons=WEAPON_CATALOG, presets=presets, recent_events=[])
    assert "Comp Presets" in html and "Brawl" in html
    assert 'action="/caller/presets/p1"' in html  # edit form (per-preset)
    assert 'action="/caller/presets/p1/delete"' in html  # delete form
    assert 'value="Brawl"' in html  # name prefilled in the edit form
    assert 'value="Heavy Mace"' in html and 'value="Hallowfall"' in html  # slot rows (str + dict shapes)
    assert 'name="slot_weapon"' in html and "weapon-search" in html
    assert "Save Changes" in html and ">Delete</button>" in html
    assert 'class="load-preset secondary" data-preset-id="p1"' in html
    assert "add-preset-slot" in html  # dynamic row-adding wired in JS

    html = _mod.templates.get_template("caller.html").render(
        user={"discord_id": "c1", "username": "C", "is_shotcaller": True},
        flash=None, weapons=WEAPON_CATALOG, presets=[], recent_events=[])
    assert "No saved presets yet" in html

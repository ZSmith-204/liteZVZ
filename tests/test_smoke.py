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

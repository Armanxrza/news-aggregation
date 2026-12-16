"""Sign-in, Auto Crawl and multi-source grouping tests.

Named `test_zz_*` so it runs after `test_core.py`: the fixture reloads the
database-bound modules, which would leave earlier-collected imports stale.
"""

from __future__ import annotations

import datetime
import importlib
import os
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

os.environ["DATABASE_URL"] = f"sqlite:///{(BACKEND / 'test_sajhanews.db').as_posix()}"
os.environ["ENABLE_CRAWL_SCHEDULER"] = "false"
os.environ["FRAMING_ENABLED"] = "false"
os.environ["EMBEDDING_ENABLED"] = "false"
os.environ["ANALYZE_ON_CRAWL"] = "false"

from fastapi.testclient import TestClient  # noqa: E402

import config  # noqa: E402
from services import auth as auth_service  # noqa: E402
from services.event_intelligence import extract_event_frame  # noqa: E402
from services.same_event import LexicalIndex, make_doc, match_documents  # noqa: E402

ADMIN_KEY = "test-admin-key"


def _index(*docs):
    return LexicalIndex(docs)


# --- Lexical grouping -------------------------------------------------------

POWER_CUT_A = (
    "शनिबार र आइतबार काठमाडौं र ललितपुरमा विद्युत् आपूर्ति कटौती हुने",
    "काठमाडौं । काठमाडौं उपत्यकाको विद्युत् आपूर्तिलाई थप भरपर्दो, गुणस्तरीय र दिगो बनाउन स्युचाटारस्थित 132 केभी सबस्टेसन स्तरोन्नति गर्ने भएकाले शनिबार बिहान 10 बजेदेखि अपराह्न 4 बजेसम्म",
)
POWER_CUT_B = (
    "काठमाडौँ र ललितपुरका यी स्थानमा २ दिन विद्युत् बन्द हुने",
    "काठमाडौँ उपत्यकाको विद्युत् आपूर्तिलाई थप भरपर्दो, गुणस्तरीय र दिगो बनाउन काठमाडौं र ललितपुरका विभिन्न ठाउँमा शनिबार र आइतबार स्युचाटारस्थित सबस्टेसन मर्मतसम्भार हुने",
)
MAYOR_ORDER = (
    "महिलाको स्वास्थ्य जोखिम घटाउने गरी काम गर्न निर्देशन",
    "काठमाडौँ । काठमाडौँ महानगरपालिकाका कार्यवाहक प्रमुख सुनिता डङ्गोलले गर्भवती, सुत्केरी र महिनावारी रोग",
)


def test_differently_worded_reports_of_one_event_match():
    first = make_doc(*POWER_CUT_A)
    second = make_doc(*POWER_CUT_B)
    match = match_documents(first, second, _index(first, second))
    assert match is not None
    assert match.score > 0.4


def test_unrelated_reports_sharing_a_city_do_not_match():
    power = make_doc(*POWER_CUT_A)
    mayor = make_doc(*MAYOR_ORDER)
    assert match_documents(power, mayor, _index(power, mayor)) is None


def test_nepali_event_frame_does_not_match_inside_a_name():
    frame = extract_event_frame(" ".join(MAYOR_ORDER), entities=[], topics=["Nepal"])
    assert "gold" not in frame["objects"]
    assert frame["action_family"] != "traffic_restriction"


def test_nepali_event_frame_still_matches_inflected_words():
    frame = extract_event_frame("तातोपानी नाकाबाट सुनसहित तीन जना पक्राउ", entities=[], topics=["Nepal"])
    assert "gold" in frame["objects"]
    assert frame["action_family"] == "legal_case"


# --- Auth service -----------------------------------------------------------


def test_password_hash_roundtrip():
    stored = auth_service.hash_password("correct horse battery")
    assert auth_service.verify_password("correct horse battery", stored)
    assert not auth_service.verify_password("wrong password!!", stored)


def test_token_roundtrip_and_tamper_detection():
    token = auth_service.create_token(7, "a@example.com")
    assert auth_service.decode_token(token)["sub"] == "7"
    head, payload, signature = token.split(".")
    forged = "A" * len(signature)
    assert auth_service.decode_token(f"{head}.{payload}.{forged}") is None
    assert auth_service.decode_token("not.a.token") is None
    assert auth_service.decode_token(None) is None


# --- API --------------------------------------------------------------------


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setenv("ADMIN_AUTH_DISABLED", "false")
    monkeypatch.setattr(config, "ADMIN_API_KEY", ADMIN_KEY)
    monkeypatch.setattr(config, "ADMIN_EMAILS", {"boss@example.com"})
    monkeypatch.setattr(config, "ALLOW_REGISTRATION", True)
    auth_service._failures.clear()

    import database
    import deps
    import jobs
    import auth_routes
    import main

    for module in (database, deps, jobs, auth_routes, main):
        importlib.reload(module)
    # The SQLite file may still be open (Windows), so reset tables instead of deleting it.
    database.Base.metadata.drop_all(bind=database.engine)
    database.init_db()
    return TestClient(main.app), jobs, main


def _register(client, email, password="a-long-password", name=None):
    return client.post("/api/auth/register", json={"email": email, "password": password, "name": name})


def test_register_login_and_me(api):
    client, _, _ = api
    created = _register(client, "Reader@Example.com", name="Reader")
    assert created.status_code == 200, created.text
    assert created.json()["user"]["email"] == "reader@example.com"
    assert created.json()["user"]["is_admin"] is False

    assert _register(client, "reader@example.com").status_code == 409
    assert _register(client, "short@example.com", password="short").status_code == 400

    bad = client.post("/api/auth/login", json={"email": "reader@example.com", "password": "nope-nope-nope"})
    assert bad.status_code == 401
    good = client.post("/api/auth/login", json={"email": "reader@example.com", "password": "a-long-password"})
    token = good.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["user"]["name"] == "Reader"
    assert client.get("/api/auth/me").status_code == 401


def test_login_is_throttled_after_repeated_failures(api):
    client, _, _ = api
    _register(client, "target@example.com")
    statuses = [
        client.post("/api/auth/login", json={"email": "target@example.com", "password": f"wrong-pass-{i}"}).status_code
        for i in range(10)
    ]
    assert statuses[0] == 401
    assert statuses[-1] == 429


def test_google_sign_in_is_rejected_without_configuration(api):
    client, _, _ = api
    response = client.post("/api/auth/google", json={"credential": "not-a-token"})
    assert response.status_code == 401


def test_auto_crawl_requires_admin(api):
    client, _, _ = api
    assert client.get("/api/auto-crawl").status_code == 401

    _register(client, "reader@example.com")
    token = client.post(
        "/api/auth/login", json={"email": "reader@example.com", "password": "a-long-password"}
    ).json()["token"]
    forbidden = client.get("/api/auto-crawl", headers={"Authorization": f"Bearer {token}"})
    assert forbidden.status_code == 403


def test_admin_email_cannot_be_claimed_with_a_password(api):
    client, _, _ = api
    response = _register(client, "Boss@Example.com")
    assert response.status_code == 403


def test_admin_user_and_api_key_can_configure_auto_crawl(api):
    client, _, _ = api
    import database

    token = _register(client, "editor@example.com").json()["token"]
    with database.SessionLocal() as db:
        db.query(database.User).filter(database.User.email == "editor@example.com").update({"is_admin": True})
        db.commit()
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/auth/me", headers=headers).json()["user"]["is_admin"] is True

    updated = client.put("/api/auto-crawl", json={"enabled": True, "interval_minutes": 30}, headers=headers)
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["enabled"] is True
    assert body["interval_minutes"] == 30

    via_key = client.get("/api/auto-crawl", headers={"X-Admin-Key": ADMIN_KEY})
    assert via_key.status_code == 200
    assert via_key.json()["enabled"] is True

    off = client.put("/api/auto-crawl", json={"enabled": False}, headers={"X-Admin-Key": ADMIN_KEY})
    assert off.json()["enabled"] is False


def test_auto_crawl_clamps_too_short_interval(api):
    client, jobs, _ = api
    response = client.put(
        "/api/auto-crawl",
        json={"enabled": True, "interval_minutes": 1},
        headers={"X-Admin-Key": ADMIN_KEY},
    )
    assert response.status_code == 200
    assert response.json()["interval_minutes"] == jobs.MIN_INTERVAL_MINUTES


def test_tick_only_crawls_when_enabled_and_due(api, monkeypatch):
    client, jobs, _ = api
    started: list[bool] = []
    monkeypatch.setattr(jobs, "run_auto_crawl_if_due", lambda: started.append(True))
    headers = {"X-Admin-Key": ADMIN_KEY}

    client.put("/api/auto-crawl", json={"enabled": False}, headers=headers)
    assert client.post("/api/auto-crawl/tick", headers=headers).json()["started"] is False
    assert started == []

    client.put("/api/auto-crawl", json={"enabled": True, "interval_minutes": 15}, headers=headers)
    first = client.post("/api/auto-crawl/tick", headers=headers).json()
    assert first["started"] is True
    assert started == [True]


def test_tick_waits_for_the_interval(api, monkeypatch):
    client, jobs, _ = api
    headers = {"X-Admin-Key": ADMIN_KEY}
    client.put("/api/auto-crawl", json={"enabled": True, "interval_minutes": 15}, headers=headers)

    import database

    with database.SessionLocal() as db:
        database.set_setting(db, "auto_crawl_last_run_at", datetime.datetime.utcnow().isoformat())
    started: list[bool] = []
    monkeypatch.setattr(jobs, "run_auto_crawl_if_due", lambda: started.append(True))

    response = client.post("/api/auto-crawl/tick", headers=headers).json()
    assert response["started"] is False
    assert started == []


def test_job_is_skipped_when_another_process_holds_database_lock(api, monkeypatch):
    _, jobs, _ = api
    ran: list[bool] = []

    @contextmanager
    def lock_unavailable():
        yield False

    monkeypatch.setattr(jobs, "_database_job_lock", lock_unavailable)
    assert jobs._run_exclusive("crawl", lambda: ran.append(True)) is False
    assert ran == []
    assert jobs.is_busy() is False


def test_skipped_scheduled_crawl_does_not_consume_interval(api, monkeypatch):
    _, jobs, _ = api
    import database

    with database.SessionLocal() as db:
        jobs.write_auto_crawl(db, enabled=True, interval_minutes=15)

    @contextmanager
    def lock_unavailable():
        yield False

    monkeypatch.setattr(jobs, "_database_job_lock", lock_unavailable)
    assert jobs.run_auto_crawl_if_due() is False
    with database.SessionLocal() as db:
        assert database.get_setting(db, jobs.KEY_LAST_RUN) is None


def test_public_stories_can_require_three_sources(api):
    client, _, main = api
    import database

    now = datetime.datetime.utcnow()
    with database.SessionLocal() as db:
        sources = [
            database.Source(name=f"Outlet {i}", domain=f"outlet{i}.example", language="ne", is_active=True)
            for i in range(3)
        ]
        db.add_all(sources)
        db.flush()
        trio = database.Story(ai_headline="Three outlets", topic="Nepal", created_at=now, updated_at=now)
        pair = database.Story(ai_headline="Two outlets", topic="Nepal", created_at=now, updated_at=now)
        db.add_all([trio, pair])
        db.flush()
        for index, source in enumerate(sources):
            db.add(database.Article(
                story_id=trio.id, source_id=source.id, original_headline=f"Trio report {index}",
                url=f"https://outlet{index}.example/trio", published_at=now, content_text="trio",
            ))
        for index, source in enumerate(sources[:2]):
            db.add(database.Article(
                story_id=pair.id, source_id=source.id, original_headline=f"Pair report {index}",
                url=f"https://outlet{index}.example/pair", published_at=now, content_text="pair",
            ))
        db.commit()
        trio_id, pair_id = trio.id, pair.id

    three = client.get("/api/stories", params={"min_sources": 3}).json()
    ids = [item["id"] for item in (three["items"] if isinstance(three, dict) else three)]
    assert ids == [trio_id]

    one = client.get("/api/stories", params={"min_sources": 1}).json()
    all_ids = {item["id"] for item in (one["items"] if isinstance(one, dict) else one)}
    assert {trio_id, pair_id} <= all_ids




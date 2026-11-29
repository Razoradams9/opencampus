"""M6.3: personalised learning intelligence (rules over real records)."""

from datetime import datetime, timedelta, timezone

import pytest

from app.ai.providers.base import ProviderError


def iso(delta):
    return (datetime.now(timezone.utc) + delta).isoformat()


def work(actor, subject_id, title, **extra):
    body = {"title": title, "instructions": "Do it.", "available_from": iso(timedelta(days=-5)), "due_at": iso(timedelta(days=2)), "max_marks": 10, **extra}
    a = actor.post(f"/api/academic/subjects/{subject_id}/assignments", body).json()
    actor.post(f"/api/academic/assignments/{a['id']}/publish")
    return a


def note(actor, subject_id, title):
    r = actor.post(f"/api/academic/subjects/{subject_id}/resources", {"title": title, "resource_type": "note", "body": "x"}).json()
    actor.post(f"/api/academic/resources/{r['id']}/publish")
    return r


def overview(actor):
    r = actor.get("/api/ai/learning/overview")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def studying(teaching):
    f, f2, admin = teaching["faculty"], teaching["faculty2"], teaching["admin"]
    soon = work(f, teaching["cs101"]["id"], "Soon PS", due_at=iso(timedelta(hours=30)))
    later = work(f, teaching["cs101"]["id"], "Later PS", due_at=iso(timedelta(days=10)))
    late_ok = work(f2, teaching["cs102"]["id"], "Late OK PS", due_at=iso(timedelta(days=-1)), late_policy="accept")
    closed = work(f2, teaching["cs102"]["id"], "Closed PS", due_at=iso(timedelta(days=-2)))
    graded = work(f, teaching["cs101"]["id"], "Graded PS", due_at=iso(timedelta(days=6)))
    n1 = note(f, teaching["cs101"]["id"], "Recursion notes")
    s = teaching["student"].post(f"/api/academic/assignments/{graded['id']}/submissions", {"body": "done"}).json()
    f.post(f"/api/academic/submissions/{s['id']}/grades", {"marks_awarded": 8, "feedback": "Nice work"})
    # A class tomorrow in CS101.
    room = admin.post("/api/academic/rooms", {"name": "Hall"}).json()
    assignment = f.get("/api/academic/faculty-assignments/me").json()[0]
    start = datetime.now(timezone.utc) + timedelta(hours=20)
    admin.post("/api/academic/timetable/sessions", {"faculty_assignment_id": assignment["id"], "room_id": room["id"],
               "start_at": start.isoformat(), "end_at": (start + timedelta(hours=1)).isoformat()})
    return {"soon": soon, "later": later, "late_ok": late_ok, "closed": closed, "graded": graded, "note": n1}


def test_overview_reflects_real_records(teaching, studying):
    o = overview(teaching["student"])
    states = {t["title"]: t["state"] for t in o["tasks"]}
    assert states == {"Soon PS": "upcoming", "Later PS": "upcoming", "Late OK PS": "overdue_open", "Closed PS": "overdue_closed", "Graded PS": "graded"}
    assert o["counts"] == {"upcoming": 2, "overdue": 2, "submitted": 0, "graded": 1, "resources": 1, "sessions_next_7_days": 1}
    graded = next(t for t in o["tasks"] if t["title"] == "Graded PS")
    assert graded["marks"] == 8 and graded["max_marks"] == 10
    cs101 = next(s for s in o["subjects"] if s["code"] == "CS101")
    assert cs101 == {**cs101, "resources": 1, "new_resources": 1, "assignments": 3, "submitted": 1, "graded": 1}
    assert cs101["next_session_at"] is not None
    assert next(s for s in o["subjects"] if s["code"] == "CS102")["assignments"] == 2
    assert [s["subject_code"] for s in o["sessions"]] == ["CS101"]


def test_recommendations_have_a_basis(teaching, studying):
    recs = overview(teaching["student"])["recommendations"]
    by_rule = {r["rule"]: r for r in recs}
    assert by_rule["deadline_soon"]["title"] == "Submit “Soon PS”" and by_rule["deadline_soon"]["priority"] == "high"
    assert [x["id"] for x in by_rule["deadline_soon"]["references"]] == [studying["soon"]["id"]]
    assert by_rule["late_window_open"]["references"][0]["id"] == studying["late_ok"]["id"]
    review = by_rule["review_before_deadline"]
    assert {x["kind"] for x in review["references"]} == {"assignment", "resource"}
    assert by_rule["prepare_class"]["subject_code"] == "CS101"
    assert by_rule["read_feedback"]["priority"] == "low"
    assert len(recs) <= 6
    # Priorities are ordered; every recommendation cites at least one record and has a rule.
    order = {"high": 0, "medium": 1, "low": 2}
    assert [order[r["priority"]] for r in recs] == sorted(order[r["priority"]] for r in recs)
    assert all(r["references"] and r["rule"] and r["created_at"] for r in recs)
    # Nothing for the far deadline or the closed one (no action possible).
    titles = " ".join(r["title"] for r in recs)
    assert "Later PS" not in titles and "Closed PS" not in titles


def test_ids_are_stable(teaching, studying):
    a = [r["id"] for r in overview(teaching["student"])["recommendations"]]
    b = [r["id"] for r in overview(teaching["student"])["recommendations"]]
    assert a == b


def test_submitting_clears_the_deadline_recommendation(teaching, studying):
    teaching["student"].post(f"/api/academic/assignments/{studying['soon']['id']}/submissions", {"body": "x"})
    rules = {r["rule"] for r in overview(teaching["student"])["recommendations"]}
    assert "deadline_soon" not in rules


def test_only_own_data_and_students_only(teaching, studying):
    # An unenrolled student gets an empty, honest overview.
    o = overview(teaching["student2"])
    assert o["tasks"] == [] and o["recommendations"] == [] and o["subjects"] == [] and o["counts"]["resources"] == 0
    for role in ("faculty", "admin"):
        r = teaching[role].get("/api/ai/learning/overview")
        assert r.status_code == 403 and r.json()["code"] == "students_only"
    assert teaching["other_student"].get("/api/ai/learning/overview").json()["tasks"] == []


def test_no_invented_metrics(teaching, studying):
    """The response carries no ability, risk, ranking or prediction fields."""
    o = overview(teaching["student"])
    flat = str(o).lower()
    for word in ("risk", "predict", "ability", "percentile", "rank", "score", "attendance"):
        assert word not in flat


def test_plan_uses_only_recommendations(teaching, studying, ai):
    ai.reply("1. Submit Soon PS today.\n2. Review the recursion notes.")
    r = teaching["student"].post("/api/ai/learning/plan")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["text"].startswith("1. Submit Soon PS")
    req = ai.requests[-1]
    assert req.history == [] and "Soon PS" in req.user_blocks[0]
    assert "Nice work" not in ai.last_prompt  # feedback text itself is not sent
    assert "Do it." not in ai.last_prompt  # no assignment instructions, only the recommendation lines
    assert set(body["based_on"]) == {x["id"] for x in overview(teaching["student"])["recommendations"]}


def test_plan_without_provider_or_on_failure(teaching, studying, app):
    r = teaching["student"].post("/api/ai/learning/plan")
    assert r.status_code == 503 and r.json()["code"] == "ai_unavailable"
    from app.ai.providers import get_provider
    from tests.ai_fakes import ScriptedProvider

    fake = ScriptedProvider().reply(ProviderError("ai_unreachable", "down", retryable=True))
    app.dependency_overrides[get_provider] = lambda: fake
    r = teaching["student"].post("/api/ai/learning/plan")
    assert r.status_code == 503 and r.json()["code"] == "ai_unreachable"
    app.dependency_overrides.pop(get_provider)

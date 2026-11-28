"""M5.2: member management, history and invitations."""

import itertools
import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import ProgrammingError

from app.db.session import session_factory, set_db_context
from app.models import Invitation, MembershipEvent, MembershipRole
from tests.helpers import PASSWORD, Actor, login, make_user, membership_of

_IP = itertools.count(1)


def device(make_client):
    return make_client(client_host=f"10.200.{next(_IP) // 256}.{next(_IP) % 256}")


def invite(admin, email, role="student"):
    r = admin.post("/api/admin/invitations", {"email": email, "role": role})
    assert r.status_code == 201, r.text
    body = r.json()
    return body, body["accept_url"].split("#token=")[1]


# ---- Listing and detail ------------------------------------------------------------


def test_member_listing_search_and_filters(college):
    admin = college["admin"]
    everyone = admin.get("/api/admin/members").json()
    assert [m["full_name"] for m in everyone] == ["Ada Prof", "Aldermoor Admin", "Maya Okafor", "Ravi Shah"]
    assert [m["full_name"] for m in admin.get("/api/admin/members?role=student").json()] == ["Maya Okafor", "Ravi Shah"]
    assert [m["email"] for m in admin.get("/api/admin/members?q=OKAF").json()] == ["maya@aldermoor.example"]
    assert [m["full_name"] for m in admin.get("/api/admin/members?q=prof@").json()] == ["Ada Prof"]
    # % and _ are literal, not wildcards.
    assert admin.get("/api/admin/members?q=%25").json() == []
    admin.patch(f"/api/admin/members/{college['student2'].membership_id}", {"status": "suspended"})
    assert [m["full_name"] for m in admin.get("/api/admin/members?status=suspended").json()] == ["Ravi Shah"]
    assert len(admin.get("/api/admin/members?limit=2").json()) == 2


def test_member_detail_with_academic_records_and_history(teaching):
    admin = teaching["admin"]
    d = admin.get(f"/api/admin/members/{teaching['student'].membership_id}").json()
    assert d["full_name"] == "Maya Okafor" and d["manageable"] is True and d["is_self"] is False
    assert [(e["course_code"], e["status"]) for e in d["enrolments"]] == [("BSC-CS", "active")]
    f = admin.get(f"/api/admin/members/{teaching['faculty'].membership_id}").json()
    assert [t["subject_code"] for t in f["teaching"]] == ["CS101"]
    me = admin.get(f"/api/admin/members/{teaching['admin'].membership_id}").json()
    assert me["is_self"] is True and me["manageable"] is False


# ---- Role changes, suspension, history ------------------------------------------------


def test_role_change_and_suspension_with_history(college):
    admin, student = college["admin"], college["student"]
    mid = student.membership_id
    assert admin.patch(f"/api/admin/members/{mid}", {"role": "faculty"}).json()["role"] == "faculty"
    suspended = admin.patch(f"/api/admin/members/{mid}", {"status": "suspended"}).json()
    assert suspended["status"] == "suspended"
    # Suspension applies to the member's very next request.
    r = student.get("/api/academic/courses")
    assert r.status_code == 403 and r.json()["code"] == "tenant_access_denied"
    admin.patch(f"/api/admin/members/{mid}", {"status": "active"})
    assert student.get("/api/academic/courses").status_code == 200
    # The role change also applies immediately: faculty cannot read their old student scope.
    assert student.get("/api/academic/resources/managed").status_code == 200

    history = admin.get(f"/api/admin/members/{mid}").json()["history"]
    kinds = [(h["kind"], h["from_role"], h["to_role"], h["actor_name"]) for h in history]
    assert kinds == [
        ("reactivated", None, None, "Aldermoor Admin"),
        ("suspended", None, None, "Aldermoor Admin"),
        ("role_changed", "student", "faculty", "Aldermoor Admin"),
    ]


def test_protected_role_rules(college):
    admin = college["admin"]
    # Never yourself; never another college admin; never grant college_admin.
    assert admin.patch(f"/api/admin/members/{admin.membership_id}", {"status": "suspended"}).json()["code"] == "cannot_modify_self"
    assert admin.patch(f"/api/admin/members/{college['student'].membership_id}", {"role": "college_admin"}).status_code == 422
    for body in ({"is_platform_admin": True}, {"user_id": str(uuid.uuid4())}, {"institution_id": str(uuid.uuid4())}):
        assert admin.patch(f"/api/admin/members/{college['student'].membership_id}", body).status_code == 422


def test_cannot_modify_other_admin(college, make_client):
    second = make_user("second@aldermoor.example", [(college["aldermoor"], MembershipRole.college_admin)], name="Second Admin")
    mid = membership_of(second, college["aldermoor"]).id
    r = college["admin"].patch(f"/api/admin/members/{mid}", {"status": "suspended"})
    assert r.status_code == 403 and r.json()["code"] == "cannot_modify_admin"


def test_events_are_append_only(college):
    college["admin"].patch(f"/api/admin/members/{college['student'].membership_id}", {"role": "faculty"})
    with session_factory()() as db:
        set_db_context(db, tenant_id=college["aldermoor"].id)
        assert db.scalar(select(func.count()).select_from(MembershipEvent)) >= 1
        for sql in ("UPDATE membership_events SET via = 'x'", "DELETE FROM membership_events"):
            with pytest.raises(ProgrammingError, match="permission denied"):
                db.execute(text(sql))
            db.rollback()
            set_db_context(db, tenant_id=college["aldermoor"].id)


# ---- Last-admin protection (platform operator path) ------------------------------------


@pytest.fixture
def operator(make_client):
    make_user("root@platform.example", [], platform_admin=True)
    c = device(make_client)
    return Actor(c, login(c, "root@platform.example"), None)


def test_last_admin_cannot_be_removed(college, operator):
    mid = college["admin"].membership_id
    for body in ({"role": "faculty"}, {"status": "suspended"}):
        r = operator.patch(f"/api/platform/institutions/aldermoor/members/{mid}", body)
        assert r.status_code == 409 and r.json()["code"] == "last_admin"
    # With a second admin appointed, the first may be demoted.
    second = make_user("second@aldermoor.example", [], name="Second Admin")
    assert operator.post("/api/platform/institutions/aldermoor/admins", {"email": "second@aldermoor.example"}).status_code == 201
    assert operator.patch(f"/api/platform/institutions/aldermoor/members/{mid}", {"role": "faculty"}).json()["role"] == "faculty"
    second_mid = membership_of(second, college["aldermoor"]).id
    assert operator.patch(f"/api/platform/institutions/aldermoor/members/{second_mid}", {"status": "suspended"}).json()["code"] == "last_admin"
    # The demoted admin lost admin access on the next request.
    assert college["admin"].get("/api/admin/overview").status_code == 403


def test_platform_member_change_requires_platform_admin(college):
    r = college["admin"].patch(f"/api/platform/institutions/aldermoor/members/{college['student'].membership_id}", {"role": "college_admin"})
    assert r.status_code == 403 and r.json()["code"] == "platform_admin_required"


def test_platform_member_change_stays_in_named_institution(college, operator):
    # A Halvard membership id addressed under Aldermoor's slug is not found.
    r = operator.patch(f"/api/platform/institutions/aldermoor/members/{college['other_student'].membership_id}", {"role": "faculty"})
    assert r.status_code == 404


# ---- Invitations ---------------------------------------------------------------------


def test_invitation_lifecycle_new_account(college, make_client):
    admin = college["admin"]
    created, token = invite(admin, "New.Person@Example.org", role="faculty")
    assert created["status"] == "pending" and created["email"] == "new.person@example.org" and created["role"] == "faculty"
    assert created["delivery"] == "dev_file"  # test config: saved locally, not delivered
    assert "token_hash" not in created and token not in str({k: v for k, v in created.items() if k != "accept_url"})

    anon = device(make_client)
    info = anon.post("/api/invitations/lookup", json={"token": token}).json()
    assert info == {**info, "institution_slug": "aldermoor", "role": "faculty", "status": "pending", "account_exists": False}

    r = anon.post("/api/invitations/register", json={"token": token, "full_name": "New Person", "password": PASSWORD})
    assert r.status_code == 201, r.text
    me = r.json()["me"]
    assert me["active_institution"]["slug"] == "aldermoor" and me["active_institution"]["role"] == "faculty"
    assert me["user"]["email"] == "new.person@example.org" and me["user"]["is_platform_admin"] is False

    # Single use.
    again = device(make_client).post("/api/invitations/register", json={"token": token, "full_name": "X", "password": PASSWORD})
    assert again.status_code == 410 and again.json()["code"] == "invitation_accepted"
    listed = admin.get("/api/admin/invitations?status=accepted").json()
    assert [i["email"] for i in listed] == ["new.person@example.org"]
    new = [m for m in admin.get("/api/admin/members?q=new person").json()]
    history = admin.get(f"/api/admin/members/{new[0]['membership_id']}").json()["history"]
    assert [(h["kind"], h["via"], h["to_role"]) for h in history] == [("joined", "invitation", "faculty")]


def test_existing_user_accepts_without_duplicate_identity(college, make_client):
    # Tomas already has an account (Halvard student). He joins Aldermoor too.
    admin = college["admin"]
    _, token = invite(admin, "tomas@halvard.example")
    tomas = college["other_student"]
    assert tomas.client.post("/api/invitations/lookup", json={"token": token}).json()["account_exists"] is True
    r = tomas.post("/api/invitations/accept", {"token": token})
    assert r.status_code == 200, r.text
    me = r.json()
    assert me["active_institution"]["slug"] == "aldermoor"
    assert sorted(m["institution"]["slug"] for m in me["memberships"]) == ["aldermoor", "halvard"]
    # Registering again with that token is refused; no second user exists.
    r = device(make_client).post("/api/invitations/register", json={"token": token, "full_name": "Dup", "password": PASSWORD})
    assert r.status_code == 410
    with session_factory()() as db:
        from app.models import User

        assert db.scalar(select(func.count()).select_from(User).where(User.email == "tomas@halvard.example")) == 1


def test_account_exists_must_sign_in(college, make_client):
    _, token = invite(college["admin"], "tomas@halvard.example")
    r = device(make_client).post("/api/invitations/register", json={"token": token, "full_name": "Impostor", "password": PASSWORD})
    assert r.status_code == 409 and r.json()["code"] == "account_exists"


def test_wrong_account_cannot_accept(college):
    _, token = invite(college["admin"], "someone.else@example.org")
    r = college["other_student"].post("/api/invitations/accept", {"token": token})
    assert r.status_code == 403 and r.json()["code"] == "invitation_email_mismatch"


def test_expired_and_revoked_invitations(college, make_client):
    admin = college["admin"]
    expired, token = invite(admin, "late@example.org")
    with session_factory()() as db:
        set_db_context(db, tenant_id=college["aldermoor"].id)
        db.execute(text("UPDATE invitations SET created_at = now() - interval '9 days', expires_at = now() - interval '2 days' WHERE id = :id"), {"id": expired["id"]})
        db.commit()
    anon = device(make_client)
    assert anon.post("/api/invitations/lookup", json={"token": token}).json()["status"] == "expired"
    r = anon.post("/api/invitations/register", json={"token": token, "full_name": "Late", "password": PASSWORD})
    assert r.status_code == 410 and r.json()["code"] == "invitation_expired"
    # A new invitation for the same email retires the expired one.
    fresh, fresh_token = invite(admin, "late@example.org")
    assert {i["status"] for i in admin.get("/api/admin/invitations").json()} == {"pending", "revoked"}

    revoked = admin.post(f"/api/admin/invitations/{fresh['id']}/revoke").json()
    assert revoked["status"] == "revoked"
    r = device(make_client).post("/api/invitations/register", json={"token": fresh_token, "full_name": "Late", "password": PASSWORD})
    assert r.status_code == 410 and r.json()["code"] == "invitation_revoked"


def test_invitation_validation_and_duplicates(college):
    admin = college["admin"]
    for body in (
        {"email": "x@example.org", "role": "college_admin"},
        {"email": "x@example.org", "role": "platform_admin"},
        {"email": "not-an-email", "role": "student"},
        {"email": "x@example.org", "role": "student", "institution_id": str(uuid.uuid4())},
    ):
        assert admin.post("/api/admin/invitations", body).status_code == 422
    assert admin.post("/api/admin/invitations", {"email": "maya@aldermoor.example", "role": "student"}).json()["code"] == "already_member"
    invite(admin, "dup@example.org")
    assert admin.post("/api/admin/invitations", {"email": "DUP@example.org", "role": "faculty"}).json()["code"] == "invitation_pending"


def test_invalid_token(client):
    r = client.post("/api/invitations/lookup", json={"token": "x" * 43})
    assert r.status_code == 404
    assert client.post("/api/invitations/lookup", json={"token": "short"}).status_code == 422


def test_token_lookup_sees_only_its_own_row(college):
    """The token policy exposes exactly one invitation, never a list or another tenant's."""
    invite(college["admin"], "a@example.org")
    _, halvard_token = invite(college["other_admin"], "b@example.org")
    from app.services.admin.invitations import hash_token

    with session_factory()() as db:
        assert db.scalar(select(func.count()).select_from(Invitation)) == 0  # no context: nothing
        db.execute(text("SELECT set_config('app.invitation_token', :h, true)"), {"h": hash_token(halvard_token)})
        assert [i.email for i in db.scalars(select(Invitation))] == ["b@example.org"]


def test_invitation_cannot_be_reused_across_institutions(college):
    # Halvard's invitation only ever creates a Halvard membership.
    _, token = invite(college["other_admin"], "maya@aldermoor.example")
    me = college["student"].post("/api/invitations/accept", {"token": token}).json()
    assert me["active_institution"]["slug"] == "halvard"
    roles = {m["institution"]["slug"]: m["role"] for m in me["memberships"]}
    assert roles == {"aldermoor": "student", "halvard": "student"}


def test_suspended_member_cannot_rejoin_by_invitation(college):
    """A suspended Aldermoor member invited by Halvard joins Halvard only;
    their Aldermoor suspension is untouched."""
    college["admin"].patch(f"/api/admin/members/{college['student'].membership_id}", {"status": "suspended"})
    _, token = invite(college["other_admin"], "maya@aldermoor.example")
    me = college["student"].post("/api/invitations/accept", {"token": token}).json()
    statuses = {m["institution"]["slug"]: m["status"] for m in me["memberships"]}
    assert statuses == {"aldermoor": "suspended", "halvard": "active"}


# ---- Access control --------------------------------------------------------------------


@pytest.mark.parametrize("role", ["student", "faculty"])
def test_non_admins_denied(college, role):
    actor = college[role]
    checks = [
        actor.get("/api/admin/members"),
        actor.get(f"/api/admin/members/{college['student'].membership_id}"),
        actor.patch(f"/api/admin/members/{college['student2'].membership_id}", {"status": "suspended"}),
        actor.get("/api/admin/invitations"),
        actor.post("/api/admin/invitations", {"email": "x@example.org", "role": "student"}),
    ]
    assert [r.status_code for r in checks] == [403] * len(checks)


def test_cross_tenant_denial(college):
    admin, other = college["admin"], college["other_admin"]
    foreign = college["other_student"].membership_id
    assert admin.get(f"/api/admin/members/{foreign}").status_code == 404
    assert admin.patch(f"/api/admin/members/{foreign}", {"status": "suspended"}).status_code == 404
    assert all(m["email"].endswith("@aldermoor.example") for m in admin.get("/api/admin/members").json())
    theirs, _ = invite(other, "z@example.org")
    assert admin.post(f"/api/admin/invitations/{theirs['id']}/revoke").status_code == 404
    assert admin.get("/api/admin/invitations").json() == []

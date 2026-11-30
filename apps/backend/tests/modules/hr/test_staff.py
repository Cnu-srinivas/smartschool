"""Staff directory, departments/designations, status, login accounts, documents, timeline,
import, ID card, HR settings."""

from __future__ import annotations

from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.core_staff.models import Staff
from app.modules.users.models import User
from tests.factories import Factory, auth_headers
from tests.modules.hr.conftest import API, HrFactory, error_code

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f"
    b"\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00\x00\x00"
    b"\x00IEND\xaeB`\x82"
)


def local_path(url: str) -> str:
    parsed = httpx.URL(url)
    return f"{parsed.path}?{parsed.query.decode()}"


async def audit_actions(
    client: httpx.AsyncClient, headers: dict[str, str], entity: str, entity_id: Any
) -> list[str]:
    res = await client.get(
        f"{API}/audit-logs",
        headers=headers,
        params={"entity_type": entity, "entity_id": str(entity_id)},
    )
    assert res.status_code == 200, res.text
    return [row["action"] for row in res.json()["items"]]


# --- Departments / designations ---------------------------------------------------------------


async def test_department_crud_and_delete_conflict(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    res = await client.post(
        f"{API}/departments", json={"name": "Science"}, headers=superadmin_headers
    )
    assert res.status_code == 201, res.text
    dep_id = res.json()["id"]

    dup = await client.post(
        f"{API}/departments", json={"name": "science"}, headers=superadmin_headers
    )
    assert dup.status_code == 409

    res = await client.patch(
        f"{API}/departments/{dep_id}", json={"name": "Sciences"}, headers=superadmin_headers
    )
    assert res.json()["name"] == "Sciences"

    await hr.staff(department_id=dep_id)
    listing = await client.get(
        f"{API}/departments", headers=superadmin_headers, params={"q": "Scien"}
    )
    item = next(i for i in listing.json()["items"] if i["id"] == dep_id)
    assert item["staff_count"] == 1

    blocked = await client.delete(f"{API}/departments/{dep_id}", headers=superadmin_headers)
    assert blocked.status_code == 409
    assert error_code(blocked) == "in_use"
    assert "create" in await audit_actions(client, superadmin_headers, "department", dep_id)


async def test_designation_delete_when_unused(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/designations", json={"name": "Clerk"}, headers=superadmin_headers
    )
    des_id = res.json()["id"]
    res = await client.delete(f"{API}/designations/{des_id}", headers=superadmin_headers)
    assert res.status_code == 204
    listing = await client.get(f"{API}/designations", headers=superadmin_headers)
    assert des_id not in [i["id"] for i in listing.json()["items"]]


async def test_masters_permissions_and_validation(
    client: httpx.AsyncClient, headers_for: Any
) -> None:
    viewer = await headers_for("department:view")
    assert (await client.get(f"{API}/departments", headers=viewer)).status_code == 200
    denied = await client.post(f"{API}/departments", json={"name": "X"}, headers=viewer)
    assert denied.status_code == 403
    assert error_code(denied) == "permission_denied"
    assert (await client.get(f"{API}/designations", headers=viewer)).status_code == 403
    adder = await headers_for("designation:add")
    bad = await client.post(f"{API}/designations", json={"name": ""}, headers=adder)
    assert bad.status_code == 422
    assert error_code(bad) == "validation_error"


# --- Staff CRUD -------------------------------------------------------------------------------


async def test_create_staff_full_profile_and_read(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    dep = await hr.department()
    des = await hr.designation()
    body = {
        "first_name": "Maria",
        "last_name": "Lopez",
        "email": "Maria@Example.com",
        "gender": "female",
        "date_of_birth": "1990-01-02",
        "department_id": dep.id,
        "designation_id": des.id,
        "date_of_joining": "2024-06-01",
        "contract_type": "permanent",
        "basic_salary": "25000.50",
        "bank_account_no": "123",
        "social_links": {"linkedin": "https://linkedin.com/in/maria"},
        "custom_fields": {"blood_group": "O+", "locker": 12},
    }
    res = await client.post(f"{API}/staff", json=body, headers=superadmin_headers)
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["employee_id"].startswith("EMP")
    assert data["email"] == "maria@example.com"
    assert data["basic_salary"] == "25000.50"
    assert data["department"]["id"] == dep.id
    assert data["custom_fields"] == {"blood_group": "O+", "locker": 12}
    assert data["account"] is None

    dup = await client.post(
        f"{API}/staff",
        json={"first_name": "X", "email": "maria@example.com"},
        headers=superadmin_headers,
    )
    assert dup.status_code == 409
    dup_id = await client.post(
        f"{API}/staff",
        json={"first_name": "X", "employee_id": data["employee_id"]},
        headers=superadmin_headers,
    )
    assert dup_id.status_code == 409

    got = await client.get(f"{API}/staff/{data['id']}", headers=superadmin_headers)
    assert got.status_code == 200
    assert got.json()["full_name"] == "Maria Lopez"
    assert "create" in await audit_actions(client, superadmin_headers, "staff", data["id"])


async def test_create_staff_validation(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str]
) -> None:
    res = await client.post(
        f"{API}/staff",
        json={"first_name": "A", "date_of_joining": "2024-01-02", "date_of_leaving": "2023-01-01"},
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    res = await client.post(
        f"{API}/staff",
        json={"first_name": "A", "department_id": 999999},
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    res = await client.post(
        f"{API}/staff", json={"first_name": "A", "basic_salary": "-1"}, headers=superadmin_headers
    )
    assert res.status_code == 422
    res = await client.post(
        f"{API}/staff", json={"first_name": "A", "unknown": 1}, headers=superadmin_headers
    )
    assert res.status_code == 422


async def test_update_staff(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    staff = await hr.staff(first_name="Old")
    res = await client.patch(
        f"{API}/staff/{staff.id}",
        json={"first_name": "New", "phone": "123"},
        headers=superadmin_headers,
    )
    assert res.status_code == 200
    assert res.json()["first_name"] == "New"
    bad = await client.patch(
        f"{API}/staff/{staff.id}", json={"first_name": None}, headers=superadmin_headers
    )
    assert bad.status_code == 422
    missing = await client.patch(
        f"{API}/staff/999999", json={"phone": "1"}, headers=superadmin_headers
    )
    assert missing.status_code == 404


async def test_list_staff_filters(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    dep = await hr.department()
    a = await hr.staff(first_name="Zelda", last_name="Unique", department_id=dep.id)
    await hr.staff(first_name="Other", is_active=False, department_id=dep.id)
    role = await factory.role(["staff:view"], name="Librarian X")
    await factory.user(role=role, staff=a)

    res = await client.get(
        f"{API}/staff", headers=superadmin_headers, params={"department_id": dep.id}
    )
    ids = [i["id"] for i in res.json()["items"]]
    assert ids == [a.id]  # disabled staff excluded
    res = await client.get(f"{API}/staff", headers=superadmin_headers, params={"q": "zelda uniq"})
    assert [i["id"] for i in res.json()["items"]] == [a.id]
    res = await client.get(f"{API}/staff", headers=superadmin_headers, params={"role_id": role.id})
    items = res.json()["items"]
    assert [i["id"] for i in items] == [a.id]
    assert items[0]["role"]["name"] == "Librarian X"
    bad_sort = await client.get(
        f"{API}/staff", headers=superadmin_headers, params={"sort": "password"}
    )
    assert bad_sort.status_code == 422


async def test_staff_permission_denied(
    client: httpx.AsyncClient, headers_for: Any, hr: HrFactory
) -> None:
    staff = await hr.staff()
    none = await headers_for()
    assert (await client.get(f"{API}/staff", headers=none)).status_code == 403
    assert (
        await client.post(f"{API}/staff", json={"first_name": "A"}, headers=none)
    ).status_code == 403
    viewer = await headers_for("staff:view")
    assert (
        await client.patch(f"{API}/staff/{staff.id}", json={"phone": "1"}, headers=viewer)
    ).status_code == 403
    assert (await client.delete(f"{API}/staff/{staff.id}", headers=viewer)).status_code == 403


async def test_profile_of_other_staff_needs_profile_other(
    client: httpx.AsyncClient, factory: Factory, hr: HrFactory
) -> None:
    other = await hr.staff()
    me = await factory.user(permissions=["staff:view"])
    headers = auth_headers(me)
    denied = await client.get(f"{API}/staff/{other.id}", headers=headers)
    assert denied.status_code == 403
    own = await client.get(f"{API}/staff/{me.staff_id}", headers=headers)
    assert own.status_code == 200
    mine = await client.get(f"{API}/staff/me", headers=headers)
    assert mine.json()["id"] == me.staff_id
    allowed = await factory.user(permissions=["staff:view", "staff_profile_other:view"])
    assert (
        await client.get(f"{API}/staff/{other.id}", headers=auth_headers(allowed))
    ).status_code == 200


# --- Disable / enable / delete ----------------------------------------------------------------


async def test_disable_enable_and_delete(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    factory: Factory,
    db: AsyncSession,
) -> None:
    user = await factory.user(permissions=["staff:view"])
    staff_id = user.staff_id
    early = await client.delete(f"{API}/staff/{staff_id}", headers=superadmin_headers)
    assert early.status_code == 409
    assert error_code(early) == "staff_active"

    res = await client.post(
        f"{API}/staff/{staff_id}/disable",
        json={"reason": "Resigned", "effective_date": "2026-01-31"},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["is_active"] is False
    assert res.json()["last_status_change"]["reason"] == "Resigned"
    await db.refresh(user)
    assert user.is_active is False  # login deactivated too

    again = await client.post(
        f"{API}/staff/{staff_id}/disable",
        json={"reason": "x", "effective_date": "2026-01-31"},
        headers=superadmin_headers,
    )
    assert again.status_code == 409

    disabled = await client.get(f"{API}/staff/disabled", headers=superadmin_headers)
    item = next(i for i in disabled.json()["items"] if i["id"] == staff_id)
    assert item["disable_reason"] == "Resigned"
    assert item["disabled_on"] == "2026-01-31"

    has_account = await client.delete(f"{API}/staff/{staff_id}", headers=superadmin_headers)
    assert has_account.status_code == 409
    assert error_code(has_account) == "has_account"

    res = await client.post(
        f"{API}/staff/{staff_id}/enable", json={"reason": "Rehired"}, headers=superadmin_headers
    )
    assert res.status_code == 200
    assert res.json()["is_active"] is True
    actions = await audit_actions(client, superadmin_headers, "staff", staff_id)
    assert {"disable", "enable"} <= set(actions)


async def test_delete_disabled_staff_without_account(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory
) -> None:
    staff = await hr.staff(is_active=False)
    res = await client.delete(f"{API}/staff/{staff.id}", headers=superadmin_headers)
    assert res.status_code == 204
    assert (
        await client.get(f"{API}/staff/{staff.id}", headers=superadmin_headers)
    ).status_code == 404


async def test_disable_validation_and_self_and_superadmin_rules(
    client: httpx.AsyncClient, factory: Factory, headers_for: Any
) -> None:
    admin = await factory.user(permissions=["disable_staff:edit", "staff:edit"])
    headers = auth_headers(admin)
    bad = await client.post(
        f"{API}/staff/{admin.staff_id}/disable", json={"reason": ""}, headers=headers
    )
    assert bad.status_code == 422
    own = await client.post(
        f"{API}/staff/{admin.staff_id}/disable",
        json={"reason": "x", "effective_date": "2026-01-01"},
        headers=headers,
    )
    assert own.status_code == 409
    root = await factory.user(superadmin=True)
    protected = await client.post(
        f"{API}/staff/{root.staff_id}/disable",
        json={"reason": "x", "effective_date": "2026-01-01"},
        headers=headers,
    )
    assert protected.status_code == 403
    edit_root = await client.patch(
        f"{API}/staff/{root.staff_id}", json={"phone": "1"}, headers=headers
    )
    assert edit_root.status_code == 403
    viewer = await headers_for("disable_staff:view")
    assert (
        await client.post(f"{API}/staff/{admin.staff_id}/enable", json={}, headers=viewer)
    ).status_code == 403


# --- Login account ----------------------------------------------------------------------------


async def test_create_login_account_for_staff(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, factory: Factory
) -> None:
    staff = await hr.staff(email="t1@example.com")
    role = await factory.role(["staff:view"], name="Teacher X")
    body = {"username": "teacher.x", "password": "Str0ng-Passw0rd!", "role_id": role.id}
    res = await client.post(
        f"{API}/staff/{staff.id}/login-account", json=body, headers=superadmin_headers
    )
    assert res.status_code == 201, res.text
    account = res.json()["account"]
    assert account["username"] == "teacher.x"
    assert account["email"] == "t1@example.com"
    assert account["role"]["name"] == "Teacher X"

    again = await client.post(
        f"{API}/staff/{staff.id}/login-account",
        json={**body, "username": "teacher.y"},
        headers=superadmin_headers,
    )
    assert again.status_code == 409

    weak = await client.post(
        f"{API}/staff/{(await hr.staff()).id}/login-account",
        json={**body, "username": "weak.one", "password": "abc"},
        headers=superadmin_headers,
    )
    assert weak.status_code == 422
    assert error_code(weak) == "weak_password"


async def test_login_account_role_escalation_prevented(
    client: httpx.AsyncClient, factory: Factory, hr: HrFactory
) -> None:
    manager = await factory.user(
        permissions=["user_account:add", "user_account:edit", "staff:view"]
    )
    headers = auth_headers(manager)
    staff = await hr.staff()
    stronger = await factory.role(["staff:view", "staff_payroll:view"], name="Payroll Admin X")
    res = await client.post(
        f"{API}/staff/{staff.id}/login-account",
        json={"username": "esc.one", "password": "Str0ng-Passw0rd!", "role_id": stronger.id},
        headers=headers,
    )
    assert res.status_code == 403

    superadmin_role = await factory.superadmin_role()
    res = await client.post(
        f"{API}/staff/{staff.id}/login-account",
        json={"username": "esc.two", "password": "Str0ng-Passw0rd!", "role_id": superadmin_role.id},
        headers=headers,
    )
    assert res.status_code == 403

    same = await factory.role(["staff:view"], name="Viewer X")
    ok = await client.post(
        f"{API}/staff/{staff.id}/login-account",
        json={"username": "esc.three", "password": "Str0ng-Passw0rd!", "role_id": same.id},
        headers=headers,
    )
    assert ok.status_code == 201, ok.text
    up = await client.patch(
        f"{API}/staff/{staff.id}/login-account", json={"role_id": stronger.id}, headers=headers
    )
    assert up.status_code == 403

    no_perm = await factory.user(permissions=["staff:view"])
    denied = await client.post(
        f"{API}/staff/{(await hr.staff()).id}/login-account",
        json={"username": "esc.four", "password": "Str0ng-Passw0rd!", "role_id": same.id},
        headers=auth_headers(no_perm),
    )
    assert denied.status_code == 403


async def test_superadmin_can_assign_superadmin_role(
    client: httpx.AsyncClient,
    superadmin_headers: dict[str, str],
    hr: HrFactory,
    factory: Factory,
    db: AsyncSession,
) -> None:
    staff = await hr.staff()
    role = await factory.superadmin_role()
    res = await client.post(
        f"{API}/staff/{staff.id}/login-account",
        json={"username": "second.root", "password": "Str0ng-Passw0rd!", "role_id": role.id},
        headers=superadmin_headers,
    )
    assert res.status_code == 201
    user = (await db.execute(select(User).where(User.staff_id == staff.id))).scalar_one()
    assert user.role_id == role.id
    deactivate = await client.patch(
        f"{API}/staff/{staff.id}/login-account",
        json={"is_active": False},
        headers=superadmin_headers,
    )
    assert deactivate.status_code == 200
    assert deactivate.json()["account"]["is_active"] is False


# --- Photo / documents / timeline -------------------------------------------------------------


async def test_photo_and_documents(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, headers_for: Any
) -> None:
    staff = await hr.staff()
    res = await client.post(
        f"{API}/staff/{staff.id}/photo",
        files={"file": ("me.png", PNG, "image/png")},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["photo_file_id"]
    url = await client.get(f"{API}/staff/{staff.id}/photo-url", headers=superadmin_headers)
    assert "/files/signed/" in url.json()["url"]

    bad = await client.post(
        f"{API}/staff/{staff.id}/photo",
        files={"file": ("x.png", b"not an image", "image/png")},
        headers=superadmin_headers,
    )
    assert bad.status_code == 422

    doc = await client.post(
        f"{API}/staff/{staff.id}/documents",
        data={"title": "Resume"},
        files={"file": ("cv.txt", b"hello resume", "text/plain")},
        headers=superadmin_headers,
    )
    assert doc.status_code == 201, doc.text
    doc_id = doc.json()["id"]
    assert doc.json()["original_name"] == "cv.txt"
    listing = await client.get(f"{API}/staff/{staff.id}/documents", headers=superadmin_headers)
    assert [d["id"] for d in listing.json()] == [doc_id]
    link = await client.get(
        f"{API}/staff/{staff.id}/documents/{doc_id}/url", headers=superadmin_headers
    )
    signed = await client.get(local_path(link.json()["url"]))
    assert signed.status_code == 200
    assert signed.content == b"hello resume"

    viewer = await headers_for("staff:view")
    assert (
        await client.delete(f"{API}/staff/{staff.id}/documents/{doc_id}", headers=viewer)
    ).status_code == 403
    assert (
        await client.get(f"{API}/staff/{staff.id}/documents", headers=viewer)
    ).status_code == 403  # other profile
    res = await client.delete(
        f"{API}/staff/{staff.id}/documents/{doc_id}", headers=superadmin_headers
    )
    assert res.status_code == 204
    assert (
        await client.get(f"{API}/staff/{staff.id}/documents", headers=superadmin_headers)
    ).json() == []


async def test_timeline_crud_and_visibility(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], factory: Factory
) -> None:
    user = await factory.user(permissions=["staff:view"])
    sid = user.staff_id
    res = await client.post(
        f"{API}/staff/{sid}/timeline",
        data={"title": "Award", "entry_date": "2026-02-01", "visible_to_staff": "true"},
        headers=superadmin_headers,
    )
    assert res.status_code == 201, res.text
    visible_id = res.json()["id"]
    hidden = await client.post(
        f"{API}/staff/{sid}/timeline",
        data={"title": "Warning", "entry_date": "2026-02-02"},
        files={"file": ("note.txt", b"private", "text/plain")},
        headers=superadmin_headers,
    )
    assert hidden.status_code == 201
    assert hidden.json()["file_id"]

    everything = await client.get(f"{API}/staff/{sid}/timeline", headers=superadmin_headers)
    assert len(everything.json()) == 2
    own = await client.get(f"{API}/staff/{sid}/timeline", headers=auth_headers(user))
    assert [e["id"] for e in own.json()] == [visible_id]
    hidden_file = await client.get(
        f"{API}/staff/{sid}/timeline/{hidden.json()['id']}/file-url", headers=auth_headers(user)
    )
    assert hidden_file.status_code == 404

    upd = await client.patch(
        f"{API}/staff/{sid}/timeline/{visible_id}",
        json={"title": "Big award"},
        headers=superadmin_headers,
    )
    assert upd.json()["title"] == "Big award"
    assert (
        await client.delete(f"{API}/staff/{sid}/timeline/{visible_id}", headers=superadmin_headers)
    ).status_code == 204
    other = await factory.user(permissions=["staff:view"])
    assert (
        await client.get(f"{API}/staff/{sid}/timeline", headers=auth_headers(other))
    ).status_code == 403
    denied = await client.post(
        f"{API}/staff/{sid}/timeline",
        data={"title": "x", "entry_date": "2026-02-01"},
        headers=auth_headers(other),
    )
    assert denied.status_code == 403


# --- Import -----------------------------------------------------------------------------------


async def test_import_dry_run_errors_and_commit(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], hr: HrFactory, db: AsyncSession
) -> None:
    dep = await hr.department("Import Dept")
    existing = await hr.staff(employee_id="IMP-EXIST")
    template = await client.get(f"{API}/staff/import/template", headers=superadmin_headers)
    assert template.status_code == 200
    assert "employee_id" in template.text

    bad_csv = (
        "employee_id,first_name,email,date_of_joining,department,gender,basic_salary\n"
        f"{existing.employee_id},Dup,,2024-01-01,Import Dept,male,100\n"
        "IMP-2,,bad-email,01/02/2024,Nope,robot,-5\n"
    )
    res = await client.post(
        f"{API}/staff/import",
        files={"file": ("staff.csv", bad_csv.encode(), "text/csv")},
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    report = res.json()
    assert report["created"] == 0
    assert report["valid_rows"] == 0
    assert report["total_rows"] == 2
    fields = {(e["row"], e["field"]) for e in report["errors"]}
    assert (2, "employee_id") in fields
    assert {
        (3, "first_name"),
        (3, "email"),
        (3, "date_of_joining"),
        (3, "department"),
        (3, "gender"),
        (3, "basic_salary"),
    } <= fields

    good_csv = (
        "employee_id,first_name,last_name,email,date_of_joining,department,basic_salary\n"
        "IMP-10,Ann,One,ann.import@example.com,2024-01-01,import dept,1000.50\n"
        ",Bob,Two,,,,\n"
    )
    dry = await client.post(
        f"{API}/staff/import",
        data={"dry_run": "true"},
        files={"file": ("s.csv", good_csv.encode(), "text/csv")},
        headers=superadmin_headers,
    )
    assert dry.json()["valid_rows"] == 2
    assert dry.json()["created"] == 0
    done = await client.post(
        f"{API}/staff/import",
        files={"file": ("s.csv", good_csv.encode(), "text/csv")},
        headers=superadmin_headers,
    )
    assert done.json()["created"] == 2
    ann = (await db.execute(select(Staff).where(Staff.employee_id == "IMP-10"))).scalar_one()
    assert ann.department_id == dep.id
    assert str(ann.basic_salary) == "1000.50"


async def test_import_rejects_non_csv_and_needs_permission(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    res = await client.post(
        f"{API}/staff/import",
        files={"file": ("s.txt", b"a,b", "text/plain")},
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    res = await client.post(
        f"{API}/staff/import",
        files={"file": ("s.csv", b"last_name\nx\n", "text/csv")},
        headers=superadmin_headers,
    )
    assert res.status_code == 422
    assert error_code(res) == "invalid_csv"
    viewer = await headers_for("staff:view")
    res = await client.post(
        f"{API}/staff/import",
        files={"file": ("s.csv", b"first_name\nx\n", "text/csv")},
        headers=viewer,
    )
    assert res.status_code == 403


# --- ID card / settings -----------------------------------------------------------------------


async def test_id_card_data(client: httpx.AsyncClient, headers_for: Any, hr: HrFactory) -> None:
    des = await hr.designation("Principal")
    staff = await hr.staff(first_name="Ida", designation_id=des.id)
    headers = await headers_for("generate_staff_id_card:view")
    res = await client.get(f"{API}/staff/{staff.id}/id-card", headers=headers)
    assert res.status_code == 200
    assert res.json()["designation"] == "Principal"
    assert res.json()["school_name"]
    assert (
        await client.get(f"{API}/staff/{staff.id}/id-card", headers=await headers_for())
    ).status_code == 403


async def test_hr_settings(
    client: httpx.AsyncClient, superadmin_headers: dict[str, str], headers_for: Any
) -> None:
    res = await client.get(f"{API}/hr/settings", headers=await headers_for())
    assert res.status_code == 200
    assert res.json()["weekend_days"] == [5, 6]
    res = await client.put(
        f"{API}/hr/settings",
        json={
            "weekend_days": [6, 4],
            "payroll_tax_percent": "5.5",
            "leave_notification_email": "hr@example.com",
        },
        headers=superadmin_headers,
    )
    assert res.status_code == 200, res.text
    assert res.json()["weekend_days"] == [4, 6]
    assert res.json()["payroll_tax_percent"] == "5.5"
    bad = await client.put(
        f"{API}/hr/settings", json={"weekend_days": [7]}, headers=superadmin_headers
    )
    assert bad.status_code == 422
    all_days = await client.put(
        f"{API}/hr/settings", json={"weekend_days": [0, 1, 2, 3, 4, 5]}, headers=superadmin_headers
    )
    assert all_days.status_code == 200
    denied = await client.put(
        f"{API}/hr/settings", json={"weekend_days": [6]}, headers=await headers_for("staff:edit")
    )
    assert denied.status_code == 403

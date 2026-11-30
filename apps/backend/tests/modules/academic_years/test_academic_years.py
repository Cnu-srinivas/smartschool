from __future__ import annotations

import httpx

from tests.factories import Factory

URL = "/api/v1/academic-years"


async def test_crud_flow(client: httpx.AsyncClient, superadmin_headers):
    created = await client.post(
        URL,
        headers=superadmin_headers,
        json={"name": "2040-41", "start_date": "2040-04-01", "end_date": "2041-03-31"},
    )
    assert created.status_code == 201, created.text
    year = created.json()
    assert year["is_current"] is False

    updated = await client.patch(
        f"{URL}/{year['id']}", headers=superadmin_headers, json={"name": "2040-2041"}
    )
    assert updated.json()["name"] == "2040-2041"

    listed = await client.get(URL, headers=superadmin_headers, params={"q": "2040"})
    assert [y["id"] for y in listed.json()["items"]] == [year["id"]]

    assert (
        await client.delete(f"{URL}/{year['id']}", headers=superadmin_headers)
    ).status_code == 204


async def test_validation(client: httpx.AsyncClient, superadmin_headers):
    backwards = await client.post(
        URL,
        headers=superadmin_headers,
        json={"name": "2050-51", "start_date": "2051-04-01", "end_date": "2050-03-31"},
    )
    assert backwards.status_code == 422
    current = (await client.get(f"{URL}/current", headers=superadmin_headers)).json()
    duplicate = await client.post(
        URL,
        headers=superadmin_headers,
        json={"name": current["name"], "start_date": "2060-04-01", "end_date": "2061-03-31"},
    )
    assert duplicate.status_code == 409


async def test_set_current_and_refuse_deleting_it(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    year = await factory.academic_year("2070-71")
    response = await client.post(f"{URL}/{year.id}/set-current", headers=superadmin_headers)
    assert response.status_code == 200
    assert response.json()["is_current"] is True
    me = (await client.get("/api/v1/auth/me", headers=superadmin_headers)).json()
    assert me["academic_year"] == {"id": year.id, "name": "2070-71"}

    refused = await client.delete(f"{URL}/{year.id}", headers=superadmin_headers)
    assert refused.status_code == 409
    deactivate = await client.patch(
        f"{URL}/{year.id}", headers=superadmin_headers, json={"is_active": False}
    )
    assert deactivate.status_code == 409


async def test_delete_referenced_year_is_refused(
    client: httpx.AsyncClient, factory: Factory, superadmin_headers
):
    year = await factory.academic_year()
    await factory.enrollment(await factory.student(), year=year)
    response = await client.delete(f"{URL}/{year.id}", headers=superadmin_headers)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "in_use"
    assert (await client.get(f"{URL}/{year.id}", headers=superadmin_headers)).status_code == 200


async def test_permissions(client: httpx.AsyncClient, headers_for):
    switcher = await headers_for("academic_year_switch:view")
    assert (await client.get(URL, headers=switcher)).status_code == 200
    assert (
        await client.post(
            URL,
            headers=switcher,
            json={"name": "2080-81", "start_date": "2080-04-01", "end_date": "2081-03-31"},
        )
    ).status_code == 403
    nobody = await headers_for()
    assert (await client.get(URL, headers=nobody)).status_code == 403
    assert (await client.get(f"{URL}/current", headers=nobody)).status_code == 200


async def test_academic_year_resolver(factory: Factory, db):
    from app.core.deps import resolve_academic_year
    from app.core.errors import NotFound

    current = await factory.current_academic_year()
    assert (await resolve_academic_year(db, None)).id == current.id
    other = await factory.academic_year()
    assert (await resolve_academic_year(db, other.id)).id == other.id
    try:
        await resolve_academic_year(db, 987654)
    except NotFound:
        pass
    else:  # pragma: no cover
        raise AssertionError("expected NotFound")

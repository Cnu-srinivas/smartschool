# Backend tests: how to use the shared fixtures

Tests run against a real PostgreSQL database (never SQLite) with `pytest-asyncio` (`asyncio_mode = "auto"`, so plain `async def test_...` functions work, no decorator needed).

```bash
# each agent uses its own database; it is created automatically if missing
TEST_DATABASE_URL=postgresql+asyncpg://smartschool:smartschool_dev@localhost:55439/test_m_students \
  uv run pytest tests/modules/students -q
```

`TEST_DATABASE_URL` defaults to `.../test_be_foundation`. The suite refuses to run against a database whose name does not start with `test`.

## What `tests/conftest.py` gives you

| Fixture | What it is |
|---|---|
| `db` | `AsyncSession` inside an outer transaction that is **rolled back after each test**. Services may call `await db.commit()` freely (it only releases a SAVEPOINT). |
| `client` | `httpx.AsyncClient` bound to a fresh app (`base_url="http://testserver"`, client IP `203.0.113.10`). Use full paths: `await client.get("/api/v1/students")`. Cookies persist within one test. |
| `app` | The FastAPI app used by `client` (`get_db` is overridden to use `db`). |
| `factory` | `tests.factories.Factory` bound to `db` (see below). |
| `superadmin` / `superadmin_headers` | A superadmin user (username `root`) and its `Authorization` header. |
| `headers_for` | `await headers_for("student:view", "student:add")`: auth headers for a **new staff user whose role has exactly those permissions**. `await headers_for()` = a staff user with no permissions. |
| `email_outbox` | List of `EmailMessage` sent during the test (the console email backend). |
| `sms_outbox` | List of `SmsMessage` sent during the test. |
| `fake_redis` | The `fakeredis` instance behind rate limiting (fresh per test). |
| `storage_dir` | Temp directory used by the `LocalStorage` backend for this test. |

Also set for the whole session:
- the schema is (re)created once with `Base.metadata.create_all` (every model under `app/modules/*/models.py` is included automatically);
- the permission catalog, the system roles (Super Admin, Admin, Teacher, Accountant, Librarian, Receptionist), the default school settings and a **current academic year** are seeded;
- background jobs run **inline** (`TASK_QUEUE_BACKEND=inline`), email and SMS use the console senders, cookies are not `Secure`, and rate limiting is on (against fakeredis).

## Factories (`tests/factories.py`)

```python
from tests.factories import DEFAULT_PASSWORD, Factory, auth_headers

async def test_example(client, factory: Factory):
    teacher = await factory.user(permissions=["student:view"])      # staff + role + staff row
    admin = await factory.user(superadmin=True)
    year = await factory.current_academic_year()                     # seeded current year
    other_year = await factory.academic_year("2031-32")
    cs = await factory.class_section("Class 5", "A")                  # class + section + link
    kid = await factory.student(first_name="Ann")
    await factory.enrollment(kid, year=year, class_section=cs, roll_no="7")
    family = await factory.guardian(children=[kid])                  # guardian + student_guardians
    parent = await factory.user(user_type=UserType.PARENT, guardian=family)
    pupil = await factory.user(user_type=UserType.STUDENT, student=kid)
    role = await factory.role(["exam:view", "exam:add"], name="Exam cell")
    staff = await factory.staff(first_name="Maria")

    response = await client.get(f"/api/v1/students/{kid.id}", headers=auth_headers(teacher))
```

Every factory accepts keyword overrides for model fields (`factory.student(gender=Gender.FEMALE)`). Unique fields (usernames, admission numbers, names) are generated automatically. All users get the password `DEFAULT_PASSWORD` (`"Passw0rd-123"`) unless you pass `password=`.

Put module-specific factories in `tests/modules/<module>/factories.py` (or a local fixture in `tests/modules/<module>/conftest.py`). Do not edit `tests/conftest.py` or `tests/factories.py`; request changes from the foundation.

## Rules for module test suites

1. Mirror the app layout: `tests/modules/<module>/test_*.py`, and add an empty `__init__.py` in every test directory (test file basenames repeat across modules).
2. Cover, for **every endpoint**: the happy path, **permission denied** (`headers_for()` without the key must get 403), **validation** (422 with `error.code`), and for portal endpoints **ownership** (a parent must get 404 for a child that is not theirs; a student for another student).
3. Assert on the error shape, not only the status: `response.json()["error"]["code"]`.
4. Check that mutations are audited where it matters:
   ```python
   logs = await client.get("/api/v1/audit-logs", headers=superadmin_headers,
                           params={"entity_type": "student", "entity_id": str(student_id)})
   ```
5. Don't depend on test order or on data created by other tests. Everything you create is rolled back.
6. Don't call real external services. Payment/SMS adapters accept an `httpx.AsyncClient`; pass one with `httpx.MockTransport` (see `tests/integrations/test_payments.py`).
7. For code that opens its own session (ARQ jobs), inject the session or test the inner function; `get_sessionmaker()` is **not** bound to the test transaction.
8. Before finishing: `uv run ruff check`, `uv run ruff format --check`, `uv run pytest tests/modules/<yours>`.

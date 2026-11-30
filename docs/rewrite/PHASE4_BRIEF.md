# Phase 4 brief: rules for every module agent

Phase 4 builds the remaining modules so that no menu item is left as "Coming soon". Nine agents work **in parallel** in the same repo, so read this file completely and follow it.

## Read first (in this order)

1. `docs/rewrite/ARCHITECTURE.md`: binding conventions.
2. `apps/README.md`, `apps/backend/README.md` and `apps/backend/tests/README.md`: module authoring guide, `notify()` API, widget registry, jobs, fixtures.
3. `apps/frontend/README.md` and `apps/frontend/src/config/README.md`: feature authoring guide, navigation, permission keys.
4. `apps/backend/app/core/permissions.py`: the permission catalog. Use **only** these keys; every phase-4 key already exists.
5. Two existing modules as style references:
   - **backend:** `apps/backend/app/modules/hr/` or `fees/`;
   - **frontend:** `apps/frontend/src/features/hr/` or `fees/`;
   - **portal:** `apps/frontend/src/app/(portal)/portal/*` and `apps/backend/app/modules/portal/`.
6. Docs for your area:
   - the legacy functional reference: `docs/2x–6x`;
   - their "quirks/risks" sections and `docs/fixes/*`, which list the legacy bugs **not** to port;
   - `docs/rewrite/modules/*.md` for the modules you integrate with.

The legacy code (top-level `application/`, `system/`, `backend/`) is **read-only reference**. Never edit it.

## Hard rules for parallel work

1. **Own only your files:**
   - **Backend:**
     - your module packages in `apps/backend/app/modules/<yours>/`;
     - their tests in `apps/backend/tests/modules/<yours>/`;
     - optionally `widgets.py` / `jobs.py` in your packages.
   - **Frontend:**
     - `apps/frontend/src/features/<yours>/`;
     - the admin routes for **your** nav hrefs under `apps/frontend/src/app/(admin)/admin/...`;
     - your portal routes under `apps/frontend/src/app/(portal)/portal/<yours>/`.
   - **Mocks:** `apps/frontend/src/mocks/<yours>-handlers.ts`.
2. **Shared files** are small edits only, and you must re-read the file immediately before each edit:
   - `src/config/navigation.ts` and `src/config/portal-navigation.ts`: only flip `status` to `"ready"` for items you completed. If you need a portal item that doesn't exist, add it.
   - `src/messages/en.json`: add **your own namespace(s)** only.
   - `src/mocks/handlers.ts`: one import plus one spread for your handlers file.
3. **Never edit** these, which belong to the coordinator: `pyproject.toml`, `uv.lock`, `package.json`, `package-lock.json`, `alembic/`, `app/main.py`, `app/core/*` and `app/integrations/*`. No new dependencies. If you truly need one, stop and list it under "Requests" with the reason.
4. **Integrating with an existing module:** add a small public function to that module's `service.py`. Keep it additive, don't change existing signatures, and re-read the file first. Never query another module's tables ad hoc from yours. List every such edit in your report.
5. **Unique names:**
   - **Tables** are prefixed with your module: `library_books`, `transport_routes`, `hostel_rooms`, `inventory_items`, `cms_pages`, `homework_assignments`, `lesson_plan_lessons`, `online_exam_questions`, `front_office_visitors`, `chat_messages`, `alumni_events`, `certificate_templates`, and so on.
   - **SQLAlchemy class names** are prefixed too: `LibraryBook`, `TransportRoute`, `InventoryItem`, and so on. The mapper registry is global, so generic names like `Item` or `Event` will collide.
   - The same applies to Pydantic schema names exported in OpenAPI.
6. **Keep the app importable at every moment.** All modules are auto-imported by the app and by every agent's test run, so a syntax error or broken import in your package breaks everyone. Write each file completely before saving it. If another module fails to import, don't touch it: wait about a minute and rerun.
7. **No Alembic revisions.** Tests build the schema with `create_all`. List your tables in your report.
8. **No frontend production builds.** Don't run `npm run build`, because parallel builds would clobber `.next`. The coordinator builds at the end. Run `npm run lint`, `npm run typecheck` and `npm run test`. If errors appear only in other agents' in-progress files, ignore them and say so; your own files must be clean.
9. **Long-running commands:** macOS has no `timeout` command. Start dev servers in the background (`run_in_background`), poll them, never block on them, and stop them before you finish. Never use watch modes.
10. **Use your assigned ports and test database** (see your brief). Port 8000 belongs to another project; never touch it. Never print secrets from `.env`.
11. **Do the work yourself.** No sub-agents.

## Quality bar (same as phases 2–3)

- **Every endpoint:**
  - declares a permission dependency from the catalog, or `require_portal_user()` plus an ownership check through `app.core.ownership` for portal endpoints;
  - has audited mutations;
  - returns `Page[T]` for lists;
  - uses the shared `AppError` subclasses.
- **Data rules:**
  - refuse a delete with `Conflict` while the record is still referenced; never cascade;
  - money is `Numeric(12,2)` / `Decimal`, computed on the server;
  - uploads go through `app.core.storage` (validated); PDFs go through `app.core.pdf`; binary downloads return a proper `Content-Disposition` header;
  - notifications use `notify_safely()`; dashboard widgets go in `widgets.py`; scheduled jobs go in `jobs.py`.
- **Frontend:**
  - pages are thin;
  - feature `api.ts` holds the query-key factory and hooks; `schemas.ts` holds zod schemas mirroring the backend Pydantic schemas;
  - use the shared DataTable, form fields, dialogs, PageHeader, StatusBadge, Money and DateText;
  - handle loading, empty and error states, give toast feedback, gate actions with `<Can>`, put every string through next-intl, and keep layouts RTL-safe;
  - binary downloads use `api.download` / `openFile`.
- **Tests:**
  - **backend pytest** for every endpoint: happy path, permission denied, validation, conflict, and ownership for portal endpoints;
  - **unit tests** for any computation, such as fines, scoring or stock levels;
  - **frontend:** a few Vitest tests for key forms or components.
- **Before finishing:**
  - In `apps/backend`, run `uv run ruff check`, `uv run ruff format --check`, `uv run pytest tests/modules/<yours>`, and the full `uv run pytest` once.
  - In `apps/frontend`, run `npm run lint`, `npm run typecheck` and `npm run test`.
- **Write `docs/rewrite/modules/<area>.md`:**
  - endpoints;
  - tables (exact names);
  - business rules;
  - ported vs changed vs legacy;
  - edits you made in other modules;
  - remaining gaps;
  - requests.
- **Reply** with a concise summary, check results, the new tables, edits outside your packages, and requests.

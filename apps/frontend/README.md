# Smart School frontend

Next.js 15 (App Router) + TypeScript (strict) + Tailwind v4 + shadcn/ui (Radix), TanStack Query / Table,
react-hook-form + zod, next-intl (en + ar/RTL), MSW for mocks, Vitest + Testing Library, Playwright.

`docs/rewrite/ARCHITECTURE.md` is binding. This README is the **module-authoring guide**: module agents
should follow it step by step.

---

## 1. Running

```bash
npm install
cp .env.example .env.local          # NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1

npm run dev                         # against the real API (apps/backend)
NEXT_PUBLIC_API_MOCKING=enabled npm run dev   # no backend needed: in-page MSW mocks
```

| Script                            | What it does                                                                  |
| --------------------------------- | ----------------------------------------------------------------------------- |
| `npm run dev` / `build` / `start` | Next dev server / production build (`output: "standalone"`) / serve the build |
| `npm run lint` / `typecheck`      | ESLint (next + typescript-eslint, type-aware) / `tsc --noEmit`                |
| `npm run format`                  | Prettier (+ Tailwind class sorting)                                           |
| `npm run test`                    | Vitest (jsdom, MSW node server)                                               |
| `npm run e2e`                     | Playwright smoke test; starts `next dev` with MSW, no backend needed          |
| `npm run sync:permissions`        | Regenerates `src/config/resources.ts` from the backend permission catalog     |

**Mock accounts** (MSW only): `admin/admin123` (superadmin), `teacher/teacher123`, `accountant/accountant123`,
`newhire/newhire123` (must change password), `student/student123`, `parent/parent123` (two children).

**Real backend:** `cd apps/backend && uv run uvicorn --factory app.main:create_app --port 8000`. CORS allows
`http://localhost:3000`, so run the frontend on port 3000. If port 8000 is taken, run the API on another port
and start the frontend with `NEXT_PUBLIC_API_URL=http://localhost:<port>/api/v1 npm run dev`.

**Docker:** `docker build --build-arg NEXT_PUBLIC_API_URL=https://api.example.com/api/v1 -t smartschool-frontend .`
(multi-stage, standalone output, runs as non-root `nextjs`). `NEXT_PUBLIC_*` values are inlined at build time.

---

## 2. Layout

```
src/
  app/
    layout.tsx                    root: <html lang dir>, providers
    (auth)/login | forgot-password | reset-password
    (admin)/admin/layout.tsx      AdminShell: sidebar, top bar, breadcrumbs, year switcher
    (admin)/admin/[...slug]       placeholder for "planned" nav items
    (admin)/admin/settings/...    foundation pages (settings, modules, academic years, roles, users, audit)
    (portal)/portal/...           student/parent shell, child switcher, stubs
  components/
    ui/                           shadcn primitives (generated; keep close to upstream)
    data-table/                   DataTable, useDataTableState, RowActions, CSV helpers
    form/                         field helpers bound to react-hook-form, EntityFormDialog/Sheet, applyServerErrors
    layout/                       shells, sidebar, switchers, user menu, placeholders
    page-header, empty-state, error-state, permission-denied, require-permission,
    confirm-dialog, status-badge, stat-card, money, date-text
  config/                         navigation.ts, portal-navigation.ts, resources.ts (see config/README.md)
  features/<module>/              api.ts, schemas.ts, components/  (one folder per module)
  i18n/                           next-intl request config (cookie locale), locale switch action
  lib/                            api-client, auth, permissions, academic-year, portal-child, query-client, format, env
  messages/en.json, ar.json       UI strings (ar falls back to en per key)
  mocks/                          MSW handlers + in-memory db (tests and mock mode)
  middleware.ts                   UX guard: /admin/* and /portal/* need a session hint cookie
e2e/                              Playwright
```

Foundation features to copy from: `features/academic-years` (the simplest full CRUD), `features/roles`
(detail page + matrix), `features/users` (filters + row actions), `features/audit-logs` (read-only + detail sheet),
`features/settings` (big tabbed form, upload).

---

## 3. Conventions (read once)

- **snake_case everywhere in API types.** Types in `schemas.ts` mirror the backend Pydantic schemas
  (`apps/backend/app/modules/<module>/schemas.py`) field for field. No conversion layer.
- **Money** is a decimal string (`"1250.00"`); never parse it into a float for maths. **Dates** are ISO strings
  (`"2025-06-01"`, datetimes with timezone).
- **Server vs client components.** `page.tsx` files are thin **server** components (`generateMetadata` +
  render one feature component). Anything with hooks, state, TanStack Query or event handlers lives in
  `features/<module>/components/*.tsx` with `"use client"`. Do not put `"use client"` on pages.
- **Logical CSS only** (RTL): `ms-/me-/ps-/pe-/start-/end-/text-start`, never `ml-/mr-/left-/right-`. Arrow icons
  that point "forward" get `rtl:rotate-180`.
- **Every UI string goes through next-intl.** No literal text in JSX.
- **Every data view has four states:** skeleton while loading, `EmptyState`, `ErrorState`, toast on mutations.
- **Accessibility:** use the field helpers (labels, `aria-invalid`, descriptions are wired), label icon buttons
  (`aria-label`), keep focus in dialogs (Radix does it), tables get a `label`.

---

## 4. Adding a module: step by step

Example: an "Income heads" CRUD page for the `finance` agent.

### 4.1 Find your nav items and keys

Open `src/config/README.md` (generated table): find your items, routes and permission keys
(e.g. `income_heads` → `/admin/income/heads` → `income_head:view`). Keys come from
`apps/backend/app/core/permissions.py`; `PermissionKey` is a typed union, so `"income_heads:view"` (plural) or
`"exam_result:add"` (no such action) fails the typecheck. Missing key? Ask the foundation owner (it goes in the
backend catalog first, then `npm run sync:permissions`).

### 4.2 `features/<module>/schemas.ts`: types + zod

```ts
import { z } from "zod";
import type { ListParams } from "@/lib/api-types";

/** Mirrors apps/backend/app/modules/finance/schemas.py: IncomeHeadRead */
export interface IncomeHead {
  id: number;
  name: string;
  description: string | null;
  is_active: boolean;
}

/** Sortable (backend whitelist): name, id. */
export interface IncomeHeadListParams extends ListParams {
  is_active?: boolean;
}

// Messages are i18n KEYS from the `validation` namespace ("required", "too_long", ...), translated by <FormMessage>.
export const incomeHeadFormSchema = z.object({
  name: z.string().trim().min(1, "required").max(100, "too_long"),
  description: z.string().trim().max(500, "too_long"),
});
export type IncomeHeadFormValues = z.infer<typeof incomeHeadFormSchema>;
```

For money use `moneySchema` / `optionalMoneySchema` from `@/components/form`. If you need a new validation
message, add it to the `validation` namespace (it is shared: list it in your report).

### 4.3 `features/<module>/api.ts`: query keys + fetchers + hooks

```ts
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api-client";
import type { Page } from "@/lib/api-types";
import type { IncomeHead, IncomeHeadFormValues, IncomeHeadListParams } from "./schemas";

export const incomeHeadKeys = {
  all: ["income-heads"] as const,
  lists: () => [...incomeHeadKeys.all, "list"] as const,
  list: (params: IncomeHeadListParams) => [...incomeHeadKeys.lists(), params] as const,
  detail: (id: number) => [...incomeHeadKeys.all, "detail", id] as const,
};

export const incomeHeadsApi = {
  list: (params: IncomeHeadListParams) =>
    api.get<Page<IncomeHead>>("/income-heads", { query: { ...params } }),
  create: (body: IncomeHeadFormValues) => api.post<IncomeHead>("/income-heads", body),
  update: (id: number, body: Partial<IncomeHeadFormValues>) =>
    api.patch<IncomeHead>(`/income-heads/${id}`, body),
  remove: (id: number) => api.delete(`/income-heads/${id}`),
};

export function useIncomeHeads(params: IncomeHeadListParams) {
  return useQuery({
    queryKey: incomeHeadKeys.list(params),
    queryFn: () => incomeHeadsApi.list(params),
    placeholderData: keepPreviousData,
  });
}

export function useCreateIncomeHead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: incomeHeadsApi.create,
    onSuccess: () => qc.invalidateQueries({ queryKey: incomeHeadKeys.lists() }),
  });
}
```

What the client does for you (`src/lib/api-client.ts`): base URL, `credentials: "include"`, bearer token,
`X-Academic-Year` header, JSON, typed `ApiError` (`status`, `code`, `message`, `details`, `fieldErrors`),
single-flight refresh on 401 + one retry, logout when the refresh fails. Use `api.upload(path, file, { fields })`
for multipart. Never call `fetch` directly.

- **Academic year:** every request carries the year selected in the top bar. When the user switches year every
  query is invalidated, so you do not need the year in your query keys.
- **Errors:** failed mutations show a toast automatically (the server `message`). Pass
  `meta: { silentError: true }` to `useMutation` when the component renders the error itself.
- **Success:** toast in the component: `mutation.mutate(values, { onSuccess: () => toast.success(t("created")) })`.

### 4.4 The list page (DataTable)

```tsx
"use client";
export function IncomeHeadsPage() {
  const t = useTranslations("finance");
  const table = useDataTableState({ defaultSort: "name" });      // page/size/sort/q (debounced) state
  const query = useIncomeHeads(table.params);
  const canEdit = usePermission("income_head", "edit");

  const columns = useMemo<ColumnDef<IncomeHead>[]>(() => [
    { accessorKey: "name", header: t("name"), enableSorting: true, enableHiding: false }, // id = server sort field
    { accessorKey: "is_active", header: t("status"),
      meta: { csv: (row) => (row.is_active ? t("active") : t("inactive")) },
      cell: ({ row }) => <StatusBadge status={row.original.is_active ? "active" : "inactive"} /> },
  ], [t]);

  return (
    <RequirePermission perm="income_head:view">
      <PageHeader title={t("income_heads")} actions={<Can perm="income_head:add"><Button onClick={...}>{t("create")}</Button></Can>} />
      <DataTable
        label={t("income_heads")} columns={columns} data={query.data} state={table}
        isLoading={query.isPending} isFetching={query.isFetching} error={query.error} onRetry={() => void query.refetch()}
        exportFileName="income-heads"
        toolbar={/* filters; call table.resetPage() when they change */ null}
        rowActions={(row) => <RowActions actions={[{ label: t("edit"), icon: Pencil, onSelect: () => ..., hidden: !canEdit }]} />}
      />
    </RequirePermission>
  );
}
```

- Sorting is opt-in per column (`enableSorting: true`) and the **column id is sent as `sort`**, so only enable it
  for fields in the backend's sort whitelist (otherwise the API answers 422).
- Filters: keep them in component state, spread them into the list hook, call `table.resetPage()` on change.
  `AsyncCombobox` (searches any paginated endpoint) and `DatePicker` work as toolbar filters.
- The table handles loading skeletons, empty and error states, pagination, column visibility and CSV export of
  the current page (`meta.label` / `meta.csv` customise the CSV).

### 4.5 Forms (create/edit dialog or sheet)

```tsx
const form = useForm<IncomeHeadFormValues>({ resolver: zodResolver(incomeHeadFormSchema), defaultValues: EMPTY });
useEffect(() => { if (open) form.reset(entity ? toForm(entity) : EMPTY); }, [open, entity, form]);

<EntityFormDialog open={open} onOpenChange={setOpen} title={...} form={form} pending={mutation.isPending}
  onSubmit={(values) => mutation.mutate(values, {
    onSuccess: () => { toast.success(t("saved")); setOpen(false); },
    onError: (error) => { applyServerErrors(error, form.setError, ["name", "description"]); },
  })}>
  <TextField control={form.control} name="name" label={t("name")} required />
  <TextareaField control={form.control} name="description" label={t("description")} />
</EntityFormDialog>
```

Field helpers (`@/components/form`), all bound to react-hook-form with label, description and message:
`TextField`, `NumberField` (`number | null`), `MoneyField` (decimal string, currency from settings),
`TextareaField`, `SelectField` (`numeric` for ids), `AsyncSelectField` (`endpoint` + `toOption`, searches `?q=`),
`DateField` (ISO date), `SwitchField`, `CheckboxField`, `FileUploadField` (uploads to `POST /files` right away and
stores the file id; pass `category`/`kind`). Use `EntityFormSheet` for long forms, `ConfirmDialog` for deletes.
`applyServerErrors` maps 422 field errors onto the form.

### 4.6 The route

```tsx
// src/app/(admin)/admin/income/heads/page.tsx   (server component, no "use client")
import type { Metadata } from "next";
import { getTranslations } from "next-intl/server";
import { IncomeHeadsPage } from "@/features/finance/components/income-heads-page";

export async function generateMetadata(): Promise<Metadata> {
  const t = await getTranslations("finance");
  return { title: t("income_heads") };
}

export default function Page() {
  return <IncomeHeadsPage />;
}
```

The route must equal the nav item's `href`. Breadcrumbs and the active sidebar item come from `navigation.ts`
automatically (deeper paths like `/admin/income/heads/12` show a "Details" crumb).

### 4.7 Flip the nav item

In `src/config/navigation.ts` change **only** `status: "planned"` → `status: "ready"` on your own items (one-word
change). Anything else in that file (new items, keys, modules) is a request for the foundation owner.

### 4.8 Permissions in the UI

- `usePermission("income_head", "add")`: boolean. The action argument is typed per resource.
- `<Can perm="income_head:add">…</Can>`, `<Can perm={["a:view", "b:view"]} mode="any|all" fallback={…}>`.
- `<RequirePermission perm="income_head:view">` around the whole page renders the PermissionDenied view.
- A 403 from any query renders PermissionDenied through `ErrorState` automatically.
- Superadmin bypasses everything. All of this is cosmetic: the backend enforces access.
- Module toggles: `useModuleEnabled()(moduleKey)`; attendance mode and portal toggles: `useFeatureFlags()`.

### 4.9 i18n

- Add **one namespace** for your module to `src/messages/en.json` (camelCase namespace, snake_case keys), e.g.
  `"finance": { "income_heads": "Income Heads", ... }`. Re-read the file right before editing: other agents edit
  it in parallel. Keep keys sorted inside your namespace.
- Shared namespaces you can use: `common`, `validation`, `errors`, `status` (StatusBadge labels), `form`,
  `dataTable`, `nav`, `modules`. Do not edit them; list additions in your report.
- ICU syntax: `"deleted_count": "{count, plural, one {# record} other {# records}} deleted"`.
- `ar.json` is a skeleton; missing keys fall back to English. RTL is automatic from the locale
  (`<html dir>`, Radix direction, sidebar side).

### 4.10 Money, dates, files

- Display: `<Money value="1250.00" />`, `<DateText value={iso} withTime />`, or `useFormatters()` for strings
  (CSV, titles). Both follow the school settings (currency, symbol position, date format).
- Inputs: `MoneyField` + `moneySchema`; `DateField` emits `"yyyy-MM-dd"`.
- Files: `filesApi.upload(file, { category, kind })` → `FileMeta` (`id`, `original_name`, ...). Show private files
  with `useSignedFileUrl(id)` (short-lived URL usable in `<img>`/`<a>`).

### 4.11 Portal pages

Portal routes live in `src/app/(portal)/portal/<page>/page.tsx`. Use `usePortalChild()` for the `studentId`
(the student, or the parent's selected child) and call `/api/v1/portal/...` endpoints with it; the backend checks
ownership. Flip `status` in `src/config/portal-navigation.ts` like the admin nav.

### 4.12 Mocks and tests

- Add MSW handlers for your endpoints in `src/mocks/<module>.ts` (copy the helpers in `src/mocks/handlers.ts`:
  `guard(permission, …)`, `paginate(rows, url, { searchFields, sortable, filter })`, `apiError(...)`), and ask the
  foundation owner to spread them into `handlers` (shared file), or use `server.use(...)` inside your tests.
- Unit tests next to the code: `*.test.ts(x)`. Render with `renderWithProviders` from `src/test/render.tsx`
  (next-intl + a fresh QueryClient). The MSW node server runs for every test and the mock db resets after each.
- Mock mode (`NEXT_PUBLIC_API_MOCKING=enabled`) resolves requests in-page through the API client (no service
  worker), so it never interferes with Next.js navigation.

### 4.13 Checklist before you finish

`npm run lint && npm run typecheck && npm run test` must pass (and `npm run build` if you touched routes).
New dependencies, shared-file edits, new permission keys or new shared messages go under "Requests for
foundation" in your report.

---

## 5. Auth and session (for reference)

- Access token: memory only (`AuthProvider`), refreshed 60 s before expiry and on any 401 (single flight).
  The refresh token is the backend's httpOnly `refresh_token` cookie (path `/api/v1/auth`).
- Every page load bootstraps with `POST /auth/refresh`.
- Because the refresh cookie is scoped to the API path, `middleware.ts` cannot see it. The client writes a
  non-sensitive `ss_session=1` hint cookie after login/refresh and clears it on logout; middleware only checks that
  hint (UX guard, not security).
- `me.must_change_password` opens a non-dismissable change-password dialog in both shells.
  `POST /auth/password/change` returns a new session, which the client adopts.
- Login redirects: staff → `/admin`, students/parents → `/portal`; `?next=` is honoured only within the user's own
  area.

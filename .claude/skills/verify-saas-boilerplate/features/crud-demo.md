# CRUD demo

**Status:** untested. The recipe is checked against source only; no run has proven it yet.

## Source

In the recipe, `crud/` stands for `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/`.

- `packages/webapp-libs/webapp-crud-demo/src/config/routes.ts`: `crud-demo-item` root with `add`, `:id`, `:id/edit`.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItem.component.tsx`: nested routes.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemList/crudDemoItemList.component.tsx`: list, `CrudDemoItemListQuery`.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemList/crudDemoItemListItem/crudDemoItemListItem.component.tsx`: row, Edit link, Delete dialog.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemList/crudDemoItemListItem/crudDemoItemListItem.graphql.ts`: delete mutation.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemList/crudDemoItemListItem/crudDropdownMenu/crudDropdownMenu.component.tsx`: mobile actions menu.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/addCrudDemoItem/addCrudDemoItem.component.tsx`: add page, create mutation.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/editCrudDemoItem/editCrudDemoItem.component.tsx` and `editCrudDemoItem.graphql.ts` (same dir): edit page, query, update mutation.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemDetails/crudDemoItemDetails.component.tsx`: details page and query.
- `packages/webapp-libs/webapp-crud-demo/src/routes/crudDemoItem/crudDemoItemForm/crudDemoItemForm.component.tsx`: Name field, Save/Cancel.
- `packages/webapp-libs/webapp-core/src/components/forms/input/input.component.tsx`: `<label>` wraps the input, so label lookup works.
- `packages/webapp-libs/webapp-core/src/components/confirmDialog/confirmDialog.component.tsx`: Cancel/Continue buttons.
- `packages/webapp/src/app/config/routes.ts` and `packages/webapp/src/app/app.component.tsx`: `/:lang?/*`, `:tenantId?/*`, `features.crud.view` gate.
- `packages/webapp/src/shared/components/layout/sidebar/sidebar.component.tsx`: "CRUD" sidebar entry.
- `packages/webapp-libs/webapp-tenants/src/providers/currentTenantProvider/currentTenantProvider.utils.ts`: current tenant pick.
- `packages/webapp-libs/webapp-tenants/src/hooks/useGenerateTenantPath/useGenerateTenantPath.hook.ts`: tenant-scoped links.
- `packages/backend/apps/demo/models.py`, `schema.py`, `serializers.py`: `CrudDemoItem`, query and mutation fields, permissions.
- `packages/backend/apps/demo/signals.py`, `notifications.py`, `constants.py`: `CRUD_ITEM_CREATED` / `CRUD_ITEM_UPDATED` notifications.
- `packages/backend/common/graphql/mutations.py`: tenant-dependent create/update/delete base classes.
- `packages/backend/apps/multitenancy/middleware.py`: tenant context taken from `tenantId` argument.
- `packages/backend/apps/multitenancy/permissions.py`: role to permission map.
- `packages/backend/apps/multitenancy/managers.py`: sign-up default tenant, user is OWNER.
- `packages/backend/apps/users/schema.py`, `packages/backend/apps/users/serializers.py`, `packages/backend/apps/users/authentication.py`: `tokenAuth`, `token` cookie.
- `packages/backend/apps/demo/tests/test_schema.py`: expected payloads and `permission_denied` errors.

## User outcome

A tenant member manages simple named items scoped to the current tenant (organization).

- List: "CRUD Example Items" page with paged list (10 per page), or "No items yet" when empty.
- Create: "Add new item" opens a form with one required field, Name (max 255 chars).
- View: clicking a row name opens a details page with the name as `h1` and "Item Information" card.
- Edit: "Edit" opens the form prefilled; "Save changes" updates the name.
- Delete: "Delete" asks for confirmation, then removes the row.

## How a user reaches it

- Sidebar entry "CRUD" links to `/en/<tenantId>/crud-demo-item/` (tenant path from `useGenerateTenantPath`).
- `/en/crud-demo-item/` also works: without a `tenantId` in the URL the app picks the tenant from localStorage key `currentTenant`, else the first tenant with `type` `default` (personal).
- Add: `/en/crud-demo-item/add`. Details: `/en/<tenantId>/crud-demo-item/<itemId>`. Edit: `.../<itemId>/edit`. `<tenantId>` and `<itemId>` are Relay global IDs (`TenantType:...`, `CrudDemoItemType:...` base64), URL-encoded.
- Auth: logged in (`AuthRoute`). Route gate `PermissionAuthRoute permissions="features.crud.view"`.
- Role: add/edit/delete buttons render only with `features.crud.manage`. OWNER has all permissions, ADMIN has both, MEMBER has only `features.crud.view`. The drive-auth user owns its default tenant, so it has both.

## Recipe

1. Run `node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"`. The storage state is `$EV/auth/storage-state.json`. The helper's email and password are in `$EV/auth/result.json`.
2. Write `.verification-evidence/<run-id>/crud-demo.mjs`: Chromium, `browser.newContext({ storageState, viewport: { width: 1280, height: 800 } })` (width above 768 gives inline buttons). Log every `/api/graphql` response body to `crud-demo-graphql.jsonl`.
3. List: `goto('http://localhost:3000/en/crud-demo-item/')`. Wait for `getByRole('heading', { name: 'CRUD Example Items' })` (`crud/crudDemoItemList/crudDemoItemList.component.tsx`). Fresh tenant shows heading "No items yet". Screenshot `01-list-empty.png`.
4. Create: click `getByRole('link', { name: 'Add new item' })` (same file). Expect heading "Add CRUD Example Item" (`crud/addCrudDemoItem/addCrudDemoItem.component.tsx`). Fill `getByLabel('Name:')` (or `getByPlaceholder('Name')`) with `verify-<run-id>-item` (`crud/crudDemoItemForm/crudDemoItemForm.component.tsx`). Click `getByRole('button', { name: 'Save changes' })`.
5. See in list: expect toast text "Item added successfully!" and redirect to `/en/crud-demo-item/`. Expect `getByRole('link', { name: 'verify-<run-id>-item' })` (`crud/crudDemoItemList/crudDemoItemListItem/crudDemoItemListItem.component.tsx`). The populated list's "Items" title is a `CardTitle` `div`, not a heading, so don't wait for it by role. Screenshot `02-list-created.png`.
6. View: click that link. Expect `getByRole('heading', { level: 1, name: 'verify-<run-id>-item' })` and text "Item Information" (`crud/crudDemoItemDetails/crudDemoItemDetails.component.tsx`). Save `page.url()` (it holds tenantId and itemId). Click `getByRole('link', { name: 'Back to items' })`.
7. Edit: scope to the row, `getByRole('listitem').filter({ hasText: 'verify-<run-id>-item' })`, click `getByRole('link', { name: 'Edit', exact: true })` (`crudDemoItemListItem.component.tsx`). Expect heading "Edit CRUD Example Item" and the Name field prefilled (`crud/editCrudDemoItem/editCrudDemoItem.component.tsx`). Fill `verify-<run-id>-item-edited`, click "Save changes". Expect toast "Changes saved successfully!" and the new name in the list. Screenshot `03-list-edited.png`.
8. Delete: in the edited row click `getByRole('button', { name: 'Delete', exact: true })`. Expect `getByRole('alertdialog')` with "Delete CRUD item" and "Are you sure you want to continue?". Click `getByRole('button', { name: 'Continue' })` (`confirmDialog.component.tsx`). Expect toast "Item deleted successfully!" and the row gone. Screenshot `04-list-deleted.png`.
9. API: take the `token` cookie value from the storage state and send it as `-b "token=<value>"`. Or log in with `tokenAuth` (input `email`, `password`; returns `access refresh otpAuthToken`, sets `token` and `refresh_token` cookies) using `-c jar -b jar`. POST JSON to `http://localhost:5001/api/graphql/`.
10. Tenant id: `query { currentUser { tenants { id name type } } }`. Use the `id` whose `type` is `default`.
11. Create (`addCrudDemoItemMutation`, add component): `mutation addCrudDemoItemMutation($input: CreateCrudDemoItemMutationInput!) { createCrudDemoItem(input: $input) { crudDemoItemEdge { node { id name } } } }` with `{"input": {"name": "api-<run-id>", "tenantId": "<tenantId>"}}`.
12. List (`CrudDemoItemListQuery`, trimmed, fragment fields inlined): `query CrudDemoItemListQuery($tenantId: ID!, $first: Int) { allCrudDemoItems(tenantId: $tenantId, first: $first) { edges { node { id name } } } }` with `first: 10`.
13. Read (`crudDemoItemDetailsQuery`): `query crudDemoItemDetailsQuery($id: ID!, $tenantId: ID!) { crudDemoItem(id: $id, tenantId: $tenantId) { id name } }`.
14. Update (`editCrudDemoItem.graphql.ts`): `mutation editCrudDemoItemContentMutation($input: UpdateCrudDemoItemMutationInput!) { updateCrudDemoItem(input: $input) { crudDemoItem { id name } } }` with `{"input": {"id": "<itemId>", "tenantId": "<tenantId>", "name": "api-<run-id>-edited"}}`.
15. Delete (`crudDemoItemListItem.graphql.ts`): `mutation crudDemoItemListItemDeleteMutation($input: DeleteCrudDemoItemMutationInput!) { deleteCrudDemoItem(input: $input) { deletedIds } }` with `{"input": {"id": "<itemId>", "tenantId": "<tenantId>"}}`.
16. Negative: repeat step 13 with no cookie. Expect `errors[0].message == "permission_denied"`.
17. DB: `docker compose exec backend python manage.py shell -c 'from apps.demo.models import CrudDemoItem; from apps.notifications.models import Notification; print(list(CrudDemoItem.objects.filter(tenant__creator__email="<email>").values_list("name", flat=True))); print(Notification.objects.filter(type__startswith="CRUD_ITEM", issuer__email="<email>").count())'`.

## Success and side effects

- UI: toasts "Item added successfully!", "Changes saved successfully!", "Item deleted successfully!"; list shows, renames, then drops the row; empty state "No items yet" returns.
- API: create returns `crudDemoItemEdge.node.id` (`CrudDemoItemType` global ID) and `name`; update returns `crudDemoItem.name` with the new value; delete returns `deletedIds` as a list holding only the input `id` (`["<itemId>"]`, as `packages/backend/apps/demo/tests/test_schema.py` asserts); list and read reflect each step.
- DB: one `CrudDemoItem` row per create, with `tenant` = the default tenant and `created_by` = the user; the row is gone after delete. Step 17 prints `[]` after both flows.
- Notifications: `post_save` sends `CRUD_ITEM_CREATED` to tenant owners other than the creator, and `CRUD_ITEM_UPDATED` to owners plus creator other than the editor. The drive-auth user is the only owner, so expect 0 `Notification` rows. No email, no action log entry (demo mutations have no `@action_logged`).

## Gotchas and evidence

- Every operation needs `tenantId`. The middleware sets the tenant context from it and the decorators check `features.crud.view` / `features.crud.manage` against that tenant. Without membership the error is `permission_denied`.
- Playwright role names match case-insensitive substrings: "Edit" also matches a row named `...-edited`. Keep `exact: true`.
- Pass `tenantId` as the `TenantType` global ID everywhere. The mutations also take a raw hashid (`packages/backend/common/graphql/mutations.py`), but `allCrudDemoItems` and `crudDemoItem` decode it with `from_global_id` (`packages/backend/apps/demo/schema.py`), so a raw hashid breaks those reads. Item `id` must be the `CrudDemoItemType` global ID.
- `crudDemoItem` with an unknown id in a valid tenant returns `null`, not an error (test_schema.py). The details page then shows nothing; on query error it toasts "Failed to load item details" and goes back to the list.
- Below 768 px width, row buttons move into a popover: `getByRole('button', { name: 'Open item actions' })`, then "Edit" / "Delete". The popover "Delete" deletes at once, with no confirm dialog (`crudDropdownMenu.component.tsx`).
- After save, the app navigates with `useGenerateLocalePath` to `/en/crud-demo-item/` (no tenant segment). Row links use the tenant path. Both are valid; do not assert on one URL form.
- The list query is skipped until the current tenant loads, so wait for the heading or a row, not for network idle.
- The list has no explicit ordering. Use a fresh tenant or match by the unique run name.
- Evidence under `.verification-evidence/<run-id>/`: `crud-demo.mjs`, screenshots `01`-`04`, `crud-demo-graphql.jsonl`, each curl request and response as `api-<step>.json`, and the shell output as `db-check.txt`.
- Open point: the notification UI (`packages/webapp-libs/webapp-crud-demo/src/notifications/`) needs a second tenant owner to trigger; this recipe does not cover it.

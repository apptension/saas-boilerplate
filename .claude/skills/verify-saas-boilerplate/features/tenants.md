# Tenants, members and roles

**Status:** untested. The recipe is checked against source only; no run has proven it yet.

## Source

- `packages/webapp-libs/webapp-core/src/config/routes.ts`: `addTenant` (`add-tenant`) and `tenantInvitation` (`tenant-invitation/:token`) routes.
- `packages/webapp-libs/webapp-tenants/src/config/routes.ts`: `tenant/settings/members`, `tenant/settings/roles` and the other settings routes.
- `packages/webapp/src/app/app.component.tsx`, `packages/webapp/src/app/config/routes.ts`: route tree, `LANG_PREFIX` `/:lang?/*`, `TENANT_PREFIX` `:tenantId?/*`, `PermissionAuthRoute` guards.
- `packages/webapp-libs/webapp-tenants/src/routes/addTenantForm/`: "Add Organization" page and `addTenantMutation`.
- `packages/webapp-libs/webapp-tenants/src/components/tenantForm/`: the name field and submit button.
- `packages/webapp-libs/webapp-tenants/src/routes/tenantSettings/tenantMembers/`: members page and `createTenantInvitationMutation`.
- `packages/webapp-libs/webapp-tenants/src/components/tenantInvitationForm/`: email field, roles picker, Invite button.
- `packages/webapp-libs/webapp-tenants/src/components/tenantMembersList/`: members table, `tenantMembersListQuery`, row actions, "Manage Roles" dialog.
- `packages/webapp-libs/webapp-tenants/src/routes/tenantSettings/tenantRoles/tenantRoles.graphql.ts`: `allOrganizationRolesQuery`, `assignRolesToMemberMutation`, `currentUserPermissionsQuery`.
- `packages/webapp-libs/webapp-tenants/src/routes/tenantInvitation/`: invitation page, accept and decline mutations.
- `packages/webapp-libs/webapp-tenants/src/providers/currentTenantProvider/`: picks the current tenant from the URL, then localStorage, then the personal tenant.
- `packages/webapp-libs/webapp-api-client/src/providers/commonQuery/commonQuery.graphql.ts`: `currentUser.tenants` with `membership.invitationToken`.
- `packages/webapp-libs/webapp-emails/src/templates/tenantInvitation/`: invitation email, subject and "View invitation" link.
- `packages/backend/apps/multitenancy/schema.py`: GraphQL types, mutations and their RBAC permission codes.
- `packages/backend/apps/multitenancy/serializers.py`: create tenant, create/accept/decline invitation logic.
- `packages/backend/apps/multitenancy/services/membership.py`: creates the membership and sends the invitation email and notification.
- `packages/backend/apps/multitenancy/middleware.py`: resolves `info.context.tenant` from the `tenantId` argument, membership-checked.
- `packages/backend/apps/multitenancy/managers.py`, `packages/backend/apps/multitenancy/permissions.py`: default tenant creation, system roles Owner/Administrator/Member.
- `packages/backend/apps/multitenancy/tokens.py`: invitation token, valid for `TENANT_INVITATION_TIMEOUT` (default 14 days).
- `packages/backend/apps/users/serializers.py`: sign-up creates the personal tenant (`get_or_create_user_default_tenant`).
- `packages/backend/common/emails.py`: `send_email` Celery task that renders and sends the email.

## User outcome

A user works inside organizations (tenants), invites people by email and controls what each member may do through roles.

- Sign-up gives every user a personal tenant (type `default`, named after the user). It cannot take invitations.
- Create an organization (type `organization`). The creator becomes its Owner.
- Invite a member by email with one or more roles. The invitee gets an email and, if the account exists, an in-app notification.
- The invitee accepts or declines on the invitation page.
- An Owner or Administrator changes a member's roles from the members table.

## How a user reaches it

- Add organization: `/en/add-tenant`. Logged in, any tenant. Also linked as "Create new organization" from the tenant switcher (`components/tenantSwitch/tenantSwitch.component.tsx`).
- Members: `/en/<tenantId>/tenant/settings/members`. `<tenantId>` is the Relay global ID (`base64("TenantType:<hashid>")`) the API returns. The route needs `members.view`. The invite form shows only with `members.invite`. The row actions show only with `members.roles.edit` or `members.remove`.
- Invitation: `/en/tenant-invitation/<token>`. Logged in as the invitee. The page renders only if one of the invitee's tenants has `membership.invitationToken` equal to `<token>`. Otherwise it redirects to `/en/`.
- The locale segment comes from `getLocalePath` (`/:lang/...`) in `packages/webapp-libs/webapp-core/src/utils/path.ts`. Use `en`.
- Tenant selection on the backend: every tenant-scoped operation passes `tenantId` (in `input` or as an argument). `TenantUserRoleMiddleware` sets `info.context.tenant` only when the caller has an accepted membership in it.
- Env: the `celery_default` service must run, because emails go through `send_email.apply_async`. The backend `.env` must have `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend`, `EMAIL_HOST=mailcatcher` and `VITE_WEB_APP_URL=http://localhost:3000` (all three in `packages/backend/.env.shared`). Mailcatcher has no STARTTLS, so `EMAIL_USE_TLS` must be false; the run override in `../SKILL.md` sets it.

## Recipe

Main path (browser). Paths use `$EV` from the run's `env.sh` (see `../SKILL.md`).

1. Owner: run `node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence $EV`. The helper's email and password are in `$EV/auth/result.json`. The storage state is at `$EV/auth/storage-state.json`.
2. Invitee: run the helper again with `--evidence $EV/invitee<n> --email verify-<run-id>-invitee<n>@example.com --password Verify-<run-id>!`, where `<n>` is the attempt number, starting at 1. A retry takes the next `<n>`, so it never hits the duplicate-email check of an earlier attempt, and writes to its own evidence directory, so it neither overwrites an earlier attempt's screenshots nor leaves its storage state behind. The address contains the run id, so add it to `testUsers` after every attempt (see Drive in `../SKILL.md`). Use the storage state of the attempt that passed, `$EV/invitee<n>/auth/storage-state.json`. Making the account first means the invitation is linked to a user and an in-app notification is also sent.
3. Create the organization (owner context), selectors from `tenantForm.component.tsx` and `addTenantForm.component.tsx`:
   - `page.goto('http://localhost:3000/en/add-tenant')`, expect the text "Add Organization".
   - `page.getByLabel('Name:').fill('Verify Org <run-id>')`.
   - Start `page.waitForResponse(r => r.url().includes('/api/graphql') && r.request().postData()?.includes('addTenantMutation'))`, then click `page.getByRole('button', { name: 'Create organization' })`.
   - Read `data.createTenant.tenantEdge.node.id` from the response as `tenantId`. Save it to `$EV/tenants/create-tenant.json`.
   - Expect the toast text "Organization added successfully!" (`getByText(...).first()`). Screenshot `01-tenant-created.png`.
4. Invite the member, selectors from `tenantInvitationForm.component.tsx` and `tenantMembers.component.tsx`:
   - `page.goto(`http://localhost:3000/en/${tenantId}/tenant/settings/members`)`. Expect "Invite new member".
   - `page.getByLabel('Email:').fill(inviteeEmail)`.
   - Click `page.getByRole('button', { name: 'Select roles' })`, then `page.getByRole('button', { name: /^Member\b/ })`, then `page.getByRole('button', { name: 'Invite', exact: true })`.
   - Expect "User invited successfully!". The row `page.getByRole('row').filter({ hasText: inviteeEmail })` shows "No" and a "Resend" button. Screenshot `02-invited.png`.
5. Read the email: poll `GET http://localhost:1080/messages` (up to 90 s) for a message with a recipient equal to `inviteeEmail` once its angle brackets are stripped (mailcatcher lists `<address>`; lowercase only the domain on both sides, as Django's `normalize_email` does, so `Alice@` and `alice@` stay different) and whose `subject` is "You're invited to join a team". Fetch `GET /messages/<id>.html` and save it as `$EV/tenants/invitation-email.html`. Extract the token with `/tenant-invitation\/([0-9a-z]+-[0-9a-f]+)/`.
6. Accept (invitee context), selectors from `tenantInvitation.component.tsx`:
   - `page.goto(`http://localhost:3000/en/tenant-invitation/${token}`)`. Expect "Organization Invitation" and the text `Verify Org <run-id>`. Screenshot `03-invitation.png`.
   - Click `page.getByRole('button', { name: 'Accept invitation' })`. Expect "Invitation accepted!". The URL then contains `tenantId`. Screenshot `04-accepted.png`.
7. Change the role (owner context), selectors from `membershipEntry.component.tsx`:
   - Reload the members page. In the invitee row expect "Yes" and the badge "Member".
   - Click the row's only button, `row.getByRole('button')` (the icon-only actions trigger). Then click `page.getByRole('menuitem', { name: 'Manage roles' })`.
   - In `page.getByRole('dialog')`, click `getByRole('button', { name: /^Member\b/ })` to deselect it and `getByRole('button', { name: /^Administrator\b/ })` to select it. Then click `getByRole('button', { name: 'Save Roles' })`.
   - Expect "The user roles were updated successfully!" and the row badge "Administrator". Screenshot `05-role-changed.png`.

Secondary path (API only, same two users). Log in each user with curl into its own cookie jar:
`mutation loginFormMutation($input: ObtainTokenMutationInput!) { tokenAuth(input: $input) { access refresh otpAuthToken } }` with `{"input":{"email":"...","password":"..."}}`.

1. Owner: `mutation addTenantMutation($input: CreateTenantMutationInput!) { createTenant(input: $input) { tenantEdge { node { id name } } } }` with `{"input":{"name":"Verify Org API <run-id>"}}`.
2. Owner: `query allOrganizationRolesQuery($tenantId: ID!) { allOrganizationRoles(tenantId: $tenantId) { edges { node { id name isOwnerRole } } } }` (field subset of the source query). Note the Member and Administrator ids.
3. Owner: `mutation createTenantInvitationMutation($input: CreateTenantInvitationMutationInput!) { createTenantInvitation(input: $input) { ok } }` with `{"input":{"email":"<invitee>","organizationRoleIds":["<memberRoleId>"],"tenantId":"<tenantId>"}}`. Expect `ok: true`.
4. Invitee: `query { currentUser { tenants { id name membership { id invitationAccepted invitationToken } } } }` (fields from `commonQueryCurrentUserQuery`). Take `membership.id` and `invitationToken` of the new tenant.
5. Invitee: `mutation acceptTenantInvitationMutation($input: AcceptTenantInvitationMutationInput!) { acceptTenantInvitation(input: $input) { ok } }` with `{"input":{"id":"<membershipId>","token":"<token>"}}`.
6. Owner: `mutation assignRolesToMemberMutation($membershipId: ID!, $tenantId: ID!, $roleIds: [ID]!) { assignRolesToMember(membershipId: $membershipId, tenantId: $tenantId, roleIds: $roleIds) { membership { id organizationRoles { id name color } } ok } }` with the Administrator role id. Expect `ok: true` and `organizationRoles[0].name == "Administrator"`.

## Success and side effects

- DB: one `Tenant` with `type="organization"` and `creator` = owner. The owner's `TenantMembership` has `role="OWNER"`, `is_accepted=True` and an Owner `TenantMembershipRole`. The tenant has three system `OrganizationRole` rows: Owner, Administrator, Member.
- After the invite: an invitee membership with `is_accepted=False`, `user` set (or `invitee_email_address` if no account existed), and a Member `TenantMembershipRole`.
- After accepting: `is_accepted=True` and `invitation_accepted_at` set. After the role change, the membership has only the Administrator role. The legacy `role` column stays `MEMBER`.
- Check with `docker compose exec backend python manage.py shell -c 'from apps.multitenancy.models import Tenant, TenantMembership; t = Tenant.objects.get(name="Verify Org <run-id>"); print(t.type, [(str(m.user), m.role, m.is_accepted, list(m.membership_roles.values_list("role__name", flat=True))) for m in TenantMembership.objects.get_all().filter(tenant=t)])'`.
- Email: one "You're invited to join a team" message to the invitee in mailcatcher, with a "View invitation" link to `<VITE_WEB_APP_URL>/en/tenant-invitation/<token>`.
- Notifications (`apps.notifications.sender`): `TENANT_INVITATION_CREATED` for an invitee who already has an account, and `TENANT_INVITATION_ACCEPTED` for the inviter.
- Role change writes an action log entry (`log_action`, entity `tenant_membership`) and clears the invitee's permission cache.

## Gotchas and evidence

- A personal tenant cannot take invitations. The API returns "Invitation for personal tenant cannot be created." and the members page shows "If you wish to invite people, you need to create an organization." Always create an organization first.
- `createTenantInvitation` and `assignRolesToMember` sit in `TenantOwnerMutation`: the caller needs Owner or Administrator access plus `members.invite` or `members.roles.edit`. Without a valid `tenantId` the tenant context is empty and the call fails with "Tenant is required." or a permission error.
- Only an Owner can assign or invite with the Owner role. Removing the last Owner fails with "Cannot remove the Owner role: there must be at least one owner in the organization."
- A second invitation to the same email in the same tenant fails with "Invitation already exists". Use a fresh org per run.
- The email is sent asynchronously by Celery and rendered with Node in `/app/scripts/runtime`. If no message arrives, check the `celery_default` logs. The email is HTML only, so read `/messages/<id>.html`; `.plain` may be missing.
- The invitation page compares the URL token with `invitationToken` computed for the logged-in user. Open it as the invitee, not the owner, or it redirects to `/en/`.
- Permissions are cached for 300 s on the server (`get_user_permissions_for_tenant`) and with `cache-first` in the webapp (`usePermissionCheck`). Reload the page after a role change before checking what the member can see.
- Toast text is also mirrored in a live region, so use `.first()` on `getByText`.
- `drive-auth.mjs` saves evidence under `<evidence>/auth/`. Point the second run at a subfolder so the storage states do not clash.
- Open point: whether `generateTenantPath` yields `/en/<id>/` or `/en//<id>/` after creation is not clear from source. Assert that the URL contains `tenantId`, not the exact URL.
- Open point: the accessible names of role buttons join the role name with the "System" or "(System)" badge text. The regexes above match on the prefix only. Confirm them on the first run.
- Evidence in `$EV/tenants/`: `create-tenant.json`, `invite-response.json` (from `waitForResponse`), `invitation-email.html`, `accept-response.json`, `assign-roles-response.json`, `db-memberships.txt`, screenshots `01` to `05`, and a `run.md` with each step's result.

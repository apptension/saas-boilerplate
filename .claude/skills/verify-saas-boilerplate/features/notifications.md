# Notifications

**Status:** untested. The recipe is checked against source only; no run has proven it yet.

## Source

- `packages/backend/apps/notifications/models.py`: `Notification` (user, type, data, issuer, created_at, read_at).
- `packages/backend/apps/notifications/sender.py`: `send_notification(user, type, data, issuer)`, runs the enabled strategies.
- `packages/backend/apps/notifications/strategies.py`: `InAppNotificationStrategy` writes the row.
- `packages/backend/apps/notifications/signals.py`: post_save on a new row broadcasts `NotificationCreatedSubscription` to group `str(user.id)`.
- `packages/backend/apps/notifications/schema.py`: `allNotifications`, `hasUnreadNotifications`, `unreadNotificationsCount`, `updateNotification`, `markReadAllNotifications`, subscription `notificationCreated`.
- `packages/backend/apps/notifications/serializers.py`: `UpdateNotificationSerializer` (`isRead`).
- `packages/backend/apps/demo/notifications.py` and `packages/backend/apps/demo/signals.py`: CRUD item save notifies tenant owners other than the creator.
- `packages/backend/apps/multitenancy/notifications.py`: tenant invitation created, accepted, declined.
- `packages/backend/apps/multitenancy/tasks.py`: Celery `export_action_logs` creates `ACTION_LOG_EXPORT_READY` / `_FAILED`.
- `packages/backend/config/asgi.py`: WebSocket route `api/graphql/` behind `JSONWebTokenCookieMiddleware` (`packages/backend/apps/users/authentication.py`).
- `packages/backend/config/settings.py`: `NOTIFICATIONS_STRATEGIES`, `CHANNEL_LAYERS` on redis, `ACCESS_TOKEN_COOKIE = "token"`.
- `packages/webapp-libs/webapp-notifications/src/notifications.component.tsx`: popover, list query, subscription, cache update.
- `packages/webapp-libs/webapp-notifications/src/notifications.graphql.ts`: `notificationsListQuery`, `NotificationCreatedSubscription`.
- `packages/webapp-libs/webapp-notifications/src/notificationsButton/notificationsButton.component.tsx`: bell button and unread badge.
- `packages/webapp-libs/webapp-notifications/src/notificationsList/notificationsList.component.tsx`: title, "Mark all as read", empty state.
- `packages/webapp-libs/webapp-notifications/src/notificationsList/notificationsList.graphql.ts`: `notificationsListMarkAsReadMutation`.
- `packages/webapp-libs/webapp-notifications/src/notification/notification.component.tsx`: one item, `data-status`, "Mark as read" toggle.
- `packages/webapp-libs/webapp-notifications/src/notification/notification.graphql.ts`: `notificationMutation`.
- `packages/webapp-libs/webapp-crud-demo/src/notifications/crudItemCreated/crudItemCreated.component.tsx`: template for `CRUD_ITEM_CREATED`.
- `packages/webapp/src/shared/constants/notificationTemplates.ts`: type to template map.
- `packages/webapp/src/shared/components/layout/header/userMenu/userMenu.component.tsx`: mounts `<Notifications>` in the header for logged-in users.
- `packages/webapp-libs/webapp-api-client/src/graphql/webSocketLink.ts`: subscriptions-transport-ws client on `ws://<host>/api/graphql/`.
- `packages/webapp-libs/webapp-core/src/toast/toaster/toaster.component.tsx`: toasts render with `role="alert"`.

## User outcome

- A bell in the header shows a red badge with the unread count (`99+` above 99) when anything is unread.
- New notifications arrive live over the GraphQL subscription; the badge count goes up without a reload.
- The bell opens a popover titled "Notifications" with the 20 newest items and infinite scroll.
- Each item shows the issuer's email as title, a type-specific message, a relative date and an unread bar.
- "Mark as read" / "Mark as unread" toggles one item; "Mark all as read" clears all and shows a success toast.
- Clicking an item body runs the template's action, e.g. `CRUD_ITEM_CREATED` navigates to the CRUD item.

## How a user reaches it

- Log in. `UserMenu` renders the bell only when `isLoggedIn` and `currentUser` are set. Any page with the header works, e.g. `http://localhost:3000/en`.
- Notifications are per user, not per tenant. No tenant header is needed for the queries.
- Must run: backend (daphne `runserver`, serves HTTP and WebSocket), postgres, redis (channel layer for the live push). Celery is not needed for CRUD and invitation triggers; only the action log export trigger needs `celery_default`.
- Every app trigger needs a second user: CRUD item created by a non-owner member, invitation by another tenant owner. The recipe below saves a real `CrudDemoItem` in the test user's default tenant with `created_by` set to a helper user made in the shell. That runs the app's own post_save signal and sender, but skips the UI path for the second user.

## Recipe

1. Run `node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"`. The storage state is `$EV/auth/storage-state.json`. The helper's email and password are in `$EV/auth/result.json`. Below, `<email>` is that email.
2. Write `.verification-evidence/<run-id>/notifications.mjs`. It launches Chromium, `browser.newContext({ storageState })`, and, before it opens `http://localhost:3000/en`, registers `page.on('websocket', ws => { ws.on('framesent', ...); ws.on('framereceived', ...) })` so no frame is missed. The `framesent` handler resolves a promise, `subscribed`, on the first frame whose payload includes `notificationCreated`.
3. Wait for the bell: `page.getByRole('button', { name: 'Open notifications' })` (aria-label in `notificationsButton.component.tsx`). Expect `data-unread="false"`. Screenshot `01-bell-empty.png`. Then `await subscribed` (with a timeout), so the trigger cannot fire before the browser asks for the live subscription. The listeners were registered before navigation, so a frame sent during page load still counts. That frame only shows the browser sent the request: `DefaultGraphqlWsConsumer` (`packages/backend/apps/websockets/consumers.py`) keeps the library default `confirm_subscriptions = False`, so no frame tells you when the server has joined the user's group. Wait another 3 s (`page.waitForTimeout(3000)`) before step 4.
4. Add `verify-<run-id>-issuer@example.com` to `testUsers` in `owned.json` now, before the trigger. The address contains the run id, so no account with it can predate the run (see Drive in `../SKILL.md`), and Cleanup still finds the issuer if the shell fails after saving it. Then, from the same script, with the page still open, run the trigger with `execFileSync('docker', ['compose', 'exec', '-T', 'backend', 'python', 'manage.py', 'shell', '-c', code])`, where `code` is:
   ```python
   from apps.users.models import User
   from apps.multitenancy.models import Tenant
   from apps.demo.models import CrudDemoItem
   owner = User.objects.get(email="<email>")
   tenant = Tenant.objects.filter(creator=owner, type="default").first()
   issuer = User.objects.filter(email="verify-<run-id>-issuer@example.com").first()
   issuer = issuer or User.objects.create_user("verify-<run-id>-issuer@example.com", "Unused-pass-123")
   item = CrudDemoItem.objects.create(tenant=tenant, name="verify-<run-id> item", created_by=issuer)
   print(item.id)
   ```
   Save stdout to `shell-trigger.txt`. A repeat attempt reuses the same issuer.
5. Without reloading, wait up to 15 s for `button[aria-label="Open notifications"][data-unread="true"]`. Its inner text must be `1`. Screenshot `02-badge.png`. If it only appears after a reload, check `ws-frames.jsonl` for a received `notificationCreated` data frame. No frame could still be the race above, so repeat the recipe once from step 1 with a new account (the helper generates one by default) and the same steps, so every count stays at 1. Record both attempts. The 3 s wait is no readiness guarantee, so a miss on both attempts is inconclusive, not a proven subscription failure: report it as "live push not observed", with `ws-frames.jsonl` and `docker compose logs --tail 100 backend`.
6. Click the bell. Expect `page.getByRole('heading', { name: 'Notifications', exact: true })` (`notificationsList.component.tsx`). Find the item with `page.locator('[data-status]').filter({ hasText: 'verify-<run-id> item' })` (`notification.component.tsx`). Expect `data-status="unread"` and the issuer email as text. Screenshot `03-list.png`.
7. Inside the item click `getByRole('button', { name: 'Mark as read', exact: true })`. Do not click the item body; that navigates to the CRUD item. Expect `data-status="read"`, the button label now `Mark as unread`, and the bell `data-unread="false"` with no badge. Screenshot `04-read.png`.
8. Click `Mark as unread` in the item; the badge shows `1` again. Then click `page.getByRole('button', { name: 'Mark all as read' })`. Expect `page.getByRole('alert')` with text `All notifications marked as read.` (`useMarkAllAsRead`, toaster). Screenshot `05-all-read.png`.
9. API. Read the `token` cookie from the storage state (`jq -r '.cookies[] | select(.name=="token") | .value'`), or log in with `tokenAuth(input: {email, password}) { access refresh otpAuthToken }` (`packages/webapp/src/shared/components/auth/loginForm/loginForm.graphql.ts`; serializer `CookieTokenObtainPairSerializer`) using `curl -c jar`. Then:
   ```bash
   curl -s -b "token=$TOKEN" -H 'Content-Type: application/json' http://localhost:5001/api/graphql/ \
     -d '{"query":"query notificationsListQuery($count: Int = 20, $cursor: String) { hasUnreadNotifications unreadNotificationsCount allNotifications(first: $count, after: $cursor) { edges { node { id data createdAt readAt type issuer { id avatar email } } } pageInfo { endCursor hasNextPage } } }"}'
   ```
   This is `notificationsListQuery` with its fragments inlined. Expect one `CRUD_ITEM_CREATED` node, `readAt` set, `unreadNotificationsCount: 0`. Save as `api-list.json`.
10. Toggle by API with the node `id` (a relay global id), text from `notification.graphql.ts`:
    `mutation notificationMutation($input: UpdateNotificationMutationInput!) { updateNotification(input: $input) { hasUnreadNotifications unreadNotificationsCount notificationEdge { node { id readAt } } } }` with `{"input":{"id":"<id>","isRead":false}}`. Expect `unreadNotificationsCount: 1`, `readAt: null`.
11. Clear by API, text from `notificationsList.graphql.ts`:
    `mutation notificationsListMarkAsReadMutation($input: MarkReadAllNotificationsMutationInput!) { markReadAllNotifications(input: $input) { ok hasUnreadNotifications unreadNotificationsCount } }` with `{"input":{}}`. Expect `ok: true`, `hasUnreadNotifications: false`, `unreadNotificationsCount: 0`.
12. Confirm in the DB: `Notification.objects.filter(user__email="<email>").values("type", "read_at", "issuer__email")` in a manage.py shell (`from apps.notifications.models import Notification`). Save as `db-check.txt`.

## Success and side effects

- One `Notification` row: `type="CRUD_ITEM_CREATED"`, `data={"id": <CrudDemoItemType global id>, "name": "verify-<run-id> item"}`, issuer is the helper user, `read_at` set at the end.
- A `notificationCreated` frame arrives on the `/api/graphql/` WebSocket and the badge reaches `1` without a reload.
- Badge and `data-unread` track `unreadNotificationsCount` / `hasUnreadNotifications` after each toggle.
- Side effects: a helper user `verify-<run-id>-issuer@example.com` (with its own default tenant, if a signal creates one) and a CRUD item in the test user's tenant. Nothing is mailed for this trigger. The helper's email is in `testUsers` from step 4, so Cleanup deletes it.

## Gotchas and evidence

- The issuer is not a tenant member. The signal only checks `tenant.owners` and `created_by`, so the notification still goes out. A full UI path needs the second user invited and accepted first.
- `send_entry_updated_notification` only fires when `edited_by` is set, which the GraphQL update mutation does. A plain `.save()` in the shell sends nothing.
- The broadcast runs inside the shell process through redis. If redis is down, the row is still created but nothing is pushed.
- The WebSocket authenticates only from the `token` cookie. Without it, `subscribe` raises "Authentication required for notifications subscription".
- `allNotifications` and the counts have no permission class. Without a cookie, expect an error, not an empty list.
- The bell shows `NotificationsButtonFallback` (no badge) while the first query loads. Wait for the network to settle before you assert "no badge".
- `en.json` stores the CRUD message with literal `&quot;`. Match on the item name, not the full sentence.
- The list query is cache-first. The subscription adds the item to the Apollo cache; a reload is only a fallback check.
- Open point: the `CsrfViewMiddleware` is on. The GraphQL view is a DRF `api_view`, which should be CSRF exempt with cookie JWT auth. If curl gets 403, retry through `http://localhost:3000/api/graphql/`.
- Alternative single-user trigger: activity log export (`exportActionLogsMutation`) creates `ACTION_LOG_EXPORT_READY` from Celery. It needs `celery_default` and file storage, so this recipe does not use it.
- Evidence under `.verification-evidence/<run-id>/`: `notifications.mjs`, `shell-trigger.txt`, `ws-frames.jsonl`, `console.log`, screenshots `01`..`05`, `api-list.json`, `api-toggle.json`, `api-mark-all.json`, `db-check.txt`.

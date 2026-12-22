# Subscriptions and finances

**Status:** untested. The recipe is checked against source only; no run has proven it yet.
The recipe stays unproven until `STRIPE_TEST_SECRET_KEY` (a real `sk_test_...` key) is set in `packages/backend/.env`, copied from `packages/backend/.env.shared`, where both `STRIPE_TEST_SECRET_KEY` and `STRIPE_LIVE_SECRET_KEY` hold `<CHANGE_ME>` placeholders. With the placeholders, source shows that `run_local.sh` skips Stripe init, `STRIPE_ENABLED` is False, new tenants get no Stripe customer, `allSubscriptionPlans` returns an empty list, and `activeSubscription` calls `Customer.get_or_create`, which needs the Stripe API. The page then shows "No active plan" and the edit page shows "No subscription plans are currently available.".

## Source

- `packages/webapp-libs/webapp-finances/src/config/routes.ts`: `subscriptions` and `finances` route config.
- `packages/webapp/src/app/app.component.tsx`: mounts billing routes under `PermissionAuthRoute permissions="billing.view"`.
- `packages/webapp/src/shared/components/layout/sidebar/sidebar.component.tsx`: "Subscriptions" and "Payments" links.
- `packages/webapp-libs/webapp-finances/src/routes/subscriptions/currentSubscription.component.tsx`: page header and tabs.
- `packages/webapp-libs/webapp-finances/src/routes/subscriptions/subscriptions.content.tsx`: current plan card and the edit and cancel links.
- `packages/webapp-libs/webapp-finances/src/routes/subscriptions/paymentMethod.content.tsx` and `transactionsHistory.content.tsx`: the other tabs.
- `packages/webapp-libs/webapp-finances/src/routes/editSubscription/`: plans page, `subscriptionChangeActiveSubscriptionMutation`, plan cards.
- `packages/webapp-libs/webapp-finances/src/routes/editSubscription/subscriptionPlans/subscriptionPlans.graphql.ts`: `subscriptionPlansAllQuery`.
- `packages/webapp-libs/webapp-finances/src/hooks/useSubscriptionPlanDetails/useSubscriptionPlanDetails.hook.ts`: plan display names and prices.
- `packages/webapp-libs/webapp-finances/src/hooks/useActiveSubscriptionDetailsData/useActiveSubscriptionDetailsData.ts`: current, next, trial and cancelled state.
- `packages/webapp-libs/webapp-finances/src/services/stripe/client.ts` and `packages/webapp-libs/webapp-core/src/config/env.ts`: `loadStripe(VITE_STRIPE_PUBLISHABLE_KEY)`.
- `packages/backend/apps/finances/schema.py`: queries, mutations, `billing.view` and `billing.manage` checks.
- `packages/backend/apps/finances/serializers.py`: `TenantSubscriptionScheduleSerializer` (trial and payment-method rules).
- `packages/backend/apps/finances/services/subscriptions.py`: schedule create, update and phases.
- `packages/backend/apps/finances/signals.py`: free plan schedule on tenant creation.
- `packages/backend/apps/finances/webhooks.py` and `notifications.py`: dj-stripe webhook handlers and emails.
- `packages/backend/apps/finances/constants.py`: `free_plan`, `monthly_plan` (10 cents), `yearly_plan` (15 cents).
- `packages/backend/apps/finances/management/commands/init_subscriptions.py` and `packages/backend/apps/users/management/commands/init_customers_plans.py`: Stripe seed commands.
- `packages/backend/scripts/runtime/run_local.sh`: Stripe init gate (lines 35-42).
- `packages/backend/config/settings.py`: Stripe settings and `STRIPE_ENABLED`.
- `packages/backend/apps/multitenancy/permissions.py`: OWNER has all permissions, ADMIN has `billing.view` only.
- `packages/backend/apps/multitenancy/middleware.py`: tenant comes from the `tenantId` argument or `input.tenantId`.
- `packages/backend/apps/finances/tests/fixtures.py`: the only place that points `stripe.api_base` at `http://stripemock:12111`.
- `docker-compose.yml` and `docker-compose.local.yml`: `stripemock` service, ports 12111 and 12112.

## User outcome

A tenant owner sees the tenant's Stripe subscription and can change it. Sub-features:

- Plans: Free, Monthly, Yearly, from `allSubscriptionPlans`. The first paid plan starts a trial of `SUBSCRIPTION_TRIAL_PERIOD_DAYS` days (default 7).
- Change plan: `changeActiveSubscription` updates the Stripe subscription schedule.
- Cancel: `cancelActiveSubscription` moves the tenant to Free at the end of the period.
- Payment methods: add a card through Stripe Elements (`createSetupIntent`), set the default card, delete a card.
- Transaction history: succeeded charges from `allCharges`.
- One-time payment demo at `finances/payment-confirm` (sidebar "Payments").

## How a user reaches it

- Routes, matched by `/:lang?/:tenantId?/...` with locale `en`: `/en/<tenantId>/subscriptions`, `/en/<tenantId>/subscriptions/payment-methods`, `/en/<tenantId>/subscriptions/transaction-history`, `/en/<tenantId>/subscriptions/current-subscription/edit`, `/en/<tenantId>/subscriptions/current-subscription/cancel`, `/en/<tenantId>/subscriptions/payment-methods/edit`.
- The user must be logged in (`AuthRoute`) and hold `billing.view`. The edit and cancel links and all mutations need `billing.manage`. The default tenant made at sign-up gives the user OWNER (`managers.py`), so the user has both.
- `<tenantId>` is the Relay global id from `currentUser.tenants[].id`, `base64("TenantType:<hashid>")`. Without it in the URL, the webapp picks the stored tenant, then the first personal tenant (`currentTenantProvider.utils.ts`).
- Required env: `STRIPE_TEST_SECRET_KEY` and `STRIPE_LIVE_MODE=False` in `packages/backend/.env`. `VITE_STRIPE_PUBLISHABLE_KEY` in the webapp env is needed only for the payment method form. `DJSTRIPE_WEBHOOK_SECRET` is needed only for webhooks.
- The running backend uses the real Stripe API in test mode. `stripemock` is only wired in pytest fixtures.

## Recipe

Run this recipe only on a stack this run started (its own Compose project and DB volume). The Stripe seed commands act on every tenant in the database: `init_customers_plans` creates a Stripe customer and plan for each tenant without one, so on a reused stack it would change other people's tenants and the shared Stripe test account.

1. Before Launch step 7 starts the backend, check `packages/backend/.env`: `STRIPE_LIVE_MODE=False` and a real `sk_test_...` in `STRIPE_TEST_SECRET_KEY`. Launch step 7 also refuses a live key or live mode, because the backend's startup runs the Stripe seed commands with whatever key it gets. Once the backend is up, check the effective keys: `docker compose exec backend python manage.py shell -c 'from django.conf import settings; print(settings.STRIPE_ENABLED, settings.STRIPE_LIVE_MODE)'`. Expect `True False`. If not, stop and report the missing key; do not mark the recipe proven.
2. Seed Stripe in this order: `docker compose exec backend python manage.py djstripe_sync_models Product Price`, then `python manage.py init_subscriptions`, then `python manage.py init_customers_plans` (same `exec` form). Save output to `.verification-evidence/<run-id>/stripe-init.txt`.
3. Run `node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"` only after step 2. The helper's email and password are in `$EV/auth/result.json`. The tenant signal needs the `free_plan` price.
4. Log in with curl (from `loginForm.graphql.ts`), keeping the cookie jar: `mutation loginFormMutation($input: ObtainTokenMutationInput!) { tokenAuth(input: $input) { access refresh otpAuthToken } }` with `{"input":{"email":"<email>","password":"<password>"}}`.
5. Get the tenant id with the same jar: `query { currentUser { tenants { id name type } } }` (fields from `commonQuery.graphql.ts`). Save the response as `api-tenants.json`.
6. API step. Post this query, copied from `subscriptionPlans.graphql.ts`, and save the response as `api-plans.json`. Expect three nodes with `product.name` `free_plan`, `monthly_plan` and `yearly_plan`. Note the `pk` of `monthly_plan`.
   ```graphql
   query subscriptionPlansAllQuery {
     allSubscriptionPlans(first: 100) {
       edges {
         node {
           ...subscriptionPriceItemFragment
           id
           pk
           product {
             id
             name
           }
           unitAmount
         }
       }
     }
   }
   fragment subscriptionPriceItemFragment on StripePriceType {
     id
     pk
     product {
       id
       name
     }
     unitAmount
   }
   ```
7. Browser script with the storage state. Open `http://localhost:3000/en/<tenantId>/subscriptions`. Expect `getByRole('heading', { name: 'Subscription plan' })` (`currentSubscription.component.tsx`), then `getByText('Current plan:')` and `getByText('Free plan')` (`subscriptions.content.tsx`). Screenshot `01-current-free.png`.
8. Click `getByRole('link', { name: 'Edit subscription' })` (`subscriptions.content.tsx`). Expect `getByRole('heading', { name: 'Plans' })` (`editSubscription.component.tsx`). Screenshot `02-plans.png`.
9. Find the Monthly card: `page.locator('div').filter({ hasText: 'Flexible monthly subscription' }).filter({ has: page.getByRole('button', { name: 'Select plan' }) }).last()`. Click its `getByRole('button', { name: 'Select plan' })` (`subscriptionPlanItem.component.tsx`).
10. Expect the toast `Plan changed successfully` and a redirect to `/en/<tenantId>/subscriptions` (`editSubscription.hook.ts`). Expect `Monthly`, `$0.10 /` with `month`, `Next billing plan:`, and a `Cancel subscription` link. Screenshot `03-current-monthly.png`.
11. Backend check: `docker compose exec backend python manage.py shell -c 'from djstripe.models import Customer; from apps.multitenancy.models import Tenant; c=Customer.objects.get(subscriber=Tenant.objects.get(creator__email="<email>", type="default")); s=c.schedules.filter(status="active").first(); print(c.id, s.id, [p["items"][0]["price"] for p in s.phases])'`. Save as `djstripe-schedule.txt`.

## Success and side effects

- UI: toast `Plan changed successfully`, current plan `Monthly`, and the Monthly card on the plans page shows the `Active` badge and a disabled `Current plan` button.
- API: `changeActiveSubscription.subscriptionSchedule.phases[0].item.price.product.name` is `monthly_plan`. `canActivateTrial` turns false once the Stripe subscription with `trial_end` is synced.
- dj-stripe rows: one `Customer` with `subscriber` set to the tenant, and one active `SubscriptionSchedule` whose phases name the monthly price id from step 6.
- An `ActionLog` row with `entity_type="subscription"` is written only if action logging is enabled for the tenant.
- Emails: none on plan change. `TRIAL_EXPIRES_SOON` and `SUBSCRIPTION_ERROR` go out only from webhooks, through the Celery `send_email` task. Mailcatcher should show no new billing message.

## Gotchas and evidence

- Without a trial and without a payment method, the backend raises "Customer has no payment method setup" and the UI shows `You need first to add a payment method. Go back and set it there`. A fresh tenant can activate a trial, so step 9 needs no card.
- If the keys are set but `init_subscriptions` has not run, tenant creation fails. `initialize_tenant` gets no free price, and `create_schedule` raises `SubscriptionOrPriceNotDefined`, which the signal re-raises.
- `djstripe_sync_models Product Price` pulls every product in the Stripe test account. Old or duplicate `monthly_plan` prices show up as extra cards.
- Env changes reach the backend only when the container is recreated, because the backend reads `packages/backend/.env` through `env_file`. Vite reads `VITE_*` only at startup.
- The recipe creates a Stripe customer and subscription schedule in the Stripe test account. Cleanup deletes only local rows, so cancel the schedule and delete the customer in the Stripe dashboard, or note them in `run.md`.
- Prices are cents: 10 and 15 show as `$0.10` and `$0.15`.
- Webhooks are served at `/api/finances/stripe/webhook/` (from `config/urls_api.py`, `apps/finances/urls.py` and the dj-stripe 2.8.1 default `DJSTRIPE_WEBHOOK_URL`). Forwarding them needs the Stripe CLI, which this skill does not provide.
- Open point: without webhook forwarding, source does not prove that `customer.subscription` is synced after the schedule update, so `Free trial expiry date:` may not render.
- Open point: the payment method form uses Stripe Elements iframes. Source does not settle the Playwright frame selectors or a test card, so this recipe does not cover adding a card.
- Open point: with placeholder keys, the exact GraphQL error that `activeSubscription` returns was not traced through `SanitizeErrorsMiddleware`.
- Evidence under `.verification-evidence/<run-id>/`: `stripe-init.txt`, `api-tenants.json`, `api-plans.json`, the browser script, `01-current-free.png`, `02-plans.png`, `03-current-monthly.png`, `djstripe-schedule.txt`, and the mailcatcher `GET /messages` output before and after.

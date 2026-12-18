# Auth: sign up, confirm email, log in

**Status:** proven on 2026-12-18 by a full run (launch, drive, cleanup) on `master` @ `d29f2eac`.

## Source

- `packages/webapp/src/routes/auth/` (signup, confirmEmail, login, logout, passwordReset, validateOtp pages)
- `packages/webapp/src/shared/components/auth/signupForm/` (sign-up form, `signUp` mutation)
- `packages/webapp/src/shared/components/auth/loginForm/` (login form, `tokenAuth` mutation)
- `packages/webapp-libs/webapp-core/src/config/routes.ts` (`auth/signup`, `auth/confirm/:user/:token`, `auth/login`)
- `packages/webapp-libs/webapp-emails/src/templates/accountActivation/` (activation email and its link)
- `packages/backend/apps/users/` (`schema.py` mutations, `serializers.py` sign-up and confirm, `notifications.py` email, `utils.py` auth cookies)
- `packages/backend/apps/multitenancy/managers.py` (default tenant created at sign-up)

## User outcome

A visitor creates an account with email and password, gets an activation
email, confirms the address through its link, and logs in.

- Sign-up logs the user in at once and creates a personal tenant.
- The activation email holds a "Verify my email" link to
  `/en/auth/confirm/<user>/<token>`.
- Opening the link marks the user confirmed and shows the login page with
  a success toast.
- Login sets the `token` and `refresh_token` cookies.

Not covered here: password reset, two-factor (OTP), passkeys, SSO and
social login.

## How a user reaches it

- Sign-up: `/en/auth/signup`. Login: `/en/auth/login`. Both are anonymous
  routes; a logged-in user is redirected away.
- Needs `backend`, `celery_default` (sends the email) and mailcatcher
  running, and the email templates built (`pnpm nx run webapp-emails:build`).

## Recipe

1. Run the helper:

   ```bash
   node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"
   ```

   It drives these steps in Chromium:
   1. `/en/auth/signup`: fill `getByLabel('Email address')` and
      `getByLabel('Password')`, check `getByRole('checkbox')` (terms),
      click `getByRole('button', { name: 'Create account', exact: true })`
      (`signupForm.component.tsx`). The page leaves `/auth/signup`.
   2. Poll `GET localhost:1080/messages` until a message to the new
      address arrives, then read `/messages/<id>.html` and take the
      `/auth/confirm/` link.
   3. In a fresh, logged-out context, open the link. The page lands on
      `/en/auth/login` with the toast "Congratulations! Now you can log in."
      (`confirmEmail.component.tsx`).
   4. Fill `Email address` and `Password`, click
      `getByRole('button', { name: 'Sign in', exact: true })` (`loginForm.component.tsx`).
      The page leaves `/auth/login`.
   5. `POST /api/graphql/` with `{ currentUser { id email tenants { id name type } } }`
      using the logged-in cookies.

2. Check the confirmed flag in the database:

   ```bash
   docker compose exec -T backend python manage.py shell -c "from django.contrib.auth import get_user_model; u = get_user_model().objects.get(email='<email>'); print(u.is_confirmed, u.is_active)"
   ```

## Success and side effects

- The helper prints `PASS` for `signup`, `activation-email`,
  `confirm-email`, `login` and `current-user-api`, and exits 0.
- `auth/current-user.json` holds the new email and one tenant of type
  `default`.
- The database check prints `True True`.
- Mailcatcher holds one email to the new address, subject "Verify your
  email to get started".

## Gotchas and evidence

- Email goes through the Celery `send_email` task. With `celery_default`
  stopped, or with `EMAIL_USE_TLS` left at its default `True` (see the run
  override in `../SKILL.md`), step 2 times out after 90 s and the helper
  saves the last `mailcatcher-messages.json`.
- The login page also has a "Sign in with Passkey" button, so the submit
  button needs `exact: true`.
- The link in the email uses `WEB_APP_URL` (default
  `http://localhost:3000`). The helper keeps the path and opens it on
  `BASE_URL`.
- The confirm page fires its mutation once on load and then redirects;
  reopening a used link shows "Invalid token."
- A password must pass Django's validators: 8 characters or more, not
  common, not all digits. The helper's default `Verify-<timestamp>-<random>!` passes.
- Evidence in `$EV/auth/`: `01-signup.png`, `activation-email.html`,
  `03-confirm-email.png`, `04-login.png`, `current-user.json`,
  `storage-state.json`, `mailcatcher-message-ids.json`, `result.json`,
  plus the database check output in `run.md`.

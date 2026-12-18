---
name: verify-saas-boilerplate
description: Launch and drive the SaaS Boilerplate app (Django + Celery backend, React webapp, Docker Compose) like a user, and keep evidence. Use to confirm a UI or API change in the running app, at the webapp on localhost:3000, GraphQL on localhost:5001/api/graphql/ or the admin on localhost:5001/admin/.
---

# Verify SaaS Boilerplate

Start the local stack, check it, drive one feature as a user, keep the
evidence and clean up. Every command runs from the repository root. The
feature recipes are in [features/README.md](features/README.md).

A run has an id, a UTC timestamp, and an evidence directory:

```bash
RUN_ID=$(date -u +%Y%m%dT%H%M%SZ)
EV=.verification-evidence/$RUN_ID
mkdir -p "$EV"
```

`.verification-evidence/` is gitignored. Every file a run produces goes in
`$EV`, and `$EV/owned.json` records what the run started, so Cleanup stops
that and nothing else.

## Launch

Runtimes: Node `>=22.19`, pnpm `10.26.2` (`package.json`), Docker with
Compose v2.24 or later. Python runs inside the backend image only.

1. **Ownership.** The stack uses fixed host ports, so one stack runs per
   machine. Check who holds the three ports the user path needs:

   ```bash
   for p in 5001 3000 1080; do lsof -nP -iTCP:$p -sTCP:LISTEN -t > /dev/null && echo "$p held" || echo "$p free"; done
   ```

   | Ports                           | Do                                              |
   | ------------------------------- | ----------------------------------------------- |
   | All free                        | Start the stack, steps 2 to 8                   |
   | 5001 and 1080 answer, 3000 free | Use that backend; start the webapp only, step 8 |
   | 5001, 3000 and 1080 answer      | Use that stack; start nothing                   |
   | Any other mix                   | Stop and report which process holds which port  |

   Write what the run starts into `$EV/owned.json` as you go:
   `{"services": [...], "dbVolume": <name or null>, "webappPid": <pid or null>, "vitePid": <pid or null>, "testUsers": [...]}`.
   A run that starts nothing owns no services, volume or PIDs, only its
   `testUsers`.

2. **Dependencies.** `pnpm install` when `node_modules` is missing. Once
   per machine, `pnpm exec playwright install chromium`.

3. **Env files and DB volume.** `pnpm nx run core:setup`. It creates `.env`
   and `packages/backend/.env` from their `.env.shared` files and creates
   the external DB volume `${PROJECT_NAME}-web-backend-db-data`.

4. **Email templates.** `pnpm nx run webapp-emails:build`. The backend
   mounts `packages/webapp-libs/webapp-emails/build/email-renderer/` and
   renders every email with it, so a missing build means no activation
   email.

5. **Images.** `pnpm nx run-many --target=compose-build-image --projects=backend,workers`.
   The first build takes several minutes.

6. **Run override.** Write `$EV/compose.verify.yml` before the first
   `docker compose up`, and export the file set for every later
   `docker compose` call of this run:

   ```bash
   export COMPOSE_FILE="docker-compose.yml:docker-compose.local.yml:$EV/compose.verify.yml"
   ```

   ```yaml
   services:
     db: # one entry per held port, see below
       ports: !reset []
     backend:
       environment:
         EMAIL_USE_TLS: 'false'
     celery_default:
       environment:
         EMAIL_USE_TLS: 'false'
   volumes:
     web_backend_db_data:
       name: verify-<RUN_ID>-db-data
       external: false
   ```

   - **Held ports.** The local compose file also publishes 5432 (db), 6379
     (redis), 12111 and 12112 (stripemock), 4566 (localstack), 5555
     (flower), 3005 (workers) and 1025 (mailcatcher SMTP). Another
     project's containers often hold some of them. Give each service with
     a held port a `ports: !reset []` entry; the services still reach each
     other on the compose network.
   - **Own database.** The shared volume `${PROJECT_NAME}-web-backend-db-data`
     holds whatever migrations other branches applied, and `migrate` stops
     with `InconsistentMigrationHistory` when they diverge. The run's own
     volume starts empty; the backend migrates it on start.
   - **Email.** `packages/backend/.env.shared` sends email to mailcatcher on
     port 1025, but `EMAIL_USE_TLS` defaults to `True`
     (`packages/backend/config/settings.py`) and mailcatcher has no
     STARTTLS, so Celery's `send_email` fails with `SMTPNotSupportedError`.

   Compose recreates a service when its own config changes, not when a
   top-level volume name does. An override added after the db container
   exists needs `docker compose up -d --force-recreate --no-deps db`.

7. **Backend services.**

   ```bash
   docker compose ps --services --status running > "$EV/services-before.txt"
   docker compose up -d backend workers celery_default
   docker compose ps --services --status running > "$EV/services-after.txt"
   ```

   The services in `services-after.txt` and not in `services-before.txt`
   go into `owned.json`. `backend` pulls in db, redis, stripemock,
   localstack, mailcatcher, flower and workers through `depends_on`.
   `dbVolume` in `owned.json` is `verify-<RUN_ID>-db-data`. Wait until
   `curl -s -o /dev/null -w '%{http_code}' localhost:5001/lbcheck`
   prints `200`; poll every 5 s for up to 5 minutes. The backend runs
   `migrate` before it serves (`packages/backend/scripts/runtime/run_local.sh`);
   while it is down, `docker compose logs --tail 40 backend` shows why.

8. **Webapp.** Start Vite in the background with its log in the evidence
   directory. `BROWSER=none` keeps Vite from opening a browser window
   (`packages/webapp/vite.config.mts` sets `open: true`):

   ```bash
   BROWSER=none nohup pnpm nx run webapp:start > "$EV/webapp.log" 2>&1 &
   echo $! > "$EV/webapp.pid"
   ```

   Wait until `curl -fsS -o /dev/null localhost:3000` succeeds (up to 2
   minutes), then record the Vite listener: `lsof -nP -iTCP:3000 -sTCP:LISTEN -t`.
   Both PIDs go into `owned.json`.

`pnpm saas up` is the human's launch command. It runs the webapp in the
foreground and its Ctrl-C handler runs `docker compose down`
(`packages/internal/cli/src/commands/up.ts`), so an agent launches with
the steps above.

Launch is done when Doctor passes.

## Doctor

Read-only. Run it before driving and again after any surprise.

| Check            | Command                                                                                                                                 | Healthy                                                                                                                   |
| ---------------- | --------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| Backend process  | `curl -s -o /dev/null -w '%{http_code}' 'localhost:5001/lbcheck?liveness=1'`                                                            | `200`                                                                                                                     |
| Backend ready    | `curl -s -o /dev/null -w '%{http_code}' localhost:5001/lbcheck`                                                                         | `200`. `503` with liveness `200` means the DB is down or migrations are pending (`packages/backend/common/middleware.py`) |
| GraphQL          | `curl -s localhost:5001/api/graphql/ -H 'Content-Type: application/json' -d '{"query":"{ __typename }"}'`                               | `{"data":{"__typename":"Query"}}`                                                                                         |
| Webapp and proxy | `curl -s -o /dev/null -w '%{http_code}' localhost:3000/en/auth/login` and the GraphQL query above against `localhost:3000/api/graphql/` | `200`, and the same JSON                                                                                                  |
| Mailcatcher      | `curl -s localhost:1080/messages`                                                                                                       | A JSON array                                                                                                              |
| Email worker     | `docker compose ps --services --status running`                                                                                         | Lists `celery_default`. Email goes out through the Celery `send_email` task                                               |

## Drive

Pick the feature file from [features/README.md](features/README.md) that
matches the change, and follow its recipe. The tools:

- **Browser**: Playwright (the `playwright` package, Chromium). Routes take
  the locale prefix, `/en/...` (`packages/webapp/src/app/config/routes.ts`,
  `packages/webapp-libs/webapp-core/src/config/routes.ts`). Select by role
  and label, using the `defaultMessage` strings in the component source.
  For a recipe without a helper, write a short ES-module script under
  `$EV/` and run it with `node`; start from `scripts/drive-auth.mjs` and
  load the logged-in session with
  `browser.newContext({ storageState: '<EV>/auth/storage-state.json' })`.
- **API**: GraphQL at `localhost:5001/api/graphql/` or through the Vite
  proxy at `localhost:3000/api/graphql/`. Auth is the `token` cookie
  (`packages/backend/config/settings.py`). Log in with curl and a cookie jar:

  ```bash
  curl -s -c "$EV/cookies.txt" localhost:5001/api/graphql/ -H 'Content-Type: application/json' \
    -d '{"query":"mutation($input: ObtainTokenMutationInput!){ tokenAuth(input:$input){ access otpAuthToken } }","variables":{"input":{"email":"<email>","password":"<password>"}}}'
  curl -s -b "$EV/cookies.txt" localhost:5001/api/graphql/ -H 'Content-Type: application/json' -d '{"query":"{ currentUser { id email } }"}'
  ```

- **Email**: mailcatcher's JSON API, `GET localhost:1080/messages`,
  `GET /messages/<id>.html` or `.plain`, `DELETE /messages/<id>`.
- **Database**: `docker compose exec -T backend python manage.py shell -c '<python>'`.
  The container runs `python manage.py` directly.
- **Test user**: run `scripts/drive-auth.mjs` (see Helpers) first. It
  signs up a fresh confirmed user and leaves a logged-in storage state for
  every other recipe. Add the user's email to `testUsers` in `owned.json`.

## Evidence

Everything goes under `$EV`:

- a screenshot after each user step;
- every email the path sends, as HTML or plain text;
- every GraphQL response the recipe checks, as JSON;
- the result of each database check;
- `run.md`: the feature, each step, what was seen, pass or fail, and the
  list of evidence files.

Cleanup never touches `.verification-evidence/`.

## Cleanup

Run it after every attempt, failed ones included.

1. Delete the run's test users and their default tenants by exact email,
   and nothing else. GraphQL ids are hashids, so match on the email:

   ```bash
   docker compose exec -T backend python manage.py shell -c "
   from django.contrib.auth import get_user_model
   from apps.multitenancy.models import Tenant
   emails = ['<email>']
   print(Tenant.objects.filter(creator__email__in=emails, type='default').delete())
   print(get_user_model().objects.filter(email__in=emails).delete())"
   ```

2. Delete the run's emails: `curl -s -X DELETE localhost:1080/messages/<id>`
   for each id in every `mailcatcher-message-ids.json`.
3. Stop the webapp if this run started it. The pnpm wrapper outlives a
   plain `kill` while Nx and the GraphQL codegen watcher run under it, so
   take the whole process tree under `webappPid` first, then kill it:

   ```bash
   pids() { echo "$1"; for c in $(pgrep -P "$1"); do pids "$c"; done; }
   kill $(pids <webappPid>)
   ```

   Port 3000 is free afterwards (`lsof -nP -iTCP:3000 -sTCP:LISTEN -t`
   prints nothing).

4. Stop the services in `owned.json`, with the same `COMPOSE_FILE` as
   Launch: `docker compose stop <services>`. When `dbVolume` is set,
   remove the run's database too:
   `docker compose rm -f db && docker volume rm <dbVolume>`. Leave the
   shared `${PROJECT_NAME}-web-backend-db-data` volume alone: every
   checkout of this repository uses it (`docker-compose.local.yml`).
5. List every file named in `run.md` and check each still exists.

Cleanup is done when every owned process, container and volume is gone,
the test users and their emails are gone, and every evidence file is
still on disk.

## Helpers

`scripts/drive-auth.mjs` (executable) drives the auth recipe end to end:

```bash
node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"
```

It signs up `verify-<timestamp>@example.com`, waits up to 90 s for the
activation email in mailcatcher, opens its link in a fresh browser
context, logs in, and asks GraphQL for `currentUser`. It writes screenshots,
`activation-email.html`, `current-user.json`, `storage-state.json`,
`mailcatcher-message-ids.json` and `result.json` to `$EV/auth/`, and prints
one `PASS` or `FAIL` line per step. Flags: `--email`, `--password`.
Environment: `BASE_URL` (default `http://localhost:3000`),
`MAILCATCHER_URL` (default `http://localhost:1080`), `HEADED=1` to watch.
Exit 0 means every step passed, 1 a step failed, 2 missing setup.

## Reset

For a wedged app: Doctor passes but the user path fails.

1. Read `docker compose logs --tail 200 backend celery_default` and the
   webapp log in `$EV/webapp.log`.
2. When this run owns them, restart: `docker compose restart backend celery_default`.
   A backend restart reruns `migrate` (`run_local.sh`). For the webapp, kill
   its PIDs and repeat Launch step 8.
3. When another stack owns them, report what you saw and stop. For
   `lbcheck` `503` with pending migrations on a foreign stack, run
   `docker compose exec backend python manage.py migrate` only with the
   owner's go-ahead.

## Limitations

- One stack per machine: ports 5001, 3000 and 1080 are fixed, and the
  Vite proxy target is hardcoded to `localhost:5001`.
- A run on someone else's stack uses that stack's database, usually the
  shared volume with other branches' migrations and data. Test users are
  unique per run for that reason.
- A fresh local stack sends no email until `EMAIL_USE_TLS` is false for
  mailcatcher; the run override sets it for the run only.
- Stripe flows need test keys. `run_local.sh` skips Stripe setup while
  `STRIPE_LIVE_SECRET_KEY` and `STRIPE_TEST_SECRET_KEY` hold `<CHANGE_ME>`.
- `pnpm saas up` prints the GraphQL URL as `localhost:5001/graphql`
  (`up.ts`); the real path is `/api/graphql/`.
- `docker compose` needs the Compose CLI plugin under `~/.docker/cli-plugins/`.
  With an empty `HOME` the command reports `unknown command`; link Docker
  Desktop's plugin there, or call the standalone `docker-compose`.

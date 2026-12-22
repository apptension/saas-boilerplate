---
name: verify-saas-boilerplate
description: Launch and drive the SaaS Boilerplate app (Django + Celery backend, React webapp, Docker Compose) like a user, and keep evidence. Use to confirm a UI or API change in the running app, at the webapp on localhost:3000, GraphQL on localhost:5001/api/graphql/ or the admin on localhost:5001/admin/.
---

# Verify SaaS Boilerplate

Start the local stack, check it, drive one feature as a user, keep the
evidence and clean up. Every command runs from the repository root. The
feature recipes are in [features/README.md](features/README.md).

A run has an id, a UTC timestamp with a random suffix, and an evidence
directory. `mkdir` fails on an existing directory, so two runs never share
one:

```bash
RUN_ID=$(date -u +%Y%m%dT%H%M%SZ)-$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')
EV=.verification-evidence/$RUN_ID
mkdir -p .verification-evidence && mkdir -m 700 "$EV"
```

`-m 700` keeps the run's directory readable by you only, whatever the
umask: it holds a generated password, an activation link and a logged-in
browser session. `.verification-evidence/` is gitignored. Every file a run produces goes in
`$EV`, and `$EV/owned.json` records what the run started, so Cleanup stops
that and nothing else.

Each agent shell call starts with fresh variables. Launch step 2 writes
`$EV/env.sh`; start every later shell call of the run with
`. .verification-evidence/<RUN_ID>/env.sh`, so every `docker compose`
command targets the run's stack.

## Launch

Runtimes: Node `>=22.19`, pnpm `10.26.2` (`package.json`), Docker with
Compose v2.24.4 or later (the run override uses `!reset` and `!override`).
Python runs inside the backend image only.

1. **Ownership.** The stack uses fixed host ports, so one stack runs per
   machine. Check which of the three ports the user path needs answer:

   ```bash
   for p in 5001 3000 1080; do nc -z localhost $p 2> /dev/null && echo "$p held" || echo "$p free"; done
   ```

   | Ports                         | Do                                                                                                                                |
   | ----------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
   | All free                      | Start the stack, steps 2 to 8                                                                                                     |
   | 5001 and 1080 held, 3000 free | Use that backend: steps 2 and 3, the running-backend Stripe, email and database checks in step 7, then start the webapp in step 8 |
   | 5001, 3000 and 1080 held      | Use that stack: steps 2 and 3, the running-backend Stripe, email and database checks in step 7, start nothing else                |
   | Any other mix                 | Stop and report which process holds which port                                                                                    |

   A held port is reused only when it serves this checkout's code;
   otherwise the run would verify another branch. Check where the
   backend on 5001 and Vite on 3000 run from:

   ```bash
   TOP=$(realpath "$(git rev-parse --show-toplevel)")
   BACKEND_DIR=$(docker ps --filter publish=5001 --format '{{.Label "com.docker.compose.project.working_dir"}}' | head -1)
   {
     echo "5001:$BACKEND_DIR"
     [ -z "$(lsof -nP -iTCP:3000 -sTCP:LISTEN -t)" ] && echo "3000:"
     for pid in $(lsof -nP -iTCP:3000 -sTCP:LISTEN -t | sort -u); do
       echo "3000:$(lsof -a -p "$pid" -d cwd -Fn | sed -n 's/^n//p')"
     done
   } | while IFS= read -r pair; do
     port=${pair%%:*} d=${pair#*:}
     nc -z localhost "$port" 2> /dev/null || continue
     if [ -z "$d" ]; then echo "unknown owner: $port"; continue; fi
     owner_top=$(git -C "$d" rev-parse --show-toplevel 2> /dev/null)
     if [ -n "$owner_top" ] && [ "$(realpath "$owner_top")" = "$TOP" ]; then echo "this checkout: $port $d"; else echo "other checkout: $port $d"; fi
   done
   BACKEND_PROJECT=$(docker ps --filter publish=5001 --format '{{.Label "com.docker.compose.project"}}' | head -1)
   MAIL_PROJECT=$(docker ps --filter publish=1080 --format '{{.Label "com.docker.compose.project"}}' | head -1)
   if nc -z localhost 1080 2> /dev/null && [ "$MAIL_PROJECT" != "$BACKEND_PROJECT" ]; then
     echo "other mailcatcher: ${MAIL_PROJECT:-unknown}"
   fi
   ```

   Any `other checkout`, `unknown owner` or `other mailcatcher` line stops
   the run: report which process holds the port. Mailcatcher on 1080 must
   belong to the same compose project as the backend, or Doctor and
   Cleanup would act on someone else's mail. A held 5001 without a compose label is
   not a stack from this repository. `realpath` matters on macOS, where `/tmp` is `/private/tmp`.
   Every listener on 3000 is checked, not only the first: on macOS a
   second server can bind `[::1]:3000` next to a `*:3000` one, and
   Chromium may reach either.
   The backend's compose project, for step 2, is
   `docker ps --filter publish=5001 --format '{{.Label "com.docker.compose.project"}}'`.

   Write what the run starts into `$EV/owned.json` as you go:
   `{"project": <compose project or null>, "webappPid": <pid or null>, "mailFloor": <number>, "testUsers": [...]}`.
   A run on someone else's stack owns no project or PIDs, only its
   `testUsers`.

2. **Run environment.** Write `$EV/env.sh` now, before any
   `docker compose` command.

   On someone else's stack, point Compose at that stack's project and
   the Compose files it was started with. The root `.env` names
   `docker-compose.yml:docker-compose.local.yml`, but a stack can run
   from another set, such as `docker-compose.ci.yml`:

   ```bash
   FILES=$(docker ps --filter publish=5001 --format '{{.Label "com.docker.compose.project.config_files"}}' | head -1 | tr ',' ':')
   printf "export RUN_ID=%s EV=%s COMPOSE_PROJECT_NAME=%s COMPOSE_PATH_SEPARATOR=: COMPOSE_FILE='%s'\n" "$RUN_ID" "$EV" "<project from step 1>" "$FILES" > "$EV/env.sh"
   ```

   When this run starts the stack, give it a compose project of its own
   and a run override on every Compose call:

   ```bash
   PROJECT=verify-$(echo "$RUN_ID" | tr 'A-Z' 'a-z')
   printf 'export RUN_ID=%s EV=%s COMPOSE_PROJECT_NAME=%s COMPOSE_PATH_SEPARATOR=: COMPOSE_FILE=docker-compose.yml:docker-compose.local.yml:%s/compose.verify.yml\n' "$RUN_ID" "$EV" "$PROJECT" "$EV" > "$EV/env.sh"
   ```

   The project defaults to the checkout's directory name, which is the
   project of the developer's own stack in that checkout; the run's own
   name keeps its containers, network, volumes and images apart from it.
   Compose project names are lowercase. `project` in `owned.json` is
   `$PROJECT`. Both forms pin `COMPOSE_PATH_SEPARATOR` to `:`, the
   separator the `COMPOSE_FILE` lists use, over any value in the shell or
   `.env`.

   Then write `$EV/compose.verify.yml`:

   ```yaml
   x-verify-env: &verify-env
     EMAIL_BACKEND: django.core.mail.backends.smtp.EmailBackend
     EMAIL_HOST: mailcatcher
     EMAIL_PORT: '1025'
     EMAIL_HOST_USER: ''
     EMAIL_HOST_PASSWORD: ''
     EMAIL_USE_TLS: 'false'
     EMAIL_USE_SSL: 'false'
     DATABASE_URL: ''
     DB_PROXY_ENDPOINT: ''
     DB_CONNECTION: '{"dbname":"backend","username":"backend","password":"backend","host":"db","port":5432}'
     REDIS_CONNECTION: redis://redis:6379
   services:
     backend:
       environment: *verify-env
     celery_default:
       environment: *verify-env
     flower:
       environment: *verify-env
     workers:
       environment:
         DB_PROXY_ENDPOINT: ''
         DB_CONNECTION: '{"engine":"postgresql","dbname":"backend","username":"backend","password":"backend","host":"db","port":5432}'
     localstack:
       volumes: !override
         - '/tmp/verify-<RUN_ID>-localstack:/tmp/localstack'
         - '/var/run/docker.sock:/var/run/docker.sock'
   volumes:
     web_backend_db_data:
       name: verify-<RUN_ID>-db-data
       external: false
   ```

   - **Own database.** The shared volume `${PROJECT_NAME}-web-backend-db-data`
     holds whatever migrations other branches applied, and `migrate` stops
     with `InconsistentMigrationHistory` when they diverge. The run's own
     volume starts empty; the backend migrates it on start. The override
     also pins the connection settings to the run's own `db` and `redis`:
     a `DATABASE_URL`, `DB_PROXY_ENDPOINT` or `REDIS_CONNECTION` in the
     developer's `packages/backend/.env` would otherwise send migrations
     and test data to whatever database it names. `flower` reads the same
     file, and `workers` reads `packages/workers/.env`, whose default
     `DB_CONNECTION` is the host's port 5432, so both are pinned too. An empty `DATABASE_URL`
     makes Django fall back to `DB_CONNECTION`
     (`packages/backend/config/settings.py`).
   - **Email.** `packages/backend/.env.shared` sends email to mailcatcher on
     port 1025, but `EMAIL_USE_TLS` defaults to `True`
     (`packages/backend/config/settings.py`) and mailcatcher has no
     STARTTLS, so Celery's `send_email` fails with `SMTPNotSupportedError`.
     The override pins every email setting to mailcatcher, not just TLS:
     the developer's `packages/backend/.env` may point at SES, SendGrid or
     a real SMTP server, and the run must never send through it. The
     `environment` values win over `env_file`.
   - **Own LocalStack directory.** `docker-compose.local.yml` bind-mounts
     the host's `/tmp/localstack`, and a compose project name does not
     isolate bind mounts, so every LocalStack from this repository would
     share it. The run's LocalStack gets `/tmp/verify-<RUN_ID>-localstack`
     instead; Cleanup removes it.
   - **Held ports.** The local compose file also publishes 5432 (db), 6379
     (redis), 12111 and 12112 (stripemock), 4566 (localstack), 5555
     (flower), 3005 (workers) and 1025 (mailcatcher SMTP). Another
     project's containers often hold some of them:

     ```bash
     for p in 5432 6379 12111 12112 4566 5555 3005 1025; do nc -z localhost $p 2> /dev/null && echo "$p held"; done
     ```

     Give each service with a held port a `ports: !reset []` entry under
     `services:`; the services still reach each other on the compose
     network. For mailcatcher, keep the UI port with
     `ports: !override ['1080:1080']`.
     Resetting 4566 keeps LocalStack reachable from the containers, but
     the browser loads S3 files from `localhost:4566`
     (`AWS_S3_CUSTOM_DOMAIN` in `docker-compose.local.yml`), so uploaded
     files such as avatars and documents do not load in the browser. Auth
     is unaffected.

   A missing `compose.verify.yml` makes every `docker compose` call fail,
   which is safer than one that silently uses the shared database.

3. **Dependencies.** `pnpm install --frozen-lockfile` at the repository
   root, every run: it is quick when nothing changed, and it installs
   `playwright` in a checkout that predates it. Once per machine,
   `pnpm exec playwright install chromium`.

4. **Env file and shared DB volume.** `pnpm nx run core:setup` creates the
   root `.env` from `.env.shared` and the external volume
   `${PROJECT_NAME}-web-backend-db-data`. `packages/backend/.env` comes
   from `backend:setup`, which step 6 runs.

5. **Email templates.** `pnpm nx run webapp-emails:build`. The backend
   mounts `packages/webapp-libs/webapp-emails/build/email-renderer/` and
   renders every email with it, so a missing build means no activation
   email.

6. **Images.** `pnpm nx run-many --target=compose-build-image --projects=backend,workers --skip-nx-cache`.
   The images take the run's project name (`<project>-backend`,
   `<project>-workers`). Nx caches this target without the project name
   in its inputs (`nx.json`), so `--skip-nx-cache` makes it build the
   run's images. The first build on a machine takes several minutes;
   later runs reuse Docker's layer cache.

7. **Backend services.** First check the Stripe settings the backend
   will start with, as Compose resolves them for the container, so
   `export`-prefixed lines and overrides count. The check prints no key,
   only what kind each key is:

   ```bash
   docker compose config --format json backend | node --input-type=module -e "
   let s = '';
   for await (const c of process.stdin) s += c;
   const env = JSON.parse(s).services.backend.environment ?? {};
   // Same rule as django-environ's env.bool: a whole number is on unless it is 0.
   const mode = String(env.STRIPE_LIVE_MODE ?? '').trim();
   const live = /^[+-]?\d+(_\d+)*$/.test(mode) ? Number(mode.replace(/_/g, '')) !== 0 : ['true', 'on', 'ok', 'y', 'yes', '1'].includes(mode.toLowerCase());
   const key = env.STRIPE_LIVE_SECRET_KEY;
   console.log('live mode: ' + (live ? 'on' : 'off'));
   console.log('live key: ' + (key === undefined || key.includes('<CHANGE_ME>') ? 'placeholder' : 'set'));
   const test = env.STRIPE_TEST_SECRET_KEY;
   console.log('test key: ' + (test === undefined || test.includes('<CHANGE_ME>') ? 'placeholder' : /^(sk|rk)_test_/.test(test) ? 'test' : 'not a test key'));"
   ```

   Go on only on `live mode: off`, `live key: placeholder`, and
   `test key: placeholder` or `test key: test`. Otherwise stop and
   report: with any real Stripe key, the backend runs
   `djstripe_sync_models`, `init_subscriptions` and `init_customers_plans`
   on startup (`run_local.sh`), with the live key when live mode is on
   and with the test key otherwise, so a live key in
   `STRIPE_TEST_SECRET_KEY` also reaches the live account. An empty live
   key counts as set, because `run_local.sh` then runs those commands too.

   On a backend the run reuses, start nothing here, but check the
   settings that backend already loaded: each sign-up creates a tenant,
   and the tenant signal (`apps/finances/signals.py`) creates a Stripe
   customer with them. Same output, same rule:

   ```bash
   docker compose exec -T backend python manage.py shell -c "
   import re
   from django.conf import settings as s
   test = s.STRIPE_TEST_SECRET_KEY
   print('live mode:', 'on' if s.STRIPE_LIVE_MODE else 'off')
   print('live key:', 'placeholder' if '<CHANGE_ME>' in s.STRIPE_LIVE_SECRET_KEY else 'set')
   print('test key:', 'placeholder' if '<CHANGE_ME>' in test else 'test' if re.match(r'(sk|rk)_test_', test) else 'not a test key')"
   ```

   Anything else stops the run before any sign-up. A reused stack also
   keeps its own email settings, which the run override never touches,
   so check where its `backend` and `celery_default` send mail:

   ```bash
   for svc in backend celery_default; do
     docker compose exec -T "$svc" python manage.py shell -c "
   from django.conf import settings as s
   smtp = s.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend'
   local = smtp and s.EMAIL_HOST == 'mailcatcher' and s.EMAIL_PORT == 1025
   tls = s.EMAIL_USE_TLS or s.EMAIL_USE_SSL
   print('$svc email:', ('mailcatcher with TLS' if tls else 'mailcatcher') if local else 'other')"
   done
   ```

   Go on only when both print `mailcatcher`. `other` means a sign-up
   would send mail through SES, SendGrid or a real SMTP server.
   `mailcatcher with TLS` means no mail arrives at all: mailcatcher has
   no STARTTLS, and Django's `EMAIL_USE_TLS` defaults to `True`, so the
   helper would time out waiting for the activation email. Either one
   stops the run; report it, because the stack's settings belong to its
   owner.

   The run also creates and deletes test users in whatever database the
   reused backend loaded, and a `DATABASE_URL` in its `.env` can name a
   remote one. Check the host Django connects to:

   ```bash
   docker compose exec -T backend python manage.py shell -c "
   from django.conf import settings as s
   host = s.DATABASES['default'].get('HOST') or ''
   print('database:', 'local' if host in ('db', 'localhost', '127.0.0.1', '172.17.0.1', 'host.docker.internal') else 'other')"
   ```

   Go on only on `database: local`; `other` stops the run, and you
   report it. The check reads the host name only: an SSH tunnel or proxy
   that exposes a remote database on `localhost` still prints `local`. The rest of this step is for a stack the run starts:

   ```bash
   docker compose up -d backend workers celery_default
   docker compose ps --services --status running > "$EV/services.txt"
   ```

   If `up` exits non-zero, stop: run Cleanup and report its output.
   `backend` pulls in db, redis, stripemock, localstack, mailcatcher,
   flower and workers through `depends_on`; every one of them belongs to
   the run's project. Another checkout can take port 5001 between step 1
   and `up`; then `up` fails while `/lbcheck` still answers, from the
   other backend. So before polling, check that 5001 is this run's:

   ```bash
   [ "$(docker ps --filter publish=5001 --format '{{.Label "com.docker.compose.project"}}')" = "$COMPOSE_PROJECT_NAME" ] && echo 'backend: this run on 5001' || echo 'backend: 5001 is not this run'
   ```

   Anything but `backend: this run on 5001` stops the run. Then wait
   until `curl -s -o /dev/null -w '%{http_code}' localhost:5001/lbcheck`
   prints `200`; poll every 5 s for up to 5 minutes. The backend runs
   `migrate` before it serves (`packages/backend/scripts/runtime/run_local.sh`);
   while it is down, `docker compose logs --tail 40 backend` shows why.

8. **Webapp.** Start Vite in the background with its log in the evidence
   directory. `BROWSER=none` keeps Vite from opening a browser window
   (`packages/webapp/vite.config.mts` sets `open: true`):

   ```bash
   BROWSER=none nohup pnpm nx run webapp:start > "$EV/webapp.log" 2>&1 &
   echo $! > "$EV/webapp.pid"
   ps -o lstart= -p "$(cat "$EV/webapp.pid")" > "$EV/webapp.started"
   ```

   The PID goes into `owned.json` as `webappPid`. `webapp.started` holds
   its start time, so Cleanup can tell it from a later process that got
   the same PID. Then wait until every
   listener on port 3000 belongs to that process tree and the port
   answers (up to 2 minutes). A bare `curl` is not enough: a process that
   took 3000 after the ownership check still answers it, and on macOS
   Vite then binds `[::1]:3000` next to it without an error:

   ```bash
   vite=''
   end=$((SECONDS + 120))
   while [ "$vite" != ours ] && [ $SECONDS -lt $end ]; do
     vite=''
     for l in $(lsof -nP -iTCP:3000 -sTCP:LISTEN -t | sort -u); do
       [ -z "$vite" ] && vite=ours
       p=$l
       while [ -n "$p" ] && [ "$p" -gt 1 ] && [ "$p" != "$(cat "$EV/webapp.pid")" ]; do
         p=$(ps -o ppid= -p "$p" | tr -d ' ')
       done
       if [ "$p" = "$(cat "$EV/webapp.pid")" ]; then
         [ -s "$EV/vite.pid" ] || { echo "$l" > "$EV/vite.pid"; ps -o lstart= -p "$l" > "$EV/vite.started"; }
       else
         vite=other
       fi
     done
     [ "$vite" = ours ] || sleep 2
   done
   if [ "$vite" = ours ] && curl -fsS -o /dev/null localhost:3000; then
     echo 'webapp: this run on 3000'
   else
     echo "webapp: port 3000 is not only this run's Vite"
     lsof -nP -iTCP:3000 -sTCP:LISTEN
   fi
   ```

   The loop also records Vite's own PID and start time in `vite.pid`
   and `vite.started` the first time it sees a listener that descends
   from `webappPid`. If the pnpm wrapper exits early, Vite is reparented
   and the tree under `webappPid` no longer reaches it; Cleanup then
   stops it through these files, also when the loop ends in a stop.
   Only a descendant of `webappPid` is recorded, so a process that took
   3000 on its own is never stopped by Cleanup.

   Anything but `webapp: this run on 3000`: stop the webapp (Cleanup
   step 3), report the listeners and stop the run.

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

Save the output in `$EV/doctor.txt`.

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
- **Mail floor**: before the first recipe, record the highest mailcatcher
  message id as `mailFloor` in `owned.json` (`0` for an empty inbox).
  Cleanup deletes only mail above it, so a reused stack keeps earlier
  runs' messages, even to the same address:

  ```bash
  curl -s localhost:1080/messages | node -e "let s='';process.stdin.on('data',(d)=>(s+=d)).on('end',()=>console.log(JSON.parse(s).reduce((max,m)=>Math.max(max,m.id),0)))"
  ```

- **Test user**: run `scripts/drive-auth.mjs` (see Helpers) first. It
  signs up a fresh confirmed user and leaves a logged-in storage state for
  every other recipe. Add an account to `testUsers` in `owned.json` only
  when its `result.json` has `"created": true`, from every attempt;
  Cleanup deletes by email, so an existing account passed with `--email`
  must never land there. The one exception is an `--email` that contains
  this run's `RUN_ID`: no account with it can predate the run, so add it
  after every attempt, whatever `created` says. A sign-up the server
  saved and then failed is still cleaned up.

## Evidence

Everything goes under `$EV`:

- a screenshot after each user step;
- every email the path sends, as HTML or plain text;
- every GraphQL response the recipe checks, as JSON;
- the result of each database check;
- `run.md`: the feature, each attempt and step, what was seen, pass or
  fail, each Cleanup command with its output, and the list of evidence
  files.

Cleanup never touches `.verification-evidence/`.

## Cleanup

Run it once the run ends, failed runs included. Start the shell call with
`. .verification-evidence/<RUN_ID>/env.sh`.

1. Delete the run's test users by exact email, and with them every tenant
   they created: their default tenants explicitly, and organizations such
   as the tenants recipe's through `Tenant.creator`'s `on_delete=CASCADE`
   (`packages/backend/apps/multitenancy/models.py`). Only an account in
   `testUsers` can be a creator here, so nothing else is deleted. The
   command prints every such tenant before deleting; put that line in
   `run.md`. GraphQL ids are hashids, so match on the email as
   Django stores it: `normalize_email` lowercases the domain and keeps the
   local part's case, so `Alice@example.com` and `alice@example.com` are
   two users, and a case-blind match could delete both:

   The addresses go to Django as JSON on stdin, never into the Python
   source, so a quote in an address cannot break the command:

   ```bash
   node -e 'process.stdout.write(JSON.stringify(JSON.parse(require("fs").readFileSync(process.argv[1], "utf8")).testUsers))' "$EV/owned.json" |
     docker compose exec -T backend python manage.py shell -c "
   import json, sys
   from django.contrib.auth import get_user_model
   from apps.multitenancy.models import Tenant
   emails = json.load(sys.stdin)
   User = get_user_model()
   owned = User.objects.filter(email__in=[User.objects.normalize_email(e.strip()) for e in emails])
   print('tenants:', list(Tenant.objects.filter(creator__in=owned).values_list('id', 'type', 'name')))
   print(Tenant.objects.filter(creator__in=owned, type='default').delete())
   print(owned.delete())"
   ```

2. Delete every email this run sent to a test user, that is, above
   `mailFloor`. If `mailFloor` is missing, `null` or anything but a
   nonnegative integer, the command deletes nothing and exits 1: record
   the floor first (Helpers). Addresses are compared as Django stores them, domain
   lowercased and local part as is, so mail to `Alice@example.com` is
   never taken for mail to `alice@example.com`. Celery may still be
   sending mail from a run that failed midway, so the pass runs 6 times,
   10 s apart (about 50 s), whatever the early passes find. Each request
   times out after 10 s, so a stalled mailcatcher cannot hold up the
   rest of Cleanup. A pass whose request fails is logged and the next
   pass tries again; a message
   whose `DELETE` failed still matches, so the next pass retries it:

   ```bash
   node --input-type=module -e "
   import { readFileSync } from 'node:fs';
   const { testUsers, mailFloor } = JSON.parse(readFileSync('$EV/owned.json', 'utf8'));
   if (!Number.isInteger(mailFloor) || mailFloor < 0) { console.log('mailFloor is ' + JSON.stringify(mailFloor) + ', not a nonnegative integer: no mail deleted'); process.exit(1); }
   const norm = (e) => { const at = e.lastIndexOf('@'); return at < 0 ? e : e.slice(0, at) + e.slice(at).toLowerCase(); };
   const users = testUsers.map((u) => norm(u.trim()));
   let lastPassFailed = false;
   for (let pass = 1; pass <= 6; pass++) {
     lastPassFailed = false;
     try {
       const res = await fetch('http://localhost:1080/messages', { signal: AbortSignal.timeout(10000) });
       if (!res.ok) throw new Error('GET /messages ' + res.status);
       const mine = (await res.json()).filter((m) => m.id > mailFloor && m.recipients.some((r) => users.includes(norm(r.replace(/[<>\s]/g, '')))));
       for (const m of mine) {
         const status = (await fetch('http://localhost:1080/messages/' + m.id, { method: 'DELETE', signal: AbortSignal.timeout(10000) })).status;
         console.log('pass', pass, 'DELETE', m.id, status);
         if (status >= 300) lastPassFailed = true;
       }
     } catch (e) {
       console.log('pass', pass, 'error', e.message);
       lastPassFailed = true;
     }
     if (pass < 6) await new Promise((r) => setTimeout(r, 10000));
   }
   if (lastPassFailed) { console.log('mail cleanup incomplete'); process.exitCode = 1; }"
   ```

   Exit 1 means the last pass failed and test mail may remain: report
   it in `run.md`. Mail that Celery delivers after the last pass also
   stays; `run.md` notes it when the last pass still deleted something.
   If mailcatcher restarts during the run, its ids start again at 1, so
   this run's later mail can sit at or below `mailFloor` and stay.
   Mailcatcher keeps mail in memory only, so that mail goes with its next
   restart; note the restart in `run.md`.

3. Stop the webapp if this run started it. The pnpm wrapper outlives a
   plain `kill` while Nx and the GraphQL codegen watcher run under it, so
   take the whole process tree under `webappPid` first, then kill it. Do
   the same for Vite's own PID, which still reaches Vite when the wrapper
   died early and Vite was reparented. Each start time must still match
   its `.started` file; otherwise that PID is gone or now belongs to
   another process, and it is left alone:

   ```bash
   pids() { echo "$1"; for c in $(pgrep -P "$1"); do pids "$c"; done; }
   for name in webapp vite; do
     pid=$(cat "$EV/$name.pid" 2> /dev/null)
     if [ -n "$pid" ] && [ "$(ps -o lstart= -p "$pid")" = "$(cat "$EV/$name.started")" ]; then
       kill $(pids "$pid")
     else
       echo "$name: PID ${pid:-none} is gone or not this run's process; nothing killed"
     fi
   done
   ```

   `nc -z localhost 3000` fails afterwards. If it still answers, report
   what holds the port.

4. When `project` in `owned.json` is set, remove the run's project and
   its two images; otherwise skip this step:

   ```bash
   docker compose down -v --remove-orphans
   docker image rm "$COMPOSE_PROJECT_NAME-backend" "$COMPOSE_PROJECT_NAME-workers"
   rm -rf "/tmp/verify-$RUN_ID-localstack"
   ```

   `env.sh` sets `COMPOSE_PROJECT_NAME` to the run's own project, so
   `down -v` removes only that project's containers, network and volumes,
   including the run's DB volume. Compose never removes an external
   volume, so the shared `${PROJECT_NAME}-web-backend-db-data` stays, and
   every checkout of this repository keeps its data. Stopped containers
   are not enough: several services have `restart: always` and come back
   when Docker restarts. Removing the image tags keeps the build cache.

5. List every file named in `run.md` and check each still exists.

Cleanup is done when every owned process, container and volume is gone,
the test users and their emails are gone, and every evidence file is
still on disk.

## Helpers

`scripts/drive-auth.mjs` (executable) drives the auth recipe end to end:

```bash
node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence "$EV"
```

It signs up `verify-<timestamp>-<random>@example.com` with the password
`Verify-<timestamp>-<random>!`, waits up to 90 s for the activation email in
mailcatcher, opens its link in a fresh browser context, logs in, and asks
GraphQL for `currentUser`, which must have a `default` tenant. It writes screenshots, `activation-email.html`,
`current-user.json`, `storage-state.json`, `mailcatcher-message-ids.json`
and `result.json` (with the email; `created`, true when the server
accepted this run's sign-up; and the password, only when `created`) to
`$EV/auth/`, and prints
one `PASS` or `FAIL` line per step. Flags: `--email` (its domain is lowercased first, as Django stores it; login matches the stored email exactly), `--password`.
Environment: `BASE_URL` (default `http://localhost:3000`),
`MAILCATCHER_URL` (default `http://localhost:1080`), `HEADED=1` to watch.
Exit 0 means every step passed, 1 a step failed, 2 bad usage or missing
setup. The helper always writes a fresh `$EV/auth/`: an existing one
from an earlier attempt moves to the first free `$EV/auth-attempt<n>/`
first, so a failed retry never leaves the earlier session at
`$EV/auth/storage-state.json`.

## Reset

For a wedged app: Doctor passes but the user path fails.

1. Read `docker compose logs --tail 200 backend celery_default` and the
   webapp log in `$EV/webapp.log`.
2. When this run owns them, restart: `docker compose restart backend celery_default`.
   A backend restart reruns `migrate` (`run_local.sh`). For the webapp,
   stop it as Cleanup step 3 does and repeat Launch step 8.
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
  With a test key set, every run writes to that Stripe test account, as
  the developer's own launch does: the backend's startup seeds products
  and prices, and each new tenant, a test user's personal one included,
  gets a Stripe customer (`apps/finances/signals.py`). Cleanup removes
  none of that.
- `pnpm saas up` prints the GraphQL URL as `localhost:5001/graphql`
  (`up.ts`); the real path is `/api/graphql/`.
- `docker compose` needs the Compose CLI plugin under `~/.docker/cli-plugins/`.
  With an empty `HOME` the command reports `unknown command`; link Docker
  Desktop's plugin there, or call the standalone `docker-compose`.

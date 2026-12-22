# Feature map

One file per user-facing feature: its source paths, how a user reaches it,
a driving recipe with this skill's tools, what success looks like, and the
evidence to keep. A file's status says whether a run has proven its recipe.

| Feature                              | File                                 | Status                           |
| ------------------------------------ | ------------------------------------ | -------------------------------- |
| Auth: sign up, confirm email, log in | [auth.md](auth.md)                   | proven                           |
| Tenants, members and roles           | [tenants.md](tenants.md)             | untested                         |
| Subscriptions and finances           | [subscriptions.md](subscriptions.md) | untested, needs Stripe test keys |
| CRUD demo                            | [crud-demo.md](crud-demo.md)         | untested                         |
| Notifications                        | [notifications.md](notifications.md) | untested                         |

## Coverage to add

These areas have no feature file yet. Routes are in
`packages/webapp/src/app/config/routes.ts` and the route tree in
`packages/webapp/src/app/app.component.tsx`.

| Area               | Frontend                                    | Backend                                                                  |
| ------------------ | ------------------------------------------- | ------------------------------------------------------------------------ |
| Documents          | `packages/webapp-libs/webapp-documents`     | `packages/backend/apps/demo`                                             |
| Contentful         | `packages/webapp-libs/webapp-contentful`    | `packages/backend/apps/content`                                          |
| SaaS ideas (GenAI) | `packages/webapp-libs/webapp-generative-ai` | `packages/backend/apps/integrations/openai`                              |
| AI assistant       | `packages/webapp-libs/webapp-ai-assistant`  | `packages/backend/apps/integrations/ai_assistant`, `packages/mcp-server` |
| SSO and passkeys   | `packages/webapp-libs/webapp-sso`           | `packages/backend/apps/sso`                                              |
| Backup             | `packages/webapp-libs/webapp-backup`        | `packages/backend/apps/backup`                                           |

A new feature file opens with `# <Feature>`, names its source paths in
backticks relative to the repository root, and gets a row in the first
table.

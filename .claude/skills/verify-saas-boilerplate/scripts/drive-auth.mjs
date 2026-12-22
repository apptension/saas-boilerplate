#!/usr/bin/env node
// Drives the auth recipe in a real browser: sign up, confirm the email through
// the link caught by mailcatcher, log in, then ask GraphQL who is logged in.
// Every step leaves a screenshot or a response file in the evidence directory.
//
// Usage (from the repository root):
//   node .claude/skills/verify-saas-boilerplate/scripts/drive-auth.mjs --evidence <dir> [--email <email>] [--password <pw>]
// Environment: BASE_URL (default http://localhost:3000), MAILCATCHER_URL (default http://localhost:1080),
//   HEADED=1 to watch the browser.
// Exit codes: 0 every step passed, 1 a step failed, 2 bad usage or missing setup.
import { randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, renameSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { parseArgs } from 'node:util';

const USAGE =
  'usage: drive-auth.mjs --evidence <dir> [--email <email>] [--password <pw>]';
let args;
try {
  ({ values: args } = parseArgs({
    options: {
      evidence: { type: 'string' },
      email: { type: 'string' },
      password: { type: 'string' },
    },
  }));
} catch (error) {
  console.error(`${error.message}\n${USAGE}`);
  process.exit(2);
}

if (!args.evidence) {
  console.error(USAGE);
  process.exit(2);
}

const BASE_URL = (process.env.BASE_URL ?? 'http://localhost:3000').replace(
  /\/$/,
  '',
);
const MAILCATCHER_URL = (
  process.env.MAILCATCHER_URL ?? 'http://localhost:1080'
).replace(/\/$/, '');
const EMAIL_TIMEOUT_MS = 90_000;

// A random suffix keeps two runs started in the same second on different accounts.
const tag = `${new Date()
  .toISOString()
  .replace(/[-:.]/g, '')
  .slice(0, 15)
  .toLowerCase()}-${randomBytes(3).toString('hex')}`;
// Normalise like Django's normalize_email (domain lowercased): sign-up stores
// that form, and this app's login matches the stored email exactly.
const normalizeEmail = (address) => {
  const at = address.lastIndexOf('@');
  return at < 0
    ? address
    : address.slice(0, at) + address.slice(at).toLowerCase();
};
// Sign-up trims the address, so the helper polls for the trimmed form too.
const email = normalizeEmail(
  (args.email ?? `verify-${tag}@example.com`).trim(),
);
const password = args.password ?? `Verify-${tag}!`;
// Mailcatcher lists recipients as `<address>`. The local part keeps its case,
// as Django keeps it, so `Alice@` and `alice@` stay different accounts.
const sameAddress = (recipient, address) =>
  normalizeEmail(recipient.replace(/[<>\s]/g, '')) === address;

const evidenceDir = join(args.evidence, 'auth');
// A retry must not leave an earlier attempt's storage-state.json at the path
// the recipes load, so an existing auth/ moves to the first free
// auth-attempt<n>/ and keeps its evidence.
if (existsSync(evidenceDir)) {
  let n = 1;
  while (existsSync(`${evidenceDir}-attempt${n}`)) n += 1;
  renameSync(evidenceDir, `${evidenceDir}-attempt${n}`);
  console.log(`moved the earlier auth/ to auth-attempt${n}/`);
}
// Owner-only: the directory holds a password and a logged-in browser session.
mkdirSync(evidenceDir, { recursive: true, mode: 0o700 });
const steps = [];
const save = (name, content) => {
  const path = join(evidenceDir, name);
  writeFileSync(
    path,
    typeof content === 'string' ? content : JSON.stringify(content, null, 2),
  );
  return path;
};

let chromium;
try {
  ({ chromium } = await import('playwright'));
} catch {
  console.error(
    'The `playwright` package is missing. Run `pnpm install` at the repository root.',
  );
  process.exit(2);
}

let browser;
try {
  browser = await chromium.launch({
    headless: process.env.HEADED !== '1',
    args: ['--use-mock-keychain', '--password-store=basic'],
  });
} catch (error) {
  console.error(String(error.message ?? error).split('\n')[0]);
  console.error(
    'Install the browser once with: pnpm exec playwright install chromium',
  );
  process.exit(2);
}

// Routes load lazily, so a screenshot right after a navigation catches a blank page.
// Wait for the network to settle and for visible text before taking it.
const shot = async (page, name) => {
  await page
    .waitForLoadState('networkidle', { timeout: 15_000 })
    .catch(() => undefined);
  await page
    .waitForFunction(() => document.body.innerText.trim().length > 0, null, {
      timeout: 15_000,
    })
    .catch(() => undefined);
  const path = join(
    evidenceDir,
    `${String(steps.length + 1).padStart(2, '0')}-${name}.png`,
  );
  await page.screenshot({ path, fullPage: true });
  return path;
};

const step = async (name, page, fn) => {
  try {
    const detail = await fn();
    steps.push({
      step: name,
      ok: true,
      url: page?.url(),
      screenshot: page ? await shot(page, name) : undefined,
      ...detail,
    });
  } catch (error) {
    const failure = {
      step: name,
      ok: false,
      url: page?.url(),
      error: String(error.message ?? error),
    };
    if (page)
      failure.screenshot = await shot(page, `${name}-failed`).catch(
        () => undefined,
      );
    steps.push(failure);
    throw error;
  }
};

// Ids of messages already in mailcatcher before sign-up, so a stale email to
// the same address is never taken for the new activation email.
// An unreadable inbox is not an empty one: retry, then stop before sign-up.
const existingMessageIds = async () => {
  const deadline = Date.now() + 15_000;
  let lastError;
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${MAILCATCHER_URL}/messages`, {
        signal: AbortSignal.timeout(Math.max(deadline - Date.now(), 1)),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = await response.json();
      if (!Array.isArray(body)) throw new Error('/messages is not a list');
      return new Set(body.map((m) => m.id));
    } catch (error) {
      lastError = String(error.message ?? error);
      await new Promise((resolve) => setTimeout(resolve, 2_000));
    }
  }
  throw new Error(
    `Mailcatcher at ${MAILCATCHER_URL} is unreadable before sign-up: ${lastError}`,
  );
};

const findActivationEmail = async (seenIds) => {
  const deadline = Date.now() + EMAIL_TIMEOUT_MS;
  let messages = [];
  let lastError = null;
  while (Date.now() < deadline) {
    try {
      // The deadline also bounds a stalled request.
      const response = await fetch(`${MAILCATCHER_URL}/messages`, {
        signal: AbortSignal.timeout(Math.max(deadline - Date.now(), 1)),
      });
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const body = await response.json();
      // Only a list replaces the last usable snapshot.
      if (!Array.isArray(body)) throw new Error('/messages is not a list');
      messages = body;
      lastError = null;
      // packages/webapp-libs/webapp-emails/src/templates/accountActivation/accountActivation.component.tsx
      const match = messages.find(
        (m) =>
          !seenIds.has(m.id) &&
          m.recipients.some((r) => sameAddress(r, email)) &&
          m.subject.includes('Verify your email'),
      );
      if (match) return match;
    } catch (error) {
      // A transient mailcatcher failure is retried until the deadline.
      lastError = String(error.message ?? error);
    }
    await new Promise((resolve) => setTimeout(resolve, 2_000));
  }
  // A shared mailcatcher holds other users' mail; keep only this account's.
  save('mailcatcher-messages.json', {
    total: messages.length,
    toTestAccount: messages.filter((m) =>
      m.recipients.some((r) => sameAddress(r, email)),
    ),
  });
  throw new Error(
    lastError
      ? `Mailcatcher at ${MAILCATCHER_URL} kept failing for ${EMAIL_TIMEOUT_MS / 1000}s: ${lastError}`
      : `No email to ${email} in mailcatcher after ${EMAIL_TIMEOUT_MS / 1000}s; is celery_default running?`,
  );
};

let exitCode = 0;
let created = false;
let signupSent = false;
try {
  const seenIds = await existingMessageIds();
  const signupContext = await browser.newContext();
  const signupPage = await signupContext.newPage();
  // The server's answer to the sign-up mutation decides whether this run
  // created the account, even if a later browser step fails.
  // packages/webapp/src/shared/components/auth/signupForm/signUpForm.graphql.ts
  signupPage.on('request', (request) => {
    if (
      request.method() === 'POST' &&
      request.url().includes('/api/graphql') &&
      (request.postData() ?? '').includes('authSignupMutation')
    )
      signupSent = true;
  });
  signupPage.on('response', async (response) => {
    const request = response.request();
    if (
      request.method() !== 'POST' ||
      !response.url().includes('/api/graphql') ||
      !(request.postData() ?? '').includes('authSignupMutation')
    )
      return;
    const body = await response.json().catch(() => null);
    if (body?.data?.signUp) created = true;
  });

  await step('signup', signupPage, async () => {
    await signupPage.goto(`${BASE_URL}/en/auth/signup`);
    await signupPage.getByLabel('Email address').fill(email);
    await signupPage.getByLabel('Password').fill(password);
    await signupPage.getByRole('checkbox').check();
    await signupPage
      .getByRole('button', { name: 'Create account', exact: true })
      .click();
    await signupPage.waitForURL(
      (url) => !url.pathname.includes('/auth/signup'),
      { timeout: 30_000 },
    );
    return { email };
  });
  await signupContext.close();

  let confirmUrl;
  await step('activation-email', null, async () => {
    const message = await findActivationEmail(seenIds);
    const htmlResponse = await fetch(
      `${MAILCATCHER_URL}/messages/${message.id}.html`,
      { signal: AbortSignal.timeout(15_000) },
    );
    if (!htmlResponse.ok)
      throw new Error(
        `Mailcatcher returned HTTP ${htmlResponse.status} for message ${message.id}`,
      );
    const html = await htmlResponse.text();
    save('activation-email.html', html);
    const link = html.match(/https?:\/\/[^"'\s<>]*\/auth\/confirm\/[^"'\s<>]+/);
    if (!link)
      throw new Error('The activation email holds no /auth/confirm/ link');
    confirmUrl = new URL(link[0].replaceAll('&amp;', '&'));
    confirmUrl = `${BASE_URL}${confirmUrl.pathname}`;
    save('mailcatcher-message-ids.json', [message.id]);
    return { mailcatcherId: message.id, subject: message.subject, confirmUrl };
  });

  const loginContext = await browser.newContext();
  const page = await loginContext.newPage();

  await step('confirm-email', page, async () => {
    await page.goto(confirmUrl);
    await page.waitForURL((url) => url.pathname.includes('/auth/login'), {
      timeout: 30_000,
    });
    await page
      .getByText('Congratulations! Now you can log in.')
      .waitFor({ timeout: 10_000 });
    return {};
  });

  await step('login', page, async () => {
    await page.getByLabel('Email address').fill(email);
    await page.getByLabel('Password').fill(password);
    await page.getByRole('button', { name: 'Sign in', exact: true }).click();
    await page.waitForURL((url) => !url.pathname.includes('/auth/login'), {
      timeout: 30_000,
    });
    // packages/webapp/src/routes/home/home.component.tsx
    await page
      .getByRole('heading', { name: 'Dashboard', level: 1 })
      .waitFor({ timeout: 30_000 });
    await loginContext.storageState({
      path: join(evidenceDir, 'storage-state.json'),
    });
    return {};
  });

  await step('current-user-api', null, async () => {
    const response = await loginContext.request.post(
      `${BASE_URL}/api/graphql/`,
      {
        data: {
          query: '{ currentUser { id email tenants { id name type } } }',
        },
      },
    );
    const body = await response.json();
    save('current-user.json', body);
    const user = body.data?.currentUser;
    // `email` is already in the form Django stores (domain lowercased).
    if (user?.email !== email)
      throw new Error(
        `currentUser is ${JSON.stringify(user)}, expected ${email}`,
      );
    // Sign-up creates one default tenant (packages/backend/apps/multitenancy/managers.py).
    if (!user.tenants?.some((t) => t.type === 'default'))
      throw new Error(
        `currentUser has no default tenant: ${JSON.stringify(user.tenants)}`,
      );
    return { userId: user.id, tenants: user.tenants.length };
  });
} catch (error) {
  exitCode = 1;
  console.error(`FAILED: ${error.message ?? error}`);
} finally {
  // Cleanup finds this run's account through result.json, so a failed
  // teardown must not keep it from being written.
  await browser.close().catch((error) => {
    console.error(`browser.close failed: ${error.message ?? error}`);
  });
  // A generated address is unique to this run, so once the sign-up request
  // went out, any account with it is this run's, even if the server failed
  // after saving the user.
  if (!args.email && signupSent) created = true;
  save('result.json', {
    email,
    // The password of an account this run did not create stays out of the
    // evidence.
    password: created ? password : null,
    baseUrl: BASE_URL,
    // True only when the server accepted this run's sign-up; Cleanup deletes
    // only created accounts, never an existing one passed with --email.
    created,
    passed: exitCode === 0,
    steps,
  });
  for (const s of steps)
    console.log(
      `${s.ok ? 'PASS' : 'FAIL'} ${s.step}${s.error ? `: ${s.error}` : ''}`,
    );
  console.log(`evidence: ${evidenceDir}`);
}
process.exit(exitCode);

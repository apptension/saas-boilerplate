const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { composeFiles, projectName } = require('./docker-compose-test');

// A `docker` stand-in that logs each call. `run` exits with FAKE_RUN_CODE, or
// waits to be signalled when FAKE_RUN_SLEEP is set.
const FAKE_DOCKER = `#!/bin/sh
echo "$*" >> "$FAKE_DOCKER_LOG"
case " $* " in
  *" run "*)
    [ -n "$FAKE_RUN_SLEEP" ] && exec sleep 30
    exit "\${FAKE_RUN_CODE:-0}"
    ;;
esac
`;

const tempDirs = [];
test.after(() =>
  tempDirs.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })),
);

function startWrapper(env) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'compose-test-'));
  tempDirs.push(dir);
  fs.writeFileSync(path.join(dir, 'docker'), FAKE_DOCKER, { mode: 0o755 });
  const log = path.join(dir, 'calls.log');
  const child = spawn(
    process.execPath,
    [
      path.join(__dirname, 'docker-compose-test.js'),
      'backend',
      'backend',
      'true',
    ],
    {
      env: {
        ...process.env,
        ...env,
        PATH: `${dir}${path.delimiter}${process.env.PATH}`,
        FAKE_DOCKER_LOG: log,
      },
      stdio: 'ignore',
    },
  );
  const exited = new Promise((resolve) =>
    child.on('close', (code) => resolve(code)),
  );
  const calls = () => (fs.existsSync(log) ? fs.readFileSync(log, 'utf8') : '');
  return { child, exited, calls };
}

async function waitForRun(calls) {
  while (!/ run /.test(calls())) {
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
}

const posixOnly = {
  skip: process.platform === 'win32' && 'needs a POSIX shell',
  timeout: 10000,
};

test(
  'a failed run still removes the project and keeps the run exit code',
  posixOnly,
  async () => {
    const { exited, calls } = startWrapper({ FAKE_RUN_CODE: '3' });
    assert.equal(await exited, 3);
    assert.match(calls(), / down --volumes --remove-orphans/);
  },
);

test(
  'a hangup during the run still removes the project',
  posixOnly,
  async () => {
    const { child, exited, calls } = startWrapper({ FAKE_RUN_SLEEP: '1' });
    await waitForRun(calls);
    child.kill('SIGHUP');
    assert.notEqual(await exited, 0);
    assert.match(calls(), / down --volumes --remove-orphans/);
  },
);

// Nx runs the command in a pseudo-terminal: on Ctrl-C it sends SIGTERM, then
// exits and closes that terminal, which sends SIGHUP.
test(
  'a SIGTERM then a hangup, as Nx sends on Ctrl-C, still removes the project',
  posixOnly,
  async () => {
    const { child, exited, calls } = startWrapper({ FAKE_RUN_SLEEP: '1' });
    await waitForRun(calls);
    child.kill('SIGTERM');
    child.kill('SIGHUP');
    assert.notEqual(await exited, 0);
    assert.match(calls(), / down --volumes --remove-orphans/);
  },
);

test('projectName gives a valid compose project name per checkout and suite', () => {
  const name = projectName('/home/dev/saas-boilerplate', 'backend');
  assert.match(name, /^saas-boilerplate-[0-9a-f]{8}-backend-test$/);
});

test('projectName tells apart checkouts with the same directory name', () => {
  assert.notEqual(
    projectName('/home/dev/one/saas-boilerplate', 'backend'),
    projectName('/home/dev/two/saas-boilerplate', 'backend'),
  );
});

test('projectName tells apart the suites of one checkout', () => {
  assert.notEqual(
    projectName('/repo', 'backend'),
    projectName('/repo', 'workers'),
  );
});

test('projectName normalises characters compose rejects', () => {
  const name = projectName('/home/dev/.My Repo (copy)', 'backend');
  assert.match(name, /^[a-z0-9][a-z0-9_-]*$/);
  assert.match(name, /^my-repo--copy--[0-9a-f]{8}-backend-test$/);
});

test('composeFiles adds the CI override last only on CI', () => {
  assert.deepEqual(
    composeFiles('/repo', {}).map((file) => path.basename(file)),
    ['docker-compose.yml', 'docker-compose.test.yml'],
  );
  assert.deepEqual(
    composeFiles('/repo', { CI: 'true' }).map((file) => path.basename(file)),
    ['docker-compose.yml', 'docker-compose.test.yml', 'docker-compose.ci.yml'],
  );
});

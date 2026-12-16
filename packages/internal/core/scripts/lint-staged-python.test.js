const test = require('node:test');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const { blackExclude, lockedVersion } = require('./lint-staged-python');

const rootDir = path.resolve(__dirname, '../../../..');

// `uv` and `uvx` stand-ins. `uvx` logs its working directory and arguments,
// tab-separated, one call per line, and exits with FAKE_UVX_CODE.
const FAKE_UV = `#!/bin/sh
echo "uv 0.0.0"
`;
const FAKE_UVX = `#!/bin/sh
printf '%s' "$PWD" >> "$FAKE_UVX_LOG"
for arg in "$@"; do printf '\\t%s' "$arg" >> "$FAKE_UVX_LOG"; done
echo >> "$FAKE_UVX_LOG"
exit "\${FAKE_UVX_CODE:-0}"
`;

const tempDirs = [];
test.after(() =>
  tempDirs.forEach((dir) => fs.rmSync(dir, { recursive: true, force: true })),
);

function runScript(files, { env = {}, withUv = true } = {}) {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lint-staged-python-'));
  tempDirs.push(dir);
  if (withUv) {
    fs.writeFileSync(path.join(dir, 'uv'), FAKE_UV, { mode: 0o755 });
    fs.writeFileSync(path.join(dir, 'uvx'), FAKE_UVX, { mode: 0o755 });
  }
  const log = path.join(dir, 'calls.log');
  const child = spawn(
    process.execPath,
    [path.join(__dirname, 'lint-staged-python.js'), ...files],
    {
      env: { ...process.env, ...env, PATH: dir, FAKE_UVX_LOG: log },
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  );
  let output = '';
  child.stdout.on('data', (chunk) => (output += chunk));
  child.stderr.on('data', (chunk) => (output += chunk));
  return new Promise((resolve) =>
    child.on('close', (code) =>
      resolve({
        code,
        output,
        calls: fs.existsSync(log)
          ? fs
              .readFileSync(log, 'utf8')
              .trim()
              .split('\n')
              .map((line) => line.split('\t'))
          : [],
      }),
    ),
  );
}

const versions = (pkg) => {
  const lock = fs.readFileSync(path.join(rootDir, pkg, 'uv.lock'), 'utf8');
  const pyproject = fs.readFileSync(
    path.join(rootDir, pkg, 'pyproject.toml'),
    'utf8',
  );
  return {
    black: lockedVersion(lock, 'black'),
    ruff: lockedVersion(lock, 'ruff'),
    exclude: blackExclude(pyproject),
  };
};

const posixOnly = {
  skip: process.platform === 'win32' && 'needs a POSIX shell',
  timeout: 10000,
};

test(
  'checks each package from its own directory with the versions its uv.lock pins',
  posixOnly,
  async () => {
    const backend = versions('packages/backend');
    const workers = versions('packages/workers');
    const { code, calls } = await runScript([
      path.join(rootDir, 'packages/backend/apps/users/models.py'),
      path.join(rootDir, 'packages/workers/handler.py'),
      path.join(rootDir, 'packages/backend/config/settings.py'),
    ]);
    assert.equal(code, 0);
    const backendDir = path.join(rootDir, 'packages/backend');
    const workersDir = path.join(rootDir, 'packages/workers');
    assert.deepEqual(calls, [
      [
        backendDir,
        `ruff@${backend.ruff}`,
        'check',
        '--force-exclude',
        '--',
        'apps/users/models.py',
        'config/settings.py',
      ],
      [
        backendDir,
        '--from',
        `black==${backend.black}`,
        'black',
        '--config=pyproject.toml',
        '--check',
        `--force-exclude=${backend.exclude}`,
        '--',
        'apps/users/models.py',
        'config/settings.py',
      ],
      [
        workersDir,
        `ruff@${workers.ruff}`,
        'check',
        '--force-exclude',
        '--',
        'handler.py',
      ],
      [
        workersDir,
        '--from',
        `black==${workers.black}`,
        'black',
        '--config=pyproject.toml',
        '--check',
        `--force-exclude=${workers.exclude}`,
        '--',
        'handler.py',
      ],
    ]);
  },
);

test(
  'skips files outside the backend and workers packages',
  posixOnly,
  async () => {
    const { code, calls } = await runScript([
      path.join(rootDir, 'scripts/import_bank_transactions.py'),
      path.join(rootDir, 'packages/backend-other/module.py'),
    ]);
    assert.equal(code, 0);
    assert.deepEqual(calls, []);
  },
);

test('passes a path with spaces as one argument', posixOnly, async () => {
  const { code, calls } = await runScript([
    path.join(rootDir, 'packages/workers/my dir/a file.py'),
  ]);
  assert.equal(code, 0);
  assert.equal(calls[0].at(-1), 'my dir/a file.py');
});

test(
  'stops on the first failing check with its exit code',
  posixOnly,
  async () => {
    const { code, calls } = await runScript(
      [path.join(rootDir, 'packages/backend/manage.py')],
      { env: { FAKE_UVX_CODE: '1' } },
    );
    assert.equal(code, 1);
    assert.equal(calls.length, 1);
    assert.match(calls[0][1], /^ruff@/);
  },
);

test('fails with the install link when uv is missing', posixOnly, async () => {
  const { code, output, calls } = await runScript(
    [path.join(rootDir, 'packages/backend/manage.py')],
    { withUv: false },
  );
  assert.equal(code, 1);
  assert.match(
    output,
    /uv is required to check Python files before commit: https:\/\/docs\.astral\.sh\/uv\/getting-started\/installation\//,
  );
  assert.deepEqual(calls, []);
});

test('lockedVersion reads the version of the named package', () => {
  const lock = [
    '[[package]]',
    'name = "black-extra"',
    'version = "9.9.9"',
    '',
    '[[package]]',
    'name = "black"',
    'version = "23.1.0"',
    'source = { registry = "https://pypi.org/simple" }',
  ].join('\n');
  assert.equal(lockedVersion(lock, 'black'), '23.1.0');
  assert.equal(lockedVersion(lock, 'ruff'), null);
  assert.equal(lockedVersion(lock.replaceAll('\n', '\r\n'), 'black'), '23.1.0');
});

test('blackExclude reads the exclude regex of the tool.black section', () => {
  const pyproject = [
    '[tool.other]',
    'exclude = "/(other)/"',
    '',
    '[tool.black]',
    'line-length = 120',
    'exclude = "/(.git|migrations)/"',
    '',
    '[tool.ruff]',
    'exclude = ["migrations"]',
  ].join('\n');
  assert.equal(blackExclude(pyproject), '/(.git|migrations)/');
  assert.equal(
    blackExclude("[tool.black]\nexclude = '/(docs)/'\n"),
    '/(docs)/',
  );
  assert.equal(blackExclude('[tool.black]\nline-length = 120\n'), null);
  assert.equal(
    blackExclude(pyproject.replaceAll('\n', '\r\n')),
    '/(.git|migrations)/',
  );
  assert.equal(
    blackExclude('[tool.black]\nexclude = "/(docs)/"  # generated docs\n'),
    '/(docs)/',
  );
  assert.throws(() =>
    blackExclude("[tool.black]\nexclude = '''\n/(docs)/\n'''\n"),
  );
});

#!/usr/bin/env node

// Runs a test suite in its own Compose project, with no host ports, and removes
// that project afterwards, pass or fail.
// Usage: node docker-compose-test.js <name> <docker compose run args...>

const { spawn } = require('node:child_process');
const crypto = require('node:crypto');
const os = require('node:os');
const path = require('node:path');

const rootDir = path.resolve(__dirname, '../../../..');

// One project per checkout and per suite: the path hash keeps clones with the same
// directory name apart, and <name> keeps backend and workers apart under `nx run-many`.
function projectName(root, name) {
  const hash = crypto
    .createHash('sha256')
    .update(root)
    .digest('hex')
    .slice(0, 8);
  return `${path.basename(root)}-${hash}-${name}-test`
    .toLowerCase()
    .replace(/[^a-z0-9_-]/g, '-')
    .replace(/^[^a-z0-9]+/, '');
}

function composeFiles(root, env) {
  const files = ['docker-compose.yml', 'docker-compose.test.yml'];
  if (env.CI === 'true') {
    files.push('docker-compose.ci.yml');
  }
  return files.map((file) => path.join(root, file));
}

function waitFor(child) {
  return new Promise((resolve) => {
    child.on('error', (error) => {
      console.error(error.message);
      resolve(1);
    });
    child.on('close', (code) => resolve(code ?? 1));
  });
}

async function main([name, ...runArgs]) {
  if (!name || runArgs.length === 0) {
    console.error(
      'Usage: node docker-compose-test.js <name> <docker compose run args...>',
    );
    return 2;
  }

  const compose = [
    'compose',
    '--project-directory',
    rootDir,
    '-p',
    projectName(rootDir, name),
    ...composeFiles(rootDir, process.env).flatMap((file) => ['-f', file]),
  ];

  let interruptedBy = null;
  const run = spawn(
    'docker',
    [...compose, 'run', '--rm', '--build', ...runArgs],
    { stdio: 'inherit' },
  );
  // Nx runs the command in a pseudo-terminal: on Ctrl-C it sends SIGTERM, then
  // exits and closes that terminal, which sends SIGHUP.
  const onSignal = (signal) => {
    interruptedBy ??= signal;
    if (run.exitCode === null) {
      run.kill(signal);
    }
  };
  process.on('SIGINT', onSignal);
  process.on('SIGTERM', onSignal);
  process.on('SIGHUP', onSignal);

  const runCode = await waitFor(run);
  const downCode = await waitFor(
    spawn('docker', [...compose, 'down', '--volumes', '--remove-orphans'], {
      // Its own process group, so a second Ctrl-C or the closed terminal cannot
      // stop the cleanup. Windows opens a new console for a detached child.
      detached: process.platform !== 'win32',
      stdio: interruptedBy ? 'ignore' : 'inherit',
    }),
  );

  if (interruptedBy) {
    return 128 + os.constants.signals[interruptedBy];
  }
  return runCode !== 0 ? runCode : downCode;
}

if (require.main === module) {
  main(process.argv.slice(2)).then((code) => process.exit(code));
}

module.exports = { composeFiles, projectName };

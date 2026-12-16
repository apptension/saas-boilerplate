#!/usr/bin/env node

// Checks staged Python files before a commit with the ruff and black versions
// each package's uv.lock pins, run through uvx from the package directory so its
// pyproject.toml applies. Files outside these packages are skipped, as in CI.
// Usage: node lint-staged-python.js <absolute file paths...>

const { spawnSync } = require('node:child_process');
const fs = require('node:fs');
const path = require('node:path');

const rootDir = path.resolve(__dirname, '../../../..');
const PACKAGES = ['packages/backend', 'packages/workers'];
const UV_MISSING =
  'uv is required to check Python files before commit: https://docs.astral.sh/uv/getting-started/installation/';

function lockedVersion(lock, name) {
  const match = lock.match(
    new RegExp(
      `^\\[\\[package\\]\\]\\r?\\nname = "${name}"\\r?\\nversion = "([^"]+)"`,
      'm',
    ),
  );
  return match ? match[1] : null;
}

// black applies its `exclude` only to the files it finds itself, not to files passed
// by name, so the hook passes the same regex as --force-exclude
function blackExclude(pyproject) {
  const section = pyproject.match(
    /^\[tool\.black\]\r?\n([\s\S]*?)(?=^\[|(?![\s\S]))/m,
  );
  const line = section?.[1].match(/^exclude\s*=\s*(.*?)\s*$/m);
  if (!line) {
    return null;
  }
  const value = line[1];
  const basic = value.match(/^("(?:[^"\\]|\\.)+")\s*(?:#.*)?$/);
  if (basic) {
    return JSON.parse(basic[1]);
  }
  const literal = value.match(/^'([^']+)'\s*(?:#.*)?$/);
  if (literal) {
    return literal[1];
  }
  throw new Error(`cannot read the [tool.black] exclude value ${value}`);
}

function groupByPackage(files) {
  const groups = new Map();
  for (const file of files) {
    for (const pkg of PACKAGES) {
      const relative = path.relative(path.join(rootDir, pkg), file);
      if (
        relative &&
        !relative.startsWith('..') &&
        !path.isAbsolute(relative)
      ) {
        groups.set(pkg, [...(groups.get(pkg) ?? []), relative]);
        break;
      }
    }
  }
  return groups;
}

function run(cwd, args) {
  const result = spawnSync('uvx', args, { cwd, stdio: 'inherit' });
  if (result.error) {
    console.error(result.error.message);
    return 1;
  }
  return result.status ?? 1;
}

function main(files) {
  const groups = groupByPackage(files);
  if (groups.size === 0) {
    return 0;
  }
  if (spawnSync('uv', ['--version'], { stdio: 'ignore' }).error) {
    console.error(UV_MISSING);
    return 1;
  }

  for (const [pkg, pkgFiles] of groups) {
    const cwd = path.join(rootDir, pkg);
    const lock = fs.readFileSync(path.join(cwd, 'uv.lock'), 'utf8');
    const ruff = lockedVersion(lock, 'ruff');
    const black = lockedVersion(lock, 'black');
    if (!ruff || !black) {
      console.error(
        `${pkg}/uv.lock pins no ${ruff ? 'black' : 'ruff'} version`,
      );
      return 1;
    }
    const exclude = blackExclude(
      fs.readFileSync(path.join(cwd, 'pyproject.toml'), 'utf8'),
    );
    // --force-exclude applies the pyproject.toml excludes to files passed by name;
    // -- stops a path that starts with "-" from being read as an option
    const checks = [
      [`ruff@${ruff}`, 'check', '--force-exclude', '--', ...pkgFiles],
      [
        '--from',
        `black==${black}`,
        'black',
        '--config=pyproject.toml',
        '--check',
        ...(exclude ? [`--force-exclude=${exclude}`] : []),
        '--',
        ...pkgFiles,
      ],
    ];
    for (const args of checks) {
      const code = run(cwd, args);
      if (code !== 0) {
        return code;
      }
    }
  }
  return 0;
}

if (require.main === module) {
  process.exit(main(process.argv.slice(2)));
}

module.exports = { blackExclude, lockedVersion };

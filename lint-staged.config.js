const fs = require('fs');
const path = require('path');

// ESLint 9 reads one config and one eslint-suppressions.json, both from its working directory,
// so each staged file is linted from the nearest directory that has its own eslint.config.js
const findEslintRoot = (file) => {
  let dir = path.dirname(file);
  while (dir.startsWith(__dirname + path.sep)) {
    if (fs.existsSync(path.join(dir, 'eslint.config.js'))) {
      return dir;
    }
    dir = path.dirname(dir);
  }
  return __dirname;
};

const quote = (value) => `"${value}"`;

module.exports = {
  '*.{ts,tsx}': (files) => {
    const groups = new Map();
    for (const file of files) {
      const root = findEslintRoot(file);
      groups.set(root, [...(groups.get(root) ?? []), path.relative(root, file)]);
    }
    // --fix can clear a suppressed violation, which leaves its suppression unmatched; CI's lint still fails on that.
    // -- stops a package-relative path that starts with "-" from being read as an option
    return [...groups].map(
      ([root, groupFiles]) =>
        `pnpm --dir ${quote(root)} exec eslint --fix --max-warnings=0 --no-warn-ignored --pass-on-unpruned-suppressions -- ${groupFiles
          .map(quote)
          .join(' ')}`
    );
  },
  '*.{json,md,html}': 'prettier --write',
  '*.py': 'node packages/internal/core/scripts/lint-staged-python.js',
};

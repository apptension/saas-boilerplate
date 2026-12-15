#!/usr/bin/env node
/**
 * Codegen `afterAllFileWrite` hook: deletes files under src/graphql/__generated that this run did not write.
 *
 * Codegen passes every file it generated, unchanged ones included. Running after a successful write keeps the
 * existing client in place when generation fails, and still removes output codegen no longer emits.
 */

const fs = require('fs');
const path = require('path');

const generatedDir = path.resolve(__dirname, '../src/graphql/__generated');
const written = new Set(process.argv.slice(2).map((file) => path.resolve(process.cwd(), file)));

if (written.size === 0) {
  console.error('remove-stale-generated: codegen passed no files, nothing removed');
  process.exit(1);
}

const listFiles = (dir) =>
  fs.readdirSync(dir, { withFileTypes: true }).flatMap((entry) => {
    const entryPath = path.join(dir, entry.name);
    return entry.isDirectory() ? listFiles(entryPath) : [entryPath];
  });

for (const file of fs.existsSync(generatedDir) ? listFiles(generatedDir) : []) {
  if (!written.has(file)) {
    fs.rmSync(file);
    console.log(`✓ Removed stale generated file ${path.relative(process.cwd(), file)}`);
  }
}

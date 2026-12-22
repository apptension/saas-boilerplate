const assert = require('node:assert/strict');
const {
  decideIntakeActions,
  buildDuplicateComment,
} = require('./issue-intake-verdict');

const REPO_LABELS = [
  'backend',
  'frontend',
  'infra',
  'tooling',
  'docs',
  'bug',
  'enhancement',
  'question',
  'duplicate',
  'factory-stop',
  'p1',
  'wontfix',
];

function ctx(overrides = {}) {
  return {
    issueNumber: 10,
    issue: { state: 'open', locked: false, labels: [] },
    openIssueNumbers: [3, 7, 10],
    repoLabels: REPO_LABELS,
    ...overrides,
  };
}

function verdict(overrides = {}) {
  return JSON.stringify({
    duplicate_of: null,
    duplicate_reason: '',
    area_labels: ['backend'],
    kind_label: 'bug',
    ...overrides,
  });
}

// Unparseable or schema-invalid verdicts change nothing and carry an error,
// so the job fails red
for (const raw of [
  '',
  'not json',
  '[]',
  'null',
  JSON.stringify({
    duplicate_of: null,
    area_labels: ['backend'],
    kind_label: null,
  }),
  verdict({ extra: true }),
  verdict({ duplicate_of: '3' }),
  verdict({ duplicate_of: 3.5 }),
  verdict({ duplicate_reason: 42 }),
  verdict({ area_labels: [] }),
  verdict({ area_labels: ['backend', 'frontend', 'infra'] }),
  verdict({ area_labels: ['factory-stop'] }),
  verdict({ area_labels: ['backend', 'backend'] }),
  verdict({ kind_label: 'wontfix' }),
]) {
  const result = decideIntakeActions(raw, ctx());
  assert.equal(result.action, 'none', `expected none for ${raw}`);
  assert.ok(result.error, `expected an error for ${raw}`);
}

// A verdict object is accepted as well as its JSON text
assert.equal(decideIntakeActions(JSON.parse(verdict()), ctx()).action, 'label');

// An issue closed or locked by the time the verdict is applied is left alone
for (const issue of [
  { state: 'closed', locked: false, labels: [] },
  { state: 'open', locked: true, labels: [] },
]) {
  const result = decideIntakeActions(
    verdict({ duplicate_of: 3 }),
    ctx({ issue }),
  );
  assert.equal(result.action, 'none');
  assert.equal(result.error, undefined);
}

// A valid duplicate closes the triggering issue and labels it `duplicate`
const dup = decideIntakeActions(
  verdict({ duplicate_of: 3, duplicate_reason: 'Same Celery retry bug' }),
  ctx(),
);
assert.deepEqual(dup, {
  action: 'close-duplicate',
  duplicateOf: 3,
  comment:
    'Closed automatically as a duplicate of #3: Same Celery retry bug. ' +
    'If this is wrong, reply here and a maintainer will reopen it.',
  labels: ['duplicate'],
});

// No `duplicate` label in the repo: still close, but never create the label
const dupNoLabel = decideIntakeActions(
  verdict({ duplicate_of: 3 }),
  ctx({ repoLabels: ['backend'] }),
);
assert.equal(dupNoLabel.action, 'close-duplicate');
assert.deepEqual(dupNoLabel.labels, []);

// An issue carrying `factory-stop` is never closed: closing it would switch
// the factory's kill switch off. It is labelled instead
const stop = decideIntakeActions(
  verdict({ duplicate_of: 3 }),
  ctx({ issue: { state: 'open', locked: false, labels: ['factory-stop'] } }),
);
assert.equal(stop.action, 'label');
assert.deepEqual(stop.labels, ['backend', 'bug']);
assert.ok(stop.warnings.some((w) => w.includes('factory-stop')));

// An invalid duplicate target is ignored and the issue is labelled instead:
// the issue itself, a number that is not open (closed issue or pull request),
// a non-positive number, and an open issue newer than this one (two issues
// opened together must not close each other)
for (const duplicate_of of [10, 99, 0, -3, 11]) {
  const result = decideIntakeActions(
    verdict({ duplicate_of }),
    ctx({ openIssueNumbers: [3, 7, 10, 11] }),
  );
  assert.equal(
    result.action,
    'label',
    `expected label for duplicate_of ${duplicate_of}`,
  );
  assert.deepEqual(result.labels, ['backend', 'bug']);
  assert.ok(result.warnings.some((w) => w.includes(`#${duplicate_of}`)));
}

// Labels are limited to the live repo label list and never re-added
assert.deepEqual(
  decideIntakeActions(
    verdict({ area_labels: ['backend', 'infra'], kind_label: 'question' }),
    ctx({ repoLabels: ['backend', 'question'] }),
  ).labels,
  ['backend', 'question'],
);

// An issue that already has an area label gets no second one, may get a kind
// label, and keeps every label it has (nothing to remove in the result)
const prelabelled = decideIntakeActions(
  verdict({ area_labels: ['frontend'], kind_label: 'bug' }),
  ctx({ issue: { state: 'open', locked: false, labels: ['docs', 'p1'] } }),
);
assert.deepEqual(prelabelled, {
  action: 'label',
  labels: ['bug'],
  warnings: [],
});

// A label the issue already carries is not added again
const alreadyKind = decideIntakeActions(
  verdict({ area_labels: ['backend'], kind_label: 'enhancement' }),
  ctx({ issue: { state: 'open', locked: false, labels: ['enhancement'] } }),
);
assert.deepEqual(alreadyKind.labels, ['backend']);

// Nothing left to add is `none` with a warning, not an error
const nothingLeft = decideIntakeActions(
  verdict({ area_labels: ['backend'], kind_label: null }),
  ctx({ issue: { state: 'open', locked: false, labels: ['tooling'] } }),
);
assert.equal(nothingLeft.action, 'none');
assert.equal(nothingLeft.error, undefined);
assert.ok(nothingLeft.warnings.length > 0);

// The duplicate comment: one line, at most 300 chars of reason, no pings
const longReason = `Line one\nline two @octocat and @apptension/team ${'x'.repeat(400)}`;
const comment = buildDuplicateComment(5, longReason);
assert.ok(!comment.includes('\n'));
assert.ok(!/@[A-Za-z0-9-]/.test(comment));
assert.ok(comment.includes('@​octocat'));
const reason = comment.slice(
  'Closed automatically as a duplicate of #5: '.length,
  comment.indexOf('. If this is wrong'),
);
assert.ok(reason.length <= 300, `reason is ${reason.length} chars`);
assert.ok(reason.startsWith('Line one line two'));

// An empty reason or one ending in a full stop still reads as one sentence
assert.equal(
  buildDuplicateComment(5, '   '),
  'Closed automatically as a duplicate of #5. If this is wrong, reply here and a maintainer will reopen it.',
);
assert.equal(
  buildDuplicateComment(5, 'Same work.'),
  'Closed automatically as a duplicate of #5: Same work. If this is wrong, reply here and a maintainer will reopen it.',
);

console.log('issue-intake-verdict.test.js: all assertions passed');

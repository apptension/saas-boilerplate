const AREA_LABELS = ['backend', 'frontend', 'infra', 'tooling', 'docs'];
const KIND_LABELS = ['bug', 'enhancement', 'question'];
const DUPLICATE_LABEL = 'duplicate';
// An open issue with this label stops every factory agent, so it is never closed
const KILL_SWITCH_LABEL = 'factory-stop';
const MAX_REASON_LENGTH = 300;
const VERDICT_KEYS = [
  'area_labels',
  'duplicate_of',
  'duplicate_reason',
  'kind_label',
];

// Returns { verdict } for a verdict matching issue-intake.schema.json, or
// { error } for anything else. `raw` is the model's JSON text or a parsed object.
function parseVerdict(raw) {
  let verdict = raw;
  if (typeof raw === 'string') {
    try {
      verdict = JSON.parse(raw);
    } catch (e) {
      return { error: `Verdict is not JSON: ${e.message}` };
    }
  }
  if (!verdict || typeof verdict !== 'object' || Array.isArray(verdict)) {
    return { error: 'Verdict is not a JSON object' };
  }
  const keys = Object.keys(verdict).sort();
  if (keys.join() !== VERDICT_KEYS.join()) {
    return {
      error: `Verdict keys must be ${VERDICT_KEYS.join(', ')}, got ${keys.join(', ')}`,
    };
  }
  const { duplicate_of, duplicate_reason, area_labels, kind_label } = verdict;
  if (duplicate_of !== null && !Number.isInteger(duplicate_of)) {
    return { error: 'duplicate_of must be an integer or null' };
  }
  if (typeof duplicate_reason !== 'string') {
    return { error: 'duplicate_reason must be a string' };
  }
  if (
    !Array.isArray(area_labels) ||
    area_labels.length < 1 ||
    area_labels.length > 2 ||
    new Set(area_labels).size !== area_labels.length ||
    !area_labels.every((l) => AREA_LABELS.includes(l))
  ) {
    return {
      error: `area_labels must be 1-2 distinct values of ${AREA_LABELS.join(', ')}`,
    };
  }
  if (kind_label !== null && !KIND_LABELS.includes(kind_label)) {
    return {
      error: `kind_label must be null or one of ${KIND_LABELS.join(', ')}`,
    };
  }
  return { verdict };
}

function buildDuplicateComment(duplicateOf, reason) {
  const oneLine = String(reason || '')
    .replace(/\s+/g, ' ')
    .replace(/@(?=[A-Za-z0-9-])/g, '@​')
    .slice(0, MAX_REASON_LENGTH)
    .replace(/[\s.]+$/, '')
    .trim();
  const head = `Closed automatically as a duplicate of #${duplicateOf}`;
  const tail = 'If this is wrong, reply here and a maintainer will reopen it.';
  return oneLine ? `${head}: ${oneLine}. ${tail}` : `${head}. ${tail}`;
}

// Decides what the trusted apply job does to the triggering issue.
// ctx holds live data read at apply time, never data from the verdict:
//   issueNumber      the triggering issue
//   issue            { state, locked, labels: [names] }
//   openIssueNumbers open issue numbers, pull requests excluded
//   repoLabels       names of every label the repo has
function decideIntakeActions(raw, ctx) {
  const { verdict, error } = parseVerdict(raw);
  if (error) {
    return { action: 'none', error };
  }
  if (ctx.issue.state !== 'open' || ctx.issue.locked) {
    return {
      action: 'none',
      warnings: [`#${ctx.issueNumber} is no longer open and unlocked`],
    };
  }

  const warnings = [];
  const { duplicate_of: duplicateOf } = verdict;
  if (duplicateOf !== null && ctx.issue.labels.includes(KILL_SWITCH_LABEL)) {
    warnings.push(
      `Ignored duplicate_of #${duplicateOf}: #${ctx.issueNumber} carries ${KILL_SWITCH_LABEL}`,
    );
  } else if (duplicateOf !== null) {
    // Only an older issue can be the original, so two issues opened together
    // can never close each other
    if (
      duplicateOf < ctx.issueNumber &&
      ctx.openIssueNumbers.includes(duplicateOf)
    ) {
      return {
        action: 'close-duplicate',
        duplicateOf,
        comment: buildDuplicateComment(duplicateOf, verdict.duplicate_reason),
        labels: ctx.repoLabels.includes(DUPLICATE_LABEL)
          ? [DUPLICATE_LABEL]
          : [],
      };
    }
    warnings.push(
      `Ignored duplicate_of #${duplicateOf}: not an older open issue`,
    );
  }

  const current = ctx.issue.labels;
  const hasArea = current.some((l) => AREA_LABELS.includes(l));
  const wanted = [
    ...(hasArea ? [] : verdict.area_labels),
    ...(verdict.kind_label ? [verdict.kind_label] : []),
  ];
  const labels = wanted.filter(
    (l) => ctx.repoLabels.includes(l) && !current.includes(l),
  );
  if (labels.length === 0) {
    warnings.push('No label to add');
    return { action: 'none', warnings };
  }
  return { action: 'label', labels, warnings };
}

module.exports = {
  decideIntakeActions,
  buildDuplicateComment,
  parseVerdict,
  AREA_LABELS,
  KIND_LABELS,
  DUPLICATE_LABEL,
};

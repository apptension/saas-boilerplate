const test = require('node:test');
const assert = require('node:assert/strict');
const path = require('node:path');

const { composeFiles, projectName } = require('./docker-compose-test');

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

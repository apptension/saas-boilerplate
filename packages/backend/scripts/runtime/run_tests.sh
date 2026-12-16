#!/bin/bash

set -o pipefail
set -o nounset
set -o errexit

if [ "${CI:-}" = "true" ]
then
  cov_report="xml:cov/coverage.xml"
else
  cov_report=html
fi

env $(cat .test.env | xargs) python ./manage.py makemigrations --check --dry-run

# Note: Database cleanup is handled by conftest.py fixtures
# The pytest hooks will automatically clean up stale connections when needed
pytest --cov --cov-config=/app/.coveragerc --cov-report="${cov_report}"


if [ "${CI:-}" = "true" ]
then
   sed -i 's/<source>\/app<\/source>/<source>.\/packages\/backend<\/source>/g' cov/coverage.xml
fi

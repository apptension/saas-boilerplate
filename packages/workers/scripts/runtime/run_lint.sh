#!/bin/bash

set -o errexit
set -o pipefail
set -o nounset

black --config=pyproject.toml --check .
ruff check .

#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
# The updater tests import modules from the packaged bootstrap tree.
export PYTHONDONTWRITEBYTECODE=1
python3 -m unittest discover -s tests -v

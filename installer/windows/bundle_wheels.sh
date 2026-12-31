#!/usr/bin/env bash
# Put the Windows runtime wheels for every supported Python (3.11-3.14) next to
# the ck3agent wheel, so install.ps1 installs offline. Runs on any system.
#
#   installer/windows/bundle_wheels.sh DEST_DIR path/to/ck3agent-*.whl
#
# pip judges a requirement's `sys_platform == "win32"` by the system it runs on,
# so what only Windows needs is named here. package_windows.py checks the set
# as Windows would and refuses one with a gap.
set -euo pipefail
[ $# -eq 2 ] || { echo "usage: $0 DEST_DIR WHEEL" >&2; exit 2; }
dest="$1" wheel="$2"
mkdir -p "$dest"
cp "$wheel" "$dest/"
for pv in 3.11 3.12 3.13 3.14; do
  "${PYTHON:-python3}" -m pip download -q -d "$dest" --only-binary=:all: --platform win_amd64 \
    --implementation cp --python-version "$pv" "$wheel" "pywin32>=311" colorama
done

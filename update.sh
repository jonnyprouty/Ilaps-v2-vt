#!/bin/bash
# Update Ilaps (VT fork) and imgMS to the latest version on GitHub.
# macOS: double-click update.command. Linux: run ./update.sh. Close Ilaps first.
set -e
cd "$(dirname "$0")"

PY=""
for env in ilaps venv .venv env; do
    if [ -x "$env/bin/python" ]; then PY="$env/bin/python"; break; fi
done
if [ -z "$PY" ] && [ -n "$VIRTUAL_ENV" ]; then PY="$VIRTUAL_ENV/bin/python"; fi
if [ -z "$PY" ]; then
    echo "No Python environment found in $(pwd) (looked for ilaps/, venv/, .venv/ and env/)."
    echo "See 'Run from code' in README.md to create one."
    exit 1
fi

echo "Updating Ilaps..."
git pull --ff-only

echo "Updating packages..."
# adds missing packages without upgrading others; imgMS is handled below
REQS=$(mktemp)
grep -v -i '^imgMS' requirements.txt > "$REQS"
"$PY" -m pip install --quiet -r "$REQS"
rm -f "$REQS"

# A local editable copy of imgMS (for working on imgMS itself) is left alone.
EDITABLE=$("$PY" -c "import imgMS, os; print('' if 'site-packages' in imgMS.__file__ else os.path.dirname(os.path.dirname(imgMS.__file__)))" 2>/dev/null || true)
if [ -n "$EDITABLE" ]; then
    echo "imgMS is a local copy in $EDITABLE: update it there with 'git pull'."
else
    "$PY" -m pip install --quiet --force-reinstall --no-deps "imgMS @ git+https://github.com/jonnyprouty/imgMS-vt.git"
fi

"$PY" -c "import ilaps_version as v; print(f'Done: Ilaps VT {v.__version__}, imgMS {v.imgms_version()}' + (f' (Ilaps needs {v.REQUIRED_IMGMS} or newer)' if v.imgms_outdated() else ''))"

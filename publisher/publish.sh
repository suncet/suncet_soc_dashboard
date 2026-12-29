#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
: "${SOC_CONFIG:?Set SOC_CONFIG to the processing config_default.ini}"
python3 -B export.py --config "$SOC_CONFIG" --output feed/status.json
cd feed
git add -- status.json
if test -f media.json; then
    git add -- media.json
    # Limit argv size at high cadence.
    find frames -type f -name '*.jpg' -print0 | xargs -0 -r git add --
fi
if ! git diff --cached --quiet; then
    git commit -q -m "Update SOC status"
fi
git push --quiet origin HEAD:refs/heads/feed

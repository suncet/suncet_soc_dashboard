#!/bin/bash
set -eu
umask 077
cd "$(dirname "$0")"
: "${SOC_CONFIG:?Set SOC_CONFIG to the processing config_default.ini}"
python3 -B export.py --config "$SOC_CONFIG" --output feed/status.json
cd feed
git add -- status.json
(
    flock -x 9
    if test -f media.json; then
        git add -- media.json
        git ls-files --deleted -z -- 'frames/*.jpg' | xargs -0 -r git add -u --
        if test -d frames; then
            find frames -regextype posix-extended -type f -regex 'frames/[0-9]{8}_[0-9]{6}-[0-9]+\.[0-9]+\.[0-9]+\.jpg' -print0 | xargs -0 -r git add --
        fi
    fi
) 9<.
if ! git diff --cached --quiet; then
    git commit -q -m "Update SOC status"
fi
git push --quiet origin HEAD:refs/heads/feed

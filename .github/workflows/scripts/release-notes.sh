#!/usr/bin/env bash
# Print the release notes for a tag: a link to the changes.
# Usage: release-notes.sh TAG. Needs the full git history.
set -euo pipefail

tag="$1"
repository="https://github.com/${GITHUB_REPOSITORY:?}"

# A stable release is compared with the last stable one, not with its own betas.
skip=()
if [[ ! "${tag#v}" =~ [a-z] ]]; then
    skip=(--exclude 'v*[a-z]*')
fi
previous=$(git describe --tags --abbrev=0 --match 'v*' "${skip[@]}" "$tag^" 2>/dev/null || true)

if [[ -n "$previous" ]]; then
    printf '## Changes\n\n[%s...%s](%s/compare/%s...%s)\n' \
        "$previous" "$tag" "$repository" "$previous" "$tag"
fi

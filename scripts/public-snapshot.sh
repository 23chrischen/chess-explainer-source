#!/usr/bin/env bash
# Writes a clean copy of the committed source to DEST for the public source repo:
# only files git tracks at HEAD (no history, no untracked or ignored files), minus the paths in
# .public-exclude, with links to this private repo pointed at the public one.
# Usage: scripts/public-snapshot.sh DEST PUBLIC_REPO   (e.g. /tmp/snap 23chrischen/chess-explainer-source)
set -euo pipefail

dest=${1:?usage: public-snapshot.sh DEST PUBLIC_REPO}
public=${2:?usage: public-snapshot.sh DEST PUBLIC_REPO}
root=$(git rev-parse --show-toplevel)
private=$(git -C "$root" remote get-url origin | sed -E 's#^(https://github.com/|git@github.com:)##; s#\.git$##')

mkdir -p "$dest"
git -C "$root" archive --format=tar HEAD | tar -x -C "$dest"

while IFS= read -r line || [ -n "$line" ]; do
  line=${line%%#*}
  line=$(echo "$line" | xargs)
  [ -z "$line" ] && continue
  case "$line" in /*|*..*) echo "bad path in .public-exclude: $line" >&2; exit 1 ;; esac
  rm -rf "${dest:?}/$line"
done < "$root/.public-exclude"

# Point clone instructions and links at the public repo.
if [ -n "$private" ] && [ "$private" != "$public" ]; then
  grep -rlF --null "github.com/$private" "$dest" |
    xargs -0 -r sed -i -E "s#github.com/$private([^-A-Za-z0-9_]|\$)#github.com/$public\1#g; s#(github.com/$public && cd )${private#*/}\$#\1${public#*/}#"
fi
echo "Snapshot of $(git -C "$root" rev-parse --short HEAD) written to $dest"

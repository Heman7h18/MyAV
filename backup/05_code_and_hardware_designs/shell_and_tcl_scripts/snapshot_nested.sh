#!/usr/bin/env bash
# Save the LOCAL edits of the third-party repositories inside MyAV (which the MyAV history
# does not track, because each has its own .git) as plain files under nested_repos/.
# Run before every commit:   bash snapshot_nested.sh && git add -A && git commit
# Read-only on the nested repositories: it never fetches, pulls, pushes or changes them.
set -e
cd "$(dirname "$0")"
for r in fpga-uhd-3.15 pfb_channelizer_gen dmrforhemanth; do
  [ -d "$r/.git" ] || continue
  o=nested_repos/$r; rm -rf "$o"; mkdir -p "$o/untracked"
  { echo "repo: $r"; echo "HEAD: $(git -C "$r" rev-parse HEAD)"; echo "branch: $(git -C "$r" rev-parse --abbrev-ref HEAD)";
    echo; git -C "$r" status --short; } > "$o/STATUS.txt"
  git -C "$r" diff > "$o/local_changes.diff"
  # untracked files under 1 MB, skipping bytecode and build folders
  git -C "$r" ls-files --others --exclude-standard | grep -vE '(__pycache__|(^|/)build[^/]*/|\.pyc$)' | while read -r f; do
    if [ "$(stat -c %s "$r/$f")" -lt 1048576 ]; then mkdir -p "$o/untracked/$(dirname "$f")"; cp -p "$r/$f" "$o/untracked/$f"; fi
  done
done
echo "nested_repos/ refreshed"

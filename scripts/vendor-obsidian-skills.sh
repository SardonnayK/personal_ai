#!/usr/bin/env bash
# Vendor three obsidian-skills into vendor/obsidian-skills/ at a pinned commit.
# obsidian-cli and obsidian-headless are skipped on purpose.
# To bump: change PINNED_SHA (40 hex chars), rerun, review the diff.
set -euo pipefail

REPO_URL="https://github.com/obsidianmd/obsidian-skills"
PINNED_SHA="9c9560a870fd490b0e1a847f2c8401a50e2d931d"
SKILLS=(obsidian-markdown obsidian-bases json-canvas)

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
dest="$root/vendor/obsidian-skills"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

git clone --quiet "$REPO_URL" "$tmp/src"
git -C "$tmp/src" checkout --quiet "$PINNED_SHA"
sha="$(git -C "$tmp/src" rev-parse HEAD)"
if [ "$sha" != "$PINNED_SHA" ]; then
  echo "checked out $sha, expected $PINNED_SHA" >&2
  exit 1
fi

rm -rf "$dest"
mkdir -p "$dest/skills"
for skill in "${SKILLS[@]}"; do
  if [ ! -f "$tmp/src/plugins/obsidian/skills/$skill/SKILL.md" ]; then
    echo "missing plugins/obsidian/skills/$skill/SKILL.md at $sha" >&2
    exit 1
  fi
  cp -R "$tmp/src/plugins/obsidian/skills/$skill" "$dest/skills/$skill"
done
cp "$tmp/src/LICENSE" "$dest/LICENSE"
printf '%s\n' "$sha" > "$dest/VERSION"

echo "vendored ${SKILLS[*]} at $sha into $dest"

#!/usr/bin/env bash
set -euo pipefail
umask 077
SOURCE=$(cd -- "$(dirname -- "$0")" && pwd -P)
TARGET=/root/openclaw-data/workspace/wecom-crm/skills
test -d "$TARGET"
test -f "$TARGET/utide-first-contact-email/SKILL.md"
cd "$SOURCE"
sha256sum -c SHA256SUMS

# Validate every destination before changing anything; never follow skill-directory symlinks.
for NAME in utide-first-contact-email utide-inquiry-reply; do
  test ! -L "$TARGET/$NAME"
  test ! -L "$TARGET/$NAME/references"
  while IFS= read -r -d '' FILE; do
    REL=${FILE#"$SOURCE/skills/"}
    test ! -L "$TARGET/$REL"
    if [ -e "$TARGET/$REL" ]; then test -f "$TARGET/$REL"; fi
  done < <(find "$SOURCE/skills/$NAME" -type f -name '*.md' -print0)
done

BACKUP="/root/utide-mail-backups/skills-products-$(date +%Y%m%d-%H%M%S)-$$"
mkdir -p "$BACKUP"
for NAME in utide-first-contact-email utide-inquiry-reply; do
  if [ -d "$TARGET/$NAME" ]; then cp -a "$TARGET/$NAME" "$BACKUP/$NAME"; fi
done
printf '%s\n' "$TARGET" > "$BACKUP/target.txt"

for NAME in utide-first-contact-email utide-inquiry-reply; do
  mkdir -p "$TARGET/$NAME/references"
  while IFS= read -r -d '' FILE; do
    REL=${FILE#"$SOURCE/skills/"}
    DEST="$TARGET/$REL"
    if [ -f "$DEST" ]; then sha256sum "$DEST" >> "$BACKUP/before-sha256.txt"; fi
    TMP=$(mktemp "$(dirname -- "$DEST")/.utide-update.XXXXXX")
    cp "$FILE" "$TMP"
    chmod 644 "$TMP"
    mv -f "$TMP" "$DEST"
    sha256sum "$DEST" >> "$BACKUP/after-sha256.txt"
  done < <(find "$SOURCE/skills/$NAME" -type f -name '*.md' -print0)
done
echo "工作区Skill已更新；未重启服务。备份：$BACKUP"
grep -n 'v1.5' "$TARGET/utide-first-contact-email/SKILL.md"
grep -n 'v1.0' "$TARGET/utide-inquiry-reply/SKILL.md"

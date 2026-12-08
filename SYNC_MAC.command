#!/bin/bash
set -euo pipefail
src="$(cd "$(dirname "$0")" && pwd)"
repo='https://github.com/TanemTech/GRISHA_ADMIN.git'
tmp="$(mktemp -d "${TMPDIR:-/tmp}/grisha-sync.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
# Only these verified source files are eligible for public upload. No local data.
files=(app.py check.py requirements.txt requirements-test.txt .gitignore README.md START_MAC.command SYNC_MAC.command static/index.html static/app.js static/style.css static/architecture.webp static/avatar.webp static/hero.webp static/lab.webp static/mobile-hero.webp static/mountains.webp static/research.webp static/road.webp static/tanem.webp static/wordmark.webp)
cd "$src"
shasum -a 256 -c SOURCE_MANIFEST.sha256
for file in "${files[@]}"; do
  [ -f "$src/$file" ] && [ ! -L "$src/$file" ] || { echo "Отсутствует обычный файл: $file"; exit 1; }
done
printf 'Загрузить исходный код и демонстрационные изображения в TanemTech/GRISHA_ADMIN? (yes/no): '
IFS= read -r confirm
[ "$confirm" = yes ] || exit 0
git clone --branch main --single-branch "$repo" "$tmp/repo"
cd "$tmp/repo"
# Do not overwrite any existing unrelated work. Existing source files must match.
while IFS= read -r file; do
  case "$file" in
    README.md|.gitignore|requirements.txt|PROJECT_STATUS.md|SOURCE_MANIFEST.sha256|SYNC_MAC.command) continue ;;
  esac
  found=0
  for allowed in "${files[@]}"; do
    if [ "$file" = "$allowed" ]; then found=1; break; fi
  done
  if [ "$found" -ne 1 ] || ! cmp -s "$file" "$src/$file"; then
    echo "Обнаружено неожиданное изменение: $file. Перенос остановлен."; exit 1
  fi
done < <(git ls-files)
mkdir -p static
for file in "${files[@]}"; do cp "$src/$file" "$file"; done
cp "$src/SOURCE_MANIFEST.sha256" SOURCE_MANIFEST.sha256
cat > PROJECT_STATUS.md <<'STATUS'
# GRISHA_ADMIN — v0.1

Исходный код и демонстрационные изображения перенесены из проверочной сборки. Запуск на Mac описан в README.md. Production не развёрнут. Не хранить реальные записи, данные, пароли, .env, SQLite и вложения в GitHub. Закрытое пространство требует отдельного сервера с HTTPS и проверки безопасности.
STATUS
shasum -a 256 -c SOURCE_MANIFEST.sha256
git add -- "${files[@]}" SOURCE_MANIFEST.sha256 PROJECT_STATUS.md
if git diff --cached --quiet; then echo 'Сборка уже загружена; контрольные суммы совпадают.'; exit 0; fi
git commit -m 'Implement verified GRISHA_ADMIN v0.1 preview'
git push origin main
local_head="$(git rev-parse HEAD)"
remote_head="$(git ls-remote origin refs/heads/main | awk '{print $1}')"
[ "$local_head" = "$remote_head" ] || { echo 'Не удалось подтвердить удалённый коммит.'; exit 1; }
echo "Сборка загружена и подтверждена: $local_head"
echo 'https://github.com/TanemTech/GRISHA_ADMIN'

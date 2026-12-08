#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
command -v python3 >/dev/null || { echo 'Нужен Python 3.11 или новее.'; exit 1; }
python3 -c 'import sys; assert sys.version_info >= (3,11), "Нужен Python 3.11+"'
if [ ! -d .venv ]; then python3 -m venv .venv; fi
. .venv/bin/activate
python -m pip install -r requirements.txt
printf 'Установите пароль для локального предпросмотра (не менее 16 символов): '
IFS= read -rs GRISHA_PASSWORD; printf '\n'
if [ "${#GRISHA_PASSWORD}" -lt 16 ]; then echo 'Пароль слишком короткий.'; exit 1; fi
export GRISHA_PASSWORD GRISHA_PRODUCTION=0 GRISHA_DEMO=1
export GRISHA_DATA="$HOME/Library/Application Support/GRISHA_ADMIN/preview"
echo 'Адрес предпросмотра: http://127.0.0.1:8765 (откройте в браузере).'
exec python -m uvicorn app:app --host 127.0.0.1 --port 8765

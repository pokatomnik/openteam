#!/usr/bin/env bash
#
# Обновляет OpenTeam до последней версии.
#
# Использование:
#   cd /path/to/project
#   curl -fsSL https://raw.githubusercontent.com/pokatomnik/openteam/dungeon-master/update.sh | bash
#
# Скрипт скачивает install.sh актуальной версии и запускает его в режиме
# --update: файлы перезаписываются, отсутствующие в новой версии удаляются,
# .openteam.lock обновляется. Установленные наборы (OpenCode, Claude Code
# и Agent Skill) определяются по .openteam.lock. Без lock создаётся новая
# установка: набор выбирается по наличию ровно одного из каталогов .opencode,
# .claude и .agents/skills/team-work; иначе скрипт показывает меню.
#
# Переменные окружения:
#   OPENTEAM_REPO            git-URL или локальный путь к репозиторию
#   OPENTEAM_REF             ветка или тег для обновления
#   OPENTEAM_TARGET          каталог установки (по умолчанию текущий каталог)
#   OPENTEAM_INSTALLER       локальный путь к install.sh вместо скачивания
#   OPENTEAM_INSTALLER_URL   прямой URL install.sh вместо вычисленного
#   OPENTEAM_TOOL            opencode, claude или skill — выбрать или добавить набор без вопроса

set -euo pipefail

REPO_URL="${OPENTEAM_REPO:-https://github.com/pokatomnik/openteam.git}"
EXPLICIT_REF="${OPENTEAM_REF:-}"
LOCAL_INSTALLER="${OPENTEAM_INSTALLER:-}"
EXPLICIT_INSTALLER_URL="${OPENTEAM_INSTALLER_URL:-}"

die() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

raw_installer_url() {
  local ref="$1" slug
  case "$REPO_URL" in
    https://github.com/*) ;;
    *) return 1 ;;
  esac
  slug="${REPO_URL#https://github.com/}"
  slug="${slug%.git}"
  case "$slug" in
    */*) ;;
    *) return 1 ;;
  esac
  printf 'https://raw.githubusercontent.com/%s/%s/install.sh' "$slug" "$ref"
}

WORK_FILE=$(mktemp "${TMPDIR:-/tmp}/openteam-update.XXXXXX")
cleanup() { rm -f "$WORK_FILE"; }
trap cleanup EXIT INT TERM

if [ -n "$LOCAL_INSTALLER" ]; then
  cp -- "$LOCAL_INSTALLER" "$WORK_FILE" || die "не удалось прочитать $LOCAL_INSTALLER"
else
  command -v curl >/dev/null 2>&1 || die "curl не найден в PATH"
  if [ -n "$EXPLICIT_INSTALLER_URL" ]; then
    curl -fsSL -o "$WORK_FILE" -- "$EXPLICIT_INSTALLER_URL" </dev/null \
      || die "не удалось скачать $EXPLICIT_INSTALLER_URL"
  else
    if [ -n "$EXPLICIT_REF" ]; then
      refs=("$EXPLICIT_REF")
    else
      # Ветка по умолчанию может отличаться; пробуем известные варианты.
      refs=(dungeon-master main master)
    fi
    downloaded=0
    for ref in "${refs[@]}"; do
      installer_url=$(raw_installer_url "$ref") \
        || die "не удалось построить URL установщика для $REPO_URL; задайте OPENTEAM_INSTALLER_URL"
      if curl -fsSL -o "$WORK_FILE" -- "$installer_url" </dev/null; then
        downloaded=1
        break
      fi
    done
    [ "$downloaded" = "1" ] || die "не удалось скачать install.sh для $REPO_URL"
  fi
fi

# stdin перенаправлен, потому что при запуске через `curl | bash`
# он занят самим скриптом.
bash "$WORK_FILE" --update </dev/null

#!/usr/bin/env bash
#
# Установщик OpenTeam.
#
# Использование:
#   cd /path/to/project && curl -fsSL https://raw.githubusercontent.com/pokatomnik/openteam/dungeon-master/install.sh | bash
#
# Скрипт клонирует репозиторий во временный каталог, читает манифест .openteam
# и копирует перечисленные в нём пути в текущий каталог. Повторный запуск
# полностью перезаписывает установленные пути.
#
# Переменные окружения:
#   OPENTEAM_REPO    git-URL или локальный путь к репозиторию
#   OPENTEAM_REF     ветка или тег (по умолчанию ветка по умолчанию в репозитории)
#   OPENTEAM_TARGET  каталог установки (по умолчанию текущий каталог)

set -euo pipefail

REPO_URL="${OPENTEAM_REPO:-https://github.com/pokatomnik/openteam.git}"
REF="${OPENTEAM_REF:-}"
MANIFEST_NAME=".openteam"
TARGET_DIR="${OPENTEAM_TARGET:-$PWD}"

if [ -t 1 ]; then
  BOLD=$'\033[1m'
  DIM=$'\033[2m'
  RED=$'\033[31m'
  GREEN=$'\033[32m'
  RESET=$'\033[0m'
else
  BOLD=""
  DIM=""
  RED=""
  GREEN=""
  RESET=""
fi

info() { printf '%s\n' "${BOLD}==>${RESET} $*"; }
die() {
  printf '%s\n' "${RED}error:${RESET} $*" >&2
  exit 1
}

command -v git >/dev/null 2>&1 || die "git не найден в PATH"

[ -d "$TARGET_DIR" ] || die "каталог установки не существует: $TARGET_DIR"
TARGET_DIR=$(cd "$TARGET_DIR" && pwd)

WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/openteam.XXXXXX")
cleanup() { rm -rf "$WORK_DIR"; }
trap cleanup EXIT INT TERM

info "Клонирую ${DIM}${REPO_URL}${RESET}${REF:+ (${REF})}"
# stdin перенаправлен, потому что при запуске через `curl | bash`
# он занят самим скриптом.
if [ -n "$REF" ]; then
  clone_args=(--branch "$REF")
else
  clone_args=()
fi
if ! git clone --quiet --depth 1 ${clone_args[@]+"${clone_args[@]}"} -- "$REPO_URL" "$WORK_DIR/repo" </dev/null; then
  die "не удалось склонировать $REPO_URL${REF:+ (ref: $REF)}"
fi

SOURCE_DIR="$WORK_DIR/repo"
MANIFEST="$SOURCE_DIR/$MANIFEST_NAME"

[ -f "$MANIFEST" ] || die "в репозитории нет манифеста $MANIFEST_NAME"

# Читаем манифест: убираем пробелы по краям и завершающие слэши,
# пропускаем пустые строки и комментарии.
ENTRIES=()
while IFS= read -r raw_line || [ -n "$raw_line" ]; do
  line="${raw_line#"${raw_line%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"
  while [ "${#line}" -gt 1 ] && [ "${line%/}" != "$line" ]; do
    line="${line%/}"
  done
  case "$line" in
    "" | "." | \#*) continue ;;
  esac
  ENTRIES+=("$line")
done < "$MANIFEST"

[ "${#ENTRIES[@]}" -gt 0 ] || die "манифест $MANIFEST_NAME пуст"

# Валидация до любых изменений в целевом каталоге.
for entry in "${ENTRIES[@]}"; do
  [ "$entry" != "$MANIFEST_NAME" ] || die "$MANIFEST_NAME не устанавливается, уберите его из манифеста"
  case "$entry" in
    /*) die "абсолютный путь в манифесте: $entry" ;;
    .. | ../* | */.. | */../*) die "путь выходит за пределы репозитория: $entry" ;;
  esac
  [ -e "$SOURCE_DIR/$entry" ] || [ -L "$SOURCE_DIR/$entry" ] \
    || die "в репозитории нет пути из манифеста: $entry"
done

info "Устанавливаю в ${DIM}${TARGET_DIR}${RESET}"
for entry in "${ENTRIES[@]}"; do
  destination="$TARGET_DIR/$entry"
  rm -rf -- "$destination"
  mkdir -p -- "$(dirname -- "$destination")"
  cp -R -- "$SOURCE_DIR/$entry" "$destination"
  printf '  %s+%s %s\n' "$GREEN" "$RESET" "$entry"
done

info "${GREEN}Готово.${RESET} Установлено путей: ${#ENTRIES[@]}."
info "Откройте OpenCode в ${DIM}${TARGET_DIR}${RESET} и проверьте команду /team-work."

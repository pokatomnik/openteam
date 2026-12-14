#!/usr/bin/env bash
#
# Установщик и обновлятор OpenTeam.
#
# Установка (повторный запуск идемпотентен):
#   cd /path/to/project
#   curl -fsSL https://raw.githubusercontent.com/pokatomnik/openteam/dungeon-master/install.sh | bash
#
# Обновление:
#   cd /path/to/project
#   curl -fsSL https://raw.githubusercontent.com/pokatomnik/openteam/dungeon-master/update.sh | bash
#
# Скрипт клонирует репозиторий во временный каталог, читает манифест .openteam
# (список файлов) и раскладывает эти файлы в текущий каталог. Рядом создаётся
# .openteam.lock: первая строка — хеш коммита, дальше — установленные файлы.
#
# Поведение:
#   * без .openteam.lock — ставится последняя версия и пишется lock;
#   * с .openteam.lock — версия берётся из lock, существующие файлы не
#     перезаписываются, недостающие восстанавливаются;
#   * --update — перейти на последнюю версию, перезаписать файлы и удалить
#     те, которых больше нет в манифесте новой версии.
#
# В меню выбирается один набор: OpenCode (.opencode/), Claude Code (.claude/)
# или Agent Skill (.agents/skills/team-work/). Уже установленные наборы
# определяются по lock; при повторном запуске можно добавить набор из версии,
# закреплённой в lock. При обновлении без lock набор определяется по наличию
# ровно одного из этих каталогов. Файлы манифеста вне наборов ставятся всегда.
#
# Каталоги целиком не удаляются и не перезаписываются: скрипт работает
# только с файлами из манифеста и lock.
#
# Переменные окружения:
#   OPENTEAM_REPO    git-URL или локальный путь к репозиторию
#   OPENTEAM_REF     ветка или тег (по умолчанию ветка по умолчанию)
#   OPENTEAM_TARGET  каталог установки (по умолчанию текущий каталог)
#   OPENTEAM_FORCE   =1 — перезаписать файлы даже без смены версии
#   OPENTEAM_TOOL    opencode, claude или skill — выбрать набор без вопроса

set -euo pipefail

REPO_URL="${OPENTEAM_REPO:-https://github.com/pokatomnik/openteam.git}"
REF="${OPENTEAM_REF:-}"
MANIFEST_NAME=".openteam"
LOCK_NAME=".openteam.lock"
TARGET_DIR="${OPENTEAM_TARGET:-$PWD}"
MODE="install"
FORCE="${OPENTEAM_FORCE:-0}"
TOOL_ENV="${OPENTEAM_TOOL:-}"

usage() {
  cat <<'EOF'
Установка OpenTeam в текущий каталог.

Использование:
  install.sh            установить или восстановить отсутствующие файлы
  install.sh --update   обновить до последней версии
  install.sh --help     показать эту справку

Без .openteam.lock установщик предлагает выбрать набор: OpenCode, Claude Code
или Agent Skill. Повторный запуск в терминале позволяет добавить другой набор;
без терминала восстанавливаются уже установленные наборы.

Переменные окружения:
  OPENTEAM_REPO    git-URL или локальный путь к репозиторию
  OPENTEAM_REF     ветка или тег (по умолчанию ветка по умолчанию)
  OPENTEAM_TARGET  каталог установки (по умолчанию текущий каталог)
  OPENTEAM_FORCE   =1 — перезаписать файлы даже без смены версии
  OPENTEAM_TOOL    opencode, claude или skill — выбрать набор без вопроса
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --update) MODE="update" ;;
    --install) MODE="install" ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'error: неизвестный аргумент: %s (см. --help)\n' "$1" >&2; exit 2 ;;
  esac
  shift
done

if [ -t 1 ]; then
  BOLD=$'\033[1m'
  DIM=$'\033[2m'
  RED=$'\033[31m'
  GREEN=$'\033[32m'
  YELLOW=$'\033[33m'
  RESET=$'\033[0m'
else
  BOLD=""
  DIM=""
  RED=""
  GREEN=""
  YELLOW=""
  RESET=""
fi

info() { printf '%s\n' "${BOLD}==>${RESET} $*"; }
warn() { printf '%s\n' "${YELLOW}warning:${RESET} $*" >&2; }
die() {
  printf '%s\n' "${RED}error:${RESET} $*" >&2
  exit 1
}

trim() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  printf '%s' "$value"
}

# Проверяет путь из манифеста или lock: относительный, без .. и без каталогов.
validate_path() {
  local path="$1" source="$2"
  case "$path" in
    "") die "пустой путь в $source" ;;
    . | ./*) die "путь не может указывать на каталог или текущий каталог: $path ($source)" ;;
    /*) die "абсолютный путь в $source: $path" ;;
    .. | ../* | */.. | */../*) die "путь выходит за пределы проекта в $source: $path" ;;
    "$MANIFEST_NAME" | "$LOCK_NAME") die "$path не может устанавливаться ($source)" ;;
  esac
}

list_contains() {
  local needle="$1" item
  shift
  for item in "$@"; do
    [ "$item" = "$needle" ] && return 0
  done
  return 1
}

# 0, если локальный файл совпадает с версией из коммита old_hash.
file_matches_commit() {
  local path="$1" tmp="$WORK_DIR/old-file"
  [ -n "$OLD_HASH" ] || return 1
  git -C "$REPO_DIR" show "$OLD_HASH:$path" >"$tmp" 2>/dev/null || return 1
  cmp -s "$tmp" "$TARGET_DIR/$path"
}

write_file() {
  local path="$1"
  local destination="$TARGET_DIR/$path"
  mkdir -p -- "$(dirname -- "$destination")"
  cp -p -- "$REPO_DIR/$path" "$destination"
}

# Удаляет опустевшие после удаления файла каталоги, не выходя за пределы проекта.
prune_empty_dirs() {
  local directory
  directory=$(dirname -- "$TARGET_DIR/$1")
  while [ "$directory" != "$TARGET_DIR" ] && [ -d "$directory" ]; do
    rmdir -- "$directory" 2>/dev/null || break
    directory=$(dirname -- "$directory")
  done
}

# Файл манифеста относится к набору по префиксу пути. Файлы вне наборов общие.
path_profile() {
  case "$1" in
    .opencode/*) printf 'opencode' ;;
    .claude/*) printf 'claude' ;;
    .agents/skills/team-work/*) printf 'skill' ;;
  esac
}

profile_title() {
  case "$1" in
    opencode) printf 'OpenCode' ;;
    claude) printf 'Claude Code' ;;
    skill) printf 'Agent Skill' ;;
  esac
}

profile_dir() {
  case "$1" in
    opencode) printf '.opencode' ;;
    claude) printf '.claude' ;;
    skill) printf '.agents/skills/team-work' ;;
  esac
}

# 0, если имя $1 входит в список имён через пробел $2.
profile_in() {
  case " $2 " in
    *" $1 "*) return 0 ;;
  esac
  return 1
}

profile_add() {
  profile_in "$1" "$SELECTED" || SELECTED="${SELECTED:+$SELECTED }$1"
}

have_tty() { { : </dev/tty; } 2>/dev/null; }

# Спрашивает инструмент в меню. Читает из /dev/tty, потому что при запуске
# через `curl | bash` stdin занят самим скриптом, а update.sh вызывает
# install.sh с закрытым stdin. Аргумент 1 — выбор обязателен: без терминала
# ошибка; 0 — без терминала меню молча пропускается.
prompt_profile() {
  local required="$1" answer mark_opencode="" mark_claude="" mark_skill=""
  if ! have_tty; then
    [ "$required" = "1" ] || return 0
    die "нужно выбрать инструмент, но терминал недоступен: задайте OPENTEAM_TOOL=opencode, OPENTEAM_TOOL=claude или OPENTEAM_TOOL=skill"
  fi
  if profile_in opencode "$LOCKED"; then mark_opencode=" (установлен)"; fi
  if profile_in claude "$LOCKED"; then mark_claude=" (установлен)"; fi
  if profile_in skill "$LOCKED"; then mark_skill=" (установлен)"; fi
  {
    if [ -n "$LOCKED" ]; then
      printf '%s\n' "${BOLD}OpenTeam уже установлен. Выберите инструмент:${RESET} установленный набор будет восстановлен, другой — добавлен"
    else
      printf '%s\n' "${BOLD}Для какого инструмента установить OpenTeam?${RESET}"
    fi
    printf '  0) Выход\n'
    printf '  1) OpenCode%s\n' "$mark_opencode"
    printf '  2) Claude Code%s\n' "$mark_claude"
    printf '  3) Agent Skill%s\n' "$mark_skill"
  } >/dev/tty
  while :; do
    printf 'Ваш выбор [0-3]: ' >/dev/tty
    IFS= read -r answer </dev/tty || die "ввод прерван"
    case "$(trim "$answer")" in
      1) profile_add opencode; return 0 ;;
      2) profile_add claude; return 0 ;;
      3) profile_add skill; return 0 ;;
      0) info "Выход, ничего не изменено."; exit 0 ;;
      *) printf 'Введите 1, 2, 3 или 0.\n' >/dev/tty ;;
    esac
  done
}

command -v git >/dev/null 2>&1 || die "git не найден в PATH"

[ -d "$TARGET_DIR" ] || die "каталог установки не существует: $TARGET_DIR"
TARGET_DIR=$(cd "$TARGET_DIR" && pwd)

WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/openteam.XXXXXX")
cleanup() { rm -rf "$WORK_DIR"; }
trap cleanup EXIT INT TERM

REPO_DIR="$WORK_DIR/repo"
LOCK_PATH="$TARGET_DIR/$LOCK_NAME"

OLD_HASH=""
OLD_FILES=()
FOUND_DIRS=""
if [ -f "$LOCK_PATH" ]; then
  while IFS= read -r raw_line || [ -n "$raw_line" ]; do
    line=$(trim "$raw_line")
    while [ "${#line}" -gt 1 ] && [ "${line%/}" != "$line" ]; do
      line="${line%/}"
    done
    case "$line" in
      "" | \#*) continue ;;
    esac
    if [ -z "$OLD_HASH" ]; then
      case "$line" in
        *[!0-9a-f]*) die "некорректный хеш коммита в $LOCK_NAME: $line" ;;
      esac
      [ "${#line}" -ge 7 ] || die "слишком короткий хеш коммита в $LOCK_NAME: $line"
      OLD_HASH="$line"
      continue
    fi
    validate_path "$line" "$LOCK_NAME"
    OLD_FILES+=("$line")
  done <"$LOCK_PATH"
  [ -n "$OLD_HASH" ] || die "$LOCK_NAME пуст или повреждён: $LOCK_PATH"
fi

REQUESTED=""
if [ -n "$TOOL_ENV" ]; then
  case "$(printf '%s' "$TOOL_ENV" | tr '[:upper:]' '[:lower:]')" in
    opencode) REQUESTED="opencode" ;;
    claude) REQUESTED="claude" ;;
    skill) REQUESTED="skill" ;;
    *) die "неизвестное значение OPENTEAM_TOOL: $TOOL_ENV (допустимо: opencode, claude, skill)" ;;
  esac
fi

# Установленные наборы определяются по файлам из lock (старые lock содержат
# только файлы .opencode/). К ним добавляется набор из OPENTEAM_TOOL или из
# меню; при обновлении без lock — по каталогам наборов.
LOCKED=""
if [ "${#OLD_FILES[@]}" -gt 0 ]; then
  for path in "${OLD_FILES[@]}"; do
    profile=$(path_profile "$path")
    [ -z "$profile" ] || { profile_in "$profile" "$LOCKED" || LOCKED="${LOCKED:+$LOCKED }$profile"; }
  done
fi
SELECTED="$LOCKED"

if [ -n "$REQUESTED" ]; then
  profile_add "$REQUESTED"
elif [ -z "$LOCKED" ]; then
  if [ "$MODE" = "update" ]; then
    for p in opencode claude skill; do
      [ -d "$TARGET_DIR/$(profile_dir "$p")" ] && FOUND_DIRS="${FOUND_DIRS:+$FOUND_DIRS }$p"
    done
    # Каталог .claude есть почти в любом проекте Claude Code, поэтому
    # однозначным считается только случай ровно одного каталога.
    case "${FOUND_DIRS:-}" in
      opencode | claude | skill) profile_add "$FOUND_DIRS" ;;
    esac
  fi
  [ -n "$SELECTED" ] || prompt_profile 1
elif [ "$MODE" = "install" ]; then
  # Повторная установка: можно добавить другой набор. Без терминала
  # просто восстанавливаются установленные наборы.
  prompt_profile 0
fi

NEW_SETS=""
for p in $SELECTED; do
  profile_in "$p" "$LOCKED" || NEW_SETS="${NEW_SETS:+$NEW_SETS }$p"
done
for p in $SELECTED; do
  if profile_in "$p" "$NEW_SETS" && [ -n "$LOCKED" ]; then
    info "Добавляю набор: ${BOLD}$(profile_title "$p")${RESET}"
  else
    info "Набор: ${BOLD}$(profile_title "$p")${RESET}"
  fi
done

info "Клонирую ${DIM}${REPO_URL}${RESET}${REF:+ (${REF})}"
# stdin перенаправлен, потому что при запуске через `curl | bash`
# он занят самим скриптом.
if [ -n "$REF" ]; then
  clone_args=(--branch "$REF")
else
  clone_args=()
fi
if ! git clone --quiet ${clone_args[@]+"${clone_args[@]}"} -- "$REPO_URL" "$REPO_DIR" </dev/null; then
  die "не удалось склонировать $REPO_URL${REF:+ (ref: $REF)}"
fi

LATEST_HASH=$(git -C "$REPO_DIR" rev-parse HEAD)

# Старая версия могла быть установлена из другой ветки или тега: подтягиваем
# коммит, чтобы сравнить локальные файлы с исходной версией.
if [ -n "$OLD_HASH" ] && ! git -C "$REPO_DIR" cat-file -e "$OLD_HASH^{commit}" 2>/dev/null; then
  git -C "$REPO_DIR" fetch --quiet origin "$OLD_HASH" </dev/null 2>/dev/null || true
fi

# Версия для установки: без lock — последняя, с lock — зафиксированная в нём.
DESIRED_HASH="$LATEST_HASH"
if [ -n "$OLD_HASH" ] && [ "$MODE" = "install" ] && [ "$FORCE" != "1" ]; then
  DESIRED_HASH="$OLD_HASH"
fi

if [ "$(git -C "$REPO_DIR" rev-parse HEAD)" != "$DESIRED_HASH" ]; then
  if ! git -C "$REPO_DIR" checkout --quiet --detach "$DESIRED_HASH" </dev/null 2>/dev/null; then
    git -C "$REPO_DIR" fetch --quiet origin "$DESIRED_HASH" </dev/null 2>/dev/null \
      || die "не удалось получить коммит $DESIRED_HASH из $REPO_URL"
    git -C "$REPO_DIR" checkout --quiet --detach FETCH_HEAD </dev/null \
      || die "не удалось переключиться на коммит $DESIRED_HASH"
  fi
fi

MANIFEST="$REPO_DIR/$MANIFEST_NAME"
[ -f "$MANIFEST" ] || die "в репозитории нет манифеста $MANIFEST_NAME (коммит $DESIRED_HASH)"

MANIFEST_FILES=()
while IFS= read -r raw_line || [ -n "$raw_line" ]; do
  line=$(trim "$raw_line")
  while [ "${#line}" -gt 1 ] && [ "${line%/}" != "$line" ]; do
    line="${line%/}"
  done
  case "$line" in
    "" | \#*) continue ;;
  esac
  validate_path "$line" "$MANIFEST_NAME"
  [ -f "$REPO_DIR/$line" ] || die "в манифесте $MANIFEST_NAME указан не файл: $line"
  MANIFEST_FILES+=("$line")
done <"$MANIFEST"

[ "${#MANIFEST_FILES[@]}" -gt 0 ] || die "манифест $MANIFEST_NAME пуст"

# В установку попадают общие файлы и файлы выбранного набора.
FILES=()
PRESENT=""
for path in "${MANIFEST_FILES[@]}"; do
  profile=$(path_profile "$path")
  if [ -z "$profile" ]; then
    FILES+=("$path")
  elif profile_in "$profile" "$SELECTED"; then
    FILES+=("$path")
    profile_in "$profile" "$PRESENT" || PRESENT="${PRESENT:+$PRESENT }$profile"
  fi
done
for p in $SELECTED; do
  if ! profile_in "$p" "$PRESENT"; then
    hint=""
    if [ "$DESIRED_HASH" != "$LATEST_HASH" ] && profile_in "$p" "$NEW_SETS"; then
      hint="; чтобы добавить набор с обновлением версии, запустите update.sh с OPENTEAM_TOOL=$p"
    fi
    die "в манифесте $MANIFEST_NAME (коммит $DESIRED_HASH) нет файлов для набора $(profile_title "$p")$hint"
  fi
done

OVERWRITE=0
if [ -z "$OLD_HASH" ] || [ "$DESIRED_HASH" != "$OLD_HASH" ] || [ "$FORCE" = "1" ]; then
  OVERWRITE=1
fi

if [ -n "$OLD_HASH" ] && [ "$DESIRED_HASH" = "$OLD_HASH" ]; then
  info "Версия ${DIM}${DESIRED_HASH:0:12}${RESET} уже установлена"
fi
info "Устанавливаю в ${DIM}${TARGET_DIR}${RESET} (коммит ${DIM}${DESIRED_HASH:0:12}${RESET})"

written=0
updated=0
unchanged=0
for path in "${FILES[@]}"; do
  destination="$TARGET_DIR/$path"
  existed=0
  [ -e "$destination" ] && existed=1
  if [ -d "$destination" ]; then
    die "по пути $path в проекте находится каталог, а должен быть файл"
  fi
  # Файлы набора, которого не было в lock, ставятся как при первой установке:
  # существующие перезаписываются после предупреждения.
  fresh=0
  profile=$(path_profile "$path")
  if [ -n "$OLD_HASH" ] && [ -n "$profile" ] && ! profile_in "$profile" "$LOCKED"; then
    fresh=1
  fi
  if [ "$existed" = "1" ] && [ "$OVERWRITE" != "1" ] && [ "$fresh" != "1" ]; then
    unchanged=$((unchanged + 1))
    continue
  fi
  if [ "$existed" = "1" ]; then
    if [ "$fresh" = "1" ]; then
      warn "перезаписываю существующий файл: $path"
    elif [ -n "$OLD_HASH" ] && ! file_matches_commit "$path"; then
      warn "перезаписываю локальные изменения: $path"
    elif [ -z "$OLD_HASH" ]; then
      warn "перезаписываю существующий файл: $path"
    fi
  fi
  write_file "$path"
  if [ "$existed" = "1" ]; then
    updated=$((updated + 1))
  else
    written=$((written + 1))
  fi
  printf '  %s+%s %s\n' "$GREEN" "$RESET" "$path"
done

removed=0
kept=0
if [ "$OVERWRITE" = "1" ] && [ "${#OLD_FILES[@]}" -gt 0 ]; then
  for path in "${OLD_FILES[@]}"; do
    list_contains "$path" ${FILES[@]+"${FILES[@]}"} && continue
    # Удаляем только обычные файлы и симлинки: каталоги не трогаем.
    if [ ! -f "$TARGET_DIR/$path" ] && [ ! -L "$TARGET_DIR/$path" ]; then
      continue
    fi
    if [ -n "$OLD_HASH" ] && ! file_matches_commit "$path"; then
      warn "файл изменён локально, оставляю: $path"
      kept=$((kept + 1))
      continue
    fi
    rm -f -- "$TARGET_DIR/$path"
    prune_empty_dirs "$path"
    removed=$((removed + 1))
    printf '  %s-%s %s\n' "$RED" "$RESET" "$path"
  done
fi

# lock пишется атомарно: сначала во временный файл рядом, потом mv.
{
  printf '%s\n' "$DESIRED_HASH"
  for path in "${FILES[@]}"; do
    printf '%s\n' "$path"
  done
} >"$LOCK_PATH.tmp"
mv -f -- "$LOCK_PATH.tmp" "$LOCK_PATH"

summary="записано: $written, обновлено: $updated, без изменений: $unchanged"
if [ "$removed" -gt 0 ]; then
  summary="$summary, удалено: $removed"
fi
if [ "$kept" -gt 0 ]; then
  summary="$summary, оставлено локальных: $kept"
fi
info "${GREEN}Готово.${RESET} $summary."
info "Версия записана в ${DIM}${LOCK_NAME}${RESET}: ${DESIRED_HASH:0:12}"
TOOLS_LABEL=""
for p in $SELECTED; do
  [ "$p" != "skill" ] || continue
  TOOLS_LABEL="${TOOLS_LABEL:+$TOOLS_LABEL, }$(profile_title "$p")"
done
if [ -n "$TOOLS_LABEL" ]; then
  info "Откройте $TOOLS_LABEL в ${DIM}${TARGET_DIR}${RESET} и проверьте команду /team-work."
fi
if profile_in skill "$SELECTED"; then
  info "Откройте ${DIM}${TARGET_DIR}${RESET} в агенте с поддержкой Agent Skills и активируйте скилл team-work."
fi

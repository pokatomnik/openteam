"""Общий каркас тестов install.sh и update.sh.

Тесты используют только стандартную библиотеку Python и ничего не
устанавливают в пользовательские проекты: каталог tests/ не входит в манифест.

Каждый тест работает во временном каталоге с собственным «апстримом» —
git-репозиторием, который заменяет GitHub через OPENTEAM_REPO. Сеть не нужна.
"""

import os
import pty
import re
import select
import shutil
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
INSTALL = REPO_ROOT / "install.sh"
UPDATE = REPO_ROOT / "update.sh"

# Версию bash можно подменить, чтобы проверить совместимость со старым bash 3.2
# из macOS: OPENTEAM_TEST_BASH=/bin/bash.
BASH = os.environ.get("OPENTEAM_TEST_BASH", "bash")

PROMPT = "Ваш выбор [0-3]: "
ANSI = re.compile(r"\x1b\[[0-9;]*m")

# Файлы «апстрима» по умолчанию повторяют раскладку настоящего репозитория.
DEFAULT_FILES = {
    ".opencode/agents/alpha.md": "opencode alpha v1\n",
    ".opencode/agents/beta.md": "opencode beta v1\n",
    ".opencode/commands/team-work.md": "opencode command v1\n",
    ".claude/agents/alpha.md": "claude alpha v1\n",
    ".claude/agents/beta.md": "claude beta v1\n",
    ".claude/commands/team-work.md": "claude command v1\n",
}
OPENCODE_FILES = [p for p in DEFAULT_FILES if p.startswith(".opencode/")]
CLAUDE_FILES = [p for p in DEFAULT_FILES if p.startswith(".claude/")]


def strip_ansi(text):
    return ANSI.sub("", text).replace("\r", "")


class Result:
    def __init__(self, returncode, stdout="", stderr=""):
        self.rc = returncode
        self.stdout = stdout
        self.stderr = stderr

    @property
    def text(self):
        return strip_ansi(self.stdout + self.stderr)

    def __repr__(self):
        return f"<rc={self.rc}\n{self.text}>"


class Upstream:
    """Временный git-репозиторий с манифестом .openteam."""

    GIT_ENV = {
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
    }

    def __init__(self, path, files=None, manifest=None):
        self.path = Path(path)
        self.path.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        # Позволяет запрашивать по хешу коммиты, недостижимые из ветки по умолчанию.
        self.git("config", "uploadpack.allowAnySHA1InWant", "true")
        files = dict(DEFAULT_FILES if files is None else files)
        self.commit(files, manifest=manifest, message="initial")

    def git(self, *args):
        env = {**os.environ, **self.GIT_ENV}
        out = subprocess.run(
            ["git", *args],
            cwd=self.path,
            env=env,
            check=True,
            capture_output=True,
            text=True,
        )
        return out.stdout.strip()

    def head(self):
        return self.git("rev-parse", "HEAD")

    def commit(self, changes, manifest="auto", message="change"):
        """changes: путь -> содержимое, None удаляет файл.

        manifest: "auto" — собрать список из всех файлов под .opencode/ и
        .claude/ плюс общих, None — оставить как есть, список строк — записать
        как есть (строка записывается без изменений).
        """
        for rel, content in changes.items():
            target = self.path / rel
            if content is None:
                if target.exists():
                    target.unlink()
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        if manifest == "auto" or (
            manifest is None and not (self.path / ".openteam").exists()
        ):
            manifest = self._auto_manifest()
        if isinstance(manifest, list):
            (self.path / ".openteam").write_text(
                "\n".join(manifest) + "\n", encoding="utf-8"
            )
        elif isinstance(manifest, str) and manifest != "auto":
            (self.path / ".openteam").write_text(manifest, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.head()

    def _auto_manifest(self):
        paths = []
        for p in sorted(self.path.rglob("*")):
            rel = p.relative_to(self.path).as_posix()
            if p.is_file() and not rel.startswith(".git/") and rel != ".openteam":
                paths.append(rel)
        # В манифесте сначала OpenCode, затем Claude Code, затем общие файлы.
        order = {".opencode": 0, ".claude": 1}
        paths.sort(key=lambda r: (order.get(r.split("/")[0], 2), r))
        return ["# тестовый манифест", ""] + paths

    def set_manifest(self, lines, message="manifest"):
        return self.commit({}, manifest=lines, message=message)


class ScriptTestCase(unittest.TestCase):
    """Базовый класс: временный каталог, апстрим и проект."""

    maxDiff = None

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix="openteam-test.")
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(os.path.realpath(self._tmp.name))
        self.src = Upstream(self.tmp / "upstream")
        self.project = self.tmp / "my project"  # пробел в пути — тоже проверка
        self.project.mkdir()
        (self.tmp / "home").mkdir()

    # ---------- запуск скриптов ----------

    def env(self, **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith("OPENTEAM_")}
        env.update(Upstream.GIT_ENV)
        env.update(
            {
                "HOME": str(self.tmp / "home"),
                "OPENTEAM_REPO": str(self.src.path),
                "OPENTEAM_TARGET": str(self.project),
                "NO_COLOR": "1",
            }
        )
        for key, value in extra.items():
            if value is None:
                env.pop(key, None)
            else:
                env[key] = value
        return env

    def run_script(self, script, args=(), **env):
        """Без терминала: новая сессия лишает процесс управляющего tty."""
        proc = subprocess.run(
            [BASH, str(script), *args],
            cwd=self.tmp,
            env=self.env(**env),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            start_new_session=True,
            timeout=120,
        )
        return Result(proc.returncode, proc.stdout, proc.stderr)

    def install(self, *args, tool=None, **env):
        if tool:
            env["OPENTEAM_TOOL"] = tool
        return self.run_script(INSTALL, args, **env)

    def update(self, *args, tool=None, **env):
        env.setdefault("OPENTEAM_INSTALLER", str(INSTALL))
        if tool:
            env["OPENTEAM_TOOL"] = tool
        return self.run_script(UPDATE, args, **env)

    def run_pty(self, script, answers, via_stdin=False, args=(), **env):
        """Запуск в настоящем терминале; на каждое приглашение шлёт ответ.

        Ответ "\\x04" — конец ввода (Ctrl-D). via_stdin=True имитирует
        `curl | bash`: скрипт подаётся в stdin, а терминал остаётся
        доступным только через /dev/tty.
        """
        answers = list(answers)
        full_env = self.env(**env)
        if via_stdin:
            cmd = ["/bin/sh", "-c", f'cat "{script}" | {BASH} -s -- "$@"', "sh", *args]
        else:
            cmd = [BASH, str(script), *args]
        pid, fd = pty.fork()
        if pid == 0:  # потомок
            try:
                os.chdir(self.tmp)
                os.execvpe(cmd[0], cmd, full_env)
            finally:
                os._exit(127)
        out = b""
        prompts_answered = 0
        deadline = time.time() + 60
        status = None
        while time.time() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.2)
            if ready:
                try:
                    chunk = os.read(fd, 65536)
                except OSError:
                    chunk = b""
                if chunk:
                    out += chunk
                    seen = out.decode(errors="replace").count(PROMPT)
                    while prompts_answered < seen and answers:
                        answer = answers.pop(0)
                        os.write(
                            fd,
                            b"\x04" if answer == "\x04" else (answer + "\n").encode(),
                        )
                        prompts_answered += 1
                    continue
            done, st = os.waitpid(pid, os.WNOHANG)
            if done:
                status = st
                break
        if status is None:
            os.kill(pid, 9)
            _, status = os.waitpid(pid, 0)
            self.fail(
                "процесс не завершился за 60 с:\n"
                + strip_ansi(out.decode(errors="replace"))
            )
        os.close(fd)
        result = Result(os.waitstatus_to_exitcode(status), out.decode(errors="replace"))
        result.unanswered = answers
        return result

    def install_pty(self, answers, **kw):
        return self.run_pty(INSTALL, answers, **kw)

    def update_pty(self, answers, **kw):
        kw.setdefault("OPENTEAM_INSTALLER", str(INSTALL))
        return self.run_pty(UPDATE, answers, **kw)

    # ---------- проверки ----------

    def tree(self, root=None):
        root = Path(root or self.project)
        return sorted(
            p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()
        )

    def read(self, rel):
        return (self.project / rel).read_text(encoding="utf-8")

    def write(self, rel, content):
        target = self.project / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

    def lock(self):
        lines = (
            (self.project / ".openteam.lock").read_text(encoding="utf-8").split("\n")
        )
        self.assertEqual(lines[-1], "", "lock должен заканчиваться переводом строки")
        return lines[0], lines[1:-1]

    def lock_hash(self):
        return self.lock()[0]

    def lock_files(self):
        return self.lock()[1]

    def installed_files(self):
        return [p for p in self.tree() if p != ".openteam.lock"]

    def assertOk(self, result):
        self.assertEqual(result.rc, 0, result.text)

    def assertFails(self, result, message=None):
        self.assertNotEqual(result.rc, 0, result.text)
        if message:
            self.assertIn(message, result.text)

    def assertProjectEmpty(self):
        self.assertEqual(self.tree(), [])

    def assertSameFiles(self, actual, expected):
        self.assertEqual(sorted(actual), sorted(expected))


def copy_tree(src, dst, exclude=(".git",)):
    """Копирует рабочее дерево без служебных каталогов."""
    src, dst = Path(src), Path(dst)
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if any(part in exclude for part in rel.parts):
            continue
        target = dst / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)

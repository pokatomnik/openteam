"""Тесты install.sh: установка, меню, повторный запуск, совместимость, ошибки."""

import shutil
import subprocess
import unittest

from harness import (
    BASH,
    CLAUDE_FILES,
    DEFAULT_FILES,
    INSTALL,
    OPENCODE_FILES,
    ScriptTestCase,
)

TOOLS = {"opencode": OPENCODE_FILES, "claude": CLAUDE_FILES}


class FreshInstallTests(ScriptTestCase):
    def test_installs_only_the_chosen_set(self):
        for tool, expected in TOOLS.items():
            with self.subTest(tool=tool):
                self.setUp()
                res = self.install(tool=tool)
                self.assertOk(res)
                self.assertSameFiles(self.installed_files(), expected)

    def test_file_contents_match_upstream(self):
        self.assertOk(self.install(tool="claude"))
        for path in CLAUDE_FILES:
            self.assertEqual(self.read(path), DEFAULT_FILES[path])

    def test_lock_format(self):
        self.assertOk(self.install(tool="opencode"))
        first, files = self.lock()
        self.assertRegex(first, r"^[0-9a-f]{40}$")
        self.assertEqual(first, self.src.head())
        self.assertEqual(files, OPENCODE_FILES)
        self.assertNotIn(".openteam.lock.tmp", self.tree())

    def test_manifest_is_not_copied_to_project(self):
        self.assertOk(self.install(tool="opencode"))
        self.assertNotIn(".openteam", self.tree())

    def test_tool_value_is_case_insensitive(self):
        self.assertOk(self.install(tool="OpenCode"))
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_unknown_tool_value_is_rejected(self):
        res = self.install(tool="vim")
        self.assertFails(res, "неизвестное значение OPENTEAM_TOOL")
        self.assertProjectEmpty()

    def test_without_terminal_and_tool_it_fails_without_changes(self):
        res = self.install()
        self.assertFails(res, "OPENTEAM_TOOL")
        self.assertProjectEmpty()

    def test_common_files_are_installed_with_any_set(self):
        for tool, expected in TOOLS.items():
            with self.subTest(tool=tool):
                self.setUp()
                self.src.commit({"docs/common.md": "shared\n"})
                self.assertOk(self.install(tool=tool))
                self.assertSameFiles(
                    self.installed_files(), expected + ["docs/common.md"]
                )
                self.assertIn("docs/common.md", self.lock_files())

    def test_set_missing_from_manifest_is_an_error(self):
        self.src.set_manifest(OPENCODE_FILES)
        res = self.install(tool="claude")
        self.assertFails(res, "нет файлов для набора Claude Code")
        self.assertProjectEmpty()

    def test_unrelated_project_files_are_untouched(self):
        self.write(".opencode/mine.md", "mine\n")
        self.write("src/app.py", "print(1)\n")
        self.write(".claude/settings.json", "{}\n")
        self.assertOk(self.install(tool="opencode"))
        self.assertEqual(self.read(".opencode/mine.md"), "mine\n")
        self.assertEqual(self.read("src/app.py"), "print(1)\n")
        self.assertEqual(self.read(".claude/settings.json"), "{}\n")
        self.assertNotIn(".claude/agents/alpha.md", self.tree())

    def test_first_install_overwrites_existing_manifest_files_with_warning(self):
        self.write(".opencode/agents/alpha.md", "MINE\n")
        res = self.install(tool="opencode")
        self.assertOk(res)
        self.assertIn(
            "перезаписываю существующий файл: .opencode/agents/alpha.md", res.text
        )
        self.assertEqual(
            self.read(".opencode/agents/alpha.md"),
            DEFAULT_FILES[".opencode/agents/alpha.md"],
        )

    def test_directory_in_place_of_a_file_is_an_error(self):
        (self.project / ".opencode/agents/alpha.md").mkdir(parents=True)
        res = self.install(tool="opencode")
        self.assertFails(res, "находится каталог")

    def test_target_directory_must_exist(self):
        res = self.install(OPENTEAM_TARGET=str(self.tmp / "nope"), tool="opencode")
        self.assertFails(res, "каталог установки не существует")

    def test_target_with_spaces(self):
        target = self.tmp / "dir with  spaces"
        target.mkdir()
        res = self.install(OPENTEAM_TARGET=str(target), tool="claude")
        self.assertOk(res)
        self.assertTrue((target / ".claude/agents/alpha.md").is_file())

    def test_ref_selects_branch_and_tag(self):
        for ref in ("release", "v1"):
            with self.subTest(ref=ref):
                self.setUp()
                self.src.git("checkout", "-q", "-b", "release")
                head = self.src.commit({".opencode/agents/alpha.md": "release\n"})
                self.src.git("tag", "v1")
                self.src.git("checkout", "-q", "main")
                self.assertOk(self.install(tool="opencode", OPENTEAM_REF=ref))
                self.assertEqual(self.read(".opencode/agents/alpha.md"), "release\n")
                self.assertEqual(self.lock_hash(), head)

    def test_unknown_ref_is_an_error(self):
        res = self.install(tool="opencode", OPENTEAM_REF="nope")
        self.assertFails(res, "не удалось склонировать")
        self.assertProjectEmpty()

    def test_unreachable_repository_is_an_error(self):
        res = self.install(
            tool="opencode", OPENTEAM_REPO=str(self.tmp / "missing-repo")
        )
        self.assertFails(res, "не удалось склонировать")

    def test_missing_git_is_an_error(self):
        empty_path = self.tmp / "emptybin"
        empty_path.mkdir()
        bash = shutil.which(BASH)
        self.assertIsNotNone(bash)
        proc = subprocess.run(
            [bash, str(INSTALL)],
            env={**self.env(OPENTEAM_TOOL="opencode"), "PATH": str(empty_path)},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            cwd=self.tmp,
        )
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("git не найден", proc.stderr)

    def test_default_target_is_current_directory(self):
        env = self.env(OPENTEAM_TOOL="opencode", OPENTEAM_TARGET=None)
        proc = subprocess.run(
            [BASH, str(INSTALL)],
            env=env,
            cwd=self.project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            start_new_session=True,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)


class CliTests(ScriptTestCase):
    def test_help(self):
        res = self.install("--help")
        self.assertOk(res)
        for needle in ("Использование", "OPENTEAM_TOOL", "OPENTEAM_FORCE", "--update"):
            self.assertIn(needle, res.text)
        self.assertProjectEmpty()

    def test_unknown_argument_exits_with_2(self):
        res = self.install("--bogus")
        self.assertEqual(res.rc, 2, res.text)
        self.assertIn("неизвестный аргумент", res.text)

    def test_explicit_install_flag(self):
        self.assertOk(self.install("--install", tool="claude"))
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_update_flag_without_lock_behaves_like_install(self):
        self.assertOk(self.install("--update", tool="claude"))
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)


class MenuTests(ScriptTestCase):
    def test_choices_map_to_sets(self):
        for answer, expected in (("1", OPENCODE_FILES), ("2", CLAUDE_FILES)):
            with self.subTest(answer=answer):
                self.setUp()
                res = self.install_pty([answer])
                self.assertOk(res)
                self.assertSameFiles(self.installed_files(), expected)

    def test_menu_layout_has_exit_first(self):
        res = self.install_pty(["0"])
        text = res.text
        self.assertLess(text.index("0) Выход"), text.index("1) OpenCode"))
        self.assertLess(text.index("1) OpenCode"), text.index("2) Claude Code"))
        self.assertLess(text.index("2) Claude Code"), text.index("3) Agent Skill"))
        self.assertNotIn("(установлен)", text)

    def test_zero_exits_without_changes(self):
        res = self.install_pty(["0"])
        self.assertOk(res)
        self.assertProjectEmpty()

    def test_invalid_input_is_asked_again(self):
        res = self.install_pty(["x", "9", "", "00", "2"])
        self.assertOk(res)
        self.assertEqual(res.text.count("Введите 1, 2, 3 или 0."), 4)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_surrounding_spaces_are_ignored(self):
        res = self.install_pty(["  1  "])
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_end_of_input_is_an_error(self):
        res = self.install_pty(["\x04"])
        self.assertFails(res, "ввод прерван")
        self.assertProjectEmpty()

    def test_menu_works_when_script_comes_through_stdin(self):
        # Имитация `curl ... | bash`: stdin занят скриптом, ответ читается из /dev/tty.
        res = self.install_pty(["2"], via_stdin=True)
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_env_tool_skips_the_menu(self):
        res = self.install_pty([], OPENTEAM_TOOL="claude")
        self.assertOk(res)
        self.assertNotIn("Ваш выбор", res.text)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)


class ReinstallTests(ScriptTestCase):
    def setUp(self):
        super().setUp()
        self.assertOk(self.install(tool="opencode"))
        self.pinned = self.lock_hash()

    def test_reinstall_restores_missing_and_keeps_local_edits(self):
        self.write(".opencode/agents/beta.md", "LOCAL\n")
        (self.project / ".opencode/commands/team-work.md").unlink()
        res = self.install()
        self.assertOk(res)
        self.assertEqual(self.read(".opencode/agents/beta.md"), "LOCAL\n")
        self.assertEqual(
            self.read(".opencode/commands/team-work.md"),
            DEFAULT_FILES[".opencode/commands/team-work.md"],
        )
        self.assertIn("уже установлена", res.text)

    def test_reinstall_uses_the_pinned_commit(self):
        self.src.commit(
            {
                ".opencode/agents/alpha.md": "v2\n",
                ".opencode/commands/team-work.md": "v2\n",
            }
        )
        (self.project / ".opencode/commands/team-work.md").unlink()
        (self.project / ".opencode/agents/alpha.md").unlink()
        self.assertOk(self.install())
        self.assertEqual(self.lock_hash(), self.pinned)
        self.assertEqual(
            self.read(".opencode/agents/alpha.md"),
            DEFAULT_FILES[".opencode/agents/alpha.md"],
        )
        self.assertEqual(
            self.read(".opencode/commands/team-work.md"),
            DEFAULT_FILES[".opencode/commands/team-work.md"],
        )

    def test_reinstall_never_prompts_without_a_terminal(self):
        res = self.install()
        self.assertOk(res)
        self.assertNotIn("Ваш выбор", res.text)

    def test_force_moves_to_latest_and_overwrites_with_warning(self):
        self.src.commit({".opencode/agents/alpha.md": "v2\n"})
        self.write(".opencode/agents/beta.md", "LOCAL\n")
        res = self.install(OPENTEAM_FORCE="1")
        self.assertOk(res)
        self.assertEqual(self.lock_hash(), self.src.head())
        self.assertEqual(self.read(".opencode/agents/alpha.md"), "v2\n")
        self.assertEqual(
            self.read(".opencode/agents/beta.md"),
            DEFAULT_FILES[".opencode/agents/beta.md"],
        )
        self.assertIn(
            "перезаписываю локальные изменения: .opencode/agents/beta.md", res.text
        )

    def test_reinstall_with_the_same_tool_in_env_changes_nothing_else(self):
        before = (self.project / ".openteam.lock").read_text()
        self.assertOk(self.install(tool="opencode"))
        self.assertEqual((self.project / ".openteam.lock").read_text(), before)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_menu_marks_installed_set_and_restoring_adds_nothing(self):
        (self.project / ".opencode/agents/alpha.md").unlink()
        res = self.install_pty(["1"])
        self.assertOk(res)
        self.assertIn("1) OpenCode (установлен)", res.text)
        self.assertNotIn("2) Claude Code (установлен)", res.text)
        self.assertTrue((self.project / ".opencode/agents/alpha.md").is_file())
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)
        self.assertEqual(self.lock_files(), OPENCODE_FILES)

    def test_menu_zero_leaves_the_lock_untouched(self):
        before = (self.project / ".openteam.lock").read_text()
        res = self.install_pty(["0"])
        self.assertOk(res)
        self.assertEqual((self.project / ".openteam.lock").read_text(), before)

    def test_menu_adds_the_other_set_with_the_same_hash(self):
        self.src.commit({".claude/agents/alpha.md": "claude v2\n"})
        res = self.install_pty(["2"])
        self.assertOk(res)
        self.assertIn("Добавляю набор: Claude Code", res.text)
        self.assertEqual(self.lock_hash(), self.pinned)  # хеш не меняется
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES + CLAUDE_FILES)
        self.assertEqual(self.lock_files(), OPENCODE_FILES + CLAUDE_FILES)
        # Второй набор ставится с закреплённого коммита, а не с последнего.
        self.assertEqual(
            self.read(".claude/agents/alpha.md"),
            DEFAULT_FILES[".claude/agents/alpha.md"],
        )

    def test_env_adds_the_other_set(self):
        self.write(".opencode/agents/beta.md", "LOCAL\n")
        res = self.install(tool="claude")
        self.assertOk(res)
        self.assertEqual(self.lock_hash(), self.pinned)
        self.assertEqual(self.lock_files(), OPENCODE_FILES + CLAUDE_FILES)
        self.assertEqual(self.read(".opencode/agents/beta.md"), "LOCAL\n")

    def test_added_set_overwrites_foreign_files_with_warning(self):
        self.write(".claude/agents/alpha.md", "MINE\n")
        self.write(".claude/settings.json", "{}\n")
        res = self.install(tool="claude")
        self.assertOk(res)
        self.assertIn(
            "перезаписываю существующий файл: .claude/agents/alpha.md", res.text
        )
        self.assertEqual(
            self.read(".claude/agents/alpha.md"),
            DEFAULT_FILES[".claude/agents/alpha.md"],
        )
        self.assertEqual(self.read(".claude/settings.json"), "{}\n")

    def test_second_set_survives_further_reinstalls(self):
        self.assertOk(self.install(tool="claude"))
        (self.project / ".claude/agents/beta.md").unlink()
        self.assertOk(self.install())
        self.assertTrue((self.project / ".claude/agents/beta.md").is_file())
        self.assertEqual(self.lock_files(), OPENCODE_FILES + CLAUDE_FILES)


class ClaudeFirstTests(ScriptTestCase):
    def test_claude_first_then_opencode(self):
        self.assertOk(self.install(tool="claude"))
        pinned = self.lock_hash()
        self.assertOk(self.install_pty(["1"]))
        self.assertEqual(self.lock_hash(), pinned)
        self.assertEqual(self.lock_files(), OPENCODE_FILES + CLAUDE_FILES)


class OldFormatCompatibilityTests(ScriptTestCase):
    """Lock-файлы и манифесты прежних версий должны продолжать работать."""

    def write_lock(self, text):
        (self.project / ".openteam.lock").write_text(text, encoding="utf-8")

    def old_lock(self, hash_=None):
        return (hash_ or self.src.head()) + "\n" + "\n".join(OPENCODE_FILES) + "\n"

    def test_old_lock_is_treated_as_opencode_without_prompt(self):
        self.write_lock(self.old_lock())
        res = self.install()
        self.assertOk(res)
        self.assertNotIn("Ваш выбор", res.text)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_old_lock_update_stays_opencode_even_with_foreign_claude_dir(self):
        self.write_lock(self.old_lock())
        self.write(".claude/settings.json", "{}\n")
        self.src.commit({".opencode/agents/alpha.md": "v2\n"})
        res = self.update()
        self.assertOk(res)
        self.assertEqual(self.read(".opencode/agents/alpha.md"), "v2\n")
        self.assertSameFiles(
            self.installed_files(), OPENCODE_FILES + [".claude/settings.json"]
        )
        self.assertEqual(self.lock_files(), OPENCODE_FILES)

    def test_old_manifest_without_claude_files_still_installs(self):
        self.src.set_manifest(OPENCODE_FILES)
        self.assertOk(self.install(tool="opencode"))
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_lock_with_comments_blank_lines_and_spaces(self):
        text = f"# комментарий\n\n  {self.src.head()}  \n\n# ещё\n" + "".join(
            f"  {p}  \n" for p in OPENCODE_FILES
        )
        self.write_lock(text)
        self.assertOk(self.install())
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_lock_without_trailing_newline(self):
        self.write_lock(self.old_lock().rstrip("\n"))
        self.assertOk(self.install())
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_lock_with_crlf_line_endings(self):
        self.write_lock(self.old_lock().replace("\n", "\r\n"))
        self.assertOk(self.install())
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_lock_with_abbreviated_hash(self):
        self.write_lock(self.old_lock(self.src.head()[:10]))
        self.assertOk(self.install())
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_manifest_with_comments_blank_lines_and_padding(self):
        self.src.set_manifest(
            [
                "# заголовок",
                "",
                "   # с отступом",
                "",
                "  .opencode/agents/alpha.md  ",
                ".opencode/agents/beta.md\t",
                ".opencode/commands/team-work.md",
            ]
        )
        self.assertOk(self.install(tool="opencode"))
        self.assertEqual(self.lock_files(), OPENCODE_FILES)

    def test_manifest_with_crlf_line_endings(self):
        text = "# c\r\n" + "\r\n".join(OPENCODE_FILES) + "\r\n"
        self.src.commit({}, manifest=text)
        self.assertOk(self.install(tool="opencode"))
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_manifest_without_trailing_newline(self):
        self.src.commit({}, manifest="\n".join(OPENCODE_FILES))
        self.assertOk(self.install(tool="opencode"))
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)


class BrokenLockTests(ScriptTestCase):
    def check(self, text, message):
        (self.project / ".openteam.lock").write_text(text, encoding="utf-8")
        res = self.install(tool="opencode")
        self.assertFails(res, message)
        self.assertEqual(self.installed_files(), [])

    def test_non_hex_hash(self):
        self.check("not-a-hash\n.opencode/agents/alpha.md\n", "некорректный хеш")

    def test_uppercase_hash_is_rejected(self):
        self.check(self.src.head().upper() + "\n", "некорректный хеш")

    def test_too_short_hash(self):
        self.check("abc123\n", "слишком короткий хеш")

    def test_empty_lock(self):
        self.check("", "пуст или повреждён")

    def test_comment_only_lock(self):
        self.check("# nothing\n\n", "пуст или повреждён")

    def test_path_outside_project(self):
        self.check(self.src.head() + "\n../evil\n", "выходит за пределы")

    def test_absolute_path(self):
        self.check(self.src.head() + "\n/etc/passwd\n", "абсолютный путь")

    def test_unknown_commit(self):
        self.check(
            "0123456789abcdef0123456789abcdef01234567\n.opencode/agents/alpha.md\n",
            "не удалось получить коммит",
        )


class BrokenManifestTests(ScriptTestCase):
    """Любая ошибка манифеста обнаруживается до изменения проекта."""

    def check(self, lines, message):
        self.src.set_manifest(lines)
        res = self.install(tool="opencode")
        self.assertFails(res, message)
        self.assertProjectEmpty()

    def test_missing_file(self):
        self.check([OPENCODE_FILES[0], ".opencode/agents/missing.md"], "указан не файл")

    def test_directory_entry(self):
        self.check([OPENCODE_FILES[0], ".opencode/agents"], "указан не файл")

    def test_directory_entry_with_trailing_slash(self):
        self.check([OPENCODE_FILES[0], ".opencode/agents/"], "указан не файл")

    def test_current_directory(self):
        self.check([OPENCODE_FILES[0], "."], "каталог")

    def test_absolute_path(self):
        self.check([OPENCODE_FILES[0], "/etc/passwd"], "абсолютный путь")

    def test_parent_directory_traversal(self):
        for entry in ("../outside", "a/../../outside", ".opencode/.."):
            with self.subTest(entry=entry):
                self.check([OPENCODE_FILES[0], entry], "за пределы проекта")

    def test_lock_file_cannot_be_installed(self):
        self.check([OPENCODE_FILES[0], ".openteam.lock"], "не может устанавливаться")

    def test_manifest_cannot_install_itself(self):
        self.check([OPENCODE_FILES[0], ".openteam"], "не может устанавливаться")

    def test_empty_manifest(self):
        self.check([], "пуст")

    def test_comment_only_manifest(self):
        self.check(["# только комментарий", ""], "пуст")

    def test_missing_manifest(self):
        self.src.git("rm", "-q", ".openteam")
        self.src.git("commit", "-q", "-m", "drop manifest")
        res = self.install(tool="opencode")
        self.assertFails(res, "нет манифеста")
        self.assertProjectEmpty()


if __name__ == "__main__":
    unittest.main()

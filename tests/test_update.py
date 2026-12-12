"""Тесты update.sh и режима --update: обновление, удаление, определение набора."""

import re
import shutil
import unittest

from harness import (
    CLAUDE_FILES, DEFAULT_FILES, INSTALL, OPENCODE_FILES, UPDATE, ScriptTestCase,
)

ALPHA = ".opencode/agents/alpha.md"
BETA = ".opencode/agents/beta.md"
CMD = ".opencode/commands/team-work.md"


class UpdateTests(ScriptTestCase):
    def setUp(self):
        super().setUp()
        self.assertOk(self.install(tool="opencode"))
        self.first = self.lock_hash()

    def test_update_moves_to_the_latest_commit(self):
        head = self.src.commit({ALPHA: "v2\n"})
        res = self.update()
        self.assertOk(res)
        self.assertEqual(self.lock_hash(), head)
        self.assertNotEqual(head, self.first)
        self.assertEqual(self.read(ALPHA), "v2\n")
        self.assertEqual(self.lock_files(), OPENCODE_FILES)

    def test_update_overwrites_every_file_of_the_new_version(self):
        self.src.commit({ALPHA: "v2\n", BETA: "v2\n", CMD: "v2\n"})
        res = self.update()
        self.assertOk(res)
        self.assertRegex(res.text, r"обновлено: 3")
        for path in OPENCODE_FILES:
            self.assertEqual(self.read(path), "v2\n")

    def test_update_overwrites_local_edits_with_warning(self):
        self.src.commit({ALPHA: "v2\n"})
        self.write(BETA, "LOCAL\n")
        res = self.update()
        self.assertOk(res)
        self.assertIn(f"перезаписываю локальные изменения: {BETA}", res.text)
        self.assertNotIn(f"перезаписываю локальные изменения: {ALPHA}", res.text)
        self.assertEqual(self.read(BETA), DEFAULT_FILES[BETA])

    def test_update_flag_of_install_script_is_equivalent(self):
        head = self.src.commit({ALPHA: "v2\n"})
        self.assertOk(self.install("--update"))
        self.assertEqual(self.lock_hash(), head)

    def test_same_version_keeps_local_edits(self):
        self.write(BETA, "LOCAL\n")
        res = self.update()
        self.assertOk(res)
        self.assertIn("уже установлена", res.text)
        self.assertEqual(self.read(BETA), "LOCAL\n")
        self.assertEqual(self.lock_hash(), self.first)

    def test_force_overwrites_even_without_a_new_version(self):
        self.write(BETA, "LOCAL\n")
        res = self.update(OPENTEAM_FORCE="1")
        self.assertOk(res)
        self.assertEqual(self.read(BETA), DEFAULT_FILES[BETA])

    def test_file_added_upstream_is_written_and_locked(self):
        self.src.commit({".opencode/agents/gamma.md": "gamma\n"})
        self.assertOk(self.update())
        self.assertEqual(self.read(".opencode/agents/gamma.md"), "gamma\n")
        self.assertIn(".opencode/agents/gamma.md", self.lock_files())

    def test_new_upstream_file_replaces_an_existing_local_one_with_warning(self):
        self.write(".opencode/agents/gamma.md", "MINE\n")
        self.src.commit({".opencode/agents/gamma.md": "gamma\n"})
        res = self.update()
        self.assertOk(res)
        # Файла не было в установленном коммите, поэтому он считается изменённым.
        self.assertRegex(res.text, r"перезаписываю [^\n]*: \.opencode/agents/gamma\.md")
        self.assertEqual(self.read(".opencode/agents/gamma.md"), "gamma\n")

    def test_removed_pristine_file_is_deleted_and_unlocked(self):
        self.src.commit({BETA: None})
        res = self.update()
        self.assertOk(res)
        self.assertNotIn(BETA, self.tree())
        self.assertNotIn(BETA, self.lock_files())
        self.assertRegex(res.text, r"удалено: 1")

    def test_removed_locally_modified_file_is_kept_with_warning(self):
        self.src.commit({BETA: None})
        self.write(BETA, "LOCAL\n")
        res = self.update()
        self.assertOk(res)
        self.assertIn(f"файл изменён локально, оставляю: {BETA}", res.text)
        self.assertEqual(self.read(BETA), "LOCAL\n")
        self.assertNotIn(BETA, self.lock_files())

    def test_empty_directory_is_pruned_after_removal(self):
        self.src.commit({CMD: None})
        self.assertOk(self.update())
        self.assertFalse((self.project / ".opencode/commands").exists())
        self.assertTrue((self.project / ".opencode/agents").is_dir())

    def test_directory_with_user_files_is_not_removed(self):
        self.write(".opencode/commands/mine.md", "mine\n")
        self.src.commit({CMD: None})
        self.assertOk(self.update())
        self.assertFalse((self.project / CMD).exists())
        self.assertEqual(self.read(".opencode/commands/mine.md"), "mine\n")

    def test_directory_in_place_of_a_removed_file_is_left_alone(self):
        self.src.commit({BETA: None})
        (self.project / BETA).unlink()
        (self.project / BETA).mkdir()
        (self.project / BETA / "keep.txt").write_text("x")
        res = self.update()
        self.assertOk(res)
        self.assertEqual((self.project / BETA / "keep.txt").read_text(), "x")

    def test_already_missing_removed_file_is_not_an_error(self):
        self.src.commit({BETA: None})
        (self.project / BETA).unlink()
        self.assertOk(self.update())

    def test_unrelated_files_survive_update(self):
        self.write(".opencode/mine.md", "mine\n")
        self.write("src/app.py", "x\n")
        self.src.commit({ALPHA: "v2\n"})
        self.assertOk(self.update())
        self.assertEqual(self.read(".opencode/mine.md"), "mine\n")
        self.assertEqual(self.read("src/app.py"), "x\n")

    def test_broken_new_manifest_changes_nothing(self):
        before = {p: self.read(p) for p in OPENCODE_FILES}
        lock_before = (self.project / ".openteam.lock").read_text()
        self.src.set_manifest(OPENCODE_FILES + [".opencode/agents/missing.md"])
        res = self.update()
        self.assertFails(res, "указан не файл")
        self.assertEqual({p: self.read(p) for p in OPENCODE_FILES}, before)
        self.assertEqual((self.project / ".openteam.lock").read_text(), lock_before)

    def test_lock_is_written_atomically(self):
        self.src.commit({ALPHA: "v2\n"})
        self.assertOk(self.update())
        self.assertNotIn(".openteam.lock.tmp", self.tree())

    def test_update_when_installed_commit_is_gone_from_upstream_history(self):
        # Установленный коммит больше не достижим в апстриме: скрипт запрашивает
        # его по хешу, чтобы отличить локальные правки от исходной версии.
        self.src.commit({ALPHA: "v2\n"})
        self.assertOk(self.update())
        installed = self.lock_hash()
        self.src.git("reset", "-q", "--hard", self.first)  # коммит installed потерян
        self.src.commit({".opencode/agents/gamma.md": "gamma\n"})
        self.assertEqual(self.src.git("branch", "--contains", installed), "")
        self.write(BETA, "LOCAL\n")
        res = self.update()
        self.assertOk(res)
        # BETA изменён относительно установленной версии, ALPHA совпадает с ней.
        self.assertIn(f"перезаписываю локальные изменения: {BETA}", res.text)
        self.assertNotIn(f"перезаписываю локальные изменения: {ALPHA}", res.text)
        self.assertEqual(self.read(ALPHA), DEFAULT_FILES[ALPHA])

    def test_update_from_a_different_ref(self):
        self.src.git("checkout", "-q", "-b", "next")
        head = self.src.commit({ALPHA: "next\n"})
        self.src.git("checkout", "-q", "main")
        res = self.update(OPENTEAM_REF="next")
        self.assertOk(res)
        self.assertEqual(self.lock_hash(), head)
        self.assertEqual(self.read(ALPHA), "next\n")


class UpdateSetSelectionTests(ScriptTestCase):
    def test_update_touches_only_the_installed_set(self):
        self.assertOk(self.install(tool="claude"))
        self.src.commit({".claude/agents/alpha.md": "v2\n", ALPHA: "v2\n"})
        self.assertOk(self.update())
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)
        self.assertEqual(self.read(".claude/agents/alpha.md"), "v2\n")
        self.assertFalse((self.project / ".opencode").exists())

    def test_update_updates_every_set_in_the_lock(self):
        self.assertOk(self.install(tool="opencode"))
        self.assertOk(self.install(tool="claude"))
        head = self.src.commit({ALPHA: "v2\n", ".claude/agents/alpha.md": "v2\n"})
        self.assertOk(self.update())
        self.assertEqual(self.lock_hash(), head)
        self.assertEqual(self.read(ALPHA), "v2\n")
        self.assertEqual(self.read(".claude/agents/alpha.md"), "v2\n")
        self.assertEqual(self.lock_files(), OPENCODE_FILES + CLAUDE_FILES)

    def test_update_with_tool_adds_a_set_at_the_latest_version(self):
        self.assertOk(self.install(tool="opencode"))
        head = self.src.commit({ALPHA: "v2\n", ".claude/agents/alpha.md": "claude v2\n"})
        self.assertOk(self.update(tool="claude"))
        self.assertEqual(self.lock_hash(), head)
        self.assertEqual(self.read(".claude/agents/alpha.md"), "claude v2\n")
        self.assertEqual(self.read(ALPHA), "v2\n")

    def test_lock_wins_over_directories(self):
        self.assertOk(self.install(tool="claude"))
        self.write(".opencode/mine.md", "mine\n")  # посторонний каталог .opencode
        self.assertOk(self.update())  # не должно быть вопроса и ошибки
        self.assertSameFiles(
            self.installed_files(), CLAUDE_FILES + [".opencode/mine.md"]
        )

    def test_update_with_a_lock_never_prompts(self):
        self.assertOk(self.install(tool="opencode"))
        res = self.update_pty([])
        self.assertOk(res)
        self.assertNotIn("Ваш выбор", res.text)


class UpdateWithoutLockTests(ScriptTestCase):
    def test_only_opencode_directory_selects_opencode(self):
        (self.project / ".opencode").mkdir()
        res = self.update()
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_only_claude_directory_selects_claude(self):
        (self.project / ".claude").mkdir()
        res = self.update()
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_both_directories_need_an_answer(self):
        (self.project / ".opencode").mkdir()
        (self.project / ".claude").mkdir()
        res = self.update()
        self.assertFails(res, "OPENTEAM_TOOL")
        self.assertProjectEmpty()

    def test_no_directories_need_an_answer(self):
        res = self.update()
        self.assertFails(res, "OPENTEAM_TOOL")
        self.assertProjectEmpty()

    def test_menu_is_shown_even_though_update_closes_stdin(self):
        (self.project / ".opencode").mkdir()
        (self.project / ".claude").mkdir()
        res = self.update_pty(["2"])
        self.assertOk(res)
        self.assertIn("Ваш выбор", res.text)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_menu_with_no_directories(self):
        res = self.update_pty(["1"])
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_menu_exit_changes_nothing(self):
        res = self.update_pty(["0"])
        self.assertOk(res)
        self.assertProjectEmpty()

    def test_tool_variable_wins_over_directories(self):
        (self.project / ".opencode").mkdir()
        res = self.update(tool="claude")
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    def test_behaves_like_first_install_and_overwrites_with_warning(self):
        (self.project / ".claude/agents").mkdir(parents=True)
        self.write(".claude/agents/alpha.md", "MINE\n")
        res = self.update()
        self.assertOk(res)
        self.assertIn("перезаписываю существующий файл: .claude/agents/alpha.md", res.text)
        self.assertEqual(self.read(".claude/agents/alpha.md"), DEFAULT_FILES[".claude/agents/alpha.md"])
        self.assertEqual(self.lock_hash(), self.src.head())


class UpdateScriptTests(ScriptTestCase):
    """Особенности update.sh: скачивание установщика и передача окружения."""

    def test_local_installer_variable(self):
        res = self.run_script(UPDATE, [], OPENTEAM_INSTALLER=str(INSTALL), OPENTEAM_TOOL="opencode")
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), OPENCODE_FILES)

    def test_missing_local_installer(self):
        res = self.run_script(UPDATE, [], OPENTEAM_INSTALLER=str(self.tmp / "nope.sh"))
        self.assertFails(res, "не удалось прочитать")

    @unittest.skipUnless(shutil.which("curl"), "нужен curl")
    def test_installer_downloaded_by_url(self):
        url = INSTALL.as_uri()
        res = self.run_script(UPDATE, [], OPENTEAM_INSTALLER_URL=url, OPENTEAM_TOOL="claude")
        self.assertOk(res)
        self.assertSameFiles(self.installed_files(), CLAUDE_FILES)

    @unittest.skipUnless(shutil.which("curl"), "нужен curl")
    def test_broken_installer_url(self):
        res = self.run_script(UPDATE, [], OPENTEAM_INSTALLER_URL=(self.tmp / "nope.sh").as_uri())
        self.assertFails(res, "не удалось скачать")

    @unittest.skipUnless(shutil.which("curl"), "нужен curl")
    def test_non_github_repository_requires_explicit_installer_url(self):
        res = self.run_script(UPDATE, [], OPENTEAM_TOOL="opencode")
        self.assertFails(res, "OPENTEAM_INSTALLER_URL")
        self.assertProjectEmpty()

    def test_update_script_takes_no_arguments_and_always_updates(self):
        self.assertOk(self.install(tool="opencode"))
        head = self.src.commit({ALPHA: "v2\n"})
        self.assertOk(self.run_script(UPDATE, [], OPENTEAM_INSTALLER=str(INSTALL)))
        self.assertEqual(self.lock_hash(), head)

    def test_environment_is_passed_to_the_installer(self):
        self.assertOk(self.install(tool="opencode"))
        self.src.git("checkout", "-q", "-b", "next")
        head = self.src.commit({ALPHA: "next\n"})
        self.src.git("checkout", "-q", "main")
        other = self.tmp / "other project"
        other.mkdir()
        res = self.run_script(
            UPDATE, [], OPENTEAM_INSTALLER=str(INSTALL), OPENTEAM_REF="next",
            OPENTEAM_TARGET=str(other), OPENTEAM_TOOL="opencode",
        )
        self.assertOk(res)
        self.assertEqual((other / ALPHA).read_text(), "next\n")
        self.assertEqual((other / ".openteam.lock").read_text().split("\n")[0], head)


if __name__ == "__main__":
    unittest.main()

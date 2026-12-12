"""Проверки самого репозитория: манифест, синхронность наборов, реальная установка."""

import re
import subprocess
import unittest

from harness import (
    BASH, INSTALL, REPO_ROOT, UPDATE, ScriptTestCase, Upstream, copy_tree,
)

SETS = {"opencode": ".opencode/", "claude": ".claude/"}
READ_ONLY_ROLES = {"architect", "business-analyst"}


def read_manifest():
    entries = []
    for raw in (REPO_ROOT / ".openteam").read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#"):
            entries.append(line)
    return entries


def split_frontmatter(path):
    text = path.read_text(encoding="utf-8")
    match = re.match(r"^---\n(.*?)\n---\n(.*)$", text, re.S)
    assert match, f"нет frontmatter: {path}"
    fields = {}
    for line in match.group(1).splitlines():
        key, _, value = line.partition(":")
        fields[key.strip()] = value.strip()
    return fields, match.group(2)


def headings(path):
    return [l for l in path.read_text(encoding="utf-8").splitlines() if l.startswith("#")]


class ManifestTests(unittest.TestCase):
    def test_entries_are_valid_unique_files(self):
        entries = read_manifest()
        self.assertTrue(entries)
        self.assertEqual(len(entries), len(set(entries)), "дубликаты в манифесте")
        for entry in entries:
            with self.subTest(entry=entry):
                self.assertFalse(entry.startswith("/"))
                self.assertNotIn("..", entry.split("/"))
                self.assertFalse(entry.endswith("/"))
                self.assertTrue((REPO_ROOT / entry).is_file(), "в манифесте указан не файл")
                self.assertNotIn(entry, (".openteam", ".openteam.lock"))

    def test_manifest_matches_the_files_of_both_sets(self):
        on_disk = set()
        for prefix in SETS.values():
            root = REPO_ROOT / prefix.rstrip("/")
            for path in root.rglob("*"):
                if path.is_file():
                    on_disk.add(path.relative_to(REPO_ROOT).as_posix())
        self.assertEqual(
            on_disk, set(read_manifest()),
            "файлы в .opencode/ и .claude/ должны совпадать со списком в .openteam",
        )

    def test_every_entry_belongs_to_a_known_set(self):
        for entry in read_manifest():
            with self.subTest(entry=entry):
                self.assertTrue(any(entry.startswith(p) for p in SETS.values()))

    def test_scripts_are_not_in_the_manifest_and_tests_are_not_installed(self):
        for entry in read_manifest():
            self.assertFalse(entry.startswith(("tests/", ".github/")))
            self.assertNotIn(entry, ("install.sh", "update.sh"))


class PromptSyncTests(unittest.TestCase):
    """Правило из AGENTS.md: два набора промптов не должны разъезжаться."""

    OPENCODE = REPO_ROOT / ".opencode"
    CLAUDE = REPO_ROOT / ".claude"

    def roles(self, root):
        return sorted(p.stem for p in (root / "agents").glob("*.md"))

    def test_same_roles_except_the_tech_lead(self):
        opencode_roles = [r for r in self.roles(self.OPENCODE) if r != "techlead"]
        self.assertEqual(opencode_roles, self.roles(self.CLAUDE))
        self.assertIn("techlead", self.roles(self.OPENCODE))

    def test_role_bodies_are_identical(self):
        for role in self.roles(self.CLAUDE):
            with self.subTest(role=role):
                _, body_a = split_frontmatter(self.OPENCODE / "agents" / f"{role}.md")
                _, body_b = split_frontmatter(self.CLAUDE / "agents" / f"{role}.md")
                self.assertEqual(body_a, body_b)

    def test_claude_frontmatter(self):
        for role in self.roles(self.CLAUDE):
            with self.subTest(role=role):
                fields, _ = split_frontmatter(self.CLAUDE / "agents" / f"{role}.md")
                self.assertEqual(fields.get("name"), role)
                self.assertTrue(fields.get("description"))
                self.assertNotIn("model", fields, "модель задаёт техлид при запуске")
                if role in READ_ONLY_ROLES:
                    tools = {t.strip() for t in fields["tools"].split(",")}
                    self.assertTrue(tools)
                    self.assertFalse(tools & {"Write", "Edit", "Bash", "NotebookEdit"})
                else:
                    self.assertNotIn("tools", fields)

    def test_opencode_frontmatter(self):
        for role in self.roles(self.OPENCODE):
            with self.subTest(role=role):
                fields, _ = split_frontmatter(self.OPENCODE / "agents" / f"{role}.md")
                self.assertEqual(fields.get("mode"), "primary" if role == "techlead" else "subagent")
                self.assertTrue(fields.get("description"))

    def test_tech_lead_sections_match(self):
        self.assertEqual(
            headings(self.OPENCODE / "agents" / "techlead.md"),
            headings(self.CLAUDE / "commands" / "team-work.md"),
        )

    def test_process_stages_are_the_same_after_model_selection(self):
        def process(path):
            text = path.read_text(encoding="utf-8")
            return text[text.index("## 1. Постановка и артефакты"):]
        a = process(self.OPENCODE / "agents" / "techlead.md")
        b = process(self.CLAUDE / "commands" / "team-work.md")
        # Допустимы только правки терминов инструмента: количество строк и
        # нумерация этапов совпадают.
        self.assertEqual(len(a.splitlines()), len(b.splitlines()))
        self.assertEqual(
            [l[:3] for l in a.splitlines()], [l[:3] for l in b.splitlines()],
        )

    def test_command_files_exist_for_both_tools(self):
        self.assertTrue((self.OPENCODE / "commands" / "team-work.md").is_file())
        fields, body = split_frontmatter(self.CLAUDE / "commands" / "team-work.md")
        self.assertTrue(fields.get("description"))
        self.assertIn("$ARGUMENTS", body)
        opencode_fields, opencode_body = split_frontmatter(self.OPENCODE / "commands" / "team-work.md")
        self.assertEqual(opencode_fields.get("agent"), "techlead")
        self.assertIn("$ARGUMENTS", opencode_body)

    def test_no_tool_specific_terms_leak_across(self):
        claude_files = list((self.CLAUDE).rglob("*.md"))
        opencode_files = list((self.OPENCODE).rglob("*.md"))
        for path in claude_files:
            text = path.read_text(encoding="utf-8")
            for term in ("opencode", "switchModel", "sessionID", "провайдер/модель"):
                with self.subTest(file=path.name, term=term):
                    self.assertNotIn(term.lower(), text.lower())
        for path in opencode_files:
            text = path.read_text(encoding="utf-8")
            for term in ("SendMessage", "AskUserQuestion", "subagent_type"):
                with self.subTest(file=path.name, term=term):
                    self.assertNotIn(term, text)


class ScriptSyntaxTests(unittest.TestCase):
    def test_bash_syntax(self):
        for script in (INSTALL, UPDATE):
            with self.subTest(script=script.name):
                proc = subprocess.run([BASH, "-n", str(script)], capture_output=True, text=True)
                self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_scripts_are_executable_and_have_shebang(self):
        for script in (INSTALL, UPDATE):
            with self.subTest(script=script.name):
                self.assertTrue(script.read_text(encoding="utf-8").startswith("#!/usr/bin/env bash\n"))
                self.assertTrue(script.stat().st_mode & 0o111, "нет бита исполнения")


class RealRepositoryCycleTests(ScriptTestCase):
    """Полный цикл на настоящих файлах репозитория: установка, добавление, обновление."""

    def setUp(self):
        super().setUp()
        self.src = Upstream(self.tmp / "real-upstream", files={})
        copy_tree(REPO_ROOT, self.src.path, exclude=(".git", "__pycache__"))
        self.src.commit({}, manifest=None, message="real files")
        self.manifest = read_manifest()

    def expected(self, *tools):
        prefixes = tuple(SETS[t] for t in tools)
        return [p for p in self.manifest if p.startswith(prefixes)]

    def test_each_set_installs_exactly_its_manifest_files(self):
        for tool in SETS:
            with self.subTest(tool=tool):
                self.setUp()
                self.assertOk(self.install(tool=tool))
                self.assertSameFiles(self.installed_files(), self.expected(tool))
                self.assertEqual(self.lock_files(), self.expected(tool))
                for path in self.expected(tool):
                    self.assertEqual(self.read(path), (REPO_ROOT / path).read_text(encoding="utf-8"))

    def test_install_both_then_update_cycle(self):
        self.assertOk(self.install(tool="opencode"))
        self.assertOk(self.install_pty(["2"]))
        self.assertEqual(self.lock_files(), self.expected("opencode", "claude"))
        first = self.lock_hash()
        # Обновление без новой версии ничего не меняет.
        self.assertOk(self.update())
        self.assertEqual(self.lock_hash(), first)
        # Новая версия промпта доезжает в оба набора.
        changes = {p: "updated\n" for p in self.manifest if p.endswith("qa.md")}
        head = self.src.commit(changes, manifest=None)
        self.assertOk(self.update())
        self.assertEqual(self.lock_hash(), head)
        for path in changes:
            self.assertEqual(self.read(path), "updated\n")
        self.assertEqual(self.lock_files(), self.expected("opencode", "claude"))

    def test_full_cycle_with_removal(self):
        self.assertOk(self.install(tool="claude"))
        victim = ".claude/agents/ui-developer.md"
        self.src.commit({victim: None}, manifest=[m for m in self.manifest if m != victim])
        self.assertOk(self.update())
        self.assertNotIn(victim, self.tree())
        self.assertNotIn(victim, self.lock_files())
        self.assertTrue((self.project / ".claude/agents").is_dir())


if __name__ == "__main__":
    unittest.main()

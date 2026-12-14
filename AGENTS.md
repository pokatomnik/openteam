# Repository Guidelines

## Team workflow

- This workspace contains OpenCode (`.opencode/`) and Claude Code (`.claude/`) configurations, a portable skill (`.agents/skills/team-work/`), and the distribution scripts `install.sh` and `update.sh`. There is no application to build. The scripts have a test suite in `tests/` (see Testing).
- OpenCode: open this directory as the OpenCode location. `/team-work` is defined in `.opencode/commands/team-work.md`; it selects the `techlead` primary agent and forwards the arguments as free text. `.opencode/agents/techlead.md` governs model selection, delegation, and approval; role-specific rules live in `.opencode/agents/<role>.md`.
- Claude Code: open this directory with `claude`. Commands cannot select an agent there, so `/team-work` in `.claude/commands/team-work.md` contains the tech lead prompt itself; roles live in `.claude/agents/<role>.md`.
- Zed Agent: `.agents/skills/team-work/SKILL.md` is the entry point; the main agent reads `roles/techlead.md` and passes each subagent's role in its launch message. The skill is installed from `.openteam` as the `skill` set.
- For each new team task, supply the task text or a Jira key/link plus both a strong and a cheap model. OpenCode takes `provider/model` or `provider/model#variant`; Claude Code takes an alias (`opus`, `sonnet`, `haiku`, `fable`) or `alias#effort`; Zed uses exact native model IDs. There are no defaults for either model.
- Keep the two sets in sync. The role bodies in `.opencode/agents/<role>.md` and `.claude/agents/<role>.md` must stay identical below the frontmatter, and everything in `.claude/commands/team-work.md` from the section "1. Постановка и артефакты" onward must match `.opencode/agents/techlead.md` except for tool-specific wording (subagent calls, session continuation, models/effort). Only frontmatter, the input/model-selection/subagent-launch sections of the tech lead prompt, and tool-specific terms may differ. Keep the portable `roles/` in sync too: its six subagent prompts match the OpenCode bodies, and its tech lead stages from "1. Постановка и артефакты" onward match OpenCode. Change all affected versions in the same commit.
- The tech lead writes only `.my/tasks/<task_id>/PLAN.md` and `REPORT.md`, relative to the project root. Implementation requires explicit approval of the current plan; an existing plan file does not establish approval.
- Acceptance order: author runs unit tests without external I/O → fresh `developer` session independently reviews the subtask (including UI) → `qa` verifies it manually → read-only `architect` reviews the integrated diff after QA passes. Send fixes back to the original implementer and repeat the applicable checks. Write the report after the architect passes the final version.

## Distribution scripts

- `install.sh` and `update.sh` are the public entry points for every user project, and they are piped directly into `bash` from GitHub. Their behavior is a contract, not an implementation detail.
- Backward compatibility is mandatory. Never break: the `.openteam` manifest format (one file path per line, `#` comments and blank lines ignored, files only), the `.openteam.lock` format (first line is the full commit hash, then the installed file paths), the CLI flags (`--install`, `--update`, `--help`), and the environment variables (`OPENTEAM_REPO`, `OPENTEAM_REF`, `OPENTEAM_TARGET`, `OPENTEAM_FORCE`, `OPENTEAM_INSTALLER`, `OPENTEAM_INSTALLER_URL`, `OPENTEAM_TOOL`).
- Lock files and manifests written by older versions must keep working with newer scripts. If a format or behavior has to change, keep reading the old form and migrate it automatically; never require users to hand-edit files or reinstall from scratch.
- Tool sets are chosen per run. The manifest stays a flat list; `install.sh` assigns each path to a set by path prefix (`.opencode/` → OpenCode, `.claude/` → Claude Code, `.agents/skills/team-work/` → Agent Skill, anything else is common and always installed), and one run installs one chosen set. The lock lists the files of every installed set, still with a single commit hash. Without a lock the installer asks in a menu (0 exit, 1 OpenCode, 2 Claude Code, 3 Agent Skill) read from `/dev/tty`, because stdin is the script under `curl | bash` and `update.sh` closes it; `OPENTEAM_TOOL=opencode|claude|skill` skips the menu and is required without a terminal. With a lock, a plain reinstall in a terminal shows the same menu with installed sets marked: choosing an installed set only restores missing files, choosing another adds its files from the locked commit (hash unchanged, lock extended; existing files at its manifest paths are overwritten after a warning, like a first install). Without a terminal a plain reinstall never prompts and only restores the installed sets; `OPENTEAM_TOOL` adds a set. Installed sets are detected from the lock paths first (old locks list only `.opencode/` files and stay OpenCode); `--update` updates every set in the lock and never prompts when a lock exists. In update mode without a lock a set is detected from exactly one existing directory among `.opencode/`, `.claude/`, and `.agents/skills/team-work/`; zero or multiple matches fall back to the menu. If the pinned commit predates a new set, use `update.sh` with `OPENTEAM_TOOL` to add it alongside the version update. Supporting another set means extending the path mapping, selection, and detection in `install.sh`, and updating the manifest, docs, and tests.
- Safety rules are part of the contract: the scripts only touch files listed in the manifest and lock, never wipe or replace whole directories, and never delete locally modified files.
- A first install without `.openteam.lock` overwrites existing files of the chosen set whose paths match the manifest, after warning. With a valid `.openteam.lock`, a plain reinstall uses the pinned commit, preserves existing files, and restores missing ones. Explicit update and `OPENTEAM_FORCE=1` retain their documented overwrite behavior.
- Keep this file and `README.md` current. Any change to the manifest, lock, flags, environment variables, or install/update semantics updates the documentation in the same commit.

## Testing

- Run `python3 -m unittest discover -s tests` from the repository root (Python 3.9+ and `git` only, no network, no third-party packages). Set `OPENTEAM_TEST_BASH=/bin/bash` on macOS to run the scripts under the system bash 3.2, which users have; both must pass.
- `tests/harness.py` builds a throwaway upstream git repository per test and points `OPENTEAM_REPO` at it. The menu is driven through a real pty, because the scripts read answers from `/dev/tty`.
- `tests/test_install.py` and `tests/test_update.py` cover the script contract: fresh install, menu, reinstall, adding a second set, old locks and manifests, broken input, update, removal, set detection and `update.sh`. `tests/test_repo.py` checks that `.openteam` matches the files on disk, that the prompt sets stay in sync and the skill links every role, and runs a full cycle on the real files.
- Any change to the scripts, manifest, lock format or install/update semantics comes with tests in the same commit. A behavior that the contract above promises must keep a test.
- CI (`.github/workflows/test.yml`) runs the suite on Linux and macOS (bash 3.2 and the bash from `PATH`). Neither `tests/` nor `.github/` is listed in `.openteam`, so they are never installed into user projects.

## Verify prompt discovery

OpenCode. From this directory, explicitly pass the location; the API otherwise uses the server’s default location rather than the shell’s current directory.

```sh
opencode api command.list --param "location[directory]=$PWD"
opencode api agent.list --param "location[directory]=$PWD"
```

Look for `team-work` in the command list and `techlead` (primary) and the configured subagents in the agent list. These checks do not start a team task.

Claude Code: start `claude` in this directory and check that `/team-work` appears in the slash-command list and that `/agents` lists `architect`, `business-analyst`, `developer`, `product-designer`, `qa` and `ui-developer`. This does not start a team task.

Zed: open this directory as a trusted worktree, select the native Zed Agent, and check that `team-work` appears in the slash-command menu. The role files are bundled resources, not separate slash commands or configured agents.

# Repository Guidelines

## OpenCode workflow

- This workspace contains OpenCode prompts and configuration plus the distribution scripts `install.sh` and `update.sh`. There is no application to build and no test suite.
- Open this directory as the OpenCode location. `/team-work` is defined in `.opencode/commands/team-work.md`; it selects the `techlead` primary agent and forwards the arguments as free text.
- For each new team task, supply the task text or a Jira key/link plus both a strong and a cheap model (`provider/model` or `provider/model#variant`). There are no defaults for either model. `.opencode/agents/techlead.md` governs model selection, delegation, and approval; role-specific rules live in `.opencode/agents/<role>.md`.
- The tech lead writes only `.my/tasks/<task_id>/PLAN.md` and `REPORT.md`, relative to the project root. Implementation requires explicit approval of the current plan; an existing plan file does not establish approval.
- Acceptance order: author runs unit tests without external I/O → fresh `developer` session independently reviews the subtask (including UI) → `qa` verifies it manually → read-only `architect` reviews the integrated diff after QA passes. Send fixes back to the original implementer and repeat the applicable checks. Write the report after the architect passes the final version.

## Distribution scripts

- `install.sh` and `update.sh` are the public entry points for every user project, and they are piped directly into `bash` from GitHub. Their behavior is a contract, not an implementation detail.
- Backward compatibility is mandatory. Never break: the `.openteam` manifest format (one file path per line, `#` comments and blank lines ignored, files only), the `.openteam.lock` format (first line is the full commit hash, then the installed file paths), the CLI flags (`--install`, `--update`, `--help`), and the environment variables (`OPENTEAM_REPO`, `OPENTEAM_REF`, `OPENTEAM_TARGET`, `OPENTEAM_FORCE`, `OPENTEAM_INSTALLER`, `OPENTEAM_INSTALLER_URL`).
- Lock files and manifests written by older versions must keep working with newer scripts. If a format or behavior has to change, keep reading the old form and migrate it automatically; never require users to hand-edit files or reinstall from scratch.
- Safety rules are part of the contract: the scripts only touch files listed in the manifest and lock, never wipe or replace whole directories, and never delete locally modified files.
- A first install without `.openteam.lock` overwrites existing files whose paths match the manifest, after warning. With a valid `.openteam.lock`, a plain reinstall uses the pinned commit, preserves existing files, and restores missing ones. Explicit update and `OPENTEAM_FORCE=1` retain their documented overwrite behavior.
- Keep this file and `README.md` current. Any change to the manifest, lock, flags, environment variables, or install/update semantics updates the documentation in the same commit.

## Verify prompt discovery

From this directory, explicitly pass the location; the API otherwise uses the server’s default location rather than the shell’s current directory.

```sh
opencode api command.list --param "location[directory]=$PWD"
opencode api agent.list --param "location[directory]=$PWD"
```

Look for `team-work` in the command list and `techlead` (primary) and the configured subagents in the agent list. These checks do not start a team task.

# Repository Guidelines

## OpenCode workflow

- This workspace contains OpenCode prompts and configuration. It has no application, dependency install step, or build/test suite.
- Open this directory as the OpenCode location. `/team-work` is defined in `.opencode/commands/team-work.md`; it selects the `techlead` primary agent and forwards the arguments as free text.
- For each new team task, supply the task text or a Jira key/link plus both a strong and a cheap model (`provider/model` or `provider/model#variant`). There are no defaults for either model. `.opencode/agents/techlead.md` governs model selection, delegation, and approval; role-specific rules live in `.opencode/agents/<role>.md`.
- The tech lead writes only `.my/tasks/<task_id>/PLAN.md` and `REPORT.md`, relative to the project root. Implementation requires explicit approval of the current plan; an existing plan file does not establish approval.
- Acceptance order: author runs unit tests without external I/O → fresh `developer` session independently reviews the subtask (including UI) → `qa` verifies it manually → read-only `architect` reviews the integrated diff after QA passes. Send fixes back to the original implementer and repeat the applicable checks. Write the report after the architect passes the final version.

## Verify prompt discovery

From this directory, explicitly pass the location; the API otherwise uses the server’s default location rather than the shell’s current directory.

```sh
opencode api command.list --param "location[directory]=$PWD"
opencode api agent.list --param "location[directory]=$PWD"
```

Look for `team-work` in the command list and `techlead` (primary) and the configured subagents in the agent list. These checks do not start a team task.

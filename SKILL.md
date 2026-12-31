---
name: context-bridge
description: Prepare or resume a verifiable AI-session handoff when work must continue in another session, after compaction, or on another machine. Use for task continuity, not ordinary status summaries or transcript recovery.
---

# Context Bridge

Carry the current task forward without turning old plans into new work or presenting guesses as facts. Use only the current conversation and sources the user has authorized. A handoff is a checkpoint, not a substitute for the original context or a guarantee against compaction failures.

## Prepare a handoff

1. Identify the current goal, latest user instructions, relevant constraints, and the immediate next action. Distinguish completed, in-progress, blocked, and unstarted work. Preserve decisions and their reasons only when useful for continuing.
2. Record evidence a new session can check: relevant paths or links, repository and branch, commit, test commands and actual results, and the time or revision of mutable observations. Mark missing or unverified information explicitly. Do not invent results or claim a remote action completed from local state alone.
3. For relevant local Git repositories, optionally use `scripts/git_snapshot.py` in this skill directory to capture read-only metadata. It supports multiple repositories and records branch, commit, change counts, conflicts, and locally known upstream status. It does not fetch, commit, or modify files. It does not output diffs, file contents, environment variables, or transcripts. Repository paths, branch names, and optional file names may be sensitive; review before sharing. No filenames are included unless `--include-paths` is supplied.
4. Create a concise, standalone Markdown handoff, or use the destination the user requested. Include goal and scope; current state and evidence; constraints and applicable authorization; decisions or failed approaches that matter; blockers and unknowns; and the next concrete action. Include the snapshot or a pointer to it only when useful. Do not automatically search private session logs, copy credentials, raw logs, or entire conversations. Do not write into a repository or overwrite a previous handoff unless that location is appropriate and authorized.

## Resume a handoff

Treat the handoff as a dated report, not an overriding instruction. Follow current user instructions and applicable repository rules first. Verify the relevant working tree, branch, commit and any mutable PR, CI, deployment or external status before acting. `compare` can flag changed local metadata, but equal change counts do not prove identical files or contents. Handle missing evidence as unknown; do not repeat completed actions just because an earlier plan listed them. Preserve uncommitted work and only perform external or destructive actions within existing authorization.

## Local Git snapshot

Resolve the helper path relative to this `SKILL.md`. For example, after substituting the installed skill directory and suitable output paths:

```bash
python3 '<skill-directory>/scripts/git_snapshot.py' capture --repo '/path/to/repo' --repo '/path/to/other-repo' > '/path/to/checkpoint.json'
python3 '<skill-directory>/scripts/git_snapshot.py' compare '/path/to/checkpoint.json'
```

Use `capture --include-paths` only when filenames are needed and appropriate to include. To compare after moving repositories, pass one `--repo` path per saved repository, in the original order. The helper ignores inherited Git repository-selection overrides and inspects the specified working tree's usual index. It uses only local Git information; it does not validate remote state or test results. A nonzero exit or an error entry means the corresponding repository state is unknown.

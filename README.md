# Context Bridge

An agent skill for handing an unfinished task to another AI session without losing the decisions, evidence, and next steps that matter.

Long-running coding sessions can lose their active task during context compaction or repeat work that has already been completed. These have been reported in the Codex issue tracker: [lost task context](https://github.com/openai/codex/issues/57608) and [completed work resurfacing as pending](https://github.com/openai/codex/issues/38931).

Context Bridge helps an agent prepare a concise handoff and recheck it when work resumes. It also includes an optional, local Git checkpoint helper. It does not prevent compaction failures or recover a conversation after its context has been lost.

## Install for Codex

Requires Git and Python 3.9 or later. Clone into your Codex skills directory:

```bash
mkdir -p ~/.codex/skills
git clone https://github.com/subinz1/context-bridge-skill.git ~/.codex/skills/context-bridge
```

Start a new Codex session to discover the skill. If the destination already exists, review your local copy before updating it; the clone command will not overwrite it. Other agents that support `SKILL.md` can use the instructions according to their own installation conventions.

## Use

Ask the agent:

> Use $context-bridge to prepare a handoff for a new session.

When resuming, give the new session the handoff and ask it to verify the current state before continuing. The skill separates completed work from pending work, keeps decisions and relevant constraints, and records test results only when there is evidence for them.

### Optional Git checkpoint

The helper reports local repository metadata as JSON. Save its output to a location appropriate for your work:

```bash
python3 ~/.codex/skills/context-bridge/scripts/git_snapshot.py capture \
  --repo /path/to/project > /path/to/checkpoint.json

python3 ~/.codex/skills/context-bridge/scripts/git_snapshot.py compare \
  /path/to/checkpoint.json
```

Repeat `--repo` to capture multiple working trees. `capture --include-paths` adds changed filenames; filenames are omitted by default. If repositories move, provide one `--repo` per saved repository to `compare`, in the original order.

The helper does not fetch, commit, or change the repository. It reports the branch, commit, local upstream information, and counts of staged, unstaged, untracked, and conflicted files. It does not include file contents, diffs, environment variables, or transcripts. It cannot verify remote CI, pull requests, or test results. Equal counts do not prove that files or their contents are unchanged.

Repository-selection environment overrides such as `GIT_DIR` and `GIT_INDEX_FILE` are ignored; the helper inspects each specified working tree and its usual index.

A checkpoint can still expose repository paths and branch names; `--include-paths` exposes filenames. Review both the checkpoint and the handoff for sensitive information before sharing them.

## Development

Run the standard-library test suite:

```bash
python3 -m unittest discover -s tests -v
```

The tests exercise clean and dirty repositories, conflicts, renames, multiple repositories, upstream divergence, detached and unborn branches, invalid checkpoints, and metadata changes.

## License

[MIT](LICENSE)

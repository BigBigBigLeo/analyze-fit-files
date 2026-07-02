# Platform Installation

The repository follows the open Agent Skills directory format: `SKILL.md` is at the package root and reusable code lives under `scripts/`.

## Local Agent Installations

Clone the repository into the directory used by your agent.

### Codex

```shell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git ~/.codex/skills/analyze-fit-files
```

### Claude Code

Personal installation:

```shell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git ~/.claude/skills/analyze-fit-files
```

For a project-only installation, clone it into `.claude/skills/analyze-fit-files` inside that project.

### Google Antigravity

Workspace installation:

```shell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git .agents/skills/analyze-fit-files
```

Antigravity also supports a global skills location. Consult its current documentation because global configuration paths may change during preview releases.

### Install the Runtime Dependency

From the installed Skill directory:

```shell
python -m pip install -r requirements.txt
python -c "import garmin_fit_sdk; print('garmin-fit-sdk ready')"
```

On systems where Python is exposed as `python3`, substitute `python3` in these commands.

## Hosted Products

### ChatGPT

Download `analyze-fit-files-skill.zip` from the latest GitHub release. In ChatGPT, open the Skills page, select **New skill**, then **Upload from your computer**. Availability depends on the account plan and workspace settings.

### claude.ai

Download the same release ZIP and upload it through **Settings > Features**. Custom Skills require a supported plan and code execution.

Hosted runtimes may block package installation or may not include `garmin-fit-sdk`. The Skill format can still be accepted while the analyzer cannot execute. For predictable FIT decoding, use a local agent or the standalone CLI.

## Standalone CLI

No agent is required:

```shell
git clone https://github.com/BigBigBigLeo/analyze-fit-files.git
cd analyze-fit-files
python -m pip install -r requirements.txt
python scripts/analyze_fit_files.py /path/to/fit-files --pretty
```

## Update

Run this inside the installed repository:

```shell
git pull --ff-only
python -m pip install -r requirements.txt
```

## Uninstall

Delete only the cloned `analyze-fit-files` Skill directory. The analyzer never stores or modifies source FIT files.

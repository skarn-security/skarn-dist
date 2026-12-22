# Deploy the Skarn guard to a Codex CLI fleet

This page pushes Skarn's real-time guard to every developer running OpenAI Codex CLI in your organization, through Codex's administrator-managed `requirements.toml`, so a user cannot turn it off. Checked against Codex CLI 0.144.1 and OpenAI's [managed configuration](https://developers.openai.com/codex/enterprise/managed-configuration) and [hooks](https://developers.openai.com/codex/hooks) documentation. Hooks are on by default in that version.

`requirements.toml` delivers the hook config, never the binary; it only names where the binary lives. So a rollout is two deployments, binary first:

1. The `skarn` binary (`skarn.exe` on Windows) at a fixed path on every machine, through your MDM package or Homebrew. A machine with the requirements file and no binary runs no guard, because the command fails open; `skarn doctor`'s `guard_conformance_codex` check reports that machine.
2. The hooks, declared under `[hooks]` in an administrator-owned `requirements.toml`.

## Files here

- [codex-requirements.audit.toml](codex-requirements.audit.toml): start here. Runs `skarn guard --agent codex --guard-mode audit`, which reports the verdict it would have given through `systemMessage` and never blocks.
- [codex-requirements.enforce.toml](codex-requirements.enforce.toml): deploy it once the audit window looks clean. Runs `--guard-mode enforce` and sets `allow_managed_hooks_only = true`, so Codex runs only administrator-managed hooks and ignores a user's own `~/.codex/hooks.json` and per-user plugin hooks. That also stops a developer's own legitimate hooks.

Both register four events: `UserPromptSubmit`, `PreToolUse` and `PermissionRequest` (each with the matcher `Bash|apply_patch|spawn_agent|mcp__.*`), and `Stop`, a turn-end advisory that reviews this machine's recent Codex sessions and never blocks.

Every command uses an absolute path, `if [ -x "__SKARN_PATH__" ]; then ...; else exit 0; fi` and its PowerShell twin in `command_windows`, never a bare `skarn`. OpenAI's hooks documentation warns that a managed policy with a relative command runs whatever exists in the workspace, so a repository could plant its own `skarn` earlier on the path.

## Substitute the binary path

The commands carry two placeholders: `__SKARN_PATH__` in `command` and `__SKARN_PATH_WINDOWS__` in `command_windows`. Replace both with your install paths as the last step of your own deployment pipeline, and do not commit a substituted copy. On macOS:

```sh
sed -i '' 's|__SKARN_PATH__|/opt/homebrew/bin/skarn|g' codex-requirements.audit.toml   # Apple silicon Homebrew
sed -i '' 's|__SKARN_PATH__|/usr/local/bin/skarn|g' codex-requirements.audit.toml       # Intel Homebrew, or an MDM install path
sed -i '' 's|__SKARN_PATH_WINDOWS__|C:\\\\Program Files\\\\skarn\\\\skarn.exe|g' codex-requirements.audit.toml
```

On Linux, drop the `''` after `-i`.

Codex's `[hooks]` table also accepts `managed_dir` and `windows_managed_dir`, which name a directory for administrator-distributed hook scripts. These files leave them out, because the guard is one binary invocation. If you want every hook command confined to one administrator-owned directory, copy the binary there, point `__SKARN_PATH__` at the copy, and add the two keys yourself.

## Step 1 - install the binary on every machine

- macOS (Jamf, Kandji, Intune): package the release `skarn` binary as a `.pkg` that installs to a fixed path.
- Windows (Intune, Group Policy): deploy `skarn.exe` to a fixed path. Codex runs Windows hook commands through the native shell from `command_windows`, not through WSL.
- Linux (Ansible, a config manager, MDM): copy the static binary to a fixed path with mode 0755.
- Small teams and test machines: `brew install skarn-security/tap/skarn`.

## Step 2 - license the machines that enforce

Audit needs no license. Enforce needs a paid tier on each machine ([README-license.md](README-license.md)). Without one the guard falls back to audit and says so in an occasional `systemMessage`.

## Step 3 - deploy the requirements file

After substitution, deliver `codex-requirements.audit.toml` as `requirements.toml` through one of these channels:

- A system file, which needs no OpenAI admin console and can be tested with `sudo` on one machine: `/etc/codex/requirements.toml` on Linux and macOS, `%ProgramData%\OpenAI\Codex\requirements.toml` on Windows.
- A macOS configuration profile from your MDM: preference domain `com.openai.codex`, with the TOML base64-encoded under the key `requirements_toml_base64`.
- The ChatGPT Enterprise admin console, which OpenAI's documentation describes as an enterprise-managed config layer delivered by a cloud config bundle. This channel is described from OpenAI's documentation only and has not been tested against a ChatGPT Enterprise workspace, so test it in yours before you rely on it.

OpenAI documents the layer order, highest first, as cloud requirements, MDM-managed preferences, system config (`/etc/codex/config.toml`), user config (`~/.codex/config.toml`) and project config (`.codex/config.toml`). A `requirements.toml` at the system, MDM or cloud layer wins over anything a user or project sets.

Hooks declared in `requirements.toml` are trusted by policy. Every other Codex hook source (a user's `~/.codex/hooks.json`, a project's `.codex/hooks.json`, a marketplace plugin) stays inert until the user approves it at Codex's "Hooks need review" prompt. OpenAI's documentation states that managed hooks from system, MDM, cloud or `requirements.toml` sources are trusted by policy and cannot be disabled from the user hook browser. Re-deploying the file, for the switch to enforce or a changed command, raises no prompt.

Deploy the audit file, let a real window accumulate, review it ([README-rollout.md](README-rollout.md), Step 4), then replace it with the enforce file.

## Step 4 - verify

On each machine, check that the binary is executable at the substituted path and `requirements.toml` is at the path above. `codex doctor` is a quick read-only check of the feature flags and config layers, but it does not list requirements-layer hooks. After a real Codex session runs a matching action, a redacted record in `~/.cache/skarn/guard-codex-audit.jsonl` proves the hook ran.

Across the fleet, query your MDM inventory for the binary and run `skarn doctor` on a sample of machines. `agent_config_codex` names `/etc/codex/requirements.toml` on a machine wired only through this file. `guard_conformance_codex` WARNs, with the fix, when enforce is declared on an unlicensed or free-tier machine, when the declared binary is missing, or when a user hook disagrees with the declared mode. To check a payload before you push it, lay it out under a staging root and run `SKARN_MANAGED_ROOT=/tmp/stage skarn doctor`; the report prints the staging root.

## Limits

- The hook proceeds when the binary is missing (the `[ -x ... ]` test), and Codex proceeds when `skarn` crashes or times out. Audit mode blocks nothing. A malformed event is different: in enforce the guard denies it in the shape of the event that fired, so a future Codex event shape that `skarn` cannot parse is blocked. `--strict` also turns a scan failure into a deny.
- Without `allow_managed_hooks_only = true`, a developer's own hooks run beside the fleet hook. The enforce file sets it.
- The file paths and the `requirements.toml` schema were checked against Codex CLI 0.144.1 and OpenAI's documentation, and `skarn doctor` reads these templates correctly through `SKARN_MANAGED_ROOT`. A live Codex session firing the requirements-layer hook from `/etc/codex/` has not been tested. Run Step 4's verification on your first pilot machine before you call the rollout ready.

`man skarn-guard` lists every Codex event, what it scans, how it blocks and whether it is wired by default.

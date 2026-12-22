# Deploy Skarn to a Windows fleet with Microsoft Intune

This page maps the rollout in [README-rollout.md](README-rollout.md) onto Intune objects: which object carries which piece, in what order, and how you tell whether a laptop is protected. It does not repeat the rollout sequence, the per-host payload formats or license distribution ([README-license.md](README-license.md)).

The Intune package it describes (the Win32 app wrapper, one platform script per host per mode, and the Remediations detection scripts) is not in this bundle; ask through the contact on https://getskarn.com for it. Everything below also applies to a package you build yourself.

Intune delivers two things separately:

- The binary, as a Win32 app. Skarn does not install itself.
- The managed hook config, as a platform script that writes the host's own managed-settings file. Intune has no settings catalog policy for these agent hosts.

No session content leaves the machine: Skarn scans locally and the guard decides locally.

## Step 0 - Intune runs scripts before apps

Intune runs platform scripts before Win32 apps, and no setting or dependency reverses that. So on Intune the hook config can land before the binary, the opposite of Step 1 in the rollout guide. The hooks fail open when `skarn.exe` is absent, so the agent runs normally, but the machine is uncovered until the binary arrives. Start the audit window's clock on binary coverage (Step 5), not on the script's deployment status.

## Step 1 - the binary as a Win32 app

`skarn.exe` is a single static binary, not an installer, so the app copies it into place and adds its directory to the machine PATH.

- Install to `%ProgramW6432%\Skarn`, not `%ProgramFiles%`. The Intune management extension can run in the 32-bit view of the environment, where `%ProgramFiles%` expands to `C:\Program Files (x86)`; `%ProgramW6432%` is `C:\Program Files` from either bitness.
- Set the install behavior to **System**. A user-context install cannot write under `Program Files` or to the machine PATH.
- Set the architecture requirement to match the binary. `skarn-x86_64-windows.exe` and `skarn-aarch64-windows.exe` are separate Intune apps.
- Use a custom detection script, not a **File** rule with **String (version)**. The released `skarn.exe` has no Windows version resource, so a version rule reports every machine as not installed. A script that compares `skarn.exe --version` with the expected version also makes an upgrade redeploy. Set **Run script as 32-bit process on 64-bit clients** to No.
- Add the PATH entry by reading the machine value with `GetValue` and `DoNotExpandEnvironmentNames`, which keeps `%SystemRoot%`-style entries unexpanded. Do not read `$env:Path`, which merges the user's PATH into what you write back, and do not use `setx`, which truncates the value at 1024 characters.
- On uninstall, leave the PATH entry. A PATH entry for a missing directory resolves to nothing, which is what a fail-open hook needs.

A machine PATH change reaches a process at its next start. Claude Code runs a hook with its own environment through `sh -c`, not a login shell, so a hook sees the PATH Claude Code started with, and a machine that received the binary mid-session picks it up after Claude Code restarts from a session that has the new PATH.

## Step 2 - the managed hook config as a platform script

Use one platform script per agent host and mode. Each writes the host's managed-settings file to the path that host reads on Windows, which is also the path `skarn doctor` reads in Step 4:

| Host | Windows managed path |
| --- | --- |
| Claude Code | `C:\Program Files\ClaudeCode\managed-settings.json`, and the `managed-settings.d\` drop-in directory beside it |
| Codex CLI | `%ProgramData%\OpenAI\Codex\requirements.toml` |
| Grok Build (formerly Cursor) | `C:\ProgramData\Cursor\hooks.json` |
| GitHub Copilot CLI | `C:\ProgramData\GitHub\Copilot\policy.d\` (every `*.json` in it is loaded) |
| Gemini CLI | `C:\ProgramData\gemini-cli\settings.json`, with `system-defaults.json` beside it as the lower-precedence defaults |
| Copilot in Code | No managed path is known; each developer runs `skarn setup --agent copilot-code`, which writes one hook file per Copilot in Code profile |

Claude Code no longer reads `C:\ProgramData\ClaudeCode\managed-settings.json`. `skarn doctor` reports a hook there but never counts it as protection; if your image still writes there, move the file.

Where a host takes a drop-in directory, use it: ship the Skarn hook as its own fragment, such as `C:\Program Files\ClaudeCode\managed-settings.d\20-skarn.json` holding only the `hooks` object, so another team's edit to the base file cannot drop it. For Codex, Cursor and Gemini the target is a whole file, so a script replaces anything your organization already deploys there; merge your own settings into the payload first.

How the script writes matters:

- Embed the payload in the script. An Intune platform script is a single file.
- Parse the payload before you move it into place. A managed-settings file the host cannot parse makes the host ignore its settings entirely, and `skarn doctor` reports it as a FAIL. Windows PowerShell 5.1 cannot parse TOML, so for Codex compare the staged bytes with the payload instead.
- Stage the file inside the destination directory under a random name, never in `%TEMP%`. The script runs as SYSTEM, and a local user can often pre-create a predictable name in SYSTEM's `%TEMP%` with an access list of their choosing; a move within one volume keeps that access list. A file created in the destination inherits its administrator-only access list.
- Write with `New-Object System.Text.UTF8Encoding($false)`. Under Windows PowerShell 5.1, which runs Intune platform scripts, `-Encoding utf8` writes a byte order mark and `utf8NoBOM` does not exist.

Platform script settings:

- **Run this script using the logged on credentials: No.** The managed paths are not user-writable, which is the point of a managed layer.
- **Run script in 64-bit PowerShell host: Yes.** The default 32-bit host expands `$env:ProgramFiles` to `C:\Program Files (x86)`, where nothing reads a payload.
- **Enforce script signature check:** your tenant's policy. If you enable it, save the script as UTF-8 without a byte order mark.

A platform script must be under 200 KB, and it runs once, not on a schedule: Intune runs it again only when the script or its assignment changes, and retries a failed script on the next three check-ins. That is why switching to enforce is a script edit, and why drift needs Step 5. Platform scripts reach only devices that are Microsoft Entra joined or hybrid joined, and never Surface Hubs or Windows in S mode.

## Step 3 - the license, machine-wide

Audit mode needs no license. Enforce needs a paid tier on each machine, and `skarn check` needs a registered license of any tier or exits 7.

Skarn looks for a license in `SKARN_LICENSE`, then `SKARN_LICENSE_FILE`, then `~/.config/skarn/license`. On a fleet, have the Win32 app drop the license at `C:\ProgramData\skarn\license` and set a machine environment variable `SKARN_LICENSE_FILE` pointing at it. One file and one variable cover every user on the machine.

This is distribution, not a tamper-proof control. A user variable outranks the machine one in that user's processes, and the guard runs in the user's session, so a developer who points their own `SKARN_LICENSE_FILE` at an empty path turns enforce into audit on their machine. `skarn doctor` reports that state: `guard_scope_<host>` WARNs on an enforce hook without a paid tier, and `guard_conformance_<host>` WARNs when the managed layer declares enforce and the machine only observes.

The first-run EULA prompt is per user and never blocks this deployment: `skarn guard` is exempt, and a non-interactive `skarn check` prints one notice on stderr and continues. Set the machine variable `SKARN_EULA_ACCEPTED=1` to remove the notice from scheduled-task logs.

## Step 4 - validate a payload before it reaches a machine

`skarn doctor` reads every managed path under a staging prefix, so you can check a payload on your own workstation. Lay it out under a staging root as it sits on a real machine, with the drive letter dropped, for example `C:\stage\Program Files\ClaudeCode\managed-settings.d\20-skarn.json`, then run:

```powershell
$env:SKARN_MANAGED_ROOT = 'C:\stage'
skarn doctor
```

Pass the root without a trailing separator. `doctor` prints the root in its header and as `managed_root` in `--json`, so a staged report cannot be mistaken for the live machine. Check these ids:

- `agent_config_<host>` reports the hook count and names the managed file. A different file means the payload is in the wrong place; a FAIL means the file is malformed and the host ignores its own settings.
- `guard_conformance_<host>` appears only when a parsed managed layer declares a Skarn hook. If it is missing, the payload was not read as declaring one.

## Step 5 - verify each machine, and remediate drift

`skarn doctor` reads no session content, opens no network connection and starts no other process, so it can run as an Intune Remediations detection script, with the platform script from Step 2 as the remediation. Remediations need the device to be Entra joined or hybrid joined and MDM enrolled on Windows Enterprise, Professional or Education, and a per-user Windows Enterprise E3 or E5, Education A3 or A5, or VDA license. Without those, use Step 4 plus the platform script's run status, and re-push on a cadence.

A detection script reports an issue with `exit 1`; any other exit code means no remediation. Output is capped at 2,048 characters, so print a verdict, not a dump. When you write one:

- Read `doctor --json` and key on the check statuses, not the process exit code: once it renders a report it exits 0 whatever the checks say. The statuses are `pass`, `warn` and `fail`; the text report prints `pass` as `ok`. Treat output you cannot parse as an issue, which covers the two refusals that print no JSON (an unknown option, exit 1, and an unresolvable home directory, exit 6).
- Run `skarn.exe` by its install path. The Intune management extension is long-lived and can hold an environment from before the PATH change.
- Parse the managed file the paired platform script writes, and require it to declare a `skarn guard` command in the mode that assignment expects. Two false passes hide here: with no managed file and no agent installed, `doctor` emits no `agent_config` check at all, and `agent_config_claude` passes when any layer carries a Skarn hook, including a developer's own `skarn setup`.
- Use one detection script per host payload and mode, keyed on that host's `agent_config_<host>` check. A WARN on another host would trigger a remediation that cannot fix it. Do not fail on WARNs: `guard_scope_<host>` and `guard_conformance_<host>` WARNs describe licensing, which a payload cannot fix.

Remediations run Once, Hourly or Daily, in device local time unless you select UTC. Daily suits a config-presence check.

## What `skarn doctor` sees beyond the file payload

Claude Code also reads managed policy from the `HKLM\SOFTWARE\Policies\ClaudeCode` and `HKCU\SOFTWARE\Policies\ClaudeCode` registry keys, which Intune can write through an ADMX-backed policy or a platform script. `skarn doctor` reads both keys as Claude Code's managed layer: a Skarn hook there counts as protection, and another vendor's hook there is reported as a WARN. It reads the `Settings` value as written and does not expand `REG_EXPAND_SZ`.

Claude Code reads one managed source and does not merge them: `HKLM` outranks the file payload from Step 2, which outranks the user-writable `HKCU` key. `doctor` applies that order and reports the losing source as inert. Only `HKLM` is administrator-controlled, so read an `HKCU` policy as a fact about the machine, not a control over it. To stage a registry payload, set `$env:SKARN_MANAGED_REGISTRY_ROOT = 'HKCU\Software\SkarnStage'`, and `doctor` reads `HKCU\Software\SkarnStage\HKLM\SOFTWARE\Policies\ClaudeCode`. Pick one delivery shape per fleet: a file-based detection and remediation pair on a registry-delivered fleet reports covered machines as drifted and writes a file the `HKLM` policy makes inert.

Two Claude Code sources outrank all of these. Server-managed settings, delivered at sign-in from the claude.ai admin console, leave a cached copy in `remote-settings.json` in the Claude Code config directory, and `doctor` reads that copy as the winning managed source. A `policyHelper` executable leaves nothing on the machine for `doctor` to read. `/status` inside Claude Code names the source that won. `skarn-doctor(1)` lists every source `doctor` reads and every one it cannot.

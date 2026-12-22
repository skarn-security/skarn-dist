# Rolling the guard out to a fleet, audit first

This is the sequence for rolling Skarn's guard out to a whole organization without breaking anyone's workflow: push audit mode everywhere, measure, then switch to enforce in waves once the audit window looks clean. It is the fleet version of `skarn setup --update --mode enforce` and `skarn guard report` on one machine. If your MDM is Microsoft Intune, read [README-intune.md](README-intune.md) beside this page: Intune runs platform scripts before Win32 apps, which reverses Step 1.

Collecting a scan artifact from each machine for a central report is a separate job, covered in [README-collection.md](README-collection.md).

The Cursor and Codex payloads are in this directory. The Claude Code, GitHub Copilot CLI, Gemini CLI and Antigravity CLI payloads that Steps 2 and 6 name are not in this bundle; see [README.md](README.md#what-this-kit-contains-and-what-it-needs).

| Host | Audit payload | Enforce payload |
|---|---|---|
| Claude Code | `claude-code-managed-settings/settings.audit.json`, or the `20-skarn.audit.json` drop-in fragment | `settings.enforce.json`, or `20-skarn.enforce.json` |
| GitHub Copilot CLI | `copilot-managed-policy/policy.audit.json` | `policy.enforce.json` |
| Grok Build (formerly Cursor) | [cursor-enterprise-hooks.audit.json](cursor-enterprise-hooks.audit.json) ([README-cursor.md](README-cursor.md)) | [cursor-enterprise-hooks.enforce.json](cursor-enterprise-hooks.enforce.json) |
| Codex CLI | [codex-requirements.audit.toml](codex-requirements.audit.toml) ([README-codex.md](README-codex.md)) | [codex-requirements.enforce.toml](codex-requirements.enforce.toml) |
| Gemini CLI | `gemini-managed-settings/settings.audit.json` | `settings.enforce.json` |
| Antigravity CLI (`agy`) | `antigravity-managed-settings/hooks.audit.json` | `hooks.enforce.json` |
| Copilot in Code (Windows) | No administrator payload. Each developer runs `skarn setup --agent copilot-code`; whether Copilot in Code reads the Copilot CLI policy directory has not been measured. On macOS setup writes the same hook file to each profile. On Copilot app `158.0.4370.33` no matching guard event was observed from the profile hook file on Windows or macOS; a folder project's `.github/hooks/skarn.json`, which `skarn setup --agent copilot --scope project` writes, ran the hook in audit mode on both. | The same, with `--mode enforce`. On Copilot app `156.0.4314.58` on Windows, Code did not run a tool the profile hook denied; on app `158.0.4370.33` a deny was not measured, and a profile hook file that does not run blocks nothing. |

## Step 1 - install the binary everywhere, first

The hook channel delivers config, never the binary. Push `skarn` to a fixed install path on every machine before you push any hook file, and confirm it landed (an MDM inventory query, or `skarn --version` fanned out) before you start Step 3's clock.

The shipped hooks fail open when the binary is absent, so a hook that arrives first only means the audit window under-counts that machine. The Antigravity CLI does so from agy 1.5.25 (measured on 1.6.1); on agy before 1.5.25 (measured on 1.1.18 and 1.1.19) a machine that had the hook and not the binary denied every matched tool call and the developer's agent stopped working, so on those builds Step 1 is a hard prerequisite.

## Step 2 - push audit mode to every machine

Deploy each host's audit payload from the table above. For Codex and Cursor, substitute `__SKARN_PATH__` first, as their READMEs describe. Audit mode logs the verdict it would have given and blocks nothing, so this step needs no license and, outside the Antigravity CLI, cannot break a workflow: a misconfiguration shows up as an empty audit log.

On Claude Code, where the fleet already deploys its own `managed-settings.json`, deploy the drop-in fragment instead of the whole file: place `20-skarn.audit.json` in the `managed-settings.d/` directory beside the existing file, named `20-skarn.json`. Claude Code merges the base file and then every fragment, concatenating hook arrays, so neither team's edit can drop the other's hook. The drop-in directory arrived in Claude Code 2.1.83. An older client ignores it while `skarn doctor` still reports the fragment as wired, so a fleet that may run an older client takes the whole file.

The Antigravity CLI has no administrator-owned settings tier. Its payload goes into each developer's own `~/.gemini/config/hooks.json`, your configuration manager has to reassert it, and `skarn doctor` does not read that host's config. Its own README covers the details; do not plan an `agy` rollout from this page alone.

Set `SKARN_IDENTITY` (who owns this deployment: an SSO subject, an admin's email, a CI principal) and `SKARN_ORG` (the team or org tag) in the environment the guard hooks inherit, or in your MDM package's environment block. Skarn does not authenticate either value, but both stamp every audit record and every baseline the fleet later accepts, so a reviewer can tell months later which rollout a record came from.

## Step 3 - let a real window accumulate

Wait days, not hours. The guard logs a record only for a flagged call, so a quiet log on day one can mean a clean fleet or a hook that never fired. `skarn guard report` suggests switching to enforce only after five or more days of activity with no denies.

## Step 4 - collect and review with `skarn guard report`

Per machine, or fanned out through your config-management tool:

```sh
skarn guard report --format json --window 7d
```

The report reads the guard's local audit log, sends nothing, and gives flagged-call counts, the audit and enforce split, top rules, latency and a recommendation: a window with no denies over five or more days gets the exact command to switch that agent to enforce, and a window with denies gets triage steps instead. The text form adds prose triage guidance; the JSON form carries the same figures and recommendation under stable field names for scripts. Collecting the JSON from every machine is your own fan-in step; Skarn has no central console for it.

The JSON form never carries the stale-hook notice that the text form shows a person at a terminal. A fleet keeps its hooks current by re-pushing the managed payload after a Skarn upgrade, and `skarn doctor`'s `guard_conformance_<agent>` check reports whether a machine's running hooks match what the managed layer declares. If a developer also runs `skarn setup --update` for their own user config, it replaces the skarn-owned entries whole, keeping only a hook timeout they set themselves (`timeout`, or `timeoutSec` on Copilot).

Every count is a count of flagged actions, never a rate over all traffic. A fleet-wide zero across 200 machines says that nothing crossed the deny threshold on those machines in that window, not that enforce mode never blocks anyone.

## Step 5 - license the machines you are about to switch

Enforce mode needs a paid tier on each machine; audit mode needs none ([README-license.md](README-license.md)). License only the machines in the next wave. An enforce hook on an unlicensed or free-tier machine falls back to audit, which is safe, but it looks the same as a machine you have not switched yet until `skarn doctor` reports it.

## Step 6 - switch to enforce by re-pushing the managed config

Switch a host by re-pushing its enforce payload from the table above through the same MDM channel as Step 2.

The whole-file enforce payloads for Claude Code and Codex also set the host's lockdown flag (`allowManagedHooksOnly` and `allow_managed_hooks_only`). With it, the host stops running hooks a person adds: their own, a repository's committed ones, and an ordinary plugin's. Skarn's hook does not need the flag, because a developer cannot edit the administrator-owned managed layer anyway; set it only if you want that exclusivity. On Claude Code the machine still runs the organization's managed hooks, hooks from plugins the organization force-enables through managed `enabledPlugins`, and SDK hooks. Cursor has no such flag ([README-cursor.md](README-cursor.md)). Gemini CLI has none either: its payloads keep `hooksConfig.enabled` on, and a developer can still disable the skarn hook by name through the merged `hooksConfig.disabled` list. The Antigravity CLI has neither a flag nor an administrator-owned file.

The Claude Code drop-in fragment `20-skarn.enforce.json` carries the hooks and no lockdown key, because it sits beside another team's policy. The skarn hooks block the same calls either way. What the fragment does not do is stop other hooks on the machine; if you want that, declare `allowManagedHooksOnly` in your own base file or fragment.

Switch in waves: a security team, a pilot group, then everyone, re-running Step 4's report on each wave before you widen it. Nothing in this kit enforces the staging; it lives in how you sequence your MDM deployment groups.

Check each wave with `skarn doctor`, on every host except the Antigravity CLI. It reads the managed layer directly: `agent_config_<agent>` names the managed file it found, and `guard_conformance_<agent>` reports enforce-declared machines that are unlicensed or on the free tier, machines where the declared binary never landed, and user hooks that disagree with the declared mode, each with the fix. To check a payload before you push it, lay it out under a staging root and run `SKARN_MANAGED_ROOT=/tmp/stage skarn doctor`.

## Step 7 - keep collecting

Keep running `skarn guard report` after the switch. Denies on enforcing events are now real blocks. Detect-only events, such as Copilot's prompt events, still record without blocking, and a Copilot `permissionRequest` deny can be overridden by a later hook on the same event.

A spike in denies after enforcing is the signal to review findings before developers learn to route around the guard. Accept a secret-bearing false positive by fingerprint (`skarn guard accept`), and tune an over-firing secret rule with a custom rule pack on the scan side (`skarn check --rules <file>`). The built-in egress detectors ask rather than block on hosts that have an ask channel (Claude Code `PreToolUse`, Copilot `preToolUse`, Cursor shell and MCP hooks), and block on the channels without one (Codex, Gemini, Cursor `preToolUse`, and the permission-decision events).

# Deploy the Skarn guard to a Grok Build (formerly Cursor) fleet

This page pushes Skarn's real-time guard to every developer running Grok Build (formerly Cursor) in your organization, through Cursor's enterprise hooks, so no user, project or team config can remove it. Checked against Cursor 3.11.13 on macOS and Cursor's [hooks](https://cursor.com/docs/hooks) and [enterprise](https://cursor.com/docs/enterprise) documentation.

Cursor's enterprise hooks deliver the hook config, never the binary, so a rollout is two deployments, binary first:

1. The `skarn` binary at a fixed path on every machine, through your MDM package or Homebrew.
2. An enterprise-managed `hooks.json` that runs `skarn guard` before matching Cursor actions, delivered as an MDM file or through the Cursor dashboard.

## Files here

- [cursor-enterprise-hooks.audit.json](cursor-enterprise-hooks.audit.json): start here. Runs `skarn guard --agent cursor --guard-mode audit`, which logs the verdict it would have given and never blocks.
- [cursor-enterprise-hooks.enforce.json](cursor-enterprise-hooks.enforce.json): push it once the audit window looks clean. Runs `--guard-mode enforce` on the same events.

Both hook five events: `beforeSubmitPrompt`, `beforeShellExecution`, `beforeMCPExecution`, `beforeReadFile` and `preToolUse`. `beforeReadFile` runs with `--strict`, because it is only useful for detecting credential-file reads under strict mode. `preToolUse` carries the matcher `Write|Delete` and judges Cursor's own file writes, edits and deletes; Cursor does not enforce ask on it, so in enforce a would-be ask there is a deny, and because Cursor sends an edit as the whole file, an edit to a file that already holds a credential is blocked until that value is accepted with `skarn guard accept`.

Every command uses an absolute binary path in the form `if [ -x "__SKARN_PATH__" ]; then ...; else exit 0; fi`, never a PATH lookup. Cursor fires hooks from the GUI app, and a GUI-launched process does not reliably inherit a login shell's PATH, so a lookup could fail silently and leave the guard off. The absolute path fails open only when the binary is really absent.

## Substitute the binary path

Replace `__SKARN_PATH__` with the path your MDM package installs to, as the last step of your own deployment pipeline. Do not commit a copy with a substituted path. On macOS:

```sh
sed -i '' 's|__SKARN_PATH__|/opt/homebrew/bin/skarn|g' cursor-enterprise-hooks.audit.json   # Apple silicon Homebrew
sed -i '' 's|__SKARN_PATH__|/usr/local/bin/skarn|g' cursor-enterprise-hooks.audit.json       # Intel Homebrew, or an MDM install path
```

On Linux, drop the `''` after `-i`.

## Step 1 - install the binary on every machine

- macOS (Jamf, Kandji, Intune): package the release `skarn` binary as a `.pkg` that installs to a fixed path, and use that path for `__SKARN_PATH__`.
- Linux and WSL (Ansible, a config manager, MDM): copy the static binary to a fixed path with mode 0755.
- Windows (Intune, Group Policy): Cursor's hook schema has no Windows-specific command field, and the POSIX `if [ -x ... ]` form may not run in your Cursor build's hook shell. Find out which shell your Windows build uses (cmd, PowerShell or a bundled POSIX shell) and adapt the command before you deploy a Windows fleet.
- Small teams and test machines: `brew install skarn-security/tap/skarn`.

## Step 2 - license the machines that enforce

Audit needs no license. Enforce needs a paid tier on each machine ([README-license.md](README-license.md)). Without one the guard falls back to audit, and Cursor's blocking events have no channel to tell the developer, so an enforce config on an unlicensed or free-tier machine says nothing about the missing tier. `skarn doctor` reports it (Step 4).

## Step 3 - push the hook

Endpoint-managed, on any Cursor plan: after substitution, deploy `cursor-enterprise-hooks.audit.json` as

- macOS: `/Library/Application Support/Cursor/hooks.json`
- Linux and WSL: `/etc/cursor/hooks.json`
- Windows: `C:\ProgramData\Cursor\hooks.json`

These paths need administrator rights to write, so a user cannot edit or remove the file.

Server-managed, on the Enterprise plan only: paste the same JSON into the Cloud Distribution hooks editor in the Cursor dashboard, and Cursor delivers it to every team member at sign-in. Team plans get only the file path above.

Cursor runs every matching hook from all four layers (Enterprise, Team, Project, User). Priority decides conflicting settings, but a developer's own `~/.cursor/hooks.json` hooks still run beside the enterprise ones, and Cursor has no flag that turns them off. The enterprise hook cannot be removed by the user; it also cannot stop the user adding hooks.

Push the audit file, let a real window accumulate, review it ([README-rollout.md](README-rollout.md), Step 4), then replace it with the enforce file.

## Step 4 - verify

On each machine, check that the binary is executable at the substituted path and the hooks file is at the path above. After a real Cursor session runs a matching action, a redacted record in `~/.cache/skarn/guard-cursor-audit.jsonl` proves the binary ran under the enterprise hook.

Across the fleet, query your MDM inventory for the binary and run `skarn doctor` on a sample of machines. `doctor` reads the enterprise-managed file as Cursor's managed layer, together with any per-user hooks: `agent_config_cursor` names the file, and `guard_conformance_cursor` reports whether the machine runs what the file declares, including a developer's own hook running a different mode. To check a payload before you push it, lay it out under a staging root and run `SKARN_MANAGED_ROOT=/tmp/stage skarn doctor`.

## Limits

- The hook fails open when the binary is missing (the `[ -x ... ]` test) and, by default, when `skarn` crashes or times out, because Cursor's `failClosed` defaults to `false`. A malformed event is different: in enforce the guard exits 2, which Cursor treats as a block, with or without `--strict`.
- To block on a crash or timeout as well, add `"failClosed": true` to the entries that matter most; Cursor names `beforeShellExecution` and `beforeMCPExecution` as the security-critical pair. The hook still proceeds when the binary is missing, so make sure the binary rollout landed first:

  ```json
  {
    "type": "command",
    "command": "if [ -x \"__SKARN_PATH__\" ]; then SKARN_GUARD_LOG=$HOME/.cache/skarn/guard-cursor-audit.jsonl \"__SKARN_PATH__\" guard --agent cursor --guard-mode enforce; else exit 0; fi",
    "timeout": 5,
    "failClosed": true
  }
  ```

- This is a client-side control. A user with local administrator rights can edit or delete the managed file. The administrator-only file path is the stronger channel; the dashboard push assumes a managed device.
- `beforeReadFile` fires on every file read. If the overhead shows on a machine, remove that entry from your copy; the prompt, shell and MCP hooks carry most of the leak protection.
- The `cursor-agent` CLI runs the hooks in a project's `.cursor/hooks.json` (seen on CLI 2026.11.17), but whether it loads the enterprise file has not been verified. A fleet that uses the CLI instead of the app should not count on this page for coverage.

`man skarn-guard` lists every Cursor event, what it scans, how it blocks and whether it is wired by default.

# Collect scan artifacts from a fleet

This page gets every machine to write one dated, redacted scan artifact a day, called a drop, so your organization can assemble the drops into the aggregate that `skarn serve --fleet` renders ([README.md](README.md)). Collection is independent of the guard rollout in [README-rollout.md](README-rollout.md): a machine can drop artifacts without the guard, and the reverse.

## Choose a transport

If your organization has no MDM service or file sync, use `skarn-send` to send drops to your collector. Follow [Fleet collection without MDM](send/README.md). If your organization already syncs a directory, use the file-sync instructions below.

The `skarn` binary transmits no drops. `skarn check --drop <dir>` writes a file into a local directory and stops. Moving that directory to the host that assembles the report is your organization's job, with a synced folder, a backup agent, an object-store sync or a log shipper you already run. Pick a directory that something already moves off the machine; a directory nothing watches keeps its drops on the laptop.

`check --drop` needs a registered license of any tier, the free one included, and exits 7 without one. Adding `--audit-log` needs a Pro, Team or Enterprise license. Assembling and viewing the fleet needs Enterprise.

## What one machine writes

```sh
skarn check --hours 24 --project <your-project-scope> --drop /path/to/dropdir
```

This writes `<dropdir>/<identity>/<runId>.json`, one JSON object with:

- the machine's identity, org and host, the run id, and the scan window;
- the `--project` scope the run used (`scope.projects`) and the project names it matched (`scope.resolved`);
- redacted summary counts: risk score, severity breakdown, findings and attack chains;
- `tools`, the assistants whose sessions the scan read inside the scope, and `lastActivity`, the newest of those sessions, so a clean machine still shows what runs on it and when it was last used;
- `guardMode`, which is `none`, `audit` or `enforce`, resolved by the same walk over hook configs that `skarn doctor` performs and raised by the server-side guard's log, described below; the field is absent only when that walk could not complete and the server-side guard's log held no `enforce` record, which means unmeasured, not unguarded;
- a 16-week finding histogram and the single highest-severity exposure, with its secret already masked;
- `complianceWithheld`, only when the machine found Compliance API export sessions it was not licensed to read;
- `lastDeny`, the newest deny the guard enforced before execution, described below.

No raw secret and no session content reaches the file.

A server-side guard (`skarn guard --agent sdk`, called by your own agent runtime) has no hook config for that walk to find. The drop reads its records from the same logs as `lastDeny`, for the whole machine whatever `--project` declares: a complete record inside the `--hours` window written in enforce mode with `enforceable` true makes `guardMode` `enforce`, one written in audit mode, or in enforce mode without `enforceable` true, makes it `audit`, and the stronger of the hook walk and the log wins. When the hook walk could not complete, only an `enforce` record sets the field. `--hours 0` reads the whole log, so one old record can hold the mode. The server-side guard logs only the calls it flags, so a machine whose guard flagged nothing in the window keeps the mode the hook walk found. `skarn guard` writes this log only with `--log` or `$SKARN_GUARD_LOG`; the `skarn-guard` Python client passes `~/.cache/skarn/guard-sdk-audit.jsonl` by default, and a runtime that logs elsewhere sets `$SKARN_GUARD_LOG` to the same path for the drop run. Like the rest of the drop, the log is read as the machine wrote it and is not authenticated.

`sessions` counts the sessions that passed the `--project` and `--session` filters, not every session on the machine. The "N sessions scanned" line that `check` prints counts the whole machine, so the two differ on a machine that holds work outside the scope.

Each run writes a new file named after its run id, so a second run on the same day adds a drop. The file appears under its final name only once it is complete, so a reader globbing `<dropdir>/*/*.json` never sees a partial file.

`generatedAt` is the machine's own clock. Assembly refuses a drop dated more than 24 hours ahead of the assembling host, names the machine, and fails the whole run. Fix the clock on that machine.

### The last enforced deny

`lastDeny` records one deny the guard enforced before execution: a tool call or permission request about to run, or a prompt submit before the model sees it. These never count: a block on a post-execution event such as `PostToolUse`, an audit-mode would-deny, an event the host does not let Skarn enforce, and a Copilot CLI `permissionRequest` deny, which a later hook can override.

The deny must fall inside the scan's `--hours` window and no later than the run's end; `--hours 0` covers the whole log. With `--project`, the deny's working directory must resolve, through the scan's own project resolver (aliases and worktrees included), to a project in `scope.resolved`. An unscoped run accepts any working directory and records `project` as an empty string. For hook-wired hosts, `guardMode` and `lastDeny` are independent: a machine whose hooks are in audit mode today can still carry an enforced deny from earlier in the window. A server-side guard's enforced deny in the window also makes `guardMode` `enforce`.

Skarn reads the same guard logs as `skarn guard report`: the file `$SKARN_GUARD_LOG` names, or else the per-agent `guard-<agent>-audit.jsonl` files under `$XDG_CACHE_HOME/skarn` or `~/.cache/skarn`. If you set a log path with `skarn setup --log <path>`, set `$SKARN_GUARD_LOG` to the same path for the drop run. A missing, unreadable or corrupt log never stops the drop; `lastDeny` is then absent.

The `lastDeny` fields are strings: `at` (UTC, `YYYY-MM-DDThh:mm:ssZ`), `agent`, `event`, `tool`, `rule`, `severity` and `project`. A deny that involves a secret also carries `preview`, the masked preview the hook wrote, never a raw value. The working directory, session id and fingerprint are never copied. A log record is skipped when it does not record `enforceable` as `true`, when the run sets `--project` and the record's working directory is not absolute, when its rule id or tool name uses anything other than letters, digits, dots, hyphens and underscores, or when a field carries a control byte or a credential-shaped value.

The aggregator checks every field again with the same rules, including that `event` is a pre-execution event for `agent`, that `project` belongs to the drop's `scope.resolved` (or is empty in an unscoped drop), and that `at` falls inside the scan window ending at the drop's `generatedAt`. It refuses a drop that fails, naming the field and never its value.

From the newest drop per machine, the aggregator takes the `lastDeny` with the greatest `at`; a tie goes to the lexicographically smallest identity, and a stale machine's deny still counts. It writes that deny into `auditorView.guardBlock`, which the fleet auditor view renders:

- `event`: `<event> <tool>`
- `summary`: `<agent> <event> <tool> denied before it executed: <severity> <rule>`
- `decision`: `deny`
- `reason`: `skarn-guard: <rule> (<preview>)`, or `skarn-guard: <rule>` without a preview

If no newest drop carries `lastDeny`, the aggregate has no `guardBlock`.

### Drop schema versions

`check --drop` writes drop schema 4. `skarn fleet aggregate` reads schemas 4 and 3, each under its own key set, and refuses any other version, including a schema 3 drop that carries `lastDeny`. Upgrade the host that runs `fleet aggregate` first, then the reporting machines: an older aggregator refuses a schema 4 drop and with it the whole run. Leave schema 3 drops in the spool, and remove schema 2 drops. The aggregate schema stays at 4.

## What you set per machine

| Setting | Where | Notes |
|---|---|---|
| `SKARN_IDENTITY` | environment variable | Who this machine's drops belong to: an SSO subject, a work email or a machine tag. If it is unset, Skarn uses a tag derived from the hostname and says so on stderr. Skarn never authenticates this value. |
| `SKARN_ORG` | environment variable | The organization the report is for. Use the same string on every machine in one fleet. |
| `--project <csv>` | scheduling unit | The project scope, which keeps other clients' work out of the report. See the next section. |
| `--drop <dir>` | scheduling unit | Where drops land. Use a directory your organization already moves off the machine. |

## The project scope keeps other clients out

On a machine that also holds work for other clients, `--project` is the only separation. Without it the scan covers every project on the machine, and the counts describe work the report's recipient has no business seeing.

Each drop declares its scope in `scope.projects`, exactly as you typed it, and records what that matched in `scope.resolved`. Only the second is discovered from sessions, so a value naming a project this machine does not hold still appears in `scope.projects`. No project name in the drop falls outside `scope.resolved`: if the top exposure comes from a project outside the scope, the drop reports the finding without naming the project. Because the lists are separate, scoping by path works: `--project /srv/clients/acme` declares the path and resolves the project names under it. A drop from an unscoped run declares nothing, resolves nothing and names no project.

Set `--project` from the list of projects that belong to the organization receiving the report. The aggregator rejects an unscoped drop unless the roster allows it.

## The roster: who is expected to report

A set of drops cannot show a machine that never sent one: an unenrolled machine is absent, not stale, and absence looks like a clean result. The roster is your organization's list of who should report and what each machine may report on. `skarn fleet aggregate` reads it with `--roster`:

```json
{
  "schemaVersion": 1,
  "org": "Your Org",
  "machines": [
    {"identity": "petra@your-org.example", "projects": ["feldspar-api", "gabbro-console"]},
    {"identity": "sanjin@your-org.example", "projects": ["feldspar-api"]},
    {"identity": "build-box-3", "allowUnscoped": true}
  ]
}
```

- `identity` declares that the machine is expected, so the aggregate can say "eleven of twelve reporting, and the twelfth is <name>".
- `projects` lists the project names the machine may report on. Every name in a drop's `scope.resolved` must be on this list, so a machine that scopes itself to a client it is not entitled to is refused. The comparison uses resolved names, so scoping by path still works.
- `allowUnscoped` accepts an unscoped drop from that machine. Set it only where everything on the machine is your organization's own work.

A drop from a machine that is not on the roster is refused by name, and the roster's `org` must match the org the drops declare, which catches one client's roster pointed at another client's spool.

The roster cannot authenticate anyone. Anyone who can write into the collection directory can file a valid-looking drop under any identity on the roster. Set the write permissions on that directory as deliberately as you write the roster.

Without a roster the aggregate carries no coverage figures.

## Scheduling units

`skarn-send` registers its own schedule. Use the four `skarn-drop` units for the file-sync path, where another program carries the drop directory off the machine.

`schedule/` holds one unit per platform. Every substitution point is written `__LIKE_THIS__`. Substitute all of them before installing, and check that this prints nothing:

```sh
grep -rn "__[A-Z][A-Z0-9_]*__" <your-copy>
```

| Placeholder | Value |
|---|---|
| `__SKARN_PATH__` | Absolute path to the binary, from `command -v skarn`. A scheduled job does not inherit your shell's PATH. |
| `__SKARN_PATH_WINDOWS__` | The same, Windows form, from `(Get-Command skarn.exe).Source`. |
| `__PROJECT_SCOPE__` | The `--project` comma-separated list. |
| `__DROP_DIR__` | The drop directory. |
| `__IDENTITY__` | The `SKARN_IDENTITY` value for this machine. |
| `__ORG__` | The `SKARN_ORG` value for this fleet. |
| `__LOG_PATH__` | macOS only: where launchd writes the job's stdout and stderr, so a failed run is visible. |

### macOS - launchd

`schedule/com.skarn.drop.plist` is a user LaunchAgent that runs at 09:15 local time daily.

```sh
cp schedule/com.skarn.drop.plist ~/Library/LaunchAgents/com.skarn.drop.plist
# substitute the placeholders, then
plutil -lint ~/Library/LaunchAgents/com.skarn.drop.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.skarn.drop.plist
launchctl kickstart -p gui/$(id -u)/com.skarn.drop
```

`kickstart` runs the job once now, so you can check the first drop without waiting for 09:15. To remove the agent: `launchctl bootout gui/$(id -u)/com.skarn.drop`.

### Linux - systemd

`schedule/skarn-drop.service` and `schedule/skarn-drop.timer` are user units: they need no root and run as the user whose sessions are scanned.

```sh
mkdir -p ~/.config/systemd/user
cp schedule/skarn-drop.service schedule/skarn-drop.timer ~/.config/systemd/user/
# substitute the placeholders, then
systemctl --user daemon-reload
systemctl --user enable --now skarn-drop.timer
systemctl --user start skarn-drop.service
```

`Persistent=true` runs a missed job when a machine that was asleep at 09:15 comes back. On a machine that is not always logged in, `loginctl enable-linger $USER` keeps user timers running. Check with `systemctl --user list-timers skarn-drop.timer` and `journalctl --user -u skarn-drop.service`.

### Windows - Task Scheduler

`schedule/skarn-drop-task.xml` runs daily at 09:15 as the signed-in user. Task Scheduler XML has no environment block, so set the two identity variables once per machine; a task started later inherits them.

```powershell
setx SKARN_IDENTITY "your.identity"
setx SKARN_ORG "Your Org"
Register-ScheduledTask -TaskName "Skarn drop" -Xml (Get-Content -Raw .\skarn-drop-task.xml)
Start-ScheduledTask -TaskName "Skarn drop"
```

Register the task from PowerShell, not with `schtasks /create /xml`, which expects UTF-16 while this file is UTF-8. Do not add an encoding to the file's XML declaration: Task Scheduler parses the string from `Get-Content` as UTF-16 and refuses a declaration that says `UTF-8` with `The task XML is malformed. (1,40)::ERROR: unable to switch the encoding`.

## Confirming a drop landed

On the machine, right after the first run:

```sh
ls -l <dropdir>/*/
```

Expect one `.json` file per run, under a directory named for the identity. If the directory is empty, run the command by hand and read stderr: a drop Skarn could not write says so, and it never changes the scan's exit code.

Check that the drop declares what you expect:

```sh
python3 -c "import json,glob,sys; d=json.load(open(sorted(glob.glob(sys.argv[1]+'/*/*.json'))[-1])); print(d['identity'], d['org'], d['scope']['projects'], d['generatedAt'])" <dropdir>
```

Then look for the drops where your organization collects them. This step most often fails: the schedule fires, the file is written, and nothing moves the directory.

## Getting twelve machines dropping in a day

1. Decide the three fleet-wide values: the project scope, the drop directory path and the `SKARN_ORG` string. Only `SKARN_IDENTITY` differs per machine.
2. Confirm that the drop directory is on a path your organization already moves off the machine, and that a test file appears at the far end. Do this before you touch any laptop.
3. Install and run once on one machine of each platform. Read the drop and fix the scope now.
4. Roll out the remaining machines, running each one right after install.
5. Write the roster as you install, one entry per machine, and assemble with `--roster`.

## Related pages

- [README.md](README.md): assembling drops with `skarn fleet aggregate` and the leadership readout.
- [README-rollout.md](README-rollout.md): rolling the real-time guard out across a fleet.
- [README-license.md](README-license.md): distributing licenses to fleet machines.
- [NETWORK.md](https://github.com/skarn-security/skarn-dist/blob/main/NETWORK.md): every network call Skarn can make, and how to switch each off.
- [EDITIONS.md](https://github.com/skarn-security/skarn-dist/blob/main/EDITIONS.md): which tier includes what.

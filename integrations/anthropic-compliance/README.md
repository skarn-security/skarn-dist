# Anthropic compliance transcript export

`export.py` pulls Claude Enterprise local session transcripts from Anthropic's Compliance API with your organization's own Compliance Access Key and writes them, verbatim, into the export layout documented on this page. It is a separate process from `skarn`: it runs on your schedule, with your credential, on a machine you control, and it is the only component in this kit that opens a socket. It connects to `api.anthropic.com` and to nothing else, directly or through a proxy (see [Proxy](#proxy)). The `skarn` binary opens no connection for this kit, so the egress list in [NETWORK.md](https://github.com/skarn-security/skarn-dist/blob/main/NETWORK.md) is unchanged.

## Who can use it

The exporter needs a Compliance Access Key that carries the `read:compliance_user_data` scope. The primary owner of the parent organization creates that key in claude.ai under Organization settings, API, after enabling the Compliance API. Enabling it also starts transcript capture for local sessions: a session that ran before that moment can still be listed, but its messages come back marked unavailable. A key created by the primary owner can cover every linked organization; a key created by an organization owner covers that organization only.

Check before you wire a schedule that your sessions are in the feed. The vendor leaves out Claude Code authenticated with a Claude Console API key or run through Amazon Bedrock, Google Cloud or Microsoft Foundry, Claude Code cloud sessions, Cowork started on claude.ai web or mobile, sessions under zero data retention, and, in an organization with HIPAA readiness, every product other than Cowork and Claude Code. [What is captured and what is not](CENTRAL-SCAN.md#what-is-captured-and-what-is-not) has the full table, with the vendor pages it comes from. A session under zero data retention answers with an ordinary 404, so the exporter records it as `not_found` with no separate marker.

The key reads every transcript in every linked organization it covers, and the local session list cannot be narrowed by user. Treat it as you treat a production database credential: store it in a secrets manager, never in source control or in a scheduler's configuration file. If you are deciding whether to adopt central scanning, read [CENTRAL-SCAN.md](CENTRAL-SCAN.md) for what the export captures and leaves out, who should hold the key, what `skarn` writes from an export, and the facts a privacy officer asks for.

## How this kit is delivered, and what it covers

Skarn delivers this kit to Enterprise customers and evaluators as a bundle; ask through the contact on https://getskarn.com. The bundle holds the kit at `integrations/anthropic-compliance/` and the recorded scenario corpus its self-test replays at `tests/fixtures/compliance/server/`. Run the commands on this page from the bundle's root. Running the exporter needs no license. Reading the export with `skarn` needs an Enterprise license: without one, every `skarn` command counts the export sessions it finds, reads none of them, and prints one notice, `N compliance export session(s) found; reading them needs an Enterprise license`, while every other session store on the machine scans as usual. The kit is MIT-licensed ([LICENSE](LICENSE)); the binary is not, and stays governed by the EULA published beside it.

The exporter is tested against a corpus written from the vendor's documentation and has not been run against a live organization. A passing self-test proves compatibility with the documented shape and nothing more; [What to send back when validating a live export](#what-to-send-back-when-validating-a-live-export) is how that gap closes.

## First run: the self-test, with no key

```sh
python3 integrations/anthropic-compliance/export.py --self-test tests/fixtures/compliance/server
```

On Windows, in PowerShell:

```powershell
py -3 integrations\anthropic-compliance\export.py --self-test tests\fixtures\compliance\server
```

The self-test replays the eight recorded scenarios through the exporter offline, into a temporary directory, and checks each against the oracle recorded beside it: the exit code, the files written, the errors recorded, whether the watermark advanced, and the exact number of requests made for each session. It runs under a synthetic key of its own, and when `$ANTHROPIC_COMPLIANCE_ACCESS_KEY` is also set it guards that value too, so a real key that happens to occur in the corpus is refused rather than written to the temporary directory. It needs the recorded corpus at `tests/fixtures/compliance/server`, which the bundle carries; when the corpus directory is absent it refuses with one line and exits 2. It needs Python 3.9 or later on Linux and macOS, Python 3.11 or later on Windows, and nothing outside the standard library; the Platforms section below says why the two floors differ.

## Exporting

Set `ANTHROPIC_COMPLIANCE_ACCESS_KEY` in the environment from your secrets manager, then run the exporter with a starting point:

```sh
python3 integrations/anthropic-compliance/export.py --since 2026-08-01T00:00:00Z
```

On Windows, set `$env:ANTHROPIC_COMPLIANCE_ACCESS_KEY` in the PowerShell session that runs the exporter, then:

```powershell
py -3 integrations\anthropic-compliance\export.py --since 2026-08-01T00:00:00Z
```

The first run needs `--since`, because the exporter refuses to guess a beginning of time. Every later run reads the watermark it wrote and re-walks from ten minutes before it. The vendor asks for each run's `updated_at.gte` bound to sit a few minutes before the previous run's start and names no figure; ten minutes is this exporter's default inside that rule, and `--overlap-minutes` changes it ([session transcripts page](https://platform.claude.com/docs/en/manage-claude/compliance-sessions), read 2026-10-23). A later run needs no flags. The export lands under `$SKARN_COMPLIANCE_EXPORT_DIR` when it is set, or under a per-platform default that `skarn` reads too; [Where the export root is](#where-the-export-root-is) gives the order, and `--out` overrides it.

The exporter walks the local session list newest-first in pages of 500, then fetches every session's messages in ascending order in pages of 1000 with both byte caps at the server maximum, follows each `next_page` cursor until the API answers null, deduplicates messages on their id, and writes one file per session. It paces itself at eight requests per second, which is under the 600-per-minute budget the vendor publishes. That budget is shared across your whole parent organization, so a second consumer or two overlapping copies of this exporter can exhaust it whatever one process does; the pacing is headroom, and the 429 handling described below is the backstop. Run one exporter per export root at a time: the exporter takes no lock, the run log is rewritten atomically per run, and two runs overlapping on one root can drop each other's run-log record or leave a recorded hash describing a file the other run replaced.

### Proxy

Through a proxy, the exporter opens a TLS tunnel to `api.anthropic.com`, so the proxy sees the destination host and nothing inside the request. It reads the proxy from the environment first: every variable whose lowercase name ends in `_proxy`, `no_proxy` included, except one set to the empty string, and except an uppercase `HTTP_PROXY` in a CGI environment, where a request header can set it. Only when no such variable survives does it use the platform proxy: on Windows the static Internet Settings proxy from the registry (`ProxyEnable` and `ProxyServer`; no WPAD or PAC script runs), and on macOS the System Configuration proxy. So a surviving `http_proxy` alone stops the exporter from reading a registry HTTPS proxy. Every proxy setting is ignored for a loopback origin.

### Key handling

The access key is read from `$ANTHROPIC_COMPLIANCE_ACCESS_KEY` and from nowhere else. There is no flag for it, because a flag value is visible in the process list, and there is no file input for it, because a key that may be read from a file cannot honestly carry the guarantee that the key reaches no file.

Before any request is built, the value is checked against this exporter's own acceptance rule: 20 or more characters from `[A-Za-z0-9_-]`. That rule is this exporter's admission constraint and not a vendor-documented format. The vendor documents that a Compliance Access Key starts with `sk-ant-api01-` and publishes no grammar beyond that prefix; the exporter does not require the prefix, so a value that fails the rule is refused with a message naming the rule and never the value.

Responses come back verbatim, and a transcript, a response header, or an HTTP reason phrase can reflect the key back. The exporter checks every server-derived string the moment it is read and every byte it is about to write or print, in several encodings of the key, and on a hit it refuses the whole run: it prints one fixed line that names no value, writes nothing further, and exits 2. It refuses rather than scrubbing, because a scrubbed transcript would sit in the export directory as if it were the vendor's bytes. If a scheduled export ever ends this way, an encoding of the key appeared in something the exporter read or was about to write or print; treat the key as exposed and rotate it.

### Flags

| Flag | Meaning |
|---|---|
| `--out <dir>` | Export root. The parent directory must exist; the exporter creates the root itself, with mode 0700 on Linux and macOS. |
| `--since <RFC 3339>` | Lower bound. Required on the first run. With a stored watermark, a value older than the watermark makes the run a bounded backfill that never writes the watermark, and a value later than it is refused because it would open a gap. |
| `--until <RFC 3339>` | Upper bound on `created_at`. Requires `--since` and makes the run a bounded backfill that never writes the watermark. |
| `--overlap-minutes <n>` | Minutes re-walked before the stored watermark. Default 10; 0 is legal. |
| `--reconcile-days <n>` | After the incremental walk, run a second widened list walk over the last n days through the same deduplication. 1 or more. |
| `--max-bytes <n>` | Value sent as both `tool_use_input_max_bytes` and `tool_result_max_bytes`. Default -1, the server maximum. 0 is refused because the API answers it with a 400. |
| `--max-wait-seconds <n>` | Largest single wait and total wait budget the exporter honors for one request before giving up on it. Default 300; 0 means never wait. |
| `--base-url <origin>` | `https://api.anthropic.com`, the default, or a loopback `http` origin for tests. Anything else is refused before a request is built. |
| `--dry-run` | List only: fetch no messages, write no file, leave the watermark alone. |
| `--verbose` | Print one line per session on stderr. |
| `--self-test [<corpus>]` | Replay the recorded corpus offline and check every oracle. Needs no key. |
| `--profile <root>` | Print a content-free JSON shape report over an existing export root and nothing else. Needs no key. Cannot be combined with an export flag or with `--self-test`. |

Every numeric and temporal flag has a stated range, and a value outside it exits 2 before any request, naming the flag and the range.

### Outcomes and exit codes

Every response falls into exactly one class. The class decides both the exit code and whether the watermark may advance, and the run's exit code is the worst outcome it saw: 2 for a usage, authentication, redirect, or reflection fault; 1 when any partial-making outcome occurred; 0 otherwise.

| Response | What the exporter does | Run | Watermark |
|---|---|---|---|
| 200 | Uses the page. | | |
| 401 or 403 | Stops at once: the key is invalid, revoked, or lacks the scope, and every further request would spend the shared budget for nothing. | Exit 2 | Preserved |
| 404 on a session's messages, then 404 on its retrieve endpoint | The session is gone, aged out, or under zero data retention. Recorded as `not_found`, never retried, and never a blocker. | Exit 0 | Advances |
| 404 on a session's messages, then 200 on its retrieve endpoint | The session exists, so the messages walk is retried up to three attempts with backoff; if it still fails the session is recorded as `unclassified` with status 404. | Exit 1 | Preserved |
| 404 on the retrieve endpoint after a list walk restarted | The session went away between the two attempts. Recorded as `not_found`, never retried. | Exit 0 | Advances |
| 404 from the list endpoint | Run-level fault attributed to no session, including the vendor's "not available" form. | Exit 1 | Preserved |
| 400 carrying the vendor's expired-cursor message | Not an error: the walk restarts without a page parameter, at most three attempts, each with a fresh 24-hour timer. Only an exhausted restart budget becomes `cursor_expired_exhausted`. | Exit 1 if exhausted | Preserved if exhausted |
| Any other 400, and every other 4xx | Terminal for that request, because the server rejects it identically on a retry. Recorded as `protocol_status` with the status. | Exit 1 | Preserved |
| Any 3xx | Refused before any header is resent; the destination is no longer the one the URL policy approved. | Exit 2 | Preserved |
| 429 | Waits the `retry-after` value, up to `--max-wait-seconds` per wait and in total, at most three attempts. A wait above either cap is not clamped and retried early; the run ends `rate_limited_exhausted`. | Exit 1 if exhausted | Preserved if exhausted |
| 500 with `x-should-retry: false` | Not retried, as the vendor documents. Recorded as `server_error_exhausted`. | Exit 1 | Preserved |
| Other 5xx, a connection failure, a read timeout | Retried with exponential backoff under the same three-attempt bound and wait budget, then recorded as `server_error_exhausted` or `transport_exhausted`. | Exit 1 if exhausted | Preserved if exhausted |
| A 1xx, or a 2xx other than 200 | A protocol failure: no body the exporter can trust. No file, recorded as `protocol_status`. | Exit 1 | Preserved |
| A page missing `next_page`, a missing or empty `request-id` header, a session id outside `[A-Za-z0-9_]`, a missing or malformed `organization_uuid`, two different objects under one message id | A schema or consistency failure. No file for that session, recorded as `schema`. | Exit 1 | Preserved |
| A cursor repeating one already seen during the walk | Recorded as `cursor_cycle`; the walk ends at once rather than at the deadline. | Exit 1 | Preserved |

`Retry-After` is parsed rather than trusted: a non-negative integer is used as seconds, an HTTP-date is converted to a delay with a past date yielding zero, and an absent, malformed, negative, or fractional value is replaced by the attempt's backoff delay with a line on stderr that names the attempt and never echoes the header. Every request carries a 30-second connect and read timeout.

### What a partial run means for the watermark

The watermark, `.watermark.json` in the export root, records the start time of the last run that finished clean, and the next run walks from ten minutes before it. It advances only when the run was incremental, the list walk completed with every listed session either written complete or recorded as `not_found`, the reconciliation walk did the same when one was requested, and no retryable or schema failure is outstanding anywhere. Any other ending leaves it untouched, so the next run re-walks the same window, and deduplication on `id` makes that cheap. A partial run costs a re-walk; it loses only content that the vendor's retention removes before a later run succeeds.

A bounded backfill, which is any run with `--until` or with a `--since` older than the stored watermark, never writes the watermark, on success or on failure and whether or not one exists yet. There is no correct value it could write: its upper bound is historical and its start time is not, and writing the start time would skip everything between the backfill's end and today. The intended sequence is a backfill for history, then an incremental run whose `--since` starts at the backfill's upper bound.

### The export is a second copy

The export is a second copy of data the vendor retains for 6 years by default, or for the organization's custom or HIPAA period ([For the privacy officer](CENTRAL-SCAN.md#for-the-privacy-officer) gives the vendor's rule). Your organization's own retention policy applies to the copy for as long as you keep it. On Linux and macOS the exporter creates the root and every organization directory with mode 0700 and every file with mode 0600, and tightens a pre-existing root that is more permissive and says so on stderr. On Windows it applies no POSIX mode and runs no tightening check, because `os.chmod` there can only toggle the read-only attribute; what protects the store is the access control list (ACL) the directory inherits, or the restrictive ACL the interpreter derives from the 0700 mode on Python 3.11.10, 3.12.5, 3.13 and later, as the Platforms section describes. On every platform it refuses an organization directory that is a symbolic link or a Windows junction, and one that resolves outside the export root.

### Truncation and the text bound

`-1` raises the tool-input and tool-result bounds to the server maximum. When a finite `--max-bytes` returns a tool block with `truncated: true`, the exporter refetches that session once at `-1` and records both walks' request ids. No request parameter raises the text bound: a text block with `truncated: true` is written through as received, with its flag intact, and no refetch can recover it.

## Scheduling a run

Schedule one export per credential scope, on one host. The exporter reads through an organization-wide credential against a 600-requests-per-minute budget shared across the whole parent organization, so a second scheduled copy on a second machine doubles the load and writes a second copy of every transcript. Install the unit on a server or on one designated workstation, never on every laptop. The exporter has no option that selects an organization: `--out`, `--since` and the rest bound where and when, and nothing bounds which organization, so every run of a key exports the whole scope that key can reach. Where organizations need separate exports, make the separation at the credential, with an organization-scoped key per unit and a distinct export root per key. The randomized delay the systemd timer and the Task Scheduler trigger carry, and the wrapper's optional jitter on macOS, exist for a host that runs several units for several independent credential scopes; they are never a reason to run two units under one key, which would export the same scope twice.

`schedule/` holds one copy-paste unit per platform and one wrapper per shell. `com.skarn.compliance-export.plist` is a user LaunchAgent for macOS, `skarn-compliance-export.service` and `skarn-compliance-export.timer` are systemd units for Linux, and `skarn-compliance-export-task.xml` is a Task Scheduler task for Windows. None of them runs `export.py` directly: the macOS and Linux units run `run-export.sh` and the Windows task runs `run-export.ps1`, and the wrapper is what obtains the key and hands it to the exporter, as the next section describes. Every unit runs at 02:30 local time daily, off-peak so that a first run taking hours stays away from the working day, and every unit passes `--out` explicitly rather than relying on the default root. That is the one flag a scheduled run carries: a scheduled job's environment is not your shell's, and a root that silently differs between the interactive run and the scheduled run fills one store while `skarn` reads another and reports zero sessions with no error.

Every substitution point is written `__LIKE_THIS__`; substitute all of them before installing, and check none survive. In `run-export.sh` and `run-export.ps1` the placeholders sit inside single-quoted strings, so an apostrophe in a substituted value is written as `'\''` in the shell wrapper and twice, as `''`, in the PowerShell wrapper; in the plist and the task XML a value carrying `&`, `<` or `>` is written as `&amp;`, `&lt;` or `&gt;`:

```
grep -rn "__[A-Z][A-Z0-9_]*__" <your-copy>
```

### Substituted into the files you install

| Placeholder | Value |
|---|---|
| `__WRAPPER_PATH__` | Absolute path of the installed `run-export.sh`; in the LaunchAgent and the systemd service. A scheduled job does not inherit your shell's PATH. |
| `__WRAPPER_PATH_WINDOWS__` | Absolute path of the installed `run-export.ps1`; in the task. |
| `__PYTHON_PATH__` | Absolute path of the interpreter, from `command -v python3`; in `run-export.sh`. |
| `__PYTHON_PATH_WINDOWS__` | The same, Windows form, from `py -3 -c "import sys; print(sys.executable)"`; in `run-export.ps1`. |
| `__EXPORT_PY__` | Absolute path of `export.py`; in `run-export.sh`. |
| `__EXPORT_PY_WINDOWS__` | The same, Windows form; in `run-export.ps1`. |
| `__EXPORT_ROOT__` | The export root the unit passes as `--out`: an absolute path whose parent exists, and the root `skarn` reads, which the discovery check below confirms. In the LaunchAgent and the systemd service. |
| `__EXPORT_ROOT_WINDOWS__` | The same, Windows form, with a drive letter and no trailing backslash, because a backslash before the closing quote of the task's argument string escapes that quote; in the task. |
| `__KEYCHAIN_SERVICE__` | macOS: the Keychain item's service name; in `run-export.sh` and in the `security add-generic-password` command. |
| `__KEYCHAIN_ACCOUNT__` | macOS: the Keychain item's account name; in the same two places. |
| `__SECRET_NAME__` | Windows: the secret's name in the registered vault; in `run-export.ps1` and in the `Set-Secret` command. |
| `__VAULT_NAME__` | Windows: the name the vault is registered under; in `run-export.ps1` and in the `Register-SecretVault` and `Set-Secret` commands. |
| `__CREDENTIAL_SOURCE__` | Linux: the file `LoadCredential=` reads, an encrypted blob for a system unit or a 0600 plaintext file for a user unit; in the service and in the commands that create it. |
| `__LOG_PATH__` | macOS only: where launchd writes the job's stdout and stderr, so a failed run is visible. |
| `__LOG_PATH_WINDOWS__` | Windows: where the wrapper writes the exporter's stderr, which carries the per-run summary, and its own line when the secret cannot be read. |
| `__LOG_PATH_WINDOWS_OUT__` | Windows: where the wrapper writes the exporter's stdout, which carries the self-test's pass line. |
| `__POWERSHELL_PATH_WINDOWS__` | Windows: the Windows PowerShell host, from `(Get-Command powershell.exe).Source`; in the task. |
| `__WINDOWS_USER__` | Windows: the account the task runs as, in `DOMAIN\user` form, from `"$env:USERDOMAIN\$env:USERNAME"`; in the task. |

### macOS - launchd

`schedule/com.skarn.compliance-export.plist` is a user LaunchAgent that runs at 02:30 local time daily. Install the wrapper somewhere the agent can execute it, then the agent:

```
mkdir -p ~/.local/lib/skarn ~/Library/LaunchAgents
install -m 0755 schedule/run-export.sh ~/.local/lib/skarn/run-export.sh
cp schedule/com.skarn.compliance-export.plist ~/Library/LaunchAgents/com.skarn.compliance-export.plist
# substitute the placeholders in both files, then
plutil -lint ~/Library/LaunchAgents/com.skarn.compliance-export.plist
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.skarn.compliance-export.plist
launchctl kickstart -p gui/$(id -u)/com.skarn.compliance-export
```

`kickstart` runs it once immediately so you can confirm the first export without waiting for 02:30; the log at `__LOG_PATH__` carries the exporter's summary. On the first `bootstrap` macOS shows a notification that `run-export.sh` can run in the background and lists it under System Settings, General, Login Items & Extensions, Allow in the Background; leave that switch on, because turning it off stops the agent without any other symptom. To remove the agent: `launchctl bootout gui/$(id -u)/com.skarn.compliance-export`.

launchd has no randomized delay, so the agent starts at the stated minute on every machine that shares the plist. If this host runs several units for several credential scopes, add an `EnvironmentVariables` dict to the plist carrying `SKARN_COMPLIANCE_EXPORT_JITTER_SECONDS`, and the wrapper sleeps a random interval up to that many seconds before it reads the key; the spread on macOS comes from the wrapper, not from the scheduler. A run missed while the machine was asleep starts when the machine wakes; a run missed while the machine was powered off is not replayed. A user LaunchAgent runs only while that user has a session, so a machine sitting at the login window exports nothing: an always-on schedule on macOS needs a machine that stays logged in. launchd has no execution time limit.

### Linux - systemd

`schedule/skarn-compliance-export.service` and `schedule/skarn-compliance-export.timer` are written as user units, which need no root and run as the account that owns the export root. The service loads the key through systemd's credential mechanism from the file named in `__CREDENTIAL_SOURCE__`, and the next section says how to create that file for each of the two deployments; create it before the first start. As a user unit:

```
mkdir -p ~/.config/systemd/user ~/.local/lib/skarn
install -m 0755 schedule/run-export.sh ~/.local/lib/skarn/run-export.sh
cp schedule/skarn-compliance-export.service schedule/skarn-compliance-export.timer ~/.config/systemd/user/
# substitute the placeholders, then
systemctl --user daemon-reload
systemctl --user enable --now skarn-compliance-export.timer
systemctl --user start skarn-compliance-export.service
```

As a system unit, for a host where the export runs under a service account: add `User=<account>` to `[Service]`, change `LoadCredential=` to `LoadCredentialEncrypted=` where the host's systemd has it, install the wrapper at a path that account can execute, make sure the export root's parent exists and is writable by it, install both unit files under `/etc/systemd/system/`, and use the same commands with `sudo systemctl` in place of `systemctl --user`.

`Persistent=true` replays a run missed while the machine was off or asleep, and `RandomizedDelaySec=1800` spreads the start over the half hour after 02:30. If a user unit runs on a machine that is not always logged in, `loginctl enable-linger $USER` keeps the timer running without a session. `TimeoutStartSec=6h` bounds one run; the outcome section below says what an expiry means.

Check with `systemctl --user list-timers skarn-compliance-export.timer`, and read a run with the commands in the outcome section.

### Windows - Task Scheduler

`schedule/skarn-compliance-export-task.xml` runs daily at 02:30 as the account named in `__WINDOWS_USER__`, through `run-export.ps1`, which reads the key from a SecretManagement vault registered for that account; the next section sets the vault up, and it has to exist before the first run. Task Scheduler XML has no environment block, which is why the key goes through a wrapper and never through `setx`: `setx` writes into the account's registry environment, where every process of that account can read it. Install the wrapper, substitute the placeholders in both files, and register from PowerShell:

```powershell
New-Item -ItemType Directory -Force -Path "$env:ProgramData\skarn" | Out-Null
Copy-Item schedule\run-export.ps1 "$env:ProgramData\skarn\run-export.ps1"
# substitute the placeholders in both files, then
$cred = Get-Credential -UserName "$env:USERDOMAIN\$env:USERNAME" -Message 'account password for the scheduled task'
Register-ScheduledTask -TaskName "Skarn compliance export" -Xml (Get-Content -Raw -Encoding UTF8 schedule\skarn-compliance-export-task.xml) -User $cred.UserName -Password $cred.GetNetworkCredential().Password
Start-ScheduledTask -TaskName "Skarn compliance export"
```

Register it from PowerShell rather than `schtasks /create /xml`: this file is UTF-8, and `schtasks` expects UTF-16. The file's XML declaration names no encoding on purpose: Task Scheduler parses the string `Get-Content` hands it as UTF-16 and refuses a declaration that says `UTF-8` with `The task XML is malformed. (1,40)::ERROR: unable to switch the encoding`, so do not add one. `-Encoding UTF8` on `Get-Content` matters for a related reason: Windows PowerShell 5.1 reads a file without a byte order mark in the ANSI code page, so a substituted account name or path carrying a character outside ASCII would register corrupted without it, and if such a value goes into `run-export.ps1` save that file as UTF-8 with a byte order mark, which is how Windows PowerShell 5.1 reads a script's non-ASCII text correctly. `Register-ScheduledTask -Password` takes a plain string, so a `SecureString` handed to it is stored as the literal text `System.Security.SecureString`, and a plain `Read-Host` echoes the password; `Get-Credential` prompts without echoing and the password is unwrapped only inside that one call. Close the PowerShell session afterward rather than keeping `$cred` around.

The shipped principal is `LogonType Password`: the task stores the account's password, the account logs on for the run, its secret store is reachable, and the export runs whether or not anyone is at the machine. For an organization that does not store an account password in a task, change the principal to `<LogonType>InteractiveToken</LogonType>` and register with no `-User` and no `-Password`; the export then runs only while that user is signed in, and a machine sitting at the login window exports nothing. Pick one of the two: an `InteractiveToken` principal registered with a password, or the reverse, gives a task that refuses to register or runs under a logon you did not intend. `S4U` is not shipped. Microsoft documents an S4U principal as storing no password and having no access to network resources or encrypted files, and the per-user secret stores this wrapper reads fall in that class; SecretStore under S4U has not been tested.

`RandomDelay PT30M` spreads the start, `StartWhenAvailable` replays a run missed while the machine was off, `RunOnlyIfNetworkAvailable` holds the run until the network is up, `MultipleInstancesPolicy IgnoreNew` stops the task overlapping itself, and `ExecutionTimeLimit PT6H` bounds one run. The task captures neither output stream, so the wrapper writes the exporter's stderr to `__LOG_PATH_WINDOWS__` and its stdout to `__LOG_PATH_WINDOWS_OUT__`, both UTF-8, and a failure to read the secret goes to the first of the two.

A fresh Windows client's execution policy is `Restricted`, under which an unsigned script does not run at all and the only symptom is a task result, so the task's own invocation carries `-ExecutionPolicy Bypass`; it applies to that invocation and changes no machine policy. An organization that does not run with `Bypass` signs `run-export.ps1` with its own code-signing certificate and sets an effective policy that permits a signed script, `AllSigned`, and both halves are needed, because signing alone leaves a `Restricted` client blocked. For a certificate issued by the organization's own or a commercial authority, the issuing chain must already be trusted on the machine and the publisher certificate goes into Trusted Publishers; for a self-signed certificate the same certificate also goes into Trusted Root. The publisher entry is the one that matters for a task: an `AllSigned` client asked about an unknown publisher prompts, and a task under `-NonInteractive` cannot answer. Deploy the certificate and the policy together, then drop the flag; the other order gives a task that fails or hangs on its first night.

### There is no shared lock

The exporter takes no lock, and each scheduler serializes only its own object: one task cannot overlap itself, one systemd unit cannot, one launchd job cannot. Nothing stops a hand-run backfill from overlapping the scheduled run on the same root, and stopping a timer or disabling a task prevents only the next start: an export already running keeps running. A manual export is therefore three steps on every platform: stop future triggers, end or wait out the run in flight, confirm it has ended, and only then start the manual run.

Linux: `systemctl --user stop skarn-compliance-export.timer`, then `systemctl --user stop skarn-compliance-export.service`, which stops the service if it is active and does nothing if it is not, then `systemctl --user is-active skarn-compliance-export.service` expecting `inactive`. Restore with `systemctl --user start skarn-compliance-export.timer`. The `sudo systemctl` forms are the same for a system install.

macOS: `launchctl bootout gui/$(id -u)/com.skarn.compliance-export`, which unloads the job and ends a running instance, then `launchctl print gui/$(id -u)/com.skarn.compliance-export` expecting the job to be absent. Restore with the `launchctl bootstrap` line above. Do not use `launchctl kill` for this: it ends the running instance and leaves the calendar trigger loaded, so the schedule can fire into the middle of the manual export.

Windows: `Disable-ScheduledTask -TaskName "Skarn compliance export"`, then `Stop-ScheduledTask -TaskName "Skarn compliance export"`, then `(Get-ScheduledTask -TaskName "Skarn compliance export").State` expecting anything other than `Running`. Restore with `Enable-ScheduledTask -TaskName "Skarn compliance export"`.

### Check that skarn reads the same root

The unit writes to the root it names in `--out`; `skarn` reads the root it resolves for itself, and `skarn doctor` reports neither that root nor `SKARN_COMPLIANCE_EXPORT_DIR`. A `sessions_path` under `tools.claude` in `~/.skarn.json` also outranks the variable. So check that the two agree by discovery rather than by inspection: stage one transcript under the unit's export root, set `SKARN_COMPLIANCE_EXPORT_DIR` to that root for the account that runs `skarn`, and list it:

```sh
SKARN_COMPLIANCE_EXPORT_DIR=__EXPORT_ROOT__ skarn recent --cli claude --format json --hours 0
```

The output carries that session's id when the two sides agree and does not when they differ; without an Enterprise license it carries no session at all and `compliance_withheld` counts the transcripts the root holds, so an unlicensed machine still confirms that the two sides agree by that count. On Windows the same command runs in PowerShell with `$env:SKARN_COMPLIANCE_EXPORT_DIR = '__EXPORT_ROOT_WINDOWS__'` set first.

### Reading the last run's outcome

Two numbering schemes answer two different questions, and the exit-code table above covers only the first. The exporter's own 0, 1 and 2 say what the export did. The scheduler's status says what the manager did with the invocation, and it does not mean that the exporter never ran.

On Linux, read the last invocation's result and status, then the journal scoped to that invocation:

```
systemctl --user show -p Result -p ExecMainStatus -p InvocationID skarn-compliance-export.service
journalctl --user -u skarn-compliance-export.service _SYSTEMD_INVOCATION_ID=<id> + USER_INVOCATION_ID=<id>
```

Both match fields are needed: the exporter's own lines are journalled under `_SYSTEMD_INVOCATION_ID`, and the manager's messages about the unit, which is where a credential failure is described, carry `USER_INVOCATION_ID` (`INVOCATION_ID` for a system unit); `+` is the disjunction between the two. `journalctl --user -u skarn-compliance-export.service --since <the run's start time>` is the simpler equivalent. `-n 50` is not a scope: a unit that has failed quickly for a week fills fifty lines with older invocations.

Then classify, in four cases. `Result=exit-code` with `ExecMainStatus=1` and the exporter's summary line is a partial export, self-correcting on the next run because the watermark was preserved; `Type=oneshot` marks the unit failed on any non-zero exit, so a night of rate-limit exhaustion reads as a failed service while `list-timers` stays healthy, because a timer succeeds at starting the service whatever the service then does. The unit deliberately sets no `SuccessExitStatus=1`, which would also hide a month of partial runs. `Result=exit-code` with `ExecMainStatus=2` and the exporter's own `export: ` line is a fatal export fault, which the line names. `Result=exit-code` with `ExecMainStatus=243` and no exporter line at all is a credential or startup fault: systemd refused to set the unit up before the wrapper ran, because the `LoadCredential=` source is missing, unreadable, or not decryptable by this manager. `Result=timeout` is an interrupted invocation whose completion is indeterminate: the `TimeoutStartSec=` expiry can land in credential setup, in the wrapper before Python started, or part way through the export, and the watermark is not a reliable signal, because it is written before the run log. Read the invocation's journal for an exporter line to learn whether Python started at all, then run the exporter once by hand under the manual-export procedure and read its own outcome. An exporter line proves the exporter ran and nothing more: a fatal ending prints its own line and returns 2 exactly as a partial ending prints its summary and returns 1.

On macOS, `launchctl print gui/$(id -u)/com.skarn.compliance-export` shows the last exit status beside the log at `__LOG_PATH__`, and the same four readings apply, with a failure to spawn the wrapper in place of status 243 and no time limit. On Windows, `(Get-ScheduledTaskInfo -TaskName "Skarn compliance export").LastTaskResult` is the wrapper's exit code, which is the exporter's, beside the two log files: a result of 2 with the wrapper's own `run-export:` line in the stderr log and no exporter line is the credential case, and a result outside 0, 1 and 2 is the scheduler's own code, which after an `ExecutionTimeLimit` kill is the indeterminate case.

## How the key reaches a scheduled run

The exporter reads `ANTHROPIC_COMPLIANCE_ACCESS_KEY` from the environment and from nowhere else, and scheduling does not change that. What the units add is a wrapper, run by the unit, that obtains the key from the platform's own secret store and runs the exporter with that one variable set for that one process. The key reaches the exporter's environment and nothing else: not a unit file, not a registry value, not a scheduler configuration, not a log line, not an error message. On macOS and Linux `run-export.sh` ends in `exec`, so the exporter replaces the wrapper and is the only process that ever holds the value. On Windows there is no `exec`, so `run-export.ps1` holds the value for the length of one `Start-Process` call and exits with the exporter's exit code; that last line is load-bearing, because a script that omitted it would exit 0 whatever the child did and a failing nightly export would look healthy. On every failure path the wrapper names the credential source and never the value, and exits 2, the exporter's own class for a usage fault.

Every one-time setup command below takes the key from a prompt or a pipe and never from a command line, so the value reaches no process list, no shell history and no transcript.

### Linux - systemd credentials

The service carries `LoadCredential=anthropic-compliance-access-key:__CREDENTIAL_SOURCE__`. For the lifetime of the unit systemd exposes a directory, named in `$CREDENTIALS_DIRECTORY`, holding the file `anthropic-compliance-access-key` with the value, and `run-export.sh` reads that file. `anthropic-compliance-access-key` is the one fixed name in the unit, because the unit and the wrapper have to agree on it and it names nothing about you.

The credential form follows the deployment, because `systemd-creds encrypt` binds its output to the host key at `/var/lib/systemd/credential.secret`, which only root can read: the system manager can decrypt what it produces and an unprivileged user manager cannot.

System unit, with `User=` and `LoadCredentialEncrypted=`: create the encrypted blob as root, typing the key at the prompt. The ciphertext carries no cleartext, so its mode is not what protects the key:

```sh
sudo bash -c 'set -o pipefail; systemd-ask-password "Compliance access key" | systemd-creds encrypt --name=anthropic-compliance-access-key - __CREDENTIAL_SOURCE__'
```

On Ubuntu 22.04, whose systemd 249 has no encrypted form, a system unit keeps `LoadCredential=` and reads a root-owned 0600 file created with the block below; credential setup runs as root before the manager drops to `User=`, so the account never needs to read the file itself.

User unit, with plain `LoadCredential=`: the file holds the key in cleartext, so its mode has to be right before the value exists, and the replacement has to be conditional on the prompt having produced a valid value. The block creates the parent 0700 and the file 0600 before any byte lands in either, writes into a temporary file, validates it against the exporter's own admission rule, and only then moves it into place; run it as the account that owns the unit:

```sh
(
  set -eu
  trap 'rm -f "__CREDENTIAL_SOURCE__.new"' EXIT
  install -d -m 0700 "$(dirname "__CREDENTIAL_SOURCE__")"
  install -m 0600 /dev/null "__CREDENTIAL_SOURCE__.new"
  systemd-ask-password "Compliance access key" > "__CREDENTIAL_SOURCE__.new"
  test -s "__CREDENTIAL_SOURCE__.new"
  python3 -c 'import sys, re; d = open(sys.argv[1], "rb").read(); sys.exit(0 if re.fullmatch(rb"[A-Za-z0-9_-]{20,}", d.rstrip(b"\n")) else 1)' "__CREDENTIAL_SOURCE__.new"
  mv "__CREDENTIAL_SOURCE__.new" "__CREDENTIAL_SOURCE__"
)
```

A failure at any step removes the temporary file and leaves the existing credential untouched, so an update that fails leaves the old key working. The validation does exactly what the wrapper does, which is to strip every trailing newline and nothing else, so a value that passes here is the value the scheduled run exports, and a value with a newline in the middle is refused here rather than at 02:30. `chmod` after the fact is not shown, because under a default umask the file would be world-readable for the window before it.

### macOS - the login keychain

`run-export.sh` reads `security find-generic-password -s __KEYCHAIN_SERVICE__ -a __KEYCHAIN_ACCOUNT__ -w`, which prints the secret and nothing else; the wrapper discards the diagnostics `security` prints on its own and writes one line of its own on failure. Create the item with `-w` last and nothing after it, which prompts twice without echoing:

```sh
security add-generic-password -s __KEYCHAIN_SERVICE__ -a __KEYCHAIN_ACCOUNT__ -w
```

`security` takes whatever follows `-w` as the password, so a line ending `-w -U` stores the literal `-U` and reports success. The item lives in the login Keychain of the account that runs the agent, which is unlocked while that account has a session: one more reason the agent needs a logged-in machine.

### Windows - the secret vault

`run-export.ps1` imports `Microsoft.PowerShell.SecretManagement` and reads `Get-Secret -Name __SECRET_NAME__ -Vault __VAULT_NAME__ -AsPlainText` from the vault registered under that name and from no other, so a secret of the same name in another vault the account has registered is never the one exported under. SecretStore is the vault for a single machine; an organization that already runs Azure Key Vault, HashiCorp Vault or the Windows Credential Manager registers that extension vault instead, and the wrapper's line stays the same. Install and register as the account the task runs as, in Windows PowerShell, since that is the host the task starts:

```powershell
Install-Module Microsoft.PowerShell.SecretManagement -Scope CurrentUser
Install-Module Microsoft.PowerShell.SecretStore -Scope CurrentUser
Register-SecretVault -Name __VAULT_NAME__ -ModuleName Microsoft.PowerShell.SecretStore
Set-SecretStoreConfiguration -Scope CurrentUser -Authentication None -Interaction None
Set-Secret -Name __SECRET_NAME__ -Vault __VAULT_NAME__ -Secret (Read-Host -AsSecureString -Prompt 'Compliance access key')
```

On an account that has never used SecretStore, the first line that touches the store asks you to create a store password; enter one, and the configuration line then turns that requirement off. `Set-SecretStoreConfiguration -Authentication None -Interaction None` removes the password prompt that would otherwise hold a scheduled task open until its execution limit, and it moves the vault's protection from a password to the store's own user-scoped file encryption: anyone who can run code as that account can read the secret. It changes the account's one shared SecretStore, whatever vault names are registered against it. An organization that does not accept that trade uses the Credential Manager or Key Vault extension vault instead. `Read-Host -AsSecureString` never renders the value. `Install-Module` reaches the PowerShell Gallery; on a machine that has never installed a module it first bootstraps the NuGet provider and asks to trust the repository.

The explicit `Import-Module` in the wrapper is not there because `-NoProfile` disables module autoloading, which it does not. It is there so that a machine without the module, or a task account whose module path does not include it, fails at the import with a line naming the module, rather than at `Get-Secret` with a command-not-found error that reads like a typo.

One property of the exporter's admission rule matters on every platform: a stored value carrying stray whitespace, a byte order mark or an embedded newline fails `[A-Za-z0-9_-]{20,}` and the run exits 2 with a message naming the rule and never the value. `run-export.sh` strips trailing newlines from what the store returns and nothing else, `run-export.ps1` passes the stored value through unchanged, and the Linux provisioning block validates exactly what its wrapper exports; on the other two platforms the value is what you typed at the prompt.

## Running in a container

You build the image from the `Containerfile` in this directory. It is published nowhere, so no registry reference exists and you substitute the manifest's placeholder image field. The base is Red Hat's UBI 9 `python-39` image, pinned by its multi-architecture index digest; its interpreter is Python 3.9, the Linux floor in the Platforms section. The image contains `export.py` at `/opt/skarn/export.py` with mode 0555 and `LICENSE` at `/opt/skarn/LICENSE`, and nothing else of the kit. Root owns `/opt/skarn`, and the directory is not writable by the container user, so you cannot replace the exporter from inside the container even under a plain `docker run`. The image runs as uid 1001, the base image's non-root user. Its entrypoint is the exporter and it sets no default arguments: a run with no arguments performs the scheduled incremental export, and every flag on the command line is yours. The image fixes `SKARN_COMPLIANCE_EXPORT_DIR=/export/compliance-export`; the exporter creates that root itself at mode 0700, so mount the volume at `/export`, one level up, and never at the root itself. If you mount the volume at `/export/compliance-export`, the directory pre-exists and is owned by whoever prepared the volume rather than by the exporter: when it carries group or other bits, the exporter's tightening step fails with `export: unexpected failure: PermissionError: Operation not permitted`, and a root-owned 0700 directory fails at the first write instead; either way every run exits 2. A run with no volume at `/export` refuses before any request with `export: the parent of $SKARN_COMPLIANCE_EXPORT_DIR does not exist` and exit 2. You can build over another base with `--build-arg BASE=<ref>`; the pinned base is the supported one.

### Build

```sh
docker build -f integrations/anthropic-compliance/Containerfile -t skarn-compliance-export integrations/anthropic-compliance
```

```sh
podman build -f integrations/anthropic-compliance/Containerfile -t skarn-compliance-export integrations/anthropic-compliance
```

`COPY --chmod` needs BuildKit, the default in Docker 23 and later and native under podman. Build for the architecture of the machine that runs the image: an Apple silicon workstation builds `linux/arm64` by default, and an amd64 node cannot run that image. If your target differs, use `docker buildx build --platform linux/amd64 --load` with the same `-f` and `-t` arguments and context; `--load` puts the result into the local engine, which a `docker-container` builder does not do on its own. A build for both platforms, `--platform linux/amd64,linux/arm64`, cannot be loaded locally and goes to a registry with `--push`. The Containerfile is tested with `docker buildx build --platform linux/amd64` and with `podman build` on Ubuntu, with the self-test run in both images.

### The self-test, with no key

```sh
docker run --rm -v "$PWD/tests/fixtures/compliance/server:/corpus:ro" skarn-compliance-export --self-test /corpus | tail -1
```

This prints `self-test: 8 scenarios passed`. You mount the corpus read-only from the clone; the image contains no copy, so the self-test runs against the corpus on your disk. The self-test needs a writable `/tmp` because it works in a temporary directory. An export needs none: its only temporary file lives inside the export root. If you use a `--read-only` container, add `--tmpfs /tmp` for the self-test only.

### The key, and the export directory

The key reaches the exporter as the environment variable `ANTHROPIC_COMPLIANCE_ACCESS_KEY` and by no other route. Pass it with `--env-file` from a file with mode 0600. Never use `-e NAME=value`, which puts the value in your shell history and in the process list of the machine running the client. With the key absent and the export parent mounted, you can check the refusal:

```sh
mkdir -p export && docker run --rm -v "$PWD/export:/export" skarn-compliance-export; echo "exit=$?"
```

This prints `export: $ANTHROPIC_COMPLIANCE_ACCESS_KEY is not set; the access key is read from that variable and nowhere else` and `exit=2`. To export, put one line in `key.env`, `ANTHROPIC_COMPLIANCE_ACCESS_KEY=<value>`, and use its path:

```sh
docker run --rm --read-only --env-file /path/to/key.env -v /srv/skarn/export:/export skarn-compliance-export --since 2026-08-01T00:00:00Z
```

Later scheduled runs take no flags. For podman, replace `docker` with `podman` and use the mount options for your host below.

Under rootful docker on Linux, make the directory writable by uid 1001 with `chown 1001:0 /srv/skarn/export` once before the first run; a directory left at 0755 owned by you is not writable by the container, and the exporter refuses.

Under rootless podman, the container's uid maps through your user namespace, so use `-v /srv/skarn/export:/export:U` instead of host `chown`: `:U` makes podman chown the source to the mapped identity.

On a host with SELinux in enforcing mode, a bind mount is refused regardless of ownership unless you relabel it, so use `:ro,z` for the corpus mount and `:Z` for the export parent, or `:U,Z` on a rootless SELinux host.

The SELinux options follow podman's and docker's relabeling rules and have not been tested on an SELinux host.

In Kubernetes, none of these host adjustments apply because `fsGroup` on the Pod does the same job.

### Kubernetes

`kubernetes/cronjob.yaml` holds a PersistentVolumeClaim named `skarn-compliance-export` with 20Gi, ReadWriteOnce, and the cluster's default storage class. Its CronJob, also named `skarn-compliance-export`, runs daily at 03:17 UTC with `schedule: "17 3 * * *"` and `timeZone: "Etc/UTC"`, because the watermark, `--since`, and `--until` are all UTC. The `timeZone` field is stable from Kubernetes 1.27, the floor for this manifest. On an older cluster, delete that line and accept the controller's own zone; the posture schema allows the line to be absent and refuses any value other than `Etc/UTC`, because the watermark and every bound the exporter takes are UTC. The CronJob ships with `suspend: true`; keep it suspended until the first run succeeds, as described below. The posture schema requires that line, so leave it in your copy and resume the CronJob with the patch command below rather than by editing the file; every later `kubectl apply` of the file suspends the CronJob again, so patch it back after each apply.

Every substitution point uses the form `__LIKE_THIS__`. Substitute all of them, then check that this prints nothing:

```sh
grep -rn "__[A-Z][A-Z0-9_]*__" integrations/anthropic-compliance/kubernetes/
```

| Placeholder | Substitute |
|---|---|
| `__IMAGE_REF__` | The reference your cluster pulls the image from, or the name you loaded onto every node. |

To get the image onto the nodes, push it to the registry your cluster already pulls from and put that reference in `__IMAGE_REF__`; for a kind cluster, run `kind load docker-image skarn-compliance-export`; on a containerd node, run `podman save --format oci-archive skarn-compliance-export | ctr -n k8s.io --address /run/containerd/containerd.sock images import -`. The `-n k8s.io` selects the namespace the kubelet uses: a bare `ctr images import` lands in containerd's `default` namespace, so the import appears to succeed and the Pod still fails to pull. Confirm with `crictl images`, which asks the Container Runtime Interface (CRI) the kubelet uses, rather than `ctr images ls`. If you use a private registry, add `imagePullSecrets` to the Pod or its ServiceAccount; the manifest carries none because the Secret name is yours. The manifest sets `imagePullPolicy: IfNotPresent`.

The manifest projects the key through `env[].valueFrom.secretKeyRef` from a Secret named `skarn-compliance-export-key`, key `access-key`; it never carries a value. Create the Secret from your secret store without putting the value on a command line, for example by piping the store's read into `--from-file`. Supply no trailing newline: the exporter's admission rule requires 20 or more characters from `[A-Za-z0-9_-]`, and a newline fails it. In this command, replace `your-secret-store read skarn/compliance-access-key` with your own tool's read command:

```sh
printf '%s' "$(your-secret-store read skarn/compliance-access-key)" | kubectl create secret generic skarn-compliance-export-key --from-file=access-key=/dev/stdin
```

Apply the manifest:

```sh
kubectl apply -f integrations/anthropic-compliance/kubernetes/cronjob.yaml
```

The Pod runs as non-root with `fsGroup: 1001`, `fsGroupChangePolicy: OnRootMismatch`, the `RuntimeDefault` seccomp profile, no service account token, and a `kubernetes.io/os: linux` node selector; the container drops all capabilities, forbids privilege escalation, and runs with a read-only root filesystem. The manifest deliberately omits `runAsUser`: the image declares a numeric user, which lets the kubelet satisfy `runAsNonRoot: true` without a specified uid. `fsGroup` makes the mounted volume writable by uid 1001 and applies to `/export`, the mount point, never to the export root the exporter creates and owns. `fsGroupChangePolicy: OnRootMismatch` matters after the first run: the default policy walks the volume recursively on every mount and adds group access to everything it finds, which would widen the 0600 transcripts from the first run, and the exporter never re-tightens a file it wrote earlier. Your volume plugin must honor the field; a Container Storage Interface (CSI) driver that manages ownership itself ignores it. Verify it on your driver by mounting the populated claim from a second Pod and checking that organization directories remain 0700 and transcripts 0600. `concurrencyPolicy: Forbid` serializes the CronJob's own Jobs only: a Job you create by hand runs beside a scheduled one on the same claim, and the exporter has no lock, so keep the CronJob suspended while you run one. `backoffLimit: 0` and `restartPolicy: Never` leave the retry budget per request to the exporter; a Job-level retry would re-run the whole walk without that knowledge. A failed export leaves the watermark untouched, so the next scheduled run re-walks the same window; the failure window after the watermark write is covered below. You own the capacity setting `activeDeadlineSeconds: 3600`; it is not a bound derived from the exporter, because `--max-wait-seconds` bounds one request's waiting and nothing bounds a run. When the deadline is exceeded, the Job ends `DeadlineExceeded`, Kubernetes kills the Pod mid-walk, and the watermark is preserved. If two consecutive runs end `DeadlineExceeded`, treat that as a capacity signal and raise the value, measuring against the wall time of the first run: a window that only grows never catches up. `startingDeadlineSeconds: 600` makes a controller outage either start the run late or skip it. Both history limits are 3; `export-log.jsonl` in the export root holds the durable record after Job objects disappear. Resources request 50m CPU and 128Mi and limit CPU to 500m and memory to 512Mi; the exporter is input/output-bound and paces itself at eight requests per second.

### The first run

Your first run needs `--since`. The form `kubectl create job --from=cronjob/<name> -- --since <t>` does not work because `--from` and a command override are mutually exclusive, and the trailing words would replace the entrypoint anyway. Generate the Job as JSON, set the container's `args` after asserting that there is exactly one container and no `args` yet, assert the args, and create:

```sh
JOB="skarn-compliance-export-init-$(date -u +%Y%m%d%H%M%S)"
kubectl create job "$JOB" --from=cronjob/skarn-compliance-export --dry-run=client -o json > init-job.json
python3 - <<'PY'
import json
path = "init-job.json"
d = json.load(open(path))
c = d["spec"]["template"]["spec"]["containers"]
assert len(c) == 1, len(c)
assert "args" not in c[0], "the generated Job already carries args"
c[0]["args"] = ["--since", "2026-08-01T00:00:00Z"]
json.dump(d, open(path, "w"), indent=2)
PY
python3 -c "import json,sys; a=json.load(open('init-job.json'))['spec']['template']['spec']['containers'][0]['args']; sys.exit(0 if a == ['--since','2026-08-01T00:00:00Z'] else 1)"
kubectl create -f init-job.json
```

If you have `kubeconform`, validate the edited document against the Kubernetes schema between the edit and the create, with `SCHEMA_LOC` set as in the section on checking your copy of the manifest below:

```sh
kubeconform -strict -kubernetes-version 1.27.0 -schema-location "$SCHEMA_LOC" init-job.json
```

The Job name carries a UTC timestamp because a Job object survives its own failure, and a second attempt under the same name is refused with `AlreadyExists`. Give every later hand-created backfill Job a fresh name the same way. Watch it with `kubectl logs job/$JOB` and `kubectl get job $JOB`. Once the log ends with the summary line and `.watermark.json` exists on the claim, run the barrier from the next section so the Pod has released the claim, then resume the schedule:

```sh
kubectl patch cronjob skarn-compliance-export -p '{"spec":{"suspend":false}}'
```

### If the first run fails

A failed Job does not mean there is no watermark. The exporter writes the watermark and then appends the run log, so a failure between the two, or a Pod killed by `activeDeadlineSeconds` in that window, leaves an advanced watermark behind a Job that ended non-zero. If you re-run with the original `--since`, it either becomes a bounded backfill that never writes the watermark when the value is older than the stored one, or refuses when the value is later. Read the watermark first and branch on it, but only after every exporter Job in the namespace has reached a terminal condition and every Pod of theirs a terminal phase. On Kubernetes 1.27 through 1.30, a Job can report `Failed` while its Pods still run, and the CronJob controller drops such a Job from its `status.active` list at that moment, so neither the Job status nor the active list alone says whether an exporter is still writing to the claim. The barrier below lists every Job whose name starts with `skarn-compliance-export`, which covers the scheduled Jobs and every hand-created one, waits for each to carry a `Complete` or `Failed` condition, then waits for their Pods, and fails closed on a failed read: an unreachable API server or an expired credential stops the sequence rather than releasing it. A context or namespace that is reachable but wrong answers with two empty lists and does release it, so confirm `kubectl config current-context` and the namespace before you run it.

```sh
wait_for_exporter_jobs() {
  local deadline err live rc remaining scratch
  deadline=$(( $(date +%s) + 300 ))
  scratch="$(mktemp -d "${TMPDIR:-/tmp}/skarn-barrier.XXXXXX")" || return 1
  err="$scratch/err"
  while :; do
    remaining=$(( deadline - $(date +%s) ))
    if [ "$remaining" -le 0 ]; then
      printf 'barrier: exporter Jobs or Pods did not finish within 300s\n' >&2
      rm -f "$scratch/jobs" "$scratch/pods" "$err"; rmdir "$scratch"
      return 1
    fi
    { kubectl get job -o json --request-timeout="${remaining}s" > "$scratch/jobs" 2>"$err" \
      && kubectl get pod -o json --request-timeout="${remaining}s" > "$scratch/pods" 2>>"$err"; } && rc=0 || rc=$?
    if [ "$rc" -ne 0 ]; then
      printf 'barrier: kubectl failed with exit %d; NOT releasing\n' "$rc" >&2
      cat "$err" >&2
      rm -f "$scratch/jobs" "$scratch/pods" "$err"; rmdir "$scratch"
      return 1
    fi
    live="$(python3 - "$scratch/jobs" "$scratch/pods" <<'PY'
import json, sys
prefix = "skarn-compliance-export"
jobs = json.load(open(sys.argv[1]))["items"]
pods = json.load(open(sys.argv[2]))["items"]
for job in jobs:
    if not job["metadata"]["name"].startswith(prefix):
        continue
    conditions = job.get("status", {}).get("conditions") or []
    if not any(c.get("type") in ("Complete", "Failed") and c.get("status") == "True" for c in conditions):
        print("job/" + job["metadata"]["name"])
for pod in pods:
    if not (pod["metadata"].get("labels") or {}).get("job-name", "").startswith(prefix):
        continue
    if pod.get("status", {}).get("phase") not in ("Succeeded", "Failed"):
        print("pod/" + pod["metadata"]["name"])
PY
)" && rc=0 || rc=$?
    if [ "$rc" -ne 0 ]; then
      printf 'barrier: could not read the Job and Pod lists (exit %d); NOT releasing\n' "$rc" >&2
      rm -f "$scratch/jobs" "$scratch/pods" "$err"; rmdir "$scratch"
      return 1
    fi
    if [ -z "$live" ]; then
      rm -f "$scratch/jobs" "$scratch/pods" "$err"; rmdir "$scratch"
      return 0
    fi
    sleep 5
  done
}

wait_for_exporter_jobs || exit 1
```

You paste this into your own shell, so the function returns non-zero rather than calling `exit` inside its loop. It releases only when both lists were read successfully, every exporter Job carries a terminal condition, and no exporter Pod is outside a terminal phase; a Job whose Pod has not been created yet does not pass, because the Job has not finished, and a failed Job that the CronJob no longer lists as active still counts while a Pod of its is running. It takes no argument and is the same barrier for the first run and for every later backfill. `kubectl wait --for=delete` is the wrong instrument here because nothing asks the Pods to be deleted and a finished Pod stays so you can read its logs; a phase wait matches one phase while a failed attempt ends in the other.

If you do not need the failed Job's logs, you can instead run `kubectl delete job "$JOB" --cascade=foreground` followed by `kubectl wait --for=delete pod -l job-name="$JOB" --timeout=300s`. If a barrier expires, investigate before proceeding: a Pod that does not reach a terminal phase might still hold the volume.

Read the watermark from the claim with the command below, substituting your image reference in both places; the override carries the CronJob's pull policy, node selector and security settings so the reader starts from a node-loaded image, lands on a Linux node and is admitted where the CronJob is. The same command tells you whether the export is current: read `last_run_started_at` and `updated_at_gte`. You cannot answer that with `--profile`, whose content-free report carries only a boolean for the watermark's presence.

```sh
kubectl run skarn-compliance-watermark --rm -i --restart=Never --image=__IMAGE_REF__ --overrides='{"spec":{"automountServiceAccountToken":false,"nodeSelector":{"kubernetes.io/os":"linux"},"securityContext":{"runAsNonRoot":true,"fsGroup":1001,"fsGroupChangePolicy":"OnRootMismatch","seccompProfile":{"type":"RuntimeDefault"}},"containers":[{"name":"read","image":"__IMAGE_REF__","imagePullPolicy":"IfNotPresent","command":["/bin/cat","/export/compliance-export/.watermark.json"],"securityContext":{"allowPrivilegeEscalation":false,"readOnlyRootFilesystem":true,"capabilities":{"drop":["ALL"]}},"volumeMounts":[{"name":"export","mountPath":"/export","readOnly":true}]}],"volumes":[{"name":"export","persistentVolumeClaim":{"claimName":"skarn-compliance-export"}}]}}'
```

The claim is ReadWriteOnce, so this Pod must land where the claim can attach. If it stays in `ContainerCreating` with a Multi-Attach event, it is waiting for the previous Pod to release the volume; the barrier above makes that release happen before you proceed.

If the file is absent, the read prints `No such file or directory` and the Pod exits non-zero. Re-run the first-run sequence with the same `--since` under a fresh Job name. If the previous attempt ended `DeadlineExceeded`, increase `activeDeadlineSeconds` in `init-job.json` before you validate and create it.

If the file is present and parses, the first run effectively succeeded even though the Job failed. Do not pass `--since` again. Resume the CronJob with the patch above and let the next scheduled run walk from the recorded point.

Pass the barrier before reading the watermark, creating any replacement Job, or patching the CronJob back to `suspend: false`. Every later backfill follows the same sequence: suspend, run the barrier, run the one-off Job under a fresh name, and resume.

### Egress and the self-test in the cluster

The exporter connects to `api.anthropic.com` on 443 and to nothing else, and it honors `https_proxy` and `HTTPS_PROXY`. An egress NetworkPolicy for it allows that destination plus the cluster's DNS service. This kit ships no policy because its shape depends on the Container Network Interface (CNI), the DNS service name, and whether egress leaves through a gateway or a proxy. An unreachable destination ends the run with a `transport_exhausted` error class and exit 1, which reads like a vendor problem. Before you trust the schedule, run the one-off Job form once with `--dry-run` appended to the args. For a `--self-test` run inside the cluster, add an `emptyDir` volume mounted at `/tmp` to a one-off Job: this is the one case that needs a writable `/tmp`, and the scheduled export needs none.

### Checking your copy of the manifest

With `kubeconform` installed, you can run two validation passes against your edited copy; you do not need it to use the kit. The first validates against the Kubernetes schema at the 1.27 floor and at 1.31 from a pinned schema commit. The second validates the CronJob against `kubernetes/posture/cronjob.json`, a JSON Schema that requires the posture above by value and fails with the path of the offending field. It skips the PersistentVolumeClaim, for which the posture directory deliberately has no schema, so expect one skipped resource:

```sh
SCHEMA_LOC='https://raw.githubusercontent.com/yannh/kubernetes-json-schema/07b64c5376535fbbd6fb9910621e1a41f7613c14/{{ .NormalizedKubernetesVersion }}-standalone{{ .StrictSuffix }}/{{ .ResourceKind }}{{ .KindSuffix }}.json'
kubeconform -strict -kubernetes-version 1.27.0 -schema-location "$SCHEMA_LOC" -summary integrations/anthropic-compliance/kubernetes/cronjob.yaml
kubeconform -strict -kubernetes-version 1.31.0 -schema-location "$SCHEMA_LOC" -summary integrations/anthropic-compliance/kubernetes/cronjob.yaml
kubeconform -schema-location 'integrations/anthropic-compliance/kubernetes/posture/{{ .ResourceKind }}.json' -ignore-missing-schemas -summary integrations/anthropic-compliance/kubernetes/cronjob.yaml
```

The first two print `Summary: 2 resources found in 1 file - Valid: 2, Invalid: 0, Errors: 0, Skipped: 0`. The third prints `Summary: 2 resources found in 1 file - Valid: 1, Invalid: 0, Errors: 0, Skipped: 1`. The schema file uses a lowercase name because kubeconform lowercases the kind when it expands `{{ .ResourceKind }}`. Compare the whole summary line rather than the exit status: `-ignore-missing-schemas` turns a schema it cannot find into a skip. The schema-only pass accepts a manifest with `runAsNonRoot` deleted, one that sets the key as a literal `value:`, one that adds a capability under `capabilities.add`, and one that mounts an `emptyDir` at `/export` instead of the claim; the posture pass rejects each. The container object is closed: a field outside `name`, `image`, `imagePullPolicy`, `args`, `workingDir`, `env`, `volumeMounts`, `securityContext`, `resources`, and the two termination message fields fails the posture pass, so `command` and `envFrom` cannot appear; an `args` entry outside the schedule tuning flags (`--overlap-minutes`, `--reconcile-days`, `--max-bytes`, `--max-wait-seconds`, `--verbose`) and their numeric values is refused, including an abbreviated flag and a `$(VAR)` reference the kubelet would expand, because a copied `--since` would turn every run into a bounded backfill that never advances the watermark and a `--dry-run` would make every run succeed without exporting; an env entry other than the key must be named `HTTPS_PROXY` or `https_proxy`, the two variables the exporter honors, so a copy cannot move the root off the claim with `SKARN_COMPLIANCE_EXPORT_DIR`, load code before the exporter through `PYTHONPATH` or `LD_PRELOAD`, or change what the interpreter trusts through `SSL_CERT_FILE`; and a mount under `/export/` or under `/opt`, `/usr`, `/lib`, `/lib64`, `/bin` or `/sbin`, where the image's interpreter and the exporter live, a `hostPath` volume, a projected service account token, an init container, a host namespace, a read-only export mount, and a `parallelism` or `completions` above 1 are each refused by name.

### Refreshing the base image

The pinned digest is the multi-architecture index digest of `registry.access.redhat.com/ubi9/python-39`, read from the registry on 2026-09-06. A rebuild picks up RHEL 9 errata only when the pin moves. Read the current index digest below. If it differs, replace the digest in the Containerfile's `ARG BASE` line, then rebuild and run the self-test inside the new image before you use it:

```sh
skopeo inspect --raw docker://registry.access.redhat.com/ubi9/python-39:latest > index.json \
  && test -s index.json \
  && shasum -a 256 index.json | cut -d' ' -f1
```

With docker and no skopeo, `docker buildx imagetools inspect --raw` returns the same bytes, so the same three steps apply:

```sh
docker buildx imagetools inspect --raw registry.access.redhat.com/ubi9/python-39:latest > index.json \
  && test -s index.json \
  && shasum -a 256 index.json | cut -d' ' -f1
```

`--raw` returns the index document itself on any host, so the SHA-256 of those bytes is the index digest by construction, whereas the non-raw form resolves the reference against the host platform and fails on macOS because the index carries Linux entries only.

The document goes to a file whose non-emptiness you test before hashing it, and `&&` chains the three steps, because `skopeo ... | shasum -a 256` prints the digest of the empty string and exits 0 when skopeo fails.

A hand-written `curl` is not a substitute because the registry answers a different digest depending on the `Accept` header, and a bare request gets a deprecated single-architecture manifest rather than the index `docker pull` resolves.

Where you have podman installed, `podman manifest inspect registry.access.redhat.com/ubi9/python-39:latest` shows the same index in re-serialized form, which is enough to read the per-platform digests but not to hash: the digest is the SHA-256 of the raw bytes, which only the two commands above write to a file unchanged.

## What to send back when validating a live export

An organization running the exporter against real data can send back a shape report that lets the maintainers confirm the documented schema matches the live one, without sending a transcript, an identifier, or a path:

```sh
python3 integrations/anthropic-compliance/export.py --profile "$SKARN_COMPLIANCE_EXPORT_DIR" > shape.json
```

On Windows, in PowerShell, capture the report and write it through an encoder that emits no byte order mark. Windows PowerShell 5.1 writes a `>` redirect as UTF-16 with a byte order mark and its `Out-File -Encoding utf8` writes UTF-8 with one, and a strict JSON parser accepts neither:

```powershell
$shape = Join-Path $PWD 'shape.json'
$report = py -3 integrations\anthropic-compliance\export.py --profile $env:SKARN_COMPLIANCE_EXPORT_DIR
[System.IO.File]::WriteAllText($shape, (($report -join "`n") + "`n"), (New-Object System.Text.UTF8Encoding($false)))
```

The report carries, and this list is exhaustive: per object type (the document, the session envelope, the user object, the message, each content block type, the tool-result entry, the provenance object, the export object and its params, the run-log record with its list walks and their params, files and errors entries, and the watermark) the set of field names present and the JSON type of each, where a name is reproduced only when it is lowercase `snake_case` of at most 32 bytes in total, with an optional dotted second segment (`schemaVersion` excepted) and is otherwise counted under `field_names_outside_grammar`; the values seen for `provenance.type`, `provenance.reason`, `role`, block `type`, `product_surface`, and the run-log error class and message vocabularies, reproduced only when a value is `null` or lowercase `snake_case` of at most 32 bytes and otherwise counted under `enum_values_outside_grammar` without being reproduced; the exact bracketed marker strings observed on truncated text blocks, restricted to the vendor's placeholder constants; counts of truncated `tool_use`, `tool_result`, and text blocks; a histogram of messages per session; the count of sessions and the count of organization directories; the run-log record, list-walk, request-id, file, and error counts; the transcript complete, incomplete, and request-id counts; the count of files under the root that could not be opened or parsed and, inside the run-log counts, the count of run-log files or lines that could not be read; whether a watermark file is present; and the schema version and the exporter version.

The report never carries: message content of any kind, a session id, a user id, an email address, a workspace id, an organization uuid, or a filesystem path. Counts and organization cardinality are shape; an organization uuid is an identifier, and the report gives the number of directories without naming one.

Two independent layers enforce that. When `$ANTHROPIC_COMPLIANCE_ACCESS_KEY` is set, the serialized report passes the same reflection guard as every other output. Whether or not it is set, an assertion over the serialized report refuses it outright if any string value exceeds 64 bytes, other than an allowed truncation marker, or matches an identifier shape: the `clls_`, `clsm_`, `user_`, and `wrkspc_` prefixes, or a bare UUID. A hit prints nothing at all and exits 2; the report is never trimmed and printed. A reviewer inside your organization can clear the report by reading this section rather than by auditing the JSON.

## Platforms

The exporter runs on Linux, macOS and Windows under the standard library alone, and the interpreter floor is per platform. On Linux and macOS the floor is Python 3.9, because RHEL 9 ships 3.9 as its default interpreter and Red Hat supports it for the whole RHEL 9 life cycle, and the macOS Command Line Tools ship 3.9.6 as `/usr/bin/python3`, so a higher floor on either would exclude operators for nothing. On Windows the floor is Python 3.11, and that is a support decision rather than a claim about what exists: python.org still lists a 3.9.13 installer, but that 2022 build is the last Windows binary the 3.9 line received and it has no ARM64 build, so the kit does not support an interpreter with years of unfixed issues and no native build for the hardware the kit is otherwise tested on. The kit's offline commands are tested on eight interpreters: Linux at 3.9 and 3.14, Windows x64 at 3.11 and 3.14, Windows ARM64 at 3.13, the macOS Command Line Tools interpreter and 3.14 on macOS, and Red Hat's RHEL 9 interpreter image at 3.9.

On Windows the commands on this page use the `py` launcher, which the python.org installer provides. Where the launcher is absent, replace the whole `py -3` with `python`; `python -3` is not a valid invocation.

The Linux units are tested on Ubuntu 24.04 with systemd 255. Ubuntu 22.04 ships systemd 249, which has `LoadCredential=` and not `LoadCredentialEncrypted=`, so a 22.04 host uses the plain form; RHEL 9 ships systemd 252 and has both.

### Where the export root is

`--out` wins everywhere. Without it, `SKARN_COMPLIANCE_EXPORT_DIR` is used when set, on every platform. Without either, Linux and macOS use `$XDG_DATA_HOME/skarn/compliance-export/` when `XDG_DATA_HOME` is set and `~/.local/share/skarn/compliance-export/` otherwise, and Windows uses `%LOCALAPPDATA%\skarn\compliance-export`. Windows does not consult `XDG_DATA_HOME`, which is a POSIX desktop convention, and never expands `~` for its default, because Python expands a tilde on Windows from `USERPROFILE` while the `skarn` binary expands it from `HOME` first, so a Git Bash, `MSYS2` or `Cygwin` shell that sets `HOME` would otherwise make the writer and the reader disagree without a word from either. `SKARN_COMPLIANCE_EXPORT_DIR`, `XDG_DATA_HOME` and, on Windows, `LOCALAPPDATA` must each be absolute and non-empty when present, where absolute on Windows means a drive letter or a UNC prefix; a relative or empty value is refused with exit 2 and a message naming the variable and the rule, before any request is built. When the root is the platform default the exporter creates every missing component of the path under the home. When the root came from `--out` or from `SKARN_COMPLIANCE_EXPORT_DIR` the parent must already exist, so a typo lands as exit 2 rather than as a new tree in an unexpected place.

### What protects the store

On Linux and macOS: the root and every organization directory are created with mode 0700, every transcript and both sidecars are written with mode 0600, and a pre-existing root with group or other bits is tightened to 0700 with one line on stderr.

On Windows the exporter applies no POSIX mode and contains no access control list code. That is a decision against owning a hand-built security descriptor for a platform this project can exercise on one runner image, not a consequence of the standard-library rule, since `ctypes` is in the standard library. What protects the store is inheritance: `%LOCALAPPDATA%` is already private to the user, so the default root and everything under it inherits that access control list. A directory this exporter creates carries a restrictive access control list derived from the 0700 mode on Python 3.11.10, 3.12.5, 3.13 and later, and inherits its parent's access control list on an older patch release. For an `--out` outside the user profile, inheritance is a precondition you arrange yourself, on a directory you have just created, because `/inheritance:r` removes inherited entries and leaves any explicit grant to another principal in place:

```powershell
$sid = [System.Security.Principal.WindowsIdentity]::GetCurrent().User.Value
icacls C:\exports\compliance /inheritance:r /grant:r "*${sid}:(OI)(CI)F"
```

Verify the result by reading the complete access control list by security identifier rather than by display name, because `BUILTIN\Users` and `Everyone` are English strings that a localized Windows does not use.

Two further Windows notes. Windows does not let the exporter flush a directory entry to disk, so after the first file it writes in a run it prints one line saying so; the file bytes are flushed, and only the rename's directory entry waits for the operating system's own write-back. And every filename rule is enforced on every platform, not only on Windows: a session id or organization value longer than 128 characters, or equal to a Windows reserved device name (`CON`, `PRN`, `AUX`, `NUL`, `COM1` to `COM9` and `LPT1` to `LPT9`, in any letter case), is refused as `schema` with one fixed line on stderr per rule per run that never echoes the value, and in a case-insensitive directory a session whose id differs from an existing transcript's stem only by letter case is refused rather than written over it.

## The export contract

The three sections that follow define the files the exporter writes and the rules `skarn` reads them by.

### Export layout

<!-- contract:layout -->
- Root directory: `$SKARN_COMPLIANCE_EXPORT_DIR` if set; else on Linux and macOS `$XDG_DATA_HOME/skarn/compliance-export/`, else `~/.local/share/skarn/compliance-export/`; on Windows `%LOCALAPPDATA%\skarn\compliance-export`, with `XDG_DATA_HOME` not consulted and `~` never expanded there. Each variable must be absolute and non-empty when set. On the `skarn` side, a `sessions_path` under `tools.claude` in `~/.skarn.json` overrides it.
- Layout: `<root>/<organization_uuid>/<session_id>.json`, one file per local session. `session_id` is the API's `clls_...` id; a filename whose stem is outside `[A-Za-z0-9_]` is skipped and counted as unreadable by the scanner. The scanner takes the session's discovery identity from the stem and the parser takes it from the body's `session.id`; the exporter writes the two equal, and a fixture that deliberately breaks the stem rule is the one place they differ.
<!-- /contract:layout -->

### File body

<!-- contract:file-body -->
- File body: `{"schemaVersion": 1, "session": <the session object from the LIST endpoint, so email_address is present when the API resolved it>, "messages": [<every page's data[] concatenated, order asc, verbatim>], "export": {"exported_at": <RFC3339>, "exporter": "skarn-compliance-export/<version>", "run_id": <UUIDv4, one per exporter run, identical in every file that run wrote and in the run-log record for that run>, "endpoint": <the messages path the transcript was read from, with the session id substituted>, "params": <object: the query parameters the messages walk used, at least order, limit, tool_use_input_max_bytes and tool_result_max_bytes>, "tool_use_input_max_bytes": <int>, "tool_result_max_bytes": <int>, "request_ids": [<the request-id header of the FINAL page of every completed walk this file required, and of no other page: the session's final messages page, plus the final page of a refetch walk when a truncated tool block triggered one, so an ordinary session carries one id and a refetched session carries two>], "complete": <bool: next_page reached null>}}`. Message objects are written exactly as returned (id, role, model, created_at, provenance, content blocks with their truncated flags), including a content block whose `type` the exporter does not recognize, which is written through unchanged. Nothing is masked on write; the engine's redaction gate masks on every output surface, as it does for every store. The file carries no hash of itself: the per-file SHA-256 of the bytes as written belongs in the run log, because a hash stored inside the bytes it covers cannot be verified.
- File mtime is set to the session's `updated_at` so the `--hours`/`--since` mtime prefilter works unchanged.
- Permissions: on Linux and macOS the export root and every organization directory under it are created 0700, and every transcript file and both sidecars are written 0600. On Windows no POSIX mode is applied; the store relies on the access control list it inherits, and a directory the exporter creates carries a restrictive ACL derived from the 0700 mode on Python 3.11.10, 3.12.5, 3.13 and later. An export is a second copy of transcripts the vendor retains for 6 years by default, or for the organization's custom or HIPAA period, so the store is treated as credential-adjacent from the moment it is created rather than tightened afterward.
<!-- /contract:file-body -->

### Sidecars

<!-- contract:sidecars -->
- Sidecars in the root: `.watermark.json`, carrying exactly `schemaVersion`, `updated_at_gte` and `last_run_started_at`, and `export-log.jsonl`, one record per run carrying EXACTLY these eleven keys and no other: `run_id`, `started`, `finished`, `list_walks`, `sessions_listed`, `sessions_written`, `messages_written`, `truncated_blocks_seen`, `unavailable_turns_seen`, `files` and `errors`.
- Run-log `list_walks` is an ARRAY, one entry per COMPLETED list walk, each carrying exactly `endpoint` (the list path walked), `params` (an object carrying `limit` plus whichever of `created_at.gte`, `created_at.lt` and `updated_at.gte` that walk used, and nothing else) and `request_id` (the request-id header of that walk's final page, and of no other page). A run performs an incremental walk and, when a reconciliation pass is requested, a second widened one, so the array holds one entry or two; a run that issued no list request at all carries an EMPTY array. It is an array rather than three scalar fields because a scalar cannot describe zero walks or two, and a null-filled scalar would be a field the contract otherwise forbids.
- Run-log `files` is an array of `{path, sha256}` covering every transcript file the run wrote and neither sidecar, where `path` is a normalized root-relative path with forward slashes on every platform, no leading separator, no drive letter and no `.` or `..` segment, so it can only ever name a file inside the export root.
- Run-log `errors` is an array of `{session_id, class, status, message}` objects with exactly those four keys: `session_id` is a `clls_` string or null, `class` is one of `terminal`, `retryable` or `schema`, `status` is an integer HTTP status or null, and `message` is one of a CLOSED vocabulary that covers every outcome the exporter can end on, so no fault is unserializable and no free-text reason can smuggle transcript content into the log. The mapping is exhaustive and fixed: `auth` (401 or 403, class terminal); `not_found` (a 404 the retrieve endpoint confirmed, class terminal, and the same entry records a zero-data-retention session, which arrives on the wire as an ordinary 404 and carries no field distinguishing it); `rate_limited_exhausted` (429 after the attempt or wait budget ran out, class retryable); `server_error_exhausted` (any 5xx after the retry budget ran out, class retryable); `transport_exhausted` (a connection, TLS, timeout or read failure after the retry budget ran out, class retryable, status null); `protocol_status` (a 1xx, a non-200 2xx, or any other 4xx, class terminal, because a status the contract does not model is a contract drift rather than a transient); `cursor_expired_exhausted` (an expired-cursor 400 after the restart budget ran out, class retryable); `cursor_cycle` (a page whose cursor repeats one already seen, class retryable, status null); `schema` (a missing or invalid field, a duplicate message id whose objects conflict, a malformed session, message or organization id, or an organization directory the writer refused because it is a symbolic link or junction or resolves outside the export root, class schema); `serialization` (the writer could not serialize a record it received, class schema, status null); `key_reflected` (the guard found the access key in something about to be written or logged, class terminal, status null); and `unclassified` (the explicit fallback for a fault none of the above names, class retryable, so an unknown ending preserves the watermark rather than advancing past a window nobody understood). NEVER content, NEVER the key.
- The `skarn` binary's scanner (not the exporter's `--profile` walk, which has its own dot rule) descends exactly one level into the directories at the root and reads the regular `*.json` files whose stem matches `[A-Za-z0-9_]+`; a dot-prefixed JSON file inside an organization directory fails that stem rule and counts as unreadable rather than being skipped. The two root sidecars are files at the root, outside the one level the walk reads, so neither is read as a transcript.
<!-- /contract:sidecars -->

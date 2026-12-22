# Distributing Skarn licenses to a fleet

A Skarn license is a file, not an account. It is an Ed25519-signed token that `skarn` verifies offline against keys built into the binary, with no seat check-in and no validation call. The only license command that opens a connection is `skarn license renew`, which you run on purpose. Distribute the file like any other credential-grade config file.

What needs which license ([EDITIONS.md](https://github.com/skarn-security/skarn-dist/blob/main/EDITIONS.md) has the full table):

- No license: `skarn assess`, the recall commands, `skarn serve` outside its Security scan, and the guard in audit mode.
- A registered license of any tier, the free one included: `skarn check`, its `--drop` artifacts, and the `skarn serve` Security scan. Without one, `check` exits 7.
- A paid tier: `skarn guard --guard-mode enforce`, and the policy features (`--policy`, `--audit-log`, a baseline directory).

So in an audit-first rollout ([README-rollout.md](README-rollout.md)), a machine that runs scheduled `check --drop` collection needs the free license, and it needs a paid one only when you switch it to enforce.

## How `skarn` finds a license

1. `SKARN_LICENSE`: the token itself, in an environment variable.
2. `SKARN_LICENSE_FILE`: the path to a license file.
3. `$XDG_CONFIG_HOME/skarn/license`, or `~/.config/skarn/license` when `XDG_CONFIG_HOME` is unset.

`skarn license` with no argument reports which source won, the licensee, org, tier, seats and expiry. Run it on a machine to confirm what actually resolved.

## Channel 1: a file per user

Deliver the license file through your MDM to `~/.config/skarn/license` (or `$XDG_CONFIG_HOME/skarn/license`) for each user, mode 0600. That is the path `skarn license <file>` writes when a developer installs a license themselves, so the two are indistinguishable to `skarn`. Jamf, Kandji and Intune can each place a file at a per-user path; handle it with the same tooling you use for SSH keys or API credentials.

## Channel 2: one file per machine

For a shared machine where the license should apply to every account, such as a build server, a shared CI runner or a container base image, put the license at a machine-wide path, for example `/etc/skarn/license`, owned by root with mode 0644 (or 0640 with a group that every account running `skarn` shares). Set `SKARN_LICENSE_FILE=/etc/skarn/license` in the machine environment: an `/etc/environment` entry, a systemd `EnvironmentFile`, or an `ENV` line in the image.

## Channel 3: an environment variable in CI

For an ephemeral CI job, put the token in your CI platform's secret store and expose it as the masked variable `SKARN_LICENSE`. No file reaches the runner's disk. `skarn license --json` confirms the license resolved; no `skarn` command prints the token.

## Never in a shell startup file

Do not `export SKARN_LICENSE=...` in `.bashrc`, `.zshrc`, `.profile` or any other file a shell sources at startup. An MDM tool cannot manage a user's dotfiles, so the license drifts out of your control the first time the user edits the file. And a value in every shell session ends up in terminal recordings, `script` output and AI coding assistant transcripts, which is the exposure Skarn itself detects.

## Verifying a rollout

On each machine, `skarn license` (or `skarn license --json` in a script) reports the resolved state, source and expiry; run it after deployment to confirm the channel worked. `skarn doctor` reports the same state in its `license` check, so one `doctor` run fanned out across the fleet covers it. To find the machines whose license needs renewing, select `renewal_due == true` or a `state` of `grace`, `fallback`, `expired` or `soft_expired` (an expired free license, renewed at https://getskarn.com/free) in `skarn license --json`. The doctor `license` check names `skarn license renew` as the fix for a paid license with 30 or fewer whole days left (a warning) and for an expired one (a failure), `skarn license <file>` for a license in grace or fallback, and https://getskarn.com/free for an expired free license; a bare `warn` does not identify them, because a missing license also warns. `skarn license renew` writes the installed license file by default. On a machine where `SKARN_LICENSE` selects the license, the token in that variable still overrides the renewed file and the command says so, so the operator also replaces the token in the secret that carries `SKARN_LICENSE`; `skarn license renew` never changes that secret. On a machine where `SKARN_LICENSE_FILE` selects the license (`SKARN_LICENSE` is unset or empty, since a non-empty `SKARN_LICENSE` takes precedence) and names another file, that file still overrides the renewed one and the command says so: deploy the renewed license to that file through the channel that placed it, with the fleet's owner, group and mode. `skarn license renew --output <that file>` also renews it in place: on macOS and Linux it writes the file with mode 0600, owned by the account that runs skarn, so use it only where that account is the file's only reader; on Windows the file takes the default permissions of its folder. When `SKARN_LICENSE_FILE` selects the license and names the installed license file with the same path spelling, a plain `skarn license renew` updates it and prints no note.

`skarn license` names the reason a present license does not work (expired, revoked, or signed by an unknown key), so a broken license is distinguishable from a missing one.

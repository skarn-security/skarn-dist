# Fleet integration

This kit turns per-machine Skarn scans into one fleet report. Each machine writes a redacted scan artifact, called a drop, into a directory. Your own transport (a synced share, a bucket, an MDM-collected folder) moves the drops to one host, or, where you have none, `skarn-send` sends them to a `skarn-collect` host you run ([Fleet collection without MDM](send/README.md)). On that host `skarn fleet aggregate` assembles them into `fleet.json`, `skarn serve --fleet` renders it, and `skarn fleet readout` turns it into a monthly summary for leadership. `skarn` transmits nothing itself: every drop is produced by your organization and moved by its own transport or by the sender and collector it runs, on infrastructure it controls.

Start with [README-collection.md](README-collection.md) if no machine is dropping yet. It covers what each machine runs, the scheduling units under `schedule/` for macOS, Linux and Windows, and how the project scope keeps one client's work out of another client's report. This page covers the consuming half.

## What this kit contains and what it needs

Skarn delivers this kit to Enterprise customers and evaluators as a bundle; ask through the contact on https://getskarn.com. The bundle holds the kit at `integrations/fleet/` and the sample drops and aggregates it refers to at `tests/fixtures/fleet/`. Run the commands on these pages from the bundle's root.

The kit is MIT-licensed ([LICENSE](LICENSE)). The `skarn` binary is not; the EULA published beside it governs the binary. What each command needs:

| Command | License | Without it |
|---|---|---|
| `skarn check --drop` | A registered license of any tier, the free one included | Exit 7 |
| `skarn check --drop --audit-log` | Pro, Team or Enterprise | Exit 5, or exit 7 when no license is installed |
| `skarn fleet aggregate`, `skarn fleet readout` | Enterprise | Exit 5, or exit 7 when no license is installed |
| `skarn serve --fleet` | Enterprise | Exit 5 |
| `skarn-send` | None of its own; the `skarn check` it runs needs a registered license | The scan exits 7 and writes no drop |
| `skarn-collect` | Enterprise | Exit 5, or exit 7 when no license is installed |

Each `skarn` and `skarn-collect` refusal happens before the command reads a file. `skarn-send` reads its invitation and enrolls with the collector before the scan it starts refuses, so a machine can be enrolled before the license failure shows. `--help` needs no license.

Some files these pages mention are not in the bundle: the managed guard payloads for Claude Code, GitHub Copilot CLI, Gemini CLI and the Antigravity CLI, the Intune package that [README-intune.md](README-intune.md) describes, and the deployment notes in `docs/DEPLOY.md`. The Cursor and Codex payloads are in this directory. [EDITIONS.md](https://github.com/skarn-security/skarn-dist/blob/main/EDITIONS.md) and [NETWORK.md](https://github.com/skarn-security/skarn-dist/blob/main/NETWORK.md) are public, and `man skarn-guard` carries the guard event table. Ask through the same contact for any file you need that the bundle does not hold.

Try the consuming half on the sample drops before any machine drops anything:

```sh
skarn fleet aggregate tests/fixtures/fleet/drops-clean -o fleet.json
skarn serve --fleet fleet.json
```

## Aggregating drops into fleet.json

`skarn fleet aggregate` reads a directory of drops, checks each drop against the scope it declares, and writes aggregate schema 4. With `--roster` it also checks each drop against your organization's list of expected machines and records coverage.

```sh
skarn fleet aggregate <dropdir> --roster roster.json -o fleet.json
skarn serve --fleet fleet.json
```

The drop directory holds either flat files (`<dropdir>/*.json`) or one subdirectory per machine (`<dropdir>/<identity>/*.json`). A subdirectory's name must match the identity its drops declare, sanitized the way `check --drop` sanitizes it: every byte outside `[A-Za-z0-9._-]` becomes a hyphen, so `petra@halite.test` files under `petra-halite.test/`. The aggregator matches identities on what the drop declares, never on the directory name. When one identity has several drops, the newest by `generatedAt` becomes that machine's entry, but every drop in the directory is validated, so an out-of-scope drop still fails the run after a clean one lands beside it.

## What a rejection means

A rejected drop is reported on stderr with its identity and the reason, the aggregate is not written, and the exit code is non-zero. One bad drop fails the whole run on purpose: an aggregate that silently drops a machine reads as a cleaner fleet. Fix or remove that drop and run again.

The aggregator rejects a drop that:

- declares an unknown `schemaVersion`, or carries a field the drop contract does not define, or lacks one it requires;
- names a project in `topExposure.project` that is absent from its own `scope.resolved`;
- carries a `topExposure.secret` that is not a redacted preview;
- declares an empty scope that no roster entry allows;
- carries a `generatedAt` more than 24 hours ahead of the assembling host's clock, or the same `generatedAt` as another drop for the same identity;
- sits in a subdirectory named for a different identity;
- fails any of the `lastDeny` checks in [README-collection.md](README-collection.md).

The run also refuses a directory whose drops declare more than one org, and any file over 8 MB.

The 24-hour bound exists because `generatedAt` decides which drop wins. A drop dated in 2099 would otherwise outrank every later drop from that machine. Fix the clock on the machine the refusal names; do not edit the drop.

A drop carries its scope as two lists. `scope.projects` holds the `--project` values exactly as they were passed, which can be a path such as `/srv/clients/acme`. `scope.resolved` holds the project names those values matched. The aggregator checks content against `scope.resolved`, so a machine scoped by path still attributes its findings to a named project. A drop that declares no scope must resolve nothing, which keeps an unscoped machine distinguishable from one that was scoped and found nothing.

Drop schema versions and the upgrade order (aggregating host first) are in [README-collection.md](README-collection.md).

## The declared roster

`--roster <file>` lists the machines your organization expects to report and the projects each one may report on. Its format is in [README-collection.md](README-collection.md). With a roster, the aggregator:

- refuses a drop from an identity the roster does not list;
- refuses a drop that resolved a project the roster does not permit for that machine, and names both;
- accepts an unscoped drop from a machine the roster marks `allowUnscoped`, and refuses it from any other machine.

With a roster the aggregate also carries a `coverage` block: how many machines were expected, how many reported, and which did not. The fleet view renders it. Without a roster the block is absent, because a count built from the drops that arrived cannot include a machine that never sent one.

## `serve --fleet` validates the file again

`skarn serve --fleet` checks the aggregate against the same contract before it binds a port, so a hand-edited aggregate or one produced by another tool gets the same checks. It exits 1 and names the machine or field at fault when:

- a machine's `topExposure.project` is absent from the projects it resolved, or a machine carries projects while declaring no scope;
- the `coverage` block disagrees with the machines in the file;
- the file declares no `schemaVersion`; the message names the aggregator version to regenerate it with;
- the guard block (`auditorView.guardBlock`) carries a control byte or a credential-shaped value in `event`, `summary`, `decision` or `reason`.

A credential-shaped value here is a run of 16 or more bytes that mixes letters and digits at a Shannon entropy of 3.0 or more, measured per dot-delimited segment. Rule ids, tool names, file paths and version strings pass. The aggregator applies the same check before it writes. Serve refuses such a file rather than masking it, because `/api/fleet` returns the validated file byte for byte; regenerate the aggregate instead.

## Executive readout

`skarn fleet readout` turns one or two aggregate files into a Markdown readout for a leadership audience: what the period found, the three risks that matter most, where each is heading, and what has to be decided.

```sh
skarn fleet readout fleet.json --prior fleet-prior.json -o readout.md
```

Omit `--prior` for the first month; the readout then says it is the baseline and that trends start with the next one. Keep each month's aggregate, because the next readout needs it as the prior.

The readout has five sections:

1. Executive summary: position, movement, and the total number of risk areas found, so the three-risk cap hides nothing.
2. Coverage: who reported, who is stale, and, with a roster, who was expected and sent nothing. Read this before any other number.
3. Movements: the period-over-period changes, or the baseline statement.
4. The three risks that matter, each with its position, its trend, and the decision it asks for.
5. Actions.

A machine counts as stale when its `lastScan` is older than `staleAfterDays`, or more than 24 hours newer than the aggregate's own `generatedAt`. The second case catches a forged timestamp, which would otherwise never age out.

Risks are ranked by severity weight, then volume, then the number of machines, with a stable tie-break, so the same inputs always produce byte-identical output.

The readout contains no individual findings, rule ids, file paths, project names or secret previews; it uses only counts, severities, scores and coverage figures. It does contain machine `identity` values, in the coverage section, the fleet membership line, the actions list and every `--json` machine entry. Use pseudonymous identities if the readout goes beyond the people entitled to know who is behind each machine.

`--json` prints the underlying comparison (coverage, fleet totals, per-machine movement, the ranked risks) for scripts. Without `--prior` the movement fields are null.

# Skarn editions - the free/paid boundary

Generated from docs/cli-model.toml, docs/sidecars/skarn-send/cli-model.toml, docs/sidecars/skarn-collect/cli-model.toml by docs/build_manpage.py (regenerate with `zig build man`); do not edit by hand. skarn 1.1.0.

One binary for every tier. The free tier is the full local product, not a trial: the entire detection engine, every output format except the Pro evidence pack, and redaction, under a free license available to anyone who registers - an individual or an organization alike. Paid tiers unlock org capabilities: distributing policy and accepted-findings baselines across a team, compliance evidence, the maintained feed, and real-time enforcement. Pro unlocks them for one developer. Team unlocks the same for 2 to 24 developers and adds seat assignment, invitations and organization management, which the licensing service provides and the binary does not gate, so the Team table below has no rows of its own.

skarn check and the serve security view require a license; the free license is issued at https://getskarn.com/free after a quick email confirmation, needs no payment, and is verified offline against a key embedded in the binary - no activation call, no callback, no kill switch. skarn assess scans this machine with no license at all. Reading a copied home with --evidence-home requires Pro for check, assess, vet, inventory and the recall commands. Verifying an audit log with check --audit-verify needs no license. A paid flag requested without a covering license refuses fail-closed (exit 5) before any scan; a missing license refuses with exit 7. Tiers are cumulative: Pro includes Free; Team includes Pro; Enterprise includes Team.

## Free

| Capability | Why it is free |
|---|---|
| skarn assess - the zero-config machine-scan wedge | One command scans every AI session on the machine and prints a friendly risk summary plus an optional shareable redacted report, and lists any credential saved in an assistant's permission rules; no flags, no config, no license. Reading a copied home with --evidence-home requires Pro. Add --dossier to scope a shareable incident dossier to one finding or session. |
| skarn mcp - the local MCP server | Read-only tools over the operator's own sessions and configuration, answered to the operator's own assistant. Nothing here is gated: the local detection engine is not a paid line, and org distribution and the maintained feed are. |
| skarn vet - static vetting of the local AI assistant configuration | A read-only, offline pass over the operator's own hooks, MCP servers, permission grants and rules, and installed extensions. The entire local detection engine is free; the paid asset is org distribution and the maintained feed, not the engine. Reading a copied home's configuration with --evidence-home requires Pro. |
| skarn check - the full local scan | Every bundled detection rule, behavioral attack-chain correlation, the risk score, decode-then-rescan, canary checks - under the free license, issued at https://getskarn.com/free after a quick email confirmation. The scanner is not crippled. |
| Output formats text, json, sarif, ndjson | Output formats are not a paid line; CI and SIEM ingest work on the free tier. The one exception is --format evidence, the Pro evidence pack. |
| Redaction, in every format | Safety is not a tier. |
| CI gating: --fail-on-severity, --fail-on-risk, --fail-on-scan-error, the exit-code contract | A scanner that cannot fail CI is crippled; individual CI use is free. |
| Personal baseline: --baseline <file>, --baseline-create | Accept-and-diff is the single-developer workflow. |
| Custom rules and local detectors: --rules, --no-default-rules, --check-code, --check-packages, --sbom | The entire local detection engine is free; the paid asset is the maintained feed, not the engine. Reconciling your own SBOM against your own sessions on your own machine is local surfacing, not distribution. |
| Fleet drop: check --drop <dir> | Producing a drop artifact for your own machine is local surfacing, exactly like --format ndjson: a single developer can drop artifacts for their own use under the free license. Aggregating many machines' drops and viewing the fleet is Enterprise. Combining --drop with --audit-log still needs Pro for the audit log itself; a free drop simply omits it. |
| All recall commands: search, recent, stats, tools, mcps, cmds, export, messages, restore | The daily use surface: session search, browsing, and analytics need no license on this machine. Reading a copied home with --evidence-home requires Pro. |
| skarn serve - the localhost web UI | Single-user, 127.0.0.1 only; the paid surface is the future fleet console, not your own browser. The recall views need no license and mask every detected secret; the security view requires the free license, exactly like check. |
| skarn guard - audit mode | Reports would-be verdicts and does not block; a lapsed license does not break an editor. |
| skarn guard accept and the guard's baseline consult | The audit-to-enforce ramp needs an accept path or a pilot with recurring false positives can never reach a flippable window; the personal baseline is already free, and the guard only ever reads its file form. |
| skarn setup and skarn guard --self-test - guided onboarding and wiring verification | The path TO the guard: assistant detection, merge-based hook install with backups, and the end-to-end self-test work unlicensed. |
| skarn taxonomies and --audit-verify | Auditors verify evidence and the standards crosswalk without a license. |
| The Copilot in Code session store and its session index | Every session store on a single machine is read on the free tier, the Copilot in Code transcripts and their session-store.db included; the one store the paid tiers gate is the Compliance API export. |
| skarn inventory and the skarn.inventory ndjson line | Knowing which assistants, MCP servers and guard modes a machine has is the inventory a defender needs before any paid control. Reading a copied home's sessions and configuration with --evidence-home requires Pro. |
| skarn-send (every command) | The sender carries drops that a licensed skarn check already wrote. |
| skarn-collect --help, skarn-collect --version | Help and the version need no license. |

## Pro

| Capability | In the free tier | Why it is paid |
|---|---|---|
| skarn guard - enforce mode | No - a free-tier or unlicensed guard is forced to audit mode (reports the would-be verdict without blocking, exits 0; a license problem never breaks an editor) | Real-time blocking (deny/ask verdicts); any paid tier unlocks it. |
| --feed, --update-rules, --feed-url | No - refuses fail-closed with exit 5 before any scan | The maintained feed is the renewal engine: signed detection-rule and AI-attack updates between releases, verified locally against an embedded key. |
| --policy | No - refuses fail-closed with exit 5 before any scan | Policy-as-code distributed across an org is centralization; the embedded default policy is free. |
| --baseline-merge | No - refuses fail-closed with exit 5 before any scan | Org-distributed accepted-findings sets with per-entry provenance; a personal baseline file is free. |
| --audit-log | No - refuses fail-closed with exit 5 before any scan | Tamper-evident scan records are org compliance evidence. |
| --evidence-home | No - refuses fail-closed with exit 5 before any scan | Examining a copy of another user's home is forensic work for an investigating team; scanning your own machine stays free. |
| --personal-data | No - refuses fail-closed with exit 5 before any scan | Detecting bank account and identity document numbers serves a data-protection program; credential detection stays free. |
| --evidence-os | No - refuses fail-closed with exit 5 before any scan | Selecting the layout of a copied home is part of forensic evidence scanning. |
| --manifest | No - refuses fail-closed with exit 5 before any scan | Recording which files were read is part of forensic evidence scanning. |
| --baseline <directory> (org union) | No - refuses fail-closed with exit 5 before any scan | Unions every member's accepted-findings set at scan time; a personal baseline file is free. |
| Evidence pack: check --format evidence | No - with a registered free license, check --format evidence refuses fail-closed with exit 5 before any scan runs (a machine with no usable license is refused earlier, at exit 7); the free formats text, json, sarif, and ndjson are unaffected | A redacted Markdown record of one scan - coverage, findings and dispositions, baseline triage, and the audit-chain reference - shaped to file into a product technical file, with release-lineage fields (--product, --product-version, --build-id, --sbom-ref) binding it to a build. Org compliance evidence, the same class as the Pro audit log it references. It is tamper-evident against in-place edits and reordering of the referenced audit records; it is NOT signed and does NOT provide cryptographic non-repudiation. Trailing truncation of an append-only log is not self-detectable. For stronger assurance, anchor the audit-log head hash off-machine. |

## Team

Team includes every Pro capability above and gates no flag of its own; the introduction states what it adds.

## Enterprise

| Capability | In the free tier | Why it is paid |
|---|---|---|
| --profile | No - refuses fail-closed with exit 5 before any scan | Count-aware dedup and reshape for fleet-scale reporting. |
| --fleet | No - refuses fail-closed with exit 5 before any scan | Fleet aggregation across machines is the org console surface; every single-machine view stays free. |
| Fleet roster view: serve --fleet (preview) | No - refuses fail-closed with exit 5 before any scan | Renders an org-produced aggregate of per-machine redacted scan artifacts - roster, compliance strip, auditor evidence. Skarn neither collects nor transmits fleet data; the aggregate is assembled by skarn fleet aggregate from the artifacts each machine writes with check --drop onto an org-controlled store. The kit around it - the scheduling units, the managed guard configs, the drop schema, and the rollout runbooks - is published at integrations/fleet/ in https://github.com/skarn-security/skarn-dist, and needs no license to download. |
| Fleet console, SSO/RBAC, central reporting (roadmap) | No - not built yet | Org-scale centralization, reserved in the entitlement layer. |
| Compliance API export source: reading a Claude Enterprise transcript export | No - the export sessions are counted and withheld unread, with the notice `N compliance export session(s) found; reading them needs an Enterprise license`; every other session store on the machine is read as usual | The export is an organization-wide feed that exists only for a Claude Enterprise organization, so reading it is the organization console surface, while every single-machine session store stays free. Producing the export with the MIT exporter kit needs no license. Under a lesser entitlement that still reaches discovery, the scan counts the export sessions it found, reads none of them, and every session-reading surface prints one notice naming the count; everything else on the machine scans exactly as before, and the notice is never a partial-scan verdict. |
| Fleet aggregation and the executive readout: skarn fleet aggregate, skarn fleet readout | No - both subcommands refuse fail-closed with exit 5 before reading a file (exit 7 when no usable license is installed); --help stays ungated | Folding many machines' drop artifacts into the org aggregate, and rendering the leadership readout from it, is the org console surface; producing a drop for one machine stays free. Both subcommands refuse with exit 5 before reading any file without an Enterprise license, and exit 7 with no usable license at all. The drop schema and the scheduling kit stay public, so a SIEM can still ingest drops without a license. |
| skarn-collect (every command) | No - Enterprise license required | The collector is the network face of central reporting: it receives every enrolled machine's drops into the spool skarn fleet aggregate reads. |

# Examining a copied home

Use this procedure to read a copy of another user's home directory with Skarn. The copy can be on a disk image, an external drive or a network share. Every command on this page that reads the copy needs a Pro license.

Skarn reads AI coding session stores and assistant configuration. It doesn't acquire or image evidence, block writes, build a timeline or recover deleted records, and it makes no statement that a procedure is forensically sound. Your own method establishes that.

## Before you start

Check that this machine has a license that covers Pro:

```sh
skarn license
```

Without a usable license, each command below exits 7 before it reads the copy. With a license that doesn't cover Pro, it exits 5.

## Mount the copy read-only

Skarn opens evidence files only for reading, but it doesn't enforce a read-only mount. Mount the copy read-only with your operating system's own tools before you run Skarn: for example, `hdiutil attach -readonly` for a disk image on macOS, a read-only mount on Linux, or a read-only virtual disk attach on Windows. These are examples of each system's tools, not a validated forensic mount procedure.

## Name the evidence home and its layout

Pass the copied home directory as `--evidence-home`. Skarn detects the layout from the directories the home holds: `AppData/Roaming` or `AppData/Local` marks a Windows home, `Library/Application Support` marks a macOS home, and a home with neither reads as Linux. Name the layout with `--evidence-os` so the result doesn't depend on detection. A home that holds both a Windows and a macOS marker exits 1 until you name it. Under `--evidence-home`, each command that reads sessions reads all history unless you narrow the window with `--hours`, or on `recent` with `--since` and `--until`.

Start with the inventory record. It lists, per assistant, whether Skarn observed its sessions completely and which store roots it declared. A store Skarn couldn't read shows in that assistant's `state` and `state_reason` fields, not on stderr, and `inventory` still exits 0:

```sh
skarn inventory --evidence-home /cases/alice/home --evidence-os windows --manifest /cases/alice/inventory-manifest.jsonl
```

## Read the stderr notices

Each command writes its notices to stderr. Read them before you rely on a result. The layout line names the layout Skarn read and the markers the home holds, and a second line appears when you set a layout and the home holds another layout's marker. Skarn follows no link below the evidence home. One line per reason counts the session store links it refused; the `--fail-on-scan-error` entry in the manual page of `check` names the links Skarn skips without a count. A coverage line names what Skarn couldn't read in full.

## Make an incomplete scan fail

Run `check` with `--fail-on-scan-error`, so that a scan with a coverage gap Skarn counts exits 6 instead of reporting a clean result. A link Skarn skips without a count leaves the exit code unchanged:

```sh
skarn check --evidence-home /cases/alice/home --evidence-os windows --fail-on-scan-error --manifest /cases/alice/check-manifest.jsonl
```

`check` exits 6 for an incomplete scan only when it would otherwise exit 0. When it exits 1 to 4, for a finding, the risk score, a canary or a policy precondition, read the coverage line on stderr and the manifest summary to learn whether the scan was complete. This covers the stores Skarn knows. It says nothing about assistants Skarn doesn't read or about files kept in places the assistants don't use by default.

## Keep the manifest and compare its digests

Add `--manifest` with a new file path to each command that reads the copy, as every command on this page does. Skarn writes a JSON Lines file that lists every evidence file it read under the evidence home and could place there, with its size, its modification time, the assistants that read it and a SHA-256 equal to what `sha256sum` prints for the whole file. The manifest lists only the files Skarn read, not the whole copy, and it leaves out an input Skarn reads for itself, such as a `--rules` file, even when that file sits under the evidence home.

```sh
skarn assess --evidence-home /cases/alice/home --evidence-os windows --manifest /cases/alice/assess-manifest.jsonl -o /cases/alice/assess-report.html
```

```sh
skarn vet --evidence-home /cases/alice/home --evidence-os windows --manifest /cases/alice/vet-manifest.jsonl
```

```sh
skarn recent --evidence-home /cases/alice/home --evidence-os windows --manifest /cases/alice/recent-manifest.jsonl
```

Compare each digest with your own hash of the same file, then read the summary line at the end of the manifest: `moving`, `unreadable`, `unresolved` and `final_unchecked` must each be 0. A file whose identity, size or modification time Skarn saw change during the run is listed as moving and carries no digest; a rewrite that keeps all three isn't seen. A file Skarn couldn't read to the end is listed as unreadable with its error. `unresolved` counts files Skarn opened but couldn't place under the evidence home, which the manifest doesn't list, and `final_unchecked` counts listed files whose last check couldn't be made. Stderr names each count that isn't 0, and `assess` says in its summary and its report that coverage was incomplete. With `--fail-on-scan-error`, `check` and `vet` exit 6 on any of them when they would otherwise exit 0.

What the manifest proves rests on two assumptions: no other user can write the manifest's directory during the run, and nothing renames or relinks the evidence home's directories, any output, or any output's directory while the run is writing.

## Keep outputs outside the evidence home

Skarn refuses with exit 1 an output path under the evidence home, the manifest included. Write outputs beside the copy, as the commands on this page do.

## Read a home on a network share

Skarn opens no network connection of its own to read an evidence home and sends nothing from it off the machine. When the home you name is on a network share, your operating system reads those files over the network.

A plain UNC path such as `\\server\share\home`, a drive letter mapped to the share on Windows, or the share's mounted path on macOS and Linux, is accepted as the evidence home. For every other spelling, read the `--evidence-home` entry in the manual page of the command you run.

## What was measured

The commands `recent`, `assess`, `check`, `vet` and `inventory` were each run against a synthetic home holding three sessions and one assistant configuration file, read from each medium below. On every medium listed as read without a problem, each command exited 0, its manifest hashed every file it listed with a SHA-256 equal to the file's own, and no file in the home changed.

### Read without a problem

- macOS, a Windows-layout home on the internal APFS disk, layout detected
- macOS, a macOS-layout home on the internal APFS disk, layout detected
- macOS, a home on the internal APFS disk that holds both Windows and macOS markers, layout set with `--evidence-os macos`
- macOS, a read-only APFS disk image attached with `hdiutil attach -readonly`, layout set to macos
- macOS, an NTFS USB drive formatted by Windows and mounted read-only, layout set to macos
- Linux, an exFAT virtual disk formatted by Windows on a read-only loop mount with the exfat driver, layout set to linux
- Linux, an NTFS virtual disk formatted by Windows on a read-only loop mount with the ntfs3 driver, layout set to linux
- Windows, a read-only share served by the same Windows machine, named by UNC path, layout set to windows
- Windows, the same share through a mapped drive letter, layout set to windows
- Windows, a read-only share served by macOS over SMB, named by UNC path, layout set to windows

### Tried and failed

None.

### Not tested

- NFS exports
- a Linux client of a share served by Windows
- any other medium, file system or network file protocol

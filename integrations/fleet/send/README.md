# Fleet collection without MDM

If your organization has no mobile device management (MDM) service or file sync, install `skarn-send` on each machine and `skarn-collect` on the host that receives the drops. If you already sync a directory, follow the [file-sync collection guide](../README-collection.md).

## Install the sender and collector

On macOS or Linux, run `brew install skarn-security/tap/skarn-send` on each machine and `brew install skarn-security/tap/skarn-collect` on the collector host. The sender formula also installs `skarn`. The scan needs a registered license and the collector needs an Enterprise license.

On Windows, save the [PowerShell installer](https://github.com/skarn-security/skarn-dist/releases/latest/download/install.ps1) and run `.\install.ps1 -Product skarn-send` or `.\install.ps1 -Product skarn-collect` on the corresponding machine. For the managed Windows task, open PowerShell as administrator and run `.\install.ps1 -Product skarn-send -Machine`. If you use the Skarn Scoop bucket, the per-user install commands are `scoop install skarn-send` and `scoop install skarn-collect`.

## Start the collector

Run `skarn-collect init --spool /srv/skarn/spool --org "Your Org"` with your organization name and an absolute spool path private to the collector account. Run `skarn-collect serve` under that account. It listens for HTTP on `127.0.0.1:8470` by default. Configure your reverse proxy on the same host to accept HTTPS from senders and forward requests to that listener.

By default, each enrolment can store 24 new drops and 33554432 bytes in any 24 hours. The byte count includes padding. Set the limits with `--quota-drops` and `--quota-bytes` on `serve`. If a drop exceeds a quota, the sender keeps it queued.

## Enrol a machine

On the collector host, run `skarn-collect token --identity <identity> --projects <project>` with the machine's roster identity and project scope. Give the single-use invite to the person who runs the scan. On their machine, they run `skarn-send join --collector https://collector.example.org` with your collector address and paste the invite at the prompt. The sender checks the collector's keys against the fingerprint in the invite before it enrols.

After the first scan reaches the collector, `join` registers `skarn-send run` for the current user. It runs daily by default. For an hourly schedule, pass `--interval hourly` to `join`. The Homebrew service supports only the daily schedule. If lingering is off on Linux, `join` prints this line:

```text
join: the schedule runs only while you are signed in. To let it run while you are signed out, run: loginctl enable-linger
```

## Check collection and rotate keys

Run `skarn-collect status` to see each identity's last receipt and the expiry of each invite that nobody redeemed. By default, the report marks an active machine silent after more than seven days without a stored drop. Set a different threshold with `--stale-after-days`.

Run `skarn-collect rotate` to change the collector's keys while the listener runs. Machines learn the new keys from their next receipt. The collector accepts the previous keys for 30 days by default. Use `--window-days` to change that period. If a key leaks, run `skarn-collect rotate --retire-previous` and save the identities it prints. This ends all previous windows, revokes active enrolments, and cancels open invites. Issue a new invite for each listed identity.

## Schedule runs for every user

skarn-send runs `skarn check --drop <state>/drops --hours 720` on a schedule and sends each drop to the collector. A person who runs `skarn-send join` registers that schedule for their own account. An administrator can instead install a schedule for every user and place an invitation file for each person, so nobody opens a terminal.

The files in this directory are the system-wide definitions. `skarn-send` renders them itself, and a unit test fails when a committed file differs from the rendering. Each one runs `skarn-send run` once a day. The macOS agent and the Windows task also run it at each sign-in. The Linux timer has no sign-in trigger; when a user's session starts after a missed daily run, it runs that one. Each one expects the executables at a fixed path: `/usr/local/bin/skarn-send` on macOS and Linux, and `C:\Program Files\skarn-send\skarn-sendw.exe` on Windows. If you install them somewhere else, change the path in the definition.

### How a scheduled run enrols

When `skarn-send run` starts for a user who has no enrolment, it reads that user's invitation file. If the file passes the checks below, `run` enrols through the same path as `join`: it applies the destination policy and the collector fingerprint check, then scans and sends. Once the user is enrolled, `run` ignores the file. Your deployment tooling removes a file after its user is enrolled; `skarn-send` never deletes it.

The invitation file is strict JSON with exactly two members: `{"collector": "https://collector.example.com", "invite": "<invite string from skarn-collect token>"}`. It must be a regular file of at most 8192 bytes. `run` refuses a file that breaks any rule, names the rule on standard error, and sends nothing.

### macOS

1. Install `skarn-send` and `skarn` in `/usr/local/bin`.
2. Copy `integrations/fleet/send/com.getskarn.skarn-send.plist` to `/Library/LaunchAgents/`, owned by `root:wheel` with mode `0644`. The agent loads for each user at their next sign-in.
3. For each user, write `/Library/Application Support/skarn-send/invites/<login name>`. Every directory from `skarn-send` down must be owned by `root`, must not be writable by group or others, and must not be a link. The file must be owned by that user, with mode `0600`. On macOS, neither the file nor those directories can carry an access list entry that allows access; `ls -le` shows such entries.

macOS shows one notification that a background item was added, naming `skarn-send`. A configuration profile with the `com.apple.servicemanagement` payload can manage that item.

At the first scheduled scan, macOS can ask the user for access to each privacy-protected folder that the scan reads, such as Documents or Downloads, in a dialog that names `skarn-send`. Which folders it asks for depends on where the user's projects and assistant files are. A scan that a person starts from a terminal might show no dialog, because macOS can attribute that access to the terminal application. Apple documents one way to approve such access in advance: a configuration profile with the Privacy Preferences Policy Control payload, `com.apple.TCC.configuration-profile-policy`. That payload identifies an executable by path and code requirement and allows the services `SystemPolicyDocumentsFolder`, `SystemPolicyDownloadsFolder`, and `SystemPolicyDesktopFolder`, or `SystemPolicyAllFiles` for every folder. macOS accepts it only from a device management service and only for a code-signed executable. Verify the profile with the signed `skarn-send` before you deploy it.

The key of each enrolment is stored in the user's default keychain. On a Mac where the user has no default keychain, `skarn-send` refuses before it opens any keychain dialog and names the cause.

A `skarn-send` installed with Homebrew registers its schedule through `brew services start skarn-send` instead, daily only.

### Linux

1. Install `skarn-send` and `skarn` in `/usr/local/bin`.
2. Copy `integrations/fleet/send/skarn-send.service` and `integrations/fleet/send/skarn-send.timer` to `/etc/systemd/user/` with mode `0644`, then run `sudo systemctl --global enable skarn-send.timer`. The timer starts in each user's next session.
3. For each user, write `/etc/skarn-send/invites/<login name>`, with the same ownership and mode rules as on macOS.

A user unit runs only while the user has a session. To run the schedule for a user who is not signed in, enable lingering for that user with `loginctl enable-linger <login name>`.

### Windows

A person who runs `skarn-send join` registers a task for their own account, named `skarn-send-<SID>`. Do not combine that with the managed task for the same user; a second run that finds the first one still running does nothing and exits.

1. Install `skarn-send.exe`, `skarn-sendw.exe` and `skarn.exe` together in `C:\Program Files\skarn-send\`. The scheduled task runs `skarn-sendw.exe`, the windowless build, and `skarn-send run` finds `skarn.exe` only in its own directory.
2. In an elevated prompt, run `schtasks /Create /TN skarn-send /XML integrations\fleet\send\skarn-send-managed-task.xml /F`. The file is UTF-16 with a byte order mark, because `schtasks` refuses UTF-8. The task runs for every member of the local Users group at sign-in and once a day while they are signed in. Nothing runs while nobody is signed in.

#### Windows invitation files

3. For each user, write `%ProgramData%\skarn-send\invites\<SID>`, where `<SID>` is the user's security identifier, such as `S-1-5-21-1004336348-1177238915-682003330-1001`. Read it in PowerShell with `([System.Security.Principal.NTAccount]'DOMAIN\name').Translate([System.Security.Principal.SecurityIdentifier]).Value`.

`run` reads the file only when `skarn-send`, `invites` and the file are owned by Administrators or SYSTEM and none of them is a reparse point. The access lists of `skarn-send` and `invites` must grant no account other than Administrators and SYSTEM more than listing, traversing and reading them, and must pass no other account more than reading the attributes of a file created in them. The file's access list must grant no account other than that user, Administrators and SYSTEM more than reading its attributes.

These steps rely on the default access list of `%ProgramData%`, which lets local users create entries in it but not remove or rename them; `skarn-send run` does not check `%ProgramData%` itself. Under `%ProgramData%`, every local user can create a directory, and that user then owns it. A directory that you create there lets every local user create directories and files in it until you restrict it. A user who creates `skarn-send`, `invites` or an invitation file before you do owns it and can keep a handle to it open. So build both directories under a new name with their final owner and access list in the call that creates them, then rename the finished `skarn-send` into place in one step that fails when the name already exists.

In an elevated Windows PowerShell, create the two directories once:

```powershell
& {
    Set-PSDebug -Off
    $ErrorActionPreference = 'Stop'
    $root = Join-Path $env:ProgramData 'skarn-send'
    $stage = [System.IO.Path]::Combine($env:ProgramData, 'skarn-send.' + [guid]::NewGuid())
    $security = New-Object System.Security.AccessControl.DirectorySecurity
    $security.SetSecurityDescriptorSddlForm('O:BAD:P(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)(A;;0x1200a9;;;BU)')
    [void][System.IO.Directory]::CreateDirectory($stage, $security)
    [void][System.IO.Directory]::CreateDirectory("$stage\invites", $security)
    try {
        [System.IO.Directory]::Move($stage, $root)
    } catch {
        $failure = $_
        try { [System.IO.Directory]::Delete("$stage\invites"); [System.IO.Directory]::Delete($stage) } catch { Write-Warning "the staged directory $stage is left in place: $($_.Exception.Message)" }
        throw $failure
    }
}
```

The rename keeps the owner and access list, and it fails when `%ProgramData%\skarn-send` already exists as a directory, a junction or a file, leaving that item as it is. If it fails and you did not create `skarn-send` with these commands, do not take ownership and do not delete it. Rename it aside with `Rename-Item -LiteralPath "$env:ProgramData\skarn-send" -NewName "skarn-send.untrusted-$(Get-Date -Format yyyyMMddHHmmss)"`, then run the commands again. If that rename is denied, either another account holds a file in the tree open, and the rename succeeds once that account closes it, or the directory's access list leaves Administrators out. In the second case, take ownership of that one directory with `takeown /f "$env:ProgramData\skarn-send"`, grant Administrators full control of it with `icacls "$env:ProgramData\skarn-send" /grant '*S-1-5-32-544:F'`, and rename it aside. `skarn-send run` never reads the renamed item.

After that, local users can list both directories and read their own file, but cannot create anything in either directory, and they can no longer rename or replace `skarn-send`. The commands below rely on that: run them only on a machine where the directory commands above have finished without an error. Run them in your own elevated sign-in session, not in an elevated window opened on another user's desktop, and type the invite at the hidden prompt or paste it from a clipboard only you can read, so that it never appears in the command text that PowerShell logging can record. The file is created with its final owner and access list, no other process can open it while it is written, and its access list is read back from the open file before any byte of the invitation is written. Each block is one script block, so a paste runs it only after it has been read in full:

```powershell
& {
    Set-PSDebug -Off
    $ErrorActionPreference = 'Stop'
    $sid = '<SID>'
    $collector = 'https://collector.example.com'
    $file = Join-Path $env:ProgramData "skarn-send\invites\$sid"
    $security = New-Object System.Security.AccessControl.FileSecurity
    $security.SetSecurityDescriptorSddlForm("O:BAD:P(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;$sid)")
    $secret = Read-Host -AsSecureString 'Invite for this user'
    $pointer = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($secret)
    try { $invite = [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($pointer) } finally { [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($pointer) }
    if ($invite -cnotmatch '^sks1-[0-9a-f]{64}-[0-9a-f]{64}\z') { throw 'that is not an invite; nothing was written' }
    if ($collector -cnotmatch '^[!#-\[\]-~]+\z') { throw 'the collector address must be printable ASCII without spaces, quotes or backslashes; nothing was written' }
    $bytes = [System.Text.Encoding]::ASCII.GetBytes('{"collector": "' + $collector + '", "invite": "' + $invite + '"}')
    $rights = [System.Security.AccessControl.FileSystemRights]::Write -bor [System.Security.AccessControl.FileSystemRights]::ReadPermissions
    $stream = New-Object System.IO.FileStream($file, [System.IO.FileMode]::CreateNew, $rights, [System.IO.FileShare]::None, 4096, [System.IO.FileOptions]::None, $security)
    try {
        $placed = $stream.GetAccessControl()
        if ($placed.GetOwner([System.Security.Principal.SecurityIdentifier]).Value -ne 'S-1-5-32-544' -or $placed.GetSecurityDescriptorSddlForm('Access') -ne $security.GetSecurityDescriptorSddlForm('Access')) {
            throw "$file did not keep its access list; nothing was written"
        }
        $stream.Write($bytes, 0, $bytes.Length)
    } finally {
        $stream.Close()
    }
}
```

The file is created only when it does not exist yet. A file that already exists is one that you wrote earlier, because no other account can create a file in `invites`. To replace it, remove it with `Remove-Item -LiteralPath "$env:ProgramData\skarn-send\invites\<SID>"` and run the commands again.

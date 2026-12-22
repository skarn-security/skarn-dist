$ErrorActionPreference = 'Stop'
$errLog = '__LOG_PATH_WINDOWS__'
$outLog = '__LOG_PATH_WINDOWS_OUT__'
$utf8 = New-Object System.Text.UTF8Encoding($false)

function Format-CommandLineArgument([string]$value) {
  if ($value.Length -gt 0 -and $value -notmatch '[\s"]') { return $value }
  $quoted = New-Object System.Text.StringBuilder
  [void]$quoted.Append('"')
  $backslashes = 0
  foreach ($ch in $value.ToCharArray()) {
    if ($ch -eq '\') {
      $backslashes++
    } elseif ($ch -eq '"') {
      [void]$quoted.Append('\' * ($backslashes * 2 + 1))
      [void]$quoted.Append('"')
      $backslashes = 0
    } else {
      [void]$quoted.Append('\' * $backslashes)
      [void]$quoted.Append($ch)
      $backslashes = 0
    }
  }
  [void]$quoted.Append('\' * ($backslashes * 2))
  [void]$quoted.Append('"')
  return $quoted.ToString()
}

function Stop-WithLine([string]$line) {
  [Console]::Error.WriteLine("run-export: $line")
  try {
    [System.IO.File]::WriteAllText($errLog, "run-export: $line`n", $utf8)
  } catch {
    [Console]::Error.WriteLine("run-export: could not write the error log at $errLog")
  }
  exit 2
}

try {
  Import-Module Microsoft.PowerShell.SecretManagement
} catch {
  Stop-WithLine 'could not import the Microsoft.PowerShell.SecretManagement module'
}
try {
  $secret = Get-Secret -Name '__SECRET_NAME__' -Vault '__VAULT_NAME__' -AsPlainText
} catch {
  Stop-WithLine 'could not read the secret named __SECRET_NAME__ from the vault named __VAULT_NAME__'
}
if (-not $secret) { Stop-WithLine 'the secret named __SECRET_NAME__ is empty' }
$env:ANTHROPIC_COMPLIANCE_ACCESS_KEY = $secret

$commandLine = (@('__EXPORT_PY_WINDOWS__') + $args | ForEach-Object { Format-CommandLineArgument $_ }) -join ' '
try {
  $p = Start-Process -FilePath '__PYTHON_PATH_WINDOWS__' -ArgumentList $commandLine -RedirectStandardError $errLog -RedirectStandardOutput $outLog -NoNewWindow -Wait -PassThru
} catch {
  Stop-WithLine 'could not start the interpreter at __PYTHON_PATH_WINDOWS__'
}
if ($null -eq $p) { Stop-WithLine 'could not start the interpreter at __PYTHON_PATH_WINDOWS__' }
exit $p.ExitCode

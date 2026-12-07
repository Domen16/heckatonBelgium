# Creates the secret that encrypts the web app's session cookie (which holds the API token).
# It goes to .env (never printed, never in git): AUTH_SECRET
# Safe to re-run: a value already in .env is kept.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
if (Select-String -Path .env -Pattern '^AUTH_SECRET=' -Quiet) {
  Write-Host "AUTH_SECRET is already in .env"
  exit 0
}
$bytes = New-Object byte[] 32
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$secret = [Convert]::ToBase64String($bytes)
Add-Content -Path .env -Value "`n# Web app: encrypts the session cookie`nAUTH_SECRET=$secret" -Encoding ascii
Write-Host "AUTH_SECRET is in .env"

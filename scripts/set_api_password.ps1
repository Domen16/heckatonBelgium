# Gives the REST API's database login (market_api) a random password, and creates the
# secret that signs demo login tokens. Both go to .env (never printed, never in git):
#   API_DB_PASSWORD, API_TOKEN_SECRET
# Safe to re-run: values already in .env are reused.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
function New-Secret([int]$n) { -join ((48..57) + (97..122) | Get-Random -Count $n | ForEach-Object { [char]$_ }) }

$line = Select-String -Path .env -Pattern '^API_DB_PASSWORD=(.+)$' | Select-Object -First 1
if ($line) { $pw = $line.Matches[0].Groups[1].Value } else {
  $pw = New-Secret 28
  Add-Content -Path .env -Value "`n# REST API: its own least-privilege database login`nAPI_DB_PASSWORD=$pw" -Encoding ascii
}
if (-not (Select-String -Path .env -Pattern '^API_TOKEN_SECRET=' -Quiet)) {
  $secret = (New-Secret 32) + (New-Secret 32)
  Add-Content -Path .env -Value "# REST API: signs demo login tokens`nAPI_TOKEN_SECRET=$secret" -Encoding ascii
}
"ALTER ROLE market_api LOGIN PASSWORD '$pw';" |
  docker compose exec -T db sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
if ($LASTEXITCODE -ne 0) { throw "could not set the password" }
Write-Host "market_api can log in; API_DB_PASSWORD and API_TOKEN_SECRET are in .env"

# Gives the agent's database login (market_agent) a random password.
# The password is written to .env as AGENT_DB_PASSWORD (never printed, never in git)
# and set in Postgres. Safe to re-run: an existing password in .env is reused.
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
$line = Select-String -Path .env -Pattern '^AGENT_DB_PASSWORD=(.+)$' | Select-Object -First 1
if ($line) {
  $pw = $line.Matches[0].Groups[1].Value
} else {
  $pw = -join ((48..57) + (97..122) | Get-Random -Count 28 | ForEach-Object { [char]$_ })
  Add-Content -Path .env -Value "`n# Block: platform step 3 - the agent's own read-only database login`nAGENT_DB_PASSWORD=$pw" -Encoding ascii
}
"ALTER ROLE market_agent LOGIN PASSWORD '$pw';" |
  docker compose exec -T db sh -c 'psql -q -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
if ($LASTEXITCODE -ne 0) { throw "could not set the password" }
Write-Host "market_agent can log in; password stored in .env as AGENT_DB_PASSWORD"

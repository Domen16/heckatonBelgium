# Runs the SQL smoke test with psql INSIDE the container, so nothing needs installing on Windows.
$ErrorActionPreference = "Stop"
# Windows PowerShell 5 sends piped text as ASCII by default, which breaks accents (é -> ?).
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location (Join-Path $PSScriptRoot "..")
Get-Content -Raw -Encoding UTF8 scripts/smoke_test.sql |
  docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
if ($LASTEXITCODE -ne 0) { throw "Smoke test failed (exit $LASTEXITCODE)" }

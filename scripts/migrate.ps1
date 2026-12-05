# Applies every db/init/*.sql migration from 02 on to the running database.
# 01 creates the tables and is not safe to re-run; later files use IF NOT EXISTS.
$ErrorActionPreference = "Stop"
# Windows PowerShell 5 sends piped text as ASCII by default, which breaks accents (é -> ?).
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location (Join-Path $PSScriptRoot "..")
Get-ChildItem db/init/*.sql | Where-Object { $_.Name -notlike '01_*' } | Sort-Object Name | ForEach-Object {
  Write-Host "-> $($_.Name)"
  Get-Content -Raw -Encoding UTF8 $_.FullName |
    docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
  if ($LASTEXITCODE -ne 0) { throw "Migration $($_.Name) failed" }
}

$ErrorActionPreference = "Stop"
# Windows PowerShell 5 sends piped text as ASCII by default, which breaks accents (é -> ?).
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location (Join-Path $PSScriptRoot "..")
Get-Content -Raw -Encoding UTF8 scripts/show_elia.sql |
  docker compose exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"'

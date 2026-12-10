# All the checks in one place, separate from the daily pipeline, so they can be run any time, fast.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\validate.ps1              free checks ($0)
#   ... -Only sources        just the source checks (config + health)
#   ... -Only agents         just the agents' code checks (self-tests)
#   ... -Paid                also the verifier trap set (gpt-5-mini, about $0.02)
#
# Checks (nothing is stored, no alert is raised, nothing is fetched from the web):
#   sources config   collector validate: each source's config has what its collector needs (collector/validate.py)
#   sources health   collector health --dry: fresh for its schedule, failing, config invalid (from stored runs)
#   agents           agent selftest_all: every agent's code checks on numbers, dates, quotes, routing, cards
#                    (agent/agent/checks.py holds the shared rules)
#   verifier         -Paid: agent traps: 12 wrong and 13 right sentences through citations.check + verify.judge
param([ValidateSet("all", "sources", "agents")][string]$Only = "all", [switch]$Paid)

$ErrorActionPreference = "Continue"
Set-Location (Join-Path $PSScriptRoot "..")
$results = @()

function Invoke-Check([string]$name, [string]$service, [string[]]$cmd) {
    Write-Host "`n== $name" -ForegroundColor Cyan
    $t = Get-Date
    & docker compose run --rm --no-deps -T @cmd
    $ok = ($LASTEXITCODE -eq 0)
    $script:results += [pscustomobject]@{Check = $name; Result = $(if ($ok) { "ok" } else { "FAILED" });
                                         Seconds = [int]((Get-Date) - $t).TotalSeconds}
}

if ($Only -in "all", "sources") {
    Invoke-Check "sources config" "collector" @("collector", "validate", "--quiet")
    Invoke-Check "sources health" "collector" @("collector", "health", "--dry", "--quiet")
}
if ($Only -in "all", "agents") {
    Invoke-Check "agents (code checks)" "agent" @("--entrypoint", "python", "agent", "-m", "agent.selftest_all")
}
if ($Paid) {
    Invoke-Check "verifier (traps)" "agent" @("agent", "traps")
}

Write-Host ""
$results | Format-Table -AutoSize
if ($results.Result -contains "FAILED") { exit 1 } else { exit 0 }

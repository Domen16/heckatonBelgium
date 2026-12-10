# One daily pipeline: every agent in the right order, each step logged, stopping cleanly at the daily cap.
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\run_daily.ps1
#   ... -SkipCollect       use what is already in the database (no web fetches)
#   ... -ForceDigests      build digests even for watches that already got one today
#   ... -FullCollect       collect every approved source and re-read pages already stored (weekly safety net)
#
# Steps (free = no LLM, $0):
#   1 collect   fetch the approved sources that are DUE by their schedule (hourly / daily / weekly; manual ones only
#               on request), up to 6 websites in parallel, pages already stored are not downloaded again
#               (-FullCollect: every approved source, re-reading stored pages too)                         free
#   1b sources  Sources agent self-check: fresh for its schedule? failing? feed/listing empty (drift)?
#               robots.txt (and on Mondays the terms links) still allow it? alerts the approvers   free
#   1c topics   Topics agent: topics for new documents (rules first), dated events (deadlines, decisions)
#               read once per document, quote + date + verifier checked                 LLM (rules only at the cap)
#   1d markets  Markets agent: daily stats per series, anomaly / regime flags vs the series' recent days,
#               same-day topic events and documents attached as context (never as a cause)  free
#   1e technology Technology agent: technology topics per document (rules, $0); each new technology
#               document read once for signals (milestone, capacity, cost, policy, innovation), quote +
#               numbers + date checked by code, then the verifier                       LLM (rules only at the cap)
#   1e2 geopolitics Geopolitical agent: themes per document (gas supply, sanctions, supply chain, infrastructure
#               security, conflict, energy security; rules, $0); each new theme document read once for signals
#               (event, measure, agreement, supply, risk), quote + numbers + date + energy link checked by code,
#               then the verifier                                                       LLM (rules only at the cap)
#   1f financials Financial agent: company releases and financial news read once each for results, guidance,
#               capital increases, bonds, ratings; quote + value + period checked by code, then the verifier  LLM
#   1g news       News agent: the week's articles grouped into stories (local embeddings), ranked for Elia by
#               rules, one checked line per top-10 story (written once per lead article)  LLM
#   2 graph     read NEW document parts into the knowledge graph (verified lines)       LLM
#   3 resolve   merge same-thing names, flag values, queue unsure pairs for a person    LLM only for hints
#   3b companies type new organisation bubbles (company / public body / group ...); roles are flagged,
#               never people                                                            LLM only for unclear names
#   3c positions Companies agent: positions / statements / proposals of followed companies, from their own
#               pages and from CREG/ACER/EC documents that name them (code picks the sentences); each gets a
#               topic from the Topics table; quote + verifier checked                    LLM (only where a sentence fits)
#   3d consultations CREG / ACER consultation pages: respondents listed on the page (code, $0), the regulator's
#               own proposal (one call per NEW page version, cached), others acting in the text          LLM
#   4 detect    find changes ONCE for everyone (prices, documents, new graph facts)
#               and deliver them to matching watches (feeds; email/Teams are stubs)     free
#   5 digests   a verified one-page briefing for each watch that is due                 LLM
#   5b newsletters each user's newsletter that is due: one checked Ask run per section (their prompt), plus
#               the matching alerts of the period; emailed (Mailpit locally) or posted to Teams      LLM
#               For sends on the hour, also run hourly: docker compose run --rm agent newsletter due
#   6 strategy  Strategic Impact: business areas, cross-source patterns, risks / opportunities from the
#               verified cards (rules, $0); checked narratives for the top items (cached per evidence)  LLM
#   7 report    Reporting & Recommendation: the register of recommendations from step 6 (every day) and the
#               weekly numbered report (when a week has passed); copied from verified cards, no model   free
# Paid steps stop by themselves at the daily cap (LLM_DAILY_BUDGET_USD); when one does (exit 3),
# the pipeline still runs the free steps and skips the paid ones. Nothing is lost: the next run
# picks up where this one stopped (done document parts are never read or paid for twice).
param([switch]$SkipCollect, [switch]$ForceDigests, [switch]$FullCollect)

$ErrorActionPreference = "Continue"
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location (Join-Path $PSScriptRoot "..")
New-Item -ItemType Directory -Force logs | Out-Null
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$log = "logs/pipeline-$stamp.log"

function Write-Log([string]$text) {
    $line = "$(Get-Date -Format 'HH:mm:ss') $text"
    Write-Host $line
    Add-Content -Path $log -Value $line -Encoding UTF8
}

function Get-Spent {
    $q = "SELECT round(coalesce(sum(cost_usd),0),4) FROM llm_usage WHERE at >= date_trunc('day', now())"
    $v = $q | docker compose exec -T db sh -c 'psql -tA -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
    return "$v".Trim()
}

$results = @()
$capped = $false
function Invoke-Step([string]$name, [string]$service, [string]$cmd, [bool]$paid) {
    if ($paid -and $script:capped) {
        Write-Log "== $name : SKIPPED (daily cap reached earlier in this run)"
        $script:results += [pscustomobject]@{Step = $name; Result = "skipped (cap)"; Seconds = 0}
        return
    }
    Write-Log "== $name : docker compose run --rm $service $cmd"
    $t0 = Get-Date
    $out = cmd /c "docker compose run --rm $service $cmd 2>&1"
    $code = $LASTEXITCODE
    foreach ($l in $out) { if ("$l" -notmatch '^\s*Container ') { Write-Log "   $l" } }
    $secs = [math]::Round(((Get-Date) - $t0).TotalSeconds, 1)
    $result = switch ($code) { 0 { "ok" } 3 { "stopped at daily cap" } default { "FAILED (exit $code)" } }
    if ($code -eq 3) { $script:capped = $true }
    Write-Log "== $name : $result in ${secs}s"
    $script:results += [pscustomobject]@{Step = $name; Result = $result; Seconds = $secs}
}

Write-Log "PIPELINE START  log: $log   spent today before: `$$(Get-Spent)"
if ($SkipCollect) {
    Write-Log "== 1 collect : SKIPPED (-SkipCollect)"
    $results += [pscustomobject]@{Step = "1 collect"; Result = "skipped"; Seconds = 0}
} else {
    Invoke-Step "1 collect" "collector" $(if ($FullCollect) { "collect due --force --full" } else { "collect due" }) $false
}
Invoke-Step "1b sources check" "collector" ("health --probe" + $(if ((Get-Date).DayOfWeek -eq 'Monday') { " --weekly" } else { "" })) $false
Invoke-Step "1c topics" "agent"     ("topics run" + $(if ($capped) { " --no-llm" } else { "" })) $false
Invoke-Step "1d markets" "collector" "markets run --quiet" $false
Invoke-Step "1e technology" "agent" ("technology run" + $(if ($capped) { " --no-llm" } else { "" })) $false
Invoke-Step "1e2 geopolitics" "agent" ("geopolitics run" + $(if ($capped) { " --no-llm" } else { "" })) $false
Invoke-Step "1f financials" "agent" "financials run" $true
Invoke-Step "1g news" "agent" "news run" $true
Invoke-Step "2 graph"   "agent"     "graph build" $true
if ($capped) { Invoke-Step "3 resolve" "agent" "resolve run --no-llm" $false }
else         { Invoke-Step "3 resolve" "agent" "resolve run" $false }
Invoke-Step "3b companies" "agent"   ("companies classify" + $(if ($capped) { " --no-llm" } else { "" })) $false
Invoke-Step "3c positions" "agent"   "positions extract all --mentions" $true
Invoke-Step "3d consultations" "agent" "positions consultations" $true
Invoke-Step "4 detect"  "collector" "detect --quiet" $false
Invoke-Step "5 digests" "agent"     ("due" + $(if ($ForceDigests) { " --force" } else { "" })) $true
Invoke-Step "5b newsletters" "agent" "newsletter due" $true
Invoke-Step "6 strategy" "agent"    ("strategy run" + $(if ($capped) { " --narratives 0" } else { "" })) $true
Invoke-Step "7 report"  "agent"     "report build --period week --if-due" $false

Write-Log "PIPELINE END    spent today after: `$$(Get-Spent)"
$results | Format-Table -AutoSize | Out-String | ForEach-Object { Write-Log $_ }
if ($results.Result -match "FAILED") { exit 1 }
if ($capped) { exit 3 }
exit 0

# Runs the agent jobs an admin starts from the web app (Agents > an agent > Run).
#
#   powershell -NoProfile -ExecutionPolicy Bypass -File scripts\agent_runner.ps1          keep listening
#   ... -Once                                                                               run what is queued, then stop
#
# The API only queues a job KEY (table agent_jobs, migration 49). This script looks the key up in
# common/agent_jobs.json, the same whitelist the API uses, and runs that command exactly like run_daily.ps1:
# `docker compose run --rm <service> <cmd>`, so each job keeps its own container and database login.
# One job at a time. Paid jobs stop by themselves at LLM_DAILY_BUDGET_USD (exit 3 = "capped").
param([switch]$Once, [int]$PollSeconds = 5)

$ErrorActionPreference = "Continue"
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Set-Location (Join-Path $PSScriptRoot "..")

$catalogue = @{}
foreach ($j in (Get-Content -Raw -Encoding UTF8 common/agent_jobs.json | ConvertFrom-Json).jobs) { $catalogue[$j.key] = $j }

function Invoke-Sql([string]$sql) {
    # -q: no "UPDATE 1" status lines, so the output is only the rows; the first row is returned.
    $out = @($sql | docker compose exec -T db sh -c 'psql -q -tA -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"')
    if ($out.Count -eq 0) { return "" }
    return "$($out[0])".Trim()
}

function Finish-Job([string]$id, [string]$status, [int]$code, [string]$text) {
    $tag = "out" + [guid]::NewGuid().ToString("N").Substring(0, 8)   # dollar-quote tag the output cannot contain
    Invoke-Sql "UPDATE agent_jobs SET status = '$status', exit_code = $code, finished_at = now(), output = `$$tag`$$text`$$tag`$ WHERE id = $id" | Out-Null
}

Write-Host "Agent runner: $($catalogue.Count) jobs allowed. Waiting for jobs from the web app (Ctrl+C to stop)."
while ($true) {
    $claimed = Invoke-Sql @"
UPDATE agent_jobs SET status = 'running', started_at = now()
WHERE id = (SELECT id FROM agent_jobs WHERE status = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)
RETURNING id || '|' || job;
"@
    if (-not $claimed) {
        if ($Once) { break }
        Start-Sleep -Seconds $PollSeconds
        continue
    }
    if ($claimed -notmatch '^(\d+)\|([a-z0-9-]+)$') {
        Write-Host "Unexpected answer from the database: $claimed"
        if ($Once) { break }
        Start-Sleep -Seconds $PollSeconds
        continue
    }
    $id, $key = $Matches[1], $Matches[2]
    $job = $catalogue[$key]
    if (-not $job) {
        Write-Host "#$id $key : not in common/agent_jobs.json, refused"
        Finish-Job $id "failed" -1 "Refused: '$key' is not in the job whitelist."
        continue
    }
    Write-Host "#$id $key : docker compose run --rm $($job.service) $($job.cmd)"
    $t0 = Get-Date
    $out = cmd /c "docker compose run --rm $($job.service) $($job.cmd) 2>&1"
    $code = $LASTEXITCODE
    $lines = @($out | ForEach-Object { "$_" } | Where-Object { $_ -notmatch '^\s*Container ' })
    $tail = ($lines | Select-Object -Last 60) -join "`n"
    $status = switch ($code) { 0 { "ok" } 3 { "capped" } default { "failed" } }
    Finish-Job $id $status $code $tail
    Write-Host "#$id $key : $status (exit $code) in $([math]::Round(((Get-Date) - $t0).TotalSeconds, 1))s"
}

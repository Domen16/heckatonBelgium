-- 49: agent jobs an admin starts from the web app (Agents > an agent > Run).
-- The API only QUEUES a job by its key from common/agent_jobs.json; it never runs anything and never stores a command.
-- scripts/agent_runner.ps1 (on the host, like run_daily.ps1) claims queued jobs, runs the whitelisted command with
-- `docker compose run --rm`, so every job keeps its own container and database login, and writes back the result.
CREATE TABLE IF NOT EXISTS agent_jobs (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    job           text NOT NULL,                  -- key in common/agent_jobs.json
    agent         text NOT NULL,
    requested_by  text NOT NULL,
    requested_at  timestamptz NOT NULL DEFAULT now(),
    status        text NOT NULL DEFAULT 'queued'
                  CHECK (status IN ('queued', 'running', 'ok', 'capped', 'failed', 'cancelled')),
    started_at    timestamptz,
    finished_at   timestamptz,
    exit_code     integer,
    output        text                            -- the last lines the job printed
);
CREATE INDEX IF NOT EXISTS agent_jobs_agent ON agent_jobs (agent, requested_at DESC);
CREATE INDEX IF NOT EXISTS agent_jobs_queued ON agent_jobs (requested_at) WHERE status = 'queued';

GRANT SELECT, INSERT ON agent_jobs TO market_api;
GRANT UPDATE (status, finished_at) ON agent_jobs TO market_api;   -- only to cancel a job still queued
GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO market_api;

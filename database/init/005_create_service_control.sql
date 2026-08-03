-- Durable desired-state for each controllable service's worker loop, set
-- via that service's own HTTP control endpoints (POST /start, POST /stop)
-- and read back by the service itself on startup, so a stop made through
-- the frontend survives a container restart rather than silently resetting.

CREATE TABLE IF NOT EXISTS service_control (
    service_name TEXT PRIMARY KEY,
    desired_state TEXT NOT NULL DEFAULT 'running',
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT service_control_state_check
        CHECK (desired_state IN ('running', 'stopped'))
);

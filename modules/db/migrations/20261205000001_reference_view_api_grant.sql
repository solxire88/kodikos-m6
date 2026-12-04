-- The api role reads the agent views to serve the agent tools, and gets SELECT on tables and
-- views that existed when roles were granted. The reference-library view came later.

-- migrate:up
GRANT SELECT ON agent_v_reference_chunk TO barn_api;

-- migrate:down
REVOKE SELECT ON agent_v_reference_chunk FROM barn_api;

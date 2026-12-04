-- Writers that insert or update by id need SELECT on the id column: Postgres checks it for
-- INSERT ... RETURNING id and UPDATE ... WHERE id = ... Column-level only, so these roles
-- still cannot read row contents (contracts/db/README.md Roles). Found by tests/test_roles.py.

-- migrate:up
GRANT SELECT (id) ON agent_run, agent_citation, briefing TO barn_agent_ro;
GRANT SELECT (id) ON clip TO barn_vision;

-- migrate:down
REVOKE SELECT (id) ON clip FROM barn_vision;
REVOKE SELECT (id) ON agent_run, agent_citation, briefing FROM barn_agent_ro;

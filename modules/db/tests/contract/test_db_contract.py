"""Contract test: every table and view listed in contracts/db/ is created by a migration."""

import re

from barn_testkit.db import migration_files, split_migration
from tests.test_migrations import CONTRACT_TABLES, CONTRACT_VIEWS


def test_contract_objects_are_created_somewhere():
    sql = "\n".join(split_migration(f)[0] for f in migration_files())
    for t in CONTRACT_TABLES:
        assert re.search(rf"CREATE TABLE {t} \(", sql), f"table {t} missing"
    for v in CONTRACT_VIEWS:
        assert re.search(rf"CREATE VIEW {v} AS", sql), f"view {v} missing"

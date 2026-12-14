# Recovery

From You, export the signed-in user's SQLite backup. Before import review matching local dates, download a current backup and explicitly confirm replacement. Check both replaced and unaffected dates. Keep backups private.

For full recovery take a consistent PostgreSQL backup with administrative access, restore to an isolated database and verify tables, counts and account ownership. Stop writes before switching. Keep the old database intact and revert the connection if verification fails before reopening writes.

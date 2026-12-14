# Database

Local SQLite uses reminder.db. Run python storage.py init only for a new, empty database. Hosted PostgreSQL uses DATABASE_URL and REQUIRE_EXISTING_DATABASE=1. Rabbit Reminder uses its own rabbitReminder database and rabbit_reminder schema with a separate runtime role. Keep the connection options intact. Verify the database, schema, ownership and expected records before changing settings. Use an administrative role only for explicit schema work.

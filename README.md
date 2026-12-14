# rabitreminder

Rabbit Reminder sends email reminders for one-time or recurring schedules. Dashboard offers Done, Snooze and Skip. Manage schedules in Reminders and review outcomes in History.

Based on RabbitDot. Install Python 3.12+, requirements-postgres.txt and Node. Run npm ci and npm run build:neon-auth. Copy .env.example to .env if absent, set unique secrets and configure mail. Initialize only a fresh database with python storage.py init. Run python app.py on port 5181. See [deployment](docs/deployment.md) and [external services](docs/external-services.md) for Docker, Railway, Neon and Brevo.

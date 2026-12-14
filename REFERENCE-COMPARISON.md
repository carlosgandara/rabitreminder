# Rabbit Reminder comparison

Reference revision `RabbitDot@2d8c581023187b675582a2ef21fb843e94685817`

December 14, 2026. Compared the desktop copy to the reference tracked files before editing. Keep all account workflows. Replace event tracking with scheduled reminders. A Gunicorn worker hook polls due rows so notifications run with the browser closed.

| Feature | Reference reviewed | Reused implementation | Difference | Decision | Evidence | Equivalent test |
| --- | --- | --- | --- | --- | --- | --- |
| Registration | templates/account.html and auth.py | templates/account.html | brand | requested | User requested same registration | tests/test_accounts.py |
| Login | auth.py and frontend/google-signin.js | auth.py | isolation, brand | requested | User requested separate accounts | tests/test_accounts.py |
| Profile | templates/profile.html | templates/profile.html | reminders | requested | User requested same account controls for reminders | tests/test_accounts.py |
| Time zone | dashboard_time.py | dashboard_time.py | none | unchanged | Browser zone | tests/test_accounts.py |
| Navigation | templates/base.html | templates/base.html | reminders, brand | requested | User requested Dashboard, Reminders, History and You | tests/test_accounts.py |
| Database | storage.py | storage.py | reminders, isolation | requested | User created rabbitReminder database | .github/workflows/boot.yml |
| Deployment | Dockerfile and railway.toml | Dockerfile | isolation | requested | User requested GitHub push | .github/workflows/boot.yml |
| Import | backup.py | backup.py | reminders | requested | User requested same backup workflow for reminders | tests/test_accounts.py |
| Report | reports.py | reports.py | reminders | requested | User requested reminder history | tests/test_accounts.py |
| Logging | app.py and templates/dashboard.html | templates/dashboard.html | reminders | requested | User requested reminder actions | tests/test_accounts.py |
| Delivery | auth.py | delivery.py | reminders | requested | User accepted email reminders | tests/test_accounts.py |

Final release evidence is pending an explicit final release request.

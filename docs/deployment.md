# Railway preparation

Use a new service for carlosgandara/rabitreminder only. No service is connected yet. The main branch runs development comparisons and Docker checks. For final release require the Production boot workflow on production, including review evidence, and enable branch protection and Railway Wait for CI before connecting production. Tags and manual workflow runs also require release evidence. Repository protection and Railway settings remain unverified.

Use the root Dockerfile and railway.toml. Stage the private .env.railway values as service variables. Replace blank BASE_URL with the public HTTPS origin, register that origin with Neon Auth and verify the Brevo sender and outbound IP. Keep REQUIRE_EXISTING_DATABASE=1 and never enable initialization during boot. Verify the database and take a readable backup before any storage change.

Confirm the deployed commit, Gunicorn boot and /health, then follow [authentication](authentication.md). Revert to the previous known good image if startup fails. Preserve the database and investigate the first exception before retrying.

Keep the service always on. Gunicorn automatically loads gunicorn.conf.py and starts the delivery thread after worker initialization. The worker checks the database every 20 seconds and claims up to 25 reminders per pass. Do not enable sleeping or run a second external scheduler. Verify a scheduled message with the browser closed, including delivery after snoozing. Check the service IP against Brevo after each deployment. Configure the exact HTTPS origin in Neon Auth before trying both Google buttons.

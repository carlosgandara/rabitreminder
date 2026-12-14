# Account checks

Use a fresh signed-out browser and disposable accounts on the deployed revision. Check email signup, age and policy consent, delivery, verification, sign-in and password reset. Test Google separately from Register and Continue with Google on login, including provider callback, password setup and returning sign-in. Check that a matching email alone cannot link accounts.

Create a reminder, confirm delivery, snooze it and mark it done, sign out, verify private routes redirect and sign back in to confirm persistence. Record the revision and each result without tokens. Local tests simulate providers. For missing mail check the sender, IP allowlist and BASE_URL. For callback failures check trusted origins and NEON_AUTH_BASE_URL.

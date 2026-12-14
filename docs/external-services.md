# Providers

Railway runs the Dockerfile. Move to another Docker host with the same private environment and PORT. Neon supplies PostgreSQL through DATABASE_URL. To move, back up and restore into isolated PostgreSQL, check schema, permissions and counts, freeze writes for the final copy and retain the source for rollback.

Brevo uses ENABLE_EMAIL, BREVO_API_KEY, EMAIL_FROM and BREVO_PREFLIGHT. Neon Auth uses ENABLE_GOOGLE and NEON_AUTH_BASE_URL. Set a flag to 0 to disable its flow. Keep a working sign-in and recovery path. BASE_URL must match the trusted HTTPS origin. Keep SECRET_KEY and JWT_SECRET_KEY private and app-specific. Changing mail providers requires replacing the delivery integration. Changing identity providers requires verified subject mapping or secure relinking. Test signup and recovery before cutover and retain old settings for rollback. Provider switching has not been tested.

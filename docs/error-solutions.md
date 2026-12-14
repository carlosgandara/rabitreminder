# Rabbit Reminder incidents

## 2026-12-14

- Resolved before startup. The copied folder contained RabbitDot configuration. Created separate signing keys, database role, schema, local storage and mail settings. Verified the empty database before initialization and checked health with the runtime role. Use tracked files only for future copies.
- Resolved. Two assertions matched an example placeholder and a pause confirmation. Used a distinct private title and checked the actual heading. Both targeted tests passed.
- Resolved. The initial Brevo delivery lookup returned no events for a mixed-case address. A lowercase lookup confirmed the same test message delivered. Check for delayed events before resending.
- Deployment pending. Set the public origin and authorize it in Neon Auth. Check Brevo from the hosting service and verify registration, recovery and reminder delivery separately.

---
paths:
  - 'packages/routing/**'
---

# Routing: the walk rule

The working walk rule since 0.13.9: on foot, walks up to 30 minutes count at both ends (`FASTEST_WALK` in `packages/routing/src/raptor.ts`, used by the app and the benches); the routing defaults (900/1800 s) are not the app's.

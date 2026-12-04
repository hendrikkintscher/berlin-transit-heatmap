---
paths:
  - 'packages/web/public/sw.js'
---

# Service worker

0.15.13 fixed an empty app after a deploy on a slow network (`shellReady()` in `packages/web/public/sw.js`). It is not confirmed that this was the "Navigation lädt nicht" Hendrik saw; if he reports it again, the cause is elsewhere.

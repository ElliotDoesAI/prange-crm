---
title: "Using the API"
---

The mobile API base URL and optional phone service base URL are configured separately. The contact, calendar and pipeline screens send a bearer token to the application API. Phone operations use the signed-in session at the phone service. A rejected session or missing workspace role must be resolved before retrying.

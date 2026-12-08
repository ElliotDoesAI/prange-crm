---
title: "Inbound events"
---

Configure the provider to deliver inbound messages and call events to POST /webhooks/provider. The service checks the Ed25519 signature against the raw request body and rejects stale timestamps. Use a dedicated voice connection and messaging profile for this workspace. A successful response acknowledges the event.

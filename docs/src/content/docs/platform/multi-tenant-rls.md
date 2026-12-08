---
title: "Tenant isolation"
---

The contacts and pipeline routes resolve the current organization before querying records. Any secondary lookup for an owner, opportunity or stage also needs that scope. For a hosted PostgreSQL deployment, test row-level policies separately using ordinary tenant credentials. The standalone phone service uses a separate database and provider account per workspace.

---
title: "Authentication"
---

The mobile app signs in with its authentication project and obtains a short-lived access token. API calls send this token in the Authorization header using the Bearer scheme. The phone service also checks the operator role and workspace using administrator-managed metadata.

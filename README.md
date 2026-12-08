# Prange CRM

A full-stack CRM for small service businesses, published as a reference. It is not maintained and is not run in production anywhere. Use it to read how the pieces fit together, or as a starting point for your own build.

The product name shown in the app is a setting (`APP_NAME`, default "CRM"), so it can carry any brand.

## What is in it

| Folder | What it is |
| --- | --- |
| `api/` | FastAPI back end: multi-tenant data model with row-level scoping, roles and permissions, MFA, encrypted credentials, contacts, companies, pipelines and deals, conversations, calendar and booking, quotes, invoices and jobs, forms and funnels, automations, reports, billing and integrations (OAuth connectors, payments, calendars, mail, accounting, LLMs). |
| `web/` | Next.js app: the signed-in CRM dashboard plus public forms, funnels and booking pages. |
| `mobile/` | Expo (React Native) app: contacts, inbox, scheduling, pipeline, field work and team chat. |
| `telephony/` | Phone service: inbound call routing, an AI voice agent for inbound calls, voicemail transcription, two-way SMS in a conversation, number management and manual click-to-call. |
| `docs/` | Astro documentation site. |

The API defaults to production. Set `SECRETS_ENCRYPTION_KEYS` to a Fernet key in staging and production. For local development, set `APP_ENV=development`. Public POST routes require Redis. Start Uvicorn with `--no-proxy-headers` so the API can check forwarded addresses against `TRUSTED_PROXIES`.

Each folder has its own README with setup steps. Every credential comes from environment variables; the `.env.example` files list them with placeholder values.

## Left out on purpose

Cold outreach features are not included: cold SMS, auto and power dialers, ringless voicemail, automated text-back, outbound AI calls, call recording, lead scraping and email finding. They carry consent and telemarketing obligations that a reference copy cannot meet.

## License

MIT. See `LICENSE`.

# CRM web

The Next.js app includes a signed-in workspace for contacts, companies, deals, conversations, scheduling, tasks, quotes, invoices, jobs, intake forms and funnels. Team members can configure workflows, review reports and manage permitted settings. Customers can book appointments and complete published forms without a workspace login.

## Run locally

Use Node.js 22.13 or later. Run `npm ci`, configure your own backend and Supabase project, then run `npm run dev`. Open the app and sign in with a user who belongs to a workspace in the API. The public display name defaults to CRM.

Set the following before building. Variables beginning with NEXT_PUBLIC are bundled into the browser.

| Variable | Purpose |
| --- | --- |
| NEXT_PUBLIC_APP_NAME | Optional display name |
| NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY | Public browser key for the card form on checkout links |
| NEXT_PUBLIC_POSTHOG_KEY and NEXT_PUBLIC_POSTHOG_HOST | Optional project key and HTTPS endpoint for application error events. Both must be set to enable reporting. |
| NEXT_PUBLIC_SUPABASE_URL | Supabase Auth project URL |
| NEXT_PUBLIC_SUPABASE_ANON_KEY | Supabase public anonymous key |
| NEXT_PUBLIC_API_URL | Optional API origin for browser requests. The default is the current origin. |
| INTERNAL_API_URL | Backend origin used for server requests and the same-origin API proxy |
| NEXT_PUBLIC_SITE_URL | Public origin for sign-in callbacks and server-generated links |
| NEXT_PUBLIC_APP_HOSTS | Optional comma-separated app hosts when using custom funnel domains |
| NEXT_PUBLIC_FUNNEL_DOMAIN | Optional base domain for funnel share links |

Configure OAuth redirects to the app's `/auth/callback` path. Payment provider credentials, webhook signing secrets and OAuth client secrets belong in the API environment. The browser starts a provider connection through the authenticated API. Public map tiles load only when the property map is opened.

Run `npm test` for the offline tests and `npm run build` for a production build. The sign-in setup page appears when public auth configuration is missing.

To display property map tiles, set NEXT_PUBLIC_PROPERTY_TILE_URL to your authorized tile template with {z}, {x} and {y}, and NEXT_PUBLIC_PROPERTY_TILE_ATTRIBUTION to its required credit. With no URL, the boundary picker uses a blank background.

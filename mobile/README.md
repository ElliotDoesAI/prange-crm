# CRM mobile

An Expo app for contacts, conversation history, calendars, pipelines, team chat and field work.

Set `APP_NAME` to change the app display name. Its default is `CRM`.

Copy `.env.example` to `.env.local` and set the API URL, Supabase URL and Supabase publishable or anonymous key for your own development environment. These settings are visible to anyone who installs the app. Use a development CRM account for sign-in. Set `EAS_PROJECT_ID` for push registration if you use Expo Application Services.

Run `npm ci`, then `npm start` from this folder. Run `npm run typecheck` for the TypeScript check.

Set `EXPO_PUBLIC_TELEPHONY_URL` to connect the standalone phone service. Its README describes staff roles and callback numbers. Use Inbox to reply to incoming messages or call the contact from the thread menu. Phone administrators can open Phone numbers in Settings.

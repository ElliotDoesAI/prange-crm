# Phone service

This FastAPI service runs one workspace per instance. Use a dedicated Telnyx account and private SQLite volume for each workspace. Copy the example environment settings into your process environment, install the Python project, then start it with `uvicorn src.app:app` in this directory. Use HTTPS for the deployed service and authentication URL.

Set the authentication project URL and anonymous key. In the identity provider's administrator-controlled app metadata, give a staff account a `phone_workspace` matching `PHONE_WORKSPACE_ID` and a `phone_role` of `member` or `admin`. Add an E.164 `phone_callback` to enable manual click-to-call for that user. The service validates the signed-in session with the identity provider. Use the current workspace ID in the mobile app. The `admin` role can manage all numbers on this dedicated provider account.

Configure the Telnyx public verification key, API key, messaging profile and voice connection. Point both inbound webhooks to `/webhooks/provider`. New incoming SMS messages create threads. A signed-in team member can reply to one thread or ring their own staff phone and connect the existing contact. Staff record the contact’s call permission and how it was obtained before placing a callback. STOP blocks replies and callbacks and sends a confirmation. HELP and INFO return assistance instructions using APP_NAME. START reopens the text thread. Configure one keyword responder for the number to avoid duplicate carrier replies. The database holds phone numbers, message history and voicemail text and requires private storage and a retention policy.

Incoming calls ring the optional `INBOUND_STAFF_NUMBER` first. If nobody answers, the service starts the configured inbound Telnyx AI assistant. The service speaks INBOUND_ASSISTANT_DISCLOSURE and waits for speech to finish before starting the assistant. An empty disclosure sends the call to voicemail. With no assistant selected, the service explains that voicemail will be transcribed and starts live transcription when the prompt ends. Final text appears in the conversation. It makes no request to record or store call audio. Disable provider-side recording and retention separately as appropriate for your environment.

Use the mobile Phone numbers screen to search by US area code, submit a single-number order and release a selected owned number. Ordering and releasing affect the configured provider account. A submitted order may take time to appear in its inventory.

The provider key stays on the server. The mobile app only needs the phone service URL and its normal user session.

For Expo web, set `MOBILE_WEB_ORIGIN` to the exact origin of the web app. Native mobile clients do not need this setting.

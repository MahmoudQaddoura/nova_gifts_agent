# Nova Gifts lead capture agent

Instagram DM lead capture bot for the fictional Nova Gifts shop. A Hermes agent runs the conversation, a FastAPI bridge handles Instagram, leads land in SQLite, a login-protected portal shows them, and Resend emails the sales team when a lead becomes an MQL.

## Architecture

- FastAPI app is the bridge. It receives Meta webhook events and sends replies through the Instagram Messaging API.
- Hermes classifies the first message and judges replies that go off script.
- The conversation is a fixed script with a few rules. Lead state lives in SQLite, not in agent memory.
- The portal is login protected. It lists leads, shows transcripts, exports CSV, and moves status from New to MQL to Sent to sales.
- Resend sends the sales email when a lead becomes an MQL.

## Stack

- Python, FastAPI, uvicorn
- SQLite, no ORM
- Hermes Agent for classification
- Meta Instagram Messaging API
- Resend for email

## Setup

1. Create a Meta developer app and add the Instagram product with the Facebook login setup.
2. Connect an Instagram business account to a Facebook Page.
3. Generate a long lived Page access token with these permissions: instagram_basic, instagram_manage_messages, pages_manage_metadata, pages_show_list.
4. Copy .env.example to .env and fill in the values.
5. Install dependencies and run the app.
6. Put the app Live, then subscribe the webhook (object instagram, field messages) to your public /webhook URL with your verify token.
7. Subscribe the app to the account: POST to /{page-id}/subscribed_apps and /{ig-id}/subscribed_apps with subscribed_fields=messages.
8. Turn on Allow Access to Messages in the Instagram account message controls.

## Environment variables

META_APP_ID, META_APP_SECRET, PAGE_ID, PAGE_ACCESS_TOKEN, IG_BUSINESS_ACCOUNT_ID, VERIFY_TOKEN, PORTAL_USERNAME, PORTAL_PASSWORD, EMAIL_API_KEY, EMAIL_FROM, EMAIL_TO.

See .env.example. Never commit .env.

## Run

```
python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

The portal is at /login. Default login is sales / novagifts-demo-2026 unless PORTAL_USERNAME and PORTAL_PASSWORD are set.

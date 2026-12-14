# AI Email Draft Agent

A chat-based assistant for writing emails, saving Gmail drafts, sending email,
and scheduling calendar meetings with attendees.

## Google authentication setup

The backend uses Google OAuth to access Gmail and Google Calendar. Complete
these steps once before using those features:

1. In the [Google Cloud Console](https://console.cloud.google.com/), create or
   select a project.
2. Enable the **Gmail API** and **Google Calendar API** for that project.
3. Configure the OAuth consent screen. If the app is in testing mode, add the
   Google account you will use as a test user.
4. Create an OAuth client ID with application type **Desktop app** and download
   its JSON file.
5. Save the downloaded file as `backend/credentials.json`. Keep it private and
   do not commit or share it.
6. Start the backend from the `backend` directory as described below, then
   authorize Google in the browser when prompted. The backend saves the
   resulting authorization in `backend/token.json` for later use. Keep this
   file private too.

The app requests these Google permissions:

- `gmail.compose` to create drafts and send email.
- `calendar.freebusy` to check availability.
- `calendar.events.owned` to create calendar events on the signed-in account's
  calendar.

If you change the requested permissions or need to authorize a different
Google account, remove `backend/token.json` and authorize again.

## Run locally

Prerequisites: Python and Node.js/npm.

In a terminal, install the backend dependencies and start the API:

```powershell
Set-Location backend
python -m pip install -r requirements.txt
python -m uvicorn chat_api:app --reload --port 8000
```

In a second terminal, start the chat interface:

```powershell
Set-Location frontend_ui\app
npm install
npm start
```

Open [http://localhost:4200](http://localhost:4200). The frontend connects to
the backend at `http://localhost:8000` and uses its `/ws/chat` WebSocket
endpoint. The backend health check is available at
`http://localhost:8000/api/health`.

## Use the assistant

Open the app and describe what you want in the chat. The welcome screen also
offers quick-start suggestions for drafting an email or planning a meeting.
For example:

- “Write a follow-up email to alex@example.com about our proposal.”
- “Save this email as a Gmail draft.”
- “Send this email to alex@example.com.”
- “Schedule a 30-minute project meeting with alex@example.com tomorrow
  afternoon.”

### Email and meeting workflow

- The assistant drafts or revises the email in the conversation. Follow its
  prompts to provide missing details.
- After drafting, choose **SAVE**, **SEND EMAIL**, or both. Choosing neither
  leaves the email unchanged.
- For sending, the assistant asks whether to add CC and BCC recipients, then
  requests and validates any addresses you choose to provide.
- Before sending, review the confirmation card with the To, optional CC/BCC,
  subject, and message body. Choose **Send**, **Update** to revise and review
  again, or **Cancel**.
- For a meeting, provide the title, attendee email addresses, date/time, and
  duration when known. The assistant checks availability and schedules the
  event in a free slot. It then asks you to review and confirm the meeting
  email before sending it.
- The chat reports send success only after Gmail confirms the send. The result
  includes the recipient, optional CC/BCC, timestamp, and any failure reason
  returned by the workflow.

### Chat interface

- **New conversation** closes the current WebSocket connection and clears the
  conversation from the interface. Conversation state is held for the lifetime
  of that connection.
- The header shows whether the chat API is connected. A typing indicator
  appears while the assistant is responding, and connection or request errors
  are shown in the conversation.
- Press **Enter** to send a message; press **Shift+Enter** to add a new line.
- The chat layout adapts to narrow screens and includes keyboard focus and
  screen-reader labels for its main controls.

For more details about the Angular chat interface and its API behavior, see
[frontend_ui/app/README.md](frontend_ui/app/README.md).

## Configuration

To connect the frontend to an API hosted elsewhere, set the `chat-api-base` meta
tag in `frontend_ui/app/src/index.html` to the API's HTTP(S) base URL. The
frontend uses the matching `ws:` or `wss:` protocol for its `/ws/chat`
connection.

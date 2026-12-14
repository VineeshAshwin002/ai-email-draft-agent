# Email Assistant chat

The Angular application provides the chat interface. Its WebSocket API runs the
existing LangGraph email/calendar workflow and forwards clarification and
approval prompts to the conversation.

## Run locally

From the repository root, install the Python dependencies if needed and start
the API:

```powershell
python -m pip install -r requirements.txt
python -m uvicorn chat_api:app --reload --port 8000
```

In another terminal, start the Angular app:

```powershell
Set-Location frontend_ui\app
npm install
npm start
```

Open `http://localhost:4200`. The app connects to `ws://localhost:8000/ws/chat`
and keeps the conversation state for the lifetime of that WebSocket connection.
Use **New conversation** to close the current connection and start a fresh
conversation. The backend also exposes `GET /api/health`.

After an email draft is created, select **SAVE**, **SEND EMAIL**, or both. When
sending is selected, the assistant asks whether to add CC and BCC addresses
before requesting each address, validates any provided addresses, and performs
only the selected actions. Before sending, review the To, optional CC/BCC,
subject, and body in the email confirmation card. Choose **Send**, **Update**
(then review the revised message), or **Cancel**. Meeting emails also require
this confirmation after the calendar event is scheduled. The chat reports send
success only after Gmail confirms the send, and includes the recipient,
optional CC/BCC, timestamp, and failure reason when applicable. If no action is
selected, the draft is left unchanged.

To use a backend running on a different host or port, set the
`chat-api-base` meta tag in `src/index.html` to its HTTP(S) base URL, for
example `https://api.example.com`. The frontend selects `ws:` or `wss:` to
match the page and connects to that host's `/ws/chat` endpoint.

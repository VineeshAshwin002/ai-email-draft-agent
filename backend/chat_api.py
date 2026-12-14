import asyncio
import logging
from concurrent.futures import Future
from typing import Any

from fastapi import FastAPI, WebSocket, WebSocketDisconnect

import graph as email_graph


logger = logging.getLogger(__name__)
app = FastAPI(title="Email Assistant API")


@app.get("/api/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@app.websocket("/ws/chat")
async def chat(websocket: WebSocket) -> None:
    await websocket.accept()
    loop = asyncio.get_running_loop()
    incoming: asyncio.Queue[str | None] = asyncio.Queue()
    state: dict[str, Any] = {
        "messages": [],
        "user_request": None,
        "email_draft": None,
        "meeting_result": None,
    }

    async def receive_messages() -> None:
        try:
            while True:
                payload = await websocket.receive_json()
                content = payload.get("content") if isinstance(payload, dict) else None
                if not isinstance(content, str) or not content.strip():
                    await websocket.send_json(
                        {"type": "error", "content": "Please send a non-empty message."}
                    )
                    continue
                await incoming.put(content.strip())
        except WebSocketDisconnect:
            await incoming.put(None)

    def send_from_thread(payload: dict[str, Any]) -> None:
        future: Future[None] = asyncio.run_coroutine_threadsafe(
            websocket.send_json(payload), loop
        )
        future.result()

    async def run_turn(first_message: str) -> None:
        nonlocal state
        first_input = True

        def prompt_user(
            prompt: str,
            *,
            input_type: str = "text",
            options: list[str] | None = None,
            details: dict[str, str | None] | None = None,
        ) -> str:
            nonlocal first_input
            if first_input:
                first_input = False
                return first_message
            prompt_event: dict[str, Any] = {
                "type": input_type if input_type == "email_confirmation" else "prompt",
                "content": prompt,
            }
            if options is not None:
                prompt_event["options"] = options
            if details is not None:
                prompt_event["details"] = details
            send_from_thread(prompt_event)
            answer_future = asyncio.run_coroutine_threadsafe(incoming.get(), loop)
            answer = answer_future.result()
            if answer is None:
                raise RuntimeError("The chat connection was closed.")
            return answer

        def notify_user(message: str) -> None:
            send_from_thread({"type": "assistant", "content": message})

        def invoke_graph() -> dict[str, Any]:
            with email_graph.chat_io(prompt_user, notify_user):
                return email_graph.graph.invoke(state)

        state = await asyncio.to_thread(invoke_graph)

    receiver = asyncio.create_task(receive_messages())
    try:
        while True:
            first_message = await incoming.get()
            if first_message is None:
                break
            try:
                await run_turn(first_message)
            except Exception:
                logger.exception("Chat graph execution failed")
                await websocket.send_json(
                    {
                        "type": "error",
                        "content": "The request could not be completed. Please try again.",
                    }
                )
            else:
                await websocket.send_json({"type": "turn_complete"})
    except WebSocketDisconnect:
        pass
    finally:
        receiver.cancel()
        await asyncio.gather(receiver, return_exceptions=True)

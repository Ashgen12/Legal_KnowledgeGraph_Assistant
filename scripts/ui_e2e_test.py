from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
import sys
import uuid
from typing import Any, Dict, List, Optional

import httpx
import socketio


CHAINLIT_BASE_URL = "http://127.0.0.1:8501"
BACKEND_BASE_URL = "http://127.0.0.1:8000"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def pretty(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=True)


class UITestHarness:
    def __init__(self) -> None:
        self.sio = socketio.AsyncClient(reconnection=False, logger=False, engineio_logger=False)
        self.session_id = str(uuid.uuid4())
        self.messages: List[Dict[str, Any]] = []
        self.actions: List[Dict[str, Any]] = []

        @self.sio.on("new_message")
        async def on_new_message(data):
            self.messages.append(data)

        @self.sio.on("action")
        async def on_action(data):
            self.actions.append(data)

    async def connect(self) -> None:
        auth = {
            "sessionId": self.session_id,
            "userEnv": "{}",
            "clientType": "webapp",
            "chatProfile": None,
            "threadId": None,
        }

        await self.sio.connect(
            CHAINLIT_BASE_URL,
            socketio_path="ws/socket.io",
            auth=auth,
            transports=["websocket", "polling"],
        )
        await self.sio.emit("connection_successful")

    async def disconnect(self) -> None:
        if self.sio.connected:
            await self.sio.disconnect()

    async def send_user_message(self, text: str) -> None:
        payload = {
            "message": {
                "id": str(uuid.uuid4()),
                "parentId": None,
                "createdAt": utc_now_iso(),
                "name": "User",
                "type": "user_message",
                "output": text,
                "metadata": {},
            },
            "fileReferences": None,
        }
        await self.sio.emit("client_message", payload)

    async def wait_for(self, predicate, timeout: float = 45.0):
        deadline = asyncio.get_event_loop().time() + timeout
        while asyncio.get_event_loop().time() < deadline:
            result = predicate()
            if result:
                return result
            await asyncio.sleep(0.2)
        return None

    async def invoke_action(self, action: Dict[str, Any]) -> Dict[str, Any]:
        payload = {
            "sessionId": self.session_id,
            "action": action,
        }
        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(f"{CHAINLIT_BASE_URL}/project/action", json=payload)
            response.raise_for_status()
            return response.json()


async def wait_for_answer_after(
    harness: UITestHarness,
    start_index: int,
    timeout: float = 90.0,
) -> Optional[Dict[str, Any]]:
    def pick_answer() -> Optional[Dict[str, Any]]:
        for message in harness.messages[start_index:]:
            if message.get("type") != "assistant_message":
                continue

            content = extract_content(message).strip()
            if not content:
                continue

            if "Legal Knowledge Graph Assistant is ready" in content:
                continue

            return message

        return None

    return await harness.wait_for(
        pick_answer,
        timeout=timeout,
    )


async def send_query_and_validate(
    harness: UITestHarness,
    question: str,
    expected_fragment: str,
) -> Dict[str, Any]:
    print(f"Sending query: {question}")
    start_index = len(harness.messages)
    await harness.send_user_message(question)

    answer = await wait_for_answer_after(harness, start_index)
    if not answer:
        recent_messages = [extract_content(m) for m in harness.messages[start_index:]][:5]
        raise RuntimeError(
            f"No answer message received for query: {question}\n"
            f"Recent UI messages: {pretty(recent_messages)}"
        )

    content = extract_content(answer)
    if "The query pipeline encountered an execution error" in content:
        raise RuntimeError(f"Pipeline error returned for query: {question}\n{content}")

    if expected_fragment.lower() not in content.lower():
        raise RuntimeError(
            f"Answer did not include expected fragment '{expected_fragment}' for query: {question}\n{content}"
        )

    print("Answer received:\n" + content)
    return answer


def extract_content(message: Dict[str, Any]) -> str:
    return str(message.get("output") or "")


async def main() -> int:
    harness = UITestHarness()
    print("[1/6] Checking backend and frontend availability...")

    async with httpx.AsyncClient(timeout=20) as client:
        health = (await client.get(f"{BACKEND_BASE_URL}/health")).json()
        print("Backend health:", pretty(health))
        if not health.get("neo4j_connected"):
            print("FAIL: Neo4j is not connected.")
            return 1

        front_status = (await client.get(CHAINLIT_BASE_URL)).status_code
        print("Frontend status:", front_status)
        if front_status != 200:
            print("FAIL: Frontend is not reachable.")
            return 1

    try:
        print("[2/6] Opening UI socket session...")
        await harness.connect()

        print("[3/6] Checking chat readiness...")
        await asyncio.sleep(1.5)

        print("[4/6] Sending UI message: section versioning...")
        await send_query_and_validate(
            harness,
            "What is the current version of Section 58?",
            "Section 58",
        )

        await send_query_and_validate(
            harness,
            "What amendments affected Section 58?",
            "Citations:",
        )

        await send_query_and_validate(
            harness,
            "Which rules are applicable under Section 3?",
            "Rule",
        )

        await send_query_and_validate(
            harness,
            "Explain Section 10A with context.",
            "Section 10A",
        )

        print("[5/6] Verifying Show Trace action is present...")
        show_trace_action = await harness.wait_for(
            lambda: next((a for a in harness.actions if a.get("name") == "show_trace"), None),
            timeout=20,
        )
        if not show_trace_action:
            print("FAIL: Show Trace action was not emitted in UI response.")
            print("Actions captured:", pretty(harness.actions[-5:]))
            return 1

        print("Invoking Show Trace action via Chainlit action API...")
        action_result = await harness.invoke_action(show_trace_action)
        print("Action result:", pretty(action_result))

        print("[6/6] Waiting for trace message content...")
        trace_message = await harness.wait_for(
            lambda: next((m for m in harness.messages if "Execution trace" in extract_content(m)), None),
            timeout=25,
        )
        if not trace_message:
            print("FAIL: Trace message not received after action click.")
            return 1

        print("Trace message received.")
        print("PASS: UI end-to-end flow is working (message -> answer -> show trace action -> trace output).")
        return 0

    finally:
        await harness.disconnect()


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))

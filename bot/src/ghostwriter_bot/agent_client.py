import httpx


class AgentClient:
    def __init__(self, http: httpx.AsyncClient) -> None:
        self.http = http

    async def reply(self, thread_id: str, message_id: int, text: str) -> str | None:
        response = await self.http.post(
            f"/v1/threads/{thread_id}/messages",
            json={"message_id": str(message_id), "text": text},
        )
        response.raise_for_status()
        match response.json():
            case {"status": "replied", "reply": {"text": str(answer)}}:
                return answer
            case {"status": "no_reply", "reply": None}:
                return None
        raise ValueError("Unexpected agent response")

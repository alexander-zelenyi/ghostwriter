import asyncio

import httpx


def _retry_delay(response: httpx.Response) -> float | None:
    if response.status_code != 503:
        return None
    seconds = response.headers.get("Retry-After", "")
    if not (seconds.isascii() and seconds.isdecimal()):
        return None
    try:
        body = response.json()
    except ValueError:
        return None
    match body:
        case {"error": {"code": "llm_unavailable"}}:
            return float(seconds)
    return None


class AgentClient:
    def __init__(self, http: httpx.AsyncClient, *, budget_seconds: float = 150) -> None:
        self.http = http
        self.budget_seconds = budget_seconds

    async def reply(self, thread_id: str, message_id: int, text: str) -> str | None:
        path = f"/v1/threads/{thread_id}/messages"
        payload = {"message_id": str(message_id), "text": text}
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.budget_seconds
        try:
            async with asyncio.timeout_at(deadline):
                try:
                    response = await self.http.post(path, json=payload)
                except httpx.TimeoutException:
                    if loop.time() >= deadline:
                        raise
                else:
                    delay = _retry_delay(response)
                    if delay is None or delay >= deadline - loop.time():
                        return self._reply_text(response)
                    await asyncio.sleep(delay)
                    if loop.time() >= deadline:
                        response.raise_for_status()
                response = await self.http.post(path, json=payload)
        except TimeoutError as exc:
            raise httpx.TimeoutException("Agent reply exceeded its time budget") from exc
        return self._reply_text(response)

    @staticmethod
    def _reply_text(response: httpx.Response) -> str | None:
        response.raise_for_status()
        match response.json():
            case {"status": "replied", "reply": {"text": str(answer)}}:
                return answer
            case {"status": "no_reply", "reply": None}:
                return None
        raise ValueError("Unexpected agent response")

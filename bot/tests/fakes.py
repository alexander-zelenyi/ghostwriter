import httpx


class FakeAgentAPI:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.response = httpx.Response(200, json={"status": "replied", "reply": {"text": "Hello!"}})

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.response

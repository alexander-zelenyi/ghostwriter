import httpx


class FakeAgentAPI:
    def __init__(self) -> None:
        self.requests: list[httpx.Request] = []
        self.first_result: httpx.Response | httpx.TimeoutException | None = None
        self.response = httpx.Response(200, json={"status": "replied", "reply": {"text": "Hello!"}})

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if len(self.requests) == 1 and self.first_result is not None:
            if isinstance(self.first_result, httpx.TimeoutException):
                raise self.first_result
            return self.first_result
        return self.response

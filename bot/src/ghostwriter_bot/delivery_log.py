from collections import OrderedDict
from typing import Literal

type MessageKey = tuple[str | None, int, int]  # Optional business connection, chat, message.
type DeliveryOutcome = Literal["sent", "unknown"]


class DeliveryLog:
    """Keep the most recent send outcomes for the sequential polling process."""

    def __init__(self, capacity: int = 1024) -> None:
        self._capacity = capacity
        self._entries: OrderedDict[MessageKey, DeliveryOutcome] = OrderedDict()

    def __contains__(self, key: MessageKey) -> bool:
        return key in self._entries

    def record(self, key: MessageKey, outcome: DeliveryOutcome) -> None:
        self._entries[key] = outcome
        if len(self._entries) > self._capacity:
            self._entries.popitem(last=False)

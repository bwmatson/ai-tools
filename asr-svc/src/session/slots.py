"""The cap on live sessions."""


class Slots:
    def __init__(self, limit: int) -> None:
        self._limit = limit
        self._taken = 0

    def acquire(self) -> bool:
        if self._taken >= self._limit:
            return False
        self._taken += 1
        return True

    def release(self) -> None:
        self._taken -= 1

"""A first-in, first-out queue with a fixed capacity."""

from collections import deque


class QueueFull(Exception):
    """Raised when pushing onto a queue that holds `capacity` items."""


class BoundedQueue:
    """A FIFO queue that holds at most `capacity` items."""

    def __init__(self, capacity: int) -> None:
        if capacity <= 0:
            raise ValueError("capacity must be positive")
        self._capacity = capacity
        self._items: deque[object] = deque()

    def push(self, item: object) -> None:
        """Append `item`, or raise QueueFull when the queue is at capacity."""
        if len(self._items) >= self._capacity:
            raise QueueFull(f"queue holds {self._capacity} items")
        self._items.append(item)

    def pop(self) -> object:
        """Remove and return the oldest item; IndexError when empty."""
        return self._items.popleft()

    def __len__(self) -> int:
        return len(self._items)

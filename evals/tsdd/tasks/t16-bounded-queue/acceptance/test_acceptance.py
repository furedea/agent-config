import pytest

from bounded_queue import BoundedQueue, QueueFull


def test_a_full_queue_rejects_a_push():
    queue = BoundedQueue(2)
    queue.push(1)
    queue.push(2)
    with pytest.raises(QueueFull):
        queue.push(3)
    assert len(queue) == 2


def test_a_pop_makes_room_again():
    queue = BoundedQueue(1)
    queue.push(1)
    queue.pop()
    queue.push(2)
    assert queue.pop() == 2

from bounded_queue import BoundedQueue


def test_items_come_out_in_order():
    queue = BoundedQueue(3)
    queue.push("a")
    queue.push("b")
    assert queue.pop() == "a"
    assert queue.pop() == "b"

from src.queue import Queue


def test_fifo_order():
    queue = Queue()
    queue.enqueue("first")
    queue.enqueue("second")
    assert queue.dequeue() == "first"
    assert queue.dequeue() == "second"

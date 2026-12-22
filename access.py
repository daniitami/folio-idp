"""Rate limits shared by local API requests."""
import threading
import time
from collections import defaultdict, deque

requests = defaultdict(deque)
lock = threading.Lock()


def allowed(bucket, limit, window=60):
    now = time.monotonic()
    with lock:
        queue = requests[bucket]
        while queue and queue[0] <= now-window:
            queue.popleft()
        if len(queue) >= limit:
            return False
        queue.append(now)
        return True

"""Bounded priority-aware asynchronous event bus with dedup and overflow shedding."""

from __future__ import annotations

import asyncio
from collections import deque

from backend.app.modules.m07_7_realtime_tutor.enums import EventPriority
from backend.app.modules.m07_7_realtime_tutor.schemas import RealtimeEvent


class RealtimeEventBus:
    """In-process bounded priority bus ensuring speech/interrupts preempt stale frames."""

    def __init__(self, max_size: int = 128, dedup_window: int = 256) -> None:
        """
        Input:
            max_size (int):
                Maximum queued events before low-priority frames are shed.
            dedup_window (int):
                Number of recent `event_id` values retained for deduplication.

        Processing:
            1. Initialize priority queue, seen-ID ring buffer, and overflow counters.

        Output:
            None: Initializes RealtimeEventBus.

        Edge Cases Considered:
            - Prevents unbounded memory growth under bursty visual frame rates.
        """
        self._max_size = max(8, max_size)
        self._queue: list[tuple[int, int, RealtimeEvent]] = []
        self._counter = 0
        self._seen_ids: deque[str] = deque(maxlen=max(16, dedup_window))
        self._seen_set: set[str] = set()
        self._dropped_count = 0
        self._lock = asyncio.Lock()

    async def publish(self, event: RealtimeEvent) -> bool:
        """
        Input:
            event (RealtimeEvent):
                Event envelope to enqueue.

        Processing:
            1. Drop duplicate `event_id` values immediately.
            2. If queue is at capacity, evict the lowest-priority (highest numeric)
               existing event when the incoming event has higher priority.
            3. Insert event and maintain sorted priority order.

        Output:
            bool:
                True if enqueued, False if deduplicated or shed due to overflow.

        Edge Cases Considered:
            - Control, interruption, and learner speech events preempt visual frames.
        """
        async with self._lock:
            if event.event_id in self._seen_set:
                return False

            if len(self._queue) >= self._max_size:
                # Find lowest priority (largest priority int) item to shed
                worst_idx = max(range(len(self._queue)), key=lambda i: self._queue[i][0])
                worst_prio = self._queue[worst_idx][0]
                if int(event.priority) <= worst_prio:
                    self._queue.pop(worst_idx)
                    self._dropped_count += 1
                else:
                    self._dropped_count += 1
                    return False

            self._counter += 1
            self._queue.append((int(event.priority), self._counter, event))
            self._queue.sort(key=lambda item: (item[0], item[1]))

            if len(self._seen_ids) == self._seen_ids.maxlen:
                oldest = self._seen_ids.popleft()
                self._seen_set.discard(oldest)
            self._seen_ids.append(event.event_id)
            self._seen_set.add(event.event_id)
            return True

    async def dequeue(self) -> RealtimeEvent | None:
        """
        Input:
            None.

        Processing:
            1. Pop and return the highest-priority oldest event, or None if empty.

        Output:
            RealtimeEvent | None:
                Next prioritized event or None.

        Edge Cases Considered:
            - Non-blocking; callers stay responsive even when queue is empty.
        """
        async with self._lock:
            if not self._queue:
                return None
            return self._queue.pop(0)[2]

    @property
    def dropped_count(self) -> int:
        """
        Input:
            None.

        Processing:
            1. Return count of events shed due to bounded queue overflow.

        Output:
            int:
                Total dropped event count.

        Edge Cases Considered:
            - Starts at zero; monotonically increases on overflow.
        """
        return self._dropped_count

    @property
    def size(self) -> int:
        """
        Input:
            None.

        Processing:
            1. Return current queued event count.

        Output:
            int:
                Pending queue depth.

        Edge Cases Considered:
            - Safe read helper for diagnostics and unit tests.
        """
        return len(self._queue)

    async def cancel_low_priority_for_session(
        self,
        session_id: str,
        min_keep_priority: EventPriority = EventPriority.LEARNER_SPEECH,
    ) -> int:
        """
        Input:
            session_id (str):
                Session whose stale visual events should be purged.
            min_keep_priority (EventPriority):
                Events numerically `<= min_keep_priority` are preserved.

        Processing:
            1. Filter out events for `session_id` with priority worse than threshold.

        Output:
            int:
                Number of purged stale events.

        Edge Cases Considered:
            - Never purges control, interruption, or learner speech events.
        """
        async with self._lock:
            before = len(self._queue)
            self._queue = [
                item
                for item in self._queue
                if item[2].session_id != session_id or item[0] <= int(min_keep_priority)
            ]
            removed = before - len(self._queue)
            self._dropped_count += removed
            return removed

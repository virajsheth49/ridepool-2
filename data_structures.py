"""
data_structures.py — Data Structures actively used by RidePool matching.

Contains only what the app uses:
- MatchQueue (FIFO Queue): bulk accept & rule re-checks
- MatchPriorityQueue (Min-Heap): ranks best driver by lowest detour %, closest time, highest savings
- RideLinkedList (Singly Linked List): ordered passenger stops per driver
- DriverBST (Binary Search Tree): fast departure time range search (±minutes)
- PlateHashTable (Hash Table with chaining): O(1) driver lookup by car number plate
"""


# ---------------------------------------------------------------------------
# FIFO Queue
# ---------------------------------------------------------------------------
class MatchQueue:
    """Simple Queue for processing ride requests in FIFO order."""

    def __init__(self):
        self._items = []

    def enqueue(self, item) -> None:
        self._items.append(item)

    def dequeue(self):
        if self.is_empty():
            return None
        return self._items.pop(0)

    def is_empty(self) -> bool:
        return len(self._items) == 0


# ---------------------------------------------------------------------------
# Min-Heap Priority Queue
# ---------------------------------------------------------------------------
class MatchPriorityQueue:
    """
    Min-Heap Priority Queue ranking candidate drivers by lowest priority tuple:
    (detour_pct, time_diff_min, -saved_km, driver_id).
    """

    def __init__(self):
        self._heap = []

    def _heapify_up(self, idx: int) -> None:
        while idx > 0:
            parent = (idx - 1) // 2
            if self._heap[idx][0] < self._heap[parent][0]:
                self._heap[idx], self._heap[parent] = self._heap[parent], self._heap[idx]
                idx = parent
            else:
                break

    def _heapify_down(self, idx: int) -> None:
        n = len(self._heap)
        while True:
            smallest = idx
            left = 2 * idx + 1
            right = 2 * idx + 2
            if left < n and self._heap[left][0] < self._heap[smallest][0]:
                smallest = left
            if right < n and self._heap[right][0] < self._heap[smallest][0]:
                smallest = right
            if smallest != idx:
                self._heap[idx], self._heap[smallest] = self._heap[smallest], self._heap[idx]
                idx = smallest
            else:
                break

    def insert(self, priority: tuple, payload: dict) -> None:
        self._heap.append((priority, payload))
        self._heapify_up(len(self._heap) - 1)

    def extract_min(self):
        if not self._heap:
            return None
        if len(self._heap) == 1:
            return self._heap.pop()
        root = self._heap[0]
        self._heap[0] = self._heap.pop()
        self._heapify_down(0)
        return root

    def size(self) -> int:
        return len(self._heap)


# ---------------------------------------------------------------------------
# Singly Linked List
# ---------------------------------------------------------------------------
class SLLNode:
    def __init__(self, data: dict):
        self.data = data
        self.next = None


class RideLinkedList:
    """Singly Linked List storing riders assigned to a driver."""

    def __init__(self):
        self.head = None

    def insert_end(self, data: dict) -> None:
        node = SLLNode(data)
        if self.head is None:
            self.head = node
            return
        curr = self.head
        while curr.next is not None:
            curr = curr.next
        curr.next = node

    def traverse(self) -> list:
        items = []
        curr = self.head
        while curr is not None:
            items.append(curr.data)
            curr = curr.next
        return items


# ---------------------------------------------------------------------------
# Binary Search Tree (BST keyed by departure time in minutes)
# ---------------------------------------------------------------------------
class BSTNode:
    def __init__(self, key: int, driver: dict):
        self.key = key
        self.drivers = [driver]
        self.left = None
        self.right = None


class DriverBST:
    """Binary Search Tree indexing drivers by departure time for fast range queries."""

    def __init__(self):
        self.root = None

    def insert(self, key: int, driver: dict) -> None:
        self.root = self._insert_rec(self.root, key, driver)

    def _insert_rec(self, node, key: int, driver: dict):
        if node is None:
            return BSTNode(key, driver)
        if key < node.key:
            node.left = self._insert_rec(node.left, key, driver)
        elif key > node.key:
            node.right = self._insert_rec(node.right, key, driver)
        else:
            node.drivers.append(driver)
        return node

    def range_search(self, low_key: int, high_key: int) -> list:
        """Return all drivers departing within [low_key, high_key] minutes."""
        results = []

        def _walk(node):
            if node is None:
                return
            if node.key > low_key:
                _walk(node.left)
            if low_key <= node.key <= high_key:
                results.extend(node.drivers)
            if node.key < high_key:
                _walk(node.right)

        _walk(self.root)
        return results


# ---------------------------------------------------------------------------
# Hash Table (Division Method + Chaining)
# ---------------------------------------------------------------------------
class PlateHashTable:
    """Hash Table for O(1) driver lookup by car number plate using chaining."""

    def __init__(self, capacity: int = 11):
        self.capacity = capacity
        self.buckets = [[] for _ in range(capacity)]

    def _normalize(self, key: str) -> str:
        return "".join(ch for ch in key.upper().strip() if ch.isalnum())

    def hash_division(self, key: str) -> int:
        norm = self._normalize(key)
        return sum(ord(ch) for ch in norm) % self.capacity

    def insert(self, plate: str, driver: dict) -> int:
        norm = self._normalize(plate)
        idx = self.hash_division(norm)
        bucket = self.buckets[idx]
        for i, (k, _v) in enumerate(bucket):
            if k == norm:
                bucket[i] = (norm, driver)
                return idx
        bucket.append((norm, driver))
        return idx

    def lookup(self, plate: str):
        norm = self._normalize(plate)
        idx = self.hash_division(norm)
        for k, val in self.buckets[idx]:
            if k == norm:
                return val, idx
        return None, idx

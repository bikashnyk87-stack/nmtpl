import io
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from app.services.memory_control import TimedInspector, file_chunks, run_heavy


class MemoryControlTests(unittest.TestCase):
    def test_cache_reuses_inspector_and_expires(self):
        now = [0]
        builds = []
        def factory(bind):
            builds.append(bind)
            return object()
        cache = TimedInspector(factory, ttl=5, clock=lambda: now[0])
        bind = object()
        first = cache.read(bind, lambda x: x)
        self.assertIs(first, cache.read(bind, lambda x: x))
        now[0] = 5
        self.assertIsNot(first, cache.read(bind, lambda x: x))
        cache.read(object(), lambda x: x)
        self.assertEqual(len(builds), 3)

    def test_stream_closed_on_completion_and_abort(self):
        stream = io.BytesIO(b"abcdef")
        self.assertEqual(list(file_chunks(stream, 2)), [b"ab", b"cd", b"ef"])
        self.assertTrue(stream.closed)
        stream = io.BytesIO(b"abcdef")
        chunks = file_chunks(stream, 2)
        self.assertEqual(next(chunks), b"ab")
        chunks.close()
        self.assertTrue(stream.closed)

    def test_heavy_work_serialized_and_errors_release_lock(self):
        entered = threading.Event()
        release = threading.Event()
        second = threading.Event()
        def first():
            entered.set()
            self.assertTrue(release.wait(2))
        def other():
            second.set()
            return 3
        with ThreadPoolExecutor(2) as pool:
            a = pool.submit(run_heavy, first)
            self.assertTrue(entered.wait(2))
            b = pool.submit(run_heavy, other)
            try:
                self.assertFalse(second.wait(0.05))
            finally:
                release.set()
            a.result(2)
            self.assertEqual(b.result(2), 3)
        def fail():
            raise ValueError("test")
        with self.assertRaises(ValueError):
            run_heavy(fail)
        self.assertEqual(run_heavy(other), 3)

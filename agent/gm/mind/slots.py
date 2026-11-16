"""Model workers (moved from V020P curator/app.py Session._run, unchanged in behaviour).

Each call runs in its own background thread and hands its result to the main thread through a queue; the main
thread applies it (World changes happen only there). A worker never kills the watcher: an exception becomes a
`mind_unavailable` result. One reasoning call in flight is enforced by the Desk (`in_flight`). The fixed fast and
reason worker threads of D1 §4 replace the thread per call in WP7.
"""
from __future__ import annotations

import queue
import threading


class Slots:
    def __init__(self, results: "queue.Queue | None" = None):
        self.results: "queue.Queue" = results if results is not None else queue.Queue()

    def run(self, kind: str, fn, *args):
        def job():
            try:
                res = fn(*args)
            except Exception as e:                      # never kill the watcher
                res = {"decided_by": "policy", "reason": f"mind_unavailable: {type(e).__name__}: {e}"[:200]} \
                    if kind == "deliberate" else {"error": f"{type(e).__name__}: {e}"[:200]}
            self.results.put((kind, args, res))
        threading.Thread(target=job, daemon=True, name=f"mind-{kind}").start()

    def run_inline(self, kind: str, fn, *args):
        """Tests: run the call synchronously."""
        self.results.put((kind, args, fn(*args)))

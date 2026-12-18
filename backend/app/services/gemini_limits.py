import hashlib
import sqlite3
import time
from collections import defaultdict, deque
from contextlib import closing


class GeminiLimitError(Exception):
    pass


class GeminiLimiter:
    interval = 5.2
    tokens_per_minute = 225_000

    def __init__(self, clock=time.monotonic, sleep=time.sleep):
        self.clock = clock
        self.sleep = sleep
        self.history = defaultdict(deque)

    def take(self, model: str, tokens: int, deadline: float) -> None:
        if tokens > self.tokens_per_minute:
            raise GeminiLimitError("Request exceeds the Gemini token budget")
        window = self.history[model.removeprefix("models/")]
        while True:
            now = self.clock()
            while window and now >= window[0][0] + 60:
                window.popleft()
            delay = 0.0
            if window:
                delay = max(delay, window[-1][0] + self.interval - now)
                if sum(cost for _, cost in window) + tokens > self.tokens_per_minute:
                    delay = max(delay, window[0][0] + 60 - now)
            if now + delay >= deadline:
                raise GeminiLimitError("Gemini quota wait exceeds the request deadline")
            if delay <= 0.000001:
                window.append((now, tokens))
                return
            self.sleep(delay)


def request_key(prompt: str, images, max_output_tokens: int | None) -> str:
    digest = hashlib.sha256(f"{max_output_tokens}:{len(prompt)}:{prompt}".encode())
    for image in images or ():
        digest.update(hashlib.sha256(image).digest())
    return digest.hexdigest()


class GeminiLedger:
    def __init__(self, path: str, maximum: int):
        self.path = path
        self.maximum = maximum

    def _connect(self):
        db = sqlite3.connect(self.path, isolation_level=None)
        db.execute("""CREATE TABLE IF NOT EXISTS gemini_requests (
            id INTEGER PRIMARY KEY, model TEXT, input_key TEXT, status TEXT, response TEXT
        )""")
        db.execute("""CREATE INDEX IF NOT EXISTS gemini_replay
                      ON gemini_requests(input_key, model, status)""")
        return db

    def replay(self, key: str, models: list[str]):
        with closing(self._connect()) as db:
            rows = db.execute(
                """SELECT model, response FROM gemini_requests
                   WHERE input_key=? AND status='ok' ORDER BY id""", (key,),
            ).fetchall()
        if rows:
            order = {name: index for index, name in enumerate(models)}
            return min(rows, key=lambda row: order.get(row[0], len(order)))
        return None

    def start(self, model: str, key: str) -> int:
        with closing(self._connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            if self.maximum and db.execute("SELECT COUNT(*) FROM gemini_requests").fetchone()[0] >= self.maximum:
                raise GeminiLimitError("Gemini request ceiling reached")
            row = db.execute(
                "INSERT INTO gemini_requests(model, input_key, status) VALUES (?, ?, 'started')",
                (model, key),
            )
            db.commit()
            return row.lastrowid

    def finish(self, attempt: int, status: str, answer: str) -> None:
        with closing(self._connect()) as db:
            db.execute("UPDATE gemini_requests SET status=?, response=? WHERE id=?", (status, answer, attempt))

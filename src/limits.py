"""Simple limits for a public demo, so nobody can run up a large bill."""
import threading
from datetime import date


class DailyLimit:
    """Counts questions per day for the whole app (all users). 0 means no limit.

    The count lives in memory, so it starts again when the app restarts. With one
    replica in Azure Container Apps that is good enough for a demo, and the model's
    own tokens-per-minute limit is a second, hard ceiling.
    """

    def __init__(self, limit: int):
        self.limit = limit
        self.day: date | None = None
        self.count = 0
        self._lock = threading.Lock()

    def allow(self, today: date | None = None) -> bool:
        today = today or date.today()
        with self._lock:
            if self.day != today:
                self.day, self.count = today, 0
            if self.limit and self.count >= self.limit:
                return False
            self.count += 1
            return True

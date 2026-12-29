"""Bounded structural publication; does not buffer assets or cancel imports."""
from time import monotonic
from PySide6.QtCore import QObject, QTimer, Signal


class AssetPublication(QObject):
    failed = Signal(str)
    interval = .4
    readable_window = .18
    max_delay = 1.5

    def __init__(self, parent, publish, ready, has_rows):
        super().__init__(parent)
        self.publish, self.ready, self.has_rows = publish, ready, has_rows
        self.pending = False
        self.closed = False
        self.since = 0.
        self.last = monotonic()
        self.ready_since = self.last
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.attempt)

    def accepts_more(self, staged_rows, limit=2000, known_rows=None):
        """Backpressure for a fast cache producer, not a scan batch-size change.

        Only unpublished materialization is limited. Existing published identities
        and the publication/readable-window deadlines remain authoritative.
        """
        if self.closed:return False
        # 1k/5k measurements showed no benefit from throttling small snapshots.
        if known_rows is not None and known_rows<=5000:return True
        return self.ready() and staged_rows < limit

    def request(self):
        if self.closed:
            return
        if not self.pending:
            self.pending = True
            self.since = monotonic()
        # The leading real batch must not queue behind the other incoming batches.
        if not self.has_rows():
            self.flush()
            return
        # Subsequent results use fixed deadlines, never trailing debounce.
        if not self.timer.isActive():
            self.timer.start(0 if not self.has_rows() else 40)

    def activity(self, busy):
        if not busy:
            self.ready_since = monotonic()

    def synced(self):
        self.pending = False
        self.timer.stop()
        self.last = monotonic()

    def attempt(self):
        if self.closed or not self.pending:
            return
        now = monotonic()
        due = not self.has_rows() or now - self.since >= self.max_delay
        if not due:
            due = (self.ready() and now - self.last >= self.interval
                   and now - self.ready_since >= self.readable_window)
        if due:
            self.flush()
        else:
            self.timer.start(40)

    def flush(self):
        if self.closed or not self.pending:
            return
        # Publication does not own the scan or the persistence queue.
        try:
            self.publish()
        except Exception as exc:
            self.pending = True
            self.timer.stop()
            self.failed.emit('素材显示发布失败，尚有未发布条目：'+str(exc))
        else:
            self.synced()

    def close(self):
        self.flush()
        self.closed = True
        self.timer.stop()

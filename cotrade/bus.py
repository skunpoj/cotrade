"""Coordination bus — a durable append-only log plus a socket-push wake.

This is the trading project's version of the two-bus lesson fastco.work learned
running many agents together: a *durable* channel (nothing is missed, unread is
tracked, history survives a restart) AND a *push* channel (a live peer wakes now
instead of on its next poll). One without the other is a half-measure — a durable
log alone means an idle agent reacts late; a socket alone loses anything sent
while a peer was down.

No external dependencies. The log is JSONL on disk; the wake is a Unix datagram
socket. Both are optional to *read* (an agent can catch up from the log alone),
so a subscriber that missed a push still sees the message on its next drain.

Concurrency: multiple processes may publish to the same log at once. Two
disciplines keep a reader from ever seeing a torn record:
  * writers append each record with a single os.write() to an O_APPEND fd, which
    the kernel serializes — records never interleave;
  * the reader tracks a BYTE offset and consumes only complete, newline-terminated
    lines, leaving a half-written trailing line for the next drain.
A line-number cursor plus buffered writes (the naive version) reads a partial
line the instant two processes overlap — which is exactly the bug this avoids.
"""
import json
import os
import socket
import threading
import time


class Bus:
    def __init__(self, root, name):
        self.root = root
        self.name = name
        os.makedirs(root, exist_ok=True)
        self.log_path = os.path.join(root, "bus.jsonl")
        self._cursor_path = os.path.join(root, "cursor-%s.txt" % name)
        self._sock_dir = os.path.join(root, "socks")
        os.makedirs(self._sock_dir, exist_ok=True)
        self._sock_path = os.path.join(self._sock_dir, "%s.sock" % name)
        self._lock = threading.Lock()
        self._rx = None  # bound datagram socket, lazily created on subscribe

    # ---- publish -------------------------------------------------------
    def publish(self, topic, payload):
        """Append a message to the durable log and wake any live subscriber.

        The record is written with one os.write() to an O_APPEND fd so it can
        never interleave with another process's record."""
        msg = {"t": self._stamp(), "from": self.name, "topic": topic, "payload": payload}
        line = (json.dumps(msg, separators=(",", ":")) + "\n").encode("utf-8")
        with self._lock:
            fd = os.open(self.log_path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o644)
            try:
                os.write(fd, line)
            finally:
                os.close(fd)
        self._wake_all()
        return msg

    def _wake_all(self):
        """Send a 1-byte nudge to every subscriber socket that exists."""
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            for fn in os.listdir(self._sock_dir):
                if not fn.endswith(".sock"):
                    continue
                try:
                    s.sendto(b"1", os.path.join(self._sock_dir, fn))
                except OSError:
                    pass  # a dead subscriber socket — harmless; the log still has it
            s.close()
        except OSError:
            pass

    # ---- subscribe -----------------------------------------------------
    def subscribe(self):
        """Bind this agent's wake socket. Call once before wait()/drain()."""
        try:
            os.unlink(self._sock_path)
        except OSError:
            pass
        self._rx = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        self._rx.bind(self._sock_path)

    def wait(self, timeout):
        """Block up to `timeout` s for a push. Returns True if woken, False on
        timeout. A subscriber loops wait()->drain() so it reacts immediately to
        a push yet still catches up on anything it missed while it was busy."""
        if self._rx is None:
            self.subscribe()
        self._rx.settimeout(timeout)
        try:
            self._rx.recv(64)
            # coalesce a burst of nudges into one drain
            self._rx.settimeout(0)
            try:
                while True:
                    self._rx.recv(64)
            except OSError:
                pass
            return True
        except socket.timeout:
            return False

    def drain(self, topics=None):
        """Return every complete log record after this agent's saved BYTE cursor,
        advancing it past only the bytes actually consumed. Durable: a message
        sent while this agent was down is delivered here on the next call, never
        lost. A half-written trailing line is left for the next drain, so a
        concurrent writer is never read mid-record. `topics` optionally filters."""
        start = self._read_cursor()
        out = []
        try:
            with open(self.log_path, "rb") as f:
                f.seek(start)
                data = f.read()
        except FileNotFoundError:
            return out
        # Consume only up to the last newline; anything after is a partial record.
        nl = data.rfind(b"\n")
        if nl < 0:
            return out  # nothing complete yet
        complete = data[:nl + 1]
        for raw in complete.split(b"\n"):
            if not raw.strip():
                continue
            try:
                m = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue  # skip a stray corrupt record rather than stall the bus
            if topics is None or m.get("topic") in topics:
                out.append(m)
        self._write_cursor(start + len(complete))
        return out

    # ---- cursor + time -------------------------------------------------
    def _read_cursor(self):
        try:
            return int(open(self._cursor_path).read().strip() or "0")
        except (OSError, ValueError):
            return 0

    def _write_cursor(self, n):
        tmp = self._cursor_path + ".tmp"
        with open(tmp, "w") as f:
            f.write(str(n))
        os.replace(tmp, self._cursor_path)

    def _stamp(self):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

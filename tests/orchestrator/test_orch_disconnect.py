"""AC-31: a student who disconnects at the first delta (specs/orchestrator.md).

A real local server, because the in-process test client can't disconnect. Nothing depends on
speed: the written reply keeps producing text until it is closed, and would take far longer to
end by itself than the test waits. The test holds a reference to the event iterator, so only an
explicit close (not garbage collection) can close it.
"""
import contextlib
import json
import socket
import threading

from advisor.api import create_app
from advisor.orchestrator import Orchestrator

from orch_helpers import FakeStream, patch_anthropic
from test_orch_api import answer, catalog, fake_claude, serve  # noqa: F401

PIECES = 3000      # at PAUSE each, at least 60 s before the reply ends by itself
PAUSE = 0.02
WAIT = 15          # how long the close may take


class LongReply(FakeStream):
    """A written reply that goes on until it is closed (or `stop` is set, for cleanup)."""

    def __init__(self):
        super().__init__()
        self.stop, self.closed = threading.Event(), threading.Event()
        self.pieces = self._pieces()

    def _pieces(self):
        yield "CSE 311 [1]."
        for _ in range(PIECES):
            if self.stop.wait(PAUSE):
                return
            yield " x"

    def _message(self):  # only reached after `stop`
        self.pieces = []
        return super()._message()

    def __exit__(self, *a):
        self.closed.set()
        return super().__exit__(*a)


def leave_at_first_delta(port):
    body = json.dumps({"question": "hi"}).encode()
    with contextlib.closing(socket.create_connection(("127.0.0.1", port), timeout=WAIT)) as s:
        s.sendall(b"POST /ask/stream HTTP/1.1\r\nHost: x\r\nContent-Type: application/json\r\n"
                  + b"Content-Length: %d\r\n\r\n" % len(body) + body)
        buf = b""
        while b'"delta"' not in buf:
            chunk = s.recv(4096)
            assert chunk, f"the reply ended before any delta: {buf!r}"
            buf += chunk
        s.shutdown(socket.SHUT_RDWR)


def test_ac31_disconnect_at_the_first_delta_closes_the_writing_stream(catalog, monkeypatch):
    reply = LongReply()
    claude = fake_claude()
    claude.write = reply
    patch_anthropic(monkeypatch, claude)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "dummy-not-real")
    iterators, real_stream = [], Orchestrator.stream

    def keeping(self, *args, **kw):
        iterators.append(real_stream(self, *args, **kw))
        return iterators[-1]

    monkeypatch.setattr(Orchestrator, "stream", keeping)
    with serve(create_app(catalog)) as conn:
        try:
            leave_at_first_delta(conn.port)
            assert reply.closed.wait(WAIT), "the writing stream was left open"
            assert not reply.stop.is_set() and reply.pulled < PIECES
            pulled = reply.pulled
            threading.Event().wait(0.3)
            assert reply.pulled == pulled, "the reply was still being read after the close"
            assert claude.kinds() == ["route", "gather", "gather", "write"]
            assert len(iterators) == 1
        finally:
            reply.stop.set()  # lets the server stop even when the assertions fail


def test_ac31_disconnect_closes_the_streamers_iterator(catalog):
    stop, closed, held = threading.Event(), threading.Event(), []

    def events():
        try:
            for _ in range(PIECES):
                yield {"type": "delta", "text": "x"}
                if stop.wait(PAUSE):
                    return
            yield {"type": "done", "answer": answer()}
        finally:
            closed.set()

    def streamer(q):
        held.append(events())
        return held[-1]

    with serve(create_app(catalog, streamer=streamer)) as conn:
        try:
            leave_at_first_delta(conn.port)
            assert closed.wait(WAIT), "the event iterator was left open"
            assert not stop.is_set()
        finally:
            stop.set()

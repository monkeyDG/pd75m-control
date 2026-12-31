"""Test: does Apex send its official LiveAPI events in the matches you play? The game connects to this small local
WebSocket server. Only the KINDS of messages are counted, per minute. Names, positions and everything else in them are
dropped unread, and nothing is ever sent to the game (apart from the answers WebSocket itself requires)."""
import base64
import hashlib
import json
import re
import socket
import struct
import threading
import time
from pathlib import Path

PORT = 7775
LAUNCH = (f'+cl_liveapi_enabled 1 +cl_liveapi_ws_servers "ws://127.0.0.1:{PORT}" '
          "+cl_liveapi_use_protobuf 0 +cl_liveapi_allow_requests 0")
LOG = Path(__file__).resolve().parent.parent / "config" / "liveapi-test.json"
LIMIT = 1 << 20
USEFUL = {"playerdamaged", "playerultimatecharged", "playerabilityused", "playerdowned", "playerrevive"}


def kind_of(data):
    """The message type, from JSON or protobuf. '?' if there is none."""
    m = re.search(rb'"category"\s*:\s*"(\w{1,40})"', data) or re.search(rb"rtech\.liveapi\.(\w{1,40})", data)
    return m[1].decode() if m else "?"


class Listener:
    def __init__(self, on_change=lambda: None, port=PORT, log=LOG, clock=lambda: time.strftime("%Y-%m-%d %H:%M")):
        self._on_change, self._port, self._log, self._clock = on_change, port, log, clock
        self.connected, self.error, self.minutes = False, "", {}
        self._stop = self._thread = self._sock = None

    @property
    def total(self):
        out = {}
        for kinds in list(self.minutes.values()):
            for k, n in list(kinds.items()):
                out[k] = out.get(k, 0) + n
        return out

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self.error, self.minutes = "", {}
        try:
            self.minutes = json.loads(self._log.read_text("utf-8"))["minutes"]
        except (OSError, ValueError, KeyError, TypeError):
            pass
        try:
            self._sock = socket.create_server(("127.0.0.1", self._port))    # this PC only
            self._port = self._sock.getsockname()[1]
        except OSError as e:
            self.error = f"port {self._port} is in use ({e.strerror})"
            return self._on_change()
        self._sock.settimeout(0.3)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._serve, args=(self._sock, self._stop), name="pd75m-live", daemon=True)
        self._thread.start()

    def stop(self):
        if self._thread:
            self._stop.set()
            self._thread.join(2)
            self._thread = None

    def _serve(self, sock, stop):
        with sock:
            while not stop.is_set():
                try:
                    c, _ = sock.accept()
                except OSError:         # nobody yet
                    continue
                with c:
                    try:
                        c.settimeout(0.5)
                        self._talk(c, stop)
                    except (OSError, ValueError, struct.error):
                        pass
                    if self.connected:
                        self.connected = False
                        self._save()

    def _count(self, kind):
        m = self.minutes.setdefault(self._clock(), {})
        new = kind not in m
        m[kind] = m.get(kind, 0) + 1
        if new:
            self._save()

    def _save(self):
        try:
            self._log.parent.mkdir(parents=True, exist_ok=True)
            self._log.write_text(json.dumps({"minutes": dict(list(self.minutes.items())[-600:])}, indent=1), "utf-8")
        except OSError:
            pass
        self._on_change()

    def _talk(self, c, stop):
        buf, idle = b"", time.monotonic()

        def need(n):
            nonlocal buf
            while len(buf) < n:
                if stop.is_set():
                    raise ValueError("stopped")
                try:
                    more = c.recv(65536)
                except TimeoutError:
                    if not self.connected and time.monotonic() - idle > 5:
                        raise ValueError("no greeting") from None
                    continue
                if not more:
                    raise ValueError("closed")
                buf += more
            out, buf = buf[:n], buf[n:]
            return out
        while b"\r\n\r\n" not in buf:
            if len(buf) > 8192:
                raise ValueError("not a WebSocket")
            buf = need(len(buf) + 1) + buf
        head, buf = buf.split(b"\r\n\r\n", 1)
        fields = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in head.decode("latin-1").split("\r\n")[1:])}
        if "sec-websocket-key" not in fields or fields.get("origin", "").startswith("http"):       # a web page may not
            raise ValueError("refused")
        key = hashlib.sha1((fields["sec-websocket-key"] + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()
        c.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                  + base64.b64encode(key) + b"\r\n\r\n")
        self.connected = True
        self._on_change()
        message = b""
        while True:
            a, b = need(2)
            n = b & 127
            n = struct.unpack(">H", need(2))[0] if n == 126 else struct.unpack(">Q", need(8))[0] if n == 127 else n
            if n + len(message) > LIMIT or not b & 128:
                raise ValueError("bad frame")
            mask = need(4)
            data = bytes(x ^ mask[i & 3] for i, x in enumerate(need(n)))
            op = a & 15
            if op == 8:
                return
            if op == 9:
                c.sendall(bytes([0x8A, len(data)]) + data)
            elif op in (0, 1, 2):
                message += data
                if a & 128:
                    self._count(kind_of(message))
                    message = b""

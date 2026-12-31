"""A simulated keyboard. It enforces the protocol like firmware would and records any command it
receives out of place, so tests can prove that data is never mistaken for a command."""
from pd75m import config
from pd75m.device import Journal, Keyboard
from pd75m.layout import DELETE, INSERT

EXPECT = {0x11: 9, 0x27: 9, 0x13: 1, 0x20: 8, 0x15: 0, 0x17: 1, 0x28: 1}


def swapped():
    """Settings with Insert and Delete exchanged: something to store."""
    c = config.defaults()
    c["actions"]["base"] = {str(a): {"type": "key", "hid": b, "mods": 0} for a, b in ((INSERT, DELETE), (DELETE, INSERT))}
    return c


class MemoryJournal(Journal):
    def __init__(self):
        self.text, self.saves = None, []

    def is_set(self):
        return self.text is not None

    def set(self, text):
        self.text = text

    def clear(self):
        self.text = None


class FakeBoard:
    """`names`: what a reply names. "command": the last command it carried out. "input": whatever it received last.
    The real firmware is one of the two; the app must be safe with both."""

    def __init__(self, fail_at=None, mode="nack", names="command", break_save=False):
        self.names, self.name, self.journal = names, bytes(2), MemoryJournal()
        self.ran = []               # commands really carried out
        self.log, self.stored, self.live, self.lcd = [], {}, [], b""
        self.want, self.op, self.buf, self.blocks = 0, None, b"", 0
        self.break_save, self.broke_at = break_save, None     # unplugged in the middle of storing the key map
        self.fail_at, self.mode, self.n, self.reply = fail_at, mode, 0, bytes(64)
        self.violations, self.queue = [], []
        self.busy = 0               # refuse this many commands with FF, as seen right after a save

    def _hit(self):
        self.n += 1
        if self.break_save and self.op == 0x11 and self.want == 5:
            self.broke_at = self.n
            raise OSError("unplugged")
        if self.fail_at is not None and self.n == self.fail_at:
            if self.mode == "raise":
                raise OSError("unplugged")
            return True
        return False

    # wired commands
    def set_feature(self, d):
        bad = self._hit()
        if bad and self.mode == "short":
            return False
        self.log.append(("feature", d))
        if self.names == "input" or not self.want:
            self.name = d[:2]
        self.reply = self.name + bytes([0, 0 if bad else 1]) + bytes(60)
        if self.want:
            self.buf += d
            self.want -= 1
            return True
        if d[0] != 4:
            self.violations.append(d)
            return True
        op = d[1]
        self.ran.append(op)
        if self.busy:
            self.busy -= 1
            self.reply = self.name + b"\0\xff" + bytes(60)
            return True
        if self.blocks:
            self.violations.append(d)
        if op in EXPECT:
            self.op, self.want, self.buf = op, d[8], b""
        elif op == 0x72:
            self.op, self.blocks, self.lcd = op, d[8] | d[9] << 8, b""
        elif op == 0x02:
            if self.op == 0x20:
                self.live.append(self.buf)
            elif self.op:
                self.stored[self.op] = self.lcd if self.op == 0x72 else self.buf
            self.op = None
        elif op not in (0x18, 0xF0, 0x19):
            self.violations.append(d)
        return True

    def get_feature(self):
        return self.reply

    # screen blocks and wireless packets
    def write(self, d):
        bad = self._hit()
        if bad and self.mode == "short":
            return False
        self.log.append(("write", d))
        if len(d) == 4096:
            if not self.blocks:
                self.violations.append(d[:8])
            else:
                self.blocks -= 1
                self.lcd += d
        else:
            if not bad:
                self.queue.append(d)
        return True

    def read(self, size, timeout):
        assert timeout > 0, "hidapi would block forever"
        return self.queue.pop(0) if self.queue else b""

    def close(self):
        pass


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, s):
        self.t += s

    def __call__(self):
        return self.t


def keyboard(board, link="wired", interlock=lambda: False, aligned=True):
    c = Clock()
    ports = {"feature": board, "block": board} if link == "wired" else {"wireless": board}
    k = Keyboard(link, ports, sleep=c.sleep, clock=c, interlock=interlock, journal=board.journal)
    k.aligned = k.aligned or aligned    # most tests start after the first live frame
    return k

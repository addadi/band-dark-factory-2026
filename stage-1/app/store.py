"""Durability (§2), idempotency records (§10) and state transfer (§11).

DATA_DIR/snapshot.json  {"epoch", "state", "idem"}           written by reset/import only (tmp + fsync + rename)
DATA_DIR/journal.jsonl  {"epoch"} then {"delta", "idem"} per stored response, fsynced before the response is sent.
A journal whose epoch differs from the snapshot's is ignored (crash between the two renames of a reset/import).
"""
import hashlib
import json
import os
import uuid

from . import core

FORMAT = "dispatch-export"
VERSION = 1
_SALT = b"dispatch-stage-1-export:"


def canonical(value) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _fsync_dir(path):
    try:
        fd = os.open(path, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def _write_atomic(path, data: bytes):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    _fsync_dir(os.path.dirname(path) or ".")


class Store:
    """Holds the State, the idempotency records and the journal file."""

    def __init__(self, data_dir: str):
        self.dir = data_dir
        os.makedirs(data_dir, exist_ok=True)
        self.snap_path = os.path.join(data_dir, "snapshot.json")
        self.journal_path = os.path.join(data_dir, "journal.jsonl")
        self.journal = None
        self.load()

    # ---- idempotency -------------------------------------------------------------------
    @staticmethod
    def idem_key(role, cid, key):
        return (role, cid, key)

    def idem_get(self, role, cid, key):
        return self.idem.get((role, cid, key))

    @staticmethod
    def _idem_list(idem: dict) -> list:
        return [[k[0], k[1], k[2], v[0], v[1], v[2], v[3]] for k, v in idem.items()]

    @staticmethod
    def _idem_from_list(items) -> dict:
        out = {}
        for it in items:
            role, cid, key, path, body, status, resp = it
            out[(role, cid, key)] = (path, body, status, resp)
        return out

    # ---- start ---------------------------------------------------------------------------
    def load(self):
        if self.journal is not None:
            self.journal.close()
            self.journal = None
        epoch = None
        if os.path.exists(self.snap_path):
            with open(self.snap_path, "rb") as f:
                snap = json.loads(f.read())
            epoch = snap["epoch"]
            self.st = core.State.from_doc(snap["state"])
            self.idem = self._idem_from_list(snap["idem"])
        else:
            self.st = core.State()
            self.idem = {}
        self.st.take_changes()
        good_end = 0
        if os.path.exists(self.journal_path) and epoch is not None:
            with open(self.journal_path, "rb") as f:
                data = f.read()
            pos = 0
            first = True
            while pos < len(data):
                nl = data.find(b"\n", pos)
                if nl < 0:
                    break  # torn last line: never acknowledged, dropped
                try:
                    rec = json.loads(data[pos:nl])
                except ValueError:
                    break
                if first:
                    if rec.get("epoch") != epoch:
                        break
                    first = False
                else:
                    self.st.apply_changes(rec["delta"])
                    it = rec["idem"]
                    if it is not None:
                        self.idem[(it[0], it[1], it[2])] = (it[3], it[4], it[5], it[6])
                pos = nl + 1
                good_end = pos
        if epoch is None:
            epoch = "none"
            if not os.path.exists(self.snap_path):
                self._write_snapshot(epoch)
        if good_end == 0:
            self._new_journal(epoch)
        else:
            with open(self.journal_path, "r+b") as f:
                f.truncate(good_end)
                f.flush()
                os.fsync(f.fileno())
            self.journal = open(self.journal_path, "ab")
        self.st.take_changes()

    def _write_snapshot(self, epoch):
        doc = {"epoch": epoch, "state": self.st.to_doc(), "idem": self._idem_list(self.idem)}
        _write_atomic(self.snap_path, json.dumps(doc, separators=(",", ":")).encode())

    def _new_journal(self, epoch):
        if self.journal is not None:
            self.journal.close()
        _write_atomic(self.journal_path, (json.dumps({"epoch": epoch}) + "\n").encode())
        self.journal = open(self.journal_path, "ab")

    def _replace(self, st, idem):
        """Swap in a whole new state (reset/import): snapshot first, then a fresh journal."""
        st.take_changes()
        self.st = st
        self.idem = idem
        epoch = uuid.uuid4().hex
        self._write_snapshot(epoch)
        self._new_journal(epoch)

    # ---- operations ------------------------------------------------------------------
    def reset(self, body):
        st = core.reset(body)  # may raise core.Refusal(422)
        self._replace(st, {})

    def record(self, idem_entry):
        """Journal the state delta of this request (+ its idempotency record), fsynced. Call before responding."""
        delta = self.st.take_changes()
        if idem_entry is not None:
            role, cid, key, path, body, status, resp = idem_entry
            self.idem[(role, cid, key)] = (path, body, status, resp)
        line = json.dumps({"delta": delta, "idem": idem_entry}, separators=(",", ":")).encode() + b"\n"
        self.journal.write(line)
        self.journal.flush()
        os.fsync(self.journal.fileno())

    def export(self) -> dict:
        state = self.st.to_doc()
        idem = self._idem_list(self.idem)
        return {"format": FORMAT, "version": VERSION, "state": state, "idem": idem,
                "checksum": _checksum(state, idem)}

    def import_doc(self, doc):
        """Raise ValueError on anything not produced by export(); nothing changes then."""
        if type(doc) is not dict or set(doc) != {"format", "version", "state", "idem", "checksum"}:
            raise ValueError("not an export document")
        if doc["format"] != FORMAT or doc["version"] != VERSION or type(doc["version"]) is not int:
            raise ValueError("unknown format or version")
        if type(doc["checksum"]) is not str or doc["checksum"] != _checksum(doc["state"], doc["idem"]):
            raise ValueError("checksum mismatch")
        if type(doc["idem"]) is not list:
            raise ValueError("idem must be a list")
        idem = {}
        for it in doc["idem"]:
            if (type(it) is not list or len(it) != 7 or not all(type(x) is str for x in it[:5])
                    or type(it[5]) is not int):
                raise ValueError("bad idempotency record")
            idem[(it[0], it[1], it[2])] = (it[3], it[4], it[5], it[6])
        try:
            st = core.State.from_doc(doc["state"])
        except Exception as e:  # any shape problem in the state document
            raise ValueError(f"bad state: {e}")
        self._replace(st, idem)


def _checksum(state, idem) -> str:
    return hashlib.sha256(_SALT + canonical({"state": state, "idem": idem}).encode()).hexdigest()

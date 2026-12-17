"""The transcript parser and reconciler must not write anything to disk, create temp
files, or emit log records while handling the raw PDF bytes."""
import logging
import os
import sys

from app.transcript.parser import parse_transcript
from app.transcript.reconcile import reconcile
from app.transcript.synthetic import build_bad_pdf, build_good_pdf

_STATE = {"active": False, "events": []}


def _hook(event, args):
    if not _STATE["active"]:
        return
    try:
        if event == "open":
            path, mode, flags = args
            if isinstance(flags, int) and (flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC)):
                _STATE["events"].append(("open", str(path), mode, flags))
            elif isinstance(mode, str) and any(ch in mode for ch in "wax+"):
                _STATE["events"].append(("open", str(path), mode, None))
        elif event in ("os.mkdir", "os.remove", "os.rename", "tempfile.mkstemp", "os.link", "os.symlink"):
            _STATE["events"].append((event, str(args)[:160]))
    except Exception:
        pass


sys.addaudithook(_hook)


def test_parse_and_reconcile_write_nothing_and_log_nothing():
    log_calls = []
    old_make = logging.Logger.makeRecord

    def patched(self, *a, **k):
        if _STATE["active"]:
            log_calls.append(a[2] if len(a) > 2 else "log")
        return old_make(self, *a, **k)

    _STATE["events"].clear()
    logging.Logger.makeRecord = patched
    _STATE["active"] = True
    try:
        for pdf in (build_good_pdf(), build_bad_pdf()):
            parsed = parse_transcript(pdf)      # bytes in, rows out
            reconcile(parsed)
    finally:
        _STATE["active"] = False
        logging.Logger.makeRecord = old_make

    assert _STATE["events"] == [], f"unexpected write/audit events: {_STATE['events']}"
    assert log_calls == [], f"unexpected log calls: {log_calls}"

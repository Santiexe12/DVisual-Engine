"""Comprobación de instalación sin cámaras: graba dos fuentes sintéticas, sincroniza y valida."""
import json
import sys
import tempfile

from mocap_core.api import MocapCore


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        core = MocapCore(tmp)
        session = core.create_session({"capture": {"width": 320, "height": 240, "max_duration_s": 1.0,
                                                   "min_free_disk_mb": 50},
                                       "cameras": ["synthetic:name=a", "synthetic:name=b,offset_ms=5"]})
        sid = session["session_id"]
        capture = core.wait_job(core.start_recording(sid), 60)
        sync = core.wait_job(core.start_job(sid, "sync"), 60)
        check = core.validate_session(sid)
    ok = capture["state"] in ("succeeded", "partial") and sync["state"] == "succeeded" and check["valid"]
    print(json.dumps({"ok": ok, "capture": capture["state"], "sync": sync["state"],
                      "pairs": sync["result"].get("pairs"), "problems": check["problems"]}, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

"""Dos formas de usar el núcleo desde una futura interfaz (no es una interfaz).

python examples/ui_client.py api        a.avi b.avi    # API en proceso
python examples/ui_client.py subprocess a.avi b.avi    # CLI con eventos JSONL
"""
import json
import subprocess
import sys


def with_api(videos):
    from mocap_core.api import MocapCore
    core = MocapCore("sessions")
    core.subscribe_events(lambda e: print(e["stage"], e["state"], e["message_code"], e["message"]))
    session = core.import_videos(videos)
    job = core.run_pipeline(session["session_id"], {"format": "canonical"})  # core.cancel_job(job) para cancelar
    print(json.dumps(core.wait_job(job)["result"]["stages"], indent=2, ensure_ascii=False))


def with_subprocess(videos):
    command = [sys.executable, "-m", "mocap_core.cli", "pipeline", "--events", "jsonl", "--format", "canonical"]
    for video in videos:
        command += ["--video", video]  # argv en lista: nunca una cadena para el shell
    with subprocess.Popen(command, stdout=subprocess.PIPE, text=True, encoding="utf-8") as process:
        for line in process.stdout:
            event = json.loads(line)
            if "event" in event:
                print(event["event"], event["message_code"], event["message"])
            else:
                print("error", event["error"])
    print("código de salida", process.returncode)


if __name__ == "__main__":
    {"api": with_api, "subprocess": with_subprocess}[sys.argv[1]](sys.argv[2:])

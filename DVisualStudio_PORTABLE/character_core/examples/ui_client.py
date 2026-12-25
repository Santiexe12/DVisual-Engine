"""Cómo consume el núcleo una interfaz: solo por la CLI pública. Uso: python ui_client.py [carpeta]"""
import json
import subprocess
import sys


def core(*args):
    done = subprocess.run([sys.executable, "-m", "character_core", *args], capture_output=True, text=True,
                          encoding="utf-8")
    if done.returncode:
        raise SystemExit(f"código {done.returncode}: {done.stdout.strip()}")
    return json.loads(done.stdout)


def watch(*args):
    process = subprocess.Popen([sys.executable, "-m", "character_core", *args, "--events"],
                               stdout=subprocess.PIPE, text=True, encoding="utf-8")
    last = {}
    for line in process.stdout:
        last = json.loads(line)
        print(last.get("progress"), last.get("message", last.get("error")))
    if process.wait():
        raise SystemExit(f"código {process.returncode}")
    return last


if __name__ == "__main__":
    folder = sys.argv[1] if len(sys.argv) > 1 else "demo_character"
    core("create", folder, "--preset", "athletic")
    watch("generate", folder)
    revision = core("open", folder)["revision"]
    watch("set", folder, "height=0.7", "nose_width=-0.4", "--expected-revision", str(revision))
    watch("height", folder, "1.75")
    watch("attach", folder, core("assets", "--slot", "eyes")["items"][0]["id"])
    parts = {p["role"]: p["part_id"] for p in core("parts", folder)["parts"]}
    print(sorted(parts))
    watch("material", folder, parts["eyes"], "original", "color=#80a0ff")
    watch("expression", folder, "smile")
    watch("pose", folder, "arm_flex")
    print(watch("preview", folder)["artifacts"])
    print(watch("export", folder, "--format", "glb", "--profile", "mobile_light")["artifacts"])
    print(core("measure", folder)["measurements"])

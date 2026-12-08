import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
PAUSED_WRITER = """
from pathlib import Path
import sys
import time
from escala_equipes import cli, storage

original = storage.save_schedule
ready, release = map(Path, sys.argv[1:3])

def pause_before_commit(planner, path):
    ready.touch()
    deadline = time.monotonic() + 12
    while not release.exists():
        if time.monotonic() >= deadline:
            raise RuntimeError("Teste não liberou a primeira gravação")
        time.sleep(0.02)
    return original(planner, path)

# Wrap both the legacy CLI save and the storage save used by coordinated writers.
cli.save_schedule = pause_before_commit
storage.save_schedule = pause_before_commit
raise SystemExit(cli.run(sys.argv[3:]))
"""


def test_two_cli_writers_preserve_both_members(tmp_path):
    path = tmp_path / "escala.json"
    ready = tmp_path / "primeiro-pronto"
    release = tmp_path / "liberar-primeiro"
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONUTF8": "1"}
    first = subprocess.Popen(
        [sys.executable, "-c", PAUSED_WRITER, str(ready), str(release),
         "--file", str(path), "add-member", "Pessoa Alfa"],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    second = None
    try:
        deadline = time.monotonic() + 6
        while not ready.exists():
            assert first.poll() is None, first.communicate()
            assert time.monotonic() < deadline, "Gravação de teste não chegou à barreira"
            time.sleep(0.02)
        listing = subprocess.run(
            [sys.executable, "-m", "escala_equipes.cli", "--file", str(path), "list"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=4,
        )
        assert listing.returncode == 0, listing.stderr
        assert not path.exists()
        second = subprocess.Popen(
            [sys.executable, "-m", "escala_equipes.cli", "--file", str(path),
             "add-member", "Pessoa Beta"],
            cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        # Hold the first writer while the second attempts the same catalog.
        try:
            second.wait(timeout=1.5)
        except subprocess.TimeoutExpired:
            pass
        release.touch()
        first_output = first.communicate(timeout=8)
        second_output = second.communicate(timeout=8)
        assert first.returncode == 0, first_output
        assert second.returncode == 0, second_output
        names = {member["name"] for member in json.loads(path.read_text(encoding="utf-8"))["members"]}
        assert names == {"Pessoa Alfa", "Pessoa Beta"}
    finally:
        release.touch()
        for child in (first, second):
            if child is not None and child.poll() is None:
                child.kill()
                child.communicate(timeout=5)

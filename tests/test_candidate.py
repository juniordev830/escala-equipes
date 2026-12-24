import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]


def test_candidate_reproducible_and_cli_extracted(tmp_path):
    archive = tmp_path / "a.zip"
    other = tmp_path / "b.zip"
    for target in (archive, other):
        subprocess.run([sys.executable, str(ROOT / "tools/package_candidate.py"), str(target)], check=True)
    assert archive.read_bytes() == other.read_bytes()
    clean = tmp_path / "clean"
    with ZipFile(archive) as bundle:
        assert bundle.testzip() is None
        manifest = json.loads(bundle.read("MANIFEST.json"))
        assert set(bundle.namelist()) == set(manifest["sha256"]) | {"MANIFEST.json"}
        for name, digest in manifest["sha256"].items():
            assert hashlib.sha256(bundle.read(name)).hexdigest() == digest
        bundle.extractall(clean)
    data = tmp_path / "schedule.json"
    backup = tmp_path / "backup.json"

    def cli(path, *args):
        return subprocess.check_output(
            [sys.executable, "-m", "escala_equipes.cli", "--file", str(path), *args],
            cwd=clean, env={**os.environ, "PYTHONPATH": str(clean / "src"), "PYTHONUTF8": "1"},
            text=True, encoding="utf-8", timeout=15)

    cli(data, "add-member", "Ficticio", "--skills", "qa")
    cli(data, "available", "Ficticio", "2026-12-24T08:00", "2026-12-24T16:00")
    cli(data, "assign", "sample", "2026-12-24T09:00", "2026-12-24T11:00", "--skill", "qa")
    original = data.read_bytes()
    cli(data, "backup", str(backup))
    assert data.read_bytes() == backup.read_bytes() == original
    cli(data, "cancel", "sample")
    report = json.loads(cli(backup, "summary", "2026-12-24", "--format", "json"))
    assert report["turnos"] == 1 and report["horas"] == 2
    assert backup.read_bytes() == original
    print(f"Candidato 2x: {archive.stat().st_size} bytes SHA256 {hashlib.sha256(archive.read_bytes()).hexdigest()}")

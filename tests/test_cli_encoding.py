import json
import os
import subprocess
import sys

from test_cli import ROOT


def encoded_cli(file, *args, encoding="ascii"):
    return subprocess.run(
        [sys.executable, "-m", "escala_equipes.cli", "--file", str(file), *args],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src"), "PYTHONIOENCODING": encoding},
        capture_output=True,
        timeout=10,
    )


def test_ascii_output_does_not_report_a_false_failure_after_writing(tmp_path):
    file = tmp_path / "escala.json"
    member = encoded_cli(file, "add-member", "João 𐐀")
    assert json.loads(file.read_bytes())["members"][0]["name"] == "João 𐐀"
    assert member.returncode == 0, member.stderr
    assert b"Jo\\xe3o" in member.stdout
    assert not member.stderr

    available = encoded_cli(file, "available", "João 𐐀", "2026-11-09T08:00", "2026-11-09T16:00")
    assert available.returncode == 0, available.stderr
    assigned = encoded_cli(file, "assign", "plantão", "2026-11-09T09:00", "2026-11-09T11:00")
    assert assigned.returncode == 0, assigned.stderr
    assert b"plant\\xe3o" in assigned.stdout
    assert b"Jo\\xe3o" in assigned.stdout

    before = file.read_bytes()
    for args in (("list", "--format", "json"), ("member", "João 𐐀", "--format", "json")):
        result = encoded_cli(file, *args)
        assert result.returncode == 0, result.stderr
        payload = json.loads(result.stdout)
        row = (payload if isinstance(payload, list) else payload["alocacoes"])[0]
        assert (row["codigo"], row["pessoa"]) == ("plantão", "João 𐐀")
        assert file.read_bytes() == before

    utf8 = encoded_cli(file, "list", "--format", "json", encoding="utf-8")
    assert utf8.returncode == 0, utf8.stderr
    assert "João 𐐀".encode() in utf8.stdout

    cancelled = encoded_cli(file, "cancel", "plantão")
    assert cancelled.returncode == 0, cancelled.stderr
    assert json.loads(file.read_bytes())["allocations"] == []

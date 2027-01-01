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
    totals = json.loads(cli(data, "list", "--totals-only", "--format", "json"))
    assert totals == {"turnos": 1, "horas": 2.0}
    assert json.loads(cli(data, "summary-range", "2026-12-24", "2026-12-25",
                          "--totals-only")) == {
        "dias": 2, "dias_com_turnos": 1, "turnos": 1, "segundos": 7200,
    }
    coverage = json.loads(cli(data, "summary-range", "2026-12-24", "2026-12-25",
                              "--coverage-only"))
    assert coverage == {"dias": 2, "dias_com_turnos": 1, "turnos": 1,
                        "segundos_alocados": 7200, "segundos_cobertos": 7200,
                        "segundos_sobrepostos": 0}
    free = json.loads(cli(data, "availability", "Ficticio", "--free", "--totals-only"))
    assert free == {"janelas": 2, "segundos": 21600.0}
    assert data.read_bytes() == original
    cli(data, "backup", str(backup))
    entries = set(tmp_path.iterdir())
    assert cli(backup, "verify").strip() == "Escala validada; nenhum arquivo criado ou alterado."
    assert cli(backup, "verify", "--strict-schema").strip() == "Escala validada; nenhum arquivo criado ou alterado."
    assert set(tmp_path.iterdir()) == entries
    assert data.read_bytes() == backup.read_bytes() == original
    cli(data, "cancel", "sample")
    report = json.loads(cli(backup, "summary", "2026-12-24", "--format", "json"))
    assert report["turnos"] == 1 and report["horas"] == 2
    assert backup.read_bytes() == original
    alias = tmp_path / "alias.json"
    try:
        os.link(backup, alias)
    except (OSError, NotImplementedError):
        pass  # Filesystems without hard links still validate the extracted workflow.
    else:
        result = subprocess.run(
            [sys.executable, "-m", "escala_equipes.cli", "--file", str(alias), "cancel", "sample"],
            cwd=clean, env={**os.environ, "PYTHONPATH": str(clean / "src"), "PYTHONUTF8": "1"},
            capture_output=True, text=True, encoding="utf-8", timeout=15)
        assert result.returncode == 2 and result.stdout == ""
        assert "links físicos" in result.stderr
        assert backup.read_bytes() == alias.read_bytes() == original
        assert backup.samefile(alias)
    print(f"Candidato 2x: {archive.stat().st_size} bytes SHA256 {hashlib.sha256(archive.read_bytes()).hexdigest()}")


def test_private_candidate_permissions_and_existing_destination(tmp_path):
    import stat
    import runpy
    import pytest

    module = runpy.run_path(str(ROOT / "tools/package_candidate.py"))
    build = module["build"]
    output = tmp_path / "candidate.zip"
    if os.name == "posix":
        old_umask = os.umask(0o022)
        try:
            build(output)
        finally:
            os.umask(old_umask)
        assert stat.S_IMODE(output.stat().st_mode) & 0o077 == 0
    else:
        build(output)
    content = output.read_bytes()
    with pytest.raises(FileExistsError):
        build(output)
    assert output.read_bytes() == content


def test_candidate_rejects_hardlinked_source_file(tmp_path, monkeypatch):
    import runpy
    import pytest

    module = runpy.run_path(str(ROOT / "tools/package_candidate.py"))
    build = module["build"]
    fake = tmp_path / "checkout"
    fake.mkdir()
    original = tmp_path / "synthetic.txt"
    original.write_text("synthetic payload; not part of source", encoding="utf-8")
    try:
        os.link(original, fake / "README.md")
    except (OSError, NotImplementedError):
        pytest.skip("links físicos indisponíveis neste sistema de arquivos")
    monkeypatch.setitem(build.__globals__, "ROOT", fake)
    monkeypatch.setitem(build.__globals__, "FILES", ("README.md",))
    output = tmp_path / "candidate.zip"
    with pytest.raises(ValueError, match="regular"):
        build(output)
    assert not output.exists()
    assert original.read_text(encoding="utf-8") == "synthetic payload; not part of source"


def test_candidate_rejects_oversized_source_before_creating_zip(tmp_path, monkeypatch):
    import runpy
    import pytest

    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    source = tmp_path / "fixture.txt"
    source.write_bytes(b"x" * (2 * 1024 * 1024 + 1))
    monkeypatch.setitem(build.__globals__, "ROOT", tmp_path)
    monkeypatch.setitem(build.__globals__, "FILES", ("fixture.txt",))
    output = tmp_path / "candidate.zip"
    with pytest.raises(ValueError, match="2 MiB"):
        build(output)
    assert not output.exists()
    source.write_bytes(b"x" * (2 * 1024 * 1024))
    build(output)
    with ZipFile(output) as archive:
        assert len(archive.read("fixture.txt")) == 2 * 1024 * 1024


def test_candidate_write_failure_preserves_other_files_and_allows_retry(tmp_path, monkeypatch):
    import runpy
    import pytest

    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    output = tmp_path / "candidate.zip"
    previous = tmp_path / "previous.zip"
    previous.write_bytes(b"previous")
    def fail(*args, **kwargs):
        raise OSError("synthetic write failure")
    with monkeypatch.context() as patch:
        patch.setattr(ZipFile, "writestr", fail)
        with pytest.raises(OSError, match="synthetic"):
            build(output)
    assert not output.exists()
    assert previous.read_bytes() == b"previous"
    build(output)
    with ZipFile(output) as archive:
        assert archive.testzip() is None


def test_candidate_rejects_growth_beyond_reported_size(tmp_path, monkeypatch):
    import runpy
    import pytest

    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    source = tmp_path / "fixture.txt"
    limit = 2 * 1024 * 1024
    source.write_bytes(b"x" * limit)
    monkeypatch.setitem(build.__globals__, "ROOT", tmp_path.resolve())
    monkeypatch.setitem(build.__globals__, "FILES", ("fixture.txt",))
    output = tmp_path / "candidate.zip"
    original_fstat = os.fstat
    grew = False

    def grow_after_stat(fd):
        nonlocal grew
        info = original_fstat(fd)
        if not grew:
            grew = True
            with source.open("ab") as writer:
                writer.write(b"x")
        return info

    with monkeypatch.context() as patch:
        patch.setattr(os, "fstat", grow_after_stat)
        with pytest.raises(ValueError, match="2 MiB"):
            build(output)
    assert not output.exists()
    assert source.stat().st_size == limit + 1


def test_candidate_failed_write_preserves_substituted_destination(tmp_path, monkeypatch):
    import runpy
    import pytest

    if os.name != "posix":
        pytest.skip("POSIX permits replacement of an open file")
    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    output = tmp_path / "candidate.zip"
    replacement = tmp_path / "replacement.zip"
    replacement.write_bytes(b"replacement")
    def fail(*args, **kwargs):
        replacement.replace(output)
        raise OSError("synthetic replacement")
    with monkeypatch.context() as patch:
        patch.setattr(ZipFile, "writestr", fail)
        with pytest.raises(OSError, match="synthetic"):
            build(output)
    assert output.read_bytes() == b"replacement"


def test_candidate_rejects_change_to_source_already_collected(tmp_path, monkeypatch):
    import runpy
    import pytest

    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    checkout = tmp_path.resolve() / "checkout"
    checkout.mkdir()
    first = checkout / "first.txt"
    second = checkout / "second.txt"
    first.write_bytes(b"synthetic first v1")
    second.write_bytes(b"synthetic second v1")
    monkeypatch.setitem(build.__globals__, "ROOT", checkout)
    monkeypatch.setitem(build.__globals__, "FILES", ("first.txt", "second.txt"))
    output = tmp_path / "candidate.zip"
    original_open = os.open

    def open_next(path, flags, *args, **kwargs):
        if path == second:
            first.write_bytes(b"synthetic first revised v2")
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", open_next)
    with pytest.raises(ValueError, match="alterad"):
        build(output)
    assert not output.exists()
    assert first.read_bytes() == b"synthetic first revised v2"
    assert second.read_bytes() == b"synthetic second v1"


def test_candidate_rejects_replaced_source_at_open(tmp_path, monkeypatch):
    import runpy
    import pytest

    build = runpy.run_path(str(ROOT / "tools/package_candidate.py"))["build"]
    checkout = tmp_path.resolve() / "checkout"
    checkout.mkdir()
    source = checkout / "source.txt"
    replacement = checkout / "replacement.txt"
    source.write_bytes(b"synthetic v1")
    replacement.write_bytes(b"synthetic v2")
    monkeypatch.setitem(build.__globals__, "ROOT", checkout)
    monkeypatch.setitem(build.__globals__, "FILES", ("source.txt",))
    output = tmp_path / "candidate.zip"
    original_open = os.open

    def replace_before_open(path, flags, *args, **kwargs):
        if path == source:
            replacement.replace(source)
        return original_open(path, flags, *args, **kwargs)

    monkeypatch.setattr(os, "open", replace_before_open)
    with pytest.raises(ValueError, match="alterad"):
        build(output)
    assert not output.exists()
    assert source.read_bytes() == b"synthetic v2"

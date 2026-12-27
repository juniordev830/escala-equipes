import json
import os
import stat

import pytest

from test_cli import cli


def test_backup_preserves_snapshot_and_unknown_fields(tmp_path):
    src, dst = tmp_path / "source.json", tmp_path / "backup.json"
    assert cli(src, "add-member", "Ficticio").returncode == 0
    data = json.loads(src.read_bytes())
    data["future"] = {"opaque": 1}
    src.write_text(json.dumps(data), encoding="utf-8")
    original = src.read_bytes()
    result = cli(src, "backup", str(dst))
    assert result.returncode == 0, result.stderr
    assert dst.read_bytes() == src.read_bytes() == original
    if os.name == "posix":
        assert stat.S_IMODE(dst.stat().st_mode) == 0o600
    assert cli(dst, "summary", "2026-12-24", "--format", "json").returncode == 0
    assert cli(src, "backup", str(dst)).returncode == 2
    assert cli(src, "backup", str(src)).returncode == 2
    assert dst.read_bytes() == src.read_bytes() == original


def test_invalid_or_absent_backup_keeps_existing_data(tmp_path):
    src, dst = tmp_path / "private-source.json", tmp_path / "backup.json"
    result = cli(src, "backup", str(dst))
    assert result.returncode == 2 and "private-source" not in result.stderr
    assert not dst.exists()
    src.write_bytes(b"{invalid")
    result = cli(src, "backup", str(dst))
    assert result.returncode == 2
    assert src.read_bytes() == b"{invalid" and not dst.exists()
    assert not list(tmp_path.glob("*.tmp"))


@pytest.mark.skipif(os.name != "posix", reason="POSIX symlinks/FIFO")
def test_nonregular_snapshot_and_lock_refused(tmp_path):
    src, link = tmp_path / "source.json", tmp_path / "alias.json"
    assert cli(src, "add-member", "Ficticio").returncode == 0
    previous = src.read_bytes()
    link.symlink_to(src)
    assert cli(link, "list").returncode == 2
    assert cli(link, "add-member", "Other").returncode == 2
    assert src.read_bytes() == previous and link.is_symlink()
    fifo = tmp_path / "pipe.json"
    os.mkfifo(fifo)
    assert cli(fifo, "list").returncode == 2
    other = tmp_path / "other.json"
    (tmp_path / ".other.json.lock").symlink_to(src)
    assert cli(other, "add-member", "Other").returncode == 2
    assert not other.exists() and src.read_bytes() == previous


def test_verify_existing_snapshot_is_read_only(tmp_path):
    src = tmp_path / "schedule.json"
    original = b'{"schema_version":1,"members":[],"availability":[],"allocations":[],"future":{"opaque":1}}\n'
    src.write_bytes(original)
    before = src.stat().st_mtime_ns
    result = cli(src, "verify")
    assert result.returncode == 0, result.stderr
    assert result.stdout == "Escala validada; nenhum arquivo criado ou alterado.\n"
    assert src.read_bytes() == original and src.stat().st_mtime_ns == before
    assert list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("payload", [None, b"{invalid", b'{"schema_version":1,"schema_version":1,"members":[],"availability":[],"allocations":[]}', b"x" * 1_000_001])
def test_verify_refuses_missing_invalid_or_ambiguous_snapshot(tmp_path, payload):
    src = tmp_path / "private-source.json"
    if payload is not None:
        src.write_bytes(payload)
    result = cli(src, "verify")
    assert result.returncode == 2 and result.stdout == ""
    assert "private-source" not in result.stderr
    assert "Erro:" in result.stderr
    if payload is None:
        assert not src.exists()
        assert not list(tmp_path.iterdir())
    else:
        assert src.read_bytes() == payload
        assert list(tmp_path.iterdir()) == [src]


def test_verify_strict_schema_refuses_unknown_fields_without_writing(tmp_path):
    src = tmp_path / "schedule.json"
    assert cli(src, "add-member", "Ficticio").returncode == 0
    data = json.loads(src.read_bytes())
    # Snapshot understood by queries but not safe for lossy reserialization.
    for root_extension in (True, False):
        payload = json.loads(json.dumps(data))
        if root_extension:
            payload["opaque-fixture"] = {"value": 1}
        else:
            payload["members"][0]["opaque-fixture"] = 1
        src.write_text(json.dumps(payload), encoding="utf-8")
        before = src.read_bytes()
        entries = sorted(p.name for p in tmp_path.iterdir())
        assert cli(src, "verify").returncode == 0
        result = cli(src, "verify", "--strict-schema")
        assert result.returncode == 2 and result.stdout == ""
        assert "campos desconhecidos" in result.stderr
        assert "opaque-fixture" not in result.stderr
        assert src.read_bytes() == before
        assert sorted(p.name for p in tmp_path.iterdir()) == entries


def test_verify_strict_schema_valid_snapshot_no_lock(tmp_path):
    src = tmp_path / "schedule.json"
    src.write_bytes(b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}\n')
    before = src.read_bytes()
    result = cli(src, "verify", "--strict-schema")
    assert result.returncode == 0, result.stderr
    assert src.read_bytes() == before and list(tmp_path.iterdir()) == [src]


@pytest.mark.parametrize("constant", ["NaN", "Infinity", "-Infinity"])
def test_verify_and_backup_reject_nonstandard_json_constants(tmp_path, constant):
    src, dst = tmp_path / "schedule.json", tmp_path / "backup.json"
    # Python's decoder accepts these extensions by default, but JSON does not.
    original = ('{"schema_version":1,"members":[],"availability":[],"allocations":[],'
                '"future":{"private-field":' + constant + '}}').encode()
    src.write_bytes(original)
    for command in (("verify",), ("backup", str(dst)), ("list",)):
        result = cli(src, *command)
        assert result.returncode == 2 and result.stdout == ""
        assert result.stderr == "Erro: JSON de escala inválido\n"
        assert src.read_bytes() == original
        assert not dst.exists()
    assert list(tmp_path.iterdir()) == [src]

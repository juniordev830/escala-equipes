import json
from datetime import datetime

import pytest

from escala_equipes.cli import run
from escala_equipes.planning import Demanda, Disponibilidade, Escalador, Membro
from escala_equipes.storage import load_schedule, save_schedule


def make_schedule():
    agenda = Escalador()
    agenda.adicionar_membro(Membro("Ana", habilidades=("qa",)))
    agenda.adicionar_membro(Membro("Bruno", horas_semana=16, horas_dia=4))
    agenda.informar_disponibilidade(Disponibilidade(
        "Ana", datetime(2026, 11, 9, 8), datetime(2026, 11, 9, 16)
    ))
    agenda.informar_disponibilidade(Disponibilidade(
        "Bruno", datetime(2026, 11, 9, 8), datetime(2026, 11, 9, 12)
    ))
    agenda.alocar(Demanda(
        "chamado-1", datetime(2026, 11, 9, 9),
        datetime(2026, 11, 9, 10), habilidade="qa"
    ))
    return agenda


def test_new_file_loads_empty_schedule(tmp_path):
    assert load_schedule(tmp_path / "missing.json").membros == ()


def test_round_trip_preserves_members_availability_and_allocations(tmp_path):
    filename = tmp_path / "private" / "schedule.json"
    agenda = make_schedule()
    assert save_schedule(agenda, filename) == 1
    restored = load_schedule(filename)
    assert restored.membros == agenda.membros
    assert restored.disponibilidades == agenda.disponibilidades
    assert restored.alocacoes == agenda.alocacoes
    assert restored.conflitos() == []
    data = json.loads(filename.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1


def test_save_rejects_invalid_object_without_changing_original(tmp_path):
    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    previous = filename.read_bytes()
    with pytest.raises(ValueError):
        save_schedule(object(), filename)
    assert filename.read_bytes() == previous


def test_rejects_bad_json_and_unsupported_schema(tmp_path):
    filename = tmp_path / "schedule.json"
    for raw in (
        "{invalid",
        '{"schema_version":2,"members":[],"availability":[],"allocations":[]}',
        '{"schema_version":1,"members":[],"availability":null,"allocations":[]}',
    ):
        filename.write_text(raw, encoding="utf-8")
        with pytest.raises(ValueError):
            load_schedule(filename)


def test_rejects_unknown_staff_and_overlapping_data(tmp_path):
    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    data = json.loads(filename.read_text(encoding="utf-8"))
    data["allocations"][0]["name"] = "Ficticio"
    filename.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="inválidos"):
        load_schedule(filename)

    save_schedule(make_schedule(), filename)
    data = json.loads(filename.read_text(encoding="utf-8"))
    data["allocations"].append({
        "code": "chamado-2",
        "name": "Ana",
        "start": "2026-11-09T09:30:00",
        "end": "2026-11-09T10:30:00",
    })
    filename.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="inválidos"):
        load_schedule(filename)


def test_rejects_file_over_one_megabyte(tmp_path):
    filename = tmp_path / "huge.json"
    filename.write_bytes(b"x" * 1_000_001)
    with pytest.raises(ValueError, match="1 MB"):
        load_schedule(filename)


def test_rejects_allocations_with_same_code_and_different_intervals(tmp_path):
    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    data = json.loads(filename.read_text(encoding="utf-8"))
    data["allocations"].append({
        "code": "CHAMADO-1", "name": "Bruno",
        "start": "2026-11-09T10:00:00", "end": "2026-11-09T11:00:00",
    })
    original = json.dumps(data).encode("utf-8")
    filename.write_bytes(original)
    with pytest.raises(ValueError, match="inválidos"):
        load_schedule(filename)
    assert filename.read_bytes() == original


@pytest.mark.parametrize("version", [True, 1.0, "1"])
def test_schema_version_requires_an_integer(tmp_path, version):
    filename = tmp_path / "schedule.json"
    payload = {"schema_version": version, "members": [], "availability": [], "allocations": []}
    filename.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="versão"):
        load_schedule(filename)


@pytest.mark.parametrize("skills", ["qa", {"qa": True}, None, [123]])
def test_invalid_skills_do_not_get_rewritten_by_cli(tmp_path, capsys, skills):
    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    data = json.loads(filename.read_bytes())
    data["members"][1]["skills"] = skills
    original = json.dumps(data).encode("utf-8")
    filename.write_bytes(original)

    with pytest.raises(ValueError, match="registros inválidos"):
        load_schedule(filename)
    assert run(["--file", str(filename), "add-member", "Carla"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "registros inválidos" in captured.err
    assert filename.read_bytes() == original


@pytest.mark.parametrize("section", [None, "members", "availability", "allocations"])
def test_cli_does_not_discard_unknown_snapshot_fields(tmp_path, capsys, section):
    filename = tmp_path / "schedule.json"
    agenda = make_schedule()
    save_schedule(agenda, filename)
    data = json.loads(filename.read_bytes())
    record = data if section is None else data[section][0]
    record["metadata"] = "Detalhe fictício"
    original = json.dumps(data).encode("utf-8")
    filename.write_bytes(original)

    assert load_schedule(filename).alocacoes == agenda.alocacoes
    assert run(["--file", str(filename), "add-member", "Carla"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "campos desconhecidos" in captured.err
    assert "Detalhe fictício" not in captured.err
    assert filename.read_bytes() == original


@pytest.mark.parametrize("raw", [
    b'{"schema_version":1,"members":[{"name":"Pessoa Ficticia","weekly_hours":40,"daily_hours":8,"skills":[]}],"members":[],"availability":[],"allocations":[]}',
    b'{"schema_version":1,"members":[{"name":"Pessoa Ficticia","na\\u006de":"Pessoa Outra","weekly_hours":40,"daily_hours":8,"skills":[]}],"availability":[],"allocations":[]}',
    b'{"schema_version":1,"members":[],"availability":[],"allocations":[],"extra":{"private-key":1,"private-key":2}}',
])
def test_rejects_duplicate_snapshot_keys_without_losing_data(tmp_path, capsys, raw):
    filename = tmp_path / "schedule.json"
    filename.write_bytes(raw)
    with pytest.raises(ValueError, match="JSON de escala inválido"):
        load_schedule(filename)
    for args in (["list"], ["add-member", "Carla"]):
        assert run(["--file", str(filename), *args]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "JSON de escala inválido" in captured.err
        assert "Pessoa Ficticia" not in captured.err and "private-key" not in captured.err
        assert filename.read_bytes() == raw


def test_rejects_invalid_encoding(tmp_path, capsys):
    raw = b'{"schema_version":1,"members":[],"availability":[],"allocations":[],"private":"\xff"}'
    filename = tmp_path / "schedule.json"
    filename.write_bytes(raw)
    with pytest.raises(ValueError, match="JSON de escala inválido"):
        load_schedule(filename)
    assert run(["--file", str(filename), "add-member", "Carla"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Erro: JSON de escala inválido\n"
    assert filename.read_bytes() == raw


def test_snapshot_size_is_checked_at_read_time(tmp_path, monkeypatch):
    filename = tmp_path / "schedule.json"
    prefix = b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}'
    filename.write_bytes(prefix + b" " * (1_000_001 - len(prefix)))
    # A stale stat can report a smaller size when the file changes before read.
    from pathlib import Path
    from types import SimpleNamespace
    original_stat = Path.stat

    def stale_stat(path, *args, **kwargs):
        if path == filename:
            return SimpleNamespace(st_size=len(prefix))
        return original_stat(path, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", stale_stat)
    with pytest.raises(ValueError, match="1 MB"):
        load_schedule(filename)



def test_decoder_recursion_error_is_reported_without_rewriting(tmp_path, capsys, monkeypatch):
    filename = tmp_path / "schedule.json"
    filename.write_bytes(b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}')
    before = filename.read_bytes()

    def decoder_limit(*args, **kwargs):
        raise RecursionError("marker for internal decoder limit")

    monkeypatch.setattr(json, "loads", decoder_limit)
    assert run(["--file", str(filename), "add-member", "Carla"]) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "Erro: JSON de escala inválido\n"
    assert filename.read_bytes() == before


@pytest.mark.parametrize("size", [999_999, 1_000_000])
def test_snapshot_size_limit_is_inclusive(tmp_path, size):
    filename = tmp_path / "schedule.json"
    prefix = b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}'
    filename.write_bytes(prefix + b" " * (size - len(prefix)))
    assert load_schedule(filename).alocacoes == ()


def _link_fixture(source, alias):
    import os
    try:
        os.link(source, alias)
    except (OSError, NotImplementedError):
        pytest.skip("links físicos indisponíveis neste sistema de arquivos")


def test_hardlinked_catalog_refuses_cli_and_direct_save(tmp_path, capsys):
    from escala_equipes.storage import backup_schedule

    filename, alias = tmp_path / "schedule.json", tmp_path / "alias.json"
    save_schedule(make_schedule(), filename)
    original = filename.read_bytes()
    _link_fixture(filename, alias)

    for target in (filename, alias):
        assert len(load_schedule(target).membros) == 2
        assert run(["--file", str(target), "add-member", "Pessoa Sintética"]) == 2
        captured = capsys.readouterr()
        assert captured.out == ""
        assert "links físicos" in captured.err
        assert str(tmp_path) not in captured.err
        with pytest.raises(ValueError, match="links físicos"):
            save_schedule(Escalador(), target)
        assert filename.read_bytes() == alias.read_bytes() == original
        assert filename.samefile(alias)
    # Backup is read-only and permits recovery to an independent file.
    backup = tmp_path / "backup.json"
    backup_schedule(backup, alias)
    assert backup.read_bytes() == original and not backup.samefile(filename)
    assert run(["--file", str(backup), "add-member", "Pessoa Sintética"]) == 0
    assert len(load_schedule(backup).membros) == 3
    assert filename.read_bytes() == alias.read_bytes() == original


def test_update_refuses_link_created_during_callback(tmp_path):
    from escala_equipes.storage import update_schedule

    filename, alias = tmp_path / "schedule.json", tmp_path / "alias.json"
    save_schedule(make_schedule(), filename)
    original = filename.read_bytes()

    def change(planner):
        _link_fixture(filename, alias)
        planner.adicionar_membro(Membro("Pessoa Sintética"))

    with pytest.raises(ValueError, match="links físicos"):
        update_schedule(change, filename)
    assert filename.read_bytes() == alias.read_bytes() == original
    assert filename.samefile(alias)
    assert not list(tmp_path.glob("*.tmp"))
    alias.unlink()
    update_schedule(lambda planner: planner.adicionar_membro(Membro("Pessoa Sintética")), filename)
    assert len(load_schedule(filename).membros) == 3


def test_writer_rejects_hardlinked_sidecar(tmp_path, capsys):
    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    original = filename.read_bytes()
    lock_path = tmp_path / ".schedule.json.lock"
    _link_fixture(filename, lock_path)
    assert run(["--file", str(filename), "add-member", "Pessoa Sintética"]) == 2
    out = capsys.readouterr()
    assert out.out == "" and "links físicos" in out.err
    assert filename.read_bytes() == lock_path.read_bytes() == original
    assert filename.samefile(lock_path)


@pytest.mark.parametrize("operation", ["create", "edit", "replace", "remove"])
def test_update_preserves_external_changes(tmp_path, operation):
    from escala_equipes.storage import update_schedule

    filename = tmp_path / "schedule.json"
    if operation != "create":
        save_schedule(make_schedule(), filename)
    # A non-cooperating editor can legitimately store an empty schedule.
    external = b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}\n'

    def change(planner):
        if operation == "remove":
            filename.unlink()
        elif operation == "replace":
            replacement = tmp_path / "replacement.json"
            replacement.write_bytes(external)
            replacement.replace(filename)
        else:
            filename.write_bytes(external)
        planner.adicionar_membro(Membro("Pessoa Sintética"))

    with pytest.raises(ValueError, match="escala alterada durante a gravação"):
        update_schedule(change, filename)
    if operation == "remove":
        assert not filename.exists()
    else:
        assert filename.read_bytes() == external
    assert not list(tmp_path.glob(".escala-*.tmp"))


def test_update_preserves_external_edit_during_staging(tmp_path, monkeypatch):
    from escala_equipes import storage

    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    external = b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}\n'
    fsync = storage.os.fsync

    def sync_then_edit(fd):
        fsync(fd)
        filename.write_bytes(external)

    monkeypatch.setattr(storage.os, "fsync", sync_then_edit)
    with pytest.raises(ValueError, match="escala alterada durante a gravação"):
        storage.update_schedule(lambda planner: planner.adicionar_membro(Membro("Pessoa Sintética")), filename)
    assert filename.read_bytes() == external
    assert not list(tmp_path.glob(".escala-*.tmp"))


@pytest.mark.parametrize("operation", ["load", "verify", "backup"])
def test_snapshot_rejects_path_replaced_before_open(tmp_path, monkeypatch, operation):
    from escala_equipes import storage

    source = tmp_path / "private-fixture.json"
    backup = tmp_path / "backup.json"
    save_schedule(make_schedule(), source)
    replacement = tmp_path / "replacement.json"
    save_schedule(Escalador(), replacement)
    expected = replacement.read_bytes()
    real_open = storage.os.open

    def replace_then_open(path, *args, **kwargs):
        if path == source:
            replacement.replace(source)
        return real_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "open", replace_then_open)
        with pytest.raises(ValueError, match="origem alterada") as error:
            if operation == "load":
                load_schedule(source)
            elif operation == "verify":
                storage.verify_schedule(source)
            else:
                storage.backup_schedule(backup, source)
    assert "private-fixture" not in str(error.value)
    assert source.read_bytes() == expected and not backup.exists()
    assert load_schedule(source).membros == ()


def test_snapshot_rejects_change_during_read(tmp_path, monkeypatch):
    import os
    from escala_equipes import storage

    if os.name != "posix":
        pytest.skip("simulação POSIX de escrita concorrente")
    source = tmp_path / "private-fixture.json"
    backup = tmp_path / "backup.json"
    save_schedule(make_schedule(), source)
    original = source.read_bytes()
    changed = original + b" "
    identity = source.stat()
    real_fstat = os.fstat
    modified = False

    def change_after_open(fd):
        nonlocal modified
        info = real_fstat(fd)
        if not modified and os.path.samestat(info, identity):
            modified = True
            source.write_bytes(changed)
        return info

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "fstat", change_after_open)
        with pytest.raises(ValueError, match="origem alterada"):
            storage.backup_schedule(backup, source)
    assert modified and not backup.exists()
    assert source.read_bytes() == changed
    storage.backup_schedule(backup, source)
    assert backup.read_bytes() == changed


def test_disappearing_snapshot_is_not_an_empty_schedule(tmp_path, monkeypatch):
    from escala_equipes import storage

    source = tmp_path / "schedule.json"
    save_schedule(make_schedule(), source)
    real_open = storage.os.open

    def remove_then_open(path, *args, **kwargs):
        if path == source:
            source.unlink()
        return real_open(path, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "open", remove_then_open)
        with pytest.raises(ValueError, match="origem alterada"):
            load_schedule(source)
    assert not source.exists()
    assert load_schedule(source).membros == ()


def test_snapshot_compares_compatible_stat_timestamps(tmp_path, monkeypatch):
    """Simulate CPython Windows path/fd ctime differences on every runner."""
    from types import SimpleNamespace
    from escala_equipes import storage

    source = tmp_path / "schedule.json"
    original = b'{"schema_version":1,"members":[],"availability":[],"allocations":[]}\n'
    source.write_bytes(original)
    real_lstat, real_fstat = storage.os.lstat, storage.os.fstat
    identity = real_lstat(source)
    descriptor_changed = False

    def simulated(info, *, descriptor):
        # Different APIs may use different ctime semantics for the same file.
        return SimpleNamespace(st_dev=info.st_dev, st_ino=info.st_ino,
            st_nlink=info.st_nlink, st_size=info.st_size, st_mode=info.st_mode,
            st_mtime_ns=info.st_mtime_ns, st_birthtime_ns=100,
            st_ctime_ns=300 + int(descriptor_changed) if descriptor else 100)

    def lstat(path, *args, **kwargs):
        info = real_lstat(path, *args, **kwargs)
        return simulated(info, descriptor=False) if storage.os.path.samestat(info, identity) else info

    descriptor_reads = 0

    def fstat(fd):
        nonlocal descriptor_reads, descriptor_changed
        info = real_fstat(fd)
        if not storage.os.path.samestat(info, identity):
            return info
        descriptor_reads += 1
        if descriptor_reads == 3:
            descriptor_changed = True
        return simulated(info, descriptor=True)

    with monkeypatch.context() as patch:
        patch.setattr(storage.os, "lstat", lstat)
        patch.setattr(storage.os, "fstat", lambda fd: simulated(real_fstat(fd), descriptor=True))
        storage.verify_schedule(source)
        patch.setattr(storage.os, "fstat", fstat)
        with pytest.raises(ValueError, match="origem alterada"):
            storage.verify_schedule(source)
    assert source.read_bytes() == original


def test_reserved_writer_lock_cannot_become_a_catalog(tmp_path, capsys):
    from escala_equipes.storage import backup_schedule

    filename = tmp_path / "schedule.json"
    save_schedule(make_schedule(), filename)
    original = filename.read_bytes()
    sidecar = tmp_path / ".schedule.json.lock"
    sidecar.touch()
    lock_identity = sidecar.stat().st_ino

    with pytest.raises(ValueError, match="nome reservado"):
        save_schedule(Escalador(), sidecar)
    assert run(["--file", str(sidecar), "add-member", "Pessoa Sintetica"]) == 2
    output = capsys.readouterr()
    assert output.out == "" and "nome reservado" in output.err
    assert str(tmp_path) not in output.err
    assert sidecar.stat().st_ino == lock_identity and sidecar.read_bytes() == b""
    sidecar.unlink()
    with pytest.raises(ValueError, match="nome reservado"):
        backup_schedule(sidecar, filename)
    assert not sidecar.exists()
    assert filename.read_bytes() == original
    assert not (tmp_path / "..schedule.json.lock.lock").exists()

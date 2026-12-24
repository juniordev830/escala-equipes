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

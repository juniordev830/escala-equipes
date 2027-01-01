import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def cli(file, *args):
    return subprocess.run(
        [sys.executable, "-m", "escala_equipes.cli", "--file", str(file), *args],
        cwd=ROOT,
        env={**os.environ, "PYTHONPATH": str(ROOT / "src")},
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_end_to_end_staff_and_schedule(tmp_path):
    storage = tmp_path / "staff.json"
    first = cli(storage, "add-member", "Ana", "--skills", "qa,python")
    assert first.returncode == 0, first.stderr
    assert "Ana" in first.stdout

    second = cli(storage, "add-member", "Bruno", "--skills", "qa")
    assert second.returncode == 0, second.stderr

    for name in ("Ana", "Bruno"):
        available = cli(
            storage, "available", name,
            "2026-11-09T08:00", "2026-11-09T16:00",
        )
        assert available.returncode == 0, available.stderr

    assignment = cli(
        storage, "assign", "test-01",
        "2026-11-09T09:00", "2026-11-09T11:00",
        "--slots", "2", "--skill", "qa",
    )
    assert assignment.returncode == 0, assignment.stderr
    assert "2 pessoa(s)" in assignment.stdout

    listing = cli(storage, "list")
    assert listing.returncode == 0
    assert "test-01" in listing.stdout
    assert "Ana" in listing.stdout
    assert "Bruno" in listing.stdout

    summary = cli(storage, "summary", "2026-11-09")
    assert summary.returncode == 0
    assert "turnos: 2" in summary.stdout
    assert "conflitos: 0" in summary.stdout

    cancelled = cli(storage, "cancel", "test-01")
    assert cancelled.returncode == 0, cancelled.stderr
    assert "2 alocação(ões)" in cancelled.stdout
    assert "Nenhuma alocação" in cli(storage, "list").stdout


def test_invalid_inputs_do_not_overwrite_schedule(tmp_path):
    storage = tmp_path / "staff.json"
    assert cli(storage, "add-member", "Ana").returncode == 0
    initial = storage.read_bytes()
    duplicate = cli(storage, "add-member", "ana")
    assert duplicate.returncode != 0
    assert storage.read_bytes() == initial

    missing = cli(
        storage, "available", "Desconhecido",
        "2026-11-09T08:00", "2026-11-09T12:00",
    )
    assert missing.returncode != 0
    assert storage.read_bytes() == initial

    failed = cli(
        storage, "assign", "no-availability",
        "2026-11-09T09:00", "2026-11-09T11:00",
    )
    assert failed.returncode != 0
    assert storage.read_bytes() == initial


def test_help_without_command(tmp_path):
    result = cli(tmp_path / "missing.json")
    assert result.returncode == 0
    assert "usage:" in result.stdout


def test_cli_member_schedule_by_day_is_read_only(tmp_path):
    storage = tmp_path / "staff.json"
    assert cli(storage, "add-member", "Ana", "--skills", "python").returncode == 0
    assert cli(storage, "available", "Ana", "2026-11-09T08:00", "2026-11-09T16:00").returncode == 0
    assert cli(storage, "assign", "demanda-1", "2026-11-09T09:00",
               "2026-11-09T11:00", "--skill", "python").returncode == 0
    previous = storage.read_bytes()
    report = cli(storage, "member", "ana", "--day", "2026-11-09")
    assert report.returncode == 0, report.stderr
    assert "Alocações: 1 | horas: 2.00" in report.stdout
    assert "demanda-1" in report.stdout
    assert storage.read_bytes() == previous
    empty = cli(storage, "member", "Ana", "--day", "2026-11-10")
    assert empty.returncode == 0 and "Alocações: 0" in empty.stdout
    assert cli(storage, "member", "Desconhecido").returncode == 2
    assert cli(storage, "member", "Ana", "--day", "2026-02-30").returncode == 2
    for option in ("--day", "--week"):
        invalid = cli(storage, "member", "Ana", option, "")
        assert invalid.returncode == 2
        assert invalid.stdout == ""
        assert invalid.stderr.startswith("Erro:")
    unfiltered = cli(storage, "member", "Ana")
    assert unfiltered.returncode == 0 and "demanda-1" in unfiltered.stdout
    assert storage.read_bytes() == previous


def test_cli_member_week_filter_and_mutually_exclusive_options(tmp_path):
    storage = tmp_path / "week.json"
    assert cli(storage, "add-member", "Ana").returncode == 0
    for code, day in (
        ("monday", "2026-12-28"),
        ("sunday", "2027-01-03"),
        ("next-monday", "2027-01-04"),
    ):
        assert cli(storage, "available", "Ana",
                   f"{day}T08:00", f"{day}T10:00").returncode == 0
        assert cli(storage, "assign", code,
                   f"{day}T08:30", f"{day}T09:30").returncode == 0
    before = storage.read_bytes()
    current = cli(storage, "member", "ANA", "--week", "2027-01-01")
    assert current.returncode == 0, current.stderr
    assert "Alocações: 2 | horas: 2.00" in current.stdout
    assert "monday" in current.stdout and "sunday" in current.stdout
    assert "next-monday" not in current.stdout
    following = cli(storage, "member", "Ana", "--week", "2027-01-04")
    assert following.returncode == 0
    assert "Alocações: 1 | horas: 1.00" in following.stdout
    assert "next-monday" in following.stdout
    assert cli(storage, "member", "Ana", "--week", "2027-02-30").returncode == 2
    both = cli(storage, "member", "Ana", "--day", "2027-01-03",
               "--week", "2027-01-01")
    assert both.returncode == 2
    assert "not allowed with argument" in both.stderr
    assert storage.read_bytes() == before


def test_lista_filtra_dia_e_codigo_sem_mudar_o_arquivo(tmp_path):
    storage = tmp_path / "lista.json"
    assert cli(storage, "add-member", "Ana").returncode == 0
    for code, day, start, end in [
        ("triagem", "2026-11-09", "08:00", "09:00"),
        ("suporte", "2026-11-09", "10:00", "11:00"),
        ("plantao", "2026-11-10", "08:00", "09:00"),
    ]:
        inicio, fim = f"{day}T{start}", f"{day}T{end}"
        assert cli(storage, "available", "Ana", inicio, fim).returncode == 0
        assert cli(storage, "assign", code, inicio, fim).returncode == 0
    original = storage.read_bytes()

    diario = cli(storage, "list", "--day", "2026-11-09")
    assert diario.returncode == 0, diario.stderr
    assert "triagem |" in diario.stdout and "suporte |" in diario.stdout
    assert "plantao |" not in diario.stdout

    demanda = cli(storage, "list", "--day", "2026-11-09", "--code", " SUPORTE ")
    assert demanda.returncode == 0, demanda.stderr
    assert demanda.stdout.startswith("suporte | Ana |")
    assert len(demanda.stdout.splitlines()) == 1

    vazio = cli(storage, "list", "--day", "2026-11-10", "--code", "suporte")
    assert vazio.returncode == 0
    assert "Nenhuma alocação" in vazio.stdout
    assert cli(storage, "list", "--day", "2026-02-30").returncode == 2
    assert cli(storage, "list", "--code", "  ").returncode == 2
    assert storage.read_bytes() == original


def test_lista_json_filtrada_preserva_unicode_e_arquivo(tmp_path):
    storage = tmp_path / "exportacao.json"
    for code, person, day in [
        ("plantão", "João", "2026-11-09"),
        ("triagem", "Ana", "2026-11-10"),
    ]:
        start, end = f"{day}T08:00", f"{day}T09:00"
        assert cli(storage, "add-member", person).returncode == 0
        assert cli(storage, "available", person, start, end).returncode == 0
        assert cli(storage, "assign", code, start, end).returncode == 0
    before = storage.read_bytes()

    result = cli(storage, "list", "--format", "json", "--day", "2026-11-09", "--code", "PLANTÃO")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"codigo": "plantão", "pessoa": "João",
         "inicio": "2026-11-09T08:00:00", "fim": "2026-11-09T09:00:00"}
    ]

    empty = cli(storage, "list", "--format", "json", "--day", "2026-11-11")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == []
    assert storage.read_bytes() == before


def test_lista_texto_explicito_mantem_saida_padrao(tmp_path):
    storage = tmp_path / "vazio.json"
    default = cli(storage, "list")
    explicit = cli(storage, "list", "--format", "text")
    assert default.returncode == explicit.returncode == 0
    assert explicit.stdout == default.stdout == "Nenhuma alocação encontrada.\n"
    assert cli(storage, "list", "--format", "xml").returncode == 2


def test_disponibilidade_contigua_permite_simular_salvar_e_reabrir(tmp_path):
    storage = tmp_path / "escala.json"
    assert cli(storage, "add-member", "Pessoa Alfa", "--skills", "teste").returncode == 0
    # Três períodos fora de ordem; a demanda usa só parte dos extremos.
    for start, end in (("12:00", "14:00"), ("08:00", "10:00"), ("10:00", "12:00")):
        result = cli(storage, "available", "pessoa alfa",
                     f"2026-11-09T{start}", f"2026-11-09T{end}")
        assert result.returncode == 0, result.stderr
    original = storage.read_bytes()
    comando = (
        "assign", "turno-teste", "2026-11-09T09:00", "2026-11-09T13:00",
        "--skill", "teste",
    )
    simulacao = cli(storage, *comando, "--dry-run")
    assert simulacao.returncode == 0, simulacao.stderr
    assert "Pessoa Alfa" in simulacao.stdout
    assert storage.read_bytes() == original

    atribuicao = cli(storage, *comando)
    assert atribuicao.returncode == 0, atribuicao.stderr
    reaberto = cli(storage, "list", "--format", "json")
    assert reaberto.returncode == 0, reaberto.stderr
    assert json.loads(reaberto.stdout) == [{
        "codigo": "turno-teste", "pessoa": "Pessoa Alfa",
        "inicio": "2026-11-09T09:00:00", "fim": "2026-11-09T13:00:00",
    }]
    salvo = json.loads(storage.read_bytes())
    assert salvo["availability"] == json.loads(original)["availability"]


def test_disponibilidade_contigua_nao_cobre_lacuna_nem_combina_pessoas(tmp_path):
    storage = tmp_path / "escala.json"
    for nome, janelas in (
        ("Pessoa Alfa", [("08:00", "10:00"), ("10:01", "12:00")]),
        ("Pessoa Beta", [("10:00", "12:00")]),
    ):
        assert cli(storage, "add-member", nome).returncode == 0
        for start, end in janelas:
            result = cli(storage, "available", nome,
                         f"2026-11-09T{start}", f"2026-11-09T{end}")
            assert result.returncode == 0, result.stderr
    original = storage.read_bytes()
    for opcoes in ((), ("--dry-run",)):
        negado = cli(storage, "assign", "turno-teste",
                     "2026-11-09T09:00", "2026-11-09T11:00", *opcoes)
        assert negado.returncode == 2
        assert "não há pessoas disponíveis" in negado.stderr
        assert storage.read_bytes() == original


def test_lista_semanal_na_virada_do_ano_combina_codigo_e_json(tmp_path):
    storage = tmp_path / "semana.json"
    for code, person, day in [
        ("anterior", "Ana", "2026-12-27"),
        ("segunda", "Ana", "2026-12-28"),
        ("domingo", "Bruno", "2027-01-03"),
        ("seguinte", "Bruno", "2027-01-04"),
    ]:
        if day in ("2026-12-27", "2027-01-03"):
            assert cli(storage, "add-member", person).returncode == 0
        start, end = f"{day}T08:00", f"{day}T09:00"
        assert cli(storage, "available", person, start, end).returncode == 0
        assert cli(storage, "assign", code, start, end).returncode == 0
    before = storage.read_bytes()

    listing = cli(storage, "list", "--week", "2027-01-01")
    assert listing.returncode == 0, listing.stderr
    assert [line.split(" | ")[:2] for line in listing.stdout.splitlines()] == [
        ["segunda", "Ana"], ["domingo", "Bruno"],
    ]
    by_code = cli(storage, "list", "--week", "2027-01-01",
                  "--code", " DOMINGO ", "--format", "json")
    assert by_code.returncode == 0, by_code.stderr
    assert json.loads(by_code.stdout) == [
        {"codigo": "domingo", "pessoa": "Bruno",
         "inicio": "2027-01-03T08:00:00", "fim": "2027-01-03T09:00:00"},
    ]
    empty = cli(storage, "list", "--week", "2027-01-01",
                "--code", "seguinte", "--format", "json")
    assert empty.returncode == 0 and json.loads(empty.stdout) == []
    for options in (
        ("--week", "2027-02-30"),
        ("--day", "2027-01-03", "--week", "2027-01-01"),
    ):
        invalid = cli(storage, "list", *options)
        assert invalid.returncode == 2 and not invalid.stdout
    assert storage.read_bytes() == before


def test_member_json_is_filtered_sorted_and_read_only(tmp_path):
    storage = tmp_path / "agenda.json"
    for person in ("João", "Eva"):
        assert cli(storage, "add-member", person).returncode == 0
    for code, person, day, start, end in (
        ("tarde", "João", "2026-11-09", "14:00", "15:15"),
        ("manhã", "João", "2026-11-09", "09:00", "09:30"),
        ("outro", "Eva", "2026-11-09", "10:00", "12:00"),
        ("seguinte", "João", "2026-11-16", "08:00", "09:00"),
    ):
        assert cli(storage, "available", person, f"{day}T{start}", f"{day}T{end}").returncode == 0
        assigned = cli(storage, "assign", code, f"{day}T{start}", f"{day}T{end}")
        assert assigned.returncode == 0, assigned.stderr
    before = storage.read_bytes()

    result = cli(storage, "member", "JOÃO", "--week", "2026-11-11", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "turnos": 2, "horas": 1.75,
        "alocacoes": [
            {"codigo": "manhã", "pessoa": "João", "inicio": "2026-11-09T09:00:00",
             "fim": "2026-11-09T09:30:00"},
            {"codigo": "tarde", "pessoa": "João", "inicio": "2026-11-09T14:00:00",
             "fim": "2026-11-09T15:15:00"},
        ],
    }
    assert "João" in result.stdout
    empty = cli(storage, "member", "João", "--day", "2026-11-10", "--format", "json")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == {"turnos": 0, "horas": 0, "alocacoes": []}
    unknown = cli(storage, "member", "Pessoa ausente", "--format", "json")
    assert unknown.returncode == 2
    assert not unknown.stdout and "pessoa não cadastrada" in unknown.stderr

    default = cli(storage, "member", "João", "--day", "2026-11-09")
    explicit = cli(storage, "member", "João", "--day", "2026-11-09", "--format", "text")
    assert default.returncode == explicit.returncode == 0
    assert default.stdout == explicit.stdout
    assert default.stdout.startswith("Alocações: 2 | horas: 1.75\n")
    assert storage.read_bytes() == before


def test_daily_summary_json_is_read_only_and_aggregates_without_names(tmp_path):
    storage = tmp_path / "staff-summary.json"
    assert cli(storage, "add-member", "Pessoa Exemplo").returncode == 0
    for day, end in (("2026-11-09", "09:15"), ("2026-11-10", "10:00")):
        assert cli(storage, "available", "Pessoa Exemplo",
                   f"{day}T08:00", f"{day}T12:00").returncode == 0
        assert cli(storage, "assign", f"teste-{day}",
                   f"{day}T08:00", f"{day}T{end}").returncode == 0

    previous = storage.read_bytes()
    result = cli(storage, "summary", "2026-11-09", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == {
        "dia": "2026-11-09", "pessoas": 1, "turnos": 1,
        "horas": 1.25, "conflitos": 0,
    }
    empty = cli(storage, "summary", "2026-11-11", "--format", "json")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == {
        "dia": "2026-11-11", "pessoas": 0, "turnos": 0,
        "horas": 0, "conflitos": 0,
    }
    invalid = cli(storage, "summary", "2026-02-30", "--format", "json")
    assert invalid.returncode == 2
    assert invalid.stdout == ""
    assert invalid.stderr.startswith("Erro:")
    assert storage.read_bytes() == previous


def test_weekly_summary_uses_monday_to_sunday_across_years_without_names(tmp_path):
    storage = tmp_path / "staff-week-summary.json"
    assert cli(storage, "add-member", "Pessoa Exemplo").returncode == 0
    for day, end in (
        ("2026-12-27", "09:00"),
        ("2026-12-28", "09:15"),
        ("2027-01-03", "10:00"),
        ("2027-01-04", "11:00"),
    ):
        assert cli(storage, "available", "Pessoa Exemplo",
                   f"{day}T08:00", f"{day}T12:00").returncode == 0
        assert cli(storage, "assign", f"privado-{day}",
                   f"{day}T08:00", f"{day}T{end}").returncode == 0
    before = storage.read_bytes()

    result = cli(storage, "summary-week", "2027-01-01")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"dia": day, "pessoas": int(bool(hours)), "turnos": int(bool(hours)),
         "horas": hours, "conflitos": 0}
        for day, hours in (
            ("2026-12-28", 1.25), ("2026-12-29", 0), ("2026-12-30", 0),
            ("2026-12-31", 0), ("2027-01-01", 0), ("2027-01-02", 0),
            ("2027-01-03", 2),
        )
    ]
    assert "Pessoa Exemplo" not in result.stdout and "privado-" not in result.stdout
    assert storage.read_bytes() == before


def test_weekly_summary_validates_entire_week_and_does_not_create_file(tmp_path):
    storage = tmp_path / "missing.json"
    for day in ("2027-02-30", "20270101", "2027-W01-1", "9999-12-31"):
        invalid = cli(storage, "summary-week", day)
        assert invalid.returncode == 2
        assert invalid.stdout == "" and invalid.stderr.startswith("Erro:")
    empty = cli(storage, "summary-week", "0001-01-01")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == [
        {"dia": f"0001-01-0{day}", "pessoas": 0, "turnos": 0, "horas": 0, "conflitos": 0}
        for day in range(1, 8)
    ]
    assert not storage.exists()


def test_summary_range_includes_boundaries_and_empty_days_without_names(tmp_path):
    storage = tmp_path / "summary-range.json"
    assert cli(storage, "add-member", "Pessoa Exemplo").returncode == 0
    for day in ("2026-12-30", "2026-12-31", "2027-01-02", "2027-01-03"):
        assert cli(storage, "available", "Pessoa Exemplo",
                   f"{day}T08:00", f"{day}T12:00").returncode == 0
        assert cli(storage, "assign", f"privado-{day}",
                   f"{day}T08:00", f"{day}T09:30").returncode == 0
    original = storage.read_bytes()
    result = cli(storage, "summary-range", "2026-12-31", "2027-01-02")
    assert result.returncode == 0, result.stderr
    assert result.stderr == ""
    assert json.loads(result.stdout) == [
        {"dia": day, "pessoas": count, "turnos": count,
         "horas": hours, "conflitos": 0}
        for day, count, hours in (("2026-12-31", 1, 1.5), ("2027-01-01", 0, 0), ("2027-01-02", 1, 1.5))
    ]
    assert "Pessoa Exemplo" not in result.stdout and "privado-" not in result.stdout
    focused = cli(storage, "summary-range", "2026-12-31", "2027-01-02", "--only-scheduled")
    assert focused.returncode == 0, focused.stderr
    assert json.loads(focused.stdout) == [row for row in json.loads(result.stdout) if row["turnos"]]
    empty = cli(storage, "summary-range", "2027-01-01", "2027-01-01", "--only-scheduled")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == []
    assert storage.read_bytes() == original


def test_summary_range_validates_dates_and_31_day_limit(tmp_path):
    storage = tmp_path / "missing.json"
    for start, end in (("2027-02-30", "2027-03-04"), ("20270101", "2027-01-01"),
                       ("2027-01-02", "2027-01-01"), ("2027-01-01", "2027-02-01")):
        result = cli(storage, "summary-range", start, end)
        assert result.returncode == 2
        assert result.stdout == "" and result.stderr.startswith("Erro:")
    full = cli(storage, "summary-range", "2027-01-01", "2027-01-31")
    assert full.returncode == 0, full.stderr
    assert len(json.loads(full.stdout)) == 31
    single = cli(storage, "summary-range", "9999-12-31", "9999-12-31")
    assert single.returncode == 0, single.stderr
    assert [row["dia"] for row in json.loads(single.stdout)] == ["9999-12-31"]
    assert not storage.exists()


def test_availability_lists_declared_windows_chronologically_without_writing(tmp_path):
    storage = tmp_path / "availability.json"
    for name in ("Pessoa Alfa", "Pessoa Beta"):
        assert cli(storage, "add-member", name).returncode == 0
    for name, day, start, end in [
        ("Pessoa Alfa", "2027-01-02", "13:00", "15:00"),
        ("Pessoa Alfa", "2027-01-02", "08:00", "10:00"),
        ("Pessoa Beta", "2027-01-02", "09:00", "11:00"),
        ("Pessoa Alfa", "2027-01-01", "07:00", "09:00"),
        ("Pessoa Alfa", "2026-12-31", "10:00", "11:00"),
        ("Pessoa Alfa", "2027-01-04", "10:00", "11:00"),
    ]:
        assert cli(storage, "available", name, f"{day}T{start}", f"{day}T{end}").returncode == 0
    original = storage.read_bytes()
    result = cli(storage, "availability", " pessoa ALFA ", "--day", "2027-01-02")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"inicio": "2027-01-02T08:00:00", "fim": "2027-01-02T10:00:00"},
        {"inicio": "2027-01-02T13:00:00", "fim": "2027-01-02T15:00:00"},
    ]
    assert len(json.loads(cli(storage, "availability", "Pessoa Alfa").stdout)) == 5
    week = cli(storage, "availability", "Pessoa Alfa", "--week", "2027-01-01")
    assert week.returncode == 0, week.stderr
    assert [period["inicio"] for period in json.loads(week.stdout)] == [
        "2026-12-31T10:00:00", "2027-01-01T07:00:00",
        "2027-01-02T08:00:00", "2027-01-02T13:00:00",
    ]
    assert json.loads(cli(storage, "availability", "Pessoa Alfa", "--week", "2027-02-01").stdout) == []
    for flag, day, totals in (
        ("--week", "2027-01-01", {"janelas": 4, "segundos": 25200}),
        ("--day", "2027-01-02", {"janelas": 2, "segundos": 14400}),
        ("--day", "2027-01-03", {"janelas": 0, "segundos": 0}),
    ):
        result = cli(storage, "availability", "Pessoa Alfa", flag, day, "--totals-only")
        assert result.returncode == 0, result.stderr
        assert json.loads(result.stdout) == totals

    bad_week = cli(storage, "availability", "Pessoa Alfa", "--week", "20270101")
    assert bad_week.returncode == 2 and bad_week.stdout == ""
    ambiguous = cli(storage, "availability", "Pessoa Alfa", "--day", "2027-01-01", "--week", "2027-01-01")
    assert ambiguous.returncode == 2 and ambiguous.stdout == ""
    assert json.loads(cli(storage, "availability", "Pessoa Alfa", "--day", "2027-01-03").stdout) == []
    for flags in (("Fictício",), ("Pessoa Alfa", "--day", "20270102")):
        bad = cli(storage, "availability", *flags)
        assert bad.returncode == 2 and bad.stdout == ""
    assert storage.read_bytes() == original


def test_member_totals_omit_assignment_details_after_filter(tmp_path):
    storage = tmp_path / "staff.json"
    assert cli(storage, "add-member", "Pessoa Exemplo").returncode == 0
    assert cli(storage, "available", "Pessoa Exemplo",
               "2026-12-29T08:00", "2026-12-29T16:00").returncode == 0
    assert cli(storage, "assign", "demanda-ficticia", "2026-12-29T09:00",
               "2026-12-29T10:30").returncode == 0
    before = storage.read_bytes()
    options = ("member", "Pessoa Exemplo", "--totals-only")
    result = cli(storage, *options, "--week", "2027-01-01", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"turnos": 1, "horas": 1.5}
    text = cli(storage, *options)
    assert text.returncode == 0, text.stderr
    assert text.stdout.splitlines() == ["Alocações: 1 | horas: 1.50"]
    empty = cli(storage, *options, "--day", "2027-01-01", "--format", "json")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == {"turnos": 0, "horas": 0}
    assert storage.read_bytes() == before


def test_cancel_preview_does_not_change_schedule(tmp_path):
    storage = tmp_path / "preview.json"
    for person in ("Ana", "Bruno"):
        assert cli(storage, "add-member", person).returncode == 0
        assert cli(storage, "available", person, "2026-11-09T08:00", "2026-11-09T16:00").returncode == 0
    assert cli(storage, "assign", "suporte", "2026-11-09T09:00", "2026-11-09T11:00", "--slots", "2").returncode == 0
    before = storage.read_bytes()
    preview = cli(storage, "cancel", "suporte", "--dry-run")
    assert preview.returncode == 0, preview.stderr
    assert "2 " in preview.stdout and "Nada foi salvo." in preview.stdout
    assert storage.read_bytes() == before
    absent = cli(storage, "cancel", "inexistente", "--dry-run")
    assert absent.returncode == 2, absent.stderr
    assert not absent.stdout and "demanda não encontrada" in absent.stderr
    assert storage.read_bytes() == before
    assert cli(storage, "cancel", "suporte").returncode == 0
    assert json.loads(cli(storage, "list", "--format", "json").stdout) == []


def test_global_summary_accepts_large_valid_schedule(tmp_path):
    # 21 synthetic days × 100 distinct 1-hour slots: more than the legacy
    # conflict enumeration cap, but still comfortably within the JSON limit.
    from datetime import date, timedelta

    storage = tmp_path / "large.json"
    members = [{"name": f"Fixture-{i}", "weekly_hours": 40,
                "daily_hours": 8, "skills": []} for i in range(100)]
    availability = []
    allocations = []
    for offset in range(21):
        day = (date(2026, 12, 1) + timedelta(days=offset)).isoformat()
        for i, member in enumerate(members):
            name = member["name"]
            period = {"name": name, "start": f"{day}T08:00:00",
                      "end": f"{day}T09:00:00"}
            availability.append(period)
            allocations.append({**period, "code": f"fixture-{offset}-{i}"})
    original = json.dumps({"schema_version": 1, "members": members,
                           "availability": availability, "allocations": allocations}).encode()
    assert len(original) < 1_000_000
    storage.write_bytes(original)
    for args in (
        ("summary", "2026-12-01", "--format", "json"),
        ("summary-range", "2026-12-01", "2026-12-02"),
        ("summary-week", "2026-12-01"),
    ):
        result = cli(storage, *args)
        assert result.returncode == 0, result.stderr
        report = json.loads(result.stdout)
        reports = report if isinstance(report, list) else [report]
        assert all(row["conflitos"] == 0 for row in reports)
        selected = next(row for row in reports if row["dia"] == "2026-12-01")
        assert selected == {"dia": "2026-12-01", "pessoas": 100,
                            "turnos": 100, "horas": 100.0, "conflitos": 0}
        assert storage.read_bytes() == original


def test_free_availability_subtracts_allocations_without_writing(tmp_path):
    storage = tmp_path / "free.json"
    commands = [
        ("add-member", "Ficticio"),
        ("available", "Ficticio", "2026-12-31T08:00", "2026-12-31T12:00"),
        ("available", "Ficticio", "2026-12-31T12:00", "2026-12-31T16:00"),
        ("available", "Ficticio", "2027-01-02T08:00", "2027-01-02T09:00"),
        ("assign", "a", "2026-12-31T08:15", "2026-12-31T09:00"),
        ("assign", "b", "2026-12-31T11:30", "2026-12-31T12:30"),
        ("assign", "c", "2027-01-02T08:00", "2027-01-02T09:00"),
    ]
    for command in commands:
        result = cli(storage, *command)
        assert result.returncode == 0, result.stderr
    before = storage.read_bytes()
    result = cli(storage, "availability", "ficticio", "--week", "2027-01-01", "--free")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == [
        {"inicio": "2026-12-31T08:00:00", "fim": "2026-12-31T08:15:00"},
        {"inicio": "2026-12-31T09:00:00", "fim": "2026-12-31T11:30:00"},
        {"inicio": "2026-12-31T12:30:00", "fim": "2026-12-31T16:00:00"},
    ]
    totals = cli(storage, "availability", "Ficticio", "--free", "--totals-only")
    assert json.loads(totals.stdout) == {"janelas": 3, "segundos": 22500.0}
    empty = cli(storage, "availability", "Ficticio", "--free", "--day", "2027-01-02")
    assert json.loads(empty.stdout) == []
    declared = cli(storage, "availability", "Ficticio", "--totals-only")
    assert json.loads(declared.stdout) == {"janelas": 3, "segundos": 32400.0}
    assert storage.read_bytes() == before


def test_free_availability_empty_and_cancel(tmp_path):
    storage = tmp_path / "cancel-free.json"
    for command in (
        ("add-member", "Ficticio"),
        ("available", "Ficticio", "2027-01-02T08:00", "2027-01-02T09:00"),
        ("assign", "a", "2027-01-02T08:00", "2027-01-02T09:00"),
    ):
        assert cli(storage, *command).returncode == 0
    assert json.loads(cli(storage, "availability", "Ficticio", "--free").stdout) == []
    assert cli(storage, "cancel", "a").returncode == 0
    before = storage.read_bytes()
    result = cli(storage, "availability", "Ficticio", "--free", "--totals-only")
    assert json.loads(result.stdout) == {"janelas": 1, "segundos": 3600.0}
    assert cli(storage, "availability", "Desconhecido", "--free").returncode == 2
    assert cli(storage, "availability", "Ficticio", "--free", "--day", "20270102").returncode == 2
    assert storage.read_bytes() == before


def test_list_totals_only_filters_without_exposing_identity(tmp_path):
    storage = tmp_path / "staff.json"
    assert cli(storage, "add-member", "FICTICIO_PRIVADO").returncode == 0
    for day, code in (("2026-12-31", "CODIGO_PRIVADO"), ("2027-01-04", "OUTRO_PRIVADO")):
        assert cli(storage, "available", "FICTICIO_PRIVADO", day + "T08:00", day + "T16:00").returncode == 0
        assert cli(storage, "assign", code, day + "T09:00", day + "T11:30").returncode == 0
    before = storage.read_bytes()
    report = cli(storage, "list", "--week", "2027-01-01", "--code", "codigo_privado",
                 "--totals-only", "--format", "json")
    assert report.returncode == 0, report.stderr
    assert json.loads(report.stdout) == {"turnos": 1, "horas": 2.5}
    assert "PRIVADO" not in report.stdout and "09:00" not in report.stdout
    empty = cli(storage, "list", "--day", "2027-01-05", "--totals-only", "--format", "json")
    assert json.loads(empty.stdout) == {"turnos": 0, "horas": 0}
    report = cli(storage, "list", "--totals-only")
    assert report.returncode == 0
    assert report.stdout.strip() == "Alocações: 2 | horas: 5.00"
    assert "PRIVADO" not in report.stdout
    assert storage.read_bytes() == before

def test_summary_range_totals_only_private_and_exact(tmp_path):
    storage = tmp_path / "private-range.json"
    assert cli(storage, "add-member", "Pessoa Ficticia").returncode == 0
    for day in ("2026-12-30", "2026-12-31", "2027-01-02"):
        assert cli(storage, "available", "Pessoa Ficticia",
                   f"{day}T08:00", f"{day}T12:00").returncode == 0
        assert cli(storage, "assign", f"privado-{day}",
                   f"{day}T08:00", f"{day}T08:31").returncode == 0
    original = storage.read_bytes()
    result = cli(storage, "summary-range", "2026-12-31", "2027-01-02", "--totals-only")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"dias": 3, "dias_com_turnos": 2,
                                        "turnos": 2, "segundos": 3720}
    assert "Pessoa Ficticia" not in result.stdout and "privado-" not in result.stdout
    assert "2027-01" not in result.stdout
    assert storage.read_bytes() == original
    empty = cli(storage, "summary-range", "2027-01-01", "2027-01-01", "--totals-only")
    assert empty.returncode == 0, empty.stderr
    assert json.loads(empty.stdout) == {"dias": 1, "dias_com_turnos": 0,
                                       "turnos": 0, "segundos": 0}
    conflict = cli(storage, "summary-range", "2027-01-01", "2027-01-01",
                   "--totals-only", "--only-scheduled")
    assert conflict.returncode == 2 and conflict.stdout == ""

def test_range_coverage_uses_union_and_preserves_snapshot(tmp_path):
    storage = tmp_path / "coverage.json"
    for name in ("Pessoa Alfa", "Pessoa Beta"):
        assert cli(storage, "add-member", name).returncode == 0
        for day in ("2026-12-31", "2027-01-02"):
            assert cli(storage, "available", name, f"{day}T08:00", f"{day}T16:00").returncode == 0
    for code, start, end, slots in (
        ("confidencial-1", "2026-12-31T08:00", "2026-12-31T10:00", "2"),
        ("confidencial-2", "2026-12-31T10:00", "2026-12-31T11:00", "1"),
        ("confidencial-3", "2027-01-02T09:00", "2027-01-02T10:00", "1"),
        ("confidencial-4", "2027-01-02T11:00", "2027-01-02T12:00", "1"),
    ):
        assert cli(storage, "assign", code, start, end, "--slots", slots).returncode == 0
    original = storage.read_bytes()
    result = cli(storage, "summary-range", "2026-12-31", "2027-01-02", "--coverage-only")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "dias": 3, "dias_com_turnos": 2, "turnos": 5,
        "segundos_alocados": 25200, "segundos_cobertos": 18000,
        "segundos_sobrepostos": 7200,
    }
    assert "Pessoa" not in result.stdout and "confidencial" not in result.stdout
    assert "2027-01" not in result.stdout
    assert storage.read_bytes() == original
    empty = cli(storage, "summary-range", "2027-01-01", "2027-01-01", "--coverage-only")
    assert json.loads(empty.stdout) == {
        "dias": 1, "dias_com_turnos": 0, "turnos": 0,
        "segundos_alocados": 0, "segundos_cobertos": 0, "segundos_sobrepostos": 0,
    }
    for flag in ("--totals-only", "--only-scheduled"):
        conflict = cli(storage, "summary-range", "2027-01-01", "2027-01-01", "--coverage-only", flag)
        assert conflict.returncode == 2 and conflict.stdout == ""


def test_range_coverage_partial_nested_and_fractional_intervals(tmp_path):
    storage = tmp_path / "coverage-partial.json"
    for name in ("A", "B", "C"):
        assert cli(storage, "add-member", name).returncode == 0
        assert cli(storage, "available", name, "2027-01-02T08:00", "2027-01-02T16:00").returncode == 0
    for code, start, end in (
        ("x", "08:00:00.100000", "10:00:00.200000"),
        ("y", "08:30:00", "09:30:00"),
        ("z", "09:00:00", "11:00:00.300000"),
    ):
        assert cli(storage, "assign", code, f"2027-01-02T{start}", f"2027-01-02T{end}").returncode == 0
    result = cli(storage, "summary-range", "2027-01-02", "2027-01-02", "--coverage-only")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "dias": 1, "dias_com_turnos": 1, "turnos": 3,
        "segundos_alocados": 18000.4, "segundos_cobertos": 10800.2,
        "segundos_sobrepostos": 7200.2,
    }

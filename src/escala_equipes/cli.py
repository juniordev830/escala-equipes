"""Local command-line interface for team scheduling.

Commands write only to the explicitly supplied local JSON file. No network
services are contacted. Demonstration data should never contain real staff PII.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sys

from .planning import (
    Alocacao, Demanda, Disponibilidade, Membro,
)
from .storage import backup_schedule, load_schedule, update_schedule, verify_schedule


def _print_text(message: str, *, error: bool = False) -> None:
    stream = sys.stderr if error else sys.stdout
    if stream.encoding:
        message = message.encode(stream.encoding, "backslashreplace").decode(stream.encoding)
    print(message, file=stream)


def _print_json(payload: object) -> None:
    message = json.dumps(payload, ensure_ascii=False)
    if sys.stdout.encoding:
        try:
            message.encode(sys.stdout.encoding)
        except UnicodeEncodeError:
            # Text escapes such as \xNN are invalid in JSON.
            message = json.dumps(payload, ensure_ascii=True)
    print(message)


def _allocation_data(item: Alocacao) -> dict[str, str]:
    return {"codigo": item.codigo, "pessoa": item.pessoa,
            "inicio": item.inicio.isoformat(), "fim": item.fim.isoformat()}


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="escala-equipes",
        description="Planejador local de turnos, habilidades e disponibilidade.",
    )
    root.add_argument(
        "--file", type=Path, default=None,
        help="caminho do JSON local (opcional)",
    )
    actions = root.add_subparsers(dest="command")

    member = actions.add_parser("add-member", help="cadastrar colaborador fictício")
    member.add_argument("name")
    member.add_argument("--week", type=int, default=40)
    member.add_argument("--day", type=int, default=8)
    member.add_argument("--skills", default="",
                        help="habilidades separadas por vírgula")

    availability = actions.add_parser("available", help="informar disponibilidade")
    availability.add_argument("name")
    availability.add_argument("start", help="AAAA-MM-DDTHH:MM")
    availability.add_argument("end", help="AAAA-MM-DDTHH:MM")

    availability_query = actions.add_parser(
        "availability", help="consultar janelas declaradas de um membro em JSON",
    )
    availability_query.add_argument("name")
    availability_query.add_argument("--totals-only", action="store_true",
                                    help="mostrar só quantidade e duração total das janelas")
    availability_query.add_argument("--free", action="store_true",
                                    help="descontar alocações das janelas declaradas")
    availability_period = availability_query.add_mutually_exclusive_group()
    availability_period.add_argument("--day", help="filtrar pelo dia AAAA-MM-DD")
    availability_period.add_argument("--week", help="filtrar pela semana ISO que contém AAAA-MM-DD")

    assignment = actions.add_parser("assign", help="alocar vagas para uma demanda")
    assignment.add_argument("code")
    assignment.add_argument("start", help="AAAA-MM-DDTHH:MM")
    assignment.add_argument("end", help="AAAA-MM-DDTHH:MM")
    assignment.add_argument("--slots", type=int, default=1)
    assignment.add_argument("--skill", default="")
    assignment.add_argument("--dry-run", action="store_true",
                            help="simular seleção sem salvar ou reservar colaboradores")

    cancel = actions.add_parser("cancel", help="cancelar toda uma demanda")
    cancel.add_argument("code")
    cancel.add_argument("--dry-run", action="store_true",
                        help="mostrar quantas vagas seriam canceladas sem gravar")

    listing = actions.add_parser("list", help="mostrar escala e responsáveis")
    list_period = listing.add_mutually_exclusive_group()
    list_period.add_argument("--day", help="filtrar por dia AAAA-MM-DD")
    list_period.add_argument("--week",
                             help="filtrar pela semana ISO que contém AAAA-MM-DD")
    listing.add_argument("--code", help="filtrar pelo código da demanda")
    listing.add_argument("--totals-only", action="store_true",
                         help="mostrar só quantidade e horas das alocações filtradas")
    listing.add_argument("--format", choices=("text", "json"), default="text",
                         help="formato da saída (padrão: text)")

    member_schedule = actions.add_parser("member", help="consultar escala de um colaborador")
    member_schedule.add_argument("name")
    period = member_schedule.add_mutually_exclusive_group()
    period.add_argument("--day", default=None, help="filtrar por dia AAAA-MM-DD")
    period.add_argument("--week", default=None,
                        help="filtrar pela semana ISO (segunda a domingo) que contém AAAA-MM-DD")

    member_schedule.add_argument("--totals-only", action="store_true",
                                 help="mostrar só turnos e horas, sem detalhes das alocações")
    member_schedule.add_argument("--format", choices=("text", "json"), default="text",
                                 help="formato da saída (padrão: text)")

    summary = actions.add_parser("summary", help="resumo de turnos do dia")
    summary.add_argument("day", help="AAAA-MM-DD")
    summary.add_argument("--format", choices=("text", "json"), default="text",
                         help="formato da saída (padrão: text)")
    summary_week = actions.add_parser("summary-week", help="resumo em JSON dos sete dias da semana ISO")
    summary_week.add_argument("day", help="AAAA-MM-DD")
    summary_range = actions.add_parser("summary-range", help="resumo em JSON de até 31 dias consecutivos")
    summary_range.add_argument("start", help="dia inicial inclusive (AAAA-MM-DD)")
    summary_range.add_argument("end", help="dia final inclusive (AAAA-MM-DD)")
    range_mode = summary_range.add_mutually_exclusive_group()
    range_mode.add_argument("--only-scheduled", action="store_true",
                            help="omitir dias sem alocações")
    range_mode.add_argument("--totals-only", action="store_true",
                            help="mostrar só totais do período, sem datas individuais")
    range_mode.add_argument("--coverage-only", action="store_true",
                            help="mostrar apenas cobertura temporal agregada")
    backup = actions.add_parser("backup", help="copiar snapshot validado para arquivo novo")
    backup.add_argument("destination", type=Path)
    verify = actions.add_parser("verify", help="validar snapshot existente sem criar ou alterar arquivos")
    verify.add_argument("--strict-schema", action="store_true",
                        help="recusar campos desconhecidos, como nas alterações")
    return root


def _calendar_date(value: str) -> date:
    parsed = date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("informe a data no formato AAAA-MM-DD")
    return parsed


def run(argv: list[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    if args.command is None:
        root.print_help()
        return 0

    try:
        if args.command == "backup":
            backup_schedule(args.destination, args.file)
            _print_text("Backup validado; origem preservada.")
        elif args.command == "verify":
            verify_schedule(args.file, strict_schema=args.strict_schema)
            _print_text("Escala validada; nenhum arquivo criado ou alterado.")
        elif args.command == "add-member":
            skills = tuple(
                skill.strip() for skill in args.skills.split(",") if skill.strip()
            )
            item = Membro(args.name, args.week, args.day, skills)
            update_schedule(lambda planner: planner.adicionar_membro(item), args.file)
            _print_text(f"Membro cadastrado: {args.name}")
        elif args.command == "available":
            item = Disponibilidade(
                args.name, datetime.fromisoformat(args.start), datetime.fromisoformat(args.end),
            )
            update_schedule(lambda planner: planner.informar_disponibilidade(item), args.file)
            _print_text(f"Disponibilidade registrada: {args.name}")
        elif args.command == "assign":
            demand = Demanda(
                args.code, datetime.fromisoformat(args.start),
                datetime.fromisoformat(args.end),
                args.slots, args.skill,
            )
            if args.dry_run:
                chosen = load_schedule(args.file).simular(demand)
                _print_text("Simulação: nenhuma alocação foi salva.")
            else:
                chosen = update_schedule(lambda planner: planner.alocar(demand), args.file)
            _print_text(f"Demanda {args.code}: {len(chosen)} pessoa(s) alocada(s)")
            for item in chosen:
                _print_text(f"  {item.pessoa} | {item.inicio.isoformat()} | {item.fim.isoformat()}")
        elif args.command == "cancel":
            if args.dry_run:
                amount = load_schedule(args.file).cancelar(args.code)
                _print_text(f"Demanda {args.code}: {amount} alocação(ões) seriam canceladas. Nada foi salvo.")
            else:
                amount = update_schedule(lambda planner: planner.cancelar(args.code), args.file)
                _print_text(f"Demanda {args.code}: {amount} alocação(ões) cancelada(s)")
        elif args.command == "list":
            planner = load_schedule(args.file)
            dia = date.fromisoformat(args.day) if args.day is not None else None
            semana = date.fromisoformat(args.week) if args.week is not None else None
            alocacoes = planner.consultar_alocacoes(dia=dia, codigo=args.code, semana=semana)
            if args.totals_only:
                duration = sum((item.fim - item.inicio for item in alocacoes), timedelta())
                hours = duration.total_seconds() / 3600
                if args.format == "json":
                    _print_json({"turnos": len(alocacoes), "horas": hours})
                else:
                    _print_text(f"Alocações: {len(alocacoes)} | horas: {hours:.2f}")
                return 0
            if args.format == "json":
                _print_json([
                    _allocation_data(item) for item in alocacoes
                ])
                return 0
            if not alocacoes:
                _print_text("Nenhuma alocação encontrada.")
            for item in alocacoes:
                _print_text(
                    f"{item.codigo} | {item.pessoa} | "
                    f"{item.inicio.isoformat()} até {item.fim.isoformat()}"
                )
        elif args.command == "member":
            planner = load_schedule(args.file)
            selected_day = date.fromisoformat(args.day) if args.day is not None else None
            selected_week = date.fromisoformat(args.week) if args.week is not None else None
            allocations = planner.agenda_membro(args.name, selected_day, selected_week)
            hours = sum((a.fim - a.inicio).total_seconds() / 3600 for a in allocations)
            if args.format == "json":
                _print_json({
                    "turnos": len(allocations),
                    "horas": hours,
                    **({"alocacoes": [_allocation_data(item) for item in allocations]}
                       if not args.totals_only else {}),
                })
                return 0
            _print_text(f"Alocações: {len(allocations)} | horas: {hours:.2f}")
            for item in (() if args.totals_only else allocations):
                _print_text(f"{item.codigo} | {item.inicio.isoformat()} até {item.fim.isoformat()}")
        elif args.command == "availability":
            selected_day = _calendar_date(args.day) if args.day is not None else None
            selected_week = _calendar_date(args.week) if args.week is not None else None
            planner = load_schedule(args.file)
            if args.free:
                intervals = planner.janelas_livres(args.name, selected_day, semana=selected_week)
            else:
                intervals = tuple(
                    (period.inicio, period.fim)
                    for period in planner.disponibilidade_membro(
                        args.name, selected_day, semana=selected_week)
                )
            if args.totals_only:
                duration = sum((end - start for start, end in intervals), timedelta())
                _print_json({"janelas": len(intervals), "segundos": duration.total_seconds()})
                return 0
            _print_json([
                {"inicio": start.isoformat(), "fim": end.isoformat()}
                for start, end in intervals
            ])
        elif args.command == "summary":
            planner = load_schedule(args.file)
            report = planner.resumo(date.fromisoformat(args.day))
            if args.format == "json":
                _print_json(report)
                return 0
            for key in ("dia", "pessoas", "turnos", "horas", "conflitos"):
                _print_text(f"{key}: {report[key]}")
        elif args.command == "summary-week":
            selected_day = _calendar_date(args.day)
            monday = selected_day.toordinal() - selected_day.weekday()
            if monday + 6 > date.max.toordinal():
                raise ValueError("a semana ISO precisa ter sete datas válidas")
            planner = load_schedule(args.file)
            _print_json([planner.resumo(date.fromordinal(monday + offset)) for offset in range(7)])
        elif args.command == "summary-range":
            start = _calendar_date(args.start).toordinal()
            end = _calendar_date(args.end).toordinal()
            if not 1 <= end - start + 1 <= 31:
                raise ValueError("informe um período de 1 a 31 dias, em ordem cronológica")
            planner = load_schedule(args.file)
            if args.coverage_only:
                items = [item for item in planner.consultar_alocacoes()
                         if start <= item.inicio.date().toordinal() <= end]
                allocated = sum((item.fim - item.inicio for item in items), timedelta())
                covered = timedelta()
                previous_end = None
                for item in sorted(items, key=lambda item: (item.inicio, item.fim)):
                    # Adjacent/overlapping intervals contribute only uncovered time.
                    if previous_end is None or item.inicio >= previous_end:
                        covered += item.fim - item.inicio
                    elif item.fim > previous_end:
                        covered += item.fim - previous_end
                    previous_end = max(previous_end, item.fim) if previous_end else item.fim
                _print_json({"dias": end - start + 1,
                             "dias_com_turnos": len({item.inicio.date() for item in items}),
                             "turnos": len(items),
                             "segundos_alocados": allocated.total_seconds(),
                             "segundos_cobertos": covered.total_seconds(),
                             "segundos_sobrepostos": (allocated - covered).total_seconds()})
                return 0
            if args.totals_only:
                # Compute duration directly rather than summing rounded daily hours.
                items = (item for item in planner.consultar_alocacoes()
                         if start <= item.inicio.date().toordinal() <= end)
                days = set()
                duration = timedelta()
                count = 0
                for item in items:
                    days.add(item.inicio.date())
                    duration += item.fim - item.inicio
                    count += 1
                _print_json({"dias": end - start + 1, "dias_com_turnos": len(days),
                             "turnos": count, "segundos": duration.total_seconds()})
                return 0
            reports = (planner.resumo(date.fromordinal(day)) for day in range(start, end + 1))
            _print_json([report for report in reports if not args.only_scheduled or report["turnos"]])
        return 0
    except TimeoutError:
        _print_text("Erro: escala ocupada; tente novamente", error=True)
        return 2
    except OSError:
        _print_text("Erro: falha de acesso a arquivo; confira caminho e permissões", error=True)
        return 2
    except (ValueError, KeyError) as error:
        _print_text(f"Erro: {error}", error=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())

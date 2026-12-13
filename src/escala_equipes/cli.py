"""Local command-line interface for team scheduling.

Commands write only to the explicitly supplied local JSON file. No network
services are contacted. Demonstration data should never contain real staff PII.
"""
from __future__ import annotations

import argparse
from datetime import date, datetime
import json
from pathlib import Path
import sys

from .planning import (
    Alocacao, Demanda, Disponibilidade, Membro,
)
from .storage import load_schedule, update_schedule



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

    listing = actions.add_parser("list", help="mostrar escala e responsáveis")
    list_period = listing.add_mutually_exclusive_group()
    list_period.add_argument("--day", help="filtrar por dia AAAA-MM-DD")
    list_period.add_argument("--week",
                             help="filtrar pela semana ISO que contém AAAA-MM-DD")
    listing.add_argument("--code", help="filtrar pelo código da demanda")
    listing.add_argument("--format", choices=("text", "json"), default="text",
                         help="formato da saída (padrão: text)")

    member_schedule = actions.add_parser("member", help="consultar escala de um colaborador")
    member_schedule.add_argument("name")
    period = member_schedule.add_mutually_exclusive_group()
    period.add_argument("--day", default=None, help="filtrar por dia AAAA-MM-DD")
    period.add_argument("--week", default=None,
                        help="filtrar pela semana ISO (segunda a domingo) que contém AAAA-MM-DD")

    member_schedule.add_argument("--format", choices=("text", "json"), default="text",
                                 help="formato da saída (padrão: text)")

    summary = actions.add_parser("summary", help="resumo de turnos do dia")
    summary.add_argument("day", help="AAAA-MM-DD")
    summary.add_argument("--format", choices=("text", "json"), default="text",
                         help="formato da saída (padrão: text)")
    return root


def run(argv: list[str] | None = None) -> int:
    root = parser()
    args = root.parse_args(argv)
    if args.command is None:
        root.print_help()
        return 0

    try:
        if args.command == "add-member":
            skills = tuple(
                skill.strip() for skill in args.skills.split(",") if skill.strip()
            )
            item = Membro(args.name, args.week, args.day, skills)
            update_schedule(lambda planner: planner.adicionar_membro(item), args.file)
            print(f"Membro cadastrado: {args.name}")
        elif args.command == "available":
            item = Disponibilidade(
                args.name, datetime.fromisoformat(args.start), datetime.fromisoformat(args.end),
            )
            update_schedule(lambda planner: planner.informar_disponibilidade(item), args.file)
            print(f"Disponibilidade registrada: {args.name}")
        elif args.command == "assign":
            demand = Demanda(
                args.code, datetime.fromisoformat(args.start),
                datetime.fromisoformat(args.end),
                args.slots, args.skill,
            )
            if args.dry_run:
                chosen = load_schedule(args.file).simular(demand)
                print("Simulação: nenhuma alocação foi salva.")
            else:
                chosen = update_schedule(lambda planner: planner.alocar(demand), args.file)
            print(f"Demanda {args.code}: {len(chosen)} pessoa(s) alocada(s)")
            for item in chosen:
                print(f"  {item.pessoa} | {item.inicio.isoformat()} | {item.fim.isoformat()}")
        elif args.command == "cancel":
            amount = update_schedule(lambda planner: planner.cancelar(args.code), args.file)
            print(f"Demanda {args.code}: {amount} alocação(ões) cancelada(s)")
        elif args.command == "list":
            planner = load_schedule(args.file)
            dia = date.fromisoformat(args.day) if args.day is not None else None
            semana = date.fromisoformat(args.week) if args.week is not None else None
            alocacoes = planner.consultar_alocacoes(dia=dia, codigo=args.code, semana=semana)
            if args.format == "json":
                print(json.dumps([
                    _allocation_data(item) for item in alocacoes
                ], ensure_ascii=False))
                return 0
            if not alocacoes:
                print("Nenhuma alocação encontrada.")
            for item in alocacoes:
                print(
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
                print(json.dumps({
                    "turnos": len(allocations),
                    "horas": hours,
                    "alocacoes": [_allocation_data(item) for item in allocations],
                }, ensure_ascii=False))
                return 0
            print(f"Alocações: {len(allocations)} | horas: {hours:.2f}")
            for item in allocations:
                print(f"{item.codigo} | {item.inicio.isoformat()} até {item.fim.isoformat()}")
        elif args.command == "summary":
            planner = load_schedule(args.file)
            report = planner.resumo(date.fromisoformat(args.day))
            if args.format == "json":
                print(json.dumps(report, ensure_ascii=False))
                return 0
            for key in ("dia", "pessoas", "turnos", "horas", "conflitos"):
                print(f"{key}: {report[key]}")
        return 0
    except (ValueError, KeyError, OSError) as error:
        print(f"Erro: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(run())

"""Deterministic staff scheduling with availability, skills and hour limits.

The original Turno / detectar_conflitos API remains untouched. This module
models staffing requests and guarantees atomic assignments for each request.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterable

from .core import Turno, detectar_conflitos

_MAX_VAGAS = 20


def _name(value: str, label: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 80:
        raise ValueError(f"{label} deve conter 1 a 80 caracteres")
    if any(ord(ch) < 32 or ord(ch) == 127 or
           0x202A <= ord(ch) <= 0x202E or
           0x2066 <= ord(ch) <= 0x2069 for ch in value):
        raise ValueError(f"{label} contém caracteres de controle")
    return value.strip()


def _interval(start: datetime, end: datetime) -> None:
    if not isinstance(start, datetime) or not isinstance(end, datetime):
        raise ValueError("início e fim devem ser datas e horas")
    if start.tzinfo is not None or end.tzinfo is not None:
        raise ValueError("datas do planejador devem ser locais e sem fuso")
    if start.date() != end.date() or end <= start:
        raise ValueError("turno deve começar e terminar no mesmo dia")
    duration = end - start
    if duration < timedelta(minutes=30) or duration > timedelta(hours=12):
        raise ValueError("duração deve ser entre 30 minutos e 12 horas")


@dataclass(frozen=True, slots=True)
class Membro:
    nome: str
    horas_semana: int = 40
    horas_dia: int = 8
    habilidades: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "nome", _name(self.nome, "nome"))
        if type(self.horas_semana) is not int or not 1 <= self.horas_semana <= 60:
            raise ValueError("horas semanais devem estar entre 1 e 60")
        if type(self.horas_dia) is not int or not 1 <= self.horas_dia <= 12:
            raise ValueError("horas diárias devem estar entre 1 e 12")
        if self.horas_dia > self.horas_semana:
            raise ValueError("limite diário deve ser menor ou igual ao semanal")
        if not isinstance(self.habilidades, tuple) or len(self.habilidades) > 20:
            raise ValueError("habilidades devem ser uma tupla de até 20 itens")
        keys = tuple(_name(x, "habilidade").casefold() for x in self.habilidades)
        if len(set(keys)) != len(keys):
            raise ValueError("habilidades duplicadas")
        object.__setattr__(self, "habilidades", keys)


@dataclass(frozen=True, slots=True)
class Disponibilidade:
    pessoa: str
    inicio: datetime
    fim: datetime

    def __post_init__(self) -> None:
        object.__setattr__(self, "pessoa", _name(self.pessoa, "pessoa"))
        _interval(self.inicio, self.fim)


@dataclass(frozen=True, slots=True)
class Demanda:
    codigo: str
    inicio: datetime
    fim: datetime
    vagas: int = 1
    habilidade: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "codigo", _name(self.codigo, "código"))
        _interval(self.inicio, self.fim)
        if type(self.vagas) is not int or not 1 <= self.vagas <= _MAX_VAGAS:
            raise ValueError(f"vagas devem estar entre 1 e {_MAX_VAGAS}")
        if self.habilidade:
            object.__setattr__(self, "habilidade", _name(self.habilidade, "habilidade").casefold())


@dataclass(frozen=True, slots=True)
class Alocacao:
    codigo: str
    pessoa: str
    inicio: datetime
    fim: datetime


class Escalador:
    def __init__(self) -> None:
        self._membros: dict[str, Membro] = {}
        self._disponibilidades: list[Disponibilidade] = []
        self._alocacoes: list[Alocacao] = []

    @property
    def membros(self) -> tuple[Membro, ...]:
        return tuple(sorted(self._membros.values(), key=lambda m: m.nome.casefold()))

    @property
    def disponibilidades(self) -> tuple[Disponibilidade, ...]:
        return tuple(self._disponibilidades)

    @property
    def alocacoes(self) -> tuple[Alocacao, ...]:
        return tuple(sorted(self._alocacoes, key=lambda a: (a.inicio, a.pessoa.casefold())))

    def adicionar_membro(self, membro: Membro) -> None:
        if not isinstance(membro, Membro):
            raise ValueError("membro inválido")
        key = membro.nome.casefold()
        if key in self._membros:
            raise ValueError("pessoa já cadastrada")
        if len(self._membros) >= 500:
            raise ValueError("limite de 500 pessoas")
        self._membros[key] = membro

    def informar_disponibilidade(self, periodo: Disponibilidade) -> None:
        if not isinstance(periodo, Disponibilidade):
            raise ValueError("disponibilidade inválida")
        key = periodo.pessoa.casefold()
        if key not in self._membros:
            raise KeyError("pessoa não cadastrada")
        if len(self._disponibilidades) >= 10000:
            raise ValueError("limite de disponibilidades")
        if any(p.pessoa.casefold() == key and
               p.inicio < periodo.fim and periodo.inicio < p.fim
               for p in self._disponibilidades):
            raise ValueError("disponibilidade sobreposta")
        self._disponibilidades.append(periodo)

    def _carga(self, pessoa: str, dia: date) -> tuple[timedelta, timedelta]:
        chave = pessoa.casefold()
        semana = dia.isocalendar()[:2]
        diarios = semanais = timedelta()
        for item in self._alocacoes:
            if item.pessoa.casefold() != chave:
                continue
            data = item.inicio.date()
            duracao = item.fim - item.inicio
            if data == dia:
                diarios += duracao
            if data.isocalendar()[:2] == semana:
                semanais += duracao
        return diarios, semanais

    def _cobre_disponibilidade(self, pessoa: str, demanda: Demanda) -> bool:
        relevantes = sorted(
            (
                periodo for periodo in self._disponibilidades
                if periodo.pessoa.casefold() == pessoa
                and periodo.fim > demanda.inicio and periodo.inicio < demanda.fim
            ),
            key=lambda periodo: periodo.inicio,
        )
        fim_coberto = demanda.inicio
        for periodo in relevantes:
            if periodo.inicio > fim_coberto:
                break
            fim_coberto = max(fim_coberto, periodo.fim)
            if fim_coberto >= demanda.fim:
                return True
        return False

    def _pode_alocar(self, membro: Membro, demanda: Demanda) -> bool:
        key = membro.nome.casefold()
        if demanda.habilidade and demanda.habilidade not in membro.habilidades:
            return False
        if not self._cobre_disponibilidade(key, demanda):
            return False
        if any(
            a.pessoa.casefold() == key and
            a.inicio < demanda.fim and demanda.inicio < a.fim
            for a in self._alocacoes
        ):
            return False
        diarias, semanais = self._carga(membro.nome, demanda.inicio.date())
        duracao = demanda.fim - demanda.inicio
        return (
            diarias + duracao <= timedelta(hours=membro.horas_dia) and
            semanais + duracao <= timedelta(hours=membro.horas_semana)
        )

    def simular(self, demanda: Demanda) -> tuple[Alocacao, ...]:
        """Prever a seleção atual, sem reservar pessoas nem alterar a escala."""
        if not isinstance(demanda, Demanda):
            raise ValueError("demanda inválida")
        if any(a.codigo.casefold() == demanda.codigo.casefold() for a in self._alocacoes):
            raise ValueError("código de demanda já cadastrado")
        disponiveis = [m for m in self._membros.values() if self._pode_alocar(m, demanda)]
        # Least weekly hours first, then stable lexical order.
        disponiveis.sort(key=lambda m: (
            self._carga(m.nome, demanda.inicio.date())[1],
            m.nome.casefold(),
        ))
        if len(disponiveis) < demanda.vagas:
            raise ValueError("não há pessoas disponíveis para todas as vagas")
        selecionadas = tuple(
            Alocacao(demanda.codigo, m.nome, demanda.inicio, demanda.fim)
            for m in disponiveis[:demanda.vagas]
        )
        return selecionadas

    def alocar(self, demanda: Demanda) -> tuple[Alocacao, ...]:
        selecionadas = self.simular(demanda)
        # Atomic: no partial allocations on failure; recompute against current state.
        self._alocacoes.extend(selecionadas)
        return selecionadas

    def restaurar_alocacao(self, alocacao: Alocacao) -> None:
        """Validate one saved allocation and append it without recomputing staffing."""
        if not isinstance(alocacao, Alocacao):
            raise ValueError("alocação inválida")
        demanda = Demanda(alocacao.codigo, alocacao.inicio, alocacao.fim)
        membro = self._membros.get(alocacao.pessoa.casefold())
        if membro is None:
            raise ValueError("alocação contém pessoa desconhecida")
        codigo = demanda.codigo.casefold()
        grupo = [a for a in self._alocacoes if a.codigo.casefold() == codigo]
        if any(a.pessoa.casefold() == membro.nome.casefold() for a in grupo):
            raise ValueError("alocação duplicada")
        if any(a.inicio != demanda.inicio or a.fim != demanda.fim for a in grupo):
            raise ValueError("alocações da mesma demanda devem ter horários iguais")
        if len(grupo) >= _MAX_VAGAS:
            raise ValueError(f"demanda salva excede {_MAX_VAGAS} vagas")
        if not self._pode_alocar(membro, demanda):
            raise ValueError("alocação salva viola horários ou limites")
        self._alocacoes.append(Alocacao(
            demanda.codigo, membro.nome, demanda.inicio, demanda.fim,
        ))

    def cancelar(self, codigo: str) -> int:
        codigo = _name(codigo, "código").casefold()
        removidas = sum(a.codigo.casefold() == codigo for a in self._alocacoes)
        if removidas == 0:
            raise KeyError("demanda não encontrada")
        self._alocacoes = [
            item for item in self._alocacoes if item.codigo.casefold() != codigo
        ]
        return removidas

    def consultar_alocacoes(
        self, *, dia: date | None = None, codigo: str | None = None,
        semana: date | None = None,
    ) -> tuple[Alocacao, ...]:
        """Retorna um snapshot na ordem de alocação, sem alterar a escala."""
        if dia is not None and (not isinstance(dia, date) or isinstance(dia, datetime)):
            raise ValueError("dia inválido")
        if semana is not None and (not isinstance(semana, date) or isinstance(semana, datetime)):
            raise ValueError("semana inválida")
        if dia is not None and semana is not None:
            raise ValueError("informe dia ou semana, não ambos")
        chave = _name(codigo, "código").casefold() if codigo is not None else None
        # ISO: segunda a domingo; ano da semana pode diferir do ano civil.
        semana_iso = semana.isocalendar()[:2] if semana is not None else None
        return tuple(
            item for item in self._alocacoes
            if (dia is None or item.inicio.date() == dia)
            and (semana_iso is None or item.inicio.date().isocalendar()[:2] == semana_iso)
            and (chave is None or item.codigo.casefold() == chave)
        )

    def agenda_membro(
        self, nome: str, dia: date | None = None, semana: date | None = None,
    ) -> tuple[Alocacao, ...]:
        """Snapshot da agenda, opcionalmente filtrado por dia ou semana ISO."""
        chave = _name(nome, "nome").casefold()
        if chave not in self._membros:
            raise KeyError("pessoa não cadastrada")
        if dia is not None and (not isinstance(dia, date) or isinstance(dia, datetime)):
            raise ValueError("dia inválido")
        if semana is not None and (not isinstance(semana, date) or isinstance(semana, datetime)):
            raise ValueError("semana inválida")
        if dia is not None and semana is not None:
            raise ValueError("informe dia ou semana, não ambos")
        # ISO: segunda a domingo; ano da semana pode diferir do ano civil.
        semana_iso = semana.isocalendar()[:2] if semana is not None else None
        return tuple(sorted(
            (
                a for a in self._alocacoes
                if a.pessoa.casefold() == chave
                and (dia is None or a.inicio.date() == dia)
                and (
                    semana_iso is None
                    or a.inicio.date().isocalendar()[:2] == semana_iso
                )
            ),
            key=lambda a: (a.inicio, a.codigo.casefold()),
        ))

    def disponibilidade_membro(
        self, nome: str, dia: date | None = None, *, semana: date | None = None,
    ) -> tuple[Disponibilidade, ...]:
        """Janelas declaradas; não desconta alocações já existentes."""
        chave = _name(nome, "nome").casefold()
        if chave not in self._membros:
            raise KeyError("pessoa não cadastrada")
        if dia is not None and (not isinstance(dia, date) or isinstance(dia, datetime)):
            raise ValueError("dia inválido")
        if semana is not None and (not isinstance(semana, date) or isinstance(semana, datetime)):
            raise ValueError("semana inválida")
        if dia is not None and semana is not None:
            raise ValueError("informe dia ou semana, não ambos")
        semana_iso = semana.isocalendar()[:2] if semana is not None else None
        return tuple(sorted(
            (periodo for periodo in self._disponibilidades
             if periodo.pessoa.casefold() == chave
             and (dia is None or periodo.inicio.date() == dia)
             and (semana_iso is None or periodo.inicio.date().isocalendar()[:2] == semana_iso)),
            key=lambda periodo: periodo.inicio,
        ))

    def janelas_livres(
        self, nome: str, dia: date | None = None, *, semana: date | None = None,
    ) -> tuple[tuple[datetime, datetime], ...]:
        """Subtract assigned intervals from declared availability, without mutation.

        Adjacent windows on the same date are merged. Residual intervals may
        be shorter than the minimum assignment; these are not eligibility guarantees.
        """
        declaradas = self.disponibilidade_membro(nome, dia, semana=semana)
        ocupadas: dict[date, list[Alocacao]] = {}
        for item in self.agenda_membro(nome, dia, semana):
            ocupadas.setdefault(item.inicio.date(), []).append(item)

        unidas: list[tuple[datetime, datetime]] = []
        for periodo in declaradas:
            if unidas and unidas[-1][1] == periodo.inicio:
                unidas[-1] = (unidas[-1][0], periodo.fim)
            else:
                unidas.append((periodo.inicio, periodo.fim))

        livres: list[tuple[datetime, datetime]] = []
        for inicio, fim in unidas:
            cursor = inicio
            for item in ocupadas.get(inicio.date(), ()):
                if item.fim <= cursor:
                    continue
                if item.inicio >= fim:
                    break
                if item.inicio > cursor:
                    livres.append((cursor, item.inicio))
                cursor = max(cursor, item.fim)
                if cursor >= fim:
                    break
            if cursor < fim:
                livres.append((cursor, fim))
        return tuple(livres)

    def conflitos(self) -> list[tuple[Turno, Turno]]:
        turnos = [
            Turno(item.pessoa, item.inicio, item.fim)
            for item in self._alocacoes
        ]
        return detectar_conflitos(turnos)

    def _contar_conflitos(self) -> int:
        # Allocations are local, same-day intervals. Only turns of the same
        # person on the same date can overlap. Keep the legacy bounded pair
        # enumeration for each group, not for the entire persisted schedule.
        grupos: dict[tuple[str, date], list[Turno]] = {}
        for item in self._alocacoes:
            chave = (item.pessoa.casefold(), item.inicio.date())
            grupos.setdefault(chave, []).append(
                Turno(item.pessoa, item.inicio, item.fim)
            )
        return sum(len(detectar_conflitos(turnos)) for turnos in grupos.values())

    def resumo(self, dia: date) -> dict[str, object]:
        if not isinstance(dia, date) or isinstance(dia, datetime):
            raise ValueError("dia inválido")
        selecionadas = [
            item for item in self._alocacoes if item.inicio.date() == dia
        ]
        return {
            "dia": dia.isoformat(),
            "pessoas": len({a.pessoa.casefold() for a in selecionadas}),
            "turnos": len(selecionadas),
            "horas": round(sum(
                (a.fim - a.inicio).total_seconds() / 3600 for a in selecionadas
            ), 2),
            "conflitos": self._contar_conflitos(),
        }

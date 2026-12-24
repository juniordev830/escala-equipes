"""Local, versioned JSON snapshots for scheduling demo data."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import errno
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
import time
from typing import TypeVar

from .planning import (
    Alocacao, Disponibilidade, Escalador, Membro,
)

MAX_BYTES = 1_000_000
SCHEMA_VERSION = 1
_RECORD_FIELDS = {
    "members": {"name", "weekly_hours", "daily_hours", "skills"},
    "availability": {"name", "start", "end"},
    "allocations": {"code", "name", "start", "end"},
}


def default_path() -> Path:
    return Path(
        os.environ.get("GX_ESCALA_FILE",
                       str(Path.home() / ".gx-escala" / "escala.json"))
    ).expanduser()


def save_schedule(planner: Escalador, path: Path | None = None) -> int:
    if not isinstance(planner, Escalador):
        raise ValueError("planejador inválido")
    target = path if path is not None else default_path()
    payload = {
        "schema_version": SCHEMA_VERSION,
        "members": [
            {
                "name": item.nome,
                "weekly_hours": item.horas_semana,
                "daily_hours": item.horas_dia,
                "skills": list(item.habilidades),
            } for item in planner.membros
        ],
        "availability": [
            {
                "name": item.pessoa,
                "start": item.inicio.isoformat(),
                "end": item.fim.isoformat(),
            } for item in planner.disponibilidades
        ],
        "allocations": [
            {
                "code": item.codigo,
                "name": item.pessoa,
                "start": item.inicio.isoformat(),
                "end": item.fim.isoformat(),
            } for item in planner.alocacoes
        ],
    }
    data = (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode()
    if len(data) > MAX_BYTES:
        raise ValueError("arquivo de escala ultrapassa 1 MB")
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="wb", dir=target.parent,
            prefix=".escala-", suffix=".tmp", delete=False,
        ) as output:
            temporary = Path(output.name)
            os.chmod(temporary, 0o600)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return len(planner.alocacoes)


def load_schedule(path: Path | None = None) -> Escalador:
    return _load_snapshot(path if path is not None else default_path())


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """Reject ambiguous objects before a later duplicate can discard data."""
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON de escala inválido")
        result[key] = value
    return result


def _load_snapshot(target: Path, *, require_known_fields: bool = False) -> Escalador:
    try:
        with target.open("rb") as source:
            raw = source.read(MAX_BYTES + 1)
    except FileNotFoundError:
        return Escalador()
    if len(raw) > MAX_BYTES:
        raise ValueError("arquivo de escala ultrapassa 1 MB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    except (ValueError, RecursionError) as error:
        raise ValueError("JSON de escala inválido") from error

    if (
        not isinstance(data, dict)
        or type(data.get("schema_version")) is not int
        or data["schema_version"] != SCHEMA_VERSION
        or not all(isinstance(data.get(field), list) for field in (
            "members", "availability", "allocations"
        ))
    ):
        raise ValueError("versão ou estrutura de escala inválida")

    if require_known_fields and (
        data.keys() - (_RECORD_FIELDS.keys() | {"schema_version"})
        or any(
            isinstance(item, dict) and item.keys() - fields
            for section, fields in _RECORD_FIELDS.items()
            for item in data[section]
        )
    ):
        raise ValueError("arquivo de escala contém campos desconhecidos; nenhuma alteração foi salva")

    from datetime import datetime
    planner = Escalador()
    try:
        for item in data["members"]:
            skills = item["skills"]
            if not isinstance(skills, list):
                raise ValueError("skills deve ser uma lista JSON")
            planner.adicionar_membro(Membro(
                item["name"], item["weekly_hours"],
                item["daily_hours"], tuple(skills),
            ))
        for item in data["availability"]:
            planner.informar_disponibilidade(Disponibilidade(
                item["name"], datetime.fromisoformat(item["start"]),
                datetime.fromisoformat(item["end"]),
            ))
        for item in data["allocations"]:
            planner.restaurar_alocacao(Alocacao(
                item["code"], item["name"],
                datetime.fromisoformat(item["start"]),
                datetime.fromisoformat(item["end"]),
            ))
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ValueError("arquivo de escala contém registros inválidos") from error
    return planner


_Result = TypeVar("_Result")


@contextmanager
def _writer_lock(target: Path) -> Iterator[None]:
    # Keep the sidecar name stable for other processes already waiting on it.
    lock_path = target.with_name(f".{target.name}.lock")
    descriptor = os.open(lock_path, os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, "r+b") as stream:
        if os.name == "nt":
            import msvcrt

            def acquire() -> None:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire() -> None:
                fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

        deadline = time.monotonic() + 10.0
        while True:
            try:
                acquire()
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN):
                    raise
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("escala ocupada; tente novamente") from error
                time.sleep(min(0.05, remaining))
        # Closing the descriptor releases the OS lock in both implementations.
        yield


def update_schedule(
    change: Callable[[Escalador], _Result], path: Path | None = None,
) -> _Result:
    """Apply one local read/modify/write operation under the writer lock."""
    requested = path if path is not None else default_path()
    target = requested.parent.resolve() / requested.name
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _writer_lock(target):
        planner = _load_snapshot(target, require_known_fields=True)
        result = change(planner)
        save_schedule(planner, target)
        return result

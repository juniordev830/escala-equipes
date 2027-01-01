"""Local, versioned JSON snapshots for scheduling demo data."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
import errno
import json
import os
import stat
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
    target = path if path is not None else default_path()
    return _save_schedule(planner, target)


def _save_schedule(
    planner: Escalador, target: Path, *,
    before_replace: Callable[[], None] | None = None,
) -> int:
    if not isinstance(planner, Escalador):
        raise ValueError("planejador inválido")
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
    _reject_lock_destination(target)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _publish(data, target, replace=True, before_replace=before_replace)
    return len(planner.alocacoes)


def _reject_lock_destination(target: Path) -> None:
    # Sidecar identity must stay stable while cooperating writers wait.
    name = target.name.casefold().rstrip(" .")
    if name.startswith(".") and name.endswith(".lock"):
        raise ValueError("nome reservado para trava de gravação")


def _publish(
    data: bytes, target: Path, *, replace: bool,
    before_replace: Callable[[], None] | None = None,
) -> None:
    _reject_lock_destination(target)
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
        if replace:
            _check_regular(target, missing_ok=True, single_link=True)
            if before_replace is not None:
                before_replace()
            os.replace(temporary, target)
        else:
            os.link(temporary, target)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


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


def _reject_json_constant(_: str) -> None:
    # NaN and infinities are Python decoder extensions, not JSON syntax.
    raise ValueError("JSON de escala inválido")


def _check_regular(
    path: Path, *, missing_ok: bool = False, single_link: bool = False,
) -> None:
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        if missing_ok:
            return
        raise
    if not stat.S_ISREG(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    ):
        raise ValueError("caminho deve indicar um arquivo regular sem link simbólico")
    if single_link:
        _require_single_link(info)


def _require_single_link(info: os.stat_result) -> None:
    # A lock follows a path, not all names referring to the same inode.
    # Atomic replacement of one hard-link name would leave stale private data.
    if info.st_nlink != 1:
        raise ValueError("arquivo possui links físicos; use uma cópia independente")


def _open_regular(path: Path, flags: int, *, single_link: bool = False) -> int:
    _check_regular(path, missing_ok=bool(flags & os.O_CREAT), single_link=single_link)
    fd = os.open(path, flags | getattr(os, "O_NOFOLLOW", 0)
                 | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0), 0o600)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("caminho deve indicar um arquivo regular")
        if single_link:
            _require_single_link(info)
        _check_regular(path, single_link=single_link)
        return fd
    except BaseException:
        os.close(fd)
        raise


def _snapshot_identity(info: os.stat_result, *, mixed: bool = False) -> tuple[int, ...]:
    # On Windows CPython can report creation time for path stat and change
    # time for fstat (python/cpython#157671). Compare the common creation
    # timestamp across APIs, but retain ctime for comparisons within each API.
    timestamp = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if mixed else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_nlink, info.st_size,
            info.st_mtime_ns, timestamp)


def _read_snapshot(target: Path, *, single_link: bool = False) -> bytes:
    before = os.lstat(target)
    changed = "origem alterada durante a leitura; confira os dados e tente novamente"
    try:
        with os.fdopen(_open_regular(target, os.O_RDONLY, single_link=single_link), "rb") as source:
            opened = os.fstat(source.fileno())
            if _snapshot_identity(before, mixed=True) != _snapshot_identity(opened, mixed=True):
                raise ValueError(changed)
            raw = source.read(MAX_BYTES + 1)
            after = os.fstat(source.fileno())
            current = os.lstat(target)
            if (_snapshot_identity(opened) != _snapshot_identity(after)
                    or _snapshot_identity(before) != _snapshot_identity(current)
                    or _snapshot_identity(after, mixed=True) != _snapshot_identity(current, mixed=True)):
                raise ValueError(changed)
            if len(raw) != min(opened.st_size, MAX_BYTES + 1):
                raise ValueError(changed)
            return raw
    except FileNotFoundError:
        # Only an initially absent path is a new schedule. A disappearing
        # existing file must not be interpreted as an empty catalog.
        raise ValueError(changed) from None


def verify_schedule(path: Path | None = None, *, strict_schema: bool = False) -> None:
    """Validate an existing snapshot, optionally rejecting unknown schema fields."""
    _decode_snapshot(
        _read_snapshot(path if path is not None else default_path()),
        require_known_fields=strict_schema,
    )


def backup_schedule(destination: Path, path: Path | None = None) -> None:
    """Publish exact validated bytes without changing the source or destination."""
    raw = _read_snapshot(path if path is not None else default_path())
    _decode_snapshot(raw)
    _publish(raw, destination, replace=False)


def _load_snapshot(target: Path, *, require_known_fields: bool = False) -> Escalador:
    try:
        raw = _read_snapshot(target, single_link=require_known_fields)
    except FileNotFoundError:
        return Escalador()
    return _decode_snapshot(raw, require_known_fields=require_known_fields)


def _decode_snapshot(raw: bytes, *, require_known_fields: bool = False) -> Escalador:
    if len(raw) > MAX_BYTES:
        raise ValueError("arquivo de escala ultrapassa 1 MB")
    try:
        data = json.loads(
            raw.decode("utf-8"), object_pairs_hook=_unique_object,
            parse_constant=_reject_json_constant,
        )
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
    descriptor = _open_regular(lock_path, os.O_CREAT | os.O_RDWR, single_link=True)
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
    _reject_lock_destination(target)
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with _writer_lock(target):
        original = _read_optional_snapshot(target)
        planner = (_decode_snapshot(original, require_known_fields=True)
                   if original is not None else Escalador())
        result = change(planner)

        def verify_snapshot() -> None:
            if _read_optional_snapshot(target) != original:
                raise ValueError("escala alterada durante a gravação; confira os dados e tente novamente")

        _save_schedule(planner, target, before_replace=verify_snapshot)
        return result


def _read_optional_snapshot(target: Path) -> bytes | None:
    # The read is bounded and distinguishes absence from a valid empty schedule.
    # This check cannot make replacement atomic against non-cooperating writers.
    try:
        return _read_snapshot(target, single_link=True)
    except FileNotFoundError:
        return None

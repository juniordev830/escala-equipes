"""Build a deterministic internal source candidate, without private snapshots."""
import argparse
import hashlib
import json
import os
import stat
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
MAX_SOURCE_BYTES = 2 * 1024 * 1024
FILES = (
    "README.md", "pyproject.toml", "docs/CANDIDATO.md",
    "docs/ENGENHARIA_REVERSA.md", "docs/GUIA_DE_VALIDACAO.md",
    "docs/specs/coerencia-demanda-restaurada.md", "docs/specs/disponibilidades-contiguas.md",
    "docs/specs/gravacao-concorrente.md", "src/escala_equipes/__init__.py",
    "src/escala_equipes/core.py", "src/escala_equipes/planning.py",
    "src/escala_equipes/storage.py", "src/escala_equipes/cli.py",
)


def _fingerprint(info: os.stat_result, *, mixed: bool = False) -> tuple[int, ...]:
    # CPython on Windows can report creation time in path stat and change
    # time in fstat. Compare birth time across APIs and ctime within each.
    timestamp = getattr(info, "st_birthtime_ns", info.st_ctime_ns) if mixed else info.st_ctime_ns
    return (info.st_dev, info.st_ino, info.st_nlink, info.st_size,
            info.st_mtime_ns, timestamp)


def _check_source(info: os.stat_result) -> None:
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
            getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)):
        raise ValueError("arquivo permitido deve ser regular e sem links físicos ou simbólicos")
    if info.st_size > MAX_SOURCE_BYTES:
        raise ValueError("arquivo permitido excede 2 MiB")


def _source_stat(path: Path) -> os.stat_result:
    if path.resolve() != path:
        raise ValueError("arquivo permitido ausente ou não regular")
    info = path.lstat()
    _check_source(info)
    return info


def _collect(path: Path) -> tuple[bytes, os.stat_result]:
    changed = "fonte alterada durante a coleta; gere novamente em um checkout estável"
    before = _source_stat(path)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        opened = os.fstat(source.fileno())
        _check_source(opened)
        if _fingerprint(before, mixed=True) != _fingerprint(opened, mixed=True):
            raise ValueError(changed)
        data = source.read(min(opened.st_size + 1, MAX_SOURCE_BYTES + 1))
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError("arquivo permitido excede 2 MiB")
        after = os.fstat(source.fileno())
        current = _source_stat(path)
        if (len(data) != opened.st_size
                or _fingerprint(opened) != _fingerprint(after)
                or _fingerprint(before) != _fingerprint(current)
                or _fingerprint(after, mixed=True) != _fingerprint(current, mixed=True)
                or opened.st_mode != after.st_mode or before.st_mode != current.st_mode):
            raise ValueError(changed)
    return data, before


def build(destination: Path) -> str:
    entries = {}
    sources = {}
    for name in FILES:
        path = ROOT / name
        entries[name], sources[name] = _collect(path)
    # A source may change while a later one is read. Recheck all inputs
    # before creating the exclusive ZIP destination.
    for name, before in sources.items():
        current = _source_stat(ROOT / name)
        if _fingerprint(before) != _fingerprint(current) or before.st_mode != current.st_mode:
            raise ValueError("fonte alterada durante a coleta; gere novamente em um checkout estável")
    entries["MANIFEST.json"] = (json.dumps({
        "version": "0.1.1", "status": "internal-source-candidate",
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()},
    }, indent=2, sort_keys=True) + "\n").encode()
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    # Private permissions are requested at creation, not after bytes are written.
    created = None
    try:
        with os.fdopen(os.open(destination, flags, 0o600), "w+b") as output:
            created = os.fstat(output.fileno())
            with ZipFile(output, "w") as bundle:
                for name, data in sorted(entries.items()):
                    info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
                    info.create_system = 3
                    info.external_attr = 0o100644 << 16
                    bundle.writestr(info, data)
            output.seek(0)
            digest = hashlib.sha256()
            for chunk in iter(lambda: output.read(64 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except BaseException:
        # Preserve other files and the original error. Requires trusted parent.
        if created is not None:
            try:
                if os.path.samestat(created, destination.lstat()):
                    destination.unlink()
            except OSError:
                pass
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build(parser.parse_args().output))

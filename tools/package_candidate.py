"""Build a deterministic internal source candidate, without private snapshots."""
import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    "README.md", "pyproject.toml", "docs/CANDIDATO.md",
    "docs/ENGENHARIA_REVERSA.md", "docs/GUIA_DE_VALIDACAO.md",
    "docs/specs/coerencia-demanda-restaurada.md", "docs/specs/disponibilidades-contiguas.md",
    "docs/specs/gravacao-concorrente.md", "src/escala_equipes/__init__.py",
    "src/escala_equipes/core.py", "src/escala_equipes/planning.py",
    "src/escala_equipes/storage.py", "src/escala_equipes/cli.py",
)


def build(destination: Path) -> str:
    entries = {}
    for name in FILES:
        path = ROOT / name
        if path.resolve() != path or not path.is_file():
            raise ValueError("arquivo permitido ausente ou não regular")
        entries[name] = path.read_bytes()
    entries["MANIFEST.json"] = (json.dumps({
        "version": "0.1.1", "status": "internal-source-candidate",
        "sha256": {name: hashlib.sha256(data).hexdigest() for name, data in entries.items()},
    }, indent=2, sort_keys=True) + "\n").encode()
    with ZipFile(destination, "x") as bundle:
        for name, data in sorted(entries.items()):
            info = ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            bundle.writestr(info, data)
    return hashlib.sha256(destination.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    print(build(parser.parse_args().output))

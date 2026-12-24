"""Measure local synthetic save/read/summary/backup, not production throughput."""
from datetime import datetime, date
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from escala_equipes.planning import Escalador, Membro, Disponibilidade
from escala_equipes.storage import save_schedule, load_schedule, backup_schedule


def main():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for size in (50, 100, 500):
            agenda = Escalador()
            for i in range(size):
                name = f"Pessoa {i}"
                agenda.adicionar_membro(Membro(name))
                agenda.informar_disponibilidade(Disponibilidade(
                    name, datetime(2026, 12, 24, 8), datetime(2026, 12, 24, 16)))
            times = []
            for i in range(6):
                path = root / "agenda.json"
                copy = root / f"{size}-{i}.json"
                start = perf_counter()
                save_schedule(agenda, path)
                loaded = load_schedule(path)
                loaded.resumo(date(2026, 12, 24))
                backup_schedule(copy, path)
                elapsed = (perf_counter() - start) * 1000
                assert copy.read_bytes() == path.read_bytes()
                assert len(loaded.membros) == len(loaded.disponibilidades) == size
                if i:
                    times.append(elapsed)
            print(f"{size} pessoas/janelas: {path.stat().st_size} bytes; mediana {median(times):.2f} ms")


if __name__ == "__main__":
    main()

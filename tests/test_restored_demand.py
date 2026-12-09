import json

import pytest

from test_cli import cli


def make_catalog(path, count, *, mismatch=False):
    names = [f"Pessoa ficticia {i}" for i in range(count)]
    data = {
        "schema_version": 1,
        "members": [
            dict(name=name, weekly_hours=40, daily_hours=8, skills=[])
            for name in names
        ],
        "availability": [
            dict(name=name, start="2040-01-05T08:00", end="2040-01-05T17:00")
            for name in names
        ],
        "allocations": [
            dict(code=" Turno " if i % 2 else "turno", name=name,
                 start="2040-01-05T11:00" if mismatch and i == 1 else "2040-01-05T09:00",
                 end="2040-01-05T12:00" if mismatch and i == 1 else "2040-01-05T10:00")
            for i, name in enumerate(names)
        ],
    }
    raw = json.dumps(data).encode("ascii")
    path.write_bytes(raw)
    return raw


@pytest.mark.parametrize(("count", "mismatch"), [(2, True), (21, False)])
def test_rejects_inconsistent_demand_without_rewriting(tmp_path, count, mismatch):
    path = tmp_path / "escala.json"
    original = make_catalog(path, count, mismatch=mismatch)
    for args in (("list", "--format", "json"), ("add-member", "Outra pessoa ficticia")):
        result = cli(path, *args)
        assert result.returncode == 2
        assert not result.stdout
        assert "registros" in result.stderr
        assert path.read_bytes() == original


def test_exact_capacity_and_normalized_codes_remain_readable(tmp_path):
    path = tmp_path / "escala.json"
    original = make_catalog(path, 20)
    result = cli(path, "list", "--code", "TURNO", "--format", "json")
    assert result.returncode == 0, result.stderr
    assert len(json.loads(result.stdout)) == 20
    assert path.read_bytes() == original

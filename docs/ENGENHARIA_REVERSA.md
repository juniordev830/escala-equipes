# Engenharia reversa e estudo — Escala Equipes

## Objetivo e fluxo

Planejamento de turnos com capacidade, disponibilidade e competências. Compare Turno e detectar_conflitos em core.py com as demandas, membros e disponibilidades de planning.py. A CLI encaminha a configuração para o planejamento.

**Tecnologias identificadas** · Python.

**Revisão de referência** · `3334ddda0d25`.

## Mapa do código

| Caminho | Papel de leitura | Símbolos selecionados |
| --- | --- | --- |
| [src/escala_equipes/__init__.py](../src/escala_equipes/__init__.py) | Implementação | — |
| [src/escala_equipes/cli.py](../src/escala_equipes/cli.py) | Ponto de leitura para entrada ou composição | `parser`, `run` |
| [src/escala_equipes/core.py](../src/escala_equipes/core.py) | Implementação | `Turno`, `Turno.__post_init__`, `Turno.conflita`, `detectar_conflitos` |
| [src/escala_equipes/planning.py](../src/escala_equipes/planning.py) | Implementação | `_name`, `_interval`, `Membro`, `Membro.__post_init__`, `Disponibilidade`, `Disponibilidade.__post_init__`, `Demanda`, `Demanda.__post_init__`, `Alocacao` |
| [src/escala_equipes/storage.py](../src/escala_equipes/storage.py) | Implementação | `default_path`, `save_schedule`, `load_schedule` |
| [tools/package_candidate.py](../tools/package_candidate.py) | Candidato interno de fontes | `build`, `_collect` |

O candidato reúne apenas fontes permitidas e documentos, confirma os
metadados durante cada leitura limitada e revalida a lista antes de criar
o ZIP em destino novo. Não é um pacote de dados da escala nem garante
snapshot atômico de checkout em edição.

## Configuração e referências

Ambiente e dependências: [pyproject.toml](../pyproject.toml).

Referências existentes: [docs/GUIA_DE_VALIDACAO.md](GUIA_DE_VALIDACAO.md).

## Roteiro de estudo e desenvolvimento

1. Comece pelo fluxo descrito acima e localize seus pontos de entrada no mapa. Acompanhe uma entrada válida até a transformação ou a resposta.
2. Abra um teste relacionado ao fluxo e descreva qual regra ele protege. Compare o tratamento esperado para entradas válidas, inválidas e nos limites.
3. Ao adicionar uma regra, determine qual módulo controla o dado e cubra o caso nesse nível. Em seguida, confira o efeito no comando, na API ou na interface de entrada.

**Pergunta de entrevista**

Como faria um teste distinguir falta de pessoal habilitado de conflito de agenda?

## Testes versionados

Arquivos para começar a leitura dos cenários de teste: [tests/test_cli.py](../tests/test_cli.py), [tests/test_core.py](../tests/test_core.py), [tests/test_planning.py](../tests/test_planning.py), [tests/test_simulation.py](../tests/test_simulation.py), [tests/test_storage.py](../tests/test_storage.py).

Os comandos e versões de runtime usados no CI ficam em [.github/workflows/ci.yml](../.github/workflows/ci.yml).

[Voltar ao README](../README.md).

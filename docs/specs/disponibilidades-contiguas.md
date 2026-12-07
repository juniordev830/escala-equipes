# Disponibilidades contíguas na alocação

Uma pessoa pode registrar dois ou mais períodos consecutivos. Um turno que
atravessa a divisão entre esses registros ainda deve poder ser alocado se
cada minuto estiver coberto.

## Aceitação

- Para a mesma pessoa, períodos que se encostam cobrem o turno de forma
  contínua, inclusive se cadastrados fora de ordem.
- Qualquer intervalo sem cobertura impede a alocação. Janelas de pessoas
  diferentes não são somadas. As regras de habilidades, conflitos, horas
  e limite do mesmo dia não mudam.
- Simulação, confirmação e leitura posterior da escala usam a mesma regra.
  Simular ou falhar não altera o arquivo nem o cadastro das disponibilidades.

Verificação: `pytest -q tests/test_cli.py -k disponibilidade_contigua`.

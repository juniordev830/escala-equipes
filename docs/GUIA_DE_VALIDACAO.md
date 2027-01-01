# Desenvolvimento e validação — Escala de Equipes

## Estado implementado

CLI Python de alocação de pessoas por disponibilidade e habilidade, com armazenamento JSON local.

## Estrutura relevante

`src/escala_equipes/planning.py`, `storage.py`, `cli.py`, `core.py` e testes.

## Como reproduzir verificações

`python -m pip install -e . pytest`; `pytest -q`.

Os exemplos devem usar entradas fictícias. Registrar explicitamente o que foi de fato executado no ambiente e comparar com o CI.

## Regressão prioritária

Testar turnos sobrepostos, indisponibilidade parcial, demanda por habilidade, excesso de membros, cancelamento e restauração de JSON inválido.

## Próximos limites a resolver

Não calcula folha nem legislação de jornada; os horários não contemplam turnos cruzando meia-noite. Antes de dados reais, implementar segurança e autorização.

## Revisão de contribuição

- [ ] Mudança melhora uma regra, teste ou integração real.
- [ ] Cenários de entrada, saída e erro estão documentados.
- [ ] Nada de dados pessoais, credenciais ou arquivos gerados versionados.
- [ ] PR separado antes de alterar a principal.

### Integridade do JSON local

`tests/test_storage.py` verifica chaves duplicadas na raiz, registros e campos extras (incluindo escapes equivalentes), UTF-8 inválido, falha de recursão simulada no decodificador e leitura de arquivo maior que 1 MB mesmo com metadados de tamanho desatualizados. Os comandos recusam snapshots ambíguos sem descartar dados nem exibir os valores. As leituras válidas de extensões desconhecidas continuam suportadas; gravações não descartam extensões.

## Integridade do catálogo e do candidato

As regressões de armazenamento verificam recusa de mutações com links
físicos no catálogo ou na trava, inclusive link criado durante uma alteração
na API, preservando os bytes e permitindo recuperação por backup. Os testes
de pacote verificam permissões POSIX privadas (0600 ou mais restritivas),
criação exclusiva e recusa de fontes com links físicos. Também provocam a
substituição de uma fonte antes de sua abertura, a mudança de outra fonte
já coletada e o crescimento durante a leitura, sem criar o ZIP quando a
alteração é detectada. O teto de 2 MiB é validado inclusive no limite exato.
A CLI extraída
repete a recusa de edição por alias. Os testes usam somente dados fictícios.

O comando `verify` usa a mesma validação do backup, sem criar destino.
Os testes cobrem arquivo existente, ausência, JSON inválido, chaves duplicadas
e limite de 1 MB, e comparam bytes, entradas do diretório e mtime.

- Verificar que constantes não JSON (`NaN`, `Infinity`, `-Infinity`) em campos de extensão são recusadas em leitura, validação e backup sem alterar o arquivo ou gerar cópia.

- Validar resumos diário, semanal e por intervalo em um JSON fictício com 2.100 alocações válidas e tamanho inferior a 1 MB. Todos devem manter a contagem global de conflitos e totais diários corretos sem modificar o arquivo; a API legada de enumeração de pares mantém limite de 2.000 turnos.


### Resumo agregado por intervalo

Com registros fictícios em 31/12 e 02/01 de 31 minutos cada, execute
`python -m escala_equipes.cli --file demo.json summary-range 2026-12-31 2027-01-02 --totals-only`.
A saída deve conter 3 dias, 2 dias com turnos, 2 turnos e 3720 segundos;
não inclui datas individuais ou nomes e o JSON original permanece idêntico.
O modo não aceita `--only-scheduled`.

### Cobertura temporal agregada

Use `summary-range 2026-12-31 2027-01-02 --coverage-only` com dois
turnos simultâneos de uma hora: a soma deve ser 7200 segundos, a união
3600 e a diferença 3600. Dias vazios não contribuem para nenhum desses
totais. Confirme que o snapshot não mudou e que não há identificadores
no resultado. Não é indicador de cobertura de demandas ou produtividade.

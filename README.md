# Escala Equipes

**Navegação** · [Funcionalidades adicionadas](#funcionalidades-adicionadas) · [Instalar e testar](#instalar-e-testar) · [Exemplo no terminal](#exemplo-no-terminal) · [Código e estudo](docs/ENGENHARIA_REVERSA.md)

Planejador de turnos em **Python 3.10+**, com disponibilidade, competências, distribuição de vagas e controle de horas. A API original `Turno` e `detectar_conflitos` permanece intacta.

## Funcionalidades adicionadas

- Cadastro de colaboradores com habilidades e limites diário/semanal de horas.
- Disponibilidade por pessoa com validação de horários e prevenção de sobreposição.
- Demandas por intervalo, quantidade de vagas e habilidade necessária.
- Distribuição determinística para as pessoas com menos horas alocadas na semana.
- Nenhuma alocação parcial: se faltarem candidatos, a demanda inteira é recusada.
- Bloqueio de turnos sobrepostos e respeito aos limites de horas.
- Cancelamento de todas as vagas de uma demanda, resumo diário e detecção de conflitos.
- Arquivo JSON local versionado com gravação atômica e validação na restauração.
  Consultas continuam lendo snapshots com campos extras, mas comandos de
  alteração não os regravam se houver campos desconhecidos na raiz ou nos
  registros: os dados adicionais poderiam ser descartados. JSON com chaves
  duplicadas (inclusive em campos extras), UTF-8 inválido ou estrutura
  impossível de decodificar é recusado antes de qualquer alteração. A leitura
  é limitada a 1 MB mais um byte para detectar excesso mesmo durante alterações
  externas; arquivos acima de 1.000.000 bytes são recusados.
- Ferramenta de terminal para cadastro, atribuição, listagem e relatórios.
- Testes do domínio, armazenamento e comandos reais.

**Limites do protótipo:** até 500 pessoas e 10.000 disponibilidades. Os horários do planejador são locais, sem fuso e sem turnos que atravessem meia-noite. Não calcula horas extras, folha de pagamento ou normas trabalhistas.

## Como a escala é processada

```mermaid
flowchart TD
    subgraph ui["Interface de terminal"]
        cli["Comandos, totais e cobertura temporal por período sem identificação<br/>src/escala_equipes/cli.py"]
    end
    subgraph domain["Regras de escala"]
        planner["Alocação, prévia, janelas livres e consulta<br/>src/escala_equipes/planning.py"]
        legacy["API original de conflitos<br/>src/escala_equipes/core.py"]
        planner -->|conflitos por pessoa e dia nos resumos| legacy
    end
    subgraph storage["Persistência local"]
        read["Leitura limitada, origem conferida e JSON inequívoco<br/>storage.py · load_schedule / verify_schedule (estrito opcional)"]
        write["Alteração sob bloqueio e conferência de bytes<br/>Recusa aliases e nomes de trava na escrita<br/>storage.py · update_schedule"]
        json["Snapshot no disco<br/>JSON local versionado"]
        backup["Backup JSON estrito validado<br/>storage.py · backup_schedule"]
        read -->|lê| json
        read -->|valida bytes| backup
        write -->|confere e substitui atomicamente| json
    end
    subgraph package["Candidato interno de fontes"]
        sources["Lista permitida de fontes e documentos"]
        collector["Coleta limitada e rechecagem de origem<br/>tools/package_candidate.py"]
        zip["ZIP reproduzível + manifesto SHA-256"]
        sources -->|lê e confere| collector
        collector -->|publica se estáveis| zip
    end
    cli -->|consulta, prévia e verify| read
    cli -->|cadastro e alteração| write
    cli -->|cópia exclusiva| backup
    read -->|restaura o planejador| planner
    write -->|aplica regras antes de gravar| planner

    classDef terminal fill:#DCEBFA,stroke:#54779D,color:#172B41,rx:8px,ry:8px
    classDef rules fill:#DDF0E5,stroke:#51846D,color:#183A2B,rx:8px,ry:8px
    classDef files fill:#FBE8D7,stroke:#A37549,color:#462E1B,rx:8px,ry:8px
    class cli terminal
    class planner,legacy rules
    class read,write,json,backup,sources,collector,zip files
    style ui fill:#F1F6FD,stroke:#54779D,color:#172B41,rx:12px,ry:12px
    style domain fill:#EFF8F2,stroke:#51846D,color:#183A2B,rx:12px,ry:12px
    style storage fill:#FFF6ED,stroke:#A37549,color:#462E1B,rx:12px,ry:12px
    style package fill:#F1F6FD,stroke:#54779D,color:#172B41,rx:12px,ry:12px
```

A [CLI](src/escala_equipes/cli.py) separa consultas e prévias das alterações.
O [planejador](src/escala_equipes/planning.py) trabalha em memória e, ao atribuir
uma demanda, só registra as vagas se puder preenchê-las todas. A camada de
[armazenamento](src/escala_equipes/storage.py) controla a leitura e a gravação
do JSON local. Simular uma atribuição ou pedir a prévia do cancelamento não
altera o arquivo de origem.

## Instalar e testar

```bash
python -m pip install -e . pytest
pytest -q
```

## Exemplo no terminal

Use Bash a partir da raiz do clone. Os nomes são fictícios e todos os
comandos deste bloco usam um arquivo temporário; sua escala habitual
não é lida nem alterada.

```bash
(
  set -e
  demo=$(mktemp -d)
  trap 'rm -f -- "$demo/escala.json" "$demo/.escala.json.lock"; rmdir -- "$demo"' EXIT
  escala() { python -m escala_equipes.cli --file "$demo/escala.json" "$@"; }

  escala add-member Ana --skills qa,python
  escala add-member Bruno --skills qa
  escala available Ana 2026-11-09T08:00 2026-11-09T16:00
  escala available Bruno 2026-11-09T08:00 2026-11-09T16:00
  escala assign suporte-01 2026-11-09T09:00 2026-11-09T11:00 --slots 2 --skill qa
  escala list
  escala list --day 2026-11-09 --code suporte-01
  escala summary 2026-11-09
  escala member Ana --day 2026-11-09
  escala member Ana --week 2026-11-11
  escala member Ana
  escala cancel suporte-01 --dry-run
  escala cancel suporte-01
)
```

Antes de cancelar uma demanda, `cancel suporte-01 --dry-run` mostra
quantas alocações seriam removidas (duas no exemplo). A consulta não altera
o arquivo nem reserva o resultado: a escala pode mudar antes do cancelamento
real. Sem essa opção, o cancelamento é gravado normalmente.

Para conferir as janelas declaradas de uma pessoa sem alterar a escala, use
`python -m escala_equipes.cli availability Ana --day 2026-11-09`. O JSON
contém apenas início e fim de cada janela, em ordem cronológica. Use
`availability Ana --week 2027-01-01` para a semana ISO que inclui a data,
mesmo na virada do ano. Escolha `--day` ou `--week`; sem ambos, são listadas
todas as janelas. A consulta não desconta turnos já alocados. Para mostrar
só os totais, use `availability Ana --week 2027-01-01 --totals-only`: o JSON
contém `janelas` e `segundos`, sem nomes ou horários de início e fim.
Se não houver janelas, ambos são zero. O arquivo permanece intacto.

Para consultar a equipe toda em uma semana, use
`python -m escala_equipes.cli list --week 2027-01-01`. O filtro seleciona a
semana ISO (segunda a domingo) que contém a data, mesmo na virada do ano.
Para compartilhar apenas quantidade de turnos e duração total do recorte,
use `list --week 2027-01-01 --totals-only --format json`. O JSON contém
apenas `turnos` e `horas`; nomes, códigos e horários não aparecem.
Totais de recortes pequenos ainda podem revelar informações, e o arquivo
original não é modificado. Sem `--format json`, a saída é textual.
Use `--day` ou `--week`, não ambos; qualquer um pode ser combinado com
`--code`, que ignora maiúsculas e minúsculas. A listagem não altera o
arquivo de escala.

Para passar a lista a outro programa, use
`python -m escala_equipes.cli list --day 2026-11-09 --format json`.
A saída é um array com `codigo`, `pessoa`, `inicio` e `fim` (datas ISO
locais, sem fuso). Sem resultados, o JSON é `[]`. Sem `--format`, a lista
continua em texto. Use dados fictícios quando for compartilhar exemplos.

Em terminais que não conseguem exibir um caractere, mensagens de operações
mostram uma sequência de escape em vez de falhar após gravar o arquivo.
A saída JSON usa escapes válidos quando necessário e preserva os valores
originais ao decodificar.

Para conhecer as janelas livres, use
`python -m escala_equipes.cli availability Ana --week 2027-01-01 --free`.
A opção desconta as alocações existentes e une disponibilidades contíguas do
mesmo dia. A saída mantém o formato JSON, com `inicio` e `fim` das janelas
restantes, ou apenas `janelas` e `segundos` com `--totals-only`.
Intervalos menores que 30 minutos podem aparecer: são tempo livre declarado,
não uma garantia de elegibilidade para novas demandas (limites de horas,
habilidades e duração mínima continuam validados na atribuição). A consulta
não reserva horários nem modifica o JSON original.

Para exportar apenas os totais, use
`python -m escala_equipes.cli summary 2026-11-09 --format json`.
O JSON informa `dia`, `pessoas`, `turnos`, `horas` (com até duas casas
decimais) e `conflitos` (contagem global da escala, como no resumo em texto).
Não inclui nomes ou códigos de demandas e não modifica o arquivo de escala.
Sem `--format`, o resumo permanece em texto. Para a contagem global,
os pares são verificados por pessoa e dia (turnos locais, sem meia-noite);
assim, o resumo não impõe o limite de 2.000 itens da enumeração legada
a toda a escala. Os limites do JSON e da API de enumeração permanecem.

Para planejar a semana, use
`python -m escala_equipes.cli summary-week 2027-01-01`.
A saída é uma lista JSON com sete resumos diários de segunda a domingo,
inclusive na virada de ano. Dias sem alocação contam zero pessoas, turnos
e horas. Assim como no resumo diário, o campo `conflitos` indica o total
detectado na escala, não apenas no dia. A consulta não inclui nomes nem
códigos de demandas e não altera o arquivo. Use uma data em `AAAA-MM-DD`
cuja semana completa caiba no calendário.

Para outro período, use `python -m escala_equipes.cli summary-range 2026-12-28 2027-01-04`.
O JSON traz uma linha lógica por dia (inclusive dias vazios), em ordem,
com o mesmo formato do resumo semanal e sem nomes nem códigos de demandas.
As datas são inclusivas e o período pode ter de 1 a 31 dias.
Acrescente `--only-scheduled` para omitir dias sem alocações sem alterar os
campos dos outros dias. Se todo o período estiver vazio, retorna `[]`.

Para compartilhar apenas totais do intervalo, use
`summary-range 2026-12-28 2027-01-04 --totals-only`.
Retorna um objeto JSON com `dias` (incluindo dias vazios), `dias_com_turnos`,
`turnos` e `segundos` (soma das durações reais, sem arredondar horas por dia).
Cada alocação é contada uma vez, pela data de início, e o arquivo não é alterado.
Não inclui datas individuais, nomes, códigos, pessoas por dia ou conflitos;
não combine com `--only-scheduled`. Os totais de pequenos intervalos ainda
podem ser sensíveis; não constituem anonimização nem indicam produtividade.

Para distinguir horas somadas de tempo efetivamente coberto por ao menos uma
alocação, use `summary-range 2026-12-28 2027-01-04 --coverage-only`.
O JSON contém `dias`, `dias_com_turnos`, `turnos`, `segundos_alocados`
(soma de todas as durações), `segundos_cobertos` (união dos intervalos, sem
duplicar sobreposições) e `segundos_sobrepostos` (diferença entre soma e
união; três turnos simultâneos de uma hora acrescentam duas horas à diferença).
Por exemplo, duas alocações simultâneas de 60 minutos dão 7200 segundos
alocados, 3600 cobertos e 3600 sobrepostos. Lacunas entre dias não são
contadas como cobertura. Sem nomes, códigos, datas individuais ou alteração
do arquivo; incompatível com os outros dois modos agregados. Cobertura
representa somente intervalos registrados, não necessidade atendida,
disponibilidade, jornada real ou avaliação de pessoas.


Para escolher outro local de armazenamento, acrescente `--file caminho.json` **antes** do comando. Sem a opção, os dados ficam em `~/.gx-escala/escala.json`, configurável também com a variável `GX_ESCALA_FILE`.

## API Python

```python
from datetime import datetime
from escala_equipes.planning import Membro, Disponibilidade, Demanda, Escalador

escala = Escalador()
escala.adicionar_membro(Membro("Ana", habilidades=("qa",)))
escala.informar_disponibilidade(Disponibilidade(
    "Ana", datetime(2026, 11, 9, 8), datetime(2026, 11, 9, 16)
))
atribuicoes = escala.alocar(Demanda(
    "teste-001", datetime(2026, 11, 9, 9),
    datetime(2026, 11, 9, 11), habilidade="qa"
))
print(atribuicoes)
```

O comando `member NOME [--day AAAA-MM-DD | --week AAAA-MM-DD]` consulta somente as alocações daquele colaborador, ordenadas cronologicamente, com quantidade de turnos e horas. `--week` seleciona a semana ISO (segunda a domingo) que contém a data, inclusive nas viradas de ano; não pode ser combinado com `--day`. Nomes são comparados sem distinção de maiúsculas/minúsculas, e a consulta não altera o JSON local.

Para usar a agenda individual em outro programa, acrescente `--format json`:
`python -m escala_equipes.cli member Ana --week 2026-11-11 --format json`.
Para compartilhar só os totais do período, acrescente `--totals-only`. O JSON
terá apenas `turnos` e `horas`, e o texto não listará códigos nem horários.
Sem `--totals-only`, o resultado contém `turnos` (quantidade), `horas` (número decimal, sem o
arredondamento da saída em texto) e `alocacoes` (mesmos campos de `list --format
json`, em ordem cronológica). Sem turnos para a pessoa cadastrada, os totais
são zero e `alocacoes` é `[]`. Sem `--format`, a saída continua em texto.

## Segurança e privacidade

Este é um protótipo local de demonstração. O JSON não é criptografado, não há autenticação, autorização, banco multiusuário ou mecanismos para sincronização simultânea. Não armazene dados pessoais de colaboradores em repositórios públicos.

## Licença

Ainda não definida.

## Gravações simultâneas

Os comandos de escrita da CLI usam uma trava por arquivo da escala. Se o
catálogo estiver ocupado por mais de 10 segundos, tente novamente. O arquivo
lateral de trava permanece no diretório; não o remova enquanto estiver usando
a escala. Nomes reservados no formato `.NOME.lock` (inclusive variações de
maiúsculas) não podem ser destinos de gravação ou backup: substituir o
arquivo de trava deixaria escritores concorrentes em locks distintos.
Alterações recusam o catálogo e a trava com múltiplos links
físicos (hard links): substituir apenas um nome deixaria uma versão antiga
com dados de colaboradores acessível pelo outro nome. Consultas, simulações
e backup permanecem somente leitura, inclusive para catálogos com aliases.
Se precisar editar, use um backup independente em destino novo; a operação
não remove nomes antigos nem seus dados. Use um único caminho confiável para
cada escala. Antes de substituir o JSON, `update_schedule` compara os bytes
atuais com os lidos sob a trava; criação, remoção ou edição externa já
observável interrompe a gravação. Confira os dados antes de repetir.
A comparação e a substituição não são uma operação atômica: use a trava
em todos os escritores, não edite o arquivo ativo por fora. A API de baixo
nível `save_schedule` continua destinada à substituição deliberada do
arquivo. A inspeção não é atômica contra mudanças hostis no diretório.
Veja os [critérios da gravação concorrente](docs/specs/gravacao-concorrente.md).

## Simular uma alocação

Use `assign --dry-run` para conferir a seleção antes de confirmar:

```bash
python -m escala_equipes.cli assign suporte-02 2026-11-09T13:00 2026-11-09T15:00 --slots 2 --skill qa --dry-run
```

Períodos consecutivos da mesma pessoa podem cobrir um turno. Por exemplo,
08h–10h e 10h–12h cobrem 09h–11h; se o segundo período começar às 10h01,
a alocação falha por falta de cobertura. A regra vale para simular, confirmar
e reabrir uma escala. Veja os [critérios de aceitação](docs/specs/disponibilidades-contiguas.md).

A simulação aplica as mesmas regras de habilidade, disponibilidade, conflitos e limites de horas. Não grava o JSON, não reserva colaboradores e não consome o código da demanda. Retire `--dry-run` para confirmar; a seleção será recalculada considerando o estado atual. Na API Python, use `Escalador.simular(Demanda(...))` para receber um snapshot imutável.

## Documentação para manutenção

O [guia de validação](docs/GUIA_DE_VALIDACAO.md) contém testes de regressão, pontos críticos e critérios para revisar a próxima alteração.

A API antiga `Turno` também valida nomes, tipos de datas e consistência de fuso horário entre início e fim; a detecção de conflitos rejeita coleções contendo objetos que não sejam turnos.

A comparação de dois turnos exige que ambos usem o mesmo padrão de fuso (ambos com ou ambos sem informação de fuso). Misturar horários com e sem fuso produz erro de validação, não uma exceção inesperada de comparação.

## Código e roteiro de estudo

Como faria um teste distinguir falta de pessoal habilitado de conflito de agenda? O [guia de engenharia reversa](docs/ENGENHARIA_REVERSA.md) reúne o mapa dos módulos e uma pergunta técnica baseada no projeto.

Mantido por [João Junior](https://github.com/juniordev830).

## Candidato interno e recuperação

O [coletor de fontes](tools/package_candidate.py) compara identidade e
metadados antes e depois de cada leitura limitada a 2 MiB e confere toda
a lista novamente antes de criar o ZIP. Alterações detectadas recusam a
publicação; o processo não é um snapshot atômico, portanto utilize um
checkout estável, sem edição simultânea.

Use `verify` para validar um snapshot existente sem copiar, alterar ou criar
travas: `python -m escala_equipes.cli --file copia.json verify`. O comando
recusa arquivos ausentes ou inválidos, não imprime dados do cadastro e
retorna código 2 em caso de falha. A validação é pontual, aceita extensões
desconhecidas preservadas pelo backup e não confirma permissões de escrita.
Antes de editar uma cópia, use `verify --strict-schema` para também recusar
campos desconhecidos, assim como os comandos de alteração. A verificação
estrita não grava nem bloqueia o arquivo, e não certifica permissões,
ausência de aliases ou sucesso de uma gravação futura.

A leitura, a validação e o backup recusam as constantes não padronizadas de JSON `NaN`, `Infinity` e `-Infinity`, inclusive dentro de campos de extensão. O erro não revela campos nem modifica a origem ou cria cópia.

Consultas, validação e backup conferem a identidade, tamanho, links e metadados da origem antes da abertura, no descritor antes/depois da leitura e no caminho final. Alterações detectadas interrompem a operação; uma origem que desaparece durante a leitura não é uma escala vazia. A conferência não garante snapshot atômico contra escritores externos. Use diretórios confiáveis.

Use `backup DESTINO` para preservar um snapshot validado sem alterar a origem
ou sobrescrever um destino. O [guia do candidato 0.1.1](docs/CANDIDATO.md)
descreve o formato, a recuperação, o pacote reproduzível (fontes de até 2 MiB,
limpeza de ZIP incompleto quando possível), as medições e as
limitações de privacidade e direitos de distribuição.

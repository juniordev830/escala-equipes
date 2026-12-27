# Candidato interno 0.1.1

CLI local Python 3.10+, sem dependências externas em execução. O pacote é
somente de fontes, para validação interna; não há licença autoral declarada,
nem autorização de redistribuição comercial concedida por este documento.

Na raiz do clone:

```sh
python tools/package_candidate.py /tmp/escala-candidato.zip
python -m zipfile -e /tmp/escala-candidato.zip /tmp/escala-candidato
cd /tmp/escala-candidato
PYTHONPATH=src python -m escala_equipes.cli --help
```

No PowerShell, use `$env:PYTHONPATH = 'src'` antes do último comando.
Não há dependências de runtime a instalar. O manifesto registra SHA-256 de
cada arquivo; duas gerações dos mesmos fontes são idênticas. O destino do
ZIP deve ser inexistente. Novos ZIPs POSIX são criados exclusivamente
com modo 0600 ou mais restritivo, e o empacotador recusa arquivos fonte com
links simbólicos ou físicos. Cada fonte é limitada a 2 MiB, inclusive
na leitura real, antes da criação do ZIP. A coleta compara identidade,
links, tamanho e datas de modificação entre o caminho e o descritor;
verifica também as fontes já lidas antes de criar o destino exclusivo.
Em Windows, usa a data de criação nas comparações entre APIs quando
disponível e mantém ctime dentro de cada API, como na leitura de snapshots.
Alterações detectadas abortam a coleta sem criar o pacote. Não equivale
a um snapshot atômico de fontes: mantenha o checkout estável, sem edição
simultânea. Se a gravação falhar, a receita
tenta remover apenas o arquivo incompleto que criou, sem substituir
pacotes anteriores; a verificação de identidade e remoção não são atômicas.
Use checkout e pasta de saída confiáveis, e
ACL adequadas no Windows. O teste de pacote no clone verifica dois ZIPs,
manifesto e CLI extraída com exemplo fictício de escala, backup, recuperação
e recusa de alteração por múltiplos links físicos quando suportados.
O benchmark no clone (`python tools/benchmark.py`) mede salvar, carregar,
resumir e copiar 50, 100 e 500 pessoas com uma janela cada; cinco amostras
após aquecimento, sem representar latência de produção.

## Backup e reversão

`python -m escala_equipes.cli --file copia.json verify` verifica a estrutura
e os registros de um snapshot existente, sem criar trava ou saída em arquivo.
A ausência do arquivo é uma falha, não uma escala vazia. Não é uma garantia
de restauração futura, nem uma autenticação do conteúdo. Use um diretório
privado e confiável, sem gravações concorrentes.
Para investigar uma possível incompatibilidade de esquema antes de editar,
acrescente `--strict-schema`. A opção recusa campos desconhecidos na raiz e
nos registros, sem regravar a cópia nem exigir trava. Sem a opção, a verificação
continua tolerando extensões. Não certifica gravabilidade, permissões, aliases,
nem alterações futuras; a operação de escrita realiza suas próprias verificações.

`python -m escala_equipes.cli --file escala.json backup copia.json` copia
os bytes validados, inclusive campos adicionais, para destino novo numa
pasta existente, sem alterar a origem. Usa link físico após sincronização
do temporário; se o sistema de arquivos não permitir, falha sem substituir
o destino. Consulte a cópia apontando `--file copia.json`. Para reverter,
preserve a cópia e os fontes da versão anterior; esquema 1 permanece.
Não edite nem restaure o arquivo ativo enquanto houver outros processos.
A leitura compara identidade, tamanho, links e metadados da origem antes
da abertura, no descritor antes e depois da leitura e no caminho final.
Alterações detectadas abortam consultas, validação e backup sem publicar
cópia; ausência inicial continua distinta do desaparecimento durante a leitura.
No Windows, a comparação entre caminho e descritor usa a data de criação
quando disponível, mantendo a verificação de ctime dentro de cada API
([CPython #157671](https://github.com/python/cpython/issues/157671)).
Não garante um snapshot atômico contra escritores externos.
O comando de alteração compara os bytes lidos sob a trava com os bytes
atuais imediatamente antes de substituir o catálogo; se divergirem, recusa
a gravação. Ainda existe uma janela entre a conferência e a troca de nome,
portanto a trava cooperativa continua necessária.

A CLI recusa links simbólicos finais e arquivos não regulares, inclusive
para a trava. Catálogos com múltiplos links físicos podem ser consultados
ou copiados com `backup`, mas não alterados. A trava também deve ter um único
link físico. Um backup independente preserva os bytes validados sem apagar
ou modificar aliases antigos; use-o se precisar editar. Novos arquivos POSIX
usam modo 0600 (ou mais restritivo para
a trava, pela umask). Controle ACL no Windows e permissões de arquivos antigos.
O JSON fica em claro; use pastas locais privadas e confiáveis. Não é sandbox
contra alterações hostis de diretórios-pai ou trocas concorrentes entre inspeção
e uso, nem criptografia ou garantia de
durabilidade de diretório após perda de energia. Mantenha cópias independentes.

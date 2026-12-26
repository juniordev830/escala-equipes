# Preservar alterações concorrentes da escala local

- Para cada catálogo, os comandos de escrita da CLI devem obter uma trava local antes de ler, alterar e substituir o JSON. Duas alterações válidas simultâneas não podem se sobrescrever.
- Uma falha de validação não grava o catálogo. Se não for possível obter a trava em cerca de 10 segundos, o comando falha sem escrever. O sistema libera a trava ao fechar o descritor, inclusive quando há exceção; o arquivo lateral vazio permanece para que processos aguardando não acabem em arquivos diferentes.
- Consultas e simulações não obtêm trava nem gravam arquivos. A escrita continua atômica, e cada leitura vê um catálogo completo.
- Vale para processos cooperantes desta CLI no mesmo sistema de arquivos local, não para edição manual, biblioteca de gravação direta, outros computadores ou volumes remotos.

- A mutação exige catálogo com um único link físico, tanto na leitura quanto antes de substituir o arquivo; a trava também deve ter um único link. Não existe uma trava compartilhada entre dois nomes distintos do mesmo inode. Consultas e backup preservam a possibilidade de recuperação sem modificar aliases. Esta inspeção não garante proteção contra um processo adversarial que altere o diretório entre a inspeção e a publicação.

- Na atualização sob trava, conferir os bytes atuais (limitados a 1 MB + 1 byte) contra a leitura original logo antes da substituição. Alteração já observável de escritor externo interrompe a operação; o temporário é removido e os dados externos permanecem intactos. A verificação não é atômica com a substituição e não coordena editores não cooperativos.

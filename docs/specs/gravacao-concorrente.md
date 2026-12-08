# Preservar alterações concorrentes da escala local

- Para cada catálogo, os comandos de escrita da CLI devem obter uma trava local antes de ler, alterar e substituir o JSON. Duas alterações válidas simultâneas não podem se sobrescrever.
- Uma falha de validação não grava o catálogo. Se não for possível obter a trava em cerca de 10 segundos, o comando falha sem escrever. O sistema libera a trava ao fechar o descritor, inclusive quando há exceção; o arquivo lateral vazio permanece para que processos aguardando não acabem em arquivos diferentes.
- Consultas e simulações não obtêm trava nem gravam arquivos. A escrita continua atômica, e cada leitura vê um catálogo completo.
- Vale para processos cooperantes desta CLI no mesmo sistema de arquivos local, não para edição manual, biblioteca de gravação direta, outros computadores ou volumes remotos.

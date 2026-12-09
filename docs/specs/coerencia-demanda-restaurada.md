# Uma demanda restaurada mantém horário e limite de vagas

- Compare códigos de alocações restauradas após remover espaços das pontas
  e sem distinguir caixa, como ao consultar, cancelar e criar demandas.
- O horário é único por grupo e o grupo comporta no máximo 20 pessoas,
  aplicando o mesmo limite da alocação nova.
- A CLI rejeita um arquivo inconsistente antes de imprimir alocações ou
  escrever no catálogo. Arquivos válidos, inclusive de 20 vagas, continuam
  carregando no formato atual.

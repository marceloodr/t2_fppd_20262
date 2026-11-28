# Execuções de 4x2 e 4x8 em atlantica[12-15] (não usadas na análise)

Os jobs 47913 (4x2) e 47911 (4x8) rodaram nos nós atlantica[12-15]. Os
arquivos estão completos, com 10 repetições e checksum correto, e não foram
editados. Mas nesses nós:

- a distribuição levou ~13,6 s, contra ~1 a 1,7 s em 2x4 e 2x8: a rede a partir
  de atlantica12 transferiu ~6 vezes mais devagar que entre atlantica03–06;
- no 4x8, os processos de atlantica13 e atlantica15 calcularam em ~9 s e os de
  atlantica12 e atlantica14 em ~15,6 s, com o mesmo número de linhas.

Por isso 4x2 e 4x8 foram repetidos com `--exclude=atlantica[12-15]`. As saídas
novas estão em `../`. Estas ficam aqui para registro e não são lidas pelo
`extrai.py`, que não entra em subpastas. A diferença entre os nós está
documentada em `../../ambiente/nos.<JOBID>.out`.

# T2: versão paralela (MPI)

Multiplicação de matrizes C = A × B (N × N) com MPI em Go, pacote
`github.com/mvneves/gompi`. As funções `geraMatrizes`, `multiplica` e `verifica`
são cópias **sem alteração** das de `../sequencial/main.go` (dá para conferir com
`diff <(sed -n '/^\/\/ geraMatrizes/,$p' ../sequencial/main.go) <(sed -n '/^\/\/ geraMatrizes/,$p' main.go)`).

## Compilar (no frontend do Atlântica, ambiente da aula 19)

```bash
export PKG_CONFIG_PATH=/LADAPPs/OpenMPI/openmpi-4.1.1/lib/pkgconfig
go build -o paralelo .
```

## Executar

Sempre por job batch (`sbatch`), a partir deste diretório:

```bash
sbatch jobs/paralelo_1x8.job                                  # medição: N = 5000, 10 repetições
N=500 REPS=1 sbatch -o teste.%x.%j.out jobs/paralelo_1x8.job  # só teste rápido
```

Dentro do job (ou de uma alocação) a linha de execução é:

```bash
mpirun -np <P> ./paralelo            # N = 5000
mpirun -np <P> ./paralelo -n 500     # matrizes menores, só para testes
```

Funciona com qualquer número de processos, inclusive quando N não é divisível
por P (e até com P > N: os processos sem linhas ficam sem trabalho).

## Como o trabalho é dividido

- **Divisão:** blocos de linhas contíguas de C. O processo `r` calcula
  `linhas[r]` linhas a partir de `inicio[r]`; com `N % P ≠ 0`, os `N % P`
  primeiros processos recebem uma linha a mais (diferença máxima de 1 linha).
  O rank 0 também calcula o seu bloco.
- **Geração:** só o rank 0 gera A e B (`geraMatrizes`, semente 42).
- **Distribuição:** B (inteira, N² valores) vai para todos por uma **árvore
  binomial** feita com `Send`/`Recv` (o esquema do `MPI_Bcast`: em
  ⌈log₂ P⌉ etapas, cada processo que já tem B repassa para outro). Cada bloco
  de linhas de A vai do rank 0 direto para o seu dono. O `gompi` só oferece
  comunicação ponto a ponto, por isso a árvore é feita à mão.
- **Cálculo:** cada processo chama `multiplica(meuA, B, meuC, n)` no seu bloco.
- **Coleta:** cada processo envia o seu bloco de C ao rank 0, que recebe
  diretamente na posição certa de C e chama `verifica(C, n)`.

## Como os tempos são medidos

Todos os tempos usam `MPI_Wtime` (`mpi.WTime()`).

1. Antes da medição, cada processo aloca os seus buffers e informa ao rank 0 o
   seu hostname (para contar os nós).
2. Uma barreira sincroniza todos; cada processo marca `t0`.
3. Há uma barreira no fim da distribuição e outra no fim do cálculo. Assim o fim
   de cada fase é o instante em que o **processo mais lento** a terminou, e
   - geração = fim da geração − t0 (rank 0);
   - distribuição = fim da barreira pós-distribuição − fim da geração;
   - cálculo = fim da barreira pós-cálculo − fim da barreira pós-distribuição;
   - coleta = fim do recebimento de todos os blocos de C no rank 0 − fim da barreira pós-cálculo.
4. **Tempo total** = do início da geração ao fim da coleta; é o máximo, entre os
   processos, do tempo de cada um (na prática o do rank 0, que é o último a
   terminar). É igual à soma das quatro fases.
5. **Tempo de cálculo de cada processo** = duração da chamada a `multiplica` no
   processo (sem a espera na barreira). A diferença entre o máximo e o mínimo
   mostra o desequilíbrio de carga.

Depois da medição, cada processo envia os seus tempos ao rank 0, que imprime:

```
Paralelo: N=5000, processos=8, nós=2 [nodeA(4) nodeB(4)]
Divisão: blocos de linhas contíguas, 625 linhas por processo
Tempos por processo (s, desde o início da geração):
  rank  host                  linhas   recebeu   cálculo  fim_calc     total
     0  ...
Tempo de cálculo por processo: mín ..., média ..., máx ... (máx/mín = ...)
Tempo de geração:       ... s
Tempo de distribuição:  ... s
Tempo de cálculo:       ... s
Tempo de coleta:        ... s
Tempo total:            ... s
RESULTADO;n=5000;processos=8;nos=2;geracao=...;...;calc_por_processo=...
Verificação:
  ...                      (idêntica à da versão sequencial)
```

A linha `RESULTADO;` repete os números com 6 casas, num formato fácil de
extrair (`../analise/extrai.py`).

## Scripts de job (`jobs/`)

Um script por configuração (nós × processos por nó), todos com `--exclusive`,
10 repetições e N = 5000:

| Script | Processos | Opções do mpirun |
|---|---|---|
| `paralelo_1x2`, `1x4`, `1x6`, `1x8`, `2x8`, `4x8`, `2x4`, `4x2` | 2 a 32 | `--map-by ppr:<PPN/2>:socket --bind-to core` (1 processo por núcleo físico, metade em cada socket) |
| `paralelo_1x16` | 16 | `--map-by ppr:8:socket --bind-to hwthread` (1 processo por thread de hardware, 8 por socket) |
| `paralelo_1x32` | 32 | `--oversubscribe --bind-to none` (mais processos que as 16 tarefas reservadas) |

Os nós do Atlântica têm 2 sockets (2 nós NUMA, cada um com a sua memória) de
4 núcleos físicos e 8 threads de hardware. Os processos de cada nó são
divididos igualmente entre os dois sockets, para que todas as configurações
usem a banda de memória dos dois. Sem isso, as configurações com poucos
processos por nó poderiam ficar inteiras num socket só, e o speedup misturaria o
efeito do número de processos com o de usar metade da memória do nó.

Cada job imprime no início a data, `SLURM_JOB_ID`, `SLURM_JOB_NODELIST` e a
configuração, e no fim a data de novo. A 1ª repetição roda com
`--report-bindings`, que registra no `.out` onde cada processo foi fixado.

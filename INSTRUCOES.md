# Instruções: rodar no Atlântica e coletar os resultados

Roteiro do que fazer no cluster, na ordem. Os comandos assumem que o trabalho
está em `~/t2` no cluster (ajuste se for outro lugar).

## Estrutura

```
sequencial/            versão sequencial (do Moodle) + sequencial.job
paralelo/              versão paralela (main.go, go.mod, go.sum, README.md)
paralelo/jobs/         um script sbatch por configuração (10 scripts)
ambiente/ambiente.job  01-hello em 2 nós + lscpu de um nó de computação
submete.sh             submete os jobs respeitando o limite de 2 na fila
analise/extrai.py      .out  -> execucoes.csv (uma linha por execução)
analise/analisa.py     execucoes.csv -> tabela, speedup, eficiência, Amdahl, gráficos
```

## 0. Levar os arquivos para o cluster

Via git (se o repositório estiver num remoto) ou via scp, do seu computador
(ver "Cópia de arquivos" no manual do LAD para o caso de acesso externo):

```bash
scp -r sequencial paralelo ambiente analise submete.sh INSTRUCOES.md <usuario>@<host-do-lad>:~/t2/
```

## 1. Ambiente (aula 19) e 01-hello + lscpu

No frontend:

```bash
cd ~
git clone https://github.com/mvneves/lad-go-mpi.git
cd lad-go-mpi
source setup.sh          # PKG_CONFIG_PATH e verificação de go / mpirun
make                     # gera bin/01-hello etc.
```

Se `go` não for encontrado: `export PATH=/LADAPPs/Go/go-1.23.2/bin:$PATH`.
Coloque esse `export` e o `export PKG_CONFIG_PATH=/LADAPPs/OpenMPI/openmpi-4.1.1/lib/pkgconfig`
no seu `~/.bashrc` para não precisar repetir.

Submeta o job de ambiente **antes de qualquer medição**:

```bash
cd ~/t2/ambiente
sbatch ambiente.job
```

Saída: `ambiente/ambiente.<JOBID>.out`, com o 01-hello (4 processos em 2 nós:
confira que aparecem dois hostnames diferentes), o `lscpu`, o `lscpu --extended`
(mostra que CPUs lógicas são irmãs de Hyper-Threading, útil na pergunta 4) e o
`free -g` (memória do nó). Esse arquivo é entregue.

> Memória: a configuração 1 × 32 tem 32 cópias de B (200 MB cada) mais A, B e C no
> rank 0: ≈ 7,5 GB no nó. Confira no `free -g` que o nó tem isso livre.

## 2. Compilar

No frontend, com o `PKG_CONFIG_PATH` do passo 1:

```bash
cd ~/t2/sequencial && go build -o sequencial .
cd ~/t2/paralelo   && go build -o paralelo .
```

(Na primeira compilação o Go baixa o `gompi`, como no `make` do lad-go-mpi.)

## 3. Testes rápidos (não são medição)

Rode as configurações "especiais" com N = 500 e 1 repetição. A saída vai para
`teste.*.out` (os scripts de análise ignoram esses arquivos):

```bash
cd ~/t2/paralelo
N=500 REPS=1 sbatch -o teste.%x.%j.out jobs/paralelo_2x4.job    # vários nós
N=500 REPS=1 sbatch -o teste.%x.%j.out jobs/paralelo_1x16.job   # --bind-to hwthread
# (espere esses saírem da fila: máximo de 2 jobs por usuário)
N=500 REPS=1 sbatch -o teste.%x.%j.out jobs/paralelo_1x32.job   # --oversubscribe
squeue -u $USER
```

Em cada `teste.*.out`, confira:

- que não há erro do `mpirun` e que a linha `Paralelo:` mostra o número certo
  de processos e de nós;
- nas linhas do `--report-bindings` (início da 1ª repetição), que metade dos
  processos de cada nó está no socket 0 e metade no socket 1. Cada linha diz
  `MCW rank R bound to socket S[core C[hwt ...]]`, seguida de um mapa com um
  colchete por socket: `[BB/../../..][../../../..]` é o núcleo 0 do socket 0 e
  `[../../../..][BB/../../..]` é o núcleo 0 do socket 1;
- que o bloco `Verificação:` é **idêntico** ao da sequencial com N = 500.
  Para ter a referência, rode (é rápido e não é medição) `cd ~/t2/sequencial && ./sequencial -n 500`.
  No cluster (x86-64), com N = 500, o checksum é `31362491.152585014700890`.
  Em outra arquitetura, como um Mac com processador Apple (ARM), os últimos
  dígitos mudam: lá o compilador Go funde a multiplicação e a soma numa só
  instrução (FMA), que arredonda de outro jeito. Compare sempre com a
  sequencial executada no próprio cluster.

Se o `1x16` reclamar da fixação (`--bind-to hwthread`), troque no
`jobs/paralelo_1x16.job` a linha `MPI_OPTS=` por
`MPI_OPTS="--map-by ppr:$((PPN / 2)):socket --bind-to none"` e teste de novo.
Se o `1x32` não aceitar os 32 processos, confira o `--oversubscribe` em `MPI_OPTS`.

## 4. Medições

São 11 jobs: o sequencial e 10 configurações paralelas (1×8 roda uma vez só e
serve às três séries). Todos com nós exclusivos, N = 5000 e 10 repetições.

**Opção A, automática:** o `submete.sh` fica no frontend esperando a fila ter
menos de 2 jobs seus e submete o próximo:

```bash
cd ~/t2
nohup ./submete.sh > submete.log 2>&1 &
tail -f submete.log         # Ctrl-C sai do tail; o submete continua
```

Ele roda em segundo plano mesmo se você desconectar. (Deixe sem outros jobs seus
na fila enquanto ele roda, ou ele espera por eles também.)

**Opção B, manual:** dois por vez, cada um a partir do diretório do seu executável:

```bash
cd ~/t2/sequencial && sbatch sequencial.job
cd ~/t2/paralelo   && sbatch jobs/paralelo_1x2.job
# quando um terminar (squeue -u $USER), o próximo:
sbatch jobs/paralelo_1x4.job
sbatch jobs/paralelo_1x6.job
sbatch jobs/paralelo_1x8.job
sbatch jobs/paralelo_2x8.job
sbatch jobs/paralelo_4x8.job
sbatch jobs/paralelo_2x4.job
sbatch jobs/paralelo_4x2.job
sbatch jobs/paralelo_1x16.job
sbatch jobs/paralelo_1x32.job
```

As saídas ficam em `sequencial/sequencial.<JOBID>.out` e
`paralelo/par_<NxP>.<JOBID>.out`. **Não edite esses arquivos.** Se um job falhar
ou for cortado pelo limite de tempo, guarde o arquivo, submeta de novo e
explique no relatório qual foi usado (mova o incompleto para uma pasta
`paralelo/falhos/`, por exemplo, para que o `extrai.py` não o leia).

Para acompanhar:

```bash
squeue -u $USER
grep -c "== Repeti" paralelo/*.out sequencial/*.out   # 10 por arquivo
grep -L "^Fim:" paralelo/*.out sequencial/*.out       # arquivos sem a linha final (incompletos)
grep -il "error\|abort" paralelo/*.out                # erros
```

### 4.1 Repetição de 4x2 e 4x8 fora de atlantica[12-15]

Na primeira rodada, 4x2 (job 47913) e 4x8 (job 47911) caíram em
atlantica[12-15]. Lá a distribuição levou ~13,6 s, contra ~1–1,7 s nos outros
nós, e metade dos nós calculou ~1,7 vez mais rápido que a outra metade. Essas
saídas foram movidas para `paralelo/nos12-15/` (ver o README de lá) e as duas
configurações rodam de novo em outros nós. No cluster:

```bash
cd ~/t2 && git pull          # move os dois .out antigos para paralelo/nos12-15/
cd paralelo
sbatch --exclude=atlantica[12-15] jobs/paralelo_4x2.job
sbatch --exclude=atlantica[12-15] jobs/paralelo_4x8.job
```

Quando esses dois saírem da fila, o diagnóstico (rede e cálculo de cada nó; uns
5 minutos cada, não é medição):

```bash
cd ~/t2/ambiente
sbatch -w atlantica[12-15] nos.job     # os nós suspeitos
sbatch -w atlantica[03-06] nos.job     # referência: nós de 2x4 e 2x8
```

Se um deles ficar muito tempo pendente (`squeue -u $USER` mostra o motivo), o
nó pode estar ocupado ou fora do ar: troque a lista por 4 nós livres
(`sinfo -N` mostra o estado de cada nó).

Confira nas saídas novas de 4x2 e 4x8 que a linha `Nós:` não tem atlantica12
a 15, que há 10 repetições e o mesmo checksum, e que a distribuição ficou perto
de 1–2 s. Depois traga tudo para o repositório (os 2 `par_*.out` novos e os 2
`ambiente/nos.*.out`).

## 5. Trazer os resultados e analisar

Do seu computador:

```bash
mkdir -p resultados
scp '<usuario>@<host-do-lad>:~/t2/sequencial/*.out' sequencial/
scp '<usuario>@<host-do-lad>:~/t2/paralelo/*.out'   paralelo/
scp '<usuario>@<host-do-lad>:~/t2/ambiente/*.out'   ambiente/
```

Gerar o CSV (uma linha por execução: configuração, repetição, job, tempos):

```bash
cd analise
python3 extrai.py ../sequencial ../paralelo > execucoes.csv
```

O `extrai.py` avisa (em stderr) se alguma configuração tem menos de 10
repetições, se algum N não é 5000 ou se algum checksum diverge.

Tabela, speedup, eficiência, Amdahl e gráficos:

```bash
python3 analisa.py execucoes.csv --sem-graficos   # só as tabelas, sem bibliotecas extras
```

Os gráficos precisam do matplotlib. Na raiz do trabalho, crie uma venv
(uma vez) e rode o `analisa.py` com o Python dela:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cd analise && ../.venv/bin/python analisa.py execucoes.csv
```

Gera:

- no terminal: fração sequencial `f = T_geração / T_total` da sequencial, teto
  `1/f`, a tabela por configuração (mediana, mínimo, máximo, variação, speedup,
  eficiência, S(p) de Amdahl) e a tabela de fases e de desequilíbrio do cálculo;
  marca com ATENÇÃO speedup > p, speedup > Amdahl e variação > 10 % (pergunta 6);
- `tabela.csv` com os mesmos números;
- `graficos/speedup.png` (log-log, ideal, curva e teto de Amdahl),
  `graficos/eficiencia.png`, `graficos/fases_rede.png`, `graficos/fases_nucleo.png`
  e `graficos/calculo_por_processo.png` (pergunta 5).

## 6. Checklist da entrega (.zip)

- [ ] `sequencial/` e `paralelo/`, cada uma com `go.mod` e instruções (READMEs);
- [ ] scripts submetidos: `sequencial/sequencial.job`, `paralelo/jobs/*.job`, `ambiente/ambiente.job`;
- [ ] todos os `.out` de medição sem edição + `ambiente.<JOBID>.out` (01-hello e lscpu);
- [ ] `analise/execucoes.csv` (uma linha por execução);
- [ ] relatório PDF (4 a 6 páginas): usuário(s) do LAD; descrição da versão
      paralela (ver `paralelo/README.md`: divisão, comunicação, medição dos
      tempos); tabela, gráficos e respostas às 6 perguntas; seção de uso de IA
      (este código, os scripts de job e de análise foram gerados com o Claude
      Code; declarar como e em que etapas).

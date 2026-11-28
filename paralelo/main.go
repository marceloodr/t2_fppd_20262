// Multiplicação de matrizes: versão paralela com MPI (pacote gompi).
//
// Uso: mpirun -np <P> ./paralelo [-n 5000]
//
// Divisão do trabalho: decomposição por blocos de linhas contíguas. A matriz C
// tem N linhas; o processo r calcula as linhas [inicio[r], inicio[r]+linhas[r])
// de C, para as quais precisa das mesmas linhas de A e da matriz B inteira.
// Quando N não é divisível por P, os N%P primeiros processos recebem uma linha
// a mais (a diferença entre processos é de no máximo uma linha).
//
// Fases (todas cronometradas com MPI_Wtime, a partir de uma barreira inicial):
//  1. geração:     só o rank 0 gera A e B (geraMatrizes, igual à sequencial);
//  2. distribuição: B vai para todos por uma árvore binomial (log2 P etapas)
//     e cada bloco de linhas de A vai do rank 0 direto para o seu dono;
//  3. cálculo:     cada processo chama multiplica no seu bloco;
//  4. coleta:      cada processo devolve o seu bloco de C ao rank 0.
//
// Entre as fases há uma barreira, de modo que o fim de cada fase é o instante
// em que o processo mais lento a terminou e a soma das quatro fases é o tempo
// total (do início da geração ao fim da coleta, medido no rank 0, que é o
// último a terminar). Além disso, cada processo mede o seu próprio tempo de
// cálculo (só a chamada a multiplica), e o rank 0 imprime todos.
//
// As funções geraMatrizes, multiplica e verifica são cópias SEM ALTERAÇÃO das
// da versão sequencial (ver ../sequencial/main.go).
package main

import (
	"flag"
	"fmt"
	"math/rand"
	"os"
	"sort"
	"strings"

	mpi "github.com/mvneves/gompi"
	"github.com/mvneves/gompi/comm"
)

// Semente fixa: as duas versões geram as mesmas matrizes.
const semente = 42

// Tags das mensagens.
const (
	tagHost  = 1 // hostname de cada processo (antes da medição)
	tagB     = 2 // matriz B inteira (árvore binomial)
	tagA     = 3 // bloco de linhas de A
	tagC     = 4 // bloco de linhas de C (coleta)
	tagStats = 5 // tempos de cada processo (depois da medição)
)

// Campos do vetor de estatísticas que cada processo envia ao rank 0.
const (
	stRecebeu = iota // instante (desde t0) em que o processo tinha todos os seus dados
	stCalculo        // duração da chamada a multiplica
	stFimCalc        // instante (desde t0) em que terminou o cálculo
	stTotal          // instante (desde t0) em que terminou a coleta (envio/recebimento de C)
	stTamanho
)

func main() {
	nFlag := flag.Int("n", 5000, "dimensão das matrizes")
	flag.Parse()
	n := *nFlag

	mpi.Init()
	defer mpi.Finalize()

	world := mpi.NewComm(true)
	rank := world.GetRank()
	size := world.GetSize()

	inicio, linhas := divide(n, size)
	minhas := linhas[rank]

	// Hostnames: coletados antes da medição, só para registrar onde cada
	// processo executou (e contar os nós).
	host, _ := os.Hostname()
	hosts := coletaHosts(world, rank, size, host)

	// Buffers dos processos que não são o rank 0: alocados antes da medição.
	// No rank 0, A e B são alocadas por geraMatrizes (como na sequencial) e
	// os blocos locais são fatias de A e de C, sem cópia.
	var A, B, C, meuA, meuC []float64
	if rank == 0 {
		C = make([]float64, n*n)
	} else {
		B = make([]float64, n*n)
		meuA = make([]float64, minhas*n)
		meuC = make([]float64, minhas*n)
	}

	// ------------------------------------------------------------------
	// Início da medição: todos os processos partem juntos.
	world.Barrier()
	t0 := mpi.WTime()

	// Fase 1: geração (só o rank 0).
	if rank == 0 {
		A, B = geraMatrizes(n)
		meuA = A[:minhas*n]
		meuC = C[:minhas*n]
	}
	tGeracao := mpi.WTime()

	// Fase 2: distribuição.
	difundeB(world, B, rank, size)
	if rank == 0 {
		for r := 1; r < size; r++ {
			if linhas[r] > 0 {
				world.Send(A[inicio[r]*n:(inicio[r]+linhas[r])*n], r, tagA)
			}
		}
	} else if minhas > 0 {
		world.Recv(meuA, 0, tagA)
	}
	tRecebeu := mpi.WTime()
	world.Barrier()
	tDistribuicao := mpi.WTime()

	// Fase 3: cálculo.
	multiplica(meuA, B, meuC, n)
	tFimCalc := mpi.WTime()
	world.Barrier()
	tCalculo := mpi.WTime()

	// Fase 4: coleta.
	if rank == 0 {
		for r := 1; r < size; r++ {
			if linhas[r] > 0 {
				world.Recv(C[inicio[r]*n:(inicio[r]+linhas[r])*n], r, tagC)
			}
		}
	} else if minhas > 0 {
		world.Send(meuC, 0, tagC)
	}
	tFim := mpi.WTime()
	// Fim da medição.
	// ------------------------------------------------------------------

	stats := make([]float64, stTamanho)
	stats[stRecebeu] = tRecebeu - t0
	stats[stCalculo] = tFimCalc - tDistribuicao
	stats[stFimCalc] = tFimCalc - t0
	stats[stTotal] = tFim - t0

	if rank != 0 {
		world.Send(stats, 0, tagStats)
		return
	}

	todos := make([][]float64, size)
	todos[0] = stats
	for r := 1; r < size; r++ {
		todos[r] = make([]float64, stTamanho)
		world.Recv(todos[r], r, tagStats)
	}

	fases := [4]float64{
		tGeracao - t0,
		tDistribuicao - tGeracao,
		tCalculo - tDistribuicao,
		tFim - tCalculo,
	}
	relatorio(n, size, inicio, linhas, hosts, todos, fases)
	verifica(C, n)
}

// divide reparte n linhas entre p processos em blocos contíguos: os n%p
// primeiros processos ficam com uma linha a mais.
func divide(n, p int) (inicio, linhas []int) {
	inicio = make([]int, p)
	linhas = make([]int, p)
	base, resto := n/p, n%p
	pos := 0
	for r := 0; r < p; r++ {
		linhas[r] = base
		if r < resto {
			linhas[r]++
		}
		inicio[r] = pos
		pos += linhas[r]
	}
	return inicio, linhas
}

// difundeB envia B do rank 0 para todos os processos por uma árvore binomial
// (o mesmo esquema do MPI_Bcast clássico): na etapa k, cada processo que já
// tem B envia para o processo de rank (próprio + 2^k). São ceil(log2 P)
// etapas, em vez de P-1 envios sequenciais da matriz inteira pelo rank 0.
func difundeB(world comm.Communicator, B []float64, rank, size int) {
	mask := 1
	for mask < size {
		if rank&mask != 0 {
			world.Recv(B, rank-mask, tagB)
			break
		}
		mask <<= 1
	}
	for mask >>= 1; mask > 0; mask >>= 1 {
		if rank+mask < size {
			world.Send(B, rank+mask, tagB)
		}
	}
}

// coletaHosts devolve, no rank 0, o hostname de cada processo.
func coletaHosts(world comm.Communicator, rank, size int, host string) []string {
	if rank != 0 {
		world.Send(host, 0, tagHost)
		return nil
	}
	hosts := make([]string, size)
	hosts[0] = host
	for r := 1; r < size; r++ {
		var h string
		world.Recv(&h, r, tagHost)
		hosts[r] = h
	}
	return hosts
}

// relatorio imprime (no rank 0) a configuração, os tempos de cada processo e
// os tempos de cada fase. A linha "RESULTADO;" resume a execução num formato
// fácil de extrair dos arquivos .out (ver ../analise/extrai.py).
func relatorio(n, size int, inicio, linhas []int, hosts []string, todos [][]float64, fases [4]float64) {
	nos := map[string]int{}
	for _, h := range hosts {
		nos[h]++
	}
	nomes := make([]string, 0, len(nos))
	for h := range nos {
		nomes = append(nomes, fmt.Sprintf("%s(%d)", h, nos[h]))
	}
	sort.Strings(nomes)

	fmt.Printf("Paralelo: N=%d, processos=%d, nós=%d [%s]\n", n, size, len(nos), strings.Join(nomes, " "))
	if linhas[0] == linhas[size-1] {
		fmt.Printf("Divisão: blocos de linhas contíguas, %d linhas por processo\n", linhas[0])
	} else {
		fmt.Printf("Divisão: blocos de linhas contíguas, %d a %d linhas por processo (N não divisível por P)\n",
			linhas[size-1], linhas[0])
	}

	fmt.Println("Tempos por processo (s, desde o início da geração):")
	fmt.Println("  rank  host                  linhas   recebeu   cálculo  fim_calc     total")
	calcMin, calcMax, calcSoma := todos[0][stCalculo], todos[0][stCalculo], 0.0
	totalMax := 0.0
	for r := 0; r < size; r++ {
		s := todos[r]
		fmt.Printf("  %4d  %-20s  %6d  %8.3f  %8.3f  %8.3f  %8.3f\n",
			r, hosts[r], linhas[r], s[stRecebeu], s[stCalculo], s[stFimCalc], s[stTotal])
		if s[stCalculo] < calcMin {
			calcMin = s[stCalculo]
		}
		if s[stCalculo] > calcMax {
			calcMax = s[stCalculo]
		}
		calcSoma += s[stCalculo]
		if s[stTotal] > totalMax {
			totalMax = s[stTotal]
		}
	}
	calcMedia := calcSoma / float64(size)

	fmt.Printf("Tempo de cálculo por processo: mín %.3f s, média %.3f s, máx %.3f s (máx/mín = %.3f)\n",
		calcMin, calcMedia, calcMax, calcMax/calcMin)
	fmt.Printf("Tempo de geração:       %.3f s\n", fases[0])
	fmt.Printf("Tempo de distribuição:  %.3f s\n", fases[1])
	fmt.Printf("Tempo de cálculo:       %.3f s\n", fases[2])
	fmt.Printf("Tempo de coleta:        %.3f s\n", fases[3])
	fmt.Printf("Tempo total:            %.3f s\n", totalMax)

	calcs := make([]string, size)
	for r := 0; r < size; r++ {
		calcs[r] = fmt.Sprintf("%.6f", todos[r][stCalculo])
	}
	fmt.Printf("RESULTADO;n=%d;processos=%d;nos=%d;geracao=%.6f;distribuicao=%.6f;calculo=%.6f;coleta=%.6f;total=%.6f;calc_min=%.6f;calc_media=%.6f;calc_max=%.6f;calc_por_processo=%s\n",
		n, size, len(nos), fases[0], fases[1], fases[2], fases[3], totalMax,
		calcMin, calcMedia, calcMax, strings.Join(calcs, ","))
}

// geraMatrizes devolve as matrizes A e B, de dimensão n×n, guardadas em
// slices unidimensionais linha a linha: o elemento [i][j] fica na posição i*n + j.
func geraMatrizes(n int) (A, B []float64) {
	rng := rand.New(rand.NewSource(semente))
	A = make([]float64, n*n)
	B = make([]float64, n*n)
	for i := range A {
		A[i] = rng.Float64()
	}
	for i := range B {
		B[i] = rng.Float64()
	}
	return A, B
}

// multiplica calcula C = A × B para um bloco de linhas de A.
// A e C têm o mesmo número de linhas (len(A)/n); B é a matriz n×n inteira.
//
// Os laços estão na ordem i-k-j: o laço interno percorre uma linha de B e
// uma linha de C, posições contíguas na memória, o que aproveita a cache.
func multiplica(A, B, C []float64, n int) {
	linhas := len(A) / n
	for i := 0; i < linhas; i++ {
		ci := C[i*n : (i+1)*n]
		for j := range ci {
			ci[j] = 0
		}
		for k := 0; k < n; k++ {
			a := A[i*n+k]
			bk := B[k*n : (k+1)*n]
			for j := range ci {
				ci[j] += a * bk[j]
			}
		}
	}
}

// verifica imprime os quatro cantos de C e a soma de todos os elementos.
// A saída deve ser idêntica nas versões sequencial e paralela.
func verifica(C []float64, n int) {
	fmt.Println("Verificação:")
	fmt.Printf("  C[0][0]     = %.15f\n", C[0])
	fmt.Printf("  C[0][N-1]   = %.15f\n", C[n-1])
	fmt.Printf("  C[N-1][0]   = %.15f\n", C[(n-1)*n])
	fmt.Printf("  C[N-1][N-1] = %.15f\n", C[(n-1)*n+n-1])
	soma := 0.0
	for _, v := range C {
		soma += v
	}
	fmt.Printf("  Checksum    = %.15f\n", soma)
}

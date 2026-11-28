#!/bin/bash
# Submete uma lista de jobs respeitando o limite de 2 jobs na fila por usuário:
# antes de cada sbatch, espera até haver menos de MAX jobs seus na fila.
# Cada job é submetido de dentro do diretório onde está o seu executável, para que
# o arquivo .out fique ao lado dele.
#
# Uso (no frontend, a partir da raiz do trabalho):
#   nohup ./submete.sh > submete.log 2>&1 &
#   tail -f submete.log
#
# Por padrão submete todas as medições, na ordem abaixo. Para submeter só algumas:
#   nohup ./submete.sh paralelo/jobs/paralelo_2x8.job paralelo/jobs/paralelo_4x8.job > submete.log 2>&1 &

MAX=${MAX:-2}
RAIZ=$(cd "$(dirname "$0")" && pwd)

if [ $# -eq 0 ]; then
  set -- \
    sequencial/sequencial.job \
    paralelo/jobs/paralelo_1x2.job \
    paralelo/jobs/paralelo_1x4.job \
    paralelo/jobs/paralelo_1x6.job \
    paralelo/jobs/paralelo_1x8.job \
    paralelo/jobs/paralelo_2x8.job \
    paralelo/jobs/paralelo_4x8.job \
    paralelo/jobs/paralelo_2x4.job \
    paralelo/jobs/paralelo_4x2.job \
    paralelo/jobs/paralelo_1x16.job \
    paralelo/jobs/paralelo_1x32.job
fi

for job in "$@"; do
  while [ "$(squeue -h -u "$USER" | wc -l)" -ge "$MAX" ]; do
    sleep 60
  done
  # O diretório de submissão é o do executável: sequencial/ ou paralelo/.
  case "$job" in
    paralelo/jobs/*) dir="$RAIZ/paralelo" ;;
    *)               dir="$RAIZ/$(dirname "$job")" ;;
  esac
  echo "$(date '+%F %T')  submetendo $job (em $dir)"
  (cd "$dir" && sbatch "$RAIZ/$job") || echo "$(date '+%F %T')  ERRO ao submeter $job"
  sleep 5
done
echo "$(date '+%F %T')  todos os jobs submetidos"

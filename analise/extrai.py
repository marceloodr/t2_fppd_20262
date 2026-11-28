#!/usr/bin/env python3
"""Extrai dos arquivos .out dos jobs uma linha por execução (CSV).

Uso:
    python3 extrai.py ../sequencial ../paralelo > execucoes.csv

Procura arquivos *.out nos diretórios dados (sem recursão), ignora os que
começam com "teste." e lê cada repetição de cada job. Os números vêm direto
das linhas impressas pelos programas, sem arredondamento extra, de modo que
todo valor do CSV pode ser conferido no arquivo .out correspondente.
"""
import csv
import glob
import os
import re
import sys

CAMPOS = [
    "arquivo", "job", "versao", "nos", "ppn", "processos", "config", "n",
    "repeticao", "geracao", "distribuicao", "calculo", "coleta",
    "multiplicacao", "total", "calc_min", "calc_media", "calc_max",
    "calc_por_processo", "checksum",
]

RE_JOB = re.compile(r"^Job:\s+(\d+)")
RE_CONFIG = re.compile(r"^Config: nos=(\d+) ppn=(\d+) processos=(\d+) n=(\d+)")
RE_REP = re.compile(r"^== Repeti\S+ (\d+)")
RE_SEQ = re.compile(r"^Sequencial: N=(\d+)")
RE_TEMPO = re.compile(r"^Tempo de (geração|multiplicação):\s+([\d.]+) s")
RE_TOTAL = re.compile(r"^Tempo total:\s+([\d.]+) s")
RE_RESULT = re.compile(r"^RESULTADO;(.*)$")
RE_CHECK = re.compile(r"^\s+Checksum\s+=\s+(\S+)")


def le_arquivo(caminho):
    nome = os.path.basename(caminho)
    m = re.search(r"\.(\d+)\.out$", nome)
    job = m.group(1) if m else ""
    nos = ppn = procs = None
    linhas = []
    atual = None

    def fecha():
        if atual is not None and atual.get("total"):
            linhas.append(atual)

    with open(caminho, encoding="utf-8", errors="replace") as f:
        for linha in f:
            linha = linha.rstrip("\n")
            if (m := RE_JOB.match(linha)):
                job = m.group(1)
            elif (m := RE_CONFIG.match(linha)):
                nos, ppn, procs = int(m.group(1)), int(m.group(2)), int(m.group(3))
            elif (m := RE_REP.match(linha)):
                fecha()
                atual = {"arquivo": nome, "job": job, "repeticao": int(m.group(1))}
            elif atual is None:
                continue
            elif (m := RE_SEQ.match(linha)):
                atual.update(versao="sequencial", nos=1, ppn=1, processos=1,
                             config="seq", n=int(m.group(1)))
            elif (m := RE_RESULT.match(linha)):
                kv = dict(p.split("=", 1) for p in m.group(1).split(";"))
                atual.update(
                    versao="paralelo",
                    nos=nos if nos is not None else int(kv["nos"]),
                    ppn=ppn if ppn is not None else "",
                    processos=int(kv["processos"]),
                    n=int(kv["n"]),
                    geracao=kv["geracao"], distribuicao=kv["distribuicao"],
                    calculo=kv["calculo"], coleta=kv["coleta"], total=kv["total"],
                    calc_min=kv["calc_min"], calc_media=kv["calc_media"],
                    calc_max=kv["calc_max"],
                    calc_por_processo=kv["calc_por_processo"].replace(",", " "),
                )
                atual["config"] = f"{atual['nos']}x{atual['ppn']}"
                if int(kv["nos"]) != atual["nos"] and atual["repeticao"] == 1:
                    print(f"AVISO {nome} rep {atual['repeticao']}: o programa viu "
                          f"{kv['nos']} nós, o job pediu {atual['nos']}", file=sys.stderr)
            elif (m := RE_TEMPO.match(linha)) and atual.get("versao") == "sequencial":
                chave = "geracao" if m.group(1) == "geração" else "multiplicacao"
                atual[chave] = m.group(2)
            elif (m := RE_TOTAL.match(linha)) and atual.get("versao") == "sequencial":
                atual["total"] = m.group(1)
            elif (m := RE_CHECK.match(linha)):
                atual["checksum"] = m.group(1)
    fecha()
    return linhas


def main():
    dirs = sys.argv[1:] or ["."]
    arquivos = []
    for d in dirs:
        arquivos += [a for a in sorted(glob.glob(os.path.join(d, "*.out")))
                     if not os.path.basename(a).startswith("teste.")
                     and not os.path.basename(a).startswith("ambiente.")]
    todas = []
    for a in arquivos:
        execs = le_arquivo(a)
        if not execs:
            print(f"AVISO {a}: nenhuma execução completa encontrada", file=sys.stderr)
        todas += execs

    # Verificações de consistência (avisos em stderr, não alteram o CSV).
    checks = {e.get("checksum") for e in todas if e.get("checksum")}
    if len(checks) > 1:
        print(f"AVISO: checksums diferentes entre execuções: {sorted(checks)}", file=sys.stderr)
    for arq in sorted({e["arquivo"] for e in todas if e.get("n") != 5000}):
        print(f"AVISO {arq}: N diferente de 5000 (as medições usam N=5000)", file=sys.stderr)

    w = csv.DictWriter(sys.stdout, fieldnames=CAMPOS, extrasaction="ignore")
    w.writeheader()
    for e in todas:
        w.writerow(e)

    contagem = {}
    for e in todas:
        contagem[e["config"]] = contagem.get(e["config"], 0) + 1
    for c, k in sorted(contagem.items()):
        if k < 10:
            print(f"AVISO: configuração {c} tem só {k} repetições (mínimo 10)", file=sys.stderr)
    print(f"{len(todas)} execuções em {len(arquivos)} arquivos; por configuração: {contagem}",
          file=sys.stderr)


if __name__ == "__main__":
    main()

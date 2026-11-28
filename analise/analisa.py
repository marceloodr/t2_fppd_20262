#!/usr/bin/env python3
"""Tabela, speedup, eficiência, Amdahl e gráficos a partir de execucoes.csv.

Uso:
    python3 analisa.py execucoes.csv            # tabela + gráficos em ./graficos
    python3 analisa.py execucoes.csv --sem-graficos

Os gráficos precisam do matplotlib (../requirements.txt, ver ../INSTRUCOES.md); a tabela não.

Definições usadas (todas sobre a MEDIANA das repetições de cada configuração):
    speedup     S(p) = T_seq / T_par(p)
    eficiência  E(p) = S(p) / p
    fração sequencial f = T_geração / T_total, medida na versão sequencial
    Amdahl      S_max(p) = 1 / (f + (1 - f) / p);  teto (p -> inf) = 1 / f
"""
import csv
import os
import statistics as st
import sys

SERIE_ESCAL = ["1x2", "1x4", "1x6", "1x8", "2x8", "4x8"]
SERIE_REDE = ["1x8", "2x4", "4x2"]
SERIE_NUCLEO = ["1x8", "1x16", "1x32"]
ORDEM = ["seq"] + SERIE_ESCAL + ["2x4", "4x2", "1x16", "1x32"]
FASES = [("geracao", "Geração"), ("distribuicao", "Distribuição"),
         ("calculo", "Cálculo"), ("coleta", "Coleta")]


def resumo(valores):
    return st.median(valores), min(valores), max(valores)


def carrega(caminho):
    grupos = {}
    with open(caminho, encoding="utf-8") as f:
        for linha in csv.DictReader(f):
            grupos.setdefault(linha["config"], []).append(linha)
    return grupos


def col(linhas, campo):
    return [float(l[campo]) for l in linhas if l.get(campo) not in (None, "")]


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    graficos = "--sem-graficos" not in sys.argv
    caminho = args[0] if args else "execucoes.csv"
    grupos = carrega(caminho)
    if "seq" not in grupos:
        sys.exit("execucoes.csv não tem execuções da versão sequencial (config=seq)")

    seq = grupos["seq"]
    t_seq = st.median(col(seq, "total"))
    g_seq = st.median(col(seq, "geracao"))
    f = g_seq / t_seq
    teto = 1 / f

    print(f"Sequencial: mediana total = {t_seq:.3f} s, geração = {g_seq:.3f} s, "
          f"multiplicação = {st.median(col(seq, 'multiplicacao')):.3f} s")
    print(f"Fração sequencial f = {g_seq:.3f} / {t_seq:.3f} = {f:.5f} ({100 * f:.3f} %)")
    print(f"Teto de Amdahl 1/f = {teto:.1f}\n")

    configs = [c for c in ORDEM if c in grupos] + sorted(c for c in grupos if c not in ORDEM)
    linhas_tab = []
    for c in configs:
        ls = grupos[c]
        p = int(ls[0]["processos"])
        med, mn, mx = resumo(col(ls, "total"))
        s = t_seq / med
        e = s / p
        amd = 1 / (f + (1 - f) / p)
        fases = {k: st.median(col(ls, k)) for k, _ in FASES if col(ls, k)}
        deseq = st.median([float(l["calc_max"]) / float(l["calc_min"]) for l in ls
                           if l.get("calc_min") and float(l["calc_min"]) > 0]) if c != "seq" else 1.0
        linhas_tab.append(dict(config=c, nos=int(ls[0]["nos"]), processos=p, reps=len(ls),
                               mediana=med, minimo=mn, maximo=mx,
                               variacao=(mx - mn) / med, speedup=s, eficiencia=e,
                               amdahl=amd, desequilibrio=deseq, **fases))

    # Tabela principal (para o relatório).
    cab = ("| Config | Nós | Proc. | Reps | Mediana (s) | Mín (s) | Máx (s) | (máx-mín)/med "
           "| Speedup | Eficiência | Amdahl S(p) |")
    print(cab)
    print("|" + "---|" * (cab.count("|") - 1))
    for t in linhas_tab:
        print(f"| {t['config']} | {t['nos']} | {t['processos']} | {t['reps']} | {t['mediana']:.3f} "
              f"| {t['minimo']:.3f} | {t['maximo']:.3f} | {100 * t['variacao']:.1f} % "
              f"| {t['speedup']:.2f} | {t['eficiencia']:.3f} | {t['amdahl']:.2f} |")

    # Fases e desequilíbrio (perguntas 3, 4 e 5).
    print("\nMediana do tempo de cada fase (s) e desequilíbrio do cálculo (máx/mín entre processos):")
    print("| Config | Geração | Distribuição | Cálculo | Coleta | Total | Cálculo máx/mín |")
    print("|---|---|---|---|---|---|---|")
    for t in linhas_tab:
        if t["config"] == "seq":
            continue
        print(f"| {t['config']} | {t['geracao']:.3f} | {t['distribuicao']:.3f} | {t['calculo']:.3f} "
              f"| {t['coleta']:.3f} | {t['mediana']:.3f} | {t['desequilibrio']:.3f} |")

    for t in linhas_tab:
        if t["config"] != "seq" and t["speedup"] > t["processos"]:
            print(f"ATENÇÃO: {t['config']} tem speedup {t['speedup']:.2f} > {t['processos']} processos")
        if t["config"] != "seq" and t["speedup"] > t["amdahl"]:
            print(f"ATENÇÃO: {t['config']} tem speedup {t['speedup']:.2f} > Amdahl {t['amdahl']:.2f}")
        if t["variacao"] > 0.10:
            print(f"ATENÇÃO: {t['config']} varia {100 * t['variacao']:.1f} % entre repetições")

    with open("tabela.csv", "w", newline="", encoding="utf-8") as out:
        campos = ["config", "nos", "processos", "reps", "mediana", "minimo", "maximo", "variacao",
                  "speedup", "eficiencia", "amdahl", "desequilibrio"] + [k for k, _ in FASES]
        w = csv.DictWriter(out, fieldnames=campos, extrasaction="ignore")
        w.writeheader()
        for t in linhas_tab:
            w.writerow(t)
    print("\nTabela salva em tabela.csv")

    if graficos:
        desenha(linhas_tab, f, teto, grupos)


def desenha(linhas_tab, f, teto, grupos):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        import matplotlib.ticker
    except ImportError:
        print("matplotlib não instalado: gráficos não gerados (use a venv: ../.venv/bin/python analisa.py)")
        return
    os.makedirs("graficos", exist_ok=True)
    por = {t["config"]: t for t in linhas_tab}

    esc = [por[c] for c in SERIE_ESCAL if c in por]
    if esc:
        ps = [t["processos"] for t in esc]
        pmax = max(ps + [64])
        xs = [2 ** (i / 4) for i in range(0, 4 * (pmax.bit_length()) + 1)]
        xs = [x for x in xs if x <= pmax]

        fig, ax = plt.subplots(figsize=(6, 4.5))
        ax.plot(xs, xs, "--", color="gray", label="Ideal S(p) = p")
        ax.plot(xs, [1 / (f + (1 - f) / x) for x in xs], "-", color="tab:orange",
                label=f"Amdahl, f = {100 * f:.2f} %")
        ax.axhline(teto, color="tab:red", linestyle=":", label=f"Teto de Amdahl 1/f = {teto:.0f}")
        ax.plot(ps, [t["speedup"] for t in esc], "o-", color="tab:blue", label="Medido (mediana)")
        for t in esc:
            ax.annotate(t["config"], (t["processos"], t["speedup"]), textcoords="offset points",
                        xytext=(4, -10), fontsize=8)
        ax.set_xscale("log", base=2)
        ax.set_yscale("log", base=2)
        ax.set_xlabel("Processos (p)")
        ax.set_ylabel("Speedup")
        ax.set_title("Speedup — série de escalabilidade (N = 5000)")
        ax.grid(True, which="both", alpha=0.3)
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig("graficos/speedup.png", dpi=200)
        plt.close(fig)

        fig, ax = plt.subplots(figsize=(6, 4))
        ax.plot(ps, [t["eficiencia"] for t in esc], "o-", color="tab:blue", label="Medida (mediana)")
        ax.plot(ps, [t["amdahl"] / t["processos"] for t in esc], "--", color="tab:orange",
                label="Limite de Amdahl")
        ax.axhline(1, color="gray", linestyle="--", label="Ideal")
        for t in esc:
            ax.annotate(t["config"], (t["processos"], t["eficiencia"]), textcoords="offset points",
                        xytext=(4, -10), fontsize=8)
        ax.set_xscale("log", base=2)
        ax.set_xticks(ps)
        ax.set_xticklabels([str(p) for p in ps])
        ax.set_ylim(0, 1.1)
        ax.set_xlabel("Processos (p)")
        ax.set_ylabel("Eficiência")
        ax.set_title("Eficiência — série de escalabilidade (N = 5000)")
        ax.grid(True, alpha=0.3)
        ax.legend(fontsize=8)
        fig.tight_layout()
        fig.savefig("graficos/eficiencia.png", dpi=200)
        plt.close(fig)

    for nome, serie, titulo in [("fases_rede", SERIE_REDE, "Série de rede (8 processos)"),
                                ("fases_nucleo", SERIE_NUCLEO, "Série de processos por núcleo (1 nó)")]:
        ts = [por[c] for c in serie if c in por]
        if not ts:
            continue
        fig, axs = plt.subplots(1, 2, figsize=(10, 4))
        # Esquerda: barras empilhadas (total); direita: fases lado a lado (detalhe das pequenas).
        base = [0.0] * len(ts)
        rot = [t["config"] for t in ts]
        for k, lab in FASES:
            v = [t[k] for t in ts]
            axs[0].bar(rot, v, bottom=base, label=lab)
            base = [b + x for b, x in zip(base, v)]
        axs[0].set_ylabel("Tempo (s, mediana)")
        axs[0].set_title(titulo)
        axs[0].legend(fontsize=8)
        larg = 0.8 / len(ts)
        for i, t in enumerate(ts):
            xs = [j + (i - (len(ts) - 1) / 2) * larg for j in range(len(FASES))]
            axs[1].bar(xs, [t[k] for k, _ in FASES], width=larg, label=t["config"])
        axs[1].set_xticks(range(len(FASES)))
        axs[1].set_xticklabels([lab for _, lab in FASES])
        axs[1].set_yscale("log")
        axs[1].set_ylabel("Tempo (s, mediana, escala log)")
        axs[1].set_title("Por fase")
        axs[1].legend(fontsize=8)
        fig.tight_layout()
        fig.savefig(f"graficos/{nome}.png", dpi=200)
        plt.close(fig)

    # Tempo de cálculo de cada processo (pergunta 5): mediana entre repetições, por rank.
    cfgs = [c for c in SERIE_ESCAL + ["2x4", "4x2", "1x16", "1x32"] if c in grupos]
    if cfgs:
        fig, axs = plt.subplots(len(cfgs), 1, figsize=(8, 1.6 * len(cfgs)), squeeze=False)
        for ax, c in zip(axs[:, 0], cfgs):
            por_rank = list(zip(*[[float(x) for x in l["calc_por_processo"].split()] for l in grupos[c]]))
            meds = [st.median(r) for r in por_rank]
            ax.bar(range(len(meds)), meds)
            ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
            ax.set_ylabel(c, rotation=0, labelpad=20)
            ax.set_ylim(min(meds) * 0.9, max(meds) * 1.05)
        axs[-1, 0].set_xlabel("Rank")
        fig.suptitle("Tempo de cálculo de cada processo (s, mediana)")
        fig.tight_layout()
        fig.savefig("graficos/calculo_por_processo.png", dpi=200)
        plt.close(fig)

    print("Gráficos salvos em graficos/")


if __name__ == "__main__":
    main()

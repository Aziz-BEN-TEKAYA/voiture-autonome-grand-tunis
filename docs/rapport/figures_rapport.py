"""Figures du rapport (lit les CSV de resultats/osm/ponctualite/). Usage : python docs/rapport/figures_rapport.py"""
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

RACINE = Path(__file__).resolve().parents[2]
P = RACINE / "resultats" / "osm" / "ponctualite"
SORTIE = Path(__file__).resolve().parent

tab = pd.read_csv(P / "diagnostic_marge.csv")
cats = ["tous", "pointe", "creuse", "court (< 8 km)", "long (>= 8 km)", "sans incident sur le chemin",
        "incident sur le chemin"]
fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
for ax, sc, titre in zip(axes, ["normal", "perturbe"], ["Scénario normal", "Scénario perturbé"]):
    d = tab[tab.scenario == sc].set_index("categorie").loc[cats]
    y = list(range(len(cats)))[::-1]
    ax.barh(y, d["gain_oracle_%"], color="#9aa0a6", height=0.6, label="oracle (futur connu)")
    ax.barh(y, d["gain_ANN_%"], color="#1a73e8", height=0.3, label="Dijkstra sur prédictions ANN")
    for i, go, n in zip(y, d["gain_oracle_%"], d["n"]):
        ax.text(max(go, 0) + 0.05, i, f"{go:.1f} %  (n = {n})".replace(".", ","), va="center", fontsize=8)
    ax.set_yticks(y, cats, fontsize=8)
    ax.set_xlim(-0.2, 3.2)
    ax.axvline(0, color="#202124", lw=0.8)
    ax.set_title(titre, fontsize=10)
    ax.set_xlabel("gain sur le Dijkstra recalculé (trafic actuel), %", fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, fontsize=8, loc="upper center", ncol=2, frameon=False)
fig.tight_layout(rect=(0, 0, 1, 0.92))
fig.savefig(SORTIE / "fig_diagnostic.png", dpi=160)
print("ok")

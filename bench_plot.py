"""Charts for the measurement harness. Reads the stored runs, writes PNGs.

Deliberately separate from `bench.py`: measuring costs GPU time and must not be
repeated to redraw a figure, and a chart must never be the only place a number
exists. Every figure here is a view of `_bench/runs/*.json`.

    python bench_plot.py ref-agree2
    python bench_plot.py ref-agree2 alignatt-f4

The first run named is the reference; the others are candidates drawn against
it. Colours come from a validated categorical palette (blue then orange: worst
adjacent CVD delta-E 26.6, well clear of the 8 target). Orange sits below 3:1
on a white surface, so every series carries a visible direct label rather than
relying on colour alone.
"""
from __future__ import annotations

import argparse
import os
import sys

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402

import bench  # noqa: E402

CHARTS = os.path.join(bench.HERE, "_bench", "charts")

SURFACE = "#ffffff"
INK = "#191919"
INK_SOFT = "#666666"
GRID = "#e8e8e8"
SERIES = ["#257de0", "#f47230", "#00b894"]  # validated, in this fixed order

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": GRID,
    "axes.labelcolor": INK_SOFT,
    "axes.titlecolor": INK,
    "text.color": INK,
    "xtick.color": INK_SOFT,
    "ytick.color": INK_SOFT,
    "font.size": 9,
    "axes.titlesize": 11,
    "axes.grid": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "legend.frameon": False,
    "savefig.dpi": 150,
    "savefig.bbox": "tight",
})


def _dress(ax) -> None:
    """Recede the frame so the marks carry the figure."""
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.set_axisbelow(True)


def _words(run: dict) -> list[dict]:
    out = []
    for item in run["items"]:
        for w in item["words"]:
            out.append(dict(w, audio_name=item["audio_name"], repeat=item["repeat"]))
    return out


def _cycles(run: dict) -> list[dict]:
    out = []
    for item in run["items"]:
        out.extend(item["cycles"])
    return out


def _ecdf(values: list[float]):
    v = np.sort(np.asarray([x for x in values if x is not None], dtype=float))
    v = v[~np.isnan(v)]
    return v, np.arange(1, len(v) + 1) / max(1, len(v))


# --------------------------------------------------------------------------
# figures
# --------------------------------------------------------------------------
def fig_ecdf(runs: list[dict], path: str) -> None:
    """How long before a word is readable, and before it stops moving.

    An ECDF rather than a box plot: the question a reader has is "what share of
    words are on screen within one second", and that is the curve read off
    directly. Two panels instead of one axis with four series, because display
    and commit are different quantities.
    """
    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.0), sharey=True)
    for ax, key, title in (
        (axes[0], "display_lat_s", "Affichage : le mot juste apparait"),
        (axes[1], "commit_lat_s", "Figement : le mot ne bougera plus"),
    ):
        for i, run in enumerate(runs):
            vals = [w[key] for w in _words(run)]
            x, y = _ecdf(vals)
            ax.plot(x, 100 * y, lw=2.0, color=SERIES[i % len(SERIES)],
                    solid_capstyle="round")
            if len(x):
                j = int(0.72 * (len(x) - 1))
                ax.annotate(run["label"], (x[j], 100 * y[j]),
                            textcoords="offset points", xytext=(6, -12),
                            color=SERIES[i % len(SERIES)], fontsize=9,
                            fontweight="bold")
            p50 = float(np.median(x)) if len(x) else float("nan")
            ax.axvline(p50, color=SERIES[i % len(SERIES)], lw=0.8, ls=":", alpha=0.7)
        ax.set_title(title, loc="left")
        ax.set_xlabel("secondes apres la fin du mot prononce")
        ax.set_xlim(left=0)
        _dress(ax)
    axes[0].set_ylabel("part des mots (%)")
    fig.suptitle("Latence percue, mot par mot", x=0.012, ha="left",
                 fontsize=13, fontweight="bold")
    fig.savefig(path)
    plt.close(fig)


def fig_timeline(runs: list[dict], path: str) -> None:
    """Latency against position in the utterance.

    This is the figure that shows whether the loop drifts: a flat cloud means
    it keeps up, a rising one means the buffer is winning.
    """
    fig, ax = plt.subplots(figsize=(10.5, 4.0))
    for i, run in enumerate(runs):
        ws = _words(run)
        x = [w["audio_end_s"] for w in ws]
        y = [w["commit_lat_s"] for w in ws]
        ax.scatter(x, y, s=18, alpha=0.45, linewidths=0,
                   color=SERIES[i % len(SERIES)])
        if x:
            # Trend over one-second bins, so the eye is not asked to average.
            bins = np.arange(0, max(x) + 1.0, 1.0)
            idx = np.digitize(x, bins)
            bx, by = [], []
            for b in range(1, len(bins) + 1):
                sel = [y[k] for k in range(len(x)) if idx[k] == b]
                if len(sel) >= 3:
                    bx.append(bins[b - 1] + 0.5)
                    by.append(float(np.median(sel)))
            ax.plot(bx, by, lw=2.0, color=SERIES[i % len(SERIES)],
                    solid_capstyle="round")
            if bx:
                ax.annotate(run["label"], (bx[-1], by[-1]),
                            textcoords="offset points", xytext=(8, 0),
                            color=SERIES[i % len(SERIES)], fontsize=9,
                            fontweight="bold", va="center")
    ax.set_title("Le retard derive-t-il au fil de la phrase ?", loc="left",
                 fontsize=13, fontweight="bold")
    ax.set_xlabel("position du mot dans l-extrait (s)")
    ax.set_ylabel("delai de figement (s)")
    ax.set_ylim(bottom=0)
    _dress(ax)
    fig.savefig(path)
    plt.close(fig)


def fig_cost(runs: list[dict], path: str) -> None:
    """Decode cost against buffer length: the re-decoding cost law."""
    fig, ax = plt.subplots(figsize=(10.5, 4.0))
    for i, run in enumerate(runs):
        cs = _cycles(run)
        x = [c["buffer_s"] for c in cs]
        y = [c["decode_ms"] for c in cs]
        ax.scatter(x, y, s=18, alpha=0.45, linewidths=0,
                   color=SERIES[i % len(SERIES)])
        if len(x) >= 4:
            a, b = np.polyfit(x, y, 1)
            xs = np.linspace(min(x), max(x), 50)
            ax.plot(xs, a * xs + b, lw=2.0, color=SERIES[i % len(SERIES)],
                    solid_capstyle="round")
            ax.annotate(f"{run['label']} : {b:.0f} ms + {a:.0f} ms/s de tampon",
                        (xs[-1], a * xs[-1] + b), textcoords="offset points",
                        xytext=(-4, 10), ha="right",
                        color=SERIES[i % len(SERIES)], fontsize=9,
                        fontweight="bold")
    ax.set_title("Ce que coute un decodage, selon la taille du tampon",
                 loc="left", fontsize=13, fontweight="bold")
    ax.set_xlabel("audio re-decode a ce cycle (s)")
    ax.set_ylabel("duree du decodage (ms)")
    ax.set_ylim(bottom=0)
    _dress(ax)
    fig.savefig(path)
    plt.close(fig)


def fig_churn(runs: list[dict], path: str) -> None:
    """How often a word on screen gets rewritten before it settles."""
    fig, ax = plt.subplots(figsize=(8.0, 4.0))
    buckets = ["0", "1", "2", "3 et +"]
    width = 0.8 / max(1, len(runs))
    for i, run in enumerate(runs):
        ch = [w["churn"] for w in _words(run)]
        n = max(1, len(ch))
        share = [
            100 * sum(1 for c in ch if c == 0) / n,
            100 * sum(1 for c in ch if c == 1) / n,
            100 * sum(1 for c in ch if c == 2) / n,
            100 * sum(1 for c in ch if c >= 3) / n,
        ]
        pos = np.arange(len(buckets)) + (i - (len(runs) - 1) / 2) * width
        # A 2 px surface gap keeps adjacent bars from fusing.
        ax.bar(pos, share, width=width * 0.92, color=SERIES[i % len(SERIES)],
               edgecolor=SURFACE, linewidth=2)
        for p, v in zip(pos, share):
            ax.text(p, v + 1.2, f"{v:.0f}", ha="center", color=INK_SOFT, fontsize=8)
        ax.bar([], [], color=SERIES[i % len(SERIES)], label=run["label"])
    ax.set_xticks(np.arange(len(buckets)))
    ax.set_xticklabels(buckets)
    ax.set_title("Reecritures subies par un mot avant de se figer", loc="left",
                 fontsize=13, fontweight="bold")
    ax.set_xlabel("nombre de reecritures")
    ax.set_ylabel("part des mots (%)")
    if len(runs) > 1:
        ax.legend(loc="upper right")
    _dress(ax)
    fig.savefig(path)
    plt.close(fig)


def fig_per_clip(runs: list[dict], path: str) -> None:
    """Commit latency per fixture: which material is hard, and for whom."""
    names = sorted({i["audio_name"] for i in runs[0]["items"]})
    fig, ax = plt.subplots(figsize=(10.5, 0.45 * len(names) + 2.4))
    height = 0.8 / max(1, len(runs))
    for i, run in enumerate(runs):
        vals = []
        for name in names:
            per = [it["summary"]["commit_p50_s"] for it in run["items"]
                   if it["audio_name"] == name
                   and not np.isnan(it["summary"]["commit_p50_s"])]
            vals.append(float(np.median(per)) if per else 0.0)
        pos = np.arange(len(names)) + (i - (len(runs) - 1) / 2) * height
        ax.barh(pos, vals, height=height * 0.92, color=SERIES[i % len(SERIES)],
                edgecolor=SURFACE, linewidth=2)
        for p, v in zip(pos, vals):
            ax.text(v + 0.03, p, f"{v:.2f} s", va="center", color=INK_SOFT,
                    fontsize=8)
        ax.barh([], [], color=SERIES[i % len(SERIES)], label=run["label"])
    ax.set_yticks(np.arange(len(names)))
    ax.set_yticklabels(names)
    ax.invert_yaxis()
    ax.set_xlim(right=ax.get_xlim()[1] * 1.18)  # room for the direct labels
    ax.set_title("Delai de figement, extrait par extrait (mediane des essais)",
                 loc="left", fontsize=13, fontweight="bold")
    ax.set_xlabel("secondes")
    if len(runs) > 1:
        ax.legend(loc="lower right")
    _dress(ax)
    fig.savefig(path)
    plt.close(fig)


SUMMARY_KEYS = [
    ("display_p50_s", "affichage p50", "s"),
    ("commit_p50_s", "figement p50", "s"),
    ("commit_p90_s", "figement p90", "s"),
    ("revised_pct", "mots repris", "%"),
    ("churn_per_word", "reecritures/mot", ""),
    ("decode_p50_ms", "decodage p50", "ms"),
    ("buffer_p90_s", "tampon p90", "s"),
    ("duty_pct", "GPU occupe", "%"),
    ("error_rate", "ecart au hors-ligne", "%"),
]


def fig_summary(runs: list[dict], path: str) -> None:
    """Every metric as a share of the reference.

    One axis, because the metrics have incompatible units -- seconds,
    milliseconds, percentages. Normalising to "reference = 100" is the only
    honest way to put them on the same scale, and the absolute values are
    printed on the bars so nothing is hidden behind the ratio.
    """
    base = runs[0]["median"]
    cands = runs[1:]
    rows = [(k, n, u) for k, n, u in SUMMARY_KEYS
            if base.get(k) is not None and not np.isnan(float(base[k]))]
    fig, ax = plt.subplots(figsize=(10.5, 0.52 * len(rows) + 2.4))
    height = 0.8 / max(1, len(cands))
    for i, run in enumerate(cands):
        vals, labels = [], []
        for k, _n, u in rows:
            b, c = float(base[k]), float(run["median"][k])
            vals.append(100.0 * c / b if b else 0.0)
            scale = 100.0 if u == "%" and k == "error_rate" else 1.0
            labels.append(f"{c*scale:.2f} contre {b*scale:.2f} {u}".strip())
        pos = np.arange(len(rows)) + (i - (len(cands) - 1) / 2) * height
        colour = SERIES[(i + 1) % len(SERIES)]
        ax.barh(pos, vals, height=height * 0.92, color=colour,
                edgecolor=SURFACE, linewidth=2)
        for p, v, lab in zip(pos, vals, labels):
            ax.text(max(v, 100) + 2, p, f"{v:.0f} %   {lab}", va="center",
                    color=INK_SOFT, fontsize=8)
        ax.barh([], [], color=colour, label=run["label"])
    ax.axvline(100, color=SERIES[0], lw=2.0)
    ax.annotate(f"reference : {runs[0]['label']}", (100, len(rows) - 0.4),
                textcoords="offset points", xytext=(6, 0), color=SERIES[0],
                fontsize=9, fontweight="bold")
    ax.set_yticks(np.arange(len(rows)))
    ax.set_yticklabels([n for _k, n, _u in rows])
    ax.invert_yaxis()
    ax.set_xlabel("part de la reference (%) -- sous 100, le candidat fait mieux")
    ax.set_title("Chaque metrique rapportee a la version etablie", loc="left",
                 fontsize=13, fontweight="bold")
    if len(cands) > 1:
        ax.legend(loc="lower right")
    _dress(ax)
    fig.savefig(path)
    plt.close(fig)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("labels", nargs="+", help="reference d-abord, puis les candidats")
    args = p.parse_args()

    os.makedirs(CHARTS, exist_ok=True)
    runs = [bench.find_run(lab) for lab in args.labels]
    for r in runs:
        n = sum(len(i["words"]) for i in r["items"])
        print(f"{r['label']:22s} {r['git']['commit']:9s} "
              f"{len(r['items']):3d} replays, {n:5d} mots mesures")

    made = []
    for name, fn in (
        ("01_latence_ecdf.png", fig_ecdf),
        ("02_derive.png", fig_timeline),
        ("03_cout_decodage.png", fig_cost),
        ("04_reecritures.png", fig_churn),
        ("05_par_extrait.png", fig_per_clip),
    ):
        path = os.path.join(CHARTS, name)
        fn(runs, path)
        made.append(path)
    if len(runs) > 1:
        path = os.path.join(CHARTS, "06_synthese.png")
        fig_summary(runs, path)
        made.append(path)

    print()
    for m in made:
        print("ecrit :", m)


if __name__ == "__main__":
    main()

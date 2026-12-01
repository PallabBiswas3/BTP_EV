"""Build the four Experiments panels of the poster from poster/results/*.json.

Each panel is a vector PDF drawn at its printed A0 size (about 189 x 135 mm), so font sizes are
real poster sizes. Colours are the dashboard SERIES palette (validated for colour-vision
deficiency); every series also has its own line style and a legend entry.

    python poster/experiments/make_figures.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "backend"))

from simulation.papers.plotting import SERIES, REFERENCE_INK, GRID  # noqa: E402
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

RESULTS = ROOT / "poster" / "results"
FIGS = ROOT / "poster" / "figures"
W, H = 7.45, 5.3          # inches: one Experiments panel at A0 scale
STYLES = ["-", "--", "-.", ":", (0, (5, 1, 1, 1))]


def style():
    plt.rcParams.update({
        "font.family": "Segoe UI", "mathtext.fontset": "cm",
        "font.size": 21, "axes.titlesize": 23, "axes.labelsize": 22,
        "xtick.labelsize": 19, "ytick.labelsize": 19, "legend.fontsize": 18,
        "axes.edgecolor": "#8a867d", "axes.labelcolor": REFERENCE_INK, "text.color": REFERENCE_INK,
        "xtick.color": REFERENCE_INK, "ytick.color": REFERENCE_INK,
        "axes.grid": True, "grid.color": GRID, "grid.linewidth": 1.0,
        "axes.spines.top": False, "axes.spines.right": False,
        "lines.linewidth": 3.2, "legend.frameon": False, "legend.handlelength": 2.6,
        "savefig.bbox": "tight", "savefig.pad_inches": 0.05, "pdf.fonttype": 42,
    })


def load(tag):
    path = RESULTS / f"{tag}.json"
    if not path.exists():
        return None
    r = json.loads(path.read_text())
    return r if r.get("status") == "ok" else None


def prices(r):
    """(n_updates + 1) x m array of prices including the start price."""
    names = list(r["stations"])
    p = np.array([r["stations"][s]["psi"] for s in names]).T
    start = np.array([r["settings"]["psi0"]] * len(names))
    for k, s in enumerate(names):
        start[k] += _perturb(r).get(s, 0.0)
    return names, np.vstack([start, p])


def _perturb(r):
    spec = r["settings"].get("perturb")
    return {} if not spec else {k: float(v) for k, v in (i.split("=") for i in spec.split(","))}


def static_fixed_point(network="i", mu=None):
    from run_pricing import load_network
    from static_equilibrium import StaticModel
    net, _ = load_network(network, mu)
    model = StaticModel(net)
    psi, _ = model.fixed_point({s: 0.35 for s in model.stations})
    J = model.jacobian(psi)
    return model, psi, J


def finish(fig, ax, name, title):
    ax.set_title(title, loc="left", fontweight="bold", pad=10)
    FIGS.mkdir(parents=True, exist_ok=True)
    fig.savefig(FIGS / f"{name}.pdf")
    plt.close(fig)
    print("wrote", FIGS / f"{name}.pdf")


# ------------------------------------------------------------------ (a) look-ahead
def panel_a(psi_star):
    fig, ax = plt.subplots(figsize=(W, H))
    target = np.array(list(psi_star.values()))
    runs = [("e1_H1", "B, $H=1$"), ("e1_H2", "B, $H=2$"), ("e1_H5", "B, $H=5$"), ("e1_H10", "B, $H=10$"),
            ("e1_Heq", r"A (tol. $10^{-6}$)")]
    for i, (tag, label) in enumerate(runs):
        r = load(tag)
        if r is None:
            continue
        _, p = prices(r)
        dist = np.max(np.abs(p - target), axis=1)
        ax.semilogy(np.arange(len(dist)), dist, color=SERIES[i], ls=STYLES[i], label=label)
    ax.set_xlabel("price update $k$")
    ax.set_ylabel(r"$\max_s|\psi_s^k-\psi_s^\ast|$")
    ax.set_ylim(1e-5, 3.0)
    ax.legend(loc="upper right", ncol=2, fontsize=16, columnspacing=1.0, handlelength=2.0)
    finish(fig, ax, "panel_a_lookahead", r"(a) Look-ahead $H$: distance to $\psi^\ast$")


# ------------------------------------------------------------------ (b) gain
def panel_b(psi_star, J, approach="A"):
    """Price step size |psi^{k+1} - psi^k| (stationarity residual times kappa) for several gains,
    with the predicted geometric rate rho(I + kappa J)^k drawn dashed from update 10."""
    fig, ax = plt.subplots(figsize=(W, H))
    lam = np.linalg.eigvals(J)
    for i, k in enumerate([0.10, 0.19, 0.22, 0.25]):
        r = load(f"e2_{approach}_k{k:.2f}")
        if r is None:
            continue
        _, p = prices(r)
        step = np.max(np.abs(np.diff(p, axis=0)), axis=1)
        kk = np.arange(1, len(step) + 1)
        rho = np.max(np.abs(1 + k * lam))
        ax.semilogy(kk, step, color=SERIES[i], ls="-",
                    label=fr"$\kappa={k:.2f}$, predicted rate ${rho:.2f}$")
        k0 = 10
        ax.semilogy(kk[k0 - 1:], step[k0 - 1] * rho ** (kk[k0 - 1:] - k0), color=SERIES[i],
                    ls=(0, (2, 2)), lw=2.0)
    ax.set_xlabel("price update $k$")
    ax.set_ylabel(r"step $\max_s|\psi_s^{k}-\psi_s^{k-1}|$")
    ax.set_ylim(1e-9, 1.0)
    ax.legend(loc="lower left", title=r"solid: loop;  dashed: predicted rate $\rho(I+\kappa J)$",
              title_fontsize=14, fontsize=15, labelspacing=0.25, borderaxespad=0.2)
    title = r"(b) Gain $\kappa$ vs $\kappa^\ast=0.207$ (Approach A)" if approach == "A" else \
        r"(b') Gain $\kappa$, Approach B ($H=1$)"
    finish(fig, ax, f"panel_b_gain{'' if approach == 'A' else '_B'}", title)


# ------------------------------------------------------------------ (c) capacity
def panel_c():
    fig, ax = plt.subplots(figsize=(W, H))
    # Draw the busiest series (largest gain) first and thinnest, so the others stay visible.
    for i, k, lw, ls in [(2, 0.2, 1.8, "-"), (1, 0.1, 3.0, "--"), (0, 0.05, 3.4, "-")]:
        r = load(f"e3_mu0.5_k{k:g}")
        if r is None:
            continue
        names, p = prices(r)
        j = names.index("Sshared1")
        ax.plot(np.arange(len(p)), p[:, j], color=SERIES[i], ls=ls, lw=lw, label=fr"$\kappa={k:g}$")
    ax.set_xlabel("price update $k$")
    ax.set_ylabel(r"price of $S_4$, $\psi_{S_4}$")
    ax.set_ylim(0.34, 0.69)
    h, lab = ax.get_legend_handles_labels()
    ax.legend(h[::-1], lab[::-1], loc="upper center", ncol=3, fontsize=16, columnspacing=1.2,
              handlelength=1.8, title=r"up-step when saturated: $\kappa\mu_s$", title_fontsize=15)
    finish(fig, ax, "panel_c_capacity", r"(c) Capacity $\mu_s=0.5$: price cycles")


# ------------------------------------------------------------------ (d) priced out
def panel_d():
    fig, ax = plt.subplots(figsize=(W, H))
    runs = [("e5_i3_p0.5_H1", r"$\psi_0=0.5,\ H=1$"), ("e5_i3_p0.3_H1", r"$\psi_0=0.3,\ H=1$"),
            ("e5_i3_p0.2_H1", r"$\psi_0=0.2,\ H=1$"), ("e5_i3_p0.5_H5", r"$\psi_0=0.5,\ H=5$")]
    for i, (tag, label) in enumerate(runs):
        r = load(tag)
        if r is None:
            continue
        names, p = prices(r)
        j = names.index("S2")
        rho = r["final_rho"]["S2"]
        ax.plot(np.arange(len(p)), p[:, j], color=SERIES[i], ls=STYLES[i],
                label=f"{label}: final $\\rho_{{S_2}}={rho:.2f}$")
    ax.set_xlabel("price update $k$")
    ax.set_ylabel(r"price of $S_2$, $\psi_{S_2}$")
    ax.legend(loc="center right", bbox_to_anchor=(1.0, 0.47), fontsize=15, labelspacing=0.25)
    finish(fig, ax, "panel_d_pricedout", "(d) Priced-out station stalls")


# ------------------------------------------------------------------ (S) fixed-price orbit at capacity
def panel_orbit():
    path = RESULTS / "e0_orbit.json"
    if not path.exists():
        return
    o = json.loads(path.read_text())
    from run_pricing import load_network
    from static_equilibrium import StaticModel
    net, _ = load_network("i", o["mu"])
    eq = StaticModel(net).solve(o["psi"])
    q_long = np.array(o["queue"]["Sshared1"])          # 30 000 time units, sampled every 50
    fine = json.loads((RESULTS / "e0_orbit_fine.json").read_text())   # 3 000 units, every 5
    t = np.array(fine["t"]) - fine["t"][0] + (fine["t"][1] - fine["t"][0])
    q = np.array(fine["queue"]["Sshared1"])
    keep = t <= 640
    fig, ax = plt.subplots(figsize=(W, H))
    ax.plot(t[keep], q[keep], color=SERIES[0], label=r"simulated queue $Q_{S_4}(t)$")
    ax.axhline(eq.queue["Sshared1"], color=REFERENCE_INK, ls="--", lw=2.4,
               label=fr"rest point (Thm 1): {eq.queue['Sshared1']:.4f}")
    ax.axhline(q_long.mean(), color=SERIES[1], ls=":", lw=2.6,
               label=f"time average: {q_long.mean():.4f}")
    ax.set_ylim(0, 0.24)
    ax.set_xlabel(r"time since $t=150\,000$")
    ax.set_ylabel(r"queue at $S_4$")
    ax.legend(loc="upper right", fontsize=15, labelspacing=0.3)
    finish(fig, ax, "supp_orbit", r"Fixed price, $\mu_s=0.5$: traffic orbit")


if __name__ == "__main__":
    style()
    model, psi_star, J = static_fixed_point()
    panel_a(psi_star)
    panel_b(psi_star, J)
    panel_b(psi_star, J, approach="B")
    panel_c()
    panel_d()
    panel_orbit()

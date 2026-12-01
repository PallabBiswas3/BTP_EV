"""Numerical checks of Theorems 1-3 that need no new long runs; prints the numbers quoted in
the supplement and writes them to poster/results/theorem_checks.json.

    python poster/experiments/check_theorems.py
"""
import json
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_pricing import load_network, RESULTS, path_flows  # noqa: E402
from static_equilibrium import StaticModel, critical_gain  # noqa: E402

out = {}

# ---- Theorem 1, capacity case: fixed price 0.337, mu_s = 0.5 (e0 run) vs programme (8)
r = json.loads((RESULTS / "e0_fixed_mu0.5.json").read_text())
net, _ = load_network("i", 0.5)
model = StaticModel(net)
psi = r["final_psi"]
eq = model.solve(psi)
sim_f = r["path_flow_final"]
df = max(abs(sim_f[p] - eq.f[model.pidx[p]]) for p in model.paths if p in sim_f)
out["thm1_capacity"] = {
    "kkt_residual": eq.kkt_residual,
    "max_route_flow_diff": df,
    "rho_sim": r["final_rho"], "rho_prog": eq.rho,
    "queue_sim": {s: r["stations"][s]["queue"][-1] for s in model.stations},
    "queue_prog": eq.queue, "nu": eq.nu,
}

# ---- Theorem 1, no capacity binding, at the Approach-A final prices (e1_Heq)
r = json.loads((RESULTS / "e1_Heq.json").read_text())
net2, _ = load_network("i", None)
m2 = StaticModel(net2)
eq2 = m2.solve(r["final_psi"])
df2 = max(abs(r["path_flow_final"][p] - eq2.f[m2.pidx[p]]) for p in m2.paths if p in r["path_flow_final"])
out["thm1_free"] = {"kkt_residual": eq2.kkt_residual, "max_route_flow_diff": df2}

# ---- Theorem 2: vector field identical under psi + c 1 at random states
rng = np.random.default_rng(0)
worst = 0.0
for _ in range(200):
    x = np.abs(rng.normal(0.5, 0.5, net2.N_STATES))
    p = {s: float(rng.uniform(0.2, 0.8)) for s in net2.stations}
    c = float(rng.uniform(-0.15, 0.5))
    pc = {s: v + c for s, v in p.items()}
    worst = max(worst, float(np.max(np.abs(net2.dynamics(0.0, x, p) - net2.dynamics(0.0, x, pc)))))
out["thm2_max_field_diff"] = worst

# ---- Theorem 2, trajectory form: advance 10 intervals of h under psi and psi + 0.25
s0 = net2.initial_state()
p = {s: 0.35 for s in net2.stations}; p["S2"] = 0.29
xa = net2.advance(s0, 0.0, p, 15000.0, 1)
xb = net2.advance(s0, 0.0, {s: v + 0.25 for s, v in p.items()}, 15000.0, 1)
out["thm2_traj_diff_t15000"] = float(np.max(np.abs(xa - xb)))

# ---- Theorem 3a: fixed point and critical gain
psi_star, res = m2.fixed_point({s: 0.35 for s in m2.stations})
J = m2.jacobian(psi_star)
lam, kstar = critical_gain(J)
out["thm3a"] = {"psi_star": psi_star, "fixed_point_residual": res,
                "eig": sorted(lam.real.tolist()), "kappa_star": kstar,
                "sym_part_max_eig": float(np.max(np.linalg.eigvalsh((J + J.T) / 2)))}

# ---- Theorem 3b: price up-steps in the capacity runs
for tag in ("e3_mu0.5_k0.05", "e3_mu0.5_k0.1", "e3_mu0.5_k0.2"):
    path = RESULTS / f"{tag}.json"
    if not path.exists():
        continue
    r = json.loads(path.read_text())
    if r["status"] != "ok":
        continue
    k = r["settings"]["kappa"]
    steps = {}
    for s, h in r["stations"].items():
        psi_hist = np.array([r["settings"]["psi0"]] + h["psi"])
        d = np.diff(psi_hist)
        sat = np.isclose(d, k * 0.5, atol=1e-9)
        steps[s] = {"n_steps_equal_kappa_mu": int(sat.sum()), "max_up": float(d.max()),
                    "min_down": float(d.min()), "last5_psi": psi_hist[-5:].round(4).tolist()}
    out[f"thm3b_{tag}"] = steps

def show(o, ind=""):
    for k, v in o.items():
        if isinstance(v, dict):
            print(ind + str(k)); show(v, ind + "  ")
        else:
            print(f"{ind}{k}: {v}")
show(out)
(RESULTS / "theorem_checks.json").write_text(json.dumps(out, indent=1, default=float))

"""Fixed-price traffic at capacity (mu_s = 0.5, psi = 0.337): continue the e0 run from its final
state with fine sampling, to see the orbit around the rest point of Theorem 1.

Uses the frozen ChargingNetwork.advance unchanged. Writes poster/results/e0_orbit.json.
    python -u poster/experiments/orbit_capacity.py [--span 30000] [--dt 50]
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_pricing import load_network, RESULTS, path_flows  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--span", type=float, default=30000.0)
ap.add_argument("--dt", type=float, default=50.0)
ap.add_argument("--out", default="e0_orbit")
args = ap.parse_args()

import sim  # noqa: E402

r = json.loads((RESULTS / "e0_fixed_mu0.5.json").read_text())
net, _ = load_network("i", 0.5)
psi = r["final_psi"]
state, t = np.array(r["final_state"]), float(r["t_end"])
n = int(round(args.span / args.dt))
rec = {"t": [], "queue": {s: [] for s in net.stations}, "rho": {s: [] for s in net.stations},
       "flow": {p: [] for p in net.paths} if hasattr(net, "paths") else {}}
flows = {}
t0 = time.perf_counter()
for k in range(n):
    state = net.advance(state, t, psi, args.dt, 1)
    t += args.dt
    _, rho, occ = sim.station_metrics(net, psi, state)
    rec["t"].append(t)
    for s in net.stations:
        rec["queue"][s].append(float(sim._station_queue(net, s, occ[s])))
        rec["rho"][s].append(float(rho[s]))
    for p, q in path_flows(net, state, t).items():
        flows.setdefault(p, []).append(q)
    if (k + 1) % 50 == 0:
        print(f"{k + 1}/{n} t={t:.0f} Q4={rec['queue']['Sshared1'][-1]:.4f} "
              f"({time.perf_counter() - t0:.0f}s)", flush=True)
rec["flow"] = flows
rec["psi"] = psi
rec["mu"] = 0.5
(RESULTS / f"{args.out}.json").write_text(json.dumps(rec))
print("done", time.perf_counter() - t0)

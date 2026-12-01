"""Run one ICC-12 poster experiment on the exact source model and save its history as JSON.

Strategic runs call the frozen `sim.outer_loop` unchanged. Fixed-price runs call the frozen
`ChargingNetwork.advance` with a constant price vector, one interval h at a time. Nothing in
`backend/network_engine.py` or `backend/sim.py` is modified.

Examples (run from the repository root):
    python -u poster/experiments/run_pricing.py --tag e1_H1  --horizon 1
    python -u poster/experiments/run_pricing.py --tag e1_Heq --horizon eq --workers 6
    python -u poster/experiments/run_pricing.py --tag e3_fixed_mu0.4 --mu 0.4 --fixed-price 0.337
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

import numpy as np  # noqa: E402

RESULTS = ROOT / "poster" / "results"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load_network(name: str, mu: float | None):
    from simulation.scenarios.loader import build_network_from_data

    data = json.loads((BACKEND / "networks" / f"{name}.json").read_text())
    if mu is not None:
        for st in data["stations"]:
            st["mu_s"] = float(mu)
    return build_network_from_data(data), data


def path_flows(net, state, t):
    """q_p = lambda_g * y_p / sum_g y, as in ChargingNetwork.dynamics; a one-route group
    has no y state and carries its whole demand."""
    d = net._unpack(state)
    out = {}
    for (od, c), pids in net.groups.items():
        lam = next(o["lam_fn"](t) * o["class_shares"][c] for o in net.ods if o["name"] == od)
        if len(pids) == 1:
            out[pids[0]] = float(lam)
            continue
        ys = np.array([d["y"][p] for p in pids])
        fr = ys / ys.sum() if ys.sum() > 1e-12 else np.full(len(pids), 1.0 / len(pids))
        for p, f in zip(pids, fr):
            out[p] = float(lam * f)
    return out


def traveller_cost(net, psi, state, t):
    """U = sum over all groups and routes of q_p * C_p (report eq. usercost), at time t."""
    cost = net._path_costs(net._unpack(state), t, psi)
    return float(sum(q * cost[p] for p, q in path_flows(net, state, t).items()))


def parse_perturb(spec):
    """'S1=0.01,Sshared1=0.01' -> {'S1': 0.01, 'Sshared1': 0.01}"""
    if not spec:
        return {}
    return {k.strip(): float(v) for k, v in (item.split("=") for item in spec.split(","))}


def run_strategic(net, args):
    import sim

    horizon = "eq" if args.horizon == "eq" else int(args.horizon)
    perturb = parse_perturb(args.perturb)
    common = dict(t_end=args.t_end, h=args.h, ctrl_horizon=horizon, kappa=args.kappa,
                  delta=args.delta, dt_outer=1.0, profit_mode=args.profit_mode,
                  parallel=True, n_workers=args.workers, psi0=args.psi0)
    if perturb:
        # Unequal starting prices: the repository's adapter loop, which calls the source's
        # forecast job, metrics and advance unchanged and is tested to equal sim.outer_loop
        # when no price bounds are given.
        from simulation.pricing.bounded_loop import bounded_outer_loop
        start = {s: args.psi0 + perturb.get(s, 0.0) for s in net.stations}
        res = bounded_outer_loop(net, initial_prices=start, **common)
    else:
        res = sim.outer_loop(net, **common)
    hist = res["hist"]
    stations = list(net.stations)
    return {
        "stations": {s: {k: [float(v) for v in hist[s][k]] for k in hist[s]} for s in stations},
        "wardrop": {f"{k[0]}|{k[1]}": [float(v) for v in vals] for k, vals in hist["wardrop"].items()},
        "path_y": {p: [float(v) for v in vals] for p, vals in hist["path_y"].items()},
        "total_revenue": [float(v) for v in hist["total_revenue"]],
        "final_psi": {s: float(v) for s, v in res["psi"].items()},
        "final_profit": {s: float(v) for s, v in res["profit"].items()},
        "final_rho": {s: float(v) for s, v in res["rho"].items()},
        "final_state": [float(v) for v in res["state"]],
        "t_end": float(res["t_end"]),
        "traveller_cost_final": traveller_cost(net, res["psi"], res["state"], res["t_end"]),
        "path_flow_final": path_flows(net, res["state"], res["t_end"]),
    }


def run_fixed(net, args):
    import sim

    stations = list(net.stations)
    psi = {s: float(args.fixed_price) for s in stations}
    state, t = net.initial_state(), 0.0
    hist = {s: {"psi": [], "rho": [], "occ": [], "profit": [], "queue": []} for s in stations}
    wardrop = {f"{k[0]}|{k[1]}": [] for k in net.game_groups}
    n_steps = int(round(args.t_end / args.h))
    for step in range(n_steps):
        state = net.advance(state, t, psi, args.h, 1)
        t += args.h
        profit, rho, occ = sim.station_metrics(net, psi, state)
        for s in stations:
            hist[s]["psi"].append(psi[s])
            hist[s]["rho"].append(float(rho[s]))
            hist[s]["occ"].append(float(occ[s]))
            hist[s]["profit"].append(float(profit[s]))
            hist[s]["queue"].append(float(sim._station_queue(net, s, occ[s])))
        for k, v in sim._wardrop_spreads(net, psi, state).items():
            wardrop[f"{k[0]}|{k[1]}"].append(float(v))
        print(f"  fixed step {step + 1}/{n_steps} t={t:.0f} rho="
              + ", ".join(f"{s}={hist[s]['rho'][-1]:.3f}" for s in stations), flush=True)
    profit, rho, occ = sim.station_metrics(net, psi, state)
    return {
        "stations": hist, "wardrop": wardrop,
        "final_psi": psi,
        "final_profit": {s: float(v) for s, v in profit.items()},
        "final_rho": {s: float(v) for s, v in rho.items()},
        "final_state": [float(v) for v in state],
        "t_end": t,
        "traveller_cost_final": traveller_cost(net, psi, state, t),
        "path_flow_final": path_flows(net, state, t),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", required=True, help="output name: poster/results/<tag>.json")
    ap.add_argument("--network", default="i", help="bundled network id (default: base network i)")
    ap.add_argument("--horizon", default="1", help="look-ahead H in intervals, or 'eq' (Approach A gradient)")
    ap.add_argument("--kappa", type=float, default=0.1)
    ap.add_argument("--delta", type=float, default=0.02)
    ap.add_argument("--psi0", type=float, default=0.5)
    ap.add_argument("--h", type=float, default=1500.0)
    ap.add_argument("--t-end", type=float, default=75000.0)
    ap.add_argument("--profit-mode", choices=["end", "mean"], default="end")
    ap.add_argument("--mu", type=float, default=None, help="override mu_s of every station")
    ap.add_argument("--fixed-price", type=float, default=None, help="uniform fixed price instead of strategic pricing")
    ap.add_argument("--workers", type=int, default=None, help="forecast worker processes (default 2 x stations)")
    ap.add_argument("--perturb", default=None, help="add to psi0 per station, e.g. 'S1=0.01,Sshared1=0.01'")
    args = ap.parse_args()

    RESULTS.mkdir(parents=True, exist_ok=True)
    net, data = load_network(args.network, args.mu)
    record = {
        "tag": args.tag,
        "settings": vars(args),
        "network_sha256": hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest(),
        "source_sha256": {f: _sha(BACKEND / f) for f in ("network_engine.py", "sim.py")},
        "n_states": int(net.N_STATES),
        "cpu_count": os.cpu_count(),
        "started": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    t0 = time.perf_counter()
    try:
        out = run_fixed(net, args) if args.fixed_price is not None else run_strategic(net, args)
        record.update(out)
        record["status"] = "ok"
    except Exception as exc:  # solver failure is a result (e.g. no steady state at low capacity)
        record["status"] = "failed"
        record["error"] = f"{type(exc).__name__}: {exc}"
    record["wall_seconds"] = time.perf_counter() - t0
    path = RESULTS / f"{args.tag}.json"
    path.write_text(json.dumps(record, indent=1))
    print(f"[{args.tag}] {record['status']} in {record['wall_seconds']:.1f} s -> {path}", flush=True)
    if record["status"] == "ok":
        print(f"[{args.tag}] final psi: " + ", ".join(f"{s}={v:.4f}" for s, v in record["final_psi"].items()))


if __name__ == "__main__":
    main()

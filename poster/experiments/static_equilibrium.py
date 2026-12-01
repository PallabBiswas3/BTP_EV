"""Static (fixed-price) equilibrium of the source model, computed as the convex programme of
Theorem 1, and the quantities of Theorem 3 derived from it.

For fixed prices psi and constant demand, Theorem 1 says the rest points of the network ODE are
the KKT points of

    min_f  Phi(f) = sum_{roads e} int_0^{f_e} lt_e(z) dz + sum_s (phi0_s + gamma psi_s) f_s     (8)
    s.t.   sum_{p in P_g} f_p = lambda_g,   f_p >= 0,   f_s <= mu_s,

where f_p are route flows, f_e = sum_{p contains e} f_p, and lt_e(z) is the road latency of the
engine evaluated at the steady-state occupancy z / a_e. The multiplier nu_s of f_s <= mu_s
gives the queue Q_s = mu_s nu_s / alpha.

Everything is read from a built `ChargingNetwork` (same route sets, same parameters, same
clipped latency); the frozen source files are not modified.
"""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from scipy.optimize import minimize, root

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

R_MAX = 0.999999  # latency ratio clip used by network_engine.latency


@dataclass
class Equilibrium:
    f: np.ndarray            # route flows, ordered as StaticModel.paths
    rho: dict                # station throughput (= station flow)
    nu: dict                 # capacity multipliers (0 for unsaturated stations)
    queue: dict              # Q_s = mu_s nu_s / alpha
    pi: dict                 # minimum route cost of each group
    kkt_residual: float      # max violation of the KKT conditions


class StaticModel:
    def __init__(self, net):
        self.net = net
        G, p = net.G, net.defaults
        self.alpha, self.gamma = p["alpha"], p["gamma"]
        self.groups = list(net.groups.items())                  # [((od, c), [pid, ...]), ...]
        self.paths = [pid for _, pids in self.groups for pid in pids]
        self.pidx = {pid: i for i, pid in enumerate(self.paths)}
        self.stations = list(net.stations)                      # station names
        self.st_edge = dict(net.stations)
        edge_to_station = {e: s for s, e in self.st_edge.items()}
        roads = sorted({e for pid in self.paths for e in net.path_edges[pid]
                        if G.edges[e]["kind"] == "road"}, key=str)
        self.roads = roads
        self.ridx = {e: i for i, e in enumerate(roads)}
        nP, nR, nS = len(self.paths), len(roads), len(self.stations)
        self.A_road = np.zeros((nR, nP))       # road-path incidence
        self.A_st = np.zeros((nS, nP))         # station-path incidence
        self.path_station = [None] * nP
        for pid, i in self.pidx.items():
            for e in net.path_edges[pid]:
                if G.edges[e]["kind"] == "road":
                    self.A_road[self.ridx[e], i] += 1.0
                else:
                    s = edge_to_station[e]
                    self.A_st[self.stations.index(s), i] = 1.0
                    self.path_station[i] = s
        self.l0 = np.array([G.edges[e]["l0"] for e in roads])
        self.cap = np.array([G.edges[e]["a"] * G.edges[e]["L"] for e in roads])  # flow at ratio 1
        self.mu = np.array([G.edges[self.st_edge[s]]["mu_s"] for s in self.stations])
        self.a_s = np.array([G.edges[self.st_edge[s]]["a_s"] for s in self.stations])
        self.c_s = np.array([G.edges[self.st_edge[s]]["c_s"] for s in self.stations])
        self.phi0 = np.array([G.edges[self.st_edge[s]]["phi0"] for s in self.stations])
        self.lam = {}
        for od in net.ods:
            for c, share in od["class_shares"].items():
                self.lam[(od["name"], c)] = share * od["lam_fn"](0.0)
        self.B = np.zeros((len(self.groups), nP))  # group-path incidence
        for g, (_, pids) in enumerate(self.groups):
            for pid in pids:
                self.B[g, self.pidx[pid]] = 1.0
        self.demand = np.array([self.lam[k] for k, _ in self.groups])

    # ------------------------------------------------------------------ costs
    def road_latency(self, fr):
        r = np.clip(fr / self.cap, 0.0, R_MAX)
        return self.l0 * r / (1.0 - r)

    def road_potential(self, fr):
        r = fr / self.cap
        rc = np.clip(r, 0.0, R_MAX)
        inside = self.cap * self.l0 * (-np.log1p(-rc) - rc)
        extra = np.where(r > R_MAX, (fr - R_MAX * self.cap) * self.l0 * R_MAX / (1 - R_MAX), 0.0)
        return inside + extra

    def station_price_cost(self, psi):
        return self.phi0 + self.gamma * np.array([psi[s] for s in self.stations])

    def free_cost(self, f, psi):
        """C0_p: route cost without the waiting term (the gradient of Phi)."""
        return self.A_road.T @ self.road_latency(self.A_road @ f) + self.A_st.T @ self.station_price_cost(psi)

    def potential(self, f, psi):
        return self.road_potential(self.A_road @ f).sum() + self.station_price_cost(psi) @ (self.A_st @ f)

    # ------------------------------------------------------------------ solve (8)
    def solve(self, psi, f0=None):
        nP = len(self.paths)
        if f0 is None:
            f0 = self.B.T @ (self.demand / self.B.sum(axis=1))          # equal split
        cons = [{"type": "eq", "fun": lambda f: self.B @ f - self.demand, "jac": lambda f: self.B}]
        if len(self.stations):
            cons.append({"type": "ineq", "fun": lambda f: self.mu - self.A_st @ f,
                         "jac": lambda f: -self.A_st})
        res = minimize(lambda f: self.potential(f, psi), f0, jac=lambda f: self.free_cost(f, psi),
                       method="SLSQP", bounds=[(0, None)] * nP, constraints=cons,
                       options={"ftol": 1e-15, "maxiter": 2000})
        over = np.max(self.A_st @ res.x - self.mu, initial=0.0)
        if over > 1e-6 or np.max(np.abs(self.B @ res.x - self.demand)) > 1e-6:
            raise ValueError(f"programme (8) infeasible: capacity exceeded by {over:.3g} "
                             "(no rest point, Theorem 1(iii))")
        # Active-set refinement; try progressively looser saturation detection.
        best = None
        for sat_tol in (1e-7, 1e-5, 1e-3):
            eq = self._polish(res.x, psi, sat_tol=sat_tol)
            if best is None or eq.kkt_residual < best.kkt_residual:
                best = eq
            if eq.kkt_residual < 1e-10:
                break
        return best

    def _polish(self, f, psi, tol_used=1e-9, sat_tol=1e-7):
        """Newton on the KKT system restricted to the active set found by SLSQP."""
        used = np.where(f > tol_used)[0]
        sat = [k for k in range(len(self.stations)) if self.A_st[k] @ f > self.mu[k] - sat_tol]
        nG, nU, nV = len(self.groups), len(used), len(sat)
        gid = np.argmax(self.B[:, used], axis=0)           # group of each used route

        def eqs(z):
            fu, pi, nu = z[:nU], z[nU:nU + nG], z[nU + nG:]
            full = np.zeros(len(self.paths)); full[used] = fu
            c0 = self.free_cost(full, psi)[used]
            nu_full = np.zeros(len(self.stations)); nu_full[sat] = nu
            wait = (self.A_st[:, used].T @ nu_full)
            r1 = c0 + wait - pi[gid]
            r2 = self.B[:, used] @ fu - self.demand
            r3 = self.A_st[sat][:, used] @ fu - self.mu[sat]
            return np.concatenate([r1, r2, r3])

        c0 = self.free_cost(f, psi)
        pi0 = np.array([c0[used][gid == g].min() if np.any(gid == g) else 0.0 for g in range(nG)])
        z0 = np.concatenate([f[used], pi0, np.zeros(nV)])
        sol = root(eqs, z0, method="hybr", tol=1e-14)
        # Judge by the residual itself: hybr reports failure when tol is below what it can
        # certify, even after reaching machine-precision residuals.
        z = sol.x if np.all(np.isfinite(sol.x)) and np.max(np.abs(eqs(sol.x))) < 1e-10 else z0
        fu, pi, nu = z[:nU], z[nU:nU + nG], z[nU + nG:]
        full = np.zeros(len(self.paths)); full[used] = fu
        nu_full = np.zeros(len(self.stations)); nu_full[sat] = nu
        # KKT check over all routes: reduced cost >= 0, equality on used routes, nu >= 0
        cost = self.free_cost(full, psi) + self.A_st.T @ nu_full
        gid_all = np.argmax(self.B, axis=0)
        reduced = cost - pi[gid_all]
        viol = max(np.max(np.abs(eqs(z))), max(0.0, -reduced.min()), max(0.0, -nu_full.min(initial=0.0)),
                   max(0.0, -full.min()))
        rho = dict(zip(self.stations, self.A_st @ full))
        return Equilibrium(
            f=full, rho=rho, nu=dict(zip(self.stations, nu_full)),
            queue={s: self.mu[k] * nu_full[k] / self.alpha for k, s in enumerate(self.stations)},
            pi={key: pi[g] for g, (key, _) in enumerate(self.groups)}, kkt_residual=float(viol))

    # ------------------------------------------------------------------ pricing game (Approach A)
    def profits(self, psi, eq=None):
        eq = eq or self.solve(psi)
        return {s: (psi[s] - self.c_s[k]) * eq.rho[s] for k, s in enumerate(self.stations)}

    def gradient(self, psi, delta=0.02):
        """F_delta(psi): the finite-difference gradient of eq. (7) on equilibrium profits."""
        g = {}
        for k, s in enumerate(self.stations):
            hi = dict(psi); hi[s] = psi[s] + delta
            lo = dict(psi); lo[s] = max(psi[s] - delta, 0.0)
            g[s] = (self.profits(hi)[s] - self.profits(lo)[s]) / (hi[s] - lo[s])
        return g

    def fixed_point(self, psi0, delta=0.02, tol=1e-12):
        """Solve F_delta(psi) = 0 (an interior rest point of Approach A)."""
        names = self.stations
        F = lambda v: np.array(list(self.gradient(dict(zip(names, v)), delta).values()))
        sol = root(F, np.array([psi0[s] for s in names]), method="hybr", tol=tol)
        return dict(zip(names, sol.x)), float(np.max(np.abs(F(sol.x))))

    def jacobian(self, psi, delta=0.02, eps=1e-4):
        names = self.stations
        J = np.zeros((len(names), len(names)))
        for j, s in enumerate(names):
            hi = dict(psi); hi[s] += eps
            lo = dict(psi); lo[s] -= eps
            J[:, j] = (np.array(list(self.gradient(hi, delta).values()))
                       - np.array(list(self.gradient(lo, delta).values()))) / (2 * eps)
        return J


def critical_gain(J):
    """kappa* = min_i 2|Re l_i| / |l_i|^2 (Theorem 3a); requires Re l_i < 0 for all i."""
    lam = np.linalg.eigvals(J)
    if np.any(lam.real >= 0):
        return lam, None
    return lam, float(np.min(2 * np.abs(lam.real) / np.abs(lam) ** 2))

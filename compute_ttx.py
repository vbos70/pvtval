#!/usr/bin/env python3
"""
compute_ttx.py

Compute satellite transmission times t_tx from receiver PVT and pseudorange observations.

Inputs:
 - obs.csv with columns: time_rec,sat,P[,cn0]
 - pvt.json with keys: r_rec (ECEF [x,y,z] meters), b_rec (receiver clock bias seconds)
 - Requires user-supplied functions: sat_pos_clk(sat, t) -> (r_sat, clk_sat)
   (the script uses a placeholder example; replace with ephemeris reader).

Output: prints sat, t_rec_rec, t_tx_est (GNSS seconds), iterations, final_residual_seconds
"""
import csv, json, math
from datetime import datetime
import sys

c = 299792458.0

def parse_time(s):
    try:
        return float(s)
    except:
        return datetime.fromisoformat(s).timestamp()

# Placeholder satellite position/clock function.
# Replace with ephemeris interpolation from broadcast/SP3/precise ephemeris.
def sat_pos_clk(sat, t):
    # Example dummy: satellite at (20200000,0,0) m stationary, zero clock bias
    # Replace with real ephemeris lookup/interpolation.
    r_sat = (20200000.0, 0.0, 0.0)
    clk_sat = 0.0
    return r_sat, clk_sat

def norm(vec):
    return math.sqrt(sum(x*x for x in vec))

def vec_sub(a,b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])

def compute_ttx_for_obs(t_rec_rec, P_meas, r_rec, b_rec,
                        sat, tol=1e-9, max_iter=20,
                        d_rec_hw=0.0, d_sat_group=0.0,
                        tropo_m=0.0, iono_m=0.0):
    # Convert receive time to GNSS time using receiver clock bias
    t_rec_gnss = t_rec_rec - b_rec

    # initial guess: direct P_meas/c
    t_tx = t_rec_gnss - P_meas / c

    for it in range(max_iter):
        r_sat, clk_sat = sat_pos_clk(sat, t_tx)   # r_sat in meters, clk_sat in seconds
        rho = norm(vec_sub(r_rec, r_sat))         # geometric range (m)
        # model corrections in meters
        D_m = c * (-clk_sat + d_rec_hw + d_sat_group) + tropo_m + iono_m
        # update
        t_tx_new = t_rec_gnss - (rho + D_m) / c
        if abs(t_tx_new - t_tx) < tol:
            return t_tx_new, it+1, (t_tx_new - t_tx)
        t_tx = t_tx_new
    return t_tx, max_iter, (0.0)

def main(obs_csv, pvt_json):
    with open(pvt_json) as f:
        pvt = json.load(f)
    r_rec = tuple(pvt['r_rec'])   # [x,y,z] in meters
    b_rec = float(pvt['b_rec'])   # seconds

    print("sat,time_rec_rec,t_tx_est_s,iterations")
    with open(obs_csv, newline='') as f:
        r = csv.DictReader(f)
        for row in r:
            t_rec_rec = parse_time(row['time_rec'])
            sat = row['sat'].strip()
            P_meas = float(row['P'])
            # optional: per-observation specific corrections/cn0 could be passed
            t_tx, iters, resid = compute_ttx_for_obs(t_rec_rec, P_meas, r_rec, b_rec, sat)
            print(f"{sat},{t_rec_rec:.6f},{t_tx:.9f},{iters}")

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python compute_ttx.py obs.csv pvt.json")
        sys.exit(1)
    main(sys.argv[1], sys.argv[2])

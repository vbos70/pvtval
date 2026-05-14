#!/usr/bin/env python3
"""
Estimate receiver clock offset using receiver-reported satellite transmission times.

Usage:
    python ttx_clock_offset.py recA.csv recB.csv

Input CSV columns (header required):
    time_rec,sat,t_tx,cn0

time_rec and t_tx: ISO 8601 (e.g. 2026-05-14T12:00:00.000) or numeric seconds.
cn0 optional; used for weighting.

Output:
    Prints matched offsets and summary statistics.
"""
import sys, csv, math, bisect
from collections import defaultdict
from datetime import datetime

def parse_time(s):
    try:
        return float(s)
    except Exception:
        return datetime.fromisoformat(s).timestamp()

def read_obs_csv(path, ttx_field='t_tx'):
    # returns dict: sat -> sorted list of (t_tx, time_rec, cn0)
    data = defaultdict(list)
    with open(path, newline='') as f:
        r = csv.DictReader(f)
        for row in r:
            time_rec = parse_time(row['time_rec'])
            sat = row['sat'].strip()
            t_tx = parse_time(row[ttx_field])
            cn0 = float(row['cn0']) if 'cn0' in row and row['cn0'] != '' else None
            data[sat].append((t_tx, time_rec, cn0))
    for sat in data:
        data[sat].sort(key=lambda x: x[0])
    return data

def find_nearest_index(sorted_ttx_list, ttx):
    # sorted_ttx_list: list of t_tx values
    i = bisect.bisect_left(sorted_ttx_list, ttx)
    candidates = []
    if i < len(sorted_ttx_list):
        candidates.append((i, abs(sorted_ttx_list[i] - ttx)))
    if i-1 >= 0:
        candidates.append((i-1, abs(sorted_ttx_list[i-1] - ttx)))
    if not candidates:
        return None, None
    idx, dt = min(candidates, key=lambda x: x[1])
    return idx, dt

def weighted_mean(values, weights):
    sw = sum(weights)
    if sw == 0:
        return None
    return sum(v*w for v,w in zip(values, weights)) / sw

def match_and_estimate(obsA, obsB, ttx_tol=1e-3, cn0_min=None):
    # obsA/B: sat -> sorted list of (t_tx, time_rec, cn0)
    matches = []  # (sat, t_tx_common, ttxA, ttxB, time_recA, time_recB, offset_s, cn0A, cn0B)
    for sat, listA in obsA.items():
        listB = obsB.get(sat)
        if not listB:
            continue
        ttxsB = [x[0] for x in listB]
        for ttxA, trecA, cn0A in listA:
            idx, dt = find_nearest_index(ttxsB, ttxA)
            if idx is None or dt > ttx_tol:
                continue
            ttxB, trecB, cn0B = listB[idx]
            if cn0_min is not None:
                if (cn0A is not None and cn0A < cn0_min) or (cn0B is not None and cn0B < cn0_min):
                    continue
            offset = ttxA - ttxB  # seconds; equals receiver clock difference (A - B) plus noise/bias
            t_common = 0.5*(ttxA + ttxB)
            matches.append((sat, t_common, ttxA, ttxB, trecA, trecB, offset, cn0A, cn0B))
    return matches

def aggregate_by_tcommon(matches):
    # group by t_common rounded to a bin (to combine satellites for same transmission epoch)
    groups = defaultdict(list)
    for m in matches:
        t_common = m[1]
        groups[round(t_common, 6)].append(m)  # 1e-6 s bin; adjust as needed
    results = []
    for key in sorted(groups.keys()):
        items = groups[key]
        offsets = [it[6] for it in items]
        # weights: average linear power from cn0 if available, else 1
        weights = []
        for it in items:
            cn0a = it[7]; cn0b = it[8]
            if cn0a is not None and cn0b is not None:
                w = (10**(cn0a/10.0) + 10**(cn0b/10.0)) / 2.0
            else:
                w = 1.0
            weights.append(w)
        mean_off = weighted_mean(offsets, weights)
        std_off = math.sqrt(sum(w*(o-mean_off)**2 for o,w in zip(offsets,weights))/sum(weights)) if len(offsets) > 1 else 0.0
        mean_trecA = sum(it[4] for it in items)/len(items)
        mean_trecB = sum(it[5] for it in items)/len(items)
        results.append((key, mean_trecA, mean_trecB, mean_off, std_off, len(items)))
    return results

def print_matches(matches, show_limit=50):
    print("sat,t_common,ttxA,ttxB,time_recA,time_recB,offset_s,cn0A,cn0B")
    for i,m in enumerate(matches):
        if i>=show_limit:
            break
        sat, t_common, ttxA, ttxB, trecA, trecB, off, cn0A, cn0B = m
        print(f"{sat},{t_common:.6f},{ttxA:.9f},{ttxB:.9f},{trecA:.6f},{trecB:.6f},{off:.9f},{cn0A},{cn0B}")
    if len(matches) > show_limit:
        print(f"... ({len(matches)-show_limit} more matches)")

def print_summary(results):
    if not results:
        print("No matches found.")
        return
    print("\nAggregated by transmission epoch:")
    print("t_common,mean_time_rec_A,mean_time_rec_B,mean_offset_s,std_s,num_sats")
    offs = []
    for r in results:
        t, tra, trb, off, std, n = r
        print(f"{t:.6f},{tra:.6f},{trb:.6f},{off:.9f},{std:.9f},{n}")
        offs.append(off)
    mean = sum(offs)/len(offs)
    sd = math.sqrt(sum((x-mean)**2 for x in offs)/len(offs))
    print(f"\nSummary: matches={len(offs)}, mean_offset={mean:.9f}s, std={sd:.9f}s")

def main():
    if len(sys.argv) < 3:
        print("Usage: python ttx_clock_offset.py recA.csv recB.csv")
        sys.exit(1)
    recA_file = sys.argv[1]
    recB_file = sys.argv[2]
    obsA = read_obs_csv(recA_file)
    obsB = read_obs_csv(recB_file)
    # parameters
    ttx_tol = 1e-3    # match transmission times within 1 ms (adjust to receiver resolution)
    cn0_min = None    # e.g., 30.0 to filter low-quality signals
    matches = match_and_estimate(obsA, obsB, ttx_tol=ttx_tol, cn0_min=cn0_min)
    print_matches(matches)
    results = aggregate_by_tcommon(matches)
    print_summary(results)

if __name__ == "__main__":
    main()

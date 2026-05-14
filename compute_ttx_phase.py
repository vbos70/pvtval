#!/usr/bin/env python3
"""
compute_ttx_phase.py

Compute satellite transmission times t_tx using pseudorange and carrier-phase.
Handles cycle-slip detection and uses carrier-phase (higher precision) when continuous.

Input CSV columns:
    time_rec,sat,P,L,cn0[,lock,slip_flag]
  - P: pseudorange in meters (raw or as exported by receiver)
  - L: carrier-phase in cycles (float). If missing, carrier-phase not used.
  - lock: optional integer lock time / age (seconds or epochs) used for slip detection
  - slip_flag: optional boolean/0/1 flag indicating a detected cycle slip (1 => slip)
  - cn0 optional for weighting

pvt.json same as before with r_rec and b_rec.

Notes:
 - Replace sat_pos_clk(sat, t) with a proper ephemeris reader.
 - Replace sat_wavelength(sat, freq_id) with correct wavelength for the tracked carrier.
 - Ambiguity resolution: this script does NOT attempt full integer ambiguity fixing across sessions; it assumes per-satellite continuous tracking where an initial float ambiguity is established from pseudorange - carrier relation and then kept constant until a slip occurs.
 - When ambiguity unknown, falls back to pseudorange-based t_tx.

Output CSV:
    sat,time_rec,t_tx_method,t_tx_est,used_phase_cycles,ambiguity_cycles,slip,iterations
"""
import csv, json, math, sys
from datetime import datetime

c = 299792458.0

def parse_time(s):
    try:
        return float(s)
    except:
        return datetime.fromisoformat(s).timestamp()

# ---- User-supplied functions to replace with real ephemeris reader ----
def sat_pos_clk(sat, t):
    # return (r_sat_ecef, clk_sat_seconds)
    # Replace with proper ephemeris interpolation
    r_sat = (20200000.0, 0.0, 0.0)
    clk_sat = 0.0
    return r_sat, clk_sat

def sat_wavelength(sat, freq='L1'):
    # Return carrier wavelength in meters. Replace mapping per GNSS system/frequency.
    # Example: GPS L1 ~ 0.190293672798365 m (f=1575.42 MHz)
    return 0.190293672798365

# ---- vector helpers ----
def norm(v): return math.sqrt(sum(x*x for x in v))
def sub(a,b): return (a[0]-b[0], a[1]-b[1], a[2]-b[2])

# ---- compute t_tx from pseudorange (iterative) ----
def ttx_from_pseudorange(t_rec_rec, P_meas, r_rec, b_rec, sat,
                         d_rec_hw=0.0, d_sat_group=0.0,
                         tropo_m=0.0, iono_m=0.0,
                         tol=1e-9, max_iter=20):
    t_rec_gnss = t_rec_rec - b_rec
    t_tx = t_rec_gnss - P_meas / c
    for it in range(max_iter):
        r_sat, clk_sat = sat_pos_clk(sat, t_tx)
        rho = norm(sub(r_rec, r_sat))
        D_m = c * (-clk_sat + d_rec_hw + d_sat_group) + tropo_m + iono_m
        t_tx_new = t_rec_gnss - (rho + D_m) / c
        if abs(t_tx_new - t_tx) < tol:
            return t_tx_new, it+1
        t_tx = t_tx_new
    return t_tx, max_iter

# ---- compute t_tx from carrier-phase (requires ambiguity N in cycles) ----
def ttx_from_phase(t_rec_rec, phase_cycles, N_ambiguity, wavelength_m, r_rec, b_rec,
                   sat, d_rec_hw=0.0, d_sat_group=0.0, tropo_m=0.0, iono_m=0.0,
                   tol=1e-12, max_iter=20):
    # Convert phase to "carrier-range" in meters: L_m = phase_cycles * wavelength
    L_m = phase_cycles * wavelength_m
    # Model: L_m ≈ rho + c*(-clk_sat + d_rec_hw + d_sat_group) + tropo + iono + lambda*frac ? (ambiguity included)
    # Here ambiguity N_ambiguity is integer cycles. If phase_cycles includes full cycles, then ambiguity term is lambda*N_ambiguity already embedded in phase_cycles.
    # We assume phase_cycles is continuous fractional cycles; N_ambiguity is the integer part we assert/estimate separately.
    # Effective range used = rho + D_m = L_m + lambda*N_corr where N_corr accounts for convention. For simplicity we treat:
    # corrected_range = rho + D_m = L_m - wavelength * N_ambiguity
    t_rec_gnss = t_rec_rec - b_rec
    # initial guess: use pseudorange-like guess; here we use L-based guess if possible
    t_tx = t_rec_gnss - (L_m) / c
    for it in range(max_iter):
        r_sat, clk_sat = sat_pos_clk(sat, t_tx)
        rho = norm(sub(r_rec, r_sat))
        D_m = c * (-clk_sat + d_rec_hw + d_sat_group) + tropo_m + iono_m
        # incorporate ambiguity in meters: amb_m = wavelength * N_ambiguity
        amb_m = wavelength_m * N_ambiguity
        # update using modeled equation: t_rec_gnss - (rho + D_m - amb_m)/c = t_tx
        t_tx_new = t_rec_gnss - (rho + D_m - amb_m) / c
        if abs(t_tx_new - t_tx) < tol:
            return t_tx_new, it+1
        t_tx = t_tx_new
    return t_tx, max_iter

# ---- cycle-slip detection and ambiguity management ----
class AmbiguityState:
    def __init__(self):
        self.N_float = None   # float ambiguity estimate (cycles)
        self.N_int = None     # fixed integer ambiguity if decided
        self.last_phase = None
        self.last_lock = None
        self.last_ttx = None
        self.slipped = True

def detect_cycle_slip(prev_state, phase_cycles, lock=None, slip_flag=None, threshold_cycles=0.05):
    # Returns True if slip detected.
    if slip_flag is not None:
        try:
            if int(slip_flag) != 0:
                return True
        except:
            pass
    if prev_state is None or prev_state.last_phase is None:
        return True
    if lock is not None and prev_state.last_lock is not None:
        # if lock counter reset or decreased, slip
        if lock < prev_state.last_lock:
            return True
    # phase jump detection
    if abs(phase_cycles - prev_state.last_phase) > threshold_cycles:
        return True
    return False

# ---- main processing ----
def process(obs_csv, pvt_json, out_csv=None,
            ttx_tol=1e-3, cn0_min=None,
            phase_threshold_cycles=0.05):
    with open(pvt_json) as f:
        pvt = json.load(f)
    r_rec = tuple(pvt['r_rec'])
    b_rec = float(pvt['b_rec'])

    # read observations grouped by satellite and time order
    obs = []
    with open(obs_csv, newline='') as f:
        r = csv.DictReader(f)
        for row in r:
            t = parse_time(row['time_rec'])
            sat = row['sat'].strip()
            P = float(row['P']) if 'P' in row and row['P']!='' else None
            L = float(row['L']) if 'L' in row and row['L']!='' else None
            cn0 = float(row['cn0']) if 'cn0' in row and row['cn0']!='' else None
            lock = float(row['lock']) if 'lock' in row and row['lock']!='' else None
            slip_flag = row.get('slip_flag', None)
            obs.append({'t':t,'sat':sat,'P':P,'L':L,'cn0':cn0,'lock':lock,'slip_flag':slip_flag})
    obs.sort(key=lambda x: (x['sat'], x['t']))

    # maintain ambiguity state per satellite
    states = {}
    out_rows = []
    for o in obs:
        sat = o['sat']
        t_rec = o['t']
        P = o['P']
        L = o['L']
        lock = o['lock']
        slip_flag = o['slip_flag']
        if cn0_min is not None and o['cn0'] is not None and o['cn0'] < cn0_min:
            use_cn0 = False
        else:
            use_cn0 = True
        state = states.get(sat)
        slipped = detect_cycle_slip(state, L, lock=lock, slip_flag=slip_flag, threshold_cycles=phase_threshold_cycles) if L is not None else True
        if state is None:
            state = AmbiguityState()
            states[sat] = state
            state.slipped = True

        method = 'pseudorange'
        ttx_est = None
        iters = 0
        ambiguity_used = None

        # compute pseudorange t_tx as backup if P available
        if P is not None:
            ttx_p, itp = ttx_from_pseudorange(t_rec, P, r_rec, b_rec, sat)
        else:
            ttx_p, itp = None, 0

        if L is not None and not slipped:
            # we have continuous phase; if no float ambiguity yet, initialize from P - phase
            wavelength = sat_wavelength(sat)
            if state.N_float is None and P is not None:
                # estimate float ambiguity cycles: N_float = (phase_m - (rho + D_m))/wavelength
                # simpler init: N_float = ( (P_meas) - (L*wavelength) ) / wavelength  (approx)
                # Use current ttx_p to get rho and clk for better init
                if ttx_p is not None:
                    r_sat, clk_sat = sat_pos_clk(sat, ttx_p)
                    rho = norm(sub(r_rec, r_sat))
                    # D_m in seconds: -clk_sat + d_rec_hw + d_sat_group ; we assume zero for hardware biases here
                    D_m = c * (-clk_sat + 0.0 + 0.0) + 0.0 + 0.0
                    # float ambiguity in meters:
                    amb_m = (P - (rho + D_m))
                    N_float = amb_m / wavelength
                    state.N_float = N_float
                    state.N_int = int(round(N_float))
                else:
                    # fallback: use simple difference
                    N_float = (P - L*wavelength) / wavelength
                    state.N_float = N_float
                    state.N_int = int(round(N_float))
            # if we have an integer candidate, use it
            if state.N_int is None and state.N_float is not None:
                state.N_int = int(round(state.N_float))
            if state.N_int is not None:
                # compute ttx from phase using integer ambiguity
                ttx_phase, itph = ttx_from_phase(t_rec, L, state.N_int, wavelength, r_rec, b_rec, sat)
                method = 'phase'
                ttx_est = ttx_phase
                iters = itph
                ambiguity_used = state.N_int
                state.slipped = False
            else:
                # cannot use phase (ambiguity unknown) -> fallback to pseudorange
                method = 'pseudorange'
                ttx_est = ttx_p
                iters = itp
                state.slipped = False
        else:
            # slip or no phase: reset ambiguity state and use pseudorange if available
            state.N_float = None
            state.N_int = None
            state.slipped = True
            method = 'pseudorange'
            ttx_est = ttx_p
            iters = itp

        # update last phase/lock
        state.last_phase = L
        state.last_lock = lock
        state.last_ttx = ttx_est

        out_rows.append({
            'sat':sat,
            'time_rec':t_rec,
            'method':method,
            't_tx':ttx_est,
            'used_phase':L,
            'ambiguity':state.N_int,
            'slip':state.slipped,
            'iters':iters
        })

    # write output
    if out_csv is None:
        w = None
    else:
        w = open(out_csv,'w',newline='')
        writer = csv.DictWriter(w, fieldnames=['sat','time_rec','method','t_tx','used_phase','ambiguity','slip','iters'])
        writer.writeheader()
    for r in out_rows:
        line = f"{r['sat']},{r['time_rec']:.6f},{r['method']},{r['t_tx'] if r['t_tx'] is not None else ''},{r['used_phase']},{r['ambiguity']},{int(r['slip'])},{r['iters']}"
        print(line)
        if w:
            writer.writerow(r)
    if w:
        w.close()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python compute_ttx_phase.py obs.csv pvt.json [out.csv]")
        sys.exit(1)
    out = sys.argv[3] if len(sys.argv) > 3 else None
    process(sys.argv[1], sys.argv[2], out_csv=out)

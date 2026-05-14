
# Clock error estimation

If each receiver provides the satellite signal transmission times (t_tx) stamped in that receiver’s clock (i.e., the receiver reports the time-of-transmission as observed in its own clock), you can compute the receiver clock offset without pseudoranges.

## Principle (short)

- A receiver reports for each tracked satellite the transmission time t_tx_rec measured in that receiver’s clock (this is a raw observable in some receivers).
- For the same physical signal (same satellite and same transmitted epoch), two receivers will report t_tx_A and t_tx_B that differ only by the receivers’ clock offset (plus measurement noise and any hardware delays):
  t_tx_A ≈ t_tx_true + bias_A + noise_A
  t_tx_B ≈ t_tx_true + bias_B + noise_B
- Form single-differences referenced to the same transmitted epoch:
  Δt_tx = t_tx_A - t_tx_B ≈ (bias_A - bias_B) + noise
  So Δt_tx is a direct estimate of receiver clock offset (in seconds) — no pseudorange needed.

## Practical steps
1. Identify matching transmission events:
   - For each satellite and each reported t_tx from receiver A, find the corresponding report from receiver B for the same satellite and the same transmitted epoch. Match by satellite ID and by nearest t_tx within a small tolerance (e.g., microseconds–milliseconds depending on receiver resolution).
2. Reject low-quality matches:
   - Filter by signal quality (C/N0) if available and discard obvious outliers or cycle slips.
3. Compute per-match offset:
   - For each matched t_tx: offset = t_tx_A - t_tx_B (seconds).
4. Average across satellites / epochs:
   - Compute a weighted mean of offsets for a given transmission epoch (weights by C/N0 or SNR) to reduce noise. Optionally compute per-epoch statistics (std, number of satellites).
5. Handle timing granularity & biases:
   - If receiver-reported t_tx values are quantized or rounded, increase matching tolerance accordingly and treat quantization as added noise.
   - Constant hardware receiver/antenna delays appear as part of the estimated bias — calibrate separately if you need the pure clock offset.
6. Time reference:
   - Those t_tx values are already in receiver clock units; Δt_tx gives the offset between receiver clocks directly (no factor of c).
7. If receivers report t_tx in different time scales (e.g., different GNSS time systems or include leap-second offsets), convert to a common GNSS time scale before differencing.

## Minimal pseudocode
- For each satellite s:
  - For each t_tx_A in obsA[s]:
    - find nearest t_tx_B in obsB[s] within tol
    - if found and passes quality checks: record delta = t_tx_A - t_tx_B
- For each transmission epoch (or per-epoch grouping): offset = weighted_mean(deltas)


# Signal Time of Transmission Computation

If you have a receiver PVT (position, velocity, time) solution you can compute satellite transmission times for each observation. Below is a concise list of the extra data the receiver must know (or compute) to produce correct transmission times, and which of those items are typically available inside a receiver but not usually exposed in a PVT output.

**Goal**: compute t_tx (satellite time of signal transmission) for a given received signal:

    t_tx = t_rec_receiver_clock - (pseudorange_effective / c)

where pseudorange_effective is the propagation delay expressed in seconds (including geometric range and various corrections). To compute that you need the following additional information.

## Required additional information (known to the receiver, usually not part of standard PVT output)

1. Raw observables per satellite at reception epoch
   - Measured pseudorange (or carrier-based time-tag/measurement) in receiver clock units.
   - Measured carrier-phase (if you want higher-precision t_tx).
   - Receiver-stamped receive time used for that observation (t_rec) — sometimes available separately from PVT time.
   
   
2. Receiver clock offset used by the PVT
   - The receiver’s estimated clock bias (and optionally clock drift) relative to the GNSS system time, as applied to convert receiver-stamped times to GNSS time. The PVT solved this but many PVT outputs only give corrected time; you need the raw receiver-clock offset value to reference t_rec in receiver-clock units if t_rec was recorded by local hardware clock.

3. Receiver antenna position and (optionally) antenna phase-center offset
   - The precise antenna coordinates used by the PVT (ECEF or other). If PVT gave position, use that; but you also need antenna phase center offset (APC/PCO/PCV) to get the exact reference point for geometric range. Receivers know and apply APC/PCO internally but these values often are not exported with PVT.

4. Satellite ephemerides and clock corrections used in the PVT
   - Broadcast or precise ephemeris (satellite position at transmission) corresponding to the observation epoch.
   - Satellite clock correction parameters (satellite clock bias, drift, relativistic correction terms) used to convert satellite system time to pseudorange-corrected transmission time.

   Receivers use these to compute ranges; they are known internally but not always part of PVT output.

5. Satellite signal group delay / hardware corrections (if applied)
   - Satellite group delay parameters (e.g., GPS TGD, Galileo BGDELAY) and inter-frequency biases if multi-frequency corrections were applied.
   - Satellite-specific code/carrier biases used for pseudorange corrections.
  
   These are taken from navigation messages or SBAS and are known internally.

6. Tropospheric and ionospheric corrections applied by the receiver
   - Ionospheric delay estimate (e.g., ionosphere model or dual-frequency correction) that was used to correct pseudoranges.
   - Tropospheric delay estimate used in PVT (model or estimated residual).
  
   Receivers compute/apply these during PVT and thus know the values.

7. Receiver hardware delays and cable/antenna delays
   - Fixed receiver internal code delay and antenna cable delay (receiver/antenna group delays) that affect timing of measured t_rec vs. actual arrival time at antenna phase center.
   - If the receiver time-tags measurements at a lower-level clock (e.g., front-end) there may be an offset to the PVT clock — that offset is known internally.
  
   These are typically configured/calibrated in the receiver but not included in PVT output.

8. Measurement mapping (which observable corresponds to which satellite transmission epoch)
   - The receiver’s association between an observation and the satellite transmission epoch (PRN + transmission epoch counter). Especially important when navigation message propagation time or ephemeris reference times differ.
  
   Receivers perform this but may not expose the mapping.

9. Receiver sampling/quantization details and measurement timestamp resolution
   - The resolution/quantization of time-tagging and of pseudorange measurement (affects matching tolerance).
   
   Known internally.

10. Leap-second / GNSS time offset parameters and time scale mapping
    - Offsets between GNSS system time (GPS/Galileo/GLONASS) and UTC or between different GNSS time frames, if you want t_tx in a particular time scale. Receiver used these to present PVT time and knows them.
   
   Available internally.

## Optional (needed for higher precision)
11. Antenna phase-center variation (PCV) models (satellite-specific and receiver-specific)
12. Precise satellite antenna offsets/orientations (for sub-ns precision)
13. Receiver reported cycle-slip / carrier continuity flags (if using carrier-phase to refine t_tx)
14. Multipath detection flags or SNR time series to downweight affected observations
15. Temperature/clock-model parameters used by the receiver to compute/propagate receiver clock estimate

## Minimal practical set to compute t_tx reliably
- raw pseudorange P (per-satellite) or receiver-provided t_tx_raw
- receiver receive timestamp t_rec (in receiver clock units) and receiver clock offset (to convert into GNSS time if needed)
- satellite ephemeris (to compute geometric range and satellite clock correction)
- satellite clock correction terms (including relativistic correction)
- known biases applied by the receiver (ionosphere/troposphere corrections, code biases, receiver/antenna delays) or the raw values before correction so you can re-apply consistently

## Computation outline (using data above)
1. Convert receiver receive time t_rec to GNSS system time (apply receiver clock bias).
2. Compute geometric range ρ between satellite position (from ephemeris at t_tx estimate) and receiver antenna position (including APC) — this requires an initial guess of t_tx because satellite position is a function of t_tx.
3. Iterate: t_tx = t_rec_gnss - ρ(t_tx)/c - corrections(t_tx)
   - Where corrections include satellite clock correction, relativistic term, group delays, ionosphere/tropo corrections applied as time delays.
4. Converge to desired tolerance (few ns for pseudorange-based; better if using carrier-phase).

## Summary

PVT + the receiver’s internal raw observables, ephemerides, clock estimates, and correction parameters are sufficient to compute satellite transmission times. The typical extra items you need (and that receivers know internally but often do not output in a PVT) are: raw pseudoranges or receiver t_tx_raw, receiver clock bias, antenna APC/PCO, satellite ephemerides and satellite clock corrections, satellite/receiver hardware delays and group delays, ionospheric/tropospheric corrections used, and details about measurement mapping and time scales.

# Detailed explanation

Below are (1) the iteration equations to compute satellite transmission time t_tx from receiver PVT and raw observables, and (2) a Python script implementing the iterative solution using pseudoranges. Assumptions: receiver provides per-observation measured pseudorange P_meas (meters) and receive timestamp t_rec_rec (receiver clock), and PVT gives receiver position in ECEF and receiver clock bias (to convert t_rec_rec → GNSS time). Ephemerides and satellite clock correction functions are available.

### Symbols and equations

- c: speed of light.
- t_rec_rec: receive timestamp in receiver clock units (seconds).
- b_rec: receiver clock bias (seconds) as estimated by PVT (receiver_clock = GNSS_time + b_rec). To convert: t_rec_gnss = t_rec_rec - b_rec (sign convention consistent with your receiver).
- P_meas: measured pseudorange (meters) reported by receiver (raw or after some internal corrections; see notes).
- r_rec: receiver antenna position in ECEF (meters) including antenna phase-center offsets used by the receiver.
- r_sat(t): satellite ECEF position at GNSS time t (meters) from ephemeris.
- clk_sat(t): satellite clock correction (seconds) from ephemeris/navigation message (including satellite clock bias, drift, relativistic term as provided).
- d_sat_group: satellite signal group delay/code bias (seconds) applied to pseudorange (convert from navigation message TGD etc.).
- d_rec_hw: receiver internal hardware/code delay (seconds) for the code used (if known and to be removed).
- tropo(t, r_rec, r_sat): tropospheric delay (meters) applied/estimated by receiver.
- iono(t, r_rec, r_sat): ionospheric delay (meters) applied/estimated by receiver.
- ε: observation noise.

Measurement model (expressed in meters):

    P_meas ≈ ρ(t_tx) + c·(b_rec - clk_sat(t_tx)) + c·(d_rec_hw + d_sat_group) + tropo + iono + ε

where ρ(t_tx) = |r_rec - r_sat(t_tx)| is geometric range evaluated at satellite transmit time t_tx.

Rearrange to solve for t_tx via iteration. First express t_rec in GNSS time:

    t_rec_gnss = t_rec_rec - b_rec

Initial guess:

    t_tx^(0) = t_rec_gnss - P_meas / c

Iteration k → k+1:
1. Compute satellite position and satellite clock correction at t_tx^(k): r_sat_k = r_sat(t_tx^(k)), clk_sat_k = clk_sat(t_tx^(k)).
2. Compute geometric range: ρ_k = |r_rec - r_sat_k|.
3. Compute modeled delays (meters): D_m_k = c·( - clk_sat_k + d_rec_hw + d_sat_group ) + tropo_k + iono_k
   (note: sign convention — include corrections used by your receiver consistently).
4. Form corrected pseudorange (meters) for iteration:
   P_corr = P_meas - D_m_k
5. Update transmission time:
   t_tx^(k+1) = t_rec_gnss - ρ_k / c - P_corr / c + ρ_k / c
   Simplifies to the more direct fixed-point update:
   t_tx^(k+1) = t_rec_gnss - (ρ_k + D_m_k) / c
   or equivalently using the original model:
   t_tx^(k+1) = t_rec_gnss - (P_meas - c·clk_sat_k - c·d_rec_hw - c·d_sat_group - tropo_k - iono_k) / c
6. Stop when |t_tx^(k+1) - t_tx^(k)| < tol (e.g., 1e-9 s for nanosecond-level) or after max iterations.

Notes on signs and conventions
- Be careful with receiver clock bias sign convention: if PVT gives receiver_time = GNSS_time + b_rec, then GNSS_time = receiver_time - b_rec. Use consistent sign in the model.
- clk_sat(t) should be the satellite clock correction that maps satellite clock into GNSS system time; include relativistic correction term if needed.
- d_sat_group and d_rec_hw must be converted to seconds (or multiplied by c if using meters).
- tropo and iono are delays in meters; use the same units as ρ and P_meas.

Precision
- Using pseudorange yields meter-level timing unless you apply high-quality corrections; carrier-phase can refine to mm-level but requires resolving ambiguities.
- Satellite ephemeris and clock accuracy and delay models limit precision.

---

## Python script: iterative t_tx computation

See compute_ttx.py. This is a minimal, self-contained implementation skeleton. It assumes you can supply functions to get satellite ECEF position and satellite clock correction at a given GNSS time, and troposphere/ionosphere models (or use zeros). The script reads a CSV of observations with columns: time_rec (receiver-stamped receive time), P (pseudorange meters), sat, and uses PVT-provided r_rec (ECEF) and b_rec (seconds) supplied in a small JSON file.

Example pvt.json:

    {
    "r_rec": [xyz_ecef_m_x, xyz_ecef_m_y, xyz_ecef_m_z],
    "b_rec": 0.000123456   // receiver clock bias in seconds (receiver_time = GNSS_time + b_rec)
    }

Notes and practical guidance
- Replace sat_pos_clk with real ephemeris and satellite clock interpolation (broadcast or precise ephemerides and RTCM/SP3 reader).
- Provide or compute d_rec_hw and d_sat_group if receiver/antenna delays or satellite TGDs were applied in your measurement; otherwise they appear in the final bias.
- For troposphere/ionosphere you can set models or use values the receiver applied. If the receiver applied iono/tropo corrections before exporting P_meas, ensure you know whether P_meas is raw or corrected.
- Be careful with time scales: ensure t_rec_rec and ephemeris times are in the same GNSS time scale (GPS, GALILEO, etc.) before differencing; apply leap-second/offset conversions if necessary.
- The iteration converges quickly (typically few iterations) because r_sat dependence on t_tx is mild (satellite velocity ~3-4 km/s → timing sensitivity ~10 microseconds per 30 m).


## Higher precision: use carrier-phase

Plan to change the compute_ttx.py script:

1. Convert carrier-phase (cycles) to a time-of-transmission estimate by removing carrier ambiguity and converting phase length to seconds.
2. Detect and skip cycle slips; when continuous, use carrier-phase differences to get high-precision changes and combine with pseudorange for absolute bias.
3. Provide extended Python script implementing:
   1. reading obs with P (pseudorange) and L (carrier phase cycles) and L_lock_age or a cycle-slip flag if present,
   2. candidate ambiguity handling per satellite: maintain continuity, detect slips by jump in phase or lock age reset,
   3. compute t_tx from carrier-phase when ambiguity known/continuous: t_tx = t_rec_gnss - (rho + D_m - λ·N)/c where λ·N is carrier-range in meters (λN = phase_cyclesλ - fractional-cycle bias treatment),
   4. fallback to pseudorange-based t_tx when ambiguity unknown,
   5. produce per-observation outputs with flags.

See compute_ttx_phase.py.

import json
import math
from pathlib import Path

SPEC_FILE = Path("spec.json")
TRACES_DIR = Path("reports/traces")
NOTES_FILE = Path("reports/notes.json")
OUT_HTML = Path("reports/latest_run.html")
SUFFIXES = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6}


def parse_val(raw: str) -> float:
    s = raw.strip().lower()
    for suf, mult in sorted(SUFFIXES.items(), key=lambda x: -len(x[0])):
        if s.endswith(suf):
            return float(s[: -len(suf)]) * mult
    return float(s)


def format_freq_label(hz: float) -> str:
    if hz >= 1e6:
        val = hz / 1e6
        return f"{int(val) if val.is_integer() else round(val, 1)} MHz"
    if hz >= 1e3:
        val = hz / 1e3
        return f"{int(val) if val.is_integer() else round(val, 1)} kHz"
    return f"{hz:.0f} Hz"


def parse_netlist(cir_path: Path):
    if not cir_path.exists():
        return [], [], [], {}, ""
    raw = cir_path.read_text(encoding="utf-8")
    resistors, capacitors, amps = [], [], []
    opamp_specs = {}
    in_subckt = False

    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("*", ";")):
            continue
        low_s = s.lower()
        if low_s.startswith(".subckt"):
            in_subckt = True
            continue
        if low_s.startswith(".ends"):
            in_subckt = False
            continue
        if low_s.startswith("."):
            continue

        parts = s.split()
        if in_subckt:
            opamp_specs[parts[0].upper()] = parts[-1]
        elif len(parts) >= 4:
            name, n1, n2, val = parts[0], parts[1].lower(), parts[2].lower(), parts[3]
            if name.upper().startswith("R"):
                resistors.append((name, n1, n2, val))
            elif name.upper().startswith("C"):
                capacitors.append((name, n1, n2, val))
            elif name.upper().startswith("X"):
                amps.append((name, n1, n2, parts[3].lower(), parts[-1]))
    return resistors, capacitors, amps, opamp_specs, raw


def detect_topology_name(resistors, capacitors, amps, filter_type: str) -> str:
    ft = "High-Pass" if filter_type == "highpass" else "Low-Pass"
    if not amps:
        return f"{len(capacitors)}-Order Passive {'CR' if filter_type == 'highpass' else 'RC'} ({ft})"
    if len(amps) >= 2:
        return f"Multi-Stage {ft} Cascade ({len(amps)} Op-Amps, Order {len(capacitors)})"
    is_mfb = amps[0][1] in ("0", "gnd")
    base = f"Active {ft} MFB (Inverting)" if is_mfb else f"Active {ft} Sallen-Key (Non-Inverting)"
    if len(capacitors) >= 3:
        return f"3rd-Order Cascaded ({base} + 1st-Order)"
    return f"2nd-Order {base}"


def compute_opamp_label(opamp_specs: dict) -> str:
    try:
        a0_raw = next((v for k, v in opamp_specs.items() if k.startswith("E")), "1e5")
        r_pole_raw = next((v for k, v in opamp_specs.items() if "POLE" in k and k.startswith("R")), "1k")
        c_pole_raw = next((v for k, v in opamp_specs.items() if "POLE" in k and k.startswith("C")), "15.915u")
        r_out_raw = next((v for k, v in opamp_specs.items() if "OUT" in k and k.startswith("R")), "75")
        gbw_mhz = parse_val(a0_raw) / (2.0 * math.pi * parse_val(r_pole_raw) * parse_val(c_pole_raw) * 1e6)
        return f"A0={a0_raw}, GBW={gbw_mhz:.1f}MHz, Rout={parse_val(r_out_raw):.0f}Ω"
    except Exception:
        return "Finite-GBW Op-Amp"


def diagnose_issue(rec: dict, spec: dict, order_num: int) -> str:
    if rec.get("passed"):
        return ""
    m = rec.get("metrics", {})
    raw_fail = (rec.get("failure_reason") or "").splitlines()[0].strip()
    filter_type = spec.get("filter_type", "lowpass").lower()
    target = float(spec.get("target_hz", 1000.0))
    tol = float(spec.get("tolerance_pct", 5.0))
    gain_req = float(spec.get("gain_db", 0.0))
    stop_hz = spec.get("stopband_hz")
    min_atten = spec.get("min_atten_db")

    reasons = []
    f_sim = m.get("f_3db")
    if f_sim is None:
        crossing = "rose to -3 dB below passband" if filter_type == "highpass" else "dropped 3 dB below passband"
        reasons.append(
            f"<strong>Missing -3 dB Crossing:</strong> The response never {crossing} within the simulated frequency sweep (or <code>.meas f_3db</code> failed to trigger)."
        )
    else:
        err_pct = (f_sim - target) / target * 100.0
        if abs(err_pct) > tol:
            direction = "too low (shifted left)" if err_pct < 0 else "too high (shifted right)"
            reasons.append(
                f"<strong>Cutoff Frequency Mismatch:</strong> Measured <code>f_-3dB = {f_sim:.1f} Hz</code> ({err_pct:+.2f}%), which is {direction} outside the allowed ±{tol:.1f}% window "
                f"([{target*(1-tol/100):.0f}, {target*(1+tol/100):.0f}] Hz)."
            )

    if "vdb_pass" in m:
        g_err = m["vdb_pass"] - gain_req
        if abs(g_err) > 0.5:
            reasons.append(
                f"<strong>Passband Gain Error:</strong> Measured passband gain is <code>{m['vdb_pass']:.2f} dB</code> vs. target <code>{gain_req:.2f} dB</code> ({g_err:+.2f} dB offset)."
            )

    if "vdb_peak" in m and "vdb_pass" in m:
        ripple = m["vdb_peak"] - m["vdb_pass"]
        if ripple > 1.0:
            reasons.append(
                f"<strong>Excessive Passband Peaking / Ripple:</strong> Peak resonant hump reached <code>{ripple:.2f} dB</code> above passband (limit is <code>1.00 dB</code>)."
            )

    if stop_hz and min_atten and "vdb_stop" in m and "vdb_pass" in m:
        atten = m["vdb_pass"] - m["vdb_stop"]
        if atten < float(min_atten):
            deficit = float(min_atten) - atten
            reasons.append(
                f"<strong>Insufficient Stopband Attenuation:</strong> Achieved only <code>{atten:.2f} dB</code> attenuation at {format_freq_label(float(stop_hz))}, falling short of the <code>{float(min_atten):.1f} dB</code> target by <code>{deficit:.2f} dB</code> "
                f"(a {order_num}-order slope is not steep enough)."
            )

    if not reasons and raw_fail:
        reasons.append(f"<strong>Verification Assertion Failed:</strong> <code>{raw_fail}</code>")
    elif raw_fail:
        reasons.append(f"<span style='font-size:0.85em; color:#7f1d1d;'>Raw check: <code>{raw_fail}</code></span>")

    return "<ul style='margin:0.35rem 0 0 1.2rem; padding:0;'>" + "".join(f"<li>{r}</li>" for r in reasons) + "</ul>"


def render_schematic_svg(resistors, capacitors, amps, opamp_specs, filter_type: str) -> str:
    if not resistors and not capacitors:
        return '<p style="color:#64748b;">No components parsed.</p>'

    if len(amps) >= 2:
        spec_label = compute_opamp_label(opamp_specs)
        mid_node = amps[0][3]
        s1_r, s1_c, s2_r, s2_c = [], [], [], []
        seen_mid = False
        for r in resistors:
            if r[1] == mid_node and not r[0].upper().startswith("R_F"):
                seen_mid = True
            (s2_r if seen_mid else s1_r).append(f"{r[0]}={r[3]}")
        seen_mid_c = False
        for c in capacitors:
            if c[1] in ("n2", "v2") or len(s1_c) >= 1:
                seen_mid_c = True
            (s2_c if seen_mid_c else s1_c).append(f"{c[0]}={c[3]}")

        svg = ['<svg viewBox="0 0 780 230">']
        svg.append(f'<text x="390" y="20" text-anchor="middle" font-size="12" font-weight="bold" fill="#475569">Cascaded Multi-Stage Active Architecture [{spec_label}]</text>')
        svg.append('<circle cx="38" cy="115" r="4" fill="#0f172a"/><text x="12" y="119" font-size="13" font-weight="bold">Vin</text>')
        svg.append('<line x1="38" y1="115" x2="75" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="75" y="42" width="275" height="146" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="8"/>')
        svg.append(f'<text x="212" y="64" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">Stage 1: {amps[0][0]} ({amps[0][4]})</text>')
        svg.append(f'<text x="212" y="92" text-anchor="middle" font-size="11" fill="#1e40af">Resistors: {", ".join(s1_r) or "None"}</text>')
        svg.append(f'<text x="212" y="116" text-anchor="middle" font-size="11" fill="#166534">Capacitors: {", ".join(s1_c) or "None"}</text>')
        svg.append(f'<text x="212" y="142" text-anchor="middle" font-size="10" fill="#475569">Node Out: {mid_node}</text>')
        svg.append('<line x1="350" y1="115" x2="415" y2="115" stroke="#0f172a" stroke-width="2.5"/>')
        svg.append('<polygon points="408,110 418,115 408,120" fill="#0f172a"/>')
        svg.append('<rect x="418" y="42" width="285" height="146" fill="#fefce8" stroke="#ca8a04" stroke-width="2" rx="8"/>')
        svg.append(f'<text x="560" y="64" text-anchor="middle" font-size="12" font-weight="bold" fill="#854d0e">Stage 2: {amps[1][0]} ({amps[1][4]})</text>')
        svg.append(f'<text x="560" y="92" text-anchor="middle" font-size="11" fill="#1e40af">Resistors: {", ".join(s2_r) or "None"}</text>')
        svg.append(f'<text x="560" y="116" text-anchor="middle" font-size="11" fill="#166534">Capacitors: {", ".join(s2_c) or "None"}</text>')
        svg.append(f'<text x="560" y="142" text-anchor="middle" font-size="10" fill="#475569">Node Out: {amps[1][3]}</text>')
        svg.append('<line x1="703" y1="115" x2="735" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<circle cx="735" cy="115" r="4" fill="#0f172a"/><text x="745" y="119" font-size="13" font-weight="bold">Vout</text>')
        svg.append('</svg>')
        return "\n".join(svg)

    if amps:
        r_list = [f"{r[0]}={r[3]}" for r in resistors]
        c_list = [f"{c[0]}={c[3]}" for c in capacitors]
        amp = amps[0]
        spec_label = compute_opamp_label(opamp_specs)
        is_mfb = amp[1] in ("0", "gnd")

        # High-Pass Sallen-Key (series C1, C2; shunt R2; feedback R1)
        if filter_type == "highpass" and not is_mfb:
            svg = ['<svg viewBox="0 0 740 295">']
            svg.append('<circle cx="45" cy="90" r="4" fill="#0f172a"/><text x="15" y="94" font-size="13" font-weight="bold">Vin</text>')
            svg.append('<line x1="45" y1="90" x2="135" y2="90" stroke="#0f172a" stroke-width="2"/>')
            # C1 series
            svg.append('<line x1="135" y1="74" x2="135" y2="106" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="145" y1="74" x2="145" y2="106" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="140" y="66" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[0] if len(c_list)>0 else "C1"}</text>')
            svg.append('<line x1="145" y1="90" x2="275" y2="90" stroke="#0f172a" stroke-width="2"/>')
            # C2 series
            svg.append('<line x1="275" y1="74" x2="275" y2="106" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="285" y1="74" x2="285" y2="106" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="280" y="66" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[1] if len(c_list)>1 else "C2"}</text>')
            svg.append('<line x1="285" y1="90" x2="415" y2="90" stroke="#0f172a" stroke-width="2"/>')
            # Feedback R1 from mid-node to out
            svg.append('<polyline points="210,90 210,36 330,36" fill="none" stroke="#2563eb" stroke-width="2"/>')
            svg.append('<rect x="330" y="23" width="90" height="26" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="375" y="40" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[0] if len(r_list)>0 else "R1"}</text>')
            svg.append('<polyline points="420,36 560,36 560,110" fill="none" stroke="#2563eb" stroke-width="2"/>')
            # Shunt R2 to ground
            svg.append('<line x1="355" y1="90" x2="355" y2="122" stroke="#2563eb" stroke-width="2"/>')
            svg.append('<rect x="315" y="122" width="80" height="26" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="355" y="139" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[1] if len(r_list)>1 else "R2"}</text>')
            svg.append('<line x1="355" y1="148" x2="355" y2="175" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="341" y1="175" x2="369" y2="175" stroke="#0f172a" stroke-width="2"/>')
            # Op-Amp
            svg.append('<polygon points="415,60 415,160 535,110" fill="#fefce8" stroke="#ca8a04" stroke-width="2.5"/>')
            svg.append('<text x="427" y="93" font-size="14" font-weight="bold" fill="#854d0e">+</text>')
            svg.append('<text x="427" y="137" font-size="14" font-weight="bold" fill="#854d0e">-</text>')
            svg.append(f'<text x="467" y="107" text-anchor="middle" font-size="11" font-weight="bold" fill="#854d0e">{amp[4]}</text>')
            svg.append(f'<text x="475" y="175" text-anchor="middle" font-size="10" font-weight="bold" fill="#92400e">[{spec_label}]</text>')
            # Gain feedback
            rf_label = r_list[2] if len(r_list) > 2 else "RF=0 (Unity)"
            svg.append('<polyline points="415,131 392,131 392,215 435,215" fill="none" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<rect x="435" y="201" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="480" y="218" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{rf_label}</text>')
            svg.append('<polyline points="525,215 560,215 560,110" fill="none" stroke="#7c3aed" stroke-width="2"/>')
            if len(r_list) > 3:
                svg.append('<line x1="392" y1="215" x2="392" y2="235" stroke="#7c3aed" stroke-width="2"/>')
                svg.append('<rect x="347" y="235" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
                svg.append(f'<text x="392" y="252" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{r_list[3]}</text>')
                svg.append('<line x1="392" y1="261" x2="392" y2="280" stroke="#0f172a" stroke-width="2"/>')
                svg.append('<line x1="378" y1="280" x2="406" y2="280" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="535" y1="110" x2="630" y2="110" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<circle cx="630" cy="110" r="4" fill="#0f172a"/><text x="642" y="114" font-size="13" font-weight="bold">Vout</text></svg>')
            return "\n".join(svg)

        if is_mfb:
            svg = ['<svg viewBox="0 0 760 285">']
            svg.append('<circle cx="40" cy="130" r="4" fill="#0f172a"/><text x="12" y="134" font-size="13" font-weight="bold">Vin</text>')
            svg.append('<line x1="40" y1="130" x2="85" y2="130" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<rect x="85" y="116" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="127" y="134" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[0] if len(r_list)>0 else "R1"}</text>')
            svg.append('<line x1="170" y1="130" x2="265" y2="130" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<circle cx="225" cy="130" r="3.5" fill="#0f172a"/>')
            svg.append('<rect x="265" y="116" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="307" y="134" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[1] if len(r_list)>1 else "R2"}</text>')
            svg.append('<line x1="350" y1="130" x2="415" y2="130" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<polyline points="225,130 225,40 340,40" fill="none" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<rect x="340" y="26" width="95" height="28" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="387" y="44" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{r_list[2] if len(r_list)>2 else "R3"}</text>')
            svg.append('<polyline points="435,40 570,40 570,150" fill="none" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<polyline points="385,130 385,84 455,84" fill="none" stroke="#16a34a" stroke-width="2"/>')
            svg.append('<line x1="455" y1="72" x2="455" y2="96" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="464" y1="72" x2="464" y2="96" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="460" y="66" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[1] if len(c_list)>1 else "C2"}</text>')
            svg.append('<polyline points="464,84 570,84" fill="none" stroke="#16a34a" stroke-width="2"/>')
            svg.append('<line x1="225" y1="130" x2="225" y2="180" stroke="#16a34a" stroke-width="2"/>')
            svg.append('<line x1="209" y1="180" x2="241" y2="180" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="209" y1="189" x2="241" y2="189" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="200" y="188" text-anchor="end" font-size="11" font-weight="bold" fill="#166534">{c_list[0] if len(c_list)>0 else "C1"}</text>')
            svg.append('<line x1="225" y1="189" x2="225" y2="215" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="211" y1="215" x2="239" y2="215" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<polygon points="415,100 415,200 535,150" fill="#fefce8" stroke="#ca8a04" stroke-width="2.5"/>')
            svg.append('<text x="427" y="134" font-size="15" font-weight="bold" fill="#854d0e">-</text>')
            svg.append('<text x="427" y="178" font-size="14" font-weight="bold" fill="#854d0e">+</text>')
            svg.append(f'<text x="467" y="147" text-anchor="middle" font-size="11" font-weight="bold" fill="#854d0e">{amp[4]}</text>')
            svg.append(f'<text x="475" y="218" text-anchor="middle" font-size="10" font-weight="bold" fill="#92400e">[{spec_label}]</text>')
            svg.append('<polyline points="415,173 390,173 390,200" fill="none" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="378" y1="200" x2="402" y2="200" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="535" y1="150" x2="645" y2="150" stroke="#0f172a" stroke-width="2"/>')
            if len(r_list) > 3 or len(c_list) > 2:
                extra = " + ".join(r_list[3:] + c_list[2:])
                svg.append(f'<text x="585" y="250" text-anchor="middle" font-size="11" font-weight="bold" fill="#0f766e">3rd-Order Post-Stage: {extra}</text>')
            svg.append('<circle cx="645" cy="150" r="4" fill="#0f172a"/><text x="657" y="154" font-size="13" font-weight="bold">Vout</text></svg>')
            return "\n".join(svg)

        # Low-Pass Sallen-Key
        svg = ['<svg viewBox="0 0 740 295">']
        svg.append('<circle cx="45" cy="90" r="4" fill="#0f172a"/><text x="15" y="94" font-size="13" font-weight="bold">Vin</text>')
        svg.append('<line x1="45" y1="90" x2="105" y2="90" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="105" y="76" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="150" y="94" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[0] if len(r_list)>0 else "R1"}</text>')
        svg.append('<line x1="195" y1="90" x2="245" y2="90" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="245" y="76" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="290" y="94" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[1] if len(r_list)>1 else "R2"}</text>')
        svg.append('<line x1="335" y1="90" x2="415" y2="90" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<polyline points="220,90 220,40 355,40" fill="none" stroke="#16a34a" stroke-width="2"/>')
        svg.append('<line x1="355" y1="26" x2="355" y2="54" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="365" y1="26" x2="365" y2="54" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="360" y="20" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[0] if len(c_list)>0 else "C1"}</text>')
        svg.append('<polyline points="365,40 560,40 560,110" fill="none" stroke="#16a34a" stroke-width="2"/>')
        svg.append('<line x1="372" y1="90" x2="372" y2="140" stroke="#16a34a" stroke-width="2"/>')
        svg.append('<line x1="356" y1="140" x2="388" y2="140" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="356" y1="149" x2="388" y2="149" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="348" y="148" text-anchor="end" font-size="11" font-weight="bold" fill="#166534">{c_list[1] if len(c_list)>1 else "C2"}</text>')
        svg.append('<line x1="372" y1="149" x2="372" y2="175" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="358" y1="175" x2="386" y2="175" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<polygon points="415,60 415,160 535,110" fill="#fefce8" stroke="#ca8a04" stroke-width="2.5"/>')
        svg.append('<text x="427" y="93" font-size="14" font-weight="bold" fill="#854d0e">+</text>')
        svg.append('<text x="427" y="137" font-size="14" font-weight="bold" fill="#854d0e">-</text>')
        svg.append(f'<text x="467" y="107" text-anchor="middle" font-size="11" font-weight="bold" fill="#854d0e">{amp[4]}</text>')
        svg.append(f'<text x="475" y="175" text-anchor="middle" font-size="10" font-weight="bold" fill="#92400e">[{spec_label}]</text>')
        rf_label = r_list[2] if len(r_list) > 2 else "RF=0 (Unity)"
        svg.append('<polyline points="415,131 392,131 392,215 435,215" fill="none" stroke="#7c3aed" stroke-width="2"/>')
        svg.append('<rect x="435" y="201" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="480" y="218" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{rf_label}</text>')
        svg.append('<polyline points="525,215 560,215 560,110" fill="none" stroke="#7c3aed" stroke-width="2"/>')
        if len(r_list) > 3:
            svg.append('<line x1="392" y1="215" x2="392" y2="235" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<rect x="347" y="235" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="392" y="252" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{r_list[3]}</text>')
            svg.append('<line x1="392" y1="261" x2="392" y2="280" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="378" y1="280" x2="406" y2="280" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="535" y1="110" x2="630" y2="110" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<circle cx="630" cy="110" r="4" fill="#0f172a"/><text x="642" y="114" font-size="13" font-weight="bold">Vout</text></svg>')
        return "\n".join(svg)

    # Passive CR (High-Pass) vs Passive RC (Low-Pass)
    svg = ['<svg viewBox="0 0 680 180">']
    svg.append('<circle cx="55" cy="70" r="4" fill="#0f172a"/><text x="20" y="74" font-size="13" font-weight="bold">Vin</text>')
    if filter_type == "highpass":
        svg.append('<line x1="55" y1="70" x2="180" y2="70" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="180" y1="54" x2="180" y2="86" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="190" y1="54" x2="190" y2="86" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="185" y="45" text-anchor="middle" font-size="12" font-weight="bold" fill="#166534">{capacitors[0][0]}={capacitors[0][3]}</text>')
        svg.append('<line x1="190" y1="70" x2="560" y2="70" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="330" y1="70" x2="330" y2="102" stroke="#2563eb" stroke-width="2"/>')
        svg.append('<rect x="285" y="102" width="90" height="26" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="330" y="119" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{resistors[0][0]}={resistors[0][3]}</text>')
        svg.append('<line x1="330" y1="128" x2="330" y2="152" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="316" y1="152" x2="344" y2="152" stroke="#0f172a" stroke-width="2"/>')
    else:
        x = 110
        svg.append(f'<line x1="55" y1="70" x2="{x}" y2="70" stroke="#0f172a" stroke-width="2"/>')
        for r in resistors:
            svg.append(f'<rect x="{x}" y="56" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="{x+45}" y="74" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r[0]}={r[3]}</text>')
            x += 110
            svg.append(f'<line x1="{x-20}" y1="70" x2="{x}" y2="70" stroke="#0f172a" stroke-width="2"/>')
        for idx, c in enumerate(capacitors):
            cx = 220 + idx * 140
            svg.append(f'<line x1="{cx}" y1="70" x2="{cx}" y2="110" stroke="#16a34a" stroke-width="2"/>')
            svg.append(f'<line x1="{cx-14}" y1="110" x2="{cx+14}" y2="110" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<line x1="{cx-14}" y1="118" x2="{cx+14}" y2="118" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="{cx+18}" y="118" font-size="12" font-weight="bold" fill="#166534">{c[0]}={c[3]}</text>')
            svg.append(f'<line x1="{cx}" y1="118" x2="{cx}" y2="145" stroke="#0f172a" stroke-width="2"/>')
            svg.append(f'<line x1="{cx-12}" y1="145" x2="{cx+12}" y2="145" stroke="#0f172a" stroke-width="2"/>')
        svg.append(f'<line x1="{x}" y1="70" x2="560" y2="70" stroke="#0f172a" stroke-width="2"/>')
    svg.append('<circle cx="560" cy="70" r="4" fill="#0f172a"/><text x="572" y="74" font-size="13" font-weight="bold">Vout</text></svg>')
    return "\n".join(svg)


def render_single_bode_svg(bode_path: Path, spec: dict, metrics: dict, color: str) -> str:
    filter_type = spec.get("filter_type", "lowpass").lower()
    target = float(spec.get("target_hz", 1000.0))
    gain_db = float(spec.get("gain_db", 0.0))
    stop_hz = spec.get("stopband_hz")
    min_atten = spec.get("min_atten_db")

    if filter_type == "highpass":
        f_min_exp = math.floor(math.log10(min(target / 15.0, float(stop_hz or target) / 2.0)))
        f_max_exp = f_min_exp + 3.0
    else:
        f_max_exp = math.ceil(math.log10(max(target * 15.0, float(stop_hz or target) * 2.0)))
        f_min_exp = f_max_exp - 3.0

    decades = 3.0
    y_top_db = gain_db + 6.0
    y_span_db = 70.0

    def map_x(freq_hz: float) -> float:
        return 68.0 + (math.log10(freq_hz) - f_min_exp) / decades * 652.0

    def map_y(db_val: float) -> float:
        return 28.0 + ((y_top_db - db_val) / y_span_db) * 215.0

    pts = []
    if bode_path.exists():
        for line in bode_path.read_text(encoding="utf-8").splitlines():
            parts = line.strip().split()
            if len(parts) >= 2:
                try:
                    f, db = float(parts[0]), float(parts[1])
                    if f > 0 and f_min_exp <= math.log10(f) <= f_max_exp:
                        x = map_x(f)
                        y = min(245.0, max(12.0, map_y(db)))
                        pts.append(f"{x:.1f},{y:.1f}")
                except ValueError:
                    continue

    y_pass = map_y(gain_db)
    y_3db = map_y(gain_db - 3.0)
    y_40db = map_y(gain_db - 40.0)

    svg = ['<svg viewBox="0 0 760 278">']
    svg.append(f'<line x1="68" y1="{y_pass:.1f}" x2="720" y2="{y_pass:.1f}" stroke="#cbd5e1" />')
    svg.append(f'<line x1="68" y1="{y_3db:.1f}" x2="720" y2="{y_3db:.1f}" stroke="#94a3b8" stroke-dasharray="5,5" />')
    svg.append(f'<line x1="68" y1="{y_40db:.1f}" x2="720" y2="{y_40db:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3" />')
    svg.append(f'<text x="8" y="{y_pass+4:.1f}" font-size="11" fill="#475569">{gain_db:+.1f} dB</text>')
    svg.append(f'<text x="8" y="{y_3db+4:.1f}" font-size="11" fill="#475569">-3 dB</text>')
    svg.append(f'<text x="8" y="{y_40db+4:.1f}" font-size="11" fill="#475569">-40 dB</text>')

    if f_min_exp <= math.log10(target) <= f_max_exp:
        tx_target = map_x(target)
        svg.append(f'<line x1="{tx_target:.1f}" y1="16" x2="{tx_target:.1f}" y2="245" stroke="#0284c7" stroke-dasharray="4,4" />')
        svg.append(f'<text x="{tx_target:.1f}" y="13" text-anchor="middle" font-size="10" font-weight="bold" fill="#0369a1">Target fc ({format_freq_label(target)})</text>')

    if stop_hz and min_atten and f_min_exp <= math.log10(float(stop_hz)) <= f_max_exp:
        sx = map_x(float(stop_hz))
        sy = min(245.0, max(16.0, map_y(gain_db - float(min_atten))))
        anchor = "start" if filter_type == "highpass" else "end"
        dx = 6 if filter_type == "highpass" else -6
        svg.append(f'<circle cx="{sx:.1f}" cy="{sy:.1f}" r="4.5" fill="none" stroke="#dc2626" stroke-width="2" />')
        svg.append(f'<text x="{sx+dx:.1f}" y="{sy-7:.1f}" text-anchor="{anchor}" font-size="10" font-weight="bold" fill="#b91c1c">Stopband Goal (-{float(min_atten):.0f} dB)</text>')

    for d in range(4):
        tx = 68.0 + (d / 3.0) * 652.0
        svg.append(f'<text x="{tx:.0f}" y="266" text-anchor="middle" font-size="11" fill="#475569">{format_freq_label(10 ** (f_min_exp + d))}</text>')

    if pts:
        svg.append(f'<polyline fill="none" stroke="{color}" stroke-width="2.8" points="{" ".join(pts)}" />')

    f_sim = metrics.get("f_3db")
    if f_sim and f_min_exp <= math.log10(float(f_sim)) <= f_max_exp:
        mx = map_x(float(f_sim))
        my = min(245.0, max(12.0, map_y(float(metrics.get("vdb_pass", gain_db)) - 3.0)))
        svg.append(f'<circle cx="{mx:.1f}" cy="{my:.1f}" r="4.5" fill="{color}" />')

    svg.append('</svg>')
    return "\n".join(svg)


def main() -> None:
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8")) if SPEC_FILE.exists() else {}
    notes = json.loads(NOTES_FILE.read_text(encoding="utf-8")) if NOTES_FILE.exists() else {}
    filter_type = spec.get("filter_type", "lowpass").lower()
    target = float(spec.get("target_hz", 1000.0))

    trace_files = sorted(TRACES_DIR.glob("iter_*.json"), key=lambda p: int(p.stem.split("_")[1]))
    cards_html = ""
    last_netlist = ""

    for tf in trace_files:
        rec = json.loads(tf.read_text(encoding="utf-8"))
        iter_num = rec["iteration"]
        passed = bool(rec["passed"])
        color = "#16a34a" if passed else "#dc2626"

        cir_path = Path(rec["cir_file"])
        resistors, capacitors, amps, opamp_specs, raw_netlist = parse_netlist(cir_path)
        topo_name = detect_topology_name(resistors, capacitors, amps, filter_type)
        comp_summary = ", ".join([f"{r[0]}={r[3]}" for r in resistors] + [f"{c[0]}={c[3]}" for c in capacitors])
        if amps:
            amp_names = "/".join(dict.fromkeys(a[4] for a in amps))
            comp_summary += f" | Op-Amp ({len(amps)}x): {amp_names} ({compute_opamp_label(opamp_specs)})"

        last_netlist = raw_netlist
        schematic_svg = render_schematic_svg(resistors, capacitors, amps, opamp_specs, filter_type)
        m = rec.get("metrics", {})
        bode_svg = render_single_bode_svg(Path(rec["bode_file"]), spec, m, color)

        f_sim = m.get("f_3db")
        f_str = f"{f_sim:.1f} Hz ({(f_sim - target)/target*100:+.2f}%)" if f_sim else "N/A"
        metrics_line = f"f_-3dB = {f_str}"
        if "vdb_pass" in m:
            metrics_line += f" | Passband = {m['vdb_pass']:.2f} dB"
        if "vdb_peak" in m and "vdb_pass" in m:
            metrics_line += f" | Ripple = {m['vdb_peak'] - m['vdb_pass']:.2f} dB"
        if "vdb_stop" in m and "vdb_pass" in m:
            metrics_line += f" | Stopband Atten = {m['vdb_pass'] - m['vdb_stop']:.2f} dB"

        badge_bg = "#dcfce7" if passed else "#fee2e2"
        badge_fg = "#166534" if passed else "#991b1b"
        status_text = "PASS (All Specs Met)" if passed else "FAIL (Needs Adjustment)"
        agent_note = notes.get(f"iter_{iter_num}", "")
        diagnosis_html = diagnose_issue(rec, spec, max(1, len(capacitors)))

        issue_box = ""
        if not passed and diagnosis_html:
            issue_box = f"""
            <div class="issue-box">
              <strong>Result Diagnosis (Why This Run Failed):</strong>
              {diagnosis_html}
            </div>"""

        cards_html += f"""
        <div class="card" style="border-left: 6px solid {color};">
          <div class="card-header">
            <h3>Iteration {iter_num} — {topo_name}</h3>
            <span class="badge" style="background:{badge_bg}; color:{badge_fg};">{status_text}</span>
          </div>
          <p><strong>Components:</strong> <code>{comp_summary}</code></p>
          <p><strong>Actual ngspice Telemetry:</strong> <code>{metrics_line}</code></p>
          {issue_box}
          {f'<p style="margin-top:0.5rem;"><strong>Agent Engineering Rationale:</strong> {agent_note}</p>' if agent_note else ""}
          <div class="viz-grid">
            <div>
              <div class="viz-label">Simulated Bode Response (Iteration {iter_num})</div>
              {bode_svg}
            </div>
            <div>
              <div class="viz-label">Circuit Schematic</div>
              {schematic_svg}
            </div>
          </div>
        </div>"""

    html = f"""<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8" />
<title>Filter Designer — Deterministic Telemetry Report</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 1120px; margin: 2rem auto; background: #f1f5f9; color: #0f172a; padding: 0 1rem; line-height: 1.5; }}
  .panel {{ background: #ffffff; border-radius: 12px; padding: 1.4rem; margin-bottom: 1.2rem; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
  .card {{ background: #ffffff; border-radius: 10px; padding: 1.3rem 1.5rem; margin-bottom: 1.3rem; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
  .card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.6rem; }}
  .badge {{ padding: 0.25rem 0.7rem; border-radius: 999px; font-size: 0.85rem; font-weight: 600; }}
  .issue-box {{ background: #fef2f2; border: 1px solid #fecaca; border-radius: 8px; padding: 0.75rem 1rem; margin: 0.65rem 0; color: #7f1d1d; }}
  .viz-grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 1rem; margin-top: 0.9rem; align-items: start; }}
  .viz-label {{ font-size: 0.82rem; font-weight: 700; color: #475569; margin-bottom: 0.35rem; text-transform: uppercase; letter-spacing: 0.03em; }}
  @media (max-width: 820px) {{ .viz-grid {{ grid-template-columns: 1fr; }} }}
  svg {{ width: 100%; height: auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 0.9rem; border-radius: 8px; overflow-x: auto; font-size: 0.85rem; }}
</style>
</head>
<body>
  <h1>Deterministic Execution Telemetry — filter-designer Agent</h1>
  <div class="panel">
    <h3>1. Active Contract Specification (spec.json)</h3>
    <pre>{json.dumps(spec, indent=2)}</pre>
  </div>
  <h2>2. Step-by-Step Runs, Diagnostics &amp; Individual Bode Curves ({len(trace_files)} Recorded Runs)</h2>
  {cards_html}
  <div class="panel">
    <h3>3. Final Verified SPICE Netlist</h3>
    <pre>{last_netlist}</pre>
  </div>
</body>
</html>"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Generated deterministic telemetry report: {OUT_HTML}")


if __name__ == "__main__":
    main()

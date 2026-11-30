import json
import math
from pathlib import Path

TRACE_JSON = Path("reports/run_trace.json")
CIRCUIT_FILE = Path("circuits/rc_lowpass.cir")
OUT_HTML = Path("reports/latest_run.html")
SUFFIXES = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "m": 1e-3, "k": 1e3, "meg": 1e6}


def parse_val(raw: str) -> float:
    s = raw.strip().lower()
    for suf, mult in sorted(SUFFIXES.items(), key=lambda x: -len(x[0])):
        if s.endswith(suf):
            return float(s[: -len(suf)]) * mult
    return float(s)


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
                amps.append((name, n1, n2, parts[-1]))
    return resistors, capacitors, amps, opamp_specs, raw


def compute_opamp_label(opamp_specs: dict) -> str:
    try:
        a0_raw = next((v for k, v in opamp_specs.items() if k.startswith("E")), "1e5")
        r_pole_raw = next((v for k, v in opamp_specs.items() if "POLE" in k and k.startswith("R")), "1k")
        c_pole_raw = next((v for k, v in opamp_specs.items() if "POLE" in k and k.startswith("C")), "15.915u")
        r_out_raw = next((v for k, v in opamp_specs.items() if "OUT" in k and k.startswith("R")), "75")

        a0 = parse_val(a0_raw)
        rp = parse_val(r_pole_raw)
        cp = parse_val(c_pole_raw)
        rout = parse_val(r_out_raw)
        gbw_mhz = a0 / (2.0 * math.pi * rp * cp * 1e6)
        return f"A0={a0_raw}, GBW={gbw_mhz:.1f}MHz, Rout={rout:.0f}Ω"
    except Exception:
        return "Finite-GBW Op-Amp Macromodel"


def format_freq_label(hz: float) -> str:
    if hz >= 1e6:
        return f"{hz / 1e6:.2g} MHz"
    if hz >= 1e3:
        return f"{hz / 1e3:.2g} kHz"
    return f"{hz:.0f} Hz"


def render_schematic_svg(resistors, capacitors, amps, opamp_specs) -> str:
    if not resistors and not capacitors:
        return '<p style="color:#64748b;">No circuit netlist found to render.</p>'

    if amps:
        r_list = [f"{r[0]}={r[3]}" for r in resistors]
        c_list = [f"{c[0]}={c[3]}" for c in capacitors]
        amp = amps[0]
        spec_label = compute_opamp_label(opamp_specs)
        is_mfb = amp[1] in ("0", "gnd")

        if is_mfb:
            # Multiple Feedback (Inverting) Schematic
            svg = ['<svg viewBox="0 0 760 315" style="max-width:760px;">']
            svg.append('<text x="380" y="18" text-anchor="middle" font-size="12" font-weight="bold" fill="#475569">Topology: Active Multiple Feedback (MFB — Inverting)</text>')
            # Vin -> R1 -> node n1
            svg.append('<circle cx="40" cy="135" r="4" fill="#0f172a"/><text x="12" y="139" font-size="13" font-weight="bold">Vin</text>')
            svg.append('<line x1="40" y1="135" x2="85" y2="135" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<rect x="85" y="121" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="127" y="139" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[0] if len(r_list)>0 else "R1"}</text>')
            svg.append('<line x1="170" y1="135" x2="225" y2="135" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<circle cx="225" cy="135" r="3.5" fill="#0f172a"/>')

            # R2 (n1 -> vminus)
            svg.append('<line x1="225" y1="135" x2="265" y2="135" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<rect x="265" y="121" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="307" y="139" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[1] if len(r_list)>1 else "R2"}</text>')
            svg.append('<line x1="350" y1="135" x2="415" y2="135" stroke="#0f172a" stroke-width="2"/>')

            # R3 Feedback (n1 -> Vout)
            svg.append('<polyline points="225,135 225,45 340,45" fill="none" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<rect x="340" y="31" width="95" height="28" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="387" y="49" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{r_list[2] if len(r_list)>2 else "R3"}</text>')
            svg.append('<polyline points="435,45 570,45 570,155" fill="none" stroke="#7c3aed" stroke-width="2"/>')

            # C2 Integrating Feedback (vminus -> Vout)
            svg.append('<circle cx="385" cy="135" r="3" fill="#16a34a"/>')
            svg.append('<polyline points="385,135 385,88 455,88" fill="none" stroke="#16a34a" stroke-width="2"/>')
            svg.append('<line x1="455" y1="76" x2="455" y2="100" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="464" y1="76" x2="464" y2="100" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="460" y="70" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[1] if len(c_list)>1 else "C2"}</text>')
            svg.append('<polyline points="464,88 570,88" fill="none" stroke="#16a34a" stroke-width="2"/>')

            # C1 Shunt to Ground (n1 -> 0)
            svg.append('<line x1="225" y1="135" x2="225" y2="185" stroke="#16a34a" stroke-width="2"/>')
            svg.append('<line x1="209" y1="185" x2="241" y2="185" stroke="#16a34a" stroke-width="3"/>')
            svg.append('<line x1="209" y1="194" x2="241" y2="194" stroke="#16a34a" stroke-width="3"/>')
            svg.append(f'<text x="200" y="193" text-anchor="end" font-size="11" font-weight="bold" fill="#166534">{c_list[0] if len(c_list)>0 else "C1"}</text>')
            svg.append('<line x1="225" y1="194" x2="225" y2="222" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="211" y1="222" x2="239" y2="222" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="216" y1="228" x2="234" y2="228" stroke="#0f172a" stroke-width="2"/>')

            # Op-Amp Triangle (- on top, + grounded)
            svg.append('<polygon points="415,105 415,205 535,155" fill="#fefce8" stroke="#ca8a04" stroke-width="2.5"/>')
            svg.append('<text x="427" y="139" font-size="15" font-weight="bold" fill="#854d0e">-</text>')
            svg.append('<text x="427" y="183" font-size="14" font-weight="bold" fill="#854d0e">+</text>')
            svg.append(f'<text x="467" y="152" text-anchor="middle" font-size="11" font-weight="bold" fill="#854d0e">{amp[3]}</text>')
            svg.append(f'<text x="475" y="222" text-anchor="middle" font-size="10" font-weight="bold" fill="#92400e">[{spec_label}]</text>')
            # Non-inverting ground
            svg.append('<polyline points="415,178 390,178 390,205" fill="none" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="378" y1="205" x2="402" y2="205" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="383" y1="211" x2="397" y2="211" stroke="#0f172a" stroke-width="2"/>')

            # Output (plus optional 3rd-order post RC label)
            svg.append('<line x1="535" y1="155" x2="645" y2="155" stroke="#0f172a" stroke-width="2"/>')
            if len(r_list) > 3 or len(c_list) > 2:
                extra = " + ".join(r_list[3:] + c_list[2:])
                svg.append(f'<text x="595" y="255" text-anchor="middle" font-size="11" font-weight="bold" fill="#0f766e">3rd-Order Post Stage: {extra}</text>')
            svg.append('<circle cx="645" cy="155" r="4" fill="#0f172a"/><text x="657" y="159" font-size="13" font-weight="bold">Vout</text>')
            svg.append('</svg>')
            return "\n".join(svg)

        # Sallen-Key (Non-Inverting) Schematic
        svg = ['<svg viewBox="0 0 740 315" style="max-width:740px;">']
        svg.append('<text x="370" y="16" text-anchor="middle" font-size="12" font-weight="bold" fill="#475569">Topology: Active Sallen-Key (Non-Inverting)</text>')
        svg.append('<circle cx="45" cy="95" r="4" fill="#0f172a"/>')
        svg.append('<text x="15" y="99" font-size="13" font-weight="bold" fill="#0f172a">Vin</text>')
        svg.append('<line x1="45" y1="95" x2="105" y2="95" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="105" y="81" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="150" y="99" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[0] if len(r_list)>0 else "R1"}</text>')
        svg.append('<line x1="195" y1="95" x2="245" y2="95" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="245" y="81" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="290" y="99" text-anchor="middle" font-size="11" font-weight="bold" fill="#1e3a8a">{r_list[1] if len(r_list)>1 else "R2"}</text>')
        svg.append('<line x1="335" y1="95" x2="415" y2="95" stroke="#0f172a" stroke-width="2"/>')

        svg.append('<circle cx="220" cy="95" r="3" fill="#16a34a"/>')
        svg.append('<polyline points="220,95 220,45 355,45" fill="none" stroke="#16a34a" stroke-width="2"/>')
        svg.append('<line x1="355" y1="31" x2="355" y2="59" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="365" y1="31" x2="365" y2="59" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="360" y="25" text-anchor="middle" font-size="11" font-weight="bold" fill="#166534">{c_list[0] if len(c_list)>0 else "C1"}</text>')
        svg.append('<polyline points="365,45 560,45 560,115" fill="none" stroke="#16a34a" stroke-width="2"/>')

        svg.append('<circle cx="372" cy="95" r="3" fill="#16a34a"/>')
        svg.append('<line x1="372" y1="95" x2="372" y2="145" stroke="#16a34a" stroke-width="2"/>')
        svg.append('<line x1="356" y1="145" x2="388" y2="145" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="356" y1="154" x2="388" y2="154" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="348" y="153" text-anchor="end" font-size="11" font-weight="bold" fill="#166534">{c_list[1] if len(c_list)>1 else "C2"}</text>')
        svg.append('<line x1="372" y1="154" x2="372" y2="182" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="358" y1="182" x2="386" y2="182" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="363" y1="188" x2="381" y2="188" stroke="#0f172a" stroke-width="2"/>')

        svg.append('<polygon points="415,65 415,165 535,115" fill="#fefce8" stroke="#ca8a04" stroke-width="2.5"/>')
        svg.append('<text x="427" y="98" font-size="14" font-weight="bold" fill="#854d0e">+</text>')
        svg.append('<text x="427" y="142" font-size="14" font-weight="bold" fill="#854d0e">-</text>')
        svg.append(f'<text x="467" y="112" text-anchor="middle" font-size="11" font-weight="bold" fill="#854d0e">{amp[3]}</text>')
        svg.append(f'<text x="475" y="180" text-anchor="middle" font-size="10" font-weight="bold" fill="#92400e">[{spec_label}]</text>')

        rf_label = r_list[2] if len(r_list) > 2 else "RF=0 (Unity)"
        svg.append('<polyline points="415,136 392,136 392,225 435,225" fill="none" stroke="#7c3aed" stroke-width="2"/>')
        svg.append('<rect x="435" y="211" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="480" y="228" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{rf_label}</text>')
        svg.append('<polyline points="525,225 560,225 560,115" fill="none" stroke="#7c3aed" stroke-width="2"/>')

        if len(r_list) > 3:
            rg_label = r_list[3]
            svg.append('<circle cx="392" cy="225" r="3" fill="#7c3aed"/>')
            svg.append('<line x1="392" y1="225" x2="392" y2="245" stroke="#7c3aed" stroke-width="2"/>')
            svg.append('<rect x="347" y="245" width="90" height="26" fill="#f5f3ff" stroke="#7c3aed" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="392" y="262" text-anchor="middle" font-size="11" font-weight="bold" fill="#5b21b6">{rg_label}</text>')
            svg.append('<line x1="392" y1="271" x2="392" y2="290" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="378" y1="290" x2="406" y2="290" stroke="#0f172a" stroke-width="2"/>')
            svg.append('<line x1="383" y1="296" x2="401" y2="296" stroke="#0f172a" stroke-width="2"/>')

        svg.append('<line x1="535" y1="115" x2="630" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<circle cx="630" cy="115" r="4" fill="#0f172a"/><text x="642" y="119" font-size="13" font-weight="bold">Vout</text>')
        svg.append('</svg>')
        return "\n".join(svg)

    # Passive fallback
    svg = ['<svg viewBox="0 0 680 200" style="max-width:680px;">']
    svg.append('<circle cx="55" cy="75" r="4" fill="#0f172a"/><text x="20" y="79" font-size="13" font-weight="bold">Vin</text>')
    x = 110
    svg.append(f'<line x1="55" y1="75" x2="{x}" y2="75" stroke="#0f172a" stroke-width="2"/>')
    for r in resistors:
        svg.append(f'<rect x="{x}" y="61" width="90" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="{x+45}" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r[0]}: {r[3]}</text>')
        x += 110
        svg.append(f'<line x1="{x-20}" y1="75" x2="{x}" y2="75" stroke="#0f172a" stroke-width="2"/>')
    for idx, c in enumerate(capacitors):
        cx = 220 + idx * 140
        svg.append(f'<line x1="{cx}" y1="75" x2="{cx}" y2="120" stroke="#16a34a" stroke-width="2"/>')
        svg.append(f'<text x="{cx+8}" y="115" font-size="12" font-weight="bold" fill="#166534">{c[0]}: {c[3]}</text>')
    svg.append(f'<line x1="{x}" y1="75" x2="560" y2="75" stroke="#0f172a" stroke-width="2"/>')
    svg.append('<circle cx="560" cy="75" r="4" fill="#0f172a"/><text x="572" y="79" font-size="13" font-weight="bold">Vout</text></svg>')
    return "\n".join(svg)


def build_bode_svg_points(f_3db: float, f_min_exp: float, decades: float, gain_db: float = 0.0, order: int = 1) -> str:
    freqs = [10 ** (f_min_exp + i * decades / 140) for i in range(141)]
    points = []
    for f in freqs:
        mag_db = gain_db - 10.0 * order * math.log10(1.0 + (f / f_3db) ** 2)
        x = 75 + (math.log10(f) - f_min_exp) / decades * 665
        y = 45 + ((gain_db - mag_db) / 45.0) * 205
        points.append(f"{x:.1f},{min(255.0, max(20.0, y)):.1f}")
    return " ".join(points)


def main() -> None:
    data = json.loads(TRACE_JSON.read_text(encoding="utf-8"))
    target = float(data["target_hz"])
    gain_db = float(data.get("gain_db", 0.0))
    palette = ["#dc2626", "#16a34a", "#2563eb", "#d97706", "#7c3aed"]

    f_max_exp = math.ceil(math.log10(target * 10.0))
    f_min_exp = f_max_exp - 3.0
    decades = 3.0

    resistors, capacitors, amps, opamp_specs, raw_netlist = parse_netlist(CIRCUIT_FILE)
    order = 3 if len(capacitors) >= 3 else (2 if (amps or len(capacitors) >= 2) else 1)
    schematic_html = render_schematic_svg(resistors, capacitors, amps, opamp_specs)

    curves_svg, legend_svg, cards_html = "", "", ""
    for idx, step in enumerate(data["iterations"]):
        color = palette[idx % len(palette)]
        f_sim = float(step["simulated_f3db_hz"])
        err_pct = (f_sim - target) / target * 100.0
        passed = bool(step["passed"])
        status_text = "PASS (Spec Met)" if passed else "FAIL (Retrying)"
        badge_bg = "#dcfce7" if passed else "#fee2e2"
        badge_fg = "#166534" if passed else "#991b1b"

        curves_svg += f'<polyline fill="none" stroke="{color}" stroke-width="2.5" points="{build_bode_svg_points(f_sim, f_min_exp, decades, gain_db, order)}" />\n'
        ly = 42 + idx * 20
        legend_svg += f'<line x1="530" y1="{ly}" x2="555" y2="{ly}" stroke="{color}" stroke-width="3" /><text x="562" y="{ly+4}" font-size="12" fill="#1e293b">Iter {idx+1} ({format_freq_label(f_sim)})</text>\n'

        cards_html += f"""
        <div class="card" style="border-left: 6px solid {color};">
          <div class="card-header">
            <h3>Iteration {idx + 1}</h3>
            <span class="badge" style="background:{badge_bg}; color:{badge_fg};">{status_text}</span>
          </div>
          <p><strong>Selected Components &amp; Topology:</strong> {step["components"]}</p>
          <p><strong>Selection Rationale:</strong> {step["reasoning"]}</p>
          <p><strong>ngspice Simulation Output:</strong> <code>f_-3dB = {f_sim:.2f} Hz</code> (Deviation: <strong>{err_pct:+.2f}%</strong> from {target:.0f} Hz)</p>
          <p><strong>Engineering Interpretation:</strong> {step["meaning"]}</p>
        </div>"""

    ticks_svg = ""
    for d in range(4):
        tx = 75 + (d / 3.0) * 665
        label = format_freq_label(10 ** (f_min_exp + d))
        ticks_svg += f'<text x="{tx:.0f}" y="275" text-anchor="middle" font-size="11" fill="#475569">{label}</text>\n'

    y_3db = 45 + (3.0 / 45.0) * 205
    y_30db = 45 + (30.0 / 45.0) * 205

    html = f"""<!doctype html>
<html lang="en" dir="ltr">
<head>
<meta charset="utf-8" />
<title>Filter Designer — Visual Run Report</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 920px; margin: 2rem auto; background: #f1f5f9; color: #0f172a; padding: 0 1rem; line-height: 1.5; }}
  .panel {{ background: #ffffff; border-radius: 12px; padding: 1.4rem; margin-bottom: 1.2rem; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
  .card {{ background: #ffffff; border-radius: 10px; padding: 1.2rem 1.4rem; margin-bottom: 1rem; box-shadow: 0 1px 4px rgba(0,0,0,0.08); }}
  .card-header {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.6rem; }}
  .badge {{ padding: 0.25rem 0.65rem; border-radius: 999px; font-size: 0.85rem; font-weight: 600; }}
  svg {{ width: 100%; height: auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 0.9rem; border-radius: 8px; overflow-x: auto; font-size: 0.85rem; }}
</style>
</head>
<body>
  <h1>Visual Execution Report — filter-designer Agent</h1>
  <div class="panel">
    <h3>1. Request &amp; Glossary Normalization</h3>
    <p><strong>Original Prompt:</strong> {data["user_request"]}</p>
    <p><strong>GLOSSARY.md Mapping:</strong> {data["glossary_mapping"]}</p>
    <p><strong>Target Cutoff:</strong> <code>{target:.0f} Hz</code> | <strong>Target Passband Gain:</strong> <code>{gain_db:+.1f} dB</code></p>
  </div>
  <div class="panel">
    <h3>2. Final Circuit Schematic &amp; SPICE Netlist</h3>
    <div style="text-align:center;">{schematic_html}</div>
    <pre>{raw_netlist}</pre>
  </div>
  <div class="panel">
    <h3>3. Frequency Response Comparison (Bode Magnitude)</h3>
    <svg viewBox="0 0 780 290">
      <line x1="75" y1="45" x2="740" y2="45" stroke="#cbd5e1" />
      <line x1="75" y1="{y_3db:.1f}" x2="740" y2="{y_3db:.1f}" stroke="#94a3b8" stroke-dasharray="5,5" />
      <line x1="75" y1="{y_30db:.1f}" x2="740" y2="{y_30db:.1f}" stroke="#e2e8f0" stroke-dasharray="3,3" />
      <text x="12" y="49" font-size="11" fill="#475569">{gain_db:+.1f} dB</text>
      <text x="12" y="{y_3db+4:.1f}" font-size="11" fill="#475569">-3 dB</text>
      <text x="12" y="{y_30db+4:.1f}" font-size="11" fill="#475569">-30 dB</text>
      {ticks_svg}{curves_svg}{legend_svg}
    </svg>
  </div>
  <h2>4. Decision &amp; Iteration Log</h2>
  {cards_html}
</body>
</html>"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Generated visual report: {OUT_HTML}")


if __name__ == "__main__":
    main()

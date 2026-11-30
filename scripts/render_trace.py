import json
import math
from pathlib import Path

TRACE_JSON = Path("reports/run_trace.json")
CIRCUIT_FILE = Path("circuits/rc_lowpass.cir")
OUT_HTML = Path("reports/latest_run.html")
SPEC_FILE = Path("spec.json")


def parse_netlist(cir_path: Path):
    if not cir_path.exists():
        return [], [], ""
    raw = cir_path.read_text(encoding="utf-8")
    resistors, capacitors = [], []
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith(("*", ".", ";")):
            continue
        parts = s.split()
        if len(parts) >= 4:
            name, n1, n2, val = parts[0], parts[1].lower(), parts[2].lower(), parts[3]
            if name.upper().startswith("R"):
                resistors.append((name, n1, n2, val))
            elif name.upper().startswith("C"):
                capacitors.append((name, n1, n2, val))
    return resistors, capacitors, raw


def render_schematic_svg(resistors, capacitors, sallen_key=False) -> str:
    if not resistors and not capacitors:
        return '<p style="color:#64748b;">No circuit netlist found to render.</p>'

    if sallen_key:
        r1, r2 = resistors[0], resistors[1]
        c1, c2 = capacitors[0], capacitors[1]
        return "\n".join(
            [
                '<svg viewBox="0 0 680 220" style="max-width:680px;">',
                '<circle cx="55" cy="75" r="4" fill="#0f172a"/>',
                '<text x="20" y="79" font-size="13" font-weight="bold" fill="#0f172a">Vin</text>',
                '<line x1="55" y1="75" x2="105" y2="75" stroke="#0f172a" stroke-width="2"/>',
                '<rect x="105" y="61" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>',
                f'<text x="147" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r1[0]}: {r1[3]}</text>',
                '<line x1="190" y1="75" x2="235" y2="75" stroke="#0f172a" stroke-width="2"/>',
                '<rect x="235" y="61" width="85" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>',
                f'<text x="277" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r2[0]}: {r2[3]}</text>',
                '<line x1="320" y1="75" x2="375" y2="75" stroke="#0f172a" stroke-width="2"/>',
                '<polygon points="375,48 375,102 430,75" fill="#f8fafc" stroke="#7c3aed" stroke-width="2"/>',
                '<text x="394" y="79" font-size="11" font-weight="bold" fill="#5b21b6">E1</text>',
                '<line x1="430" y1="75" x2="540" y2="75" stroke="#0f172a" stroke-width="2"/>',
                '<circle cx="540" cy="75" r="4" fill="#0f172a"/>',
                '<text x="552" y="79" font-size="13" font-weight="bold" fill="#0f172a">Vout</text>',
                '<line x1="190" y1="75" x2="190" y2="30" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="190" y1="30" x2="300" y2="30" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="300" y1="18" x2="300" y2="42" stroke="#16a34a" stroke-width="3"/>',
                '<line x1="310" y1="18" x2="310" y2="42" stroke="#16a34a" stroke-width="3"/>',
                '<line x1="310" y1="30" x2="520" y2="30" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="520" y1="30" x2="520" y2="75" stroke="#0f172a" stroke-width="2"/>',
                f'<text x="305" y="12" text-anchor="middle" font-size="12" font-weight="bold" fill="#166534">{c1[0]}: {c1[3]}</text>',
                '<line x1="320" y1="75" x2="320" y2="120" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="302" y1="120" x2="338" y2="120" stroke="#16a34a" stroke-width="3"/>',
                '<line x1="302" y1="130" x2="338" y2="130" stroke="#16a34a" stroke-width="3"/>',
                f'<text x="344" y="129" font-size="12" font-weight="bold" fill="#166534">{c2[0]}: {c2[3]}</text>',
                '<line x1="320" y1="130" x2="320" y2="170" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="306" y1="170" x2="334" y2="170" stroke="#0f172a" stroke-width="2"/>',
                '<line x1="311" y1="176" x2="329" y2="176" stroke="#0f172a" stroke-width="2"/>',
                '</svg>',
            ]
        )

    parallel = (
        len(resistors) == 2
        and {resistors[0][1], resistors[0][2]} == {resistors[1][1], resistors[1][2]}
    )
    two_stage = len(capacitors) >= 2 and len(resistors) >= 2

    svg = ['<svg viewBox="0 0 680 220" style="max-width:680px;">']
    svg.append('<circle cx="55" cy="75" r="4" fill="#0f172a"/>')
    svg.append('<text x="20" y="79" font-size="13" font-weight="bold" fill="#0f172a">Vin</text>')
    svg.append('<line x1="55" y1="75" x2="120" y2="75" stroke="#0f172a" stroke-width="2"/>')

    if two_stage:
        r1, r2 = resistors[0], resistors[1]
        c1, c2 = capacitors[0], capacitors[1]
        svg.append('<rect x="120" y="61" width="80" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="160" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r1[0]}: {r1[3]}</text>')
        svg.append('<line x1="200" y1="75" x2="310" y2="75" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="255" y1="75" x2="255" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="237" y1="115" x2="273" y2="115" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="237" y1="125" x2="273" y2="125" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="280" y="124" font-size="12" font-weight="bold" fill="#166534">{c1[0]}: {c1[3]}</text>')
        svg.append('<line x1="255" y1="125" x2="255" y2="165" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="241" y1="165" x2="269" y2="165" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="246" y1="171" x2="264" y2="171" stroke="#0f172a" stroke-width="2"/>')

        svg.append('<rect x="310" y="61" width="80" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="350" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r2[0]}: {r2[3]}</text>')
        svg.append('<line x1="390" y1="75" x2="540" y2="75" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="460" y1="75" x2="460" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="442" y1="115" x2="478" y2="115" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="442" y1="125" x2="478" y2="125" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="485" y="124" font-size="12" font-weight="bold" fill="#166534">{c2[0]}: {c2[3]}</text>')
        svg.append('<line x1="460" y1="125" x2="460" y2="165" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="446" y1="165" x2="474" y2="165" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="451" y1="171" x2="469" y2="171" stroke="#0f172a" stroke-width="2"/>')
    elif parallel:
        r1, r2 = resistors[0], resistors[1]
        svg.append('<line x1="120" y1="45" x2="120" y2="105" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="120" y1="45" x2="150" y2="45" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="120" y1="105" x2="150" y2="105" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<rect x="150" y="31" width="95" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="197" y="49" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r1[0]}: {r1[3]}</text>')
        svg.append('<rect x="150" y="91" width="95" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
        svg.append(f'<text x="197" y="109" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r2[0]}: {r2[3]}</text>')
        svg.append('<line x1="245" y1="45" x2="275" y2="45" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="245" y1="105" x2="275" y2="105" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="275" y1="45" x2="275" y2="105" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="275" y1="75" x2="540" y2="75" stroke="#0f172a" stroke-width="2"/>')
    else:
        x = 120
        for idx, r in enumerate(resistors):
            svg.append(f'<rect x="{x}" y="61" width="95" height="28" fill="#eff6ff" stroke="#2563eb" stroke-width="2" rx="4"/>')
            svg.append(f'<text x="{x+47}" y="79" text-anchor="middle" font-size="12" font-weight="bold" fill="#1e3a8a">{r[0]}: {r[3]}</text>')
            x += 95
            if idx < len(resistors) - 1:
                svg.append(f'<line x1="{x}" y1="75" x2="{x+30}" y2="75" stroke="#0f172a" stroke-width="2"/>')
                x += 30
        svg.append(f'<line x1="{x}" y1="75" x2="540" y2="75" stroke="#0f172a" stroke-width="2"/>')

    if not two_stage and capacitors:
        c = capacitors[0]
        svg.append('<line x1="410" y1="75" x2="410" y2="115" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="390" y1="115" x2="430" y2="115" stroke="#16a34a" stroke-width="3"/>')
        svg.append('<line x1="390" y1="125" x2="430" y2="125" stroke="#16a34a" stroke-width="3"/>')
        svg.append(f'<text x="438" y="124" font-size="12" font-weight="bold" fill="#166534">{c[0]}: {c[3]}</text>')
        svg.append('<line x1="410" y1="125" x2="410" y2="170" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="395" y1="170" x2="425" y2="170" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="400" y1="176" x2="420" y2="176" stroke="#0f172a" stroke-width="2"/>')
        svg.append('<line x1="405" y1="182" x2="415" y2="182" stroke="#0f172a" stroke-width="2"/>')

    svg.append('<circle cx="540" cy="75" r="4" fill="#0f172a"/>')
    svg.append('<text x="552" y="79" font-size="13" font-weight="bold" fill="#0f172a">Vout</text>')
    svg.append('</svg>')
    return "\n".join(svg)


def build_bode_svg_points(f_3db: float, q=None) -> str:
    freqs = [10 ** (2 + i * 3 / 100) for i in range(101)]
    f0 = None
    if q is not None:
        coefficient = 1 / q**2 - 2
        ratio_squared = (-coefficient + math.sqrt(coefficient**2 + 4)) / 2
        f0 = f_3db / math.sqrt(ratio_squared)

    points = []
    for f in freqs:
        if q is None:
            mag_db = -10.0 * math.log10(1.0 + (f / f_3db) ** 2)
        else:
            ratio = f / f0
            mag_db = -10.0 * math.log10((1 - ratio**2) ** 2 + (ratio / q) ** 2)
        x = 70 + (math.log10(f) - 2.0) / 3.0 * 670
        y = 30 + (-mag_db / 50.0) * 220
        points.append(f"{x:.1f},{y:.1f}")
    return " ".join(points)


def main() -> None:
    if not TRACE_JSON.exists():
        raise FileNotFoundError(f"Missing trace file: {TRACE_JSON}")

    data = json.loads(TRACE_JSON.read_text(encoding="utf-8"))
    spec = json.loads(SPEC_FILE.read_text(encoding="utf-8"))
    target = float(data["target_hz"])
    tolerance = float(spec.get("tolerance_pct", 5.0)) / 100.0
    tol_min, tol_max = target * (1 - tolerance), target * (1 + tolerance)
    palette = ["#dc2626", "#16a34a", "#2563eb", "#d97706", "#7c3aed"]

    resistors, capacitors, raw_netlist = parse_netlist(CIRCUIT_FILE)
    is_sallen_key = any(line.strip().upper().startswith("E") for line in raw_netlist.splitlines())
    schematic_html = render_schematic_svg(resistors, capacitors, is_sallen_key)

    curves_svg = ""
    legend_svg = ""
    cards_html = ""

    for idx, step in enumerate(data["iterations"]):
        color = palette[idx % len(palette)]
        f_sim = float(step["simulated_f3db_hz"])
        q = float(step["q"]) if "q" in step else None
        err_pct = (f_sim - target) / target * 100.0
        passed = bool(step["passed"])
        status_text = "PASS (Spec Met)" if passed else "FAIL (Retrying)"
        badge_bg = "#dcfce7" if passed else "#fee2e2"
        badge_fg = "#166534" if passed else "#991b1b"

        curves_svg += (
            f'<polyline fill="none" stroke="{color}" stroke-width="2.5" '
            f'points="{build_bode_svg_points(f_sim, q)}" />\n'
        )
        legend_y = 48 + idx * 20
        legend_svg += (
            f'<line x1="540" y1="{legend_y}" x2="565" y2="{legend_y}" stroke="{color}" stroke-width="3" />'
            f'<text x="572" y="{legend_y + 4}" font-size="12" fill="#1e293b">Iteration {idx + 1} ({f_sim:.0f} Hz)</text>\n'
        )

        cards_html += f"""
        <div class="card" style="border-left: 6px solid {color};">
          <div class="card-header">
            <h3>Iteration {idx + 1}</h3>
            <span class="badge" style="background:{badge_bg}; color:{badge_fg};">{status_text}</span>
          </div>
          <p><strong>Selected E12 Components:</strong> {step["components"]}</p>
          <p><strong>Selection Rationale:</strong> {step["reasoning"]}</p>
          <p><strong>ngspice Simulation Output:</strong> <code>f_-3dB = {f_sim:.2f} Hz</code> (Deviation: <strong>{err_pct:+.2f}%</strong> from {target:.0f} Hz target)</p>
          <p><strong>Engineering Interpretation:</strong> {step["meaning"]}</p>
        </div>
        """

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
  .card-header h3 {{ margin: 0; }}
  .badge {{ padding: 0.25rem 0.65rem; border-radius: 999px; font-size: 0.85rem; font-weight: 600; }}
  svg {{ width: 100%; height: auto; background: #ffffff; border: 1px solid #cbd5e1; border-radius: 8px; }}
  pre {{ background: #0f172a; color: #e2e8f0; padding: 0.9rem; border-radius: 8px; overflow-x: auto; font-size: 0.85rem; }}
  code {{ background: #f8fafc; padding: 0.15rem 0.4rem; border-radius: 4px; border: 1px solid #e2e8f0; }}
</style>
</head>
<body>
  <h1>Visual Execution Report — filter-designer Agent</h1>

  <div class="panel">
    <h3>1. Request &amp; Glossary Normalization</h3>
    <p><strong>Original Prompt:</strong> {data["user_request"]}</p>
    <p><strong>GLOSSARY.md Mapping:</strong> {data["glossary_mapping"]}</p>
    <p><strong>Target Cutoff Frequency:</strong> <code>{target:.0f} Hz</code> (Spec bounds: <code>{tol_min:.0f}–{tol_max:.0f} Hz</code>)</p>
  </div>

  <div class="panel">
    <h3>2. Final Circuit Schematic &amp; SPICE Netlist</h3>
    <div style="text-align:center;">{schematic_html}</div>
    <pre>{raw_netlist}</pre>
  </div>

  <div class="panel">
    <h3>3. Frequency Response Comparison (Bode Magnitude)</h3>
    <svg viewBox="0 0 780 290">
      <line x1="70" y1="30" x2="740" y2="30" stroke="#cbd5e1" />
      <line x1="70" y1="43.2" x2="740" y2="43.2" stroke="#94a3b8" stroke-dasharray="5,5" />
      <line x1="70" y1="250" x2="740" y2="250" stroke="#cbd5e1" />
      <text x="18" y="34" font-size="11" fill="#475569">0 dB</text>
      <text x="18" y="47" font-size="11" fill="#475569">-3 dB</text>
      <text x="14" y="253" font-size="11" fill="#475569">-50 dB</text>
      <text x="70" y="272" font-size="11" fill="#475569">100 Hz</text>
      <text x="293" y="272" font-size="11" fill="#475569">1 kHz</text>
      <text x="517" y="272" font-size="11" fill="#475569">10 kHz</text>
      <text x="705" y="272" font-size="11" fill="#475569">100 kHz</text>
      {curves_svg}
      {legend_svg}
    </svg>
  </div>

  <h2>4. Decision &amp; Iteration Log</h2>
  {cards_html}
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Generated English visual report: {OUT_HTML}")


if __name__ == "__main__":
    main()

import json
import math
from pathlib import Path

TRACE_JSON = Path("reports/run_trace.json")
OUT_HTML = Path("reports/latest_run.html")


def bode_points(f_3db: float):
    freqs = [10 ** (2 + i * 2 / 80) for i in range(81)]  # 100 Hz to 10 kHz
    pts = []
    for f in freqs:
        mag_db = -10.0 * math.log10(1.0 + (f / f_3db) ** 2)
        x = 60 + (math.log10(f) - 2.0) / 2.0 * 680
        y = 30 + (-mag_db / 25.0) * 220
        pts.append(f"{x:.1f},{y:.1f}")
    return " ".join(pts)


def main():
    data = json.loads(TRACE_JSON.read_text(encoding="utf-8"))
    target = data["target_hz"]
    tol_min, tol_max = target * 0.95, target * 1.05

    cards_html = ""
    polylines = ""
    colors = ["#dc2626", "#16a34a", "#2563eb"]

    for idx, step in enumerate(data["iterations"]):
        color = colors[idx % len(colors)]
        f_sim = step["simulated_f3db_hz"]
        err_pct = (f_sim - target) / target * 100.0
        polylines += (
            f'<polyline fill="none" stroke="{color}" stroke-width="2.5" '
            f'points="{bode_points(f_sim)}" />\n'
        )
        badge = "PASS" if step["passed"] else "FAIL — Retrying"
        cards_html += f"""
        <div class="card" style="border-right: 5px solid {color};">
          <h3>איטרציה {idx + 1}: {badge}</h3>
          <p><strong>רכיבי E12 שנבחרו:</strong> {step["components"]}</p>
          <p><strong>למה נבחרו:</strong> {step["reasoning"]}</p>
          <p><strong>תוצאת ngspice:</strong> f<sub>-3dB</sub> = {f_sim:.2f} Hz (סטייה של {err_pct:+.2f}% מהיעד {target} Hz)</p>
          <p><strong>משמעות הנדסית:</strong> {step["meaning"]}</p>
        </div>
        """

    html = f"""<!doctype html>
<html lang="he" dir="rtl">
<head>
<meta charset="utf-8" />
<title>Filter Designer — Visual Run Report</title>
<style>
  body {{ font-family: system-ui, sans-serif; max-width: 860px; margin: 2rem auto; background: #f8fafc; color: #0f172a; padding: 0 1rem; }}
  .box {{ background: #fff; border-radius: 10px; padding: 1.25rem; margin-bottom: 1rem; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  .card {{ background: #fff; border-radius: 8px; padding: 1rem 1.25rem; margin-bottom: 0.9rem; box-shadow: 0 1px 3px rgba(0,0,0,.08); }}
  svg {{ width: 100%; height: auto; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; }}
</style>
</head>
<body>
  <h1>דוח ריצה ויזואלי — filter-designer</h1>
  <div class="box">
    <p><strong>הבקשה המקורית:</strong> {data["user_request"]}</p>
    <p><strong>תרגום מילון מונחים (GLOSSARY.md):</strong> {data["glossary_mapping"]}</p>
    <p><strong>טווח קבלה במפרט (tests/):</strong> {tol_min:.0f} Hz – {tol_max:.0f} Hz</p>
  </div>

  <div class="box">
    <h3>עקומת תגובה לתדר (Bode Magnitude) לפי איטרציות</h3>
    <svg viewBox="0 0 780 290">
      <line x1="60" y1="30" x2="740" y2="30" stroke="#cbd5e1" />
      <line x1="60" y1="56.4" x2="740" y2="56.4" stroke="#94a3b8" stroke-dasharray="5,5" />
      <text x="12" y="60" font-size="11" fill="#475569">-3 dB</text>
      <text x="12" y="34" font-size="11" fill="#475569">0 dB</text>
      <text x="60" y="272" font-size="11" fill="#475569">100 Hz</text>
      <text x="385" y="272" font-size="11" fill="#475569">1 kHz</text>
      <text x="705" y="272" font-size="11" fill="#475569">10 kHz</text>
      {polylines}
    </svg>
  </div>

  {cards_html}
</body>
</html>
"""
    OUT_HTML.write_text(html, encoding="utf-8")
    print(f"Visual report generated: {OUT_HTML}")


if __name__ == "__main__":
    main()

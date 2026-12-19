"""Generate simple, dependency-free SVG charts for docs/EDA.md from data/clean/."""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

CLEAN = Path("data/clean")
OUT = Path("docs/charts")
OUT.mkdir(parents=True, exist_ok=True)


def read_csv(name: str) -> list[dict[str, str]]:
    with (CLEAN / name).open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def svg_header(w: int, h: int, title: str, subtitle: str) -> list[str]:
    return [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="font-family: -apple-system, BlinkMacSystemFont, Segoe UI, sans-serif; background:#ffffff;">',
        f'<rect width="{w}" height="{h}" fill="#ffffff"/>',
        f'<text x="24" y="30" font-size="16" font-weight="700" fill="#111827">{title}</text>',
        f'<text x="24" y="50" font-size="12" fill="#4b5563">{subtitle}</text>',
    ]


def chart_monthly_billing(summary: dict) -> None:
    ms = summary["billing"]["monthly_summary"]
    months = sorted(ms.keys())
    pos_outlets = [ms[m]["pos_outlets"] for m in months]
    vals_cr = [ms[m]["value"] / 1e7 for m in months]

    w, h = 720, 300
    lines = svg_header(
        w, h,
        "Active Billing Outlets Dropped 38.9% While Revenue Stayed Flat",
        "Monthly positive-billing outlets (bars) vs total revenue in Rs Cr (line), 2026-02 to 2026-07",
    )
    left, right, top, bottom = 58, 58, 76, 48
    pw = w - left - right
    ph = h - top - bottom
    max_o = 500
    max_v = 40.0

    # Grid lines
    for tick in [0, 100, 200, 300, 400, 500]:
        y = top + ph - (tick / max_o) * ph
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+pw}" y2="{y:.1f}" stroke="#e5e7eb" stroke-width="1"/>')
        lines.append(f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{tick}</text>')
    for tick_v in [0, 10, 20, 30, 40]:
        y = top + ph - (tick_v / max_v) * ph
        lines.append(f'<text x="{left+pw+8}" y="{y+4:.1f}" text-anchor="start" font-size="11" fill="#b45309">{tick_v} Cr</text>')

    step = pw / len(months)
    bar_w = step * 0.56
    pts = []
    for i, m in enumerate(months):
        cx = left + step * (i + 0.5)
        bx = cx - bar_w / 2
        bh = (pos_outlets[i] / max_o) * ph
        by = top + ph - bh
        lines.append(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bar_w:.1f}" height="{bh:.1f}" rx="4" fill="#2563eb" opacity="0.88"/>')
        lines.append(f'<text x="{cx:.1f}" y="{by-6:.1f}" text-anchor="middle" font-size="11" font-weight="600" fill="#1e3a8a">{pos_outlets[i]}</text>')
        lines.append(f'<text x="{cx:.1f}" y="{top+ph+18}" text-anchor="middle" font-size="11" fill="#374151">{m}</text>')
        vy = top + ph - (vals_cr[i] / max_v) * ph
        pts.append((cx, vy, vals_cr[i]))

    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y, _ in pts)
    lines.append(f'<polyline fill="none" stroke="#d97706" stroke-width="3" points="{poly}"/>')
    for x, y, v in pts:
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="#d97706" stroke="#fff" stroke-width="1.5"/>')
        lines.append(f'<text x="{x:.1f}" y="{y-10:.1f}" text-anchor="middle" font-size="10" font-weight="600" fill="#92400e">{v:.1f}</text>')

    # Legend
    lines.append(f'<rect x="{left}" y="{h-18}" width="12" height="10" rx="2" fill="#2563eb" opacity="0.88"/>')
    lines.append(f'<text x="{left+18}" y="{h-9}" font-size="11" fill="#374151">Active billing outlets (Units &gt; 0)</text>')
    lines.append(f'<line x1="{left+220}" y1="{h-13}" x2="{left+240}" y2="{h-13}" stroke="#d97706" stroke-width="3"/>')
    lines.append(f'<text x="{left+246}" y="{h-9}" font-size="11" fill="#374151">Total revenue (Rs Cr)</text>')
    lines.append("</svg>")
    (OUT / "monthly_billing.svg").write_text("\n".join(lines), encoding="utf-8")


def chart_value_concentration(billing: list[dict[str, str]], outlets: list[dict[str, str]]) -> None:
    val = defaultdict(float)
    for r in billing:
        val[r["outlet_code"]] += float(r["value"])
    billed_vals = sorted((val[r["outlet_code"]] for r in outlets if val[r["outlet_code"]] > 0), reverse=True)
    total = sum(billed_vals)
    n = len(billed_vals)
    # Lorenz-like cumulative curve (deciles)
    pcts = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    shares = []
    for p in pcts:
        k = int(round(n * p / 100))
        shares.append(sum(billed_vals[:k]) / total * 100)

    w, h = 680, 290
    lines = svg_header(
        w, h,
        "Revenue Concentration Among Billing Outlets (n=492)",
        "Top 10% generate 45.7% of Rs 200.0 Cr; top 20% generate 70.1% (excluding 328 never-billed outlets)",
    )
    left, right, top, bottom = 58, 36, 74, 46
    pw, ph = w - left - right, h - top - bottom
    for tick in [0, 25, 50, 75, 100]:
        y = top + ph - (tick / 100) * ph
        lines.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left+pw}" y2="{y:.1f}" stroke="#e5e7eb"/>')
        lines.append(f'<text x="{left-8}" y="{y+4:.1f}" text-anchor="end" font-size="11" fill="#6b7280">{tick}%</text>')
        x = left + (tick / 100) * pw
        lines.append(f'<text x="{x:.1f}" y="{top+ph+18}" text-anchor="middle" font-size="11" fill="#6b7280">{tick}%</text>')

    # Equality diagonal
    lines.append(f'<line x1="{left}" y1="{top+ph}" x2="{left+pw}" y2="{top}" stroke="#9ca3af" stroke-dasharray="5,5" stroke-width="1.5"/>')
    pts = [(left + (p / 100) * pw, top + ph - (s / 100) * ph) for p, s in zip(pcts, shares)]
    area = f"{left},{top+ph} " + " ".join(f"{x:.1f},{y:.1f}" for x, y in pts) + f" {left+pw},{top+ph}"
    lines.append(f'<polygon points="{area}" fill="#2563eb" opacity="0.12"/>')
    poly = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    lines.append(f'<polyline fill="none" stroke="#1d4ed8" stroke-width="3" points="{poly}"/>')

    for p in (10, 20, 50):
        idx = pcts.index(p)
        x, y = pts[idx]
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5" fill="#dc2626" stroke="#fff" stroke-width="1.5"/>')
        lines.append(f'<text x="{x+8:.1f}" y="{y+4:.1f}" font-size="11" font-weight="700" fill="#991b1b">Top {p}%: {shares[idx]:.1f}%</text>')

    lines.append(f'<text x="{left+pw/2}" y="{h-10}" text-anchor="middle" font-size="11" fill="#374151">Cumulative % of billing outlets (ranked high to low)</text>')
    lines.append("</svg>")
    (OUT / "value_concentration.svg").write_text("\n".join(lines), encoding="utf-8")


def chart_bdm_quality(visits: list[dict[str, str]], bdms: list[dict[str, str]]) -> None:
    by_bdm = defaultdict(list)
    for r in visits:
        by_bdm[r["bdm_code"]].append(r)
    names = {r["bdm_code"]: f"{r['bdm_code']} {r['bdm_name'].split()[0]}" for r in bdms}

    rows = []
    for bc in sorted(names):
        vr = by_bdm[bc]
        non_blank_ci = [r for r in vr if r["check_in_missing"] == "0"]
        r00 = sum(int(r["check_in_is_round_00"]) for r in non_blank_ci) / len(non_blank_ci) * 100
        off_b = sum(int(r["is_off_territory_burst"]) for r in vr)
        rows.append((names[bc], r00, off_b))
    rows.sort(key=lambda x: -x[1])

    w, h = 720, 340
    lines = svg_header(
        w, h,
        "Exact :00 Check-In Share by BDM (Expected Random: 1.7%)",
        "Red dashed line = 1.7% uniform minute expectation; right column = off-territory 13-visit burst rows",
    )
    left, right, top, bottom = 128, 120, 74, 34
    pw, ph = w - left - right, h - top - bottom
    max_pct = 16.0
    row_h = ph / len(rows)

    exp_x = left + (1.67 / max_pct) * pw
    lines.append(f'<line x1="{exp_x:.1f}" y1="{top}" x2="{exp_x:.1f}" y2="{top+ph}" stroke="#dc2626" stroke-dasharray="4,4" stroke-width="1.5"/>')
    lines.append(f'<text x="{exp_x:.1f}" y="{top-6}" text-anchor="middle" font-size="10" fill="#dc2626">1.7%</text>')

    for i, (label, pct, off_b) in enumerate(rows):
        cy = top + row_h * i + row_h / 2
        bh = row_h * 0.62
        bw = (pct / max_pct) * pw
        color = "#dc2626" if pct >= 10 else ("#d97706" if pct >= 6 else "#2563eb")
        lines.append(f'<text x="{left-8}" y="{cy+4:.1f}" text-anchor="end" font-size="11" fill="#1f2937">{label}</text>')
        lines.append(f'<rect x="{left}" y="{cy-bh/2:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="3" fill="{color}" opacity="0.88"/>')
        lines.append(f'<text x="{left+bw+6:.1f}" y="{cy+4:.1f}" font-size="10" font-weight="600" fill="#111827">{pct:.1f}%</text>')
        off_txt = f"{off_b} burst visits" if off_b else "0 burst"
        lines.append(f'<text x="{w-14}" y="{cy+4:.1f}" text-anchor="end" font-size="10" fill="#4b5563">{off_txt}</text>')

    lines.append("</svg>")
    (OUT / "bdm_round_hour.svg").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    summary = json.loads((CLEAN / "cleaning_summary.json").read_text(encoding="utf-8"))
    bdms = read_csv("bdms_clean.csv")
    outlets = read_csv("outlets_clean.csv")
    billing = read_csv("billing_clean.csv")
    visits = read_csv("visits_clean.csv")
    chart_monthly_billing(summary)
    chart_value_concentration(billing, outlets)
    chart_bdm_quality(visits, bdms)
    print("Generated 3 SVG charts in docs/charts/")


if __name__ == "__main__":
    main()

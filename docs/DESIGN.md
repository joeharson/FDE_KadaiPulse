# KadaiPulse — Design System (`v1.4`)

**Product:** Field beat tool for Tamil Nadu iPhone BDMs + read-only coaching views. **"The Counter Conversation"** is the visit flow.  
**Rule:** 60–30–10 warm paper palette, 1px hairlines, one level of cards only (dividers inside, no card-in-card), ONE primary action per screen, system fonts only, inline SVGs only, zero external assets, WCAG `>= 4.5:1` in both themes, `>= 48px` touch targets.

## 10-Line UI Audit of `v1.3`
1. **Sticky footer overlap:** Primary action bar covers the bottom of scrolled content on Brief and Saved screens (`360px` & `1024px`).
2. **Duplicate promise display:** On the Brief, the same promise appears in both `Follow-ups due` (left pane) and `Last promise` (right pane) at the same time.
3. **Ambiguous progress vs tally:** The `1/7` ring (`Top 7 cleared`) and the `Done` cell (`visits saved today`) show different numbers with no plain explanation.
4. **Loud Call button:** Solid green `Call` button competes visually with primary `Start Check-In`.
5. **Tight sparkline spacing:** KPI mini sparklines touch the muted subtitle text on Analytics `Overview`.
6. **Jargon labels:** `"Live connected (SSE)"`, `":00 spike"`, `"Blank dur"`, `"Closed >=20m"`, `"Read-only · No login"` read like internal developer terms.
7. **Raw duration format:** Saved screen prints `0s` / `140s` instead of `mm:ss`.
8. **Nested boxes & heavy borders:** `1.5–2px` borders and card-inside-card boxes add visual noise (`talk-track`, `factor-box`, `kpi-box`).
9. **Over-bolded hierarchy:** Too many labels share `font-weight: 700/800`; money and counts lack `tabular-nums`.
10. **Generic onboarding:** First screen drops directly into 12 BDM buttons without a calm Welcome summary of what the data shows.

## Colour Tokens (60–30–10 Warm Paper + Terracotta Accent)

| Token | Role | Light | Light CR | Dark | Dark CR |
|---|---|---|---:|---|---:|
| `--bg` | 60% warm paper canvas | `#f6f2eb` | — | `#141210` | — |
| `--surface` | 30% card surface | `#ffffff` | — | `#1e1b18` | — |
| `--surface-tint` | subtle row / segmented bg | `#efe9df` | — | `#28241f` | — |
| `--hairline` | 1px divider / border | `#dfd7cb` | — | `#3a342d` | — |
| `--ink` | Primary text | `#1f1b16` | **15.34:1** (bg) / **17.12:1** (card) | `#f5f0e8` | **16.47:1** (bg) / **15.11:1** (card) |
| `--muted` | Secondary labels | `#574f45` | **7.21:1** (bg) / **8.05:1** (card) | `#c7beb2` | **10.18:1** (bg) / **9.33:1** (card) |
| `--accent` | 10% single accent (terracotta) | `#9a3412` | **7.31:1** (on `#fff`) / **6.55:1** (bg) | `#e2885c` | **7.04:1** (`#141210` ink) |
| `--accent-text` | Accent text / links | `#9a3412` | **7.31:1** (card) | `#f0a07a` | **8.17:1** (card) / **8.91:1** (bg) |
| `--olive` / `--olive-bg` | Done / steady / verified | `#3f5222` / `#edf1e4` | **7.50:1** | `#c1d69c` / `#212718` | **9.77:1** |
| `--ochre` / `--ochre-bg` | Ambiguous / follow-up / demo | `#784c0b` / `#f8efe0` | **6.49:1** | `#e8c47a` / `#2c2214` | **9.37:1** |
| `--brick` / `--brick-bg` | Sharp drop / error / missing | `#842a21` / `#f7e6e4` | **7.45:1** | `#efaca4` / `#301b19` | **8.57:1** |
| `--topbar-bg` / `--topbar-ink` | Header bar | `#1f1b16` / `#f6f2eb` | **15.34:1** | `#0e0c0a` / `#f5f0e8` | **17.21:1** |

*All 26 token pairs verified via Python WCAG 2.1 formula: **0 failures**, min **6.49:1** (light) and **7.04:1** (dark).*

## Type, Spacing, Radius & Elevation

| Scale | Tokens |
|---|---|
| **Font** | `--font-sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;` (system fonts only, zero downloads) |
| **Type scale** | `--text-xs: 12px` · `--text-sm: 13px` · `--text-base: 15px` · `--text-md: 17px` · `--text-lg: 20px` · `--text-xl: 26px` · `--text-kpi: 30px` (`font-variant-numeric: tabular-nums`) |
| **Spacing** | `--space-1: 4px` · `--space-2: 8px` · `--space-3: 12px` · `--space-4: 16px` · `--space-5: 20px` · `--space-6: 24px` · `--space-8: 32px` |
| **Radius** | `--radius-sm: 8px` · `--radius-md: 12px` · `--radius-lg: 16px` · `--radius-pill: 999px` |
| **Elevation** | `--shadow-sheet: 0 -6px 24px rgba(31, 27, 22, 0.14);` (bottom sheet only — cards rely on 1px `--hairline`, no drop-shadow clutter) |
| **Motion** | Press scale `0.985`, count-up `320ms`, sheet slide `200ms` — **all disabled** under `@media (prefers-reduced-motion: reduce)` |

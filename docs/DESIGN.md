# KadaiPulse — Design System (`v1.4` Sand / Ink / Silver / Mist)

**Product:** Field beat tool for Tamil Nadu iPhone BDMs + open read-only coaching views. **"The Counter Conversation"** is the visit flow.  
**Single token file:** `app/static/tokens.css` (imported before `styles.css` on `/`, `/live`, `/analytics`).  
**60–30–10:** 60% mist (`#F5F5F5` light) / night (`#1F1D19` dark), 30% white/raised surfaces & ink (`#4D4A42`), 10% sand accent (`#D4B37D`) used **only** for primary buttons, active tab, and the single key figure per screen.

## Hard Contrast Rules (Verified via Python WCAG 2.1 Formula)

| Rule Check | Pair | Ratio | Status |
|---|---|---:|---|
| Never sand text on light surface | `#D4B37D` on `#F5F5F5` (mist) / `#FFFFFF` | **1.83:1** / **1.99:1** | FORBIDDEN |
| Never silver text on light surface | `#C0C0C0` on `#F5F5F5` (mist) / `#FFFFFF` | **1.67:1** / **1.82:1** | FORBIDDEN |
| Text on sand fills | `#2B2924` on `#D4B37D` | **7.29:1** | ALLOWED |
| Never ink text on sand fills | `#4D4A42` on `#D4B37D` | **4.44:1** | FORBIDDEN |
| Sand-coloured text on ink surfaces | `#E3C99A` on `#4D4A42` | **5.51:1** | ALLOWED |
| Never base sand on ink surfaces | `#D4B37D` on `#4D4A42` | **4.44:1** | FORBIDDEN |

*Relative luminance note: sand `#D4B37D` = `0.477`, silver `#C0C0C0` = `0.527` — never distinguish chart segments by sand vs silver hue alone; always use a 2px gap + visible legend/direct labels.*

## Token Contrast Table (Light & Dark)

| Token Pair | Light Hexes | Light CR | Dark Hexes | Dark CR |
|---|---|---:|---|---:|
| `--ink` on `--bg` | `#2B2924` / `#F5F5F5` | **13.33:1** | `#F5F5F5` / `#1F1D19` | **15.43:1** |
| `--ink` on `--surface` | `#2B2924` / `#FFFFFF` | **14.53:1** | `#F5F5F5` / `#2A2722` | **13.64:1** |
| `--ink` on `--surface-alt` | `#2B2924` / `#ECEAE5` | **12.08:1** | `#F5F5F5` / `#36322B` | **11.69:1** |
| `--muted` on `--surface` | `#4D4A42` / `#FFFFFF` | **8.85:1** | `#C0C0C0` / `#2A2722` | **8.18:1** |
| `--muted` on `--bg` | `#4D4A42` / `#F5F5F5` | **8.11:1** | `#C0C0C0` / `#1F1D19` | **9.25:1** |
| `--muted` on `--surface-alt` | `#4D4A42` / `#ECEAE5` | **7.36:1** | `#C0C0C0` / `#36322B` | **7.00:1** |
| `--topbar-ink` on `--topbar-bg` | `#F5F5F5` / `#4D4A42` | **8.11:1** | `#F5F5F5` / `#34312B` | **11.89:1** |
| `--topbar-sub` on `--topbar-bg` | `#E8E6E0` / `#4D4A42` | **7.09:1** | `#D5D1C8` / `#34312B` | **8.51:1** |
| `--primary-ink` on `--primary` | `#2B2924` / `#D4B37D` | **7.29:1** | `#2B2924` / `#D4B37D` | **7.29:1** |
| `--accent-ink` on `--surface` | `#7A5C26` / `#FFFFFF` | **6.20:1** | `#E3C99A` / `#2A2722` | **9.27:1** |
| `--accent-ink` on `--bg` | `#7A5C26` / `#F5F5F5` | **5.69:1** | `#E3C99A` / `#1F1D19` | **10.49:1** |
| `--olive` on `--olive-bg` | `#3D4C26` / `#ECEFE6` | **7.99:1** | `#C6D4AE` / `#252B1D` | **9.31:1** |
| `--ochre` on `--ochre-bg` | `#6E4F1B` / `#F5EFE2` | **6.55:1** | `#E6CFA2` / `#302718` | **9.66:1** |
| `--brick` on `--brick-bg` | `#7A2E26` / `#F4E7E5` | **7.75:1** | `#EBB3AC` / `#35201E` | **8.41:1** |

*Result: **Light 14/14 PASS** (min `5.69:1`) · **Dark 14/14 PASS** (min `7.00:1`). Status is ALWAYS shown with an icon and a word, never colour alone.*

## Type, Spacing, Radius & Breakpoints
- **Fonts:** system font stack only, `font-variant-numeric: tabular-nums` for money/counts.
- **Responsive breakpoints:** `<=599px` phone (1 col, bottom tabs, full-screen brief sheet) · `600–899px` tablet portrait (1 col, bottom tabs, brief right drawer) · `900–1279px` two-pane (beat `340–380px` + brief, header tabs) · `1280–1799px` two-pane (max `1440px`, header tabs) · `>=1800px` brief splits into main + side columns.
- **Touch targets:** `>=48px` on touch widths; visible focus outline; `prefers-reduced-motion` honoured everywhere.

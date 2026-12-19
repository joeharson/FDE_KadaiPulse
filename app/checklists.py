"""Type-specific checklists (exact 5 items per outlet type).

Grounded in data/clean/outlet_type_profile.csv (Phase 2):
- General Trade (444): 41.5% entry tier, 39.2% lapse, median 5 units/bill
- Mobile Specialist (222): median 4 units/bill, 46.6% lapse, 15.7% closed/unavail
- Premium Reseller (111): highest lapse (52.2%), 28.4% premium tier, Rs 91,560 avg
- Multi-Yard (43): lowest activation (44.2%), median 9 units/bill, 47.4% mid tier
"""
from __future__ import annotations

from typing import Any

MAX_CHECKLIST_ITEMS = 5


def get_checklist_for_type(outlet_type: str, outlet_code: str = "", credit_label: str = "") -> list[dict[str, Any]]:
    credit_hint = credit_label or "Credit terms not recorded — confirm with owner"
    code_label = outlet_code or "this code"

    if outlet_type == "Mobile Specialist":
        items = [
            {
                "id": "blocker",
                "label": "1. What is holding orders back?",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Price / margin gap",
                    "Finance / EMI tie-up",
                    "Walk-in demand slow",
                    "Model out of stock",
                    "Owner busy / partial chat",
                    "All good",
                ],
                "note_placeholder": "Optional short note",
            },
            {
                "id": "replenishment",
                "label": "2. Best reorder rhythm for this counter?",
                "kind": "chips",
                "required": False,
                "options": ["Weekly small order", "Fortnightly", "Monthly", "Pause for now"],
            },
            {
                "id": "help_committed",
                "label": "3. Help committed from our side",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Share EMI / scheme poster",
                    "Flag mid-tier allocation",
                    "Escalate complaint",
                    "Book owner callback",
                    "None needed",
                ],
                "note_placeholder": "Optional action detail",
            },
            {
                "id": "collected_amount_rs",
                "label": "4. Payment collected today (Rs)",
                "hint": f"{credit_hint}. No receivables ledger loaded.",
                "kind": "number",
                "required": False,
                "placeholder": "0",
            },
            {
                "id": "next_order_units",
                "label": "5. Next order units (typ. 4 units)",
                "kind": "order_units",
                "required": False,
                "quick_units": [1, 2, 4],
                "tiers": ["Entry (62-68k)", "Mid (79-94k)", "Premium (129k)", "No order today"],
                "suggested_tier": "Mid (79-94k)",
            },
        ]
    elif outlet_type == "Premium Reseller":
        items = [
            {
                "id": "blocker",
                "label": "1. Flagship / order blocker",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Flagship (129k) stock gap",
                    "Display / demo issue",
                    "Margin vs online / LFR",
                    "High-value demand dip",
                    "All good",
                ],
                "note_placeholder": "Optional short note",
            },
            {
                "id": "display_status",
                "label": "2. Display & demo counter status",
                "kind": "chips",
                "required": False,
                "options": [
                    "Display compliant",
                    "Needs demo / POS refresh",
                    "Stock hidden / boxed",
                    "Not checked",
                ],
            },
            {
                "id": "help_committed",
                "label": "3. Help committed from our side",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Request flagship allocation",
                    "Send demo / POS kit",
                    "Escalate margin query",
                    "Joint promo plan",
                    "None needed",
                ],
                "note_placeholder": "Optional action detail",
            },
            {
                "id": "collected_amount_rs",
                "label": "4. Payment collected today (Rs)",
                "hint": f"{credit_hint}. No receivables ledger loaded.",
                "kind": "number",
                "required": False,
                "placeholder": "0",
            },
            {
                "id": "next_order_units",
                "label": "5. Next order units (typ. 6 units)",
                "kind": "order_units",
                "required": False,
                "quick_units": [2, 5, 10],
                "tiers": ["Entry (62-68k)", "Mid (79-94k)", "Premium (129k)", "No order today"],
                "suggested_tier": "Premium (129k)",
            },
        ]
    elif outlet_type == "Multi-Yard":
        items = [
            {
                "id": "blocker",
                "label": "1. Account / branch blocker",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Consolidating under another code",
                    "Credit limit bottleneck",
                    "Mid-tier supply delay",
                    "Price negotiation pending",
                    "All good",
                ],
                "note_placeholder": "Optional short note",
            },
            {
                "id": "billing_code_check",
                "label": "2. Which code is ordering?",
                "kind": "chips",
                "required": False,
                "options": [
                    f"Confirmed {code_label} active",
                    "Orders split across branches",
                    "Ask Finance to review code",
                    "N/A",
                ],
            },
            {
                "id": "help_committed",
                "label": "3. Help committed from our side",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Review bulk slab / credit",
                    "Align central buyer call",
                    "Confirm branch split",
                    "None needed",
                ],
                "note_placeholder": "Optional action detail",
            },
            {
                "id": "collected_amount_rs",
                "label": "4. Payment collected today (Rs)",
                "hint": f"{credit_hint}. No receivables ledger loaded.",
                "kind": "number",
                "required": False,
                "placeholder": "0",
            },
            {
                "id": "next_order_units",
                "label": "5. Next order units (typ. 9 units)",
                "kind": "order_units",
                "required": False,
                "quick_units": [5, 10, 20],
                "tiers": ["Entry (62-68k)", "Mid (79-94k)", "Premium (129k)", "No order today"],
                "suggested_tier": "Mid (79-94k)",
            },
        ]
    else:
        # Default: General Trade
        items = [
            {
                "id": "blocker",
                "label": "1. Why did orders move or stall?",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Entry stock moving slow",
                    "Margin / competitor price",
                    "Cash flow tight",
                    "Waiting on scheme",
                    "All good",
                ],
                "note_placeholder": "Optional short note",
            },
            {
                "id": "entry_stock",
                "label": "2. Entry iPhones (62k-68k) on counter?",
                "kind": "chips",
                "required": False,
                "options": ["Stocked", "Low (1-2 units)", "Out of stock", "Not checked"],
            },
            {
                "id": "help_committed",
                "label": "3. Help committed from our side",
                "kind": "chips_note",
                "required": True,
                "options": [
                    "Send scheme sheet",
                    "Check price match",
                    "Follow up on credit",
                    "Faster delivery",
                    "None needed",
                ],
                "note_placeholder": "Optional action detail",
            },
            {
                "id": "collected_amount_rs",
                "label": "4. Payment collected today (Rs)",
                "hint": f"{credit_hint}. No receivables ledger loaded.",
                "kind": "number",
                "required": False,
                "placeholder": "0",
            },
            {
                "id": "next_order_units",
                "label": "5. Next order units (typ. 5 units)",
                "kind": "order_units",
                "required": False,
                "quick_units": [1, 3, 5],
                "tiers": ["Entry (62-68k)", "Mid (79-94k)", "Premium (129k)", "No order today"],
                "suggested_tier": "Entry (62-68k)",
            },
        ]

    assert len(items) == MAX_CHECKLIST_ITEMS
    return items

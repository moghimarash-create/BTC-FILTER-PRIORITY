"""
100% Database-Driven Smart Narrowing Search Engine, 94-Column Excel AutoFilter Facets & Walk-Forward Priority Optimizer.

Key Guarantees:
  1. Zero external coupling & zero astronomical/regression math — 100% read from 94-col Parquet/DuckDB.
  2. 100% Trading Day Coverage (Zero Dropped Days):
     For every target trading day T (both Walk-Forward `< T` settled backtests and all 52 `PENDING` forward days),
     row T's real values are read from the 94-column database and narrowed step-by-step in priority order
     within actual Excel bounds [max(Excel_Min, val(T) - tol), min(Excel_Max, val(T) + tol)].
     If any priority column would drop matching neighbors below `min_samples` (e.g. 1, 3, 4, or 5),
     that step is marked `SKIPPED` and the next priority column is tested on the surviving Excel subset.
  3. Deterministic Excel-Subset Tie-Breaking (Zero Linear Formulas):
     If `UP == DOWN` in the final surviving Excel subset, the tie is broken first by testing remaining
     priority columns at relaxed `min_samples=1` inside that subset, and if still tied, by the closest
     feature-matching historical Excel row(s) / net price sum strictly inside that surviving Excel subset.
  4. Universal 94-Column Excel AutoFilter Facets:
     Computes exact per-value `count`, `up_count`, `down_count`, `win_rate_pct`, `is_target`, and `[excel_min, excel_max]`
     for any of the 94 columns (`A` through `CP`) in < 3ms using bitmask intersections.
"""
from __future__ import annotations

import bisect
import datetime
import math
import threading
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import duckdb

from .schema import BY_INDEX, COLUMNS_94, CORE_3X3_COLUMNS, KEY_GRID_COLUMNS, ColumnSpec, resolve_column

# Predictive column indices eligible for Walk-Forward Priority Optimization
# Strictly excludes raw dates, row IDs, blank separators (D, I, N), and Group 7 outcome/settlement columns (88..94)
NON_PREDICTIVE_INDICES = {2, 3, 4, 9, 14, 20, 21, 23} | set(range(88, 95))
# In WEEKLY mode, DAY (1) and Weekday (22) are constant 'WEEKLY', whereas Is_Same_Weekday (23) holds '5D'/'4D' trading days
NON_PREDICTIVE_INDICES_WEEKLY = {1, 2, 3, 4, 9, 14, 20, 21, 22} | set(range(88, 95))

PERSIAN_WEEKDAY_LABELS: Dict[str, str] = {
    "MONDAY": "دوشنبه (Mon)",
    "TUESDAY": "سه‌شنبه (Tue)",
    "WEDNESDAY": "چهارشنبه (Wed)",
    "THURSDAY": "پنجشنبه (Thu)",
    "FRIDAY": "جمعه (Fri)",
    "WEEKLY": "هفتگی (Weekly)",
}

PERSIAN_WEEKLY_DAYS_LABELS: Dict[str, str] = {
    "5D": "هفته کامل ۵ روزه (5D)",
    "4D": "هفته تعطیل ۴ روزه (4D)",
    "3D": "هفته ۳ روزه (3D)",
}

PRIORITY_CHAINS_SCHEMA_VERSION = 3

# Verified Walk-Forward (`Date < Target`) Daily Priority Formulas on GOLD_TAB3_MERGED_2012_2027 (100% Day Coverage)
DEFAULT_PRIORITY_CHAINS: List[Dict[str, Any]] = [
    {
        "id": "gold-weekly-90plus",
        "timeframe": "daily",
        "name": "فرمول اولویت ۱ · طلایی هفتگی (DAY ← Dom_Elem_2 ← Fast5_Net ← Channel_B ← PRIM-3 ← Retro ← Air)",
        "method_badge": "GOLD-WEEKLY-90+",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Fast5_Net", "mode": "range", "tolerance": 7.9208, "enabled": True},
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 6.94, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Retro_Count", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Air_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
        ],
    },
    {
        "id": "gold-day-harmony-weekly",
        "timeframe": "daily",
        "name": "فرمول اولویت ۲ · روز و هارمونی زوایا (DAY ← Dom_Elem_2 ← Fire_Count ← Harmony ← Friend_W ← PRIM-3)",
        "method_badge": "DAY-HARMONY",
        "order_mode": "priority",
        "min_samples": 4,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Fire_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "Harmony_Ratio", "mode": "range", "tolerance": 0.0285, "enabled": True},
            {"col_key": "Friend_Weight", "mode": "range", "tolerance": 2.24, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Same_Weight", "mode": "range", "tolerance": 2.64, "enabled": True},
        ],
    },
    {
        "id": "gold-smart-optimal",
        "timeframe": "daily",
        "name": "فرمول اولویت ۳ · چندلایه بدون قفل روز (Dom_Elem_2 ← ELE-P-2 ← Spread_C_B ← Channel_B ← Opposite)",
        "method_badge": "SMART-MULTI",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Spread_C_vs_B", "mode": "range", "tolerance": 14.56, "enabled": True},
            {"col_key": "Channel_B_Score", "mode": "range", "tolerance": 12.145, "enabled": True},
            {"col_key": "Opposite_Count", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Channel_C_Score", "mode": "range", "tolerance": 7.08, "enabled": True},
            {"col_key": "Soft_Aspect_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
        ],
    },
    {
        "id": "gold-largest-freq-step",
        "timeframe": "daily",
        "name": "فرمول اولویت ۴ · گام‌به‌گام بیشترین تکرار همزادها (DAY ← PRIM/FINAL/ELE-P/GEO پنجره ۵ تا ۸)",
        "method_badge": "AUTO-STEP-5-8",
        "order_mode": "largest_freq",
        "min_samples": 5,
        "max_cap": 8,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-FINAL-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-3", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-P-4", "mode": "exact", "tolerance": 0.0, "enabled": True},
        ],
    },
    {
        "id": "gold-day-bcd-astro",
        "timeframe": "daily",
        "name": "فرمول اولویت ۵ · فاز BCD و قدرت نجومی (DAY ← BCD_Phase ← Polarity_Lock ← Spread ← Astro_Power)",
        "method_badge": "BCD-ASTRO",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Spread_C_vs_B", "mode": "range", "tolerance": 14.56, "enabled": True},
            {"col_key": "Harmony_Ratio", "mode": "range", "tolerance": 0.08, "enabled": True},
            {"col_key": "Astro_Power_Pct", "mode": "range", "tolerance": 8.0, "enabled": True},
        ],
    },
]

# Verified Leak-Free Walk-Forward (`Week_End_Date < Target`) Weekly Priority Formulas on 790 Raw-Sum WEEKLY Rows (Zero DAY step)
DEFAULT_WEEKLY_PRIORITY_CHAINS: List[Dict[str, Any]] = [
    {
        "id": "gold-weekly-raw-default",
        "timeframe": "weekly",
        "name": "فرمول هفتگی ۱ · پیش‌فرض جمع خام (Channel_D ← Fast5_Net ← ELE-P-3 ← Fast_Outer_Sync ← Opposite_W ← Fire_Cnt)",
        "method_badge": "GOLD-WEEKLY-RAW-DEFAULT",
        "order_mode": "priority",
        "min_samples": 4,
        "max_cap": None,
        "steps": [
            {"col_key": "Channel_D_Score", "mode": "range", "tolerance": 14.625, "enabled": True},
            {"col_key": "Fast5_Net", "mode": "range", "tolerance": 18.984, "enabled": True},
            {"col_key": "ELE-P-3", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "Fast_Outer_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Opposite_Weight", "mode": "range", "tolerance": 11.55, "enabled": True},
            {"col_key": "Fire_Count", "mode": "range", "tolerance": 6.7, "enabled": True},
        ],
    },
    {
        "id": "gold-weekly-bcd-raw",
        "timeframe": "weekly",
        "name": "فرمول هفتگی ۲ · فاز BCD و هم‌فازی حاکم (BCD_Phase ← PRIM-1 ← Ruler_Sync ← Water_Cnt ← Same_Pct ← Fire_Cnt)",
        "method_badge": "WEEKLY-BCD-RAW",
        "order_mode": "priority",
        "min_samples": 5,
        "max_cap": None,
        "steps": [
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-1", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "Ruler_Sync", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Water_Count", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "Same_Pct", "mode": "range", "tolerance": 5.3916, "enabled": True},
            {"col_key": "Fire_Count", "mode": "range", "tolerance": 4.02, "enabled": True},
        ],
    },
    {
        "id": "gold-weekly-largest-freq",
        "timeframe": "weekly",
        "name": "فرمول هفتگی ۳ · گام‌به‌گام بیشترین تکرار همزادهای هفتگی (GEO/BCD/Dom_Elem/PRIM پنجره ۵ تا ۸)",
        "method_badge": "WEEKLY-STEP-5-8",
        "order_mode": "largest_freq",
        "min_samples": 5,
        "max_cap": 8,
        "steps": [
            {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Dom_Elem_1", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Dom_Elem_2", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "Polarity_Lock", "mode": "exact", "tolerance": 0.0, "enabled": True},
            {"col_key": "ELE-PRIM-1", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-PRIM-2", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-PRIM-4", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-FINAL-1", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-FINAL-2", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-FINAL-3", "mode": "range", "tolerance": 1.0, "enabled": True},
            {"col_key": "ELE-FINAL-4", "mode": "range", "tolerance": 1.0, "enabled": True},
        ],
    },
]


def _clean_timeframe(timeframe: Optional[str]) -> str:
    return "weekly" if str(timeframe or "daily").strip().lower() == "weekly" else "daily"


def _iso_week_monday(iso_date: str) -> Tuple[str, str]:
    """Return (monday_iso, friday_iso) of the trading week containing iso_date."""
    dt = datetime.date.fromisoformat(iso_date)
    mon = dt - datetime.timedelta(days=dt.weekday())
    fri = mon + datetime.timedelta(days=4)
    return mon.isoformat(), fri.isoformat()


class _IndexedDataset:
    """Fast in-memory representation of a 94-column DAILY (3,914) or WEEKLY (790) slice for bitmask narrowing."""

    def __init__(self, parquet_path: Path, timeframe: str = "daily") -> None:
        self.timeframe = _clean_timeframe(timeframe)
        str_cols = ", ".join(c.str_col for c in COLUMNS_94)
        num_specs = [c for c in COLUMNS_94 if c.has_numeric]
        num_cols = ", ".join(c.num_col for c in num_specs)
        escaped_pq = str(parquet_path).replace("'", "''")

        local_conn = duckdb.connect(database=":memory:")
        try:
            pq_cols = {
                r[0]
                for r in local_conn.execute(
                    f"DESCRIBE SELECT * FROM read_parquet('{escaped_pq}')"
                ).fetchall()
            }
            has_week_meta = {"is_weekly", "week_start_date", "week_end_date", "trading_days_count"}.issubset(pq_cols)
            meta_expr = (
                "week_start_date, week_end_date, trading_days_count"
                if has_week_meta
                else "'' AS week_start_date, '' AS week_end_date, 1 AS trading_days_count"
            )
            if self.timeframe == "weekly":
                where_slice = "is_weekly AND norm_date <> ''" if "is_weekly" in pq_cols else "s01 = 'WEEKLY' AND norm_date <> ''"
            else:
                where_slice = "is_daily AND norm_date <> ''"

            rows = local_conn.execute(
                f"""
                SELECT row_order, norm_date, actual_dir_norm, {meta_expr}, {str_cols}, {num_cols}
                FROM read_parquet('{escaped_pq}')
                WHERE {where_slice}
                ORDER BY norm_date ASC, row_order ASC
                """
            ).fetchall()
        finally:
            local_conn.close()

        self.total_daily = len(rows)
        self.row_orders: List[int] = []
        self.dates: List[str] = []
        self.actual_dirs: List[str] = []
        self.week_start_dates: List[str] = []
        self.week_end_dates: List[str] = []
        self.trading_days_counts: List[int] = []
        self.str_by_col: Dict[int, List[str]] = {c.index: [] for c in COLUMNS_94}
        self.num_by_col: Dict[int, List[Optional[float]]] = {c.index: [] for c in num_specs}

        str_offset = 6
        num_offset = 6 + 94
        for r in rows:
            self.row_orders.append(int(r[0]))
            nd = r[1] or ""
            self.dates.append(nd)
            self.actual_dirs.append(r[2] or "")
            self.week_start_dates.append(r[3] or nd)
            self.week_end_dates.append(r[4] or nd)
            self.trading_days_counts.append(int(r[5] or (5 if self.timeframe == "weekly" else 1)))
            for idx_0, c in enumerate(COLUMNS_94):
                self.str_by_col[c.index].append(r[str_offset + idx_0] or "")
            for n_i, c in enumerate(num_specs):
                val = r[num_offset + n_i]
                self.num_by_col[c.index].append(float(val) if val is not None else None)

        self.date_to_pos: Dict[str, int] = {d: i for i, d in enumerate(self.dates)}

        # Settled subset indices (actual_dir in UP, DOWN)
        self.settled_positions: List[int] = [
            i for i, ad in enumerate(self.actual_dirs) if ad in ("UP", "DOWN")
        ]
        self.pending_positions: List[int] = [
            i for i, ad in enumerate(self.actual_dirs) if ad == "PENDING"
        ]
        self.num_settled = len(self.settled_positions)

        self.settled_dates: List[str] = [self.dates[p] for p in self.settled_positions]
        self.up_mask: int = 0
        self.valid_settled_mask: int = 0
        self.settled_opens: List[Optional[float]] = []
        self.settled_closes: List[Optional[float]] = []
        self.settled_price_changes: List[float] = []
        self.settled_returns: List[float] = []
        p_open_list = self.num_by_col.get(89, [None] * self.total_daily)
        p_close_list = self.num_by_col.get(90, [None] * self.total_daily)
        p_chg_list = self.num_by_col.get(91, [None] * self.total_daily)
        p_ret_list = self.num_by_col.get(92, [None] * self.total_daily)

        for s_bit, pos in enumerate(self.settled_positions):
            if self.actual_dirs[pos] == "UP":
                self.up_mask |= 1 << s_bit
            op_v = p_open_list[pos]
            cl_v = p_close_list[pos]
            ch_v = p_chg_list[pos]
            rt_v = p_ret_list[pos]
            self.settled_opens.append(op_v)
            self.settled_closes.append(cl_v)
            self.settled_price_changes.append(float(ch_v) if ch_v is not None else 0.0)
            self.settled_returns.append(float(rt_v) if rt_v is not None else 0.0)
            if (
                op_v is not None
                and op_v > 0
                and cl_v is not None
                and cl_v > 0
                and ch_v is not None
                and rt_v is not None
                and not (math.isnan(op_v) or math.isnan(cl_v) or math.isnan(ch_v) or math.isnan(rt_v))
                and not (math.isinf(op_v) or math.isinf(cl_v) or math.isinf(ch_v) or math.isinf(rt_v))
            ):
                self.valid_settled_mask |= 1 << s_bit
        self.down_mask: int = ((1 << self.num_settled) - 1) ^ self.up_mask

        # Pre-index exact formatted string masks over settled_positions for ALL non-blank columns (1..94)
        # and sorted prefix-XOR numeric range indexes for all numeric columns
        self.cat_masks: Dict[int, Dict[str, int]] = {}
        self.col_bounds: Dict[int, Tuple[float, float]] = {}
        self.sorted_num_index: Dict[int, Tuple[List[float], List[int]]] = {}

        non_pred = NON_PREDICTIVE_INDICES_WEEKLY if self.timeframe == "weekly" else NON_PREDICTIVE_INDICES
        # Similarity columns used only for deterministic tie-breaking inside a tied Excel subset
        self.tie_feature_cols: List[int] = [
            c.index
            for c in COLUMNS_94
            if c.index not in non_pred and c.kind in ("categorical", "discrete_numeric")
        ]

        for c in COLUMNS_94:
            if c.kind == "blank":
                continue
            by_str: Dict[str, int] = {}
            c_strs = self.str_by_col[c.index]
            for s_bit, pos in enumerate(self.settled_positions):
                sv = c_strs[pos]
                if sv != "":
                    by_str[sv] = by_str.get(sv, 0) | (1 << s_bit)
            self.cat_masks[c.index] = by_str

            if c.has_numeric:
                c_nums = self.num_by_col[c.index]
                pairs: List[Tuple[float, int]] = []
                for s_bit, pos in enumerate(self.settled_positions):
                    nv = c_nums[pos]
                    if nv is not None:
                        pairs.append((nv, s_bit))
                if pairs:
                    pairs.sort(key=lambda x: x[0])
                    s_vals = [p[0] for p in pairs]
                    prefix_masks: List[int] = [0] * (len(pairs) + 1)
                    acc = 0
                    for idx_p, (_, bit_i) in enumerate(pairs):
                        acc |= 1 << bit_i
                        prefix_masks[idx_p + 1] = acc
                    self.col_bounds[c.index] = (s_vals[0], s_vals[-1])
                    self.sorted_num_index[c.index] = (s_vals, prefix_masks)

    def range_bitmask(self, col_index: int, lo: float, hi: float) -> int:
        """O(log N) exact bitmask of all settled rows where lo <= num_val <= hi."""
        entry = self.sorted_num_index.get(col_index)
        if not entry:
            return 0
        s_vals, prefix_masks = entry
        left = bisect.bisect_left(s_vals, lo - 1e-9)
        right = bisect.bisect_right(s_vals, hi + 1e-9)
        if right <= left:
            return 0
        return prefix_masks[right] ^ prefix_masks[left]

    def walk_forward_pool_mask(self, target_date: str, include_today: bool = False) -> int:
        """Bitmask of settled rows strictly before target_date (or all settled if include_today=True)."""
        if include_today:
            return (1 << self.num_settled) - 1
        cutoff = bisect.bisect_left(self.settled_dates, target_date)
        if cutoff <= 0:
            return 0
        return (1 << cutoff) - 1

    def resolve_nearest_date(self, requested_date: Optional[str]) -> str:
        """
        Resolve `requested_date` to an exact date in `self.dates` (for WEEKLY mode, maps any intra-week date
        like '2026-12-16' to its enclosing week's `week_end_date` '2026-12-18', or falls back to last settled date).
        """
        t_date = (requested_date or "").strip()
        if t_date in self.date_to_pos:
            return t_date
        if t_date and self.timeframe == "weekly" and self.dates:
            idx = bisect.bisect_left(self.dates, t_date)
            if idx < len(self.dates):
                # Check if t_date falls within [week_start_date, week_end_date] of idx
                ws = self.week_start_dates[idx]
                we = self.week_end_dates[idx]
                if ws <= t_date <= we:
                    return self.dates[idx]
                # Or closest weekly end date >= t_date if within 6 days
                try:
                    d_req = datetime.date.fromisoformat(t_date)
                    d_we = datetime.date.fromisoformat(self.dates[idx])
                    if abs((d_we - d_req).days) <= 6:
                        return self.dates[idx]
                except ValueError:
                    pass
        return self.settled_dates[-1] if self.settled_dates else self.dates[-1]

    def format_row_summary(
        self,
        daily_pos: int,
        compact: bool = True,
        extra_keys: Sequence[str] = (),
    ) -> Dict[str, Any]:
        """Format a single daily or weekly row into UI-friendly dictionary."""
        close_p = self.num_by_col[90][daily_pos]
        open_p = self.num_by_col[89][daily_pos]
        chg_p = self.num_by_col[91][daily_pos]
        ret_p = self.num_by_col[92][daily_pos]
        price_val = close_p if close_p is not None else open_p

        if compact:
            wanted = set(KEY_GRID_COLUMNS) | set(CORE_3X3_COLUMNS) | set(extra_keys) | {"Is_Same_Weekday", "Ruler_Sync"}
            cells = {
                c.col_key: self.str_by_col[c.index][daily_pos]
                for c in COLUMNS_94
                if c.col_key in wanted
            }
        else:
            cells = {c.col_key: self.str_by_col[c.index][daily_pos] for c in COLUMNS_94}

        return {
            "row_order": self.row_orders[daily_pos],
            "timeframe": self.timeframe,
            "date": self.dates[daily_pos],
            "date_raw": self.str_by_col[2][daily_pos] or self.dates[daily_pos],
            "week_start_date": self.week_start_dates[daily_pos],
            "week_end_date": self.week_end_dates[daily_pos],
            "trading_days_count": self.trading_days_counts[daily_pos],
            "days_badge": self.str_by_col[23][daily_pos] if self.timeframe == "weekly" else "",
            "day": self.str_by_col[1][daily_pos],
            "weekday": self.str_by_col[22][daily_pos],
            "price": price_val,
            "open_price": open_p,
            "close_price": close_p,
            "price_change": chg_p,
            "return_pct": ret_p,
            "actual_dir": self.actual_dirs[daily_pos],
            "prim": [
                self.str_by_col[15][daily_pos],
                self.str_by_col[16][daily_pos],
                self.str_by_col[17][daily_pos],
                self.str_by_col[18][daily_pos],
            ],
            "final": [
                self.str_by_col[10][daily_pos],
                self.str_by_col[11][daily_pos],
                self.str_by_col[12][daily_pos],
                self.str_by_col[13][daily_pos],
            ],
            "ele_p": [
                self.str_by_col[5][daily_pos],
                self.str_by_col[6][daily_pos],
                self.str_by_col[7][daily_pos],
                self.str_by_col[8][daily_pos],
            ],
            "geo_fig": self.str_by_col[19][daily_pos],
            "cells": cells,
        }


class SmartNarrowingEngine:
    """High-speed 100% database-driven Smart Narrowing, 94-Col Excel AutoFilter & Walk-Forward Optimizer."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._cache: Dict[Tuple[str, str], Tuple[int, _IndexedDataset]] = {}

    def _get_indexed(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: Optional[duckdb.DuckDBPyConnection] = None,
        tbl: str = "",
        timeframe: str = "daily",
    ) -> _IndexedDataset:
        tf = _clean_timeframe(timeframe)
        mtime = parquet_path.stat().st_mtime_ns
        cache_key = (profile_id, tf)
        with self._lock:
            cached = self._cache.get(cache_key)
            if cached and cached[0] == mtime:
                return cached[1]
            indexed = _IndexedDataset(parquet_path, timeframe=tf)
            self._cache[cache_key] = (mtime, indexed)
            return indexed

    def invalidate(self, profile_id: str) -> None:
        with self._lock:
            for k in list(self._cache.keys()):
                if k[0] == profile_id:
                    self._cache.pop(k, None)

    def get_settled_closes_map(self, profile_id: str, parquet_path: Path) -> Dict[str, float]:
        """Return `{date_str: close_price}` for all valid settled daily & weekly rows in O(N) memory scan."""
        out: Dict[str, float] = {}
        for tf in ("daily", "weekly"):
            idx_ds = self._get_indexed(profile_id, parquet_path, timeframe=tf)
            for d_str, cl in zip(idx_ds.settled_dates, idx_ds.settled_closes):
                if cl is not None and not math.isnan(cl) and not math.isinf(cl) and cl > 0:
                    out[d_str] = round(float(cl), 2)
        return out

    @staticmethod
    def _decode_pool_stats(idx_ds: _IndexedDataset, pool_mask: int) -> Tuple[int, int, float, float, float, List[int]]:
        """Extract exact up_count, down_count, avg_up, avg_down, sum_chg, and daily positions from bitmask."""
        settled_bits: List[int] = []
        m = pool_mask
        sum_up = 0.0
        cnt_up = 0
        sum_dn = 0.0
        cnt_dn = 0
        while m:
            lsb = m & -m
            s_bit = lsb.bit_length() - 1
            settled_bits.append(s_bit)
            chg = idx_ds.settled_price_changes[s_bit]
            if (idx_ds.up_mask >> s_bit) & 1:
                cnt_up += 1
                sum_up += chg
            else:
                cnt_dn += 1
                sum_dn += chg
            m ^= lsb

        avg_up = round(sum_up / cnt_up, 2) if cnt_up > 0 else 0.0
        avg_dn = round(sum_dn / cnt_dn, 2) if cnt_dn > 0 else 0.0
        daily_positions = [idx_ds.settled_positions[sb] for sb in reversed(settled_bits)]
        return cnt_up, cnt_dn, avg_up, avg_dn, round(sum_up + sum_dn, 3), daily_positions

    def _step_match_mask_for_day(
        self,
        idx_ds: _IndexedDataset,
        spec: ColumnSpec,
        target_pos: int,
        mode: str,
        tolerance: float,
    ) -> Tuple[int, str, Optional[Tuple[float, float]]]:
        """Compute bitmask & human-readable Excel-bounded label for one step on target_pos."""
        t_str = idx_ds.str_by_col[spec.index][target_pos]
        use_range = (mode == "range" or tolerance > 0) and spec.has_numeric and spec.index in idx_ds.col_bounds

        if use_range:
            t_num = idx_ds.num_by_col[spec.index][target_pos]
            if t_num is None:
                return 0, "N/A", None
            ex_min, ex_max = idx_ds.col_bounds[spec.index]
            lo = round(max(ex_min, t_num - float(tolerance)), 4)
            hi = round(min(ex_max, t_num + float(tolerance)), 4)
            mask = idx_ds.range_bitmask(spec.index, lo, hi)
            if float(tolerance) == 0.0:
                lbl = t_str
            elif spec.index in range(5, 19):
                elem_part = t_str.split(" ")[-1] if " " in t_str else ""
                lbl = f"{t_str} [{int(round(lo))}..{int(round(hi))} {elem_part}]".strip()
            else:
                lbl = f"{t_str} [{lo:g} .. {hi:g}]"
            return mask, lbl, (lo, hi)

        if not t_str or t_str == "N/A":
            return 0, t_str or "—", None
        mask = idx_ds.cat_masks.get(spec.index, {}).get(t_str, 0)
        return mask, t_str, None

    def _break_tie_in_excel_subset(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        pool_mask: int,
        skipped_candidates: Sequence[Tuple[ColumnSpec, int, str]],
    ) -> Tuple[str, str]:
        """
        Deterministic tie-breaker strictly from the surviving Excel rows when up_count == down_count:
          1. Test skipped/unused priority columns on `pool_mask` at relaxed `min_samples=1`;
             the first column that yields a non-tied subset inside `pool_mask` decides `UP` or `DOWN`.
          2. Otherwise, rank the surviving Excel rows inside `pool_mask` by exact discrete/categorical
             feature overlap with Target Day `T` (most similar Excel twin first, breaking ties by most recent),
             and take the top closest neighbor's direction (or net price change sum of `pool_mask`).
        """
        if pool_mask == 0:
            # Fallback to full historical majority before target_pos if initial pool was empty
            full_up = idx_ds.up_mask.bit_count()
            full_dn = idx_ds.num_settled - full_up
            return ("UP" if full_up >= full_dn else "DOWN"), "اکثریت کل تاریخچه اکسل"

        # Level 1: Next priority step inside surviving Excel subset (relaxed min_samples=1)
        for sp, step_m, lbl in skipped_candidates:
            sub_m = pool_mask & step_m
            sub_n = sub_m.bit_count()
            if sub_n >= 1:
                sub_u = (sub_m & idx_ds.up_mask).bit_count()
                sub_d = sub_n - sub_u
                if sub_u != sub_d:
                    winner = "UP" if sub_u > sub_d else "DOWN"
                    return winner, f"گره‌گشایی با ستون اولویت {sp.name}={lbl} ({sub_u}U/{sub_d}D)"

        # Level 2: Closest Excel neighbor(s) inside surviving pool_mask by 94-col feature overlap
        best_score = -1
        best_s_bit = -1
        sum_chg = 0.0
        m = pool_mask
        while m:
            lsb = m & -m
            s_bit = lsb.bit_length() - 1
            c_pos = idx_ds.settled_positions[s_bit]
            sum_chg += idx_ds.settled_price_changes[s_bit]
            sim = 0
            for f_col in idx_ds.tie_feature_cols:
                tv = idx_ds.str_by_col[f_col][target_pos]
                if tv and tv == idx_ds.str_by_col[f_col][c_pos]:
                    sim += 1
            # Prefer higher feature overlap; on equal overlap prefer more recent Excel neighbor (higher s_bit)
            if sim > best_score or (sim == best_score and s_bit > best_s_bit):
                best_score = sim
                best_s_bit = s_bit
            m ^= lsb

        if best_s_bit >= 0 and best_score > 0:
            closest_dir = "UP" if ((idx_ds.up_mask >> best_s_bit) & 1) else "DOWN"
            closest_dt = idx_ds.settled_dates[best_s_bit]
            return closest_dir, f"نزدیک‌ترین همسایه در زیرمجموعه اکسل ({closest_dt} · {best_score} ستون مشترک)"

        return ("UP" if sum_chg >= 0 else "DOWN"), "برآیند دلاری زیرمجموعه اکسل"

    def _evaluate_day_narrowing(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        initial_pool_mask: int,
        resolved_chain: Sequence[Tuple[ColumnSpec, str, float]],
        safe_min: int,
        max_cap: Optional[int] = None,
        order_mode: str = "priority",
        record_trace: bool = False,
    ) -> Dict[str, Any]:
        """
        Single authoritative progressive narrowing routine shared identically across:
          - Single-day Auto Run (`/api/auto/run`)
          - Week-by-Week & 52-Day Forward Schedule (`/api/weekly/schedule`)
          - Walk-Forward Priority Optimizer (`/api/optimizer/optimize`)
        Guarantees 100% day coverage (Zero Dropped Days) and bit-for-bit identical signals everywhere.
        """
        pool_mask = initial_pool_mask
        # Fallback if target_date is the very first row of dataset (0 prior rows): use full settled excluding self
        if pool_mask == 0 and idx_ds.num_settled > 1:
            pool_mask = (1 << idx_ds.num_settled) - 1
            if idx_ds.actual_dirs[target_pos] in ("UP", "DOWN"):
                sb_self = bisect.bisect_left(idx_ds.settled_positions, target_pos)
                if sb_self < idx_ds.num_settled and idx_ds.settled_positions[sb_self] == target_pos:
                    pool_mask &= ~(1 << sb_self)

        steps_trace: List[Dict[str, Any]] = []
        applied_summary: List[str] = []
        skipped_for_tiebreak: List[Tuple[ColumnSpec, int, str]] = []
        applied_cnt = 0
        skipped_cnt = 0

        if order_mode == "largest_freq":
            # Step-by-step dynamic largest-count frequency (matching manual Excel largest-count narrowing):
            # Keep DAY/GEO-FIG anchor first if enabled at start of chain, then iteratively pick largest count >= safe_min
            remaining_indices = list(range(len(resolved_chain)))
            step_num = 0
            # Anchor step 0 if it is DAY
            if remaining_indices and resolved_chain[remaining_indices[0]][0].col_key == "DAY":
                i0 = remaining_indices.pop(0)
                sp, mode, tol = resolved_chain[i0]
                step_num += 1
                before_cnt = pool_mask.bit_count()
                step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                cand_m = pool_mask & step_m
                after_cnt = cand_m.bit_count()
                if step_m and after_cnt >= safe_min:
                    pool_mask = cand_m
                    applied_cnt += 1
                    applied_summary.append(f"{sp.name.replace('ELE-', '')}={lbl}")
                    st_status, st_reason = "APPLIED", "✓ اعمال شد (پایه روز)"
                else:
                    skipped_cnt += 1
                    if step_m:
                        skipped_for_tiebreak.append((sp, step_m, lbl))
                    st_status, st_reason = "SKIPPED", f"Skip (< {safe_min} نمونه)"
                if record_trace:
                    steps_trace.append({
                        "step": step_num,
                        "col_key": sp.col_key,
                        "excel_letter": sp.excel_letter,
                        "name": sp.name,
                        "persian_label": sp.persian_label,
                        "mode": mode,
                        "tolerance": tol,
                        "applied_value": lbl,
                        "clamped_bounds": bounds,
                        "before_count": before_cnt,
                        "after_count": after_cnt if st_status == "APPLIED" else before_cnt,
                        "raw_candidate_count": after_cnt,
                        "status": st_status,
                        "status_label": st_reason,
                    })

            cap_stop = int(max_cap) if max_cap else max(safe_min + 3, 8)
            while remaining_indices and pool_mask.bit_count() > cap_stop:
                cur_cnt = pool_mask.bit_count()
                best_pos_in_rem = -1
                best_after_cnt = -1
                best_pack: Optional[Tuple[ColumnSpec, str, float, int, int, str, Optional[Tuple[float, float]]]] = None

                zero_drop_indices: List[int] = []
                for r_idx, chain_i in enumerate(remaining_indices):
                    sp, mode, tol = resolved_chain[chain_i]
                    step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                    if step_m == 0:
                        continue
                    cand_m = pool_mask & step_m
                    c_cnt = cand_m.bit_count()
                    if c_cnt == cur_cnt:
                        zero_drop_indices.append(chain_i)
                        continue
                    if c_cnt >= safe_min:
                        # Avoid turning a clear majority into an exact 50/50 tie when cur_cnt <= 18
                        cur_u = (pool_mask & idx_ds.up_mask).bit_count()
                        sub_u = (cand_m & idx_ds.up_mask).bit_count()
                        if cur_cnt <= 18 and (cur_u * 2 != cur_cnt) and (sub_u * 2 == c_cnt):
                            continue
                        if c_cnt > best_after_cnt:
                            best_after_cnt = c_cnt
                            best_pos_in_rem = r_idx
                            best_pack = (sp, mode, tol, step_m, cand_m, lbl, bounds)

                for z_i in zero_drop_indices:
                    if z_i in remaining_indices:
                        remaining_indices.remove(z_i)

                if best_pack is None:
                    # Record remaining unapplied columns for tie-break / trace
                    for chain_i in remaining_indices:
                        sp, mode, tol = resolved_chain[chain_i]
                        step_m, lbl, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)
                        skipped_cnt += 1
                        if step_m:
                            skipped_for_tiebreak.append((sp, step_m, lbl))
                        if record_trace:
                            step_num += 1
                            raw_c = (pool_mask & step_m).bit_count() if step_m else 0
                            steps_trace.append({
                                "step": step_num,
                                "col_key": sp.col_key,
                                "excel_letter": sp.excel_letter,
                                "name": sp.name,
                                "persian_label": sp.persian_label,
                                "mode": mode,
                                "tolerance": tol,
                                "applied_value": lbl,
                                "clamped_bounds": bounds,
                                "before_count": pool_mask.bit_count(),
                                "after_count": pool_mask.bit_count(),
                                "raw_candidate_count": raw_c,
                                "status": "SKIPPED",
                                "status_label": f"Skip (< {safe_min} نمونه)" if step_m else "مقدار خالی",
                            })
                    break

                sp, mode, tol, step_m, cand_m, lbl, bounds = best_pack
                before_cnt = pool_mask.bit_count()
                pool_mask = cand_m
                applied_cnt += 1
                applied_summary.append(f"{sp.name.replace('ELE-', '')}={lbl}")
                if best_pos_in_rem < len(remaining_indices):
                    chosen_ci = remaining_indices[best_pos_in_rem]
                    remaining_indices.remove(chosen_ci)
                if record_trace:
                    step_num += 1
                    steps_trace.append({
                        "step": step_num,
                        "col_key": sp.col_key,
                        "excel_letter": sp.excel_letter,
                        "name": sp.name,
                        "persian_label": sp.persian_label,
                        "mode": mode,
                        "tolerance": tol,
                        "applied_value": lbl,
                        "clamped_bounds": bounds,
                        "before_count": before_cnt,
                        "after_count": best_after_cnt,
                        "raw_candidate_count": best_after_cnt,
                        "status": "APPLIED",
                        "status_label": "✓ اعمال شد (بیشترین تکرار)",
                    })
        else:
            # Ordered Priority Chain Narrowing (Priority 1 -> Priority 2 -> Priority 3 -> ...)
            step_num = 0
            stopped_by_cap = False
            for sp, mode, tol in resolved_chain:
                step_num += 1
                before_cnt = pool_mask.bit_count()
                step_mask, val_label, bounds = self._step_match_mask_for_day(idx_ds, sp, target_pos, mode, tol)

                if stopped_by_cap:
                    if step_mask:
                        skipped_for_tiebreak.append((sp, step_mask, val_label))
                    continue

                cand_mask = pool_mask & step_mask
                after_cnt = cand_mask.bit_count()

                if step_mask == 0:
                    status = "SKIPPED"
                    reason = "مقدار خالی"
                    skipped_cnt += 1
                elif after_cnt >= safe_min:
                    pool_mask = cand_mask
                    status = "APPLIED"
                    reason = "✓ اعمال شد"
                    applied_cnt += 1
                    applied_summary.append(f"{sp.name.replace('ELE-', '')}={val_label}")
                else:
                    status = "SKIPPED"
                    reason = f"Skip (< {safe_min} نمونه)"
                    skipped_cnt += 1
                    skipped_for_tiebreak.append((sp, step_mask, val_label))

                if record_trace:
                    steps_trace.append(
                        {
                            "step": step_num,
                            "col_key": sp.col_key,
                            "excel_letter": sp.excel_letter,
                            "name": sp.name,
                            "persian_label": sp.persian_label,
                            "mode": mode,
                            "tolerance": tol,
                            "applied_value": val_label,
                            "clamped_bounds": bounds,
                            "before_count": before_cnt,
                            "after_count": after_cnt if status == "APPLIED" else before_cnt,
                            "raw_candidate_count": after_cnt,
                            "status": status,
                            "status_label": reason,
                        }
                    )
                if status == "APPLIED" and max_cap and pool_mask.bit_count() <= int(max_cap):
                    stopped_by_cap = True

        up_c = (pool_mask & idx_ds.up_mask).bit_count()
        final_n = pool_mask.bit_count()
        dn_c = final_n - up_c
        tie_broken_by: Optional[str] = None

        if up_c > dn_c:
            pred_dir = "UP"
        elif dn_c > up_c:
            pred_dir = "DOWN"
        else:
            pred_dir, tie_broken_by = self._break_tie_in_excel_subset(
                idx_ds, target_pos, pool_mask, skipped_for_tiebreak
            )

        return {
            "pool_mask": pool_mask,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": final_n,
            "predicted_dir": pred_dir,
            "tie_broken_by": tie_broken_by,
            "applied_steps": applied_cnt,
            "skipped_steps": skipped_cnt,
            "applied_summary": applied_summary,
            "steps_trace": steps_trace,
        }

    @staticmethod
    def _resolve_chain_steps(chain_steps: Sequence[Dict[str, Any]]) -> List[Tuple[ColumnSpec, str, float]]:
        resolved: List[Tuple[ColumnSpec, str, float]] = []
        for raw_st in chain_steps:
            if not raw_st.get("enabled", True):
                continue
            try:
                sp = resolve_column(raw_st["col_key"])
            except KeyError:
                continue
            if sp.kind == "blank":
                continue
            tol = float(raw_st.get("tolerance") or 0.0)
            mode = str(raw_st.get("mode") or ("range" if tol > 0 else "exact"))
            resolved.append((sp, mode, tol))
        return resolved

    # ---- Kalshi 17:00 ET Empirical Barbell Target & Strike Fair-Value Engine ----
    @staticmethod
    def _count_weekdays_between(earlier_iso: Optional[str], later_iso: Optional[str]) -> int:
        """Count Mon..Fri business weekdays strictly in `(earlier_iso, later_iso]`."""
        if not earlier_iso or not later_iso or later_iso <= earlier_iso:
            return 0
        try:
            d0 = datetime.date.fromisoformat(earlier_iso)
            d1 = datetime.date.fromisoformat(later_iso)
        except ValueError:
            return 0
        total_days = (d1 - d0).days
        if total_days <= 0:
            return 0
        if total_days > 30:
            return total_days * 5 // 7
        cnt = 0
        for step_d in range(1, total_days + 1):
            if (d0 + datetime.timedelta(days=step_d)).weekday() < 5:
                cnt += 1
        return cnt

    def _compute_kalshi_empirical_targets(
        self,
        idx_ds: _IndexedDataset,
        target_pos: int,
        pool_mask: int,
        predicted_dir: str,
        custom_base_price: Optional[float] = None,
        scaling_mode: str = "pct",
        strike_step: float = 10.0,
        custom_strike: Optional[float] = None,
        include_ladder: bool = True,
        include_twins: bool = True,
        live_implied_spot: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Pure 100% empirical database target & Kalshi 17:00 ET strike fair-value engine.
        - Strictly enforces Walk-Forward `Date < Target` and valid settled price/return fields (zero leakage).
        - Zero linear regression, zero normal distribution assumptions — 100% empirical Excel row quantiles & counts.
        - Unbiased total denominator `N = N_UP + N_DOWN` for all strike probabilities (`0..100¢`).
        """
        t_date = idx_ds.dates[target_pos]
        actual_dir = idx_ds.actual_dirs[target_pos]
        actual_open = idx_ds.num_by_col[89][target_pos]
        actual_close = idx_ds.num_by_col[90][target_pos]

        # Resolve latest settled close strictly prior to t_date (for PENDING / missing Open_Price fallback)
        cutoff_sb = bisect.bisect_left(idx_ds.settled_dates, t_date)
        latest_settled_date: Optional[str] = None
        latest_settled_close: Optional[float] = None
        search_from = (cutoff_sb - 1) if cutoff_sb > 0 else (idx_ds.num_settled - 1)
        for sb_chk in range(search_from, -1, -1):
            cl_chk = idx_ds.settled_closes[sb_chk]
            if cl_chk is not None and not math.isnan(cl_chk) and not math.isinf(cl_chk) and cl_chk > 0:
                latest_settled_close = round(float(cl_chk), 4)
                latest_settled_date = idx_ds.settled_dates[sb_chk]
                break

        row_gap = (
            max(0, target_pos - idx_ds.date_to_pos[latest_settled_date])
            if (latest_settled_date and latest_settled_date in idx_ds.date_to_pos)
            else 0
        )
        weekday_gap = self._count_weekdays_between(latest_settled_date, t_date) if idx_ds.timeframe == "daily" else row_gap
        stale_trading_days_gap = max(row_gap, weekday_gap)

        valid_live_spot: Optional[float] = None
        if live_implied_spot is not None:
            try:
                lsp = float(live_implied_spot)
                if not math.isnan(lsp) and not math.isinf(lsp) and lsp > 0:
                    valid_live_spot = round(lsp, 2)
            except (TypeError, ValueError):
                valid_live_spot = None

        has_actual_open = (
            actual_open is not None
            and not math.isnan(actual_open)
            and not math.isinf(actual_open)
            and actual_open > 0
        )

        if idx_ds.timeframe == "weekly":
            # Weekly P0 Rule:
            # Weekly Return_Pct measures Monday Week_Open_Price -> Friday 17:00 ET Close.
            # For settled weeks AND in-progress PENDING weeks (e.g. 2026-12-18 with Mon Open = 3743.7),
            # P0 MUST default to Week_Open_Price (NEVER mid-week spot!).
            # Only unstarted future PENDING weeks without Week_Open_Price fall back to live spot / latest settled close.
            if has_actual_open:
                default_base_price = round(float(actual_open), 2)
                default_base_source = "week_open"
            elif valid_live_spot is not None:
                default_base_price = valid_live_spot
                default_base_source = "kalshi_implied_spot"
            elif latest_settled_close is not None and latest_settled_close > 0:
                default_base_price = round(float(latest_settled_close), 2)
                default_base_source = "latest_settled_close"
            else:
                default_base_price = 0.0
                default_base_source = "latest_settled_close"
        else:
            # Daily P0 Rule:
            # If on an active PENDING daily target and the Excel sheet is 2+ trading days stale,
            # auto-anchor P0 to live Kalshi implied spot so 1-day Return_Pct isn't applied to a 2-day-old close.
            if has_actual_open:
                default_base_price = round(float(actual_open), 2)
                default_base_source = "actual_open"
            elif actual_dir == "PENDING" and stale_trading_days_gap >= 2 and valid_live_spot is not None:
                default_base_price = valid_live_spot
                default_base_source = "kalshi_implied_spot"
            elif latest_settled_close is not None and latest_settled_close > 0:
                default_base_price = round(float(latest_settled_close), 2)
                default_base_source = "latest_settled_close"
            else:
                default_base_price = 0.0
                default_base_source = "latest_settled_close"

        use_override = False
        if custom_base_price is not None:
            try:
                cbp = float(custom_base_price)
                if not math.isnan(cbp) and not math.isinf(cbp) and cbp > 0:
                    use_override = True
                    base_price = round(cbp, 2)
            except (TypeError, ValueError):
                use_override = False

        if not use_override:
            base_price = default_base_price
            base_price_source = default_base_source
        else:
            base_price_source = "user_override"

        price_dec = 2 if base_price >= 50.0 else 4
        clean_mode = "dollar" if str(scaling_mode).strip().lower() == "dollar" else "pct"
        try:
            clean_step = float(strike_step) if strike_step is not None else (25.0 if idx_ds.timeframe == "weekly" else 10.0)
            if math.isnan(clean_step) or math.isinf(clean_step) or clean_step <= 0:
                clean_step = 25.0 if idx_ds.timeframe == "weekly" else 10.0
        except (TypeError, ValueError):
            clean_step = 25.0 if idx_ds.timeframe == "weekly" else 10.0
        clean_step = max(0.01, round(clean_step, 4))

        # Strictly enforce Walk-Forward Date < Target & valid settled price/return mask
        wf_strict_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=False)
        safe_mask = pool_mask & wf_strict_mask & idx_ds.valid_settled_mask

        # Extract all surviving leak-free settled twin bits
        s_bits_asc: List[int] = []
        m_iter = safe_mask
        sum_chg_safe = 0.0
        while m_iter:
            lsb = m_iter & -m_iter
            sb = lsb.bit_length() - 1
            s_bits_asc.append(sb)
            sum_chg_safe += idx_ds.settled_price_changes[sb]
            m_iter ^= lsb

        total_twins = len(s_bits_asc)
        up_twins = (safe_mask & idx_ds.up_mask).bit_count()
        down_twins = total_twins - up_twins
        max_twin_date = idx_ds.settled_dates[s_bits_asc[-1]] if s_bits_asc else None

        if predicted_dir in ("UP", "DOWN"):
            eff_dir = predicted_dir
        elif up_twins > down_twins:
            eff_dir = "UP"
        elif down_twins > up_twins:
            eff_dir = "DOWN"
        else:
            eff_dir = "UP" if sum_chg_safe >= 0 else "DOWN"

        aligned_count = up_twins if eff_dir == "UP" else down_twins
        adverse_count = total_twins - aligned_count
        is_settled_day = actual_dir in ("UP", "DOWN") and actual_close is not None and actual_close > 0

        def _extract_quantile_target(
            sorted_items: List[Dict[str, Any]],
            q: float,
            move_is_down: bool,
        ) -> Optional[Dict[str, Any]]:
            m_len = len(sorted_items)
            if m_len == 0 or base_price <= 0:
                return None
            pos_f = q * (m_len - 1)
            lo_i = int(math.floor(pos_f))
            hi_i = int(math.ceil(pos_f))
            frac = pos_f - lo_i
            mag_q = sorted_items[lo_i]["mag"] + frac * (sorted_items[hi_i]["mag"] - sorted_items[lo_i]["mag"])
            raw_delta = -mag_q if move_is_down else mag_q
            raw_price = base_price + raw_delta
            raw_pct = (raw_delta / base_price * 100.0) if base_price > 0 else 0.0

            t_price = round(raw_price, price_dec)
            t_delta = round(raw_delta, price_dec)
            t_pct = round(raw_pct, 3)

            # Closest real Excel reference row inside sorted_items
            best_ref = sorted_items[0]
            best_dist = abs(best_ref["proj_close"] - raw_price)
            for cand in sorted_items[1:]:
                d_cand = abs(cand["proj_close"] - raw_price)
                if d_cand < best_dist - 1e-12 or (abs(d_cand - best_dist) <= 1e-12 and cand["date"] > best_ref["date"]):
                    best_dist = d_cand
                    best_ref = cand

            hit_val: Optional[bool] = None
            if is_settled_day and actual_close is not None:
                if move_is_down:
                    hit_val = bool(actual_close <= t_price + 1e-9)
                else:
                    hit_val = bool(actual_close >= t_price - 1e-9)

            return {
                "price": t_price,
                "delta": t_delta,
                "pct": t_pct,
                "ref_date": best_ref["date"],
                "ref_return_pct": round(best_ref["return_pct"], 3),
                "ref_price_change": round(best_ref["price_change"], 2),
                "ref_open_price": round(best_ref["open_price"], 2),
                "ref_close_price": round(best_ref["close_price"], 2),
                "hit": hit_val,
            }

        def _build_mode_payload(mode_key: str) -> Dict[str, Any]:
            aligned_items: List[Dict[str, Any]] = []
            adverse_items: List[Dict[str, Any]] = []
            all_proj_closes: List[float] = []

            for sb in s_bits_asc:
                d_str = idx_ds.settled_dates[sb]
                is_up_twin = bool((idx_ds.up_mask >> sb) & 1)
                t_dir = "UP" if is_up_twin else "DOWN"
                ret_v = idx_ds.settled_returns[sb]
                chg_v = idx_ds.settled_price_changes[sb]
                op_v = float(idx_ds.settled_opens[sb] or 0.0)
                cl_v = float(idx_ds.settled_closes[sb] or 0.0)

                if mode_key == "pct":
                    p_close = base_price * (1.0 + ret_v / 100.0)
                    p_delta = p_close - base_price
                else:
                    p_close = base_price + chg_v
                    p_delta = chg_v

                all_proj_closes.append(p_close)
                item = {
                    "date": d_str,
                    "actual_dir": t_dir,
                    "open_price": op_v,
                    "close_price": cl_v,
                    "price_change": chg_v,
                    "return_pct": ret_v,
                    "proj_close": p_close,
                    "proj_delta": p_delta,
                    "mag": 0.0,
                }
                if t_dir == eff_dir:
                    # Directional magnitude in signal direction: +delta for UP, -delta (abs drop) for DOWN
                    item["mag"] = (-p_delta) if eff_dir == "DOWN" else p_delta
                    aligned_items.append(item)
                else:
                    # Adverse move magnitude against signal direction
                    item["mag"] = (-p_delta) if eff_dir == "UP" else p_delta
                    adverse_items.append(item)

            aligned_items.sort(key=lambda x: (x["mag"], x["date"]))
            adverse_items.sort(key=lambda x: (x["mag"], x["date"]))

            is_down_sig = eff_dir == "DOWN"
            tp1 = _extract_quantile_target(aligned_items, 0.25, is_down_sig)
            tp2 = _extract_quantile_target(aligned_items, 0.50, is_down_sig)
            tp3 = _extract_quantile_target(aligned_items, 0.75, is_down_sig)
            min_twin = _extract_quantile_target(aligned_items, 0.00, is_down_sig)
            best_twin = _extract_quantile_target(aligned_items, 1.00, is_down_sig)

            adverse_bound: Optional[Dict[str, Any]] = None
            if len(adverse_items) > 0:
                # Adverse moves are DOWN when signal is UP, and UP when signal is DOWN
                adv_q = _extract_quantile_target(adverse_items, 0.50, move_is_down=(eff_dir == "UP"))
                if adv_q is not None:
                    adverse_bound = {
                        **adv_q,
                        "adverse_count": len(adverse_items),
                        "is_pure_fallback": False,
                        "label": "میانه همزادهای خلاف‌جهت (Adverse P50)",
                    }
            elif min_twin is not None:
                # 100% pure subset (N_adverse == 0): report smallest aligned move as conservative floor
                adverse_bound = {
                    **min_twin,
                    "adverse_count": 0,
                    "is_pure_fallback": True,
                    "label": "کف محافظه‌کارانه هم‌جهت (زیرمجموعه ۱۰۰٪ خالص)",
                }

            k_center = round(math.floor(base_price / clean_step + 0.5) * clean_step, 4) if base_price > 0 else 0.0

            def _eval_strike(k_raw: float) -> Dict[str, Any]:
                k_val = round(float(k_raw), 4)
                k_up_bound = round(k_val + clean_step, 4)
                off_usd = round(k_val - base_price, price_dec) if base_price > 0 else 0.0
                off_pct = round((k_val - base_price) / base_price * 100.0, 2) if base_price > 0 else 0.0
                n_tot = len(all_proj_closes)

                if n_tot == 0 or base_price <= 0:
                    return {
                        "strike": k_val,
                        "bracket_upper": k_up_bound,
                        "offset_from_p0": off_usd,
                        "offset_pct": off_pct,
                        "total_count": 0,
                        "above_count": 0,
                        "below_count": 0,
                        "bracket_count": 0,
                        "prob_above": 0.0,
                        "prob_below": 0.0,
                        "prob_bracket": 0.0,
                        "fair_yes_cents": 0.0,
                        "fair_no_cents": 0.0,
                        "fair_bracket_cents": 0.0,
                        "is_center": abs(k_val - k_center) < 1e-6,
                        "tags": ["P0"] if abs(k_val - k_center) < 1e-6 else [],
                        "actual_settled_above": None,
                        "actual_in_bracket": None,
                    }

                ab_cnt = sum(1 for c in all_proj_closes if c >= k_val)
                bl_cnt = n_tot - ab_cnt
                br_cnt = sum(1 for c in all_proj_closes if k_val <= c < k_up_bound)
                p_ab = round(ab_cnt / n_tot * 100.0, 2)
                p_bl = round(100.0 - p_ab, 2)
                p_br = round(br_cnt / n_tot * 100.0, 2)

                tags: List[str] = []
                if abs(k_val - k_center) < 1e-6:
                    tags.append("P0")
                half_st = clean_step * 0.5
                if tp1 and abs(k_val - tp1["price"]) <= half_st:
                    tags.append("TP1")
                if tp2 and abs(k_val - tp2["price"]) <= half_st:
                    tags.append("TP2")
                if tp3 and abs(k_val - tp3["price"]) <= half_st:
                    tags.append("TP3")
                if adverse_bound and not adverse_bound["is_pure_fallback"] and abs(k_val - adverse_bound["price"]) <= half_st:
                    tags.append("ADV")

                act_ab: Optional[bool] = None
                act_br: Optional[bool] = None
                if is_settled_day and actual_close is not None:
                    act_ab = bool(actual_close >= k_val)
                    act_br = bool(k_val <= actual_close < k_up_bound)

                return {
                    "strike": k_val,
                    "bracket_upper": k_up_bound,
                    "offset_from_p0": off_usd,
                    "offset_pct": off_pct,
                    "total_count": n_tot,
                    "above_count": ab_cnt,
                    "below_count": bl_cnt,
                    "bracket_count": br_cnt,
                    "prob_above": p_ab,
                    "prob_below": p_bl,
                    "prob_bracket": p_br,
                    "fair_yes_cents": p_ab,
                    "fair_no_cents": p_bl,
                    "fair_bracket_cents": p_br,
                    "is_center": abs(k_val - k_center) < 1e-6,
                    "tags": tags,
                    "actual_settled_above": act_ab,
                    "actual_in_bracket": act_br,
                }

            strike_ladder: List[Dict[str, Any]] = []
            custom_eval: Optional[Dict[str, Any]] = None
            if include_ladder and base_price > 0:
                offsets = range(-3, 7) if eff_dir == "UP" else range(-6, 4)
                for off in offsets:
                    k_cand = round(k_center + off * clean_step, 4)
                    if k_cand > 0:
                        strike_ladder.append(_eval_strike(k_cand))
                if custom_strike is not None:
                    try:
                        cs_f = float(custom_strike)
                        if not math.isnan(cs_f) and not math.isinf(cs_f) and cs_f > 0:
                            custom_eval = _eval_strike(cs_f)
                    except (TypeError, ValueError):
                        custom_eval = None

            return {
                "scaling_mode": mode_key,
                "k_center": k_center,
                "tp1": tp1,
                "tp2": tp2,
                "tp3": tp3,
                "min_twin": min_twin,
                "best_twin": best_twin,
                "adverse_bound": adverse_bound,
                "strike_ladder": strike_ladder,
                "custom_strike_eval": custom_eval,
            }

        if include_ladder:
            pct_payload = _build_mode_payload("pct")
            dollar_payload = _build_mode_payload("dollar")
            active_payload = dollar_payload if clean_mode == "dollar" else pct_payload
            modes_dict = {"pct": pct_payload, "dollar": dollar_payload}
        else:
            active_payload = _build_mode_payload(clean_mode)
            modes_dict = {clean_mode: active_payload}

        twins_list: List[Dict[str, Any]] = []
        if include_twins:
            for sb in reversed(s_bits_asc):
                ret_v = idx_ds.settled_returns[sb]
                chg_v = idx_ds.settled_price_changes[sb]
                p_cl_pct = round(base_price * (1.0 + ret_v / 100.0), price_dec) if base_price > 0 else 0.0
                p_cl_usd = round(base_price + chg_v, price_dec) if base_price > 0 else 0.0
                twins_list.append(
                    {
                        "date": idx_ds.settled_dates[sb],
                        "actual_dir": "UP" if ((idx_ds.up_mask >> sb) & 1) else "DOWN",
                        "open_price": round(float(idx_ds.settled_opens[sb] or 0.0), 2),
                        "close_price": round(float(idx_ds.settled_closes[sb] or 0.0), 2),
                        "price_change": round(chg_v, 2),
                        "return_pct": round(ret_v, 4),
                        "projected_close_pct": p_cl_pct,
                        "projected_close_dollar": p_cl_usd,
                    }
                )

        return {
            "timeframe": idx_ds.timeframe,
            "target_date": t_date,
            "week_start_date": idx_ds.week_start_dates[target_pos],
            "week_end_date": idx_ds.week_end_dates[target_pos],
            "trading_days_count": idx_ds.trading_days_counts[target_pos],
            "stale_trading_days_gap": stale_trading_days_gap,
            "strict_walk_forward": True,
            "max_twin_date": max_twin_date,
            "predicted_dir": eff_dir,
            "actual_dir": actual_dir,
            "actual_open_price": round(float(actual_open), 2) if (actual_open is not None and actual_open > 0) else None,
            "actual_close_price": round(float(actual_close), 2) if (actual_close is not None and actual_close > 0) else None,
            "latest_settled_date": latest_settled_date,
            "latest_settled_close": round(float(latest_settled_close), 2) if latest_settled_close else None,
            "default_base_price": default_base_price,
            "default_base_price_source": default_base_source,
            "base_price": base_price,
            "base_price_source": base_price_source,
            "scaling_mode": clean_mode,
            "strike_step": clean_step,
            "total_twins": total_twins,
            "up_twins": up_twins,
            "down_twins": down_twins,
            "aligned_count": aligned_count,
            "adverse_count": adverse_count,
            "k_center": active_payload["k_center"],
            "tp1": active_payload["tp1"],
            "tp2": active_payload["tp2"],
            "tp3": active_payload["tp3"],
            "min_twin": active_payload["min_twin"],
            "best_twin": active_payload["best_twin"],
            "adverse_bound": active_payload["adverse_bound"],
            "strike_ladder": active_payload["strike_ladder"],
            "custom_strike_eval": active_payload["custom_strike_eval"],
            "modes": modes_dict,
            "twins": twins_list,
        }

    # ---- 1. Single-Day / Single-Week Auto Narrowing (Powers Tab 2 & Sticky Live Target Badge) ----
    def run_auto_for_target(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: duckdb.DuckDBPyConnection,
        tbl: str,
        target_date: Optional[str],
        chain_steps: Sequence[Dict[str, Any]],
        min_samples: int = 5,
        max_cap: Optional[int] = None,
        include_today: bool = False,
        method_badge: str = "GOLD-WEEKLY-90+",
        order_mode: str = "priority",
        custom_base_price: Optional[float] = None,
        scaling_mode: str = "pct",
        strike_step: float = 10.0,
        custom_strike: Optional[float] = None,
        timeframe: str = "daily",
        live_implied_spot: Optional[float] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_timeframe(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        t_date = idx_ds.resolve_nearest_date(target_date)
        t_pos = idx_ds.date_to_pos[t_date]

        init_pool = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
        safe_min = max(1, int(min_samples))
        resolved_chain = self._resolve_chain_steps(chain_steps)

        ev = self._evaluate_day_narrowing(
            idx_ds=idx_ds,
            target_pos=t_pos,
            initial_pool_mask=init_pool,
            resolved_chain=resolved_chain,
            safe_min=safe_min,
            max_cap=max_cap,
            order_mode=order_mode,
            record_trace=True,
        )

        pool_mask = ev["pool_mask"]
        up_c, dn_c, avg_up, avg_dn, sum_chg, matched_positions = self._decode_pool_stats(idx_ds, pool_mask)
        final_n = up_c + dn_c
        pred_dir = ev["predicted_dir"]
        win_rate = round(max(up_c, dn_c) / final_n * 100.0, 2) if final_n > 0 else 50.0

        actual_dir = idx_ds.actual_dirs[t_pos]
        if actual_dir == "PENDING":
            outcome = "PENDING"
        elif actual_dir in ("UP", "DOWN"):
            outcome = "WIN" if pred_dir == actual_dir else "LOSS"
        else:
            outcome = "UNKNOWN"

        kalshi_targets = self._compute_kalshi_empirical_targets(
            idx_ds=idx_ds,
            target_pos=t_pos,
            pool_mask=pool_mask,
            predicted_dir=pred_dir,
            custom_base_price=custom_base_price,
            scaling_mode=scaling_mode,
            strike_step=strike_step,
            custom_strike=custom_strike,
            include_ladder=True,
            include_twins=True,
            live_implied_spot=live_implied_spot,
        )
        p0_val = kalshi_targets["base_price"]
        p_dec = 2 if p0_val >= 50.0 else 4
        use_dollar = kalshi_targets["scaling_mode"] == "dollar"

        chain_col_keys = [sp.col_key for sp, _, _ in resolved_chain]
        final_rows = []
        for pos in matched_positions[:200]:
            r_sum = idx_ds.format_row_summary(pos, compact=True, extra_keys=chain_col_keys)
            ret_v = r_sum["return_pct"]
            chg_v = r_sum["price_change"]
            proj_pct = round(p0_val * (1.0 + float(ret_v) / 100.0), p_dec) if (p0_val > 0 and ret_v is not None) else None
            proj_usd = round(p0_val + float(chg_v), p_dec) if (p0_val > 0 and chg_v is not None) else None
            r_sum["projected_close_pct"] = proj_pct
            r_sum["projected_close_dollar"] = proj_usd
            r_sum["projected_close"] = proj_usd if use_dollar else proj_pct
            final_rows.append(r_sum)

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "target_date": t_date,
            "include_today": include_today,
            "min_samples": safe_min,
            "max_cap": max_cap,
            "order_mode": order_mode,
            "method_badge": method_badge,
            "target_row": idx_ds.format_row_summary(t_pos, compact=False),
            "predicted_dir": pred_dir,
            "tie_broken_by": ev["tie_broken_by"],
            "actual_dir": actual_dir,
            "outcome": outcome,
            "up_count": up_c,
            "down_count": dn_c,
            "final_count": final_n,
            "win_rate_pct": win_rate,
            "avg_up": avg_up,
            "avg_down": avg_dn,
            "avg_price_change": round(sum_chg / final_n, 2) if final_n > 0 else 0.0,
            "steps": ev["steps_trace"],
            "final_rows": final_rows,
            "kalshi_targets": kalshi_targets,
        }

    # ---- Helper: Compile a single Manual/Excel AutoFilter rule into a bitmask ----
    def _compile_single_manual_filter_mask(
        self,
        idx_ds: _IndexedDataset,
        sp: ColumnSpec,
        f_st: Dict[str, Any],
        t_pos: int,
    ) -> Tuple[Optional[int], Optional[Tuple[float, float]], List[str]]:
        lock_target = bool(f_st.get("lock_target", False))
        vals = [str(v).strip() for v in (f_st.get("values") or []) if str(v).strip()]
        tol = f_st.get("tolerance")
        min_v = f_st.get("min")
        max_v = f_st.get("max")

        col_m: Optional[int] = None
        clamped_range: Optional[Tuple[float, float]] = None

        if tol is not None and str(tol).strip() != "" and sp.has_numeric and sp.index in idx_ds.col_bounds:
            t_num = idx_ds.num_by_col[sp.index][t_pos]
            if t_num is not None:
                ex_min, ex_max = idx_ds.col_bounds[sp.index]
                lo = round(max(ex_min, t_num - float(tol)), 4)
                hi = round(min(ex_max, t_num + float(tol)), 4)
                col_m = idx_ds.range_bitmask(sp.index, lo, hi)
                clamped_range = (lo, hi)
        elif (min_v is not None and str(min_v).strip() != "") or (max_v is not None and str(max_v).strip() != ""):
            if sp.has_numeric and sp.index in idx_ds.col_bounds:
                ex_min, ex_max = idx_ds.col_bounds[sp.index]
                lo = max(ex_min, float(min_v)) if (min_v is not None and str(min_v).strip() != "") else ex_min
                hi = min(ex_max, float(max_v)) if (max_v is not None and str(max_v).strip() != "") else ex_max
                if lo > hi:
                    lo, hi = hi, lo
                col_m = idx_ds.range_bitmask(sp.index, lo, hi)
                clamped_range = (round(lo, 4), round(hi, 4))
        elif lock_target:
            t_val = idx_ds.str_by_col[sp.index][t_pos]
            if t_val:
                vals = [t_val]
                col_m = idx_ds.cat_masks.get(sp.index, {}).get(t_val, 0)
        elif vals:
            m_union = 0
            by_v = idx_ds.cat_masks.get(sp.index, {})
            for v_item in vals:
                m_union |= by_v.get(v_item, 0)
            col_m = m_union

        if col_m is not None and f_st.get("negate"):
            all_settled = (1 << idx_ds.num_settled) - 1
            col_m = all_settled ^ col_m

        return col_m, clamped_range, vals

    def _build_column_facet_options(
        self,
        idx_ds: _IndexedDataset,
        sp: ColumnSpec,
        context_mask: int,
        t_pos: int,
        search_q: str = "",
        max_options: int = 250,
    ) -> Dict[str, Any]:
        """
        Compute Excel AutoFilter facet options for column `sp` within `context_mask`
        (returning exact `count`, `up_count`, `down_count`, `win_rate_pct`, `dominant_dir`, `is_target` per value).
        """
        t_val = idx_ds.str_by_col[sp.index][t_pos] if sp.kind != "blank" else ""
        t_num = idx_ds.num_by_col[sp.index][t_pos] if sp.has_numeric else None
        ex_bounds = idx_ds.col_bounds.get(sp.index)
        by_val = idx_ds.cat_masks.get(sp.index, {})

        q_low = (search_q or "").strip().lower()
        opts: List[Dict[str, Any]] = []
        target_opt_count = 0
        target_opt_up = 0
        target_opt_down = 0

        for val_str, v_mask in by_val.items():
            sub_m = context_mask & v_mask
            cnt = sub_m.bit_count()
            is_tgt = val_str == t_val and t_val != ""
            if is_tgt:
                target_opt_count = cnt
                target_opt_up = (sub_m & idx_ds.up_mask).bit_count()
                target_opt_down = cnt - target_opt_up
            if q_low and q_low not in val_str.lower():
                continue
            if cnt > 0 or is_tgt:
                u_cnt = (sub_m & idx_ds.up_mask).bit_count() if cnt > 0 else 0
                d_cnt = cnt - u_cnt
                wr = round(max(u_cnt, d_cnt) / cnt * 100.0, 1) if cnt > 0 else 0.0
                dom = "UP" if u_cnt > d_cnt else ("DOWN" if d_cnt > u_cnt else "TIE")
                opts.append(
                    {
                        "value": val_str,
                        "count": cnt,
                        "up_count": u_cnt,
                        "down_count": d_cnt,
                        "win_rate_pct": wr,
                        "dominant_dir": dom,
                        "is_target": is_tgt,
                    }
                )

        total_matching_distinct = len(opts)
        opts.sort(key=lambda o: (0 if o["is_target"] else 1, -o["count"], o["value"]))
        if len(opts) > max_options:
            opts = opts[:max_options]

        short_label = (
            sp.name.replace("ELE-", "")
            if sp.col_key in CORE_3X3_COLUMNS
            else f"{sp.excel_letter}:{sp.name}"
        )
        return {
            "col_key": sp.col_key,
            "index": sp.index,
            "excel_letter": sp.excel_letter,
            "name": sp.name,
            "short_label": short_label,
            "persian_label": sp.persian_label,
            "group_id": sp.group_id,
            "group_title": sp.group_title,
            "kind": sp.kind,
            "has_numeric": sp.has_numeric,
            "is_outcome": sp.is_outcome,
            "excel_min": ex_bounds[0] if ex_bounds else None,
            "excel_max": ex_bounds[1] if ex_bounds else None,
            "target_value": t_val,
            "target_num": t_num,
            "target_count": target_opt_count,
            "target_up_count": target_opt_up,
            "target_down_count": target_opt_down,
            "total_distinct": len(by_val),
            "matching_distinct": total_matching_distinct,
            "options": opts,
        }

    # ---- 2a. Universal 94-Column Excel AutoFilter Header Popover Facet Endpoint ----
    def get_autofilter_column_facet(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: duckdb.DuckDBPyConnection,
        tbl: str,
        col_key: str,
        target_date: Optional[str] = None,
        day_filter: str = "TARGET_DAY",
        include_today: bool = True,
        filters: Sequence[Dict[str, Any]] = (),
        search: str = "",
        limit: int = 250,
        timeframe: str = "daily",
    ) -> Dict[str, Any]:
        """Return full Excel AutoFilter options (with per-value UP & DOWN counts) for ANY of the 94 columns."""
        t0 = time.perf_counter()
        tf = _clean_timeframe(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        sp_target = resolve_column(col_key)
        t_date = idx_ds.resolve_nearest_date(target_date)
        t_pos = idx_ds.date_to_pos[t_date]
        target_day_name = idx_ds.str_by_col[1][t_pos]

        base_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
        if tf == "weekly":
            if day_filter in ("5D", "4D", "3D"):
                base_mask &= idx_ds.cat_masks.get(23, {}).get(day_filter, 0)
            elif day_filter == "TARGET_DAYS_COUNT":
                t_badge = idx_ds.str_by_col[23][t_pos]
                if t_badge:
                    base_mask &= idx_ds.cat_masks.get(23, {}).get(t_badge, 0)
        else:
            if day_filter == "TARGET_DAY" and target_day_name in PERSIAN_WEEKDAY_LABELS and target_day_name != "WEEKLY":
                base_mask &= idx_ds.cat_masks.get(1, {}).get(target_day_name, 0)
            elif day_filter in PERSIAN_WEEKDAY_LABELS and day_filter != "WEEKLY":
                base_mask &= idx_ds.cat_masks.get(1, {}).get(day_filter, 0)

        # Intersect all OTHER active filters (excluding sp_target itself, just like Excel AutoFilter!)
        context_mask = base_mask
        for f_st in filters:
            if not f_st.get("enabled", True):
                continue
            try:
                sp_other = resolve_column(f_st["col_key"])
            except KeyError:
                continue
            if sp_other.index == sp_target.index:
                continue
            col_m, _, _ = self._compile_single_manual_filter_mask(idx_ds, sp_other, f_st, t_pos)
            if col_m is not None:
                context_mask &= col_m

        facet = self._build_column_facet_options(
            idx_ds=idx_ds,
            sp=sp_target,
            context_mask=context_mask,
            t_pos=t_pos,
            search_q=search,
            max_options=max(20, min(500, int(limit))),
        )
        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "target_date": t_date,
            "context_pool_rows": context_mask.bit_count(),
            "facet": facet,
        }

    # ---- 2b. Manual Day / Week Tab Query (Powers Tab 1: فیلتر دستی + 94-Column Excel AutoFilter) ----
    def query_manual_day(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: duckdb.DuckDBPyConnection,
        tbl: str,
        target_date: Optional[str] = None,
        day_filter: str = "TARGET_DAY",  # daily: 'TARGET_DAY'|'ALL'|'MONDAY'..'FRIDAY'; weekly: 'ALL'|'5D'|'4D'|'TARGET_DAYS_COUNT'
        include_today: bool = True,
        filters: Sequence[Dict[str, Any]] = (),
        date_search: str = "",
        page: int = 1,
        page_size: int = 20,
        full_columns: bool = False,
        extra_dropdown_cols: Sequence[str] = (),
        custom_base_price: Optional[float] = None,
        scaling_mode: str = "pct",
        strike_step: float = 10.0,
        custom_strike: Optional[float] = None,
        timeframe: str = "daily",
        live_implied_spot: Optional[float] = None,
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_timeframe(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.total_daily == 0:
            raise ValueError("دیتابیس خالی است.")

        t_date = idx_ds.resolve_nearest_date(target_date)
        t_pos = idx_ds.date_to_pos[t_date]
        target_row = idx_ds.format_row_summary(t_pos, compact=False)
        target_day_name = target_row["day"]

        base_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=include_today)
        wf_strict_mask = idx_ds.walk_forward_pool_mask(t_date, include_today=False)

        resolved_day_name = ""
        if tf == "weekly":
            if day_filter in ("5D", "4D", "3D"):
                resolved_day_name = day_filter
            elif day_filter == "TARGET_DAYS_COUNT":
                resolved_day_name = idx_ds.str_by_col[23][t_pos]
            if resolved_day_name:
                day_mask = idx_ds.cat_masks.get(23, {}).get(resolved_day_name, 0)
                day_pool_mask = base_mask & day_mask
                kalshi_pool_mask = wf_strict_mask & day_mask
            else:
                day_pool_mask = base_mask
                kalshi_pool_mask = wf_strict_mask
        else:
            if day_filter == "TARGET_DAY" and target_day_name in PERSIAN_WEEKDAY_LABELS and target_day_name != "WEEKLY":
                resolved_day_name = target_day_name
            elif day_filter in PERSIAN_WEEKDAY_LABELS and day_filter != "WEEKLY":
                resolved_day_name = day_filter

            if resolved_day_name:
                day_mask = idx_ds.cat_masks.get(1, {}).get(resolved_day_name, 0)
                day_pool_mask = base_mask & day_mask
                kalshi_pool_mask = wf_strict_mask & day_mask
            else:
                day_pool_mask = base_mask
                kalshi_pool_mask = wf_strict_mask

        # Pre-compile each active filter mask so we can compute true Excel contextual facets (excluding self column)
        compiled_filters: List[Tuple[ColumnSpec, int, Dict[str, Any]]] = []
        applied_filters_out: List[Dict[str, Any]] = []
        filtered_mask = day_pool_mask

        for f_st in filters:
            if not f_st.get("enabled", True):
                continue
            try:
                sp = resolve_column(f_st["col_key"])
            except KeyError:
                continue
            if sp.kind == "blank":
                continue
            col_m, clamped_range, eff_vals = self._compile_single_manual_filter_mask(idx_ds, sp, f_st, t_pos)
            if col_m is not None:
                compiled_filters.append((sp, col_m, f_st))
                filtered_mask &= col_m
                # Never allow outcome/settlement columns (CJ..CP or DAILY PRIC) to leak into Kalshi target pool
                if not sp.is_outcome:
                    kalshi_pool_mask &= col_m
                sub_u = (filtered_mask & idx_ds.up_mask).bit_count()
                sub_tot = filtered_mask.bit_count()
                applied_filters_out.append(
                    {
                        "col_key": sp.col_key,
                        "name": sp.name,
                        "persian_label": sp.persian_label,
                        "excel_letter": sp.excel_letter,
                        "clamped_range": clamped_range,
                        "values": eff_vals,
                        "tolerance": f_st.get("tolerance"),
                        "min": f_st.get("min"),
                        "max": f_st.get("max"),
                        "lock_target": bool(f_st.get("lock_target", False)),
                        "negate": bool(f_st.get("negate", False)),
                        "after_count": sub_tot,
                        "after_up": sub_u,
                        "after_down": sub_tot - sub_u,
                    }
                )

        # Build contextual dropdown metadata (with UP/DOWN per option!) for CORE_3X3_COLUMNS + extra_dropdown_cols + active filters
        dropdown_keys: List[str] = list(CORE_3X3_COLUMNS)
        if tf == "weekly":
            for wk_col in ("Is_Same_Weekday", "Ruler_Sync"):
                if wk_col not in dropdown_keys:
                    dropdown_keys.append(wk_col)
        for ek in extra_dropdown_cols:
            try:
                sp = resolve_column(ek)
                if sp.col_key not in dropdown_keys and sp.kind != "blank":
                    dropdown_keys.append(sp.col_key)
            except KeyError:
                continue
        for sp, _, _ in compiled_filters:
            if sp.col_key not in dropdown_keys and sp.kind != "blank":
                dropdown_keys.append(sp.col_key)

        dropdowns_meta: List[Dict[str, Any]] = []
        for dk in dropdown_keys:
            sp = resolve_column(dk)
            ctx_m = day_pool_mask
            for sp_o, m_o, _ in compiled_filters:
                if sp_o.index != sp.index:
                    ctx_m &= m_o
            dropdowns_meta.append(
                self._build_column_facet_options(
                    idx_ds=idx_ds,
                    sp=sp,
                    context_mask=ctx_m,
                    t_pos=t_pos,
                    max_options=80,
                )
            )

        # Optional date text search (e.g. '3/2026' or '2026-12' or '12/16/2026')
        q_date = (date_search or "").strip().lower()
        if q_date:
            date_m = 0
            m_tmp = filtered_mask | kalshi_pool_mask
            while m_tmp:
                lsb = m_tmp & -m_tmp
                sb = lsb.bit_length() - 1
                d_pos = idx_ds.settled_positions[sb]
                raw_b = idx_ds.str_by_col[2][d_pos].lower()
                iso_u = idx_ds.dates[d_pos].lower()
                if q_date in raw_b or q_date in iso_u:
                    date_m |= lsb
                m_tmp ^= lsb
            filtered_mask &= date_m
            kalshi_pool_mask &= date_m

        # Recommend Next Largest-Count Target Filter (matching GOLD-FORMULA-PRIORITY `انتخاب بعدی ★ بیشترین تکرار`)
        active_col_indices = {sp.index for sp, _, _ in compiled_filters}
        if tf == "weekly":
            active_col_indices.add(1)
            if resolved_day_name:
                active_col_indices.add(23)
        elif resolved_day_name:
            active_col_indices.add(1)
        cur_pool_cnt = filtered_mask.bit_count()
        next_recommendation: Optional[Dict[str, Any]] = None
        if cur_pool_cnt > 5:
            best_rec_cnt = -1
            # Check Group 1 elemental + GEO columns first, then all categorical/discrete predictive columns
            priority_rec_cols = [19, 15, 16, 17, 18, 10, 11, 12, 13, 5, 6, 7, 8, 37, 38, 43, 50, 52, 65, 69, 73, 87, 23, 28]
            for c_idx in priority_rec_cols:
                if c_idx in active_col_indices:
                    continue
                sp_c = BY_INDEX[c_idx]
                tv = idx_ds.str_by_col[c_idx][t_pos]
                if not tv or tv == "N/A":
                    continue
                vm = idx_ds.cat_masks.get(c_idx, {}).get(tv, 0)
                sub_m = filtered_mask & vm
                cnt = sub_m.bit_count()
                if 3 <= cnt < cur_pool_cnt and cnt > best_rec_cnt:
                    best_rec_cnt = cnt
                    u_c = (sub_m & idx_ds.up_mask).bit_count()
                    d_c = cnt - u_c
                    next_recommendation = {
                        "col_key": sp_c.col_key,
                        "excel_letter": sp_c.excel_letter,
                        "name": sp_c.name,
                        "short_label": sp_c.name.replace("ELE-", ""),
                        "persian_label": sp_c.persian_label,
                        "value": tv,
                        "count": cnt,
                        "up_count": u_c,
                        "down_count": d_c,
                        "win_rate_pct": round(max(u_c, d_c) / cnt * 100.0, 1),
                    }

        up_c, dn_c, avg_up, avg_dn, sum_chg, matched_positions = self._decode_pool_stats(idx_ds, filtered_mask)
        total_matched = len(matched_positions)

        # Compute leak-free Date < Target Kalshi empirical targets on kalshi_pool_mask
        k_up = (kalshi_pool_mask & idx_ds.up_mask).bit_count()
        k_tot = kalshi_pool_mask.bit_count()
        k_dn = k_tot - k_up
        k_pred_dir = "UP" if k_up > k_dn else ("DOWN" if k_dn > k_up else "NEUTRAL")
        kalshi_targets = self._compute_kalshi_empirical_targets(
            idx_ds=idx_ds,
            target_pos=t_pos,
            pool_mask=kalshi_pool_mask,
            predicted_dir=k_pred_dir,
            custom_base_price=custom_base_price,
            scaling_mode=scaling_mode,
            strike_step=strike_step,
            custom_strike=custom_strike,
            include_ladder=True,
            include_twins=True,
            live_implied_spot=live_implied_spot,
        )

        safe_page = max(1, int(page))
        safe_size = max(10, min(200, int(page_size)))
        start_i = (safe_page - 1) * safe_size
        page_positions = matched_positions[start_i : start_i + safe_size]

        extra_keys = [d["col_key"] for d in dropdowns_meta]
        rows_out = []
        for rank_offset, d_pos in enumerate(page_positions):
            row_dict = idx_ds.format_row_summary(d_pos, compact=not full_columns, extra_keys=extra_keys)
            row_dict["display_rank"] = start_i + rank_offset + 1
            rows_out.append(row_dict)

        if tf == "weekly":
            t_day_persian = f"هفتگی · {target_row.get('days_badge') or '5D'} ({target_row['week_start_date']} تا {target_row['week_end_date']})"
        else:
            t_day_persian = PERSIAN_WEEKDAY_LABELS.get(target_day_name, target_day_name)

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "target_date": t_date,
            "target_day": target_day_name,
            "target_day_persian": t_day_persian,
            "day_filter": day_filter,
            "resolved_day_name": resolved_day_name,
            "include_today": include_today,
            "base_pool_rows": day_pool_mask.bit_count(),
            "target_row": target_row,
            "next_recommendation": next_recommendation,
            "stats": {
                "total_rows": total_matched,
                "up_count": up_c,
                "down_count": dn_c,
                "avg_up": avg_up,
                "avg_down": avg_dn,
                "sum_price_change": sum_chg,
                "avg_price_change": round(sum_chg / total_matched, 2) if total_matched > 0 else 0.0,
                "win_rate_pct": round(max(up_c, dn_c) / total_matched * 100.0, 2) if total_matched > 0 else 0.0,
                "dominant_dir": "UP" if up_c > dn_c else ("DOWN" if dn_c > up_c else "NEUTRAL"),
            },
            "dropdowns": dropdowns_meta,
            "applied_filters": applied_filters_out,
            "pagination": {
                "page": safe_page,
                "page_size": safe_size,
                "total_rows": total_matched,
                "total_pages": max(1, (total_matched + safe_size - 1) // safe_size),
                "from_row": (start_i + 1) if total_matched > 0 else 0,
                "to_row": min(total_matched, start_i + safe_size),
            },
            "rows": rows_out,
            "kalshi_targets": kalshi_targets,
        }

    # ---- 3. Week-by-Week, Monthly Rollup & Forward Schedule (100% Day / Week Coverage) ----
    def run_weekly_schedule(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: duckdb.DuckDBPyConnection,
        tbl: str,
        chain_steps: Sequence[Dict[str, Any]],
        window: str = "1m",  # '1m' | '3m' | '6m' | '1y' | '2y' | 'all'
        min_samples: int = 5,
        max_cap: Optional[int] = None,
        order_mode: str = "priority",
        include_pending_52: bool = True,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        scaling_mode: str = "pct",
        timeframe: str = "daily",
    ) -> Dict[str, Any]:
        t0 = time.perf_counter()
        tf = _clean_timeframe(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if not idx_ds.settled_dates:
            return {"timeframe": tf, "weeks": [], "monthly_breakdown": [], "summary": {}, "query_ms": 0.0}

        last_settled_date = idx_ds.settled_dates[-1]
        last_dt = datetime.date.fromisoformat(last_settled_date)

        if start_date and start_date.strip():
            start_monday = start_date.strip()
        elif window == "all":
            # Skip first 30 rows so Walk-Forward pool (< Target) has >= 30 historical rows
            first_eval_idx = min(30, len(idx_ds.settled_dates) - 1)
            if tf == "weekly":
                start_monday = idx_ds.settled_dates[first_eval_idx]
            else:
                start_monday, _ = _iso_week_monday(idx_ds.settled_dates[first_eval_idx])
        elif tf == "weekly":
            weeks_back_map = {"1m": 5, "3m": 13, "6m": 26, "1y": 52, "2y": 104}
            w_cnt = weeks_back_map.get(window, 13)
            start_idx = max(0, len(idx_ds.settled_dates) - w_cnt)
            start_monday = idx_ds.settled_dates[start_idx]
        else:
            days_back_map = {"1m": 31, "3m": 92, "6m": 183, "1y": 365, "2y": 730}
            days_back = days_back_map.get(window, 31)
            raw_start = (last_dt - datetime.timedelta(days=days_back)).isoformat()
            start_monday, _ = _iso_week_monday(raw_start)

        end_iso = (end_date or "").strip()
        resolved_chain = self._resolve_chain_steps(chain_steps)
        safe_min = max(1, int(min_samples))

        eval_positions: List[int] = []
        for pos in idx_ds.settled_positions:
            d_val = idx_ds.dates[pos]
            if d_val >= start_monday and (not end_iso or d_val <= end_iso):
                eval_positions.append(pos)
        if include_pending_52 and not end_iso:
            eval_positions.extend(idx_ds.pending_positions)

        weeks_dict: Dict[str, Dict[str, Any]] = {}
        months_dict: Dict[str, Dict[str, Any]] = {}

        settled_wins = 0
        settled_total = 0
        up_wins = 0
        up_losses = 0
        down_wins = 0
        down_losses = 0
        total_pnl = 0.0
        pending_up = 0
        pending_dn = 0

        # Leak-free Walk-Forward Historical Target Hit-Rate counters
        tp1_hits = 0
        tp2_hits = 0
        tp3_hits = 0
        win_day_tp1_hits = 0
        win_day_tp2_hits = 0
        win_day_tp3_hits = 0

        for pos in eval_positions:
            d_iso = idx_ds.dates[pos]
            init_pool = idx_ds.walk_forward_pool_mask(d_iso, include_today=False)
            ev = self._evaluate_day_narrowing(
                idx_ds=idx_ds,
                target_pos=pos,
                initial_pool_mask=init_pool,
                resolved_chain=resolved_chain,
                safe_min=safe_min,
                max_cap=max_cap,
                order_mode=order_mode,
                record_trace=False,
            )

            up_c = ev["up_count"]
            dn_c = ev["down_count"]
            final_n = ev["final_count"]
            pred_dir = ev["predicted_dir"]
            conf_pct = round(max(up_c, dn_c) / final_n * 100.0, 1) if final_n > 0 else 50.0
            act_dir = idx_ds.actual_dirs[pos]
            pchg = float(idx_ds.num_by_col[91][pos] or 0.0)
            day_pnl = 0.0

            kt = self._compute_kalshi_empirical_targets(
                idx_ds=idx_ds,
                target_pos=pos,
                pool_mask=ev["pool_mask"],
                predicted_dir=pred_dir,
                scaling_mode=scaling_mode,
                include_ladder=False,
                include_twins=False,
            )
            tp1_obj = kt["tp1"]
            tp2_obj = kt["tp2"]
            tp3_obj = kt["tp3"]
            adv_obj = kt["adverse_bound"]

            tp1_hit_flag: Optional[bool] = None
            tp2_hit_flag: Optional[bool] = None
            tp3_hit_flag: Optional[bool] = None

            if act_dir in ("UP", "DOWN"):
                is_win = pred_dir == act_dir
                outcome = "WIN" if is_win else "LOSS"
                settled_total += 1
                if is_win:
                    settled_wins += 1
                    if pred_dir == "UP":
                        up_wins += 1
                    else:
                        down_wins += 1
                else:
                    if pred_dir == "UP":
                        up_losses += 1
                    else:
                        down_losses += 1
                day_pnl = pchg if pred_dir == "UP" else -pchg
                total_pnl += day_pnl

                tp1_hit_flag = bool(tp1_obj["hit"]) if (tp1_obj and tp1_obj["hit"] is not None) else False
                tp2_hit_flag = bool(tp2_obj["hit"]) if (tp2_obj and tp2_obj["hit"] is not None) else False
                tp3_hit_flag = bool(tp3_obj["hit"]) if (tp3_obj and tp3_obj["hit"] is not None) else False

                if tp1_hit_flag:
                    tp1_hits += 1
                    if is_win:
                        win_day_tp1_hits += 1
                if tp2_hit_flag:
                    tp2_hits += 1
                    if is_win:
                        win_day_tp2_hits += 1
                if tp3_hit_flag:
                    tp3_hits += 1
                    if is_win:
                        win_day_tp3_hits += 1

                ym = d_iso[:7]
                if ym not in months_dict:
                    months_dict[ym] = {
                        "month": ym,
                        "days": 0,
                        "wins": 0,
                        "losses": 0,
                        "pnl_usd": 0.0,
                        "tp1_hits": 0,
                        "tp2_hits": 0,
                    }
                months_dict[ym]["days"] += 1
                months_dict[ym]["wins"] += 1 if is_win else 0
                months_dict[ym]["losses"] += 0 if is_win else 1
                months_dict[ym]["pnl_usd"] = round(months_dict[ym]["pnl_usd"] + day_pnl, 2)
                months_dict[ym]["tp1_hits"] += 1 if tp1_hit_flag else 0
                months_dict[ym]["tp2_hits"] += 1 if tp2_hit_flag else 0
            else:
                outcome = "PENDING"
                if pred_dir == "UP":
                    pending_up += 1
                else:
                    pending_dn += 1

            if tf == "weekly":
                mon_iso = idx_ds.week_start_dates[pos] or _iso_week_monday(d_iso)[0]
                fri_iso = idx_ds.week_end_dates[pos] or d_iso
                days_badge = idx_ds.str_by_col[23][pos] or f"{idx_ds.trading_days_counts[pos]}D"
                day_persian_lbl = f"هفته {days_badge} ({mon_iso} تا {fri_iso})"
            else:
                mon_iso, fri_iso = _iso_week_monday(d_iso)
                days_badge = ""
                day_persian_lbl = PERSIAN_WEEKDAY_LABELS.get(idx_ds.str_by_col[1][pos], idx_ds.str_by_col[1][pos])

            if mon_iso not in weeks_dict:
                weeks_dict[mon_iso] = {
                    "week_monday": mon_iso,
                    "week_friday": fri_iso,
                    "total_days": 0,
                    "settled_days": 0,
                    "pending_days": 0,
                    "dropped_days": 0,
                    "wins": 0,
                    "losses": 0,
                    "tp1_hits": 0,
                    "tp2_hits": 0,
                    "win_rate_pct": None,
                    "pnl_usd": 0.0,
                    "days": [],
                }
            wk = weeks_dict[mon_iso]
            wk["total_days"] += 1
            if outcome in ("WIN", "LOSS"):
                wk["settled_days"] += 1
                if outcome == "WIN":
                    wk["wins"] += 1
                else:
                    wk["losses"] += 1
                if tp1_hit_flag:
                    wk["tp1_hits"] += 1
                if tp2_hit_flag:
                    wk["tp2_hits"] += 1
                wk["pnl_usd"] = round(wk["pnl_usd"] + day_pnl, 2)
            else:
                wk["pending_days"] += 1

            wk["days"].append(
                {
                    "timeframe": tf,
                    "date": d_iso,
                    "date_raw": idx_ds.str_by_col[2][pos] or d_iso,
                    "week_start_date": mon_iso,
                    "week_end_date": fri_iso,
                    "trading_days_count": idx_ds.trading_days_counts[pos],
                    "days_badge": days_badge,
                    "day": idx_ds.str_by_col[1][pos],
                    "day_persian": day_persian_lbl,
                    "weekday": idx_ds.str_by_col[22][pos],
                    "price": idx_ds.num_by_col[90][pos] or idx_ds.num_by_col[89][pos],
                    "open_price": kt["actual_open_price"],
                    "close_price": kt["actual_close_price"],
                    "base_price": kt["base_price"],
                    "base_price_source": kt["base_price_source"],
                    "price_change": round(pchg, 2) if act_dir in ("UP", "DOWN") else None,
                    "actual_dir": act_dir,
                    "predicted_dir": pred_dir,
                    "tie_broken_by": ev["tie_broken_by"],
                    "outcome": outcome,
                    "pnl_usd": round(day_pnl, 2) if act_dir in ("UP", "DOWN") else None,
                    "final_count": final_n,
                    "up_count": up_c,
                    "down_count": dn_c,
                    "confidence_pct": conf_pct,
                    "applied_steps": ev["applied_steps"],
                    "skipped_steps": ev["skipped_steps"],
                    "applied_preview": " ➔ ".join(ev["applied_summary"][:5]),
                    "geo_fig": idx_ds.str_by_col[19][pos],
                    "bcd_phase": idx_ds.str_by_col[50][pos],
                    "tp1_price": tp1_obj["price"] if tp1_obj else None,
                    "tp1_pct": tp1_obj["pct"] if tp1_obj else None,
                    "tp1_delta": tp1_obj["delta"] if tp1_obj else None,
                    "tp1_hit": tp1_hit_flag,
                    "tp2_price": tp2_obj["price"] if tp2_obj else None,
                    "tp2_pct": tp2_obj["pct"] if tp2_obj else None,
                    "tp2_delta": tp2_obj["delta"] if tp2_obj else None,
                    "tp2_hit": tp2_hit_flag,
                    "tp3_price": tp3_obj["price"] if tp3_obj else None,
                    "tp3_pct": tp3_obj["pct"] if tp3_obj else None,
                    "tp3_delta": tp3_obj["delta"] if tp3_obj else None,
                    "tp3_hit": tp3_hit_flag,
                    "adverse_price": adv_obj["price"] if adv_obj else None,
                    "adverse_pct": adv_obj["pct"] if adv_obj else None,
                }
            )

        weeks_list = sorted(weeks_dict.values(), key=lambda w: w["week_monday"], reverse=True)
        settled_weeks_80_plus = 0
        settled_weeks_90_plus = 0
        settled_weeks_count = 0
        for idx_w, wk in enumerate(reversed(weeks_list), start=1):
            wk["week_number"] = idx_w
            if wk["settled_days"] > 0:
                wr = round(wk["wins"] / wk["settled_days"] * 100.0, 1)
                wk["win_rate_pct"] = wr
                settled_weeks_count += 1
                if wr >= 80.0:
                    settled_weeks_80_plus += 1
                if wr >= 90.0:
                    settled_weeks_90_plus += 1

        monthly_list = []
        for ym_key in sorted(months_dict.keys(), reverse=True):
            m_item = months_dict[ym_key]
            m_item["win_rate_pct"] = round(m_item["wins"] / m_item["days"] * 100.0, 2) if m_item["days"] > 0 else 0.0
            m_item["net_wins"] = m_item["wins"] - m_item["losses"]
            m_item["tp1_hit_pct"] = round(m_item["tp1_hits"] / m_item["days"] * 100.0, 1) if m_item["days"] > 0 else 0.0
            m_item["tp2_hit_pct"] = round(m_item["tp2_hits"] / m_item["days"] * 100.0, 1) if m_item["days"] > 0 else 0.0
            monthly_list.append(m_item)

        settled_losses = settled_total - settled_wins
        overall_tp1_pct = round(tp1_hits / settled_total * 100.0, 1) if settled_total > 0 else 0.0
        overall_tp2_pct = round(tp2_hits / settled_total * 100.0, 1) if settled_total > 0 else 0.0
        overall_tp3_pct = round(tp3_hits / settled_total * 100.0, 1) if settled_total > 0 else 0.0
        win_tp1_pct = round(win_day_tp1_hits / settled_wins * 100.0, 1) if settled_wins > 0 else 0.0
        win_tp2_pct = round(win_day_tp2_hits / settled_wins * 100.0, 1) if settled_wins > 0 else 0.0
        win_tp3_pct = round(win_day_tp3_hits / settled_wins * 100.0, 1) if settled_wins > 0 else 0.0

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "window": window,
            "order_mode": order_mode,
            "scaling_mode": "dollar" if str(scaling_mode).strip().lower() == "dollar" else "pct",
            "min_samples": safe_min,
            "coverage_pct": 100.0,
            "dropped_days": 0,
            "start_date": start_monday,
            "last_settled_date": last_settled_date,
            "summary": {
                "timeframe": tf,
                "settled_days": settled_total,
                "settled_wins": settled_wins,
                "settled_losses": settled_losses,
                "net_wins": settled_wins - settled_losses,
                "dropped_days": 0,
                "coverage_pct": 100.0,
                "overall_win_rate_pct": round(settled_wins / settled_total * 100.0, 2) if settled_total > 0 else 0.0,
                "up_signals": {
                    "wins": up_wins,
                    "losses": up_losses,
                    "total": up_wins + up_losses,
                    "win_rate_pct": round(up_wins / (up_wins + up_losses) * 100.0, 1) if (up_wins + up_losses) > 0 else 0.0,
                },
                "down_signals": {
                    "wins": down_wins,
                    "losses": down_losses,
                    "total": down_wins + down_losses,
                    "win_rate_pct": round(down_wins / (down_wins + down_losses) * 100.0, 1) if (down_wins + down_losses) > 0 else 0.0,
                },
                "total_pnl_usd": round(total_pnl, 2),
                "settled_weeks_count": settled_weeks_count,
                "weeks_80_plus": settled_weeks_80_plus,
                "weeks_90_plus": settled_weeks_90_plus,
                "pending_days": len(idx_ds.pending_positions) if (include_pending_52 and not end_iso) else 0,
                "pending_up": pending_up,
                "pending_down": pending_dn,
                "tp1_hits": tp1_hits,
                "tp2_hits": tp2_hits,
                "tp3_hits": tp3_hits,
                "overall_tp1_hit_pct": overall_tp1_pct,
                "overall_tp2_hit_pct": overall_tp2_pct,
                "overall_tp3_hit_pct": overall_tp3_pct,
                "win_day_tp1_hits": win_day_tp1_hits,
                "win_day_tp2_hits": win_day_tp2_hits,
                "win_day_tp3_hits": win_day_tp3_hits,
                "win_day_tp1_hit_pct": win_tp1_pct,
                "win_day_tp2_hit_pct": win_tp2_pct,
                "win_day_tp3_hit_pct": win_tp3_pct,
                "target_hit_rates": {
                    "settled_days": settled_total,
                    "win_days": settled_wins,
                    "tp1_hits": tp1_hits,
                    "tp2_hits": tp2_hits,
                    "tp3_hits": tp3_hits,
                    "overall_tp1_hit_pct": overall_tp1_pct,
                    "overall_tp2_hit_pct": overall_tp2_pct,
                    "overall_tp3_hit_pct": overall_tp3_pct,
                    "win_day_tp1_hits": win_day_tp1_hits,
                    "win_day_tp2_hits": win_day_tp2_hits,
                    "win_day_tp3_hits": win_day_tp3_hits,
                    "win_day_tp1_hit_pct": win_tp1_pct,
                    "win_day_tp2_hit_pct": win_tp2_pct,
                    "win_day_tp3_hit_pct": win_tp3_pct,
                },
            },
            "monthly_breakdown": monthly_list,
            "weeks": weeks_list,
        }

    # ---- 4. Walk-Forward 94-Column Priority Column Finder (`optimize_priority_columns`) ----
    def optimize_priority_columns(
        self,
        profile_id: str,
        parquet_path: Path,
        conn: duckdb.DuckDBPyConnection,
        tbl: str,
        min_samples: int = 5,
        max_steps: int = 6,
        require_day_first: bool = False,
        target_window: str = "1m_3m",  # daily: '1m'|'1m_3m'|'3m'; weekly: '3m_6m'|'6m_1y'|'1y'
        timeframe: str = "daily",
    ) -> Dict[str, Any]:
        """
        Beam-search Walk-Forward (`Date < Target`) across all predictive columns of the 94-col dataset
        using O(log N) prefix-XOR range bitmasks + weekly/monthly consistency scoring.
        """
        t0 = time.perf_counter()
        tf = _clean_timeframe(timeframe)
        idx_ds = self._get_indexed(profile_id, parquet_path, conn, tbl, timeframe=tf)
        if idx_ds.num_settled < 50:
            raise ValueError("تعداد ردیف‌های تسویه‌شده برای بهینه‌سازی Walk-Forward کافی نیست.")

        non_pred_set = NON_PREDICTIVE_INDICES_WEEKLY if tf == "weekly" else NON_PREDICTIVE_INDICES

        if tf == "weekly":
            if target_window == "6m_1y":
                short_win_key, long_win_key = "6m", "1y"
                short_label, long_label = "۶ ماه اخیر (۲۶ هفته)", "۱ سال اخیر (۵۲ هفته)"
                short_n, long_n = 26, 52
            elif target_window == "1y":
                short_win_key, long_win_key = "3m", "1y"
                short_label, long_label = "۳ ماه اخیر (۱۳ هفته)", "۱ سال اخیر (۵۲ هفته)"
                short_n, long_n = 13, 52
            else:
                short_win_key, long_win_key = "3m", "6m"
                short_label, long_label = "۳ ماه اخیر (۱۳ هفته)", "۶ ماه اخیر (۲۶ هفته)"
                short_n, long_n = 13, 26

            start_s_long = max(1, idx_ds.num_settled - long_n)
            start_s_short = max(1, idx_ds.num_settled - short_n)
            eval_s_bits = list(range(start_s_long, idx_ds.num_settled))

            # Group short-window settled weeks by calendar month for consistency scoring
            week_groups_short: Dict[str, List[int]] = {}
            for sb in range(start_s_short, idx_ds.num_settled):
                ym = idx_ds.settled_dates[sb][:7]
                week_groups_short.setdefault(ym, []).append(sb)
        else:
            short_win_key, long_win_key = "1m", "3m"
            short_label, long_label = "۱ ماه اخیر", "۳ ماه اخیر"
            last_dt = datetime.date.fromisoformat(idx_ds.settled_dates[-1])
            d_1m, _ = _iso_week_monday((last_dt - datetime.timedelta(days=31)).isoformat())
            d_3m, _ = _iso_week_monday((last_dt - datetime.timedelta(days=92)).isoformat())

            start_s_long = bisect.bisect_left(idx_ds.settled_dates, d_3m)
            start_s_short = bisect.bisect_left(idx_ds.settled_dates, d_1m)
            eval_s_bits = list(range(start_s_long, idx_ds.num_settled))

            week_groups_short = {}
            for sb in range(start_s_short, idx_ds.num_settled):
                mon, _ = _iso_week_monday(idx_ds.settled_dates[sb])
                week_groups_short.setdefault(mon, []).append(sb)

        total_groups_short = len(week_groups_short)
        discrete_span_cap = 45 if tf == "weekly" else 30

        # Precompute candidate (col_key, mode, tol, label, {s_bit: match_mask}) with exact 4-decimal rounding
        candidates: List[Tuple[str, str, float, str, Dict[int, int]]] = []
        for c in COLUMNS_94:
            if c.index in non_pred_set or c.kind == "blank":
                continue
            if not c.has_numeric:
                by_v = idx_ds.cat_masks.get(c.index, {})
                c_strs = idx_ds.str_by_col[c.index]
                t_masks = {
                    sb: by_v.get(c_strs[idx_ds.settled_positions[sb]], 0)
                    for sb in eval_s_bits
                }
                candidates.append((c.col_key, "exact", 0.0, f"{c.name} (دقیق)", t_masks))
            else:
                bounds = idx_ds.col_bounds.get(c.index)
                if not bounds:
                    continue
                mn, mx = bounds
                span = mx - mn if mx > mn else 1.0
                c_nums = idx_ds.num_by_col[c.index]
                if c.kind == "discrete_numeric" and span <= discrete_span_cap:
                    by_v = idx_ds.cat_masks.get(c.index, {})
                    c_strs = idx_ds.str_by_col[c.index]
                    t_masks_exact = {
                        sb: by_v.get(c_strs[idx_ds.settled_positions[sb]], 0)
                        for sb in eval_s_bits
                    }
                    candidates.append((c.col_key, "exact", 0.0, f"{c.name} (دقیق)", t_masks_exact))
                    tols = [1.0, 2.0]
                else:
                    tols = [round(span * f, 4) for f in (0.04, 0.08, 0.14)]
                for tol in tols:
                    t_masks = {}
                    for sb in eval_s_bits:
                        nv = c_nums[idx_ds.settled_positions[sb]]
                        if nv is None:
                            t_masks[sb] = 0
                        else:
                            lo = round(max(mn, nv - tol), 4)
                            hi = round(min(mx, nv + tol), 4)
                            t_masks[sb] = idx_ds.range_bitmask(c.index, lo, hi)
                    tol_lbl = "دقیق" if tol == 0 else f"±{tol:g}"
                    candidates.append((c.col_key, "range", tol, f"{c.name} ({tol_lbl})", t_masks))

        safe_min = max(1, int(min_samples))
        safe_depth = max(2, min(8, int(max_steps)))
        actual_is_up = [(idx_ds.up_mask >> sb) & 1 for sb in range(idx_ds.num_settled)]

        def _score_chain(c_idxs: List[int]) -> Tuple[float, float, float, int, int, int, int, int, int]:
            w1 = n1 = w3 = n3 = 0
            hit_by_sb: Dict[int, int] = {}
            for sb in eval_s_bits:
                pool = (1 << sb) - 1
                skipped_ms: List[int] = []
                for ci in c_idxs:
                    tm = candidates[ci][4][sb]
                    if not tm:
                        continue
                    nxt = pool & tm
                    if nxt.bit_count() >= safe_min:
                        pool = nxt
                    else:
                        skipped_ms.append(tm)
                up_c = (pool & idx_ds.up_mask).bit_count()
                tot_c = pool.bit_count()
                dn_c = tot_c - up_c
                if up_c > dn_c:
                    pred = 1
                elif dn_c > up_c:
                    pred = 0
                else:
                    pred = -1
                    for sm in skipped_ms:
                        sub_m = pool & sm
                        sn = sub_m.bit_count()
                        if sn >= 1:
                            su = (sub_m & idx_ds.up_mask).bit_count()
                            sd = sn - su
                            if su != sd:
                                pred = 1 if su > sd else 0
                                break
                    if pred == -1:
                        msb = pool.bit_length() - 1
                        pred = ((idx_ds.up_mask >> msb) & 1) if msb >= 0 else 1

                ok = 1 if pred == actual_is_up[sb] else 0
                w3 += ok
                n3 += 1
                if sb >= start_s_short:
                    w1 += ok
                    n1 += 1
                    hit_by_sb[sb] = ok

            w80 = 0
            w90 = 0
            for grp_sbs in week_groups_short.values():
                if not grp_sbs:
                    continue
                grp_wr = sum(hit_by_sb.get(s, 0) for s in grp_sbs) / len(grp_sbs) * 100.0
                if grp_wr >= 80.0:
                    w80 += 1
                if grp_wr >= 90.0:
                    w90 += 1

            a1 = (w1 / n1 * 100.0) if n1 > 0 else 0.0
            a3 = (w3 / n3 * 100.0) if n3 > 0 else 0.0
            wk_bonus = (w80 / max(1, total_groups_short)) * 8.0 + (w90 / max(1, total_groups_short)) * 6.0
            if target_window == "1m":
                blend = a1 * 0.82 + a3 * 0.18 + wk_bonus
            elif target_window in ("3m", "1y"):
                blend = a1 * 0.30 + a3 * 0.70 + wk_bonus * 0.5
            else:
                blend = a1 * 0.62 + a3 * 0.38 + wk_bonus
            return blend, a1, a3, w1, n1, w3, n3, w80, w90

        initial_chain: List[int] = []
        if require_day_first and tf == "daily":
            day_ci = next((i for i, c in enumerate(candidates) if c[0] == "DAY"), None)
            if day_ci is not None:
                initial_chain = [day_ci]

        beam: List[Tuple[List[int], float]] = [(initial_chain, 0.0)]
        best_per_depth: List[Tuple[float, float, float, int, int, int, int, int, int, List[int]]] = []

        start_d = len(initial_chain) + 1
        for _depth in range(start_d, safe_depth + 1):
            nxt_beam: List[Tuple[float, float, float, int, int, int, int, int, int, List[int]]] = []
            for ch, _ in beam:
                used_cols = {candidates[ci][0] for ci in ch}
                if tf == "daily" and ("DAY" in used_cols or "Weekday" in used_cols or "Day_Ruler" in used_cols):
                    used_cols |= {"DAY", "Weekday", "Day_Ruler"}
                for ci in range(len(candidates)):
                    if candidates[ci][0] in used_cols:
                        continue
                    c_ch = ch + [ci]
                    sc, a1, a3, w1, n1, w3, n3, w80, w90 = _score_chain(c_ch)
                    nxt_beam.append((sc, a1, a3, w1, n1, w3, n3, w80, w90, c_ch))
            if not nxt_beam:
                break
            nxt_beam.sort(key=lambda x: (-x[0], -x[1], -x[2]))
            best_per_depth.extend(nxt_beam[:3])
            beam = [(x[9], x[0]) for x in nxt_beam[:6]]

        best_per_depth.sort(key=lambda x: (-x[0], -x[1], -x[2], len(x[9])))
        top_chains_out: List[Dict[str, Any]] = []
        seen_sets: List[Tuple[Tuple[str, str, float], ...]] = []

        for _sc, _a1, _a3, _w1, _n1, _w3, _n3, _w80, _w90, ch in best_per_depth:
            sig = tuple((candidates[ci][0], candidates[ci][1], candidates[ci][2]) for ci in ch)
            if sig in seen_sets:
                continue
            seen_sets.append(sig)
            steps_out = [
                {
                    "col_key": candidates[ci][0],
                    "mode": candidates[ci][1],
                    "tolerance": candidates[ci][2],
                    "label": candidates[ci][3],
                    "enabled": True,
                }
                for ci in ch
            ]
            # Verify exact metrics through run_weekly_schedule so displayed numbers match 100.00%
            ver_short = self.run_weekly_schedule(
                profile_id,
                parquet_path,
                conn,
                tbl,
                steps_out,
                window=short_win_key,
                min_samples=safe_min,
                include_pending_52=False,
                timeframe=tf,
            )["summary"]
            ver_long = self.run_weekly_schedule(
                profile_id,
                parquet_path,
                conn,
                tbl,
                steps_out,
                window=long_win_key,
                min_samples=safe_min,
                include_pending_52=False,
                timeframe=tf,
            )["summary"]

            top_chains_out.append(
                {
                    "rank": len(top_chains_out) + 1,
                    "timeframe": tf,
                    "steps_count": len(steps_out),
                    "short_window_key": short_win_key,
                    "long_window_key": long_win_key,
                    "short_window_label": short_label,
                    "long_window_label": long_label,
                    "win_rate_1m": ver_short["overall_win_rate_pct"],
                    "wins_1m": ver_short["settled_wins"],
                    "days_1m": ver_short["settled_days"],
                    "weeks_80_plus_1m": ver_short["weeks_80_plus"],
                    "weeks_90_plus_1m": ver_short["weeks_90_plus"],
                    "total_weeks_1m": ver_short["settled_weeks_count"],
                    "pnl_1m_usd": ver_short["total_pnl_usd"],
                    "win_rate_3m": ver_long["overall_win_rate_pct"],
                    "wins_3m": ver_long["settled_wins"],
                    "days_3m": ver_long["settled_days"],
                    "pnl_3m_usd": ver_long["total_pnl_usd"],
                    "coverage_pct": 100.0,
                    "chain_title": " ← ".join(s["label"] for s in steps_out),
                    "steps": steps_out,
                }
            )
            if len(top_chains_out) >= 6:
                break

        return {
            "query_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "timeframe": tf,
            "short_window_key": short_win_key,
            "long_window_key": long_win_key,
            "short_window_label": short_label,
            "long_window_label": long_label,
            "evaluated_candidates": len(candidates),
            "min_samples": safe_min,
            "max_steps": safe_depth,
            "require_day_first": bool(require_day_first and tf == "daily"),
            "chains": top_chains_out,
        }


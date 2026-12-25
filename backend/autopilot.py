"""
100% Autonomous 24/7 Background AutoPilot Scheduler & Daily Position Report Journal for BTC-FILTER-PRIORITY.

Zero External Coupling · All 7 Days Active (`Monday..Sunday` including `Saturday` & `Sunday` -> `KXBTCD` / `KXBTCW`) ·
Strict Walk-Forward (`Date < Target` / `Week_End_Date < Target`) · Date-Aware NY Entry Window ·
HTTP 429 & Zero-Ask Market Data Guard · Atomic Persistent Storage on `/app/data`.
"""
from __future__ import annotations

import asyncio
import datetime
import io
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

import httpx
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .engine import DuckDBEngine
from .kalshi_client import (
    DUAL_V1_CANCEL_AFTER_ET,
    DUAL_V1_STRATEGY_ID,
    STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR,
    STRATEGY4_MAX_ASK_CENTS,
    STRATEGY4_MIN_ASK_CENTS,
    KalshiTradingManager,
    build_1700_et_event_ticker,
    compute_kalshi_maker_fee_dollars,
    compute_kalshi_taker_fee_dollars,
    compute_live_p0_board_metrics,
    compute_strategy4_ev_metrics,
    evaluate_strike_on_twins,
    extract_event_ticker_from_market_ticker,
    extract_ny_settlement_date_and_time,
    is_1700_et_settlement_event,
    is_btc_series_ticker,
    is_directional_threshold_market,
    is_forbidden_foreign_client_order_id,
)
from .price_sync import BitcoinPriceSyncManager
from .smart_narrowing import SmartNarrowingEngine
from .storage import StorageManager

NY_TZ = ZoneInfo("America/New_York")

ATR_14D_MIN_USD = 500.0
ATR_14D_MAX_USD = 5000.0
ATR_14D_DEFAULT_USD = 1450.0
ANTI_CHASE_RECOVERY_ATR = 0.45
SMALL_BUDGET_FULL_TRANCHE_USD = 18.0

# Phase 2.5 Native Kalshi P0 Implied Cents Thresholds (`KALSHI_LIVE_LADDER`)
P0_GIFT_BOOST_MIN_CENTS = 18.0
P0_GIFT_BOOST_MAX_CENTS = 38.0
P0_LONDON_PULLBACK_MAX_CENTS = 53.0
P0_NY_DIRECT_MAX_CENTS = 60.0
P0_ANTI_CHASE_LOCK_CENTS = 68.0
P0_ANTI_CHASE_UNLOCK_CENTS = 63.0

CONSENSUS_LEVEL_RANK: Dict[str, int] = {
    "ANY": 0,
    "CONTRARIAN": 0,
    "CAUTIOUS": 1,
    "STRONG": 2,
    "FULL": 3,
}

STATUS_LABELS_FA: Dict[str, str] = {
    "OPEN": "پوزیشن باز (در جریان)",
    "TP_HIT": "نقدشده با حد سود (Auto-TP ✓)",
    "SETTLED_WIN": "تسویه‌شده ۱۷:۰۰ · برنده ✓",
    "SETTLED_LOSS": "تسویه‌شده ۱۷:۰۰ · بازنده ✕",
    "WAITING_FOR_WINDOW": "در انتظار شروع پنجره ورود روز/هفته هدف",
    "WAITING_FOR_EDGE": "در حال رصد استرایک ATM و لیمیت پولبک...",
    "WAITING_PULLBACK_ANTI_CHASE": "مسدود موقت محافظ ضدتعقیب (در انتظار پولبک P₀ ≤ ۶۳¢ / ≤ ۰.۴۵ ATR)",
    "MARKET_DATA_UNAVAILABLE": "داده/مظنه فعال تابلو موقتاً ناموجود (تلاش مجدد در تیک بعد)",
    "SKIPPED_LOW_CONSENSUS": "ردشده (توافق کمتر از حد نصاب)",
    "SKIPPED_NO_EDGE": "ردشده (عدم استرایک معتبر تا پایان پنجره)",
    "SKIPPED_ANTI_CHASE": "ردشده (فرار قیمت بالای ۶۸¢ / ۰.۶۰ ATR بدون پولبک تا ۱۵:۴۵ ET)",
}

# Only terminal / executed outcomes create an idempotency lock (`WAITING_*` & `MARKET_DATA_UNAVAILABLE` NEVER lock)
TERMINAL_LOCKED_STATUSES = {
    "OPEN",
    "TP_HIT",
    "SETTLED_WIN",
    "SETTLED_LOSS",
    "SKIPPED_LOW_CONSENSUS",
    "SKIPPED_NO_EDGE",
    "SKIPPED_ANTI_CHASE",
}

CLOSED_POSITION_STATUSES = {"TP_HIT", "SETTLED_WIN", "SETTLED_LOSS"}
EXECUTED_POSITION_STATUSES = {"OPEN", "TP_HIT", "SETTLED_WIN", "SETTLED_LOSS"}
SKIPPED_POSITION_STATUSES = {"SKIPPED_LOW_CONSENSUS", "SKIPPED_NO_EDGE", "SKIPPED_ANTI_CHASE"}

DEFAULT_AUTOPILOT_CONFIG: Dict[str, Any] = {
    "enabled": False,
    "execution_mode": "DRY_RUN",
    "strategy_mode": DUAL_V1_STRATEGY_ID,
    "daily_enabled": False,
    "weekly_enabled": True,
    "daily_chain_id": "ens_ref3_aligned",
    "weekly_chain_id": "weekly_ens_ref3_aligned",
    "entry_window_start_et": "19:30",
    "entry_window_cutoff_et": "15:45",
    "poll_interval_sec": 60,
    "min_consensus_level": "CAUTIOUS",
    "min_net_edge_cents": 2.0,
    "min_ev_per_dollar": STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR,
    "max_budget_usd": 100.0,
    "daily_max_budget_usd": 50.0,
    "weekly_max_budget_usd": 100.0,
    "consensus_sizing_enabled": True,
    "smart_sizing_enabled": True,
    "anchor_two_tranche_enabled": True,
    "tranche1_weight": 0.60,
    "anti_chase_max_atr": 0.60,
    "gift_boost_atr": 0.25,
    "maker_first_enabled": True,
    "maker_wait_sec": 5.0,
    "auto_tp_enabled": False,
    "auto_sync_sheets": True,
}

_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


def compute_favorable_move_atr(
    predicted_dir: str,
    spot_now: float,
    anchor_p0: float,
    atr_14d: float,
) -> float:
    """
    Normalized directional displacement from daily anchor `$P_0$`:
      `favorable_move_atr = d * (spot_now - anchor_p0) / atr_14d`
    where `d = +1` for `UP` and `d = -1` for `DOWN`, and `atr_14d` is clamped to `[500, 5000]`.
    Negative values mean counter-trend discount; positive values mean price already moved with signal.
    """
    try:
        raw_atr = float(atr_14d if atr_14d is not None else ATR_14D_DEFAULT_USD)
        if math.isnan(raw_atr) or math.isinf(raw_atr) or raw_atr <= 0:
            raw_atr = ATR_14D_DEFAULT_USD
    except (TypeError, ValueError):
        raw_atr = ATR_14D_DEFAULT_USD
    safe_atr = max(ATR_14D_MIN_USD, min(ATR_14D_MAX_USD, raw_atr))
    d_sign = -1.0 if str(predicted_dir or "UP").strip().upper() == "DOWN" else 1.0
    return round(d_sign * (float(spot_now) - float(anchor_p0)) / safe_atr, 4)



def _clean_num(val: Any, default: float = 0.0, digits: int = 2) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return round(f, digits)
    except (TypeError, ValueError):
        return default


def _clean_opt_num(val: Any, digits: int = 2) -> Optional[float]:
    if val is None:
        return None
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return None
        return round(f, digits)
    except (TypeError, ValueError):
        return None


def _parse_hhmm_minutes(val: str, field_label: str) -> Tuple[str, int, int, int]:
    s = str(val or "").strip()
    m = _HHMM_RE.match(s)
    if not m:
        raise ValueError(f"فرمت ساعت '{field_label}' باید به شکل HH:MM (۰۰:۰۰ تا ۲۳:۵۹) باشد.")
    hh, mm = int(m.group(1)), int(m.group(2))
    return f"{hh:02d}:{mm:02d}", hh * 60 + mm, hh, mm


def _build_date_aware_window_et(
    anchor_date_iso: str,
    start_hm: str,
    cutoff_hm: str,
) -> Tuple[datetime.datetime, datetime.datetime]:
    """
    Build full timezone-aware `America/New_York` start and cutoff datetimes for `anchor_date_iso`:
      - Same-day window (`start_hm <= cutoff_hm`, e.g. `00:05..15:45` or `08:35..15:45`):
        both `start_dt` and `cutoff_dt` are anchored on `target_date` (`T`).
      - Overnight two-day window (`start_hm > cutoff_hm`, e.g. `20:00..15:45` or `18:30..15:45`):
        `start_dt` is anchored on `target_date - 1 day` (`T-1` evening) and
        `cutoff_dt` is anchored on `target_date` (`T`).
    """
    _, start_mins, s_hh, s_mm = _parse_hhmm_minutes(start_hm, "start")
    _, cutoff_mins, c_hh, c_mm = _parse_hhmm_minutes(cutoff_hm, "cutoff")
    d_obj = datetime.date.fromisoformat(anchor_date_iso.strip())
    start_date = d_obj - datetime.timedelta(days=1) if start_mins > cutoff_mins else d_obj
    start_dt = datetime.datetime.combine(
        start_date,
        datetime.time(s_hh, s_mm, 0),
        tzinfo=NY_TZ,
    )
    cutoff_dt = datetime.datetime.combine(
        d_obj,
        datetime.time(c_hh, c_mm, 59),
        tzinfo=NY_TZ,
    )
    return start_dt, cutoff_dt


def _format_et_str(dt_val: datetime.datetime) -> str:
    ny = dt_val.astimezone(NY_TZ)
    tz_abbr = ny.tzname() or "ET"
    return f"{ny.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"


def _atomic_write_json(target_path: Path, data: Any) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, target_path)


class AutoPilotScheduler:
    """
    Zero-Click 24/7 Bitcoin Background AutoPilot Scheduler & Unified Daily/Weekly Position Journal.
    """

    def __init__(
        self,
        storage: StorageManager,
        engine: DuckDBEngine,
        smart_engine: SmartNarrowingEngine,
        kalshi_manager: KalshiTradingManager,
        sync_profile_fn: Optional[Callable[[str], Dict[str, Any]]] = None,
        price_sync_manager: Optional[BitcoinPriceSyncManager] = None,
    ) -> None:
        self.storage = storage
        self.engine = engine
        self.smart_engine = smart_engine
        self.kalshi_manager = kalshi_manager
        self.sync_profile_fn = sync_profile_fn
        self.price_sync_manager = price_sync_manager or BitcoinPriceSyncManager(storage=storage)

        self.data_dir = storage.data_dir
        self.config_file = self.data_dir / "autopilot_config.json"
        self.reports_file = self.data_dir / "daily_position_reports.json"
        self.anchors_file = self.data_dir / "daily_anchors.json"

        self._file_lock = threading.RLock()
        self._cycle_thread_lock = threading.RLock()
        self._cycle_async_lock = asyncio.Lock()

        self._bg_task: Optional[asyncio.Task] = None
        self._stop_event: Optional[asyncio.Event] = None
        self._scheduler_running: bool = False

        # Runtime telemetry
        self._last_check_utc: Optional[str] = None
        self._last_check_et: Optional[str] = None
        self._last_cycle_summary: Optional[Dict[str, Any]] = None
        self._last_auto_sync_et_date: Optional[str] = None
        self._last_anchor_telemetry: Optional[Dict[str, Any]] = None
        self._recent_events: List[Dict[str, Any]] = []

        self._ensure_initialized()

    def _ensure_initialized(self) -> None:
        with self._file_lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            kalshi_connected = bool(self.kalshi_manager.get_public_status().get("connected"))
            if not self.config_file.exists():
                init_cfg = {
                    **DEFAULT_AUTOPILOT_CONFIG,
                    "phase2_anchor_tranche_migrated": True,
                    "dual_pullback_v1_migrated": True,
                    "btc_weekly_100_live_v1_migrated": True,
                }
                if kalshi_connected and self.kalshi_manager.auth_file.exists():
                    init_cfg["enabled"] = True
                    init_cfg["execution_mode"] = "LIVE"
                _atomic_write_json(self.config_file, init_cfg)
            else:
                # Non-destructive startup migrations on `/app/data/autopilot_config.json`:
                # Strictly preserves Kalshi API keys, open positions, and `/app/data` journals.
                try:
                    with open(self.config_file, "r", encoding="utf-8") as f:
                        raw_cfg = json.load(f)
                except Exception:
                    raw_cfg = None
                if isinstance(raw_cfg, dict):
                    migrated = dict(raw_cfg)
                    dirty_mig = False
                    if not migrated.get("phase2_anchor_tranche_migrated"):
                        if str(migrated.get("entry_window_start_et") or "").strip() == "00:05":
                            migrated["entry_window_start_et"] = "19:30"
                        if "anchor_two_tranche_enabled" not in migrated:
                            migrated["anchor_two_tranche_enabled"] = True
                        if "tranche1_weight" not in migrated:
                            migrated["tranche1_weight"] = 0.60
                        if "anti_chase_max_atr" not in migrated:
                            migrated["anti_chase_max_atr"] = 0.60
                        if "gift_boost_atr" not in migrated:
                            migrated["gift_boost_atr"] = 0.25
                        migrated["phase2_anchor_tranche_migrated"] = True
                        dirty_mig = True
                    if not migrated.get("dual_pullback_v1_migrated"):
                        migrated["auto_tp_enabled"] = False
                        migrated["strategy_mode"] = DUAL_V1_STRATEGY_ID
                        migrated["dual_pullback_v1_migrated"] = True
                        dirty_mig = True
                    if not migrated.get("btc_weekly_100_live_v1_migrated"):
                        prev_daily_b = _clean_num(migrated.get("daily_max_budget_usd") or migrated.get("max_budget_usd"), 50.0, 2)
                        migrated["daily_enabled"] = False
                        migrated["weekly_enabled"] = True
                        migrated["daily_max_budget_usd"] = max(1.0, prev_daily_b)
                        migrated["weekly_max_budget_usd"] = 100.0
                        migrated["max_budget_usd"] = 100.0
                        migrated["weekly_chain_id"] = "weekly_ens_ref3_aligned"
                        migrated["strategy_mode"] = DUAL_V1_STRATEGY_ID
                        migrated["auto_tp_enabled"] = False
                        migrated["consensus_sizing_enabled"] = True
                        migrated["smart_sizing_enabled"] = True
                        if kalshi_connected:
                            migrated["enabled"] = True
                            migrated["execution_mode"] = "LIVE"
                        migrated["btc_weekly_100_live_v1_migrated"] = True
                        dirty_mig = True
                    if dirty_mig:
                        _atomic_write_json(self.config_file, migrated)
            if not self.reports_file.exists():
                _atomic_write_json(self.reports_file, [])
            if not self.anchors_file.exists():
                _atomic_write_json(self.anchors_file, {})

    def _push_event(
        self,
        level: str,
        message: str,
        now_utc: Optional[datetime.datetime] = None,
        timeframe: Optional[str] = None,
        target_date: Optional[str] = None,
        event_ticker: Optional[str] = None,
    ) -> None:
        dt = now_utc or datetime.datetime.now(datetime.timezone.utc)
        entry = {
            "timestamp_utc": dt.isoformat(),
            "timestamp_et": _format_et_str(dt),
            "level": level,
            "timeframe": timeframe,
            "target_date": target_date,
            "event_ticker": event_ticker,
            "message": message,
        }
        with self._file_lock:
            self._recent_events.insert(0, entry)
            if len(self._recent_events) > 60:
                self._recent_events = self._recent_events[:60]

    # ---- Atomic Config Load / Validate / Save ----
    def get_config(self) -> Dict[str, Any]:
        with self._file_lock:
            raw: Dict[str, Any] = {}
            if self.config_file.exists():
                try:
                    with open(self.config_file, "r", encoding="utf-8") as f:
                        loaded = json.load(f)
                    if isinstance(loaded, dict):
                        raw = loaded
                except Exception:
                    raw = {}
            merged = {**DEFAULT_AUTOPILOT_CONFIG, **raw}
            if "weekly_max_budget_usd" not in raw and "max_budget_usd" in raw:
                merged["weekly_max_budget_usd"] = raw["max_budget_usd"]
            if "daily_max_budget_usd" not in raw and "max_budget_usd" in raw:
                merged["daily_max_budget_usd"] = min(float(raw["max_budget_usd"]), 50.0) if float(raw["max_budget_usd"]) == 100.0 else raw["max_budget_usd"]
            if "smart_sizing_enabled" not in raw and "consensus_sizing_enabled" in raw:
                merged["smart_sizing_enabled"] = bool(raw["consensus_sizing_enabled"])
            elif "consensus_sizing_enabled" not in raw and "smart_sizing_enabled" in raw:
                merged["consensus_sizing_enabled"] = bool(raw["smart_sizing_enabled"])
            return self._normalize_config_dict(merged, enforce_live_key_check=False)

    def _normalize_config_dict(
        self,
        candidate: Dict[str, Any],
        enforce_live_key_check: bool = True,
    ) -> Dict[str, Any]:
        mode_raw = str(candidate.get("execution_mode") or "DRY_RUN").strip().upper().replace("-", "_")
        if mode_raw not in ("DRY_RUN", "LIVE"):
            raise ValueError("حالت اجرای اتوپایلوت باید 'DRY_RUN' یا 'LIVE' باشد.")

        if enforce_live_key_check and mode_raw == "LIVE":
            k_status = self.kalshi_manager.get_public_status()
            if not k_status.get("connected"):
                raise ValueError(
                    "برای فعال‌سازی حالت واقعی (LIVE) در اتوپایلوت بیت‌کوین، ابتدا باید کلید معتبر Kalshi API را در تنظیمات حساب متصل کنید."
                )

        start_hm, start_mins, _, _ = _parse_hhmm_minutes(
            str(candidate.get("entry_window_start_et") or "19:30"),
            "شروع پنجره ورود (ET)",
        )
        cutoff_hm, cutoff_mins, _, _ = _parse_hhmm_minutes(
            str(candidate.get("entry_window_cutoff_et") or "15:45"),
            "پایان پنجره ورود (ET)",
        )
        if start_mins == cutoff_mins:
            raise ValueError(
                f"ساعت شروع و پایان پنجره ورود نمی‌توانند یکسان باشند ({start_hm} ET)."
            )
        if start_mins > cutoff_mins and start_mins < 18 * 60:
            raise ValueError(
                f"در پنجره شبانه روز قبل (T-1 ➔ T)، ساعت شروع ({start_hm} ET) نمی‌تواند زودتر از ساعت بازگشایی قرارداد کالشی (18:00 ET) باشد."
            )

        min_cons = str(candidate.get("min_consensus_level") or "CAUTIOUS").strip().upper()
        if min_cons not in CONSENSUS_LEVEL_RANK or min_cons == "CONTRARIAN":
            raise ValueError(
                "سطح حداقل توافق معتبر نیست (گزینه‌های مجاز: ANY، CAUTIOUS، STRONG، FULL)."
            )

        try:
            poll_sec = int(candidate.get("poll_interval_sec") or 60)
        except (TypeError, ValueError):
            raise ValueError("بازه بررسی اتوپایلوت (ثانیه) باید عدد صحیح معتبر باشد.")
        if poll_sec < 5 or poll_sec > 3600:
            raise ValueError("بازه بررسی اتوپایلوت باید بین ۵ تا ۳۶۰۰ ثانیه باشد.")

        try:
            min_edge = float(
                candidate.get("min_net_edge_cents")
                if candidate.get("min_net_edge_cents") is not None
                else 2.0
            )
        except (TypeError, ValueError):
            raise ValueError("حداقل برتری خالص (Min Net Edge ¢) باید عدد معتبر باشد.")
        if math.isnan(min_edge) or math.isinf(min_edge) or min_edge < 0.0 or min_edge > 95.0:
            raise ValueError("حداقل برتری خالص (Min Net Edge ¢) باید بین ۰ تا ۹۵ سنت باشد.")

        try:
            min_ev = float(
                candidate.get("min_ev_per_dollar")
                if candidate.get("min_ev_per_dollar") is not None
                else STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR
            )
        except (TypeError, ValueError):
            raise ValueError("حداقل بازده هر دلار (Min EV/$) باید عدد معتبر باشد.")
        if math.isnan(min_ev) or math.isinf(min_ev) or min_ev < 0.0 or min_ev > 10.0:
            raise ValueError("حداقل بازده هر دلار (Min EV/$) باید بین ۰ تا ۱۰ باشد.")

        try:
            maker_wait = float(
                candidate.get("maker_wait_sec")
                if candidate.get("maker_wait_sec") is not None
                else 5.0
            )
        except (TypeError, ValueError):
            raise ValueError("زمان انتظار Maker-First (ثانیه) باید عدد معتبر باشد.")
        if math.isnan(maker_wait) or math.isinf(maker_wait) or maker_wait < 0.0 or maker_wait > 5.0:
            raise ValueError("زمان انتظار Maker-First باید بین ۰ تا ۵ ثانیه باشد.")

        try:
            max_budget = float(
                candidate.get("max_budget_usd")
                if candidate.get("max_budget_usd") is not None
                else 100.0
            )
        except (TypeError, ValueError):
            raise ValueError("سقف بودجه دلاری سبد باید عدد معتبر باشد.")
        if math.isnan(max_budget) or math.isinf(max_budget) or max_budget < 1.0 or max_budget > 100000.0:
            raise ValueError("سقف بودجه دلاری سبد باید حداقل ۱ دلار باشد.")

        try:
            daily_max_budget = float(
                candidate.get("daily_max_budget_usd")
                if candidate.get("daily_max_budget_usd") is not None
                else 50.0
            )
        except (TypeError, ValueError):
            raise ValueError("سقف بودجه روزانه (`daily_max_budget_usd`) باید عدد معتبر باشد.")
        if math.isnan(daily_max_budget) or math.isinf(daily_max_budget) or daily_max_budget < 1.0 or daily_max_budget > 100000.0:
            raise ValueError("سقف بودجه روزانه (`daily_max_budget_usd`) باید حداقل ۱ دلار باشد.")

        try:
            weekly_max_budget = float(
                candidate.get("weekly_max_budget_usd")
                if candidate.get("weekly_max_budget_usd") is not None
                else max_budget
            )
        except (TypeError, ValueError):
            raise ValueError("سقف بودجه هفتگی (`weekly_max_budget_usd`) باید عدد معتبر باشد.")
        if math.isnan(weekly_max_budget) or math.isinf(weekly_max_budget) or weekly_max_budget < 1.0 or weekly_max_budget > 100000.0:
            raise ValueError("سقف بودجه هفتگی (`weekly_max_budget_usd`) باید حداقل ۱ دلار باشد.")

        try:
            t1_w = float(
                candidate.get("tranche1_weight")
                if candidate.get("tranche1_weight") is not None
                else 0.60
            )
        except (TypeError, ValueError):
            raise ValueError("وزن قسط اول (`tranche1_weight`) باید عدد معتبر باشد.")
        if math.isnan(t1_w) or math.isinf(t1_w) or t1_w < 0.10 or t1_w > 0.90:
            raise ValueError("وزن قسط اول (`tranche1_weight`) باید بین ۰.۱۰ تا ۰.۹۰ باشد.")

        try:
            anti_chase = float(
                candidate.get("anti_chase_max_atr")
                if candidate.get("anti_chase_max_atr") is not None
                else 0.60
            )
        except (TypeError, ValueError):
            raise ValueError("سقف محافظ ضدتعقیب (`anti_chase_max_atr`) باید عدد معتبر باشد.")
        if math.isnan(anti_chase) or math.isinf(anti_chase) or anti_chase < 0.10 or anti_chase > 5.0:
            raise ValueError("سقف محافظ ضدتعقیب (`anti_chase_max_atr`) باید بین ۰.۱۰ تا ۵.۰۰ باشد.")

        try:
            gift_atr = float(
                candidate.get("gift_boost_atr")
                if candidate.get("gift_boost_atr") is not None
                else 0.25
            )
        except (TypeError, ValueError):
            raise ValueError("آستانه جهش هدیه (`gift_boost_atr`) باید عدد معتبر باشد.")
        if math.isnan(gift_atr) or math.isinf(gift_atr) or gift_atr < 0.05 or gift_atr > 5.0:
            raise ValueError("آستانه جهش هدیه (`gift_boost_atr`) باید بین ۰.۰۵ تا ۵.۰۰ باشد.")

        strat_raw = str(candidate.get("strategy_mode") or DUAL_V1_STRATEGY_ID).strip().upper()
        if strat_raw not in (DUAL_V1_STRATEGY_ID, "LEGACY_STRATEGY4_2TRANCHE"):
            raise ValueError(
                f"نوع استراتژی اتوپایلوت نامعتبر است ({strat_raw})؛ گزینه‌های مجاز: {DUAL_V1_STRATEGY_ID}."
            )

        daily_cid = str(candidate.get("daily_chain_id") or "ens_ref3_aligned").strip() or "ens_ref3_aligned"
        weekly_cid = (
            str(candidate.get("weekly_chain_id") or "weekly_ens_ref3_aligned").strip()
            or "weekly_ens_ref3_aligned"
        )
        smart_sz = bool(
            candidate.get(
                "consensus_sizing_enabled",
                candidate.get("smart_sizing_enabled", True),
            )
        )
        two_tranche = bool(candidate.get("anchor_two_tranche_enabled", True))
        raw_auto_tp = bool(candidate.get("auto_tp_enabled", False))
        eff_auto_tp = False if strat_raw == DUAL_V1_STRATEGY_ID else raw_auto_tp

        return {
            "enabled": bool(candidate.get("enabled", False)),
            "execution_mode": mode_raw,
            "strategy_mode": strat_raw,
            "daily_enabled": bool(candidate.get("daily_enabled", False)),
            "weekly_enabled": bool(candidate.get("weekly_enabled", True)),
            "daily_chain_id": daily_cid,
            "weekly_chain_id": weekly_cid,
            "entry_window_start_et": start_hm,
            "entry_window_cutoff_et": cutoff_hm,
            "poll_interval_sec": poll_sec,
            "min_consensus_level": min_cons,
            "min_net_edge_cents": round(min_edge, 2),
            "min_ev_per_dollar": round(min_ev, 4),
            "max_budget_usd": round(max_budget, 2),
            "daily_max_budget_usd": round(daily_max_budget, 2),
            "weekly_max_budget_usd": round(weekly_max_budget, 2),
            "consensus_sizing_enabled": smart_sz,
            "smart_sizing_enabled": smart_sz,
            "anchor_two_tranche_enabled": two_tranche,
            "tranche1_weight": round(t1_w, 4),
            "anti_chase_max_atr": round(anti_chase, 4),
            "gift_boost_atr": round(gift_atr, 4),
            "maker_first_enabled": bool(candidate.get("maker_first_enabled", True)),
            "maker_wait_sec": round(maker_wait, 2),
            "auto_tp_enabled": eff_auto_tp,
            "auto_sync_sheets": bool(candidate.get("auto_sync_sheets", True)),
        }

    def save_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        with self._file_lock:
            current = self.get_config()
            clean_updates = {k: v for k, v in updates.items() if v is not None}
            if "weekly_max_budget_usd" in clean_updates and "max_budget_usd" not in clean_updates:
                clean_updates["max_budget_usd"] = clean_updates["weekly_max_budget_usd"]
            elif "max_budget_usd" in clean_updates:
                if "weekly_max_budget_usd" not in clean_updates:
                    clean_updates["weekly_max_budget_usd"] = clean_updates["max_budget_usd"]
                if "daily_max_budget_usd" not in clean_updates:
                    clean_updates["daily_max_budget_usd"] = clean_updates["max_budget_usd"]
            if "smart_sizing_enabled" in clean_updates and "consensus_sizing_enabled" not in clean_updates:
                clean_updates["consensus_sizing_enabled"] = bool(clean_updates["smart_sizing_enabled"])
            elif "consensus_sizing_enabled" in clean_updates and "smart_sizing_enabled" not in clean_updates:
                clean_updates["smart_sizing_enabled"] = bool(clean_updates["consensus_sizing_enabled"])
            merged = {**current, **clean_updates}
            validated = self._normalize_config_dict(merged, enforce_live_key_check=True)
            _atomic_write_json(
                self.config_file,
                {
                    **validated,
                    "phase2_anchor_tranche_migrated": True,
                    "dual_pullback_v1_migrated": True,
                    "btc_weekly_100_live_v1_migrated": True,
                },
            )
            state_txt = f"روشن ({validated['execution_mode']})" if validated["enabled"] else "خاموش"
            horiz_txt = (
                f"DAILY={'ON' if validated['daily_enabled'] else 'OFF'}(${validated['daily_max_budget_usd']:.0f}) · "
                f"WEEKLY={'ON' if validated['weekly_enabled'] else 'OFF'}(${validated['weekly_max_budget_usd']:.0f})"
            )
            if validated["strategy_mode"] == DUAL_V1_STRATEGY_ID:
                tr_txt = "🎯 دو پوزیشنی ATM (~50¢) + لیمیت پولبک (انقضا 11:30 ET · بدون TP)"
            else:
                tr_txt = (
                    f"۲قسطی ({int(round(validated['tranche1_weight']*100))}/{int(round((1-validated['tranche1_weight'])*100))} · AntiChase≤{validated['anti_chase_max_atr']:.2f}ATR)"
                    if validated["anchor_two_tranche_enabled"]
                    else "تک‌قسطی ۱۰۰٪"
                )
            self._push_event(
                "INFO",
                f"تنظیمات اتوپایلوت ۲۴/۷ بیت‌کوین ذخیره شد: وضعیت={state_txt} · {horiz_txt} · پنجره={validated['entry_window_start_et']}..{validated['entry_window_cutoff_et']} ET · {tr_txt}.",
            )
            return validated

    # ---- Daily Anchor `$P_0$` (`/app/data/daily_anchors.json`) & Local 14-Day ATR ----
    def _load_daily_anchors(self) -> Dict[str, Dict[str, Any]]:
        with self._file_lock:
            if not self.anchors_file.exists():
                return {}
            try:
                with open(self.anchors_file, "r", encoding="utf-8") as f:
                    obj = json.load(f)
                return obj if isinstance(obj, dict) else {}
            except Exception:
                return {}

    def _save_daily_anchors(self, anchors: Dict[str, Dict[str, Any]]) -> None:
        with self._file_lock:
            _atomic_write_json(self.anchors_file, anchors)

    def compute_atr_14d(
        self,
        profile_id: str,
        pq_path: Path,
        target_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Compute 14-day mean absolute daily price change (`atr_14d`) strictly from the last 14
        settled daily rows (`Date < target_date` when `target_date` is provided) of the local
        Parquet dataset, clamped to `[500.0, 5000.0]` USD with safe default `1450.0` USD.
        """
        try:
            cache = self.smart_engine._get_indexed(profile_id, pq_path, timeframe="daily")
            abs_changes: List[float] = []
            for s_bit in range(cache.num_settled - 1, -1, -1):
                s_dt = cache.settled_dates[s_bit]
                if target_date and s_dt >= target_date:
                    continue
                op_v = cache.settled_opens[s_bit]
                cl_v = cache.settled_closes[s_bit]
                ch_v = cache.settled_price_changes[s_bit]
                cand_abs: Optional[float] = None
                if ch_v is not None and not (math.isnan(ch_v) or math.isinf(ch_v)) and abs(float(ch_v)) > 0.0:
                    cand_abs = abs(float(ch_v))
                elif (
                    op_v is not None
                    and cl_v is not None
                    and not (math.isnan(op_v) or math.isnan(cl_v) or math.isinf(op_v) or math.isinf(cl_v))
                ):
                    cand_abs = abs(float(cl_v) - float(op_v))
                if cand_abs is not None and cand_abs > 0.0:
                    abs_changes.append(cand_abs)
                    if len(abs_changes) >= 14:
                        break
            if not abs_changes:
                return {
                    "atr_14d": ATR_14D_DEFAULT_USD,
                    "raw_atr_14d": ATR_14D_DEFAULT_USD,
                    "samples_used": 0,
                    "is_default_fallback": True,
                }
            raw_mean = sum(abs_changes) / float(len(abs_changes))
            if math.isnan(raw_mean) or math.isinf(raw_mean) or raw_mean <= 0.0:
                return {
                    "atr_14d": ATR_14D_DEFAULT_USD,
                    "raw_atr_14d": ATR_14D_DEFAULT_USD,
                    "samples_used": 0,
                    "is_default_fallback": True,
                }
            clamped = round(max(ATR_14D_MIN_USD, min(ATR_14D_MAX_USD, raw_mean)), 2)
            return {
                "atr_14d": clamped,
                "raw_atr_14d": round(raw_mean, 2),
                "samples_used": len(abs_changes),
                "is_default_fallback": False,
            }
        except Exception:
            return {
                "atr_14d": ATR_14D_DEFAULT_USD,
                "raw_atr_14d": ATR_14D_DEFAULT_USD,
                "samples_used": 0,
                "is_default_fallback": True,
            }

    def _fetch_1700_et_opening_candle_btc_price(
        self,
        dt_1700_et: datetime.datetime,
    ) -> Optional[float]:
        """
        Attempt a strict `3.0s` timeout read-only fetch of the `17:00 ET` `T-1` BTC/USD 1-hour
        opening candle when the server starts mid-day without a saved `anchor_price_p0`.
        Never raises; returns `None` on timeout, offline, or test environment so caller cleanly
        falls back to `FALLBACK_LIVE_ATM`.
        """
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return None
        try:
            start_utc = dt_1700_et.astimezone(datetime.timezone.utc).replace(minute=0, second=0, microsecond=0)
            end_utc = start_utc + datetime.timedelta(hours=1)
            resp = httpx.get(
                "https://api.exchange.coinbase.com/products/BTC-USD/candles",
                params={
                    "start": start_utc.isoformat(),
                    "end": end_utc.isoformat(),
                    "granularity": 3600,
                },
                headers={"Accept": "application/json", "User-Agent": "BTC-FILTER-PRIORITY/2.0"},
                timeout=3.0,
            )
            if resp.status_code != 200:
                return None
            rows = resp.json()
            if not isinstance(rows, list) or not rows:
                return None
            target_epoch = int(start_utc.timestamp())
            chosen = next(
                (r for r in rows if isinstance(r, list) and len(r) >= 4 and int(r[0]) == target_epoch),
                rows[-1] if isinstance(rows[-1], list) and len(rows[-1]) >= 4 else None,
            )
            if chosen is None:
                return None
            # Coinbase candle schema: `[time, low, high, open, close, volume]`
            open_p = float(chosen[3])
            if math.isnan(open_p) or math.isinf(open_p) or open_p <= 100.0:
                return None
            return round(open_p, 2)
        except Exception:
            return None

    def _estimate_event_live_spot(
        self,
        open_ev: Dict[str, Any],
        event_ticker: str,
        series_ticker: str,
    ) -> Optional[float]:
        mkts = list(open_ev.get("markets") or [])
        est = self.kalshi_manager._estimate_implied_spot_from_markets(mkts)
        if est is not None and est > 0:
            return round(float(est), 2)
        try:
            det = self.kalshi_manager._cached_public_get(
                cache_key=f"event_detail:{event_ticker}",
                endpoint_path=f"/events/{event_ticker}",
                force_refresh=False,
            )
            raw_m = (det.get("markets") or (det.get("event") or {}).get("markets") or []) if isinstance(det, dict) else []
            norm_m = [
                self.kalshi_manager._normalize_market_dict(m, series_ticker=series_ticker)
                for m in raw_m
                if is_1700_et_settlement_event(m, event_ticker=event_ticker)
            ]
            est2 = self.kalshi_manager._estimate_implied_spot_from_markets(
                [m for m in norm_m if m.get("is_tradable")]
            )
            if est2 is not None and est2 > 0:
                return round(float(est2), 2)
        except Exception:
            pass
        try:
            m_res = self.kalshi_manager._cached_public_get(
                cache_key=f"markets:{event_ticker}",
                endpoint_path="/markets",
                params={"event_ticker": event_ticker, "limit": 200},
                force_refresh=False,
            )
            raw_m2 = (m_res.get("markets") or []) if isinstance(m_res, dict) else []
            norm_m2 = [
                self.kalshi_manager._normalize_market_dict(m, series_ticker=series_ticker)
                for m in raw_m2
                if is_1700_et_settlement_event(m, event_ticker=event_ticker)
            ]
            est3 = self.kalshi_manager._estimate_implied_spot_from_markets(
                [m for m in norm_m2 if m.get("is_tradable")]
            )
            if est3 is not None and est3 > 0:
                return round(float(est3), 2)
        except Exception:
            pass
        return None

    @staticmethod
    def _extract_anchor_strike_fields(
        markets: Sequence[Dict[str, Any]],
        anchor_p0: float,
        predicted_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        eff_dir = str(predicted_dir or "UP").strip().upper()
        if eff_dir not in ("UP", "DOWN"):
            eff_dir = "UP"
        metrics = compute_live_p0_board_metrics(
            markets=markets or [],
            anchor_price_p0=anchor_p0,
            predicted_dir=eff_dir,
        )
        tkr = metrics.get("nearest_anchor_ticker")
        st_val = metrics.get("nearest_anchor_strike_val")
        yes_ask = metrics.get("nearest_anchor_yes_ask_cents")
        no_ask = metrics.get("nearest_anchor_no_ask_cents")
        dir_ask = metrics.get("nearest_anchor_dir_ask_cents")
        return {
            "anchor_ticker": tkr,
            "anchor_strike_val": st_val,
            "anchor_initial_ask_cents": dir_ask if predicted_dir else (yes_ask if yes_ask is not None else dir_ask),
            "anchor_initial_yes_ask_cents": yes_ask,
            "anchor_initial_no_ask_cents": no_ask,
            "anchor_initial_dir": eff_dir if predicted_dir else None,
        }

    def _resolve_or_lock_daily_anchor(
        self,
        *,
        target_date: str,
        event_ticker: str,
        series_ticker: str,
        open_ev: Dict[str, Any],
        dt_now: datetime.datetime,
        live_spot_override: Optional[float] = None,
        markets_override: Optional[Sequence[Dict[str, Any]]] = None,
        predicted_dir: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        """
        Resolve or atomically persist the fixed daily reference anchor `anchor_price_p0`
        and nearest `T`-strike (`anchor_ticker`, `anchor_strike_val`, `anchor_initial_ask_cents`)
        for `target_date` (`KXBTCD`) in `/app/data/daily_anchors.json`:
          - Once recorded for `target_date`, `anchor_price_p0` NEVER changes.
          - If an existing record already has `anchor_price_p0` without `anchor_ticker`,
            auto-attaches the nearest `T`-strike without altering `anchor_price_p0`.
          - From `17:05 ET` onward on `T-1` (`<= 20:30 ET T-1`), records live ATM (`EVENING_1705_LIVE_ATM`).
          - Mid-day cold boot (`> 20:30 ET T-1`) attempts `_fetch_1700_et_opening_candle_btc_price`
            (`3.0s` timeout -> `CANDLE_1700_T_MINUS_1`), falling back cleanly to `FALLBACK_LIVE_ATM`.
        """
        avail_markets = list(markets_override) if markets_override is not None else list(open_ev.get("markets") or [])

        with self._file_lock:
            existing_anchors = self._load_daily_anchors()
            saved = existing_anchors.get(target_date)
            if isinstance(saved, dict) and _clean_num(saved.get("anchor_price_p0"), 0.0, 2) > 0.0:
                saved_copy = dict(saved)
                fixed_p0 = float(saved_copy["anchor_price_p0"])
                need_ticker_backfill = not str(saved_copy.get("anchor_ticker") or "").strip()
                need_dir_ask_align = (
                    predicted_dir in ("UP", "DOWN")
                    and saved_copy.get("anchor_initial_dir") != predicted_dir
                )
                if (need_ticker_backfill or need_dir_ask_align) and avail_markets:
                    extra_meta = self._extract_anchor_strike_fields(
                        markets=avail_markets,
                        anchor_p0=fixed_p0,
                        predicted_dir=predicted_dir,
                    )
                    updated_flag = False
                    if need_ticker_backfill and extra_meta.get("anchor_ticker"):
                        saved_copy["anchor_ticker"] = extra_meta["anchor_ticker"]
                        saved_copy["anchor_strike_val"] = extra_meta["anchor_strike_val"]
                        saved_copy["anchor_initial_yes_ask_cents"] = extra_meta["anchor_initial_yes_ask_cents"]
                        saved_copy["anchor_initial_no_ask_cents"] = extra_meta["anchor_initial_no_ask_cents"]
                        saved_copy["anchor_initial_ask_cents"] = extra_meta["anchor_initial_ask_cents"]
                        saved_copy["anchor_initial_dir"] = extra_meta["anchor_initial_dir"]
                        updated_flag = True
                    elif need_dir_ask_align:
                        dir_key = (
                            "anchor_initial_no_ask_cents"
                            if predicted_dir == "DOWN"
                            else "anchor_initial_yes_ask_cents"
                        )
                        stored_side_ask = saved_copy.get(dir_key)
                        if stored_side_ask is not None:
                            saved_copy["anchor_initial_ask_cents"] = stored_side_ask
                            saved_copy["anchor_initial_dir"] = predicted_dir
                            updated_flag = True
                        elif saved_copy.get("anchor_initial_ask_cents") is None and extra_meta.get("anchor_initial_ask_cents") is not None:
                            saved_copy["anchor_initial_ask_cents"] = extra_meta["anchor_initial_ask_cents"]
                            saved_copy["anchor_initial_dir"] = predicted_dir
                            updated_flag = True
                    if updated_flag and saved_copy.get("persisted", True):
                        # Strictly preserve original `anchor_price_p0` unchanged!
                        saved_copy["anchor_price_p0"] = fixed_p0
                        existing_anchors[target_date] = saved_copy
                        self._save_daily_anchors(existing_anchors)
                return saved_copy

        live_spot = (
            round(float(live_spot_override), 2)
            if (live_spot_override is not None and live_spot_override > 0)
            else self._estimate_event_live_spot(open_ev, event_ticker, series_ticker)
        )

        try:
            d_target = datetime.date.fromisoformat(target_date.strip())
        except ValueError:
            return None

        t_minus_1 = d_target - datetime.timedelta(days=1)
        evening_1705_dt = datetime.datetime.combine(t_minus_1, datetime.time(17, 5, 0), tzinfo=NY_TZ)
        t_minus_1_1700_dt = datetime.datetime.combine(t_minus_1, datetime.time(17, 0, 0), tzinfo=NY_TZ)
        evening_fresh_cutoff_dt = datetime.datetime.combine(t_minus_1, datetime.time(20, 30, 0), tzinfo=NY_TZ)
        now_et_dt = dt_now.astimezone(NY_TZ)

        if now_et_dt < evening_1705_dt:
            if live_spot is not None and live_spot > 0:
                strike_meta_pre = self._extract_anchor_strike_fields(
                    markets=avail_markets,
                    anchor_p0=live_spot,
                    predicted_dir=predicted_dir,
                )
                return {
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "anchor_price_p0": live_spot,
                    "anchor_source": "PRE_1705_TRANSIENT",
                    **strike_meta_pre,
                    "recorded_at_utc": dt_now.isoformat(),
                    "recorded_at_et": _format_et_str(dt_now),
                    "persisted": False,
                }
            return None

        anchor_p0: Optional[float] = None
        anchor_src = "EVENING_1705_LIVE_ATM"
        if now_et_dt <= evening_fresh_cutoff_dt:
            if live_spot is not None and live_spot > 0:
                anchor_p0 = live_spot
                anchor_src = "EVENING_1705_LIVE_ATM"
        else:
            candle_open = self._fetch_1700_et_opening_candle_btc_price(t_minus_1_1700_dt)
            if candle_open is not None and candle_open > 0:
                anchor_p0 = round(float(candle_open), 2)
                anchor_src = "CANDLE_1700_T_MINUS_1"
            elif live_spot is not None and live_spot > 0:
                anchor_p0 = live_spot
                anchor_src = "FALLBACK_LIVE_ATM"

        if anchor_p0 is None or anchor_p0 <= 0:
            return None

        clean_p0 = round(float(anchor_p0), 2)
        strike_meta = self._extract_anchor_strike_fields(
            markets=avail_markets,
            anchor_p0=clean_p0,
            predicted_dir=predicted_dir,
        )
        rec = {
            "target_date": target_date,
            "event_ticker": event_ticker,
            "anchor_price_p0": clean_p0,
            "anchor_source": anchor_src,
            **strike_meta,
            "recorded_at_utc": dt_now.isoformat(),
            "recorded_at_et": _format_et_str(dt_now),
            "persisted": True,
        }
        with self._file_lock:
            anchors_now = self._load_daily_anchors()
            prev = anchors_now.get(target_date)
            if isinstance(prev, dict) and _clean_num(prev.get("anchor_price_p0"), 0.0, 2) > 0.0:
                return dict(prev)
            anchors_now[target_date] = rec
            self._save_daily_anchors(anchors_now)
        tkr_note = f" · استرایک لنگر={rec['anchor_ticker']}" if rec.get("anchor_ticker") else ""
        self._push_event(
            "INFO",
            f"لنگر مرجع روزانه P₀ برای {target_date} ({event_ticker}) ثبت و قفل شد: ${rec['anchor_price_p0']:,.2f} ({anchor_src}{tkr_note}).",
            now_utc=dt_now,
            timeframe="daily",
            target_date=target_date,
            event_ticker=event_ticker,
        )
        return dict(rec)

    @staticmethod
    def _matches_cycle_key(rep: Dict[str, Any], cycle_key: str) -> bool:
        if rep.get("source") != "AUTOPILOT":
            return False
        if str(rep.get("cycle_key") or "") == cycle_key:
            return True
        ik = str(rep.get("idempotency_key") or "")
        return ik == cycle_key or ik == f"{cycle_key}:T2"

    @classmethod
    def _resolve_cycle_tranche_state(
        cls,
        reports: List[Dict[str, Any]],
        cycle_key: str,
        two_tranche_active: bool,
        strategy_mode: str = DUAL_V1_STRATEGY_ID,
        target_date: Optional[str] = None,
        timeframe: str = "daily",
        exec_mode: str = "DRY_RUN",
    ) -> Dict[str, Any]:
        """
        Anti-Duplicate Cycle State Machine for `(timeframe, target_date, event_ticker, execution_mode)`:
          - Under `DUAL_ATM_PULLBACK_V1` (default production strategy):
              * CRITICAL `2026-12-22` Lock: ANY existing non-deleted record in `daily_position_reports.json`
                for `target_date == '2026-12-22'` (even if `tranche_stage == 'TRANCHE_1_OPEN'` from the previous
                multi-tranche version, or `MANUAL` / legacy `WAITING_*`) is strictly locked as `CYCLE_COMPLETE`
                so zero duplicate buy orders can fire on `2026-12-22`.
              * Any executed record (`status in EXECUTED_POSITION_STATUSES`) closes the day cycle immediately (`CYCLE_COMPLETE`).
          - Under `LEGACY_STRATEGY4_2TRANCHE` (historical regression fallback):
              * Legacy records WITHOUT `tranche_stage` resolve to `CYCLE_COMPLETE`.
              * Single executed Tranche 1 with `tranche_stage == "TRANCHE_1_OPEN"` resolves to `TRANCHE_1_OPEN`.
        """
        is_dual_v1 = str(strategy_mode or DUAL_V1_STRATEGY_ID).strip().upper() == DUAL_V1_STRATEGY_ID
        parts = cycle_key.split(":")
        eff_tf = (timeframe or (parts[0] if len(parts) >= 1 else "daily")).strip().lower()
        eff_tdate = (target_date or (parts[1] if len(parts) >= 2 else "")).strip()
        eff_mode = (exec_mode or (parts[-1] if len(parts) >= 4 else "DRY_RUN")).strip().upper()

        if is_dual_v1 and eff_tdate == "2026-12-22":
            for r_22 in reports:
                if str(r_22.get("target_date") or "").strip() != "2026-12-22":
                    continue
                if str(r_22.get("timeframe") or "daily").strip().lower() != eff_tf:
                    continue
                if str(r_22.get("execution_mode") or "").strip().upper() != eff_mode:
                    continue
                if ":reset-" in str(r_22.get("idempotency_key") or ""):
                    continue
                # Allow ONLY an unlocked WAITING_FOR_EDGE record created by DUAL_ATM_PULLBACK_V1 itself to retry
                if (
                    str(r_22.get("strategy_version") or "") == DUAL_V1_STRATEGY_ID
                    and str(r_22.get("status") or "") == "WAITING_FOR_EDGE"
                    and not r_22.get("is_locked_final")
                ):
                    continue
                return {
                    "state": "CYCLE_COMPLETE",
                    "primary_report": r_22,
                    "t1_report": r_22,
                    "t2_report": None,
                    "waiting_report": None,
                    "reason": "LOCKED_2026_12_22_NO_DUPLICATE",
                }

        matching = [r for r in reports if cls._matches_cycle_key(r, cycle_key)]
        terminal_skipped = next(
            (
                r
                for r in matching
                if r.get("status") in SKIPPED_POSITION_STATUSES and r.get("is_locked_final")
            ),
            None,
        )
        if terminal_skipped is not None:
            return {
                "state": "CYCLE_COMPLETE",
                "primary_report": terminal_skipped,
                "t1_report": None,
                "t2_report": None,
                "waiting_report": None,
                "reason": str(terminal_skipped.get("status") or "SKIPPED_FINAL"),
            }

        exec_reps = [r for r in matching if r.get("status") in EXECUTED_POSITION_STATUSES]
        if is_dual_v1 and len(exec_reps) >= 1:
            rep0 = exec_reps[0]
            return {
                "state": "CYCLE_COMPLETE",
                "primary_report": rep0,
                "t1_report": rep0,
                "t2_report": None,
                "waiting_report": None,
                "reason": str(rep0.get("tranche_stage") or "DUAL_V1_CYCLE_COMPLETE"),
            }

        if len(exec_reps) >= 2:
            t1_r = next((r for r in exec_reps if int(r.get("tranche_number") or 1) == 1), exec_reps[-1])
            t2_r = next((r for r in exec_reps if int(r.get("tranche_number") or 0) == 2), exec_reps[0])
            return {
                "state": "CYCLE_COMPLETE",
                "primary_report": t2_r,
                "t1_report": t1_r,
                "t2_report": t2_r,
                "waiting_report": None,
                "reason": "TWO_TRANCHES_COMPLETE",
            }

        if len(exec_reps) == 1:
            rep1 = exec_reps[0]
            raw_stage = str(rep1.get("tranche_stage") or "").strip().upper()
            # Backward-compatibility lock: missing `tranche_stage` => `CYCLE_COMPLETE`!
            if (
                not two_tranche_active
                or raw_stage == ""
                or raw_stage
                in (
                    "CYCLE_COMPLETE",
                    "T1_FULL",
                    "T2_EXECUTED",
                    "T2_SKIPPED_ANTI_CHASE",
                    "T2_SKIPPED_NO_EDGE",
                    "T2_SKIPPED_CUTOFF",
                )
            ):
                return {
                    "state": "CYCLE_COMPLETE",
                    "primary_report": rep1,
                    "t1_report": rep1,
                    "t2_report": None,
                    "waiting_report": None,
                    "reason": raw_stage or "LEGACY_RECORD_CYCLE_COMPLETE",
                }
            if raw_stage == "TRANCHE_1_OPEN":
                return {
                    "state": "TRANCHE_1_OPEN",
                    "primary_report": rep1,
                    "t1_report": rep1,
                    "t2_report": None,
                    "waiting_report": None,
                    "reason": "TRANCHE_1_OPEN",
                }
            return {
                "state": "CYCLE_COMPLETE",
                "primary_report": rep1,
                "t1_report": rep1,
                "t2_report": None,
                "waiting_report": None,
                "reason": raw_stage,
            }

        waiting_rep = next(
            (
                r
                for r in matching
                if r.get("status") in ("WAITING_FOR_EDGE", "WAITING_PULLBACK_ANTI_CHASE")
                and not r.get("is_locked_final")
            ),
            None,
        )
        return {
            "state": "NO_POSITION",
            "primary_report": None,
            "t1_report": None,
            "t2_report": None,
            "waiting_report": waiting_rep,
            "reason": "NO_POSITION",
        }

    # ---- Atomic Reports Load / Save / Delete ----
    def _load_reports(self) -> List[Dict[str, Any]]:
        with self._file_lock:
            if not self.reports_file.exists():
                return []
            try:
                with open(self.reports_file, "r", encoding="utf-8") as f:
                    items = json.load(f)
                return items if isinstance(items, list) else []
            except Exception:
                return []

    def _save_reports(self, items: List[Dict[str, Any]]) -> None:
        with self._file_lock:
            _atomic_write_json(self.reports_file, items)

    def _cancel_linked_dry_run_orders(self, rep: Dict[str, Any]) -> int:
        """
        When a `DRY_RUN` report is deleted or its lock is reset, mark any still-open `paper-...`
        orders belonging to that report as `canceled` so `KalshiTradingManager.check_existing_event_position`
        and paper bankroll are freed consistently alongside the AutoPilot idempotency key.
        """
        if str(rep.get("execution_mode") or "").upper() != "DRY_RUN":
            return 0
        order_ids = {
            str(lg.get("order_id") or "")
            for lg in (rep.get("legs") or [])
            if str(lg.get("order_id") or "").startswith("paper-")
        }
        if not order_ids:
            return 0
        trades = self.kalshi_manager._load_paper_trades()
        canceled_cnt = 0
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for tr in trades:
            if str(tr.get("order_id") or "") in order_ids and tr.get("status") in ("open", "resting"):
                tr["status"] = "canceled"
                tr["canceled_at"] = now_iso
                canceled_cnt += 1
        if canceled_cnt > 0:
            self.kalshi_manager._save_paper_trades(trades)
        return canceled_cnt

    def delete_report(self, report_id: str) -> Dict[str, Any]:
        """
        Delete a report record and release its idempotency lock ONLY for `SKIPPED_*`, `WAITING_*`,
        `MARKET_DATA_UNAVAILABLE`, or test `DRY_RUN` records.
        Executed `LIVE` records are strictly protected for financial audit integrity (`HTTP 400`).
        """
        clean_id = (report_id or "").strip()
        if not clean_id:
            raise ValueError("شناسه گزارش (`report_id`) الزامی است.")

        with self._cycle_thread_lock:
            with self._file_lock:
                reports = self._load_reports()
                idx_found = next(
                    (i for i, r in enumerate(reports) if str(r.get("report_id") or "") == clean_id),
                    None,
                )
                if idx_found is None:
                    raise KeyError(f"گزارش پوزیشن با شناسه '{clean_id}' یافت نشد.")

                target_rep = reports[idx_found]
                exec_mode = str(target_rep.get("execution_mode") or "DRY_RUN").upper()
                st = str(target_rep.get("status") or "").upper()
                is_non_executed_status = (
                    st.startswith("SKIPPED_")
                    or st.startswith("WAITING_")
                    or st == "MARKET_DATA_UNAVAILABLE"
                )
                is_dry_run = exec_mode == "DRY_RUN"

                if not (is_non_executed_status or is_dry_run):
                    raise ValueError(
                        "حذف گزارش پوزیشن‌های اجراشده در حالت واقعی (LIVE) برای حفظ حسابرسی مالی مجاز نیست. "
                        "فقط رکوردهای ردشده (SKIPPED)، در انتظار (WAITING) یا آزمایشی (DRY-RUN) قابل حذف و ریست قفل هستند."
                    )

                canceled_paper = self._cancel_linked_dry_run_orders(target_rep)
                removed = reports.pop(idx_found)
                parent_id = removed.get("parent_report_id")
                if is_dry_run and parent_id:
                    for r_other in reports:
                        if str(r_other.get("report_id") or "") == str(parent_id):
                            if str(r_other.get("linked_tranche2_report_id") or "") == clean_id:
                                r_other["linked_tranche2_report_id"] = None
                                if r_other.get("status") in EXECUTED_POSITION_STATUSES:
                                    r_other["tranche_stage"] = "TRANCHE_1_OPEN"
                self._save_reports(reports)

        idem_released = removed.get("idempotency_key")
        self._push_event(
            "INFO",
            f"گزارش {clean_id} ({removed.get('event_ticker')} · {removed.get('status')}) حذف و قفل ضدتکرار آزاد شد.",
            timeframe=removed.get("timeframe"),
            target_date=removed.get("target_date"),
            event_ticker=removed.get("event_ticker"),
        )
        queried = self.query_daily_reports()
        return {
            "deleted_report_id": clean_id,
            "deleted_status": st,
            "deleted_execution_mode": exec_mode,
            "released_idempotency_key": idem_released,
            "canceled_paper_orders": canceled_paper,
            "kpi_summary": queried["kpi_summary"],
            "message": f"رکورد {clean_id} حذف شد و قفل ضدتکرار رویداد {removed.get('event_ticker') or ''} آزاد گردید.",
        }

    # ---- Background Asyncio Lifecycle (`FastAPI lifespan`) ----
    async def start_background_loop(self) -> None:
        if self._bg_task is not None and not self._bg_task.done():
            return
        self._stop_event = asyncio.Event()
        self._scheduler_running = True
        self._bg_task = asyncio.create_task(self._background_worker(), name="btc-autopilot-24x7-scheduler")

    async def stop_background_loop(self) -> None:
        self._scheduler_running = False
        if self._stop_event is not None:
            self._stop_event.set()
        if self._bg_task is not None:
            self._bg_task.cancel()
            try:
                await self._bg_task
            except (asyncio.CancelledError, Exception):
                pass
            self._bg_task = None

    async def _background_worker(self) -> None:
        try:
            await asyncio.sleep(1.0)
        except asyncio.CancelledError:
            return

        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                ps_init = await asyncio.to_thread(
                    self.price_sync_manager.sync_closed_1700_candles,
                    trigger_source="STARTUP_AUTO_SYNC",
                )
                if ps_init.get("synced"):
                    self._push_event("SUCCESS", str(ps_init.get("message") or "همگام‌سازی استارت‌آپ قیمت ۱۷:۰۰ بیت‌کوین انجام شد."))
            except asyncio.CancelledError:
                return
            except Exception as exc:
                self._push_event("WARN", f"هشدار همگام‌سازی اولیه کندل ۱۷:۰۰ بیت‌کوین در استارت‌آپ (تلاش مجدد در تیک بعد): {exc}")

        while self._stop_event is not None and not self._stop_event.is_set():
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                try:
                    await self.run_once(force_window=False, trigger_source="SCHEDULER")
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    self._push_event("ERROR", f"خطا در حلقه پس‌زمینه اتوپایلوت ۲۴/۷: {exc}")

            poll_sec = 60
            try:
                poll_sec = max(5, min(3600, int(self.get_config().get("poll_interval_sec") or 60)))
            except Exception:
                poll_sec = 60

            try:
                await asyncio.wait_for(self._stop_event.wait(), timeout=float(poll_sec))
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break

    async def run_once(
        self,
        force_window: bool = False,
        reset_day_lock: bool = False,
        now_utc: Optional[datetime.datetime] = None,
        trigger_source: str = "SCHEDULER",
    ) -> Dict[str, Any]:
        async with self._cycle_async_lock:
            return await asyncio.to_thread(
                self.run_once_sync,
                ignore_time_window=force_window,
                reset_day_lock=reset_day_lock,
                now_utc=now_utc,
                trigger_source=trigger_source,
            )

    async def reconcile_open_positions_async(
        self,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Dict[str, Any]:
        async with self._cycle_async_lock:
            return await asyncio.to_thread(self.reconcile_open_positions, now_utc)

    # ---- Active Profile & Chain Resolution Helpers ----
    def _resolve_active_profile_and_parquet(self) -> Tuple[Dict[str, Any], Path]:
        prof = self.storage.get_profile(None)
        pq_path = self.storage.parquet_path(prof["id"])
        if not pq_path.exists():
            raise FileNotFoundError(f"فایل Parquet برای پروفایل '{prof['id']}' یافت نشد.")
        return prof, pq_path

    def _resolve_chain_for_autopilot(
        self,
        profile_id: str,
        pq_path: Path,
        timeframe: str,
        configured_chain_id: str,
        target_date: str,
    ) -> Tuple[Dict[str, Any], Optional[str], Dict[str, Any], Optional[Dict[str, Any]]]:
        chains_state = self.storage.load_chains_state(timeframe=timeframe)
        leaderboard_top1_meta: Optional[Dict[str, Any]] = None

        req_cid = configured_chain_id
        if configured_chain_id == "auto_top1_ensemble":
            lb = self.smart_engine.compute_ensemble_leaderboard(
                profile_id=profile_id,
                parquet_path=pq_path,
                chains_for_tf=chains_state["chains"],
                timeframe=timeframe,
                target_date=target_date,
                include_self=False,
            )
            ensembles = lb.get("ensembles") or []
            if ensembles:
                top1 = ensembles[0]
                req_cid = str(top1.get("id") or top1.get("ensemble_id") or top1.get("chain_id"))
                leaderboard_top1_meta = {
                    "selected_chain_id": req_cid,
                    "selected_name": top1.get("name"),
                    "composite_score": top1.get("composite_score"),
                    "w3_win_rate": top1.get("w3_win_rate"),
                    "w4_win_rate": top1.get("w4_win_rate"),
                    "tp1_hit_pct": top1.get("tp1_hit_pct"),
                }
            else:
                req_cid = "weekly_ens_ref3_aligned" if timeframe == "weekly" else "ens_ref3_aligned"

        all_list = chains_state.get("all_chains") or chains_state.get("chains") or []
        found = next((c for c in all_list if c["id"] == req_cid), None)
        target_ch = found or chains_state["active_chain"]
        ens_id = str(target_ch["id"]) if target_ch.get("is_ensemble") else None
        return target_ch, ens_id, chains_state, leaderboard_top1_meta

    def _extract_member_votes_snapshot(self, auto_res: Dict[str, Any]) -> List[Dict[str, Any]]:
        members: List[Dict[str, Any]] = []
        ens_meta = auto_res.get("ensemble_meta") or auto_res.get("ensemble")
        if auto_res.get("is_ensemble") and isinstance(ens_meta, dict):
            for m in ens_meta.get("members") or []:
                members.append(
                    {
                        "chain_id": m.get("chain_id"),
                        "short_label": m.get("short_label"),
                        "name": m.get("name"),
                        "predicted_dir": m.get("predicted_dir"),
                        "confidence_pct": _clean_num(
                            m.get("confidence_pct") if m.get("confidence_pct") is not None else m.get("win_rate_pct"),
                            0.0,
                            2,
                        ),
                        "up_count": int(m.get("up_count") or 0),
                        "down_count": int(m.get("down_count") or 0),
                        "final_count": int(m.get("final_count") or 0),
                        "is_aligned": bool(m.get("is_aligned", True)),
                        "pool_status": m.get("pool_status") or m.get("status") or "INCLUDED",
                    }
                )
        elif isinstance(auto_res.get("formula_consensus"), dict):
            pred = auto_res.get("predicted_dir")
            for f in auto_res["formula_consensus"].get("formulas") or []:
                is_al = f.get("predicted_dir") == pred
                members.append(
                    {
                        "chain_id": f.get("chain_id"),
                        "short_label": f.get("short_label"),
                        "name": f.get("name"),
                        "predicted_dir": f.get("predicted_dir"),
                        "confidence_pct": _clean_num(f.get("confidence_pct"), 0.0, 2),
                        "up_count": int(f.get("up_count") or 0),
                        "down_count": int(f.get("down_count") or 0),
                        "final_count": int(f.get("final_count") or 0),
                        "is_aligned": is_al,
                        "pool_status": "REFERENCE_ALIGNED" if is_al else "REFERENCE_OPPOSING",
                    }
                )
        return members

    @staticmethod
    def _compact_target_level(lvl: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not isinstance(lvl, dict) or lvl.get("price") is None:
            return None
        out = {
            "price": _clean_num(lvl.get("price"), 0.0, 2),
            "delta": _clean_num(lvl.get("delta"), 0.0, 2),
            "pct": _clean_num(lvl.get("pct"), 0.0, 3),
            "ref_date": lvl.get("ref_date"),
        }
        if "adverse_count" in lvl:
            out["adverse_count"] = int(lvl.get("adverse_count") or 0)
            out["is_pure_fallback"] = bool(lvl.get("is_pure_fallback", False))
        return out

    # ---- Step A: Reconcile & Settle Open Positions Across All 7 Days ----
    def reconcile_open_positions(
        self,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Dict[str, Any]:
        with self._cycle_thread_lock:
            dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            now_iso = dt_now.isoformat()
            now_et_str = _format_et_str(dt_now)

            settled_map: Dict[str, float] = {}
            prefixes = ["KXBTCD", "KXBTCW"]
            try:
                prof, pq_path = self._resolve_active_profile_and_parquet()
                settled_map = self.smart_engine.get_settled_closes_map(prof["id"], pq_path)
                d_pref = str(prof.get("kalshi_daily_series") or "KXBTCD").strip().upper()
                w_pref = str(prof.get("kalshi_weekly_series") or "KXBTCW").strip().upper()
                prefixes = list(dict.fromkeys([p for p in [d_pref, w_pref, "KXBTCD", "KXBTCW"] if p]))
            except Exception:
                pass

            try:
                self.kalshi_manager.reconcile_paper_trades_settlement(settled_close_by_date=settled_map)
            except Exception:
                pass

            reports = self._load_reports()
            if not reports:
                return {"checked_open_reports": 0, "updated_reports": 0, "closed_now": 0}

            live_resting_ids: Optional[set[str]] = None
            live_positions_by_ticker: Dict[str, Dict[str, Any]] = {}

            checked_open = 0
            updated_cnt = 0
            closed_now_cnt = 0
            paper_trades = self.kalshi_manager._load_paper_trades()
            paper_by_id = {str(t.get("order_id")): t for t in paper_trades if t.get("order_id")}
            paper_changed = False

            for rep in reports:
                if rep.get("status") != "OPEN":
                    continue
                legs = rep.get("legs") or []
                if not legs:
                    continue
                checked_open += 1
                rep_changed = False
                exec_mode = str(rep.get("execution_mode") or "DRY_RUN").upper()
                t_date = str(rep.get("target_date") or "")

                if exec_mode == "LIVE" and live_resting_ids is None:
                    try:
                        pf = self.kalshi_manager.fetch_portfolio_blotter(settled_map, prefixes)
                        if pf.get("connected") and not pf.get("live_error"):
                            live_resting_ids = {
                                str(o.get("order_id")) for o in (pf.get("resting_orders") or []) if o.get("order_id")
                            }
                            live_positions_by_ticker = {
                                str(p.get("ticker")): p for p in (pf.get("positions") or []) if p.get("ticker")
                            }
                        else:
                            live_resting_ids = set()
                    except Exception:
                        live_resting_ids = set()

                now_et_dt = dt_now.astimezone(NY_TZ)
                exp_anchor_date = str(rep.get("event_settlement_date") or t_date or "").strip()

                for lg in legs:
                    l_status = str(lg.get("leg_status") or "OPEN").upper()
                    if l_status in ("TP_HIT", "SETTLED_WIN", "SETTLED_LOSS", "CANCELED", "EXPIRED_CANCELED_1130"):
                        continue

                    tkr = str(lg.get("ticker") or "").strip()
                    side = str(lg.get("side") or "YES").upper()
                    cnt = max(1, int(lg.get("contracts") or 1))
                    cost_usd = _clean_num(lg.get("total_cost_usd"), 0.0, 2)
                    tp_cents = lg.get("auto_tp_cents")
                    already_freerolled = bool(lg.get("freeroll_hit", False))

                    norm_mkt: Optional[Dict[str, Any]] = None
                    cur_bid: Optional[float] = None
                    cur_ask: Optional[float] = None
                    mkt_result = ""
                    mkt_exp_val: Optional[float] = None
                    mkt_is_tradable = True

                    if tkr:
                        try:
                            m_raw = self.kalshi_manager._cached_public_get(
                                cache_key=f"mkt_single:{tkr}",
                                endpoint_path=f"/markets/{tkr}",
                                force_refresh=True,
                            )
                            m_obj = m_raw.get("market") if isinstance(m_raw.get("market"), dict) else m_raw
                            if isinstance(m_obj, dict) and m_obj:
                                s_pref = tkr.split("-", 1)[0] if "-" in tkr else ""
                                norm_mkt = self.kalshi_manager._normalize_market_dict(m_obj, series_ticker=s_pref)
                                cur_bid = (
                                    norm_mkt.get("yes_bid_cents")
                                    if side == "YES"
                                    else norm_mkt.get("no_bid_cents")
                                )
                                cur_ask = (
                                    norm_mkt.get("yes_ask_cents")
                                    if side == "YES"
                                    else norm_mkt.get("no_ask_cents")
                                )
                                mkt_result = str(norm_mkt.get("result") or "").strip().lower()
                                mkt_is_tradable = bool(norm_mkt.get("is_tradable", True))
                                raw_exp = norm_mkt.get("expiration_value")
                                if raw_exp is not None and str(raw_exp).strip() != "":
                                    m_num = re.search(r"[-+]?\d+(?:\.\d+)?", str(raw_exp).replace(",", ""))
                                    if m_num:
                                        mkt_exp_val = _clean_opt_num(m_num.group(0), 2)
                        except Exception:
                            pass

                        if (cur_bid is None or cur_ask is None) and mkt_is_tradable and mkt_result not in ("yes", "no"):
                            try:
                                ob = self.kalshi_manager.fetch_orderbook(tkr, force_refresh=True)
                                if cur_bid is None:
                                    cur_bid = (
                                        ob.get("best_yes_bid_cents")
                                        if side == "YES"
                                        else ob.get("best_no_bid_cents")
                                    )
                                if cur_ask is None:
                                    cur_ask = (
                                        ob.get("best_yes_ask_cents")
                                        if side == "YES"
                                        else ob.get("best_no_ask_cents")
                                    )
                            except Exception:
                                pass

                    if cur_bid is not None:
                        cur_bid = _clean_num(cur_bid, 0.0, 2)
                        if lg.get("current_bid_cents") != cur_bid:
                            lg["current_bid_cents"] = cur_bid
                            rep_changed = True
                    if cur_ask is not None:
                        cur_ask = _clean_num(cur_ask, 0.0, 2)
                        if lg.get("current_ask_cents") != cur_ask:
                            lg["current_ask_cents"] = cur_ask
                            rep_changed = True

                    # 0) DUAL_ATM_PULLBACK_V1 Resting Limit Buy Polling & 11:30 ET Auto-Expiry (Zero Auto-TP)
                    ord_status_up = str(lg.get("order_status") or "").upper()
                    rem_contracts_cur = int(lg.get("remaining_contracts") or 0)
                    is_resting_leg = (
                        l_status in ("RESTING", "PARTIAL")
                        or ord_status_up in ("RESTING", "PARTIAL")
                        or rem_contracts_cur > 0
                    )
                    if is_resting_leg:
                        cancel_hm = str(lg.get("cancel_after_et") or "").strip()
                        expiry_dt: Optional[datetime.datetime] = None
                        if cancel_hm and exp_anchor_date:
                            try:
                                _, _, exp_hh, exp_mm = _parse_hhmm_minutes(cancel_hm, "cancel_after_et")
                                expiry_dt = datetime.datetime.combine(
                                    datetime.date.fromisoformat(exp_anchor_date),
                                    datetime.time(exp_hh, exp_mm, 0),
                                    tzinfo=NY_TZ,
                                )
                            except Exception:
                                expiry_dt = None

                        oid_rest = str(lg.get("order_id") or "").strip()
                        lim_c = int(round(float(lg.get("limit_price_cents") or lg.get("entry_price_cents") or 45)))
                        lim_p_usd = round(lim_c / 100.0, 4)
                        req_cnt = max(
                            1,
                            int(
                                lg.get("requested_contracts")
                                or (int(lg.get("filled_contracts") or 0) + rem_contracts_cur)
                                or lg.get("contracts")
                                or 1
                            ),
                        )

                        if expiry_dt is not None and now_et_dt >= expiry_dt:
                            # Reached >= 11:30 ET on target settlement day -> cancel unfilled resting order & free reserved capital!
                            if exec_mode == "LIVE":
                                pre_st = (
                                    self.kalshi_manager.fetch_live_order_state(oid_rest, tkr)
                                    if oid_rest
                                    else {"lookup_ok": False, "status": "unknown", "fill_count": 0, "remaining_count": 0}
                                )
                                already_done = bool(
                                    pre_st.get("lookup_ok")
                                    and (
                                        pre_st.get("status") in ("executed", "canceled")
                                        or (int(pre_st.get("fill_count") or 0) >= req_cnt and int(pre_st.get("remaining_count") or 0) == 0)
                                    )
                                )
                                leg_cid = str(
                                    lg.get("maker_client_order_id") or lg.get("client_order_id") or ""
                                ).strip()
                                if tkr and not is_btc_series_ticker(tkr, extra_allowed_prefixes=prefixes):
                                    continue
                                if is_forbidden_foreign_client_order_id(leg_cid):
                                    continue
                                if not already_done and oid_rest:
                                    try:
                                        self.kalshi_manager.cancel_order(oid_rest, market_ticker=tkr)
                                    except Exception:
                                        # Gracefully absorb 404 / 400 / already-canceled / already-executed
                                        pass
                                post_st = (
                                    self.kalshi_manager.fetch_live_order_state(oid_rest, tkr)
                                    if (oid_rest and not already_done)
                                    else pre_st
                                )
                                confirmed_filled = max(
                                    int(lg.get("filled_contracts") or 0),
                                    int(pre_st.get("fill_count") or 0) if pre_st.get("lookup_ok") else 0,
                                    int(post_st.get("fill_count") or 0) if post_st.get("lookup_ok") else 0,
                                )
                                confirmed_filled = min(req_cnt, max(0, confirmed_filled))
                            else:
                                # DRY_RUN: if not filled before 11:30 ET, cancel resting paper order and free reserved cash
                                prev_filled_dry = int(lg.get("filled_contracts") or 0)
                                if oid_rest in paper_by_id:
                                    pt_r = paper_by_id[oid_rest]
                                    if pt_r.get("status") == "resting":
                                        pt_r["status"] = "canceled"
                                        pt_r["outcome"] = "EXPIRED_CANCELED_1130"
                                        pt_r["payout_usd"] = 0.0
                                        pt_r["pnl_usd"] = 0.0
                                        pt_r["canceled_at"] = now_iso
                                        paper_changed = True
                                    elif pt_r.get("status") == "open":
                                        prev_filled_dry = max(prev_filled_dry, int(pt_r.get("filled_count") or pt_r.get("count") or 0))
                                confirmed_filled = min(req_cnt, max(0, prev_filled_dry))

                            lg["remaining_contracts"] = 0
                            lg["reserved_limit_cost_usd"] = 0.0
                            if confirmed_filled <= 0:
                                lg["filled_contracts"] = 0
                                lg["contracts"] = 0
                                lg["runner_contracts"] = 0
                                lg["fee_dollars"] = 0.0
                                lg["total_cost_usd"] = 0.0
                                lg["max_payout_usd"] = 0.0
                                lg["payout_usd"] = 0.0
                                lg["realized_pnl_usd"] = 0.0
                                lg["unrealized_pnl_usd"] = 0.0
                                lg["order_status"] = "EXPIRED_CANCELED_1130"
                                lg["leg_status"] = "EXPIRED_CANCELED_1130"
                                lg["exited_at"] = now_iso
                                rep.setdefault("decision_log", []).append(
                                    f"[{now_et_str}] انقضای خودکار {cancel_hm} ET پله لیمیت پولبک ({tkr} @ {lim_c}¢): "
                                    "سفارش استراحت‌کننده لغو شد (۰ قرارداد پرشده · هزینه واقعی $0.00 · سرمایه رزرو آزاد شد)."
                                )
                                rep_changed = True
                                continue
                            else:
                                fee_f2 = round(compute_kalshi_maker_fee_dollars(confirmed_filled, lim_p_usd), 2)
                                cost_f2 = round(confirmed_filled * lim_p_usd + fee_f2, 2)
                                lg["filled_contracts"] = confirmed_filled
                                lg["contracts"] = confirmed_filled
                                lg["runner_contracts"] = confirmed_filled
                                lg["fee_dollars"] = fee_f2
                                lg["total_cost_usd"] = cost_f2
                                lg["max_payout_usd"] = round(float(confirmed_filled), 2)
                                lg["order_status"] = "FILLED" if confirmed_filled >= req_cnt else "PARTIAL_CANCELED_1130"
                                lg["leg_status"] = "OPEN"
                                l_status = "OPEN"
                                cnt = confirmed_filled
                                cost_usd = cost_f2
                                rep.setdefault("decision_log", []).append(
                                    f"[{now_et_str}] انقضای {cancel_hm} ET پله لیمیت پولبک ({tkr} @ {lim_c}¢): "
                                    f"مانده پرنشده لغو شد و {confirmed_filled}× قرارداد پرشده بدون TP تا تسویه ۱۷:۰۰ حفظ گردید "
                                    f"(هزینه واقعی: ${cost_f2:.2f})."
                                )
                                rep_changed = True
                        else:
                            # Before 11:30 ET: poll 60s fill progress without placing any Auto-TP!
                            if exec_mode == "LIVE":
                                st_live = (
                                    self.kalshi_manager.fetch_live_order_state(oid_rest, tkr)
                                    if oid_rest
                                    else {"lookup_ok": False, "status": "unknown", "fill_count": 0, "remaining_count": 0}
                                )
                                if st_live.get("lookup_ok"):
                                    prev_f = int(lg.get("filled_contracts") or 0)
                                    new_f = min(req_cnt, max(prev_f, int(st_live.get("fill_count") or 0)))
                                    new_rem = max(0, int(st_live.get("remaining_count") or 0))
                                    if st_live.get("status") in ("executed", "canceled") and new_f >= req_cnt:
                                        new_rem = 0
                                    elif st_live.get("status") == "canceled":
                                        new_rem = 0
                                    fee_f = round(compute_kalshi_maker_fee_dollars(new_f, lim_p_usd), 2) if new_f > 0 else 0.0
                                    cost_f = round(new_f * lim_p_usd + fee_f, 2) if new_f > 0 else 0.0
                                    fee_r = round(compute_kalshi_maker_fee_dollars(new_rem, lim_p_usd), 2) if new_rem > 0 else 0.0
                                    cost_r = round(new_rem * lim_p_usd + fee_r, 2) if new_rem > 0 else 0.0

                                    if (
                                        lg.get("filled_contracts") != new_f
                                        or lg.get("remaining_contracts") != new_rem
                                        or lg.get("total_cost_usd") != cost_f
                                        or lg.get("reserved_limit_cost_usd") != cost_r
                                    ):
                                        lg["filled_contracts"] = new_f
                                        lg["remaining_contracts"] = new_rem
                                        lg["fee_dollars"] = fee_f
                                        lg["total_cost_usd"] = cost_f
                                        lg["reserved_limit_cost_usd"] = cost_r
                                        rep_changed = True

                                    if new_f > 0 and new_rem == 0:
                                        lg["contracts"] = new_f
                                        lg["runner_contracts"] = new_f
                                        lg["max_payout_usd"] = round(float(new_f), 2)
                                        if lg.get("order_status") != "FILLED" or lg.get("leg_status") != "OPEN":
                                            lg["order_status"] = "FILLED"
                                            lg["leg_status"] = "OPEN"
                                            rep.setdefault("decision_log", []).append(
                                                f"[{now_et_str}] سفارش لیمیت پولبک پله ۲ ({tkr} @ {lim_c}¢) در پولبک پر شد "
                                                f"({new_f}× قرارداد · هزینه ${cost_f:.2f} · بدون TP تا تسویه ۱۷:۰۰)."
                                            )
                                            rep_changed = True
                                        l_status = "OPEN"
                                        cnt = new_f
                                        cost_usd = cost_f
                                    elif new_f == 0 and new_rem == 0 and st_live.get("status") == "canceled":
                                        lg["contracts"] = 0
                                        lg["order_status"] = "CANCELED"
                                        lg["leg_status"] = "CANCELED"
                                        lg["unrealized_pnl_usd"] = 0.0
                                        lg["exited_at"] = now_iso
                                        rep_changed = True
                                        continue
                                    elif new_f > 0 and new_rem > 0:
                                        lg["order_status"] = "PARTIAL"
                                        lg["leg_status"] = "PARTIAL"
                                        l_status = "PARTIAL"
                                        cnt = new_f
                                        cost_usd = cost_f
                                    else:
                                        if lg.get("unrealized_pnl_usd") != 0.0:
                                            lg["unrealized_pnl_usd"] = 0.0
                                            rep_changed = True
                                        continue
                                else:
                                    if int(lg.get("filled_contracts") or 0) <= 0:
                                        continue
                                    cnt = int(lg["filled_contracts"])
                                    cost_usd = _clean_num(lg.get("total_cost_usd"), 0.0, 2)
                            else:
                                # DRY_RUN resting limit polling before 11:30 ET: fill if live/mock `cur_ask <= lim_c`
                                if mkt_result not in ("yes", "no") and cur_ask is not None and float(cur_ask) <= float(lim_c) + 1e-9:
                                    fee_dry2 = round(compute_kalshi_maker_fee_dollars(req_cnt, lim_p_usd), 2)
                                    cost_dry2 = round(req_cnt * lim_p_usd + fee_dry2, 2)
                                    lg["filled_contracts"] = req_cnt
                                    lg["remaining_contracts"] = 0
                                    lg["contracts"] = req_cnt
                                    lg["runner_contracts"] = req_cnt
                                    lg["fee_dollars"] = fee_dry2
                                    lg["total_cost_usd"] = cost_dry2
                                    lg["reserved_limit_cost_usd"] = 0.0
                                    lg["max_payout_usd"] = round(float(req_cnt), 2)
                                    lg["order_status"] = "FILLED"
                                    lg["leg_status"] = "OPEN"
                                    l_status = "OPEN"
                                    cnt = req_cnt
                                    cost_usd = cost_dry2
                                    if oid_rest in paper_by_id:
                                        pt_f = paper_by_id[oid_rest]
                                        pt_f["status"] = "open"
                                        pt_f["filled_count"] = req_cnt
                                        pt_f["remaining_count"] = 0
                                        pt_f["fee_dollars"] = fee_dry2
                                        pt_f["total_cost_usd"] = cost_dry2
                                        paper_changed = True
                                    rep.setdefault("decision_log", []).append(
                                        f"[{now_et_str}] سفارش لیمیت پولبک پله ۲ (DRY-RUN · {tkr} @ {lim_c}¢) با رسیدن Ask به {cur_ask:g}¢ پر شد "
                                        f"({req_cnt}× قرارداد · هزینه ${cost_dry2:.2f} · بدون TP تا تسویه ۱۷:۰۰)."
                                    )
                                    rep_changed = True
                                else:
                                    if int(lg.get("filled_contracts") or 0) <= 0:
                                        if mkt_result in ("yes", "no") or (t_date and t_date in settled_map and settled_map[t_date] > 0):
                                            if oid_rest in paper_by_id and paper_by_id[oid_rest].get("status") == "resting":
                                                paper_by_id[oid_rest]["status"] = "canceled"
                                                paper_by_id[oid_rest]["payout_usd"] = 0.0
                                                paper_by_id[oid_rest]["pnl_usd"] = 0.0
                                                paper_changed = True
                                            lg["filled_contracts"] = 0
                                            lg["remaining_contracts"] = 0
                                            lg["contracts"] = 0
                                            lg["fee_dollars"] = 0.0
                                            lg["total_cost_usd"] = 0.0
                                            lg["reserved_limit_cost_usd"] = 0.0
                                            lg["payout_usd"] = 0.0
                                            lg["realized_pnl_usd"] = 0.0
                                            lg["unrealized_pnl_usd"] = 0.0
                                            lg["order_status"] = "EXPIRED_CANCELED_1130"
                                            lg["leg_status"] = "EXPIRED_CANCELED_1130"
                                            lg["exited_at"] = now_iso
                                            rep_changed = True
                                        continue
                                    cnt = int(lg["filled_contracts"])
                                    cost_usd = _clean_num(lg.get("total_cost_usd"), 0.0, 2)

                    eff_filled_cnt = (
                        int(lg["filled_contracts"])
                        if lg.get("filled_contracts") is not None
                        else cnt
                    )
                    if eff_filled_cnt <= 0:
                        continue
                    cnt = eff_filled_cnt

                    # 1) Check Auto-TP / Smart Free-Roll Hit (only for legacy records with explicit `auto_tp_cents`)
                    raw_tp_cnt = lg.get("auto_tp_contracts")
                    tp_sell_cnt = max(
                        0,
                        min(cnt, int(raw_tp_cnt) if raw_tp_cnt is not None else cnt),
                    )
                    tp_triggered = False
                    if (
                        not already_freerolled
                        and tp_cents is not None
                        and tp_sell_cnt >= 1
                        and int(tp_cents) > int(lg.get("entry_price_cents") or 0)
                    ):
                        tp_int = int(tp_cents)
                        expected_runner_rem = max(0, cnt - tp_sell_cnt)
                        if exec_mode == "DRY_RUN":
                            if mkt_result not in ("yes", "no") and cur_bid is not None and cur_bid >= float(tp_int):
                                tp_triggered = True
                        elif exec_mode == "LIVE":
                            tp_oid = str(lg.get("auto_tp_order_id") or "")
                            live_rem_pos = int((live_positions_by_ticker.get(tkr) or {}).get("contracts") or 0)
                            if tp_oid and live_resting_ids is not None:
                                if (
                                    tp_oid not in live_resting_ids
                                    and live_rem_pos <= expected_runner_rem
                                    and mkt_result not in ("yes", "no")
                                ):
                                    tp_triggered = True
                            elif mkt_result not in ("yes", "no") and cur_bid is not None and cur_bid >= float(tp_int):
                                if live_rem_pos <= expected_runner_rem and live_resting_ids is not None:
                                    tp_triggered = True

                        if tp_triggered:
                            exit_p_dollars = round(tp_int / 100.0, 4)
                            if tp_sell_cnt >= cnt:
                                # Full leg liquidated at TP (all contracts covered)
                                exit_fee = compute_kalshi_maker_fee_dollars(cnt, exit_p_dollars)
                                gross_payout = round(cnt * exit_p_dollars, 2)
                                net_payout = round(gross_payout - exit_fee, 2)
                                realized_pnl = round(net_payout - cost_usd, 2)

                                lg["leg_status"] = "TP_HIT"
                                lg["exit_price_cents"] = float(tp_int)
                                lg["exit_fee_usd"] = round(exit_fee, 2)
                                lg["payout_usd"] = net_payout
                                lg["realized_pnl_usd"] = realized_pnl
                                lg["unrealized_pnl_usd"] = 0.0
                                lg["exited_at"] = now_iso
                                rep.setdefault("decision_log", []).append(
                                    f"[{now_et_str}] حد سود خودکار (Auto-TP) پایه {tkr} ({cnt}× قرارداد) در قیمت {tp_int}¢ فعال و نقد شد "
                                    f"(سود خالص پایه: ${realized_pnl:+.2f})."
                                )
                                rep_changed = True

                                p_oid = str(lg.get("order_id") or "")
                                if exec_mode == "DRY_RUN" and p_oid in paper_by_id:
                                    pt = paper_by_id[p_oid]
                                    if pt.get("status") in ("open", "resting"):
                                        pt["status"] = "settled"
                                        pt["outcome"] = "WIN" if realized_pnl >= 0 else "LOSS"
                                        pt["payout_usd"] = net_payout
                                        pt["pnl_usd"] = realized_pnl
                                        pt["settled_source"] = f"auto_tp_hit:{tp_int}c"
                                        pt["settled_at"] = now_iso
                                        paper_changed = True
                                continue
                            else:
                                # Partial Free-Roll on Leg 1: `tp_sell_cnt` sold to recover basket cost,
                                # `runner_rem` stays open risk-free until `17:00 ET` `$1.00` settlement!
                                runner_rem = cnt - tp_sell_cnt
                                fr_fee = compute_kalshi_maker_fee_dollars(tp_sell_cnt, exit_p_dollars)
                                fr_net_payout = round(tp_sell_cnt * exit_p_dollars - fr_fee, 2)
                                lg["freeroll_hit"] = True
                                lg["freeroll_sold_contracts"] = tp_sell_cnt
                                lg["runner_open_contracts"] = runner_rem
                                lg["freeroll_payout_usd"] = fr_net_payout
                                lg["exit_price_cents"] = float(tp_int)
                                lg["exit_fee_usd"] = round(fr_fee, 2)
                                lg["leg_status"] = "FREEROLL_OPEN"
                                already_freerolled = True
                                rep.setdefault("decision_log", []).append(
                                    f"[{now_et_str}] خروج هوشمند Free-Roll پله ۱ ({tkr}) در {tp_int}¢ فعال شد: "
                                    f"فروش {tp_sell_cnt}× قرارداد (${fr_net_payout:.2f} بازگشت اصل پول) · "
                                    f"{runner_rem}× قرارداد Runner رایگان تا تسویه ۱۷:۰۰ ($1.00) باز ماند."
                                )
                                rep_changed = True

                    # 2) Check 17:00 ET Settlement strictly on `cnt == eff_filled_cnt` (`$0.00` exit fee)
                    won_yes: Optional[bool] = None
                    settle_btc_price: Optional[float] = mkt_exp_val

                    if mkt_result in ("yes", "no"):
                        won_yes = mkt_result == "yes"
                        if settle_btc_price is None and t_date in settled_map:
                            settle_btc_price = settled_map[t_date]
                    elif t_date and t_date in settled_map and settled_map[t_date] > 0:
                        settle_btc_price = round(float(settled_map[t_date]), 2)
                        st_type = str(lg.get("strike_type") or "greater").lower()
                        fl = lg.get("floor_strike")
                        cp = lg.get("cap_strike")
                        if fl is not None or cp is not None:
                            yw, _, _, _ = evaluate_strike_on_twins(
                                strike_type=st_type,
                                floor_strike=float(fl) if fl is not None else None,
                                cap_strike=float(cp) if cp is not None else None,
                                projected_closes=[settle_btc_price],
                            )
                            won_yes = bool(yw == 1)

                    if won_yes is not None:
                        if int(lg.get("remaining_contracts") or 0) > 0:
                            lg["remaining_contracts"] = 0
                            lg["reserved_limit_cost_usd"] = 0.0
                            lg["contracts"] = cnt
                        user_won = (won_yes and side == "YES") or ((not won_yes) and side == "NO")
                        if already_freerolled:
                            fr_net = _clean_num(lg.get("freeroll_payout_usd"), 0.0, 2)
                            run_cnt = max(
                                0,
                                int(
                                    lg.get("runner_open_contracts")
                                    if lg.get("runner_open_contracts") is not None
                                    else (cnt - int(lg.get("freeroll_sold_contracts") or 0))
                                ),
                            )
                            runner_payout = round(float(run_cnt) if user_won else 0.0, 2)
                            payout = round(fr_net + runner_payout, 2)
                            realized_pnl = round(payout - cost_usd, 2)
                            lg["leg_status"] = (
                                "SETTLED_WIN"
                                if user_won
                                else ("TP_HIT" if realized_pnl >= 0 else "SETTLED_LOSS")
                            )
                            lg["exit_price_cents"] = 100.0 if user_won else float(lg.get("exit_price_cents") or 0.0)
                        else:
                            payout = round(float(cnt) if user_won else 0.0, 2)
                            realized_pnl = round(payout - cost_usd, 2)
                            lg["leg_status"] = "SETTLED_WIN" if user_won else "SETTLED_LOSS"
                            lg["exit_price_cents"] = 100.0 if user_won else 0.0
                            lg["exit_fee_usd"] = 0.0

                        lg["payout_usd"] = payout
                        lg["realized_pnl_usd"] = realized_pnl
                        lg["unrealized_pnl_usd"] = 0.0
                        lg["settlement_btc_price"] = settle_btc_price
                        lg["exited_at"] = now_iso
                        btc_px_txt = f" (تسویه بیت‌کوین: ${settle_btc_price:,.2f})" if settle_btc_price else ""
                        rep.setdefault("decision_log", []).append(
                            f"[{now_et_str}] تسویه نهایی ۱۷:۰۰ پایه {tkr}{btc_px_txt}: "
                            f"{'برنده ✓' if user_won else 'بازنده ✕'} ({cnt}× قرارداد پرشده · PnL پایه: ${realized_pnl:+.2f})."
                        )
                        rep_changed = True

                        p_oid = str(lg.get("order_id") or "")
                        if exec_mode == "DRY_RUN" and p_oid in paper_by_id:
                            pt = paper_by_id[p_oid]
                            if pt.get("status") in ("open", "resting"):
                                pt["status"] = "settled"
                                pt["outcome"] = "WIN" if realized_pnl >= 0 else "LOSS"
                                pt["payout_usd"] = payout
                                pt["pnl_usd"] = realized_pnl
                                pt["settled_source"] = (
                                    f"kalshi_finalized:{settle_btc_price or mkt_result}"
                                    if mkt_result in ("yes", "no")
                                    else f"excel_close:{settle_btc_price}"
                                )
                                pt["settled_at"] = now_iso
                                paper_changed = True
                        continue

                    # 3) Still OPEN / PARTIAL / FREEROLL_OPEN -> update mark-to-market unrealized_pnl_usd strictly on filled `cnt`
                    if already_freerolled:
                        fr_net = _clean_num(lg.get("freeroll_payout_usd"), 0.0, 2)
                        run_cnt = max(0, int(lg.get("runner_open_contracts") or 0))
                        bid_eff = cur_bid if cur_bid is not None else _clean_num(lg.get("exit_price_cents"), 0.0, 2)
                        mark_val = round(fr_net + run_cnt * (bid_eff / 100.0), 2)
                        unrl = round(mark_val - cost_usd, 2)
                    elif cur_bid is not None:
                        mark_val = round(cnt * (cur_bid / 100.0), 2)
                        unrl = round(mark_val - cost_usd, 2)
                    else:
                        unrl = _clean_num(lg.get("unrealized_pnl_usd"), 0.0, 2)
                    if lg.get("unrealized_pnl_usd") != unrl:
                        lg["unrealized_pnl_usd"] = unrl
                        rep_changed = True

                was_closed = self._recompute_report_aggregates(rep, dt_now)
                if was_closed:
                    closed_now_cnt += 1
                    rep_changed = True
                    self._push_event(
                        "INFO",
                        f"پوزیشن {rep.get('event_ticker')} ({rep.get('target_date')}) بسته شد: "
                        f"{rep.get('status_label_fa')} · PnL=${_clean_num(rep.get('realized_pnl_usd')):+,.2f} "
                        f"({_clean_num(rep.get('roi_pct')):+.1f}%).",
                        now_utc=dt_now,
                        timeframe=rep.get("timeframe"),
                        target_date=rep.get("target_date"),
                        event_ticker=rep.get("event_ticker"),
                    )

                if rep_changed:
                    rep["updated_at_utc"] = now_iso
                    rep["updated_at_et"] = now_et_str
                    updated_cnt += 1

            if paper_changed:
                self.kalshi_manager._save_paper_trades(paper_trades)
            if updated_cnt > 0:
                self._save_reports(reports)

            return {
                "checked_open_reports": checked_open,
                "updated_reports": updated_cnt,
                "closed_now": closed_now_cnt,
            }

    @staticmethod
    def _recompute_report_aggregates(rep: Dict[str, Any], dt_now: datetime.datetime) -> bool:
        legs = rep.get("legs") or []
        if not legs:
            return False

        total_contracts = sum(
            int(lg["filled_contracts"]) if lg.get("filled_contracts") is not None else int(lg.get("contracts") or 0)
            for lg in legs
        )
        reserved_limit_contracts = sum(
            int(lg.get("remaining_contracts") or 0)
            for lg in legs
            if str(lg.get("leg_status") or "").upper() in ("RESTING", "PARTIAL")
            or str(lg.get("order_status") or "").upper() in ("RESTING", "PARTIAL")
        )
        # Strictly filled capital ONLY (unfilled / canceled resting limit capital is NEVER counted as cost or loss)
        total_cost = round(sum(_clean_num(lg.get("total_cost_usd"), 0.0, 2) for lg in legs), 2)
        reserved_limit_cost = round(
            sum(
                _clean_num(lg.get("reserved_limit_cost_usd"), 0.0, 2)
                for lg in legs
                if str(lg.get("leg_status") or "").upper() in ("RESTING", "PARTIAL")
                or str(lg.get("order_status") or "").upper() in ("RESTING", "PARTIAL")
            ),
            2,
        )
        committed_total_cost = round(total_cost + reserved_limit_cost, 2)
        total_fee = round(
            sum(
                _clean_num(lg.get("fee_dollars"), 0.0, 2) + _clean_num(lg.get("exit_fee_usd"), 0.0, 2)
                for lg in legs
            ),
            2,
        )
        open_legs = [
            lg
            for lg in legs
            if str(lg.get("leg_status") or "OPEN").upper() in ("OPEN", "RESTING", "PARTIAL", "FREEROLL_OPEN")
        ]
        closed_legs = [
            lg
            for lg in legs
            if str(lg.get("leg_status") or "").upper() in ("TP_HIT", "SETTLED_WIN", "SETTLED_LOSS")
        ]

        open_exp = round(
            sum(
                max(
                    0.0,
                    _clean_num(lg.get("total_cost_usd"), 0.0, 2)
                    - (_clean_num(lg.get("freeroll_payout_usd"), 0.0, 2) if lg.get("freeroll_hit") else 0.0),
                )
                for lg in open_legs
            ),
            2,
        )
        unrealized = round(sum(_clean_num(lg.get("unrealized_pnl_usd"), 0.0, 2) for lg in open_legs), 2)
        realized_sum = round(
            sum(_clean_num(lg.get("realized_pnl_usd"), 0.0, 2) for lg in closed_legs),
            2,
        )

        rep["total_contracts"] = total_contracts
        rep["filled_contracts_total"] = total_contracts
        rep["reserved_limit_contracts"] = reserved_limit_contracts
        rep["total_cost_usd"] = total_cost
        rep["filled_cost_usd"] = total_cost
        rep["reserved_limit_cost_usd"] = reserved_limit_cost
        rep["committed_total_cost_usd"] = committed_total_cost
        rep["total_fee_usd"] = total_fee
        rep["open_exposure_usd"] = open_exp
        rep["unrealized_pnl_usd"] = unrealized

        settle_prices = [
            lg.get("settlement_btc_price")
            for lg in legs
            if lg.get("settlement_btc_price") is not None
        ]
        if settle_prices:
            rep["settlement_btc_price"] = _clean_opt_num(settle_prices[-1], 2)

        prev_status = str(rep.get("status") or "OPEN")
        if len(open_legs) == 0 and len(closed_legs) > 0:
            rep["realized_pnl_usd"] = realized_sum
            rep["net_pnl_usd"] = realized_sum
            rep["roi_pct"] = round((realized_sum / total_cost) * 100.0, 2) if total_cost > 0 else 0.0
            all_tp = all(str(lg.get("leg_status")).upper() == "TP_HIT" for lg in closed_legs)
            any_tp = any(
                str(lg.get("leg_status")).upper() == "TP_HIT" or bool(lg.get("freeroll_hit"))
                for lg in closed_legs
            )
            any_exp_1130 = any(
                str(lg.get("leg_status")).upper() == "EXPIRED_CANCELED_1130"
                for lg in legs
            )
            exp_note = " (پله ۲ لیمیت پولبک در ۱۱:۳۰ ET منقضی و با هزینه $0 آزاد شد)" if any_exp_1130 else ""
            if all_tp:
                new_status = "TP_HIT"
                reason_fa = "نقدشده کامل توسط حد سود هوشمند استراتژی ۴ (Free-Roll / Auto-TP ✓)"
            elif realized_sum >= 0:
                new_status = "SETTLED_WIN"
                reason_fa = (
                    "تسویه برنده ساعت ۱۷:۰۰ (به همراه بازگشت اصل پول با Free-Roll ✓)"
                    if any_tp
                    else f"تسویه برنده قرارداد بیت‌کوین در ساعت ۱۷:۰۰ نیویورک ✓{exp_note}"
                )
            else:
                new_status = "SETTLED_LOSS"
                reason_fa = f"تسویه بازنده قرارداد بیت‌کوین در ساعت ۱۷:۰۰ نیویورک{exp_note}"

            rep["status"] = new_status
            rep["status_label_fa"] = STATUS_LABELS_FA[new_status]
            rep["exit_reason_fa"] = reason_fa
            rep["is_locked_final"] = True
            if not rep.get("closed_at_utc"):
                rep["closed_at_utc"] = dt_now.isoformat()
                rep["closed_at_et"] = _format_et_str(dt_now)
            return prev_status == "OPEN"
        else:
            rep["realized_pnl_usd"] = realized_sum if closed_legs else None
            net_now = round(realized_sum + unrealized, 2)
            rep["net_pnl_usd"] = net_now
            rep["roi_pct"] = round((net_now / total_cost) * 100.0, 2) if total_cost > 0 else 0.0
            return False

    # ---- Step B: Discover Active Open 17:00 ET Kalshi Event Across All 7 Days (Mon..Sun) ----
    def _discover_open_event_and_pending_target(
        self,
        *,
        prof: Dict[str, Any],
        pq_path: Path,
        timeframe: str,
        now_utc: datetime.datetime,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str], Optional[str], bool]:
        """
        Discover the active open `17:00 ET` Kalshi event for `timeframe` (`KXBTCD` 7-day daily including
        Saturday & Sunday, or `KXBTCW` / `KXBTCD` multi-day weekly) matched strictly to a `PENDING` row.
        Filters out all intraday hourly contracts (`00..16, 18..23`) and catches HTTP 429 / network outages
        cleanly (`market_data_unavailable=True`) so no day lock is ever burned during temporary API failures.
        Returns `(open_event_dict, matched_pending_target_date, note, market_data_unavailable)`.
        """
        tf = "weekly" if timeframe == "weekly" else "daily"
        d_series = str(prof.get("kalshi_daily_series") or "KXBTCD").strip().upper()
        w_series = str(prof.get("kalshi_weekly_series") or "KXBTCW").strip().upper()
        audit = self.engine.get_dataset_audit(prof["id"], pq_path)

        if tf == "weekly":
            series_to_check = list(dict.fromkeys([s for s in ["KXBTCW", w_series, d_series, "KXBTCD"] if s]))
        else:
            series_to_check = list(dict.fromkeys([s for s in [d_series] if s]))

        open_events_by_tkr: Dict[str, Dict[str, Any]] = {}
        fetch_errors: List[str] = []
        any_series_succeeded = False

        for s_tkr in series_to_check:
            try:
                res = self.kalshi_manager._cached_public_get(
                    cache_key=f"mkts_open:{s_tkr}",
                    endpoint_path="/markets",
                    params={"series_ticker": s_tkr, "status": "open", "limit": 200},
                    force_refresh=True,
                )
                any_series_succeeded = True
                for raw_m in res.get("markets") or []:
                    raw_ev = str(raw_m.get("event_ticker") or "").strip().upper()
                    if not is_1700_et_settlement_event(raw_m, event_ticker=raw_ev):
                        continue
                    nm = self.kalshi_manager._normalize_market_dict(raw_m, series_ticker=s_tkr)
                    if not nm.get("is_tradable"):
                        continue
                    ev_tkr = nm.get("event_ticker") or ""
                    if not ev_tkr:
                        continue
                    if ev_tkr not in open_events_by_tkr:
                        open_events_by_tkr[ev_tkr] = {
                            "event_ticker": ev_tkr,
                            "series_ticker": s_tkr,
                            "settlement_date": nm.get("settlement_date"),
                            "settlement_time_et": nm.get("settlement_time_et"),
                            "markets": [],
                        }
                    open_events_by_tkr[ev_tkr]["markets"].append(nm)
            except Exception as exc:
                fetch_errors.append(str(exc))

            # Also scan open events list (with nested markets) so 24-hourly market pagination on KXBTCD
            # never hides or starves the 17:00 ET daily or Friday 17:00 ET weekly event!
            try:
                ev_open_res = self.kalshi_manager._cached_public_get(
                    cache_key=f"events_open_nested:{s_tkr}",
                    endpoint_path="/events",
                    params={"series_ticker": s_tkr, "status": "open", "limit": 50, "with_nested_markets": "true"},
                    force_refresh=False,
                )
                any_series_succeeded = True
                for ev in ev_open_res.get("events") or []:
                    ev_tkr = str(ev.get("event_ticker") or "").strip().upper()
                    if not ev_tkr or not is_1700_et_settlement_event(ev, event_ticker=ev_tkr):
                        continue
                    ny_d, ny_t = extract_ny_settlement_date_and_time(ev, event_ticker=ev_tkr)
                    if ev_tkr not in open_events_by_tkr:
                        open_events_by_tkr[ev_tkr] = {
                            "event_ticker": ev_tkr,
                            "series_ticker": s_tkr,
                            "settlement_date": ny_d,
                            "settlement_time_et": ny_t,
                            "markets": [],
                        }
                    elif ny_d and not open_events_by_tkr[ev_tkr].get("settlement_date"):
                        open_events_by_tkr[ev_tkr]["settlement_date"] = ny_d
                    if not open_events_by_tkr[ev_tkr]["markets"]:
                        nested_raw = ev.get("markets") or []
                        for nm_raw in nested_raw:
                            if not is_1700_et_settlement_event(nm_raw, event_ticker=ev_tkr):
                                continue
                            nm_obj = self.kalshi_manager._normalize_market_dict(nm_raw, series_ticker=s_tkr)
                            if nm_obj.get("is_tradable"):
                                open_events_by_tkr[ev_tkr]["markets"].append(nm_obj)
            except Exception as exc:
                fetch_errors.append(str(exc))

            try:
                ev_res = self.kalshi_manager._cached_public_get(
                    cache_key=f"events:{s_tkr}",
                    endpoint_path="/events",
                    params={"series_ticker": s_tkr, "limit": 50},
                    force_refresh=False,
                )
                any_series_succeeded = True
                for ev in ev_res.get("events") or []:
                    ev_tkr = str(ev.get("event_ticker") or "").strip().upper()
                    if ev_tkr in open_events_by_tkr and not open_events_by_tkr[ev_tkr].get("settlement_date"):
                        ny_d, ny_t = extract_ny_settlement_date_and_time(ev, event_ticker=ev_tkr)
                        if ny_d:
                            open_events_by_tkr[ev_tkr]["settlement_date"] = ny_d
                        if ny_t:
                            open_events_by_tkr[ev_tkr]["settlement_time_et"] = ny_t
            except Exception:
                pass

        # Backfill markets via GET /events/{ev_tkr} for any discovered open 17:00 ET event whose markets list is still empty
        for ev_tkr_empty, ev_entry in list(open_events_by_tkr.items()):
            if ev_entry.get("markets"):
                continue
            try:
                det_ev = self.kalshi_manager._cached_public_get(
                    cache_key=f"event_detail:{ev_tkr_empty}",
                    endpoint_path=f"/events/{ev_tkr_empty}",
                    force_refresh=False,
                )
                ev_obj_d = det_ev.get("event") if isinstance(det_ev, dict) else None
                mkts_d = (
                    (det_ev.get("markets") or (ev_obj_d or {}).get("markets") or [])
                    if isinstance(det_ev, dict)
                    else []
                )
                s_entry = str(ev_entry.get("series_ticker") or "KXBTCD")
                for m_d in mkts_d:
                    if not is_1700_et_settlement_event(m_d, event_ticker=ev_tkr_empty):
                        continue
                    nm_d = self.kalshi_manager._normalize_market_dict(m_d, series_ticker=s_entry)
                    if nm_d.get("is_tradable"):
                        ev_entry["markets"].append(nm_d)
            except Exception:
                pass

        # Direct probe fallback for today/tomorrow/Friday ET 17:00 ET ticker if 24-hourly pagination hid it
        now_et_date = now_utc.astimezone(NY_TZ).date()
        probe_dates = [
            now_et_date.isoformat(),
            (now_et_date + datetime.timedelta(days=1)).isoformat(),
        ]
        if tf == "weekly":
            days_to_fri = (4 - now_et_date.weekday()) % 7
            days_to_sun = (6 - now_et_date.weekday()) % 7
            probe_dates.extend(
                [
                    (now_et_date + datetime.timedelta(days=days_to_fri)).isoformat(),
                    (now_et_date + datetime.timedelta(days=days_to_fri + 7)).isoformat(),
                    (now_et_date + datetime.timedelta(days=days_to_sun)).isoformat(),
                ]
            )

        has_weekly_candidate = any(
            e.get("series_ticker") == "KXBTCW"
            or (
                e.get("settlement_date")
                and datetime.date.fromisoformat(str(e["settlement_date"])).weekday() == 4
            )
            for e in open_events_by_tkr.values()
            if e.get("settlement_date")
        )
        if not open_events_by_tkr or (tf == "weekly" and not has_weekly_candidate):
            for s_tkr in series_to_check:
                for p_dt in dict.fromkeys(probe_dates):
                    cand_tkr = build_1700_et_event_ticker(s_tkr, p_dt)
                    if not cand_tkr or cand_tkr in open_events_by_tkr:
                        continue
                    try:
                        det = self.kalshi_manager._cached_public_get(
                            cache_key=f"event_detail:{cand_tkr}",
                            endpoint_path=f"/events/{cand_tkr}",
                            force_refresh=False,
                        )
                        any_series_succeeded = True
                        ev_obj = det.get("event") if isinstance(det, dict) else None
                        mkts_raw = (
                            (det.get("markets") or (ev_obj or {}).get("markets") or [])
                            if isinstance(det, dict)
                            else []
                        )
                        norm_mkts = [
                            self.kalshi_manager._normalize_market_dict(m, series_ticker=s_tkr)
                            for m in mkts_raw
                            if is_1700_et_settlement_event(m, event_ticker=cand_tkr)
                        ]
                        tradable_norm = [m for m in norm_mkts if m.get("is_tradable")]
                        if tradable_norm:
                            ny_d, ny_t = extract_ny_settlement_date_and_time(
                                ev_obj or {}, event_ticker=cand_tkr
                            )
                            open_events_by_tkr[cand_tkr] = {
                                "event_ticker": cand_tkr,
                                "series_ticker": s_tkr,
                                "settlement_date": ny_d or p_dt,
                                "settlement_time_et": ny_t or "17:00 ET",
                                "markets": tradable_norm,
                            }
                    except Exception as exc:
                        if "429" in str(exc) or isinstance(exc, ConnectionError):
                            fetch_errors.append(str(exc))

        if not open_events_by_tkr:
            if fetch_errors and (
                not any_series_succeeded
                or any("429" in e or "عدم دسترسی شبکه" in e for e in fetch_errors)
            ):
                return (
                    None,
                    None,
                    f"عدم دسترسی موقت به تابلوی کالشی ({fetch_errors[0]})؛ تلاش مجدد در تیک بعدی.",
                    True,
                )
            return None, None, f"هیچ رویداد باز ۱۷:۰۰ نیویورک در کالشی برای افق {tf.upper()} یافت نشد.", False

        candidates = sorted(
            open_events_by_tkr.values(),
            key=lambda e: (e.get("settlement_date") or "9999-99-99", e["event_ticker"]),
        )

        if tf == "daily":
            # All 7 days of the Bitcoin week (`MONDAY..SUNDAY` including `SATURDAY` & `SUNDAY`) are eligible!
            pending_daily_dates = {
                str(d["date"])
                for d in (audit.get("dates") or [])
                if str(d.get("actual_dir") or "").upper() == "PENDING"
            }
            for ev in candidates:
                sd = str(ev.get("settlement_date") or "")
                if not sd or sd not in pending_daily_dates:
                    continue
                hrs_to_settle = self.kalshi_manager.compute_hours_to_1700_et(sd, now_utc=now_utc)
                if hrs_to_settle is not None and hrs_to_settle <= -0.25:
                    continue
                ok_daily, _ = self.kalshi_manager._is_daily_horizon_allowed(
                    target_date=sd,
                    event_settlement_date=sd,
                    event_series=str(ev["series_ticker"]),
                    d_series=d_series,
                    w_series=w_series,
                    is_open_event=True,
                    now_utc=now_utc,
                )
                if not ok_daily:
                    continue
                return ev, sd, None, False
            return (
                None,
                None,
                "رویداد باز ۲۴ساعته ۱۷:۰۰ نیویورک منطبق با روز PENDING بیت‌کوین یافت نشد.",
                False,
            )

        # WEEKLY mode: match real open weekly 17:00 ET Bitcoin event (`KXBTCW` or Friday/multi-day `KXBTCD` 17:00 ET)
        # strictly to a PENDING weekly row — NEVER mistaking a 24h Sat..Thu `KXBTCD` daily contract for weekly!
        pending_weeks = [
            w
            for w in (audit.get("weekly_dates") or [])
            if str(w.get("actual_dir") or "").upper() == "PENDING"
        ]
        ordered_weekly = sorted(
            candidates,
            key=lambda e: (
                0 if e["series_ticker"] == "KXBTCW" else 1,
                e.get("settlement_date") or "9999-99-99",
                e["event_ticker"],
            ),
        )
        for ev in ordered_weekly:
            sd = str(ev.get("settlement_date") or "")
            if not sd:
                continue
            hrs_to_settle = self.kalshi_manager.compute_hours_to_1700_et(sd, now_utc=now_utc)
            min_hrs_keep = 1.25 if len(ordered_weekly) > 1 else -0.25
            if hrs_to_settle is not None and hrs_to_settle <= min_hrs_keep:
                continue
            is_dedicated_weekly_series = str(ev.get("series_ticker") or "").upper() == "KXBTCW"
            if not is_dedicated_weekly_series:
                try:
                    sd_dt_obj = datetime.date.fromisoformat(sd)
                    is_friday_1700 = sd_dt_obj.weekday() == 4
                except ValueError:
                    is_friday_1700 = False
                is_multiday_open = hrs_to_settle is not None and hrs_to_settle > 28.0
                if not (is_friday_1700 or is_multiday_open):
                    # Skip 24h Sat..Thu daily KXBTCD contracts when looking for the weekly event
                    continue
            exact_w = next((w for w in pending_weeks if str(w.get("date")) == sd), None)
            if exact_w:
                ev_out = {
                    **ev,
                    "matched_week_start_date": str(exact_w.get("week_start_date") or ""),
                    "matched_week_end_date": str(exact_w.get("week_end_date") or exact_w["date"]),
                }
                return ev_out, str(exact_w["date"]), None, False
            range_w = next(
                (
                    w
                    for w in pending_weeks
                    if str(w.get("week_start_date") or "") <= sd <= str(w.get("week_end_date") or "")
                ),
                None,
            )
            if range_w:
                ev_out = {
                    **ev,
                    "matched_week_start_date": str(range_w.get("week_start_date") or ""),
                    "matched_week_end_date": str(range_w.get("week_end_date") or range_w["date"]),
                }
                return ev_out, str(range_w["date"]), None, False

        return None, None, "رویداد باز هفتگی ۱۷:۰۰ نیویورک منطبق با هفته PENDING بیت‌کوین یافت نشد.", False

    # ---- Finalize Expired `WAITING_*` & Unfilled `TRANCHE_1_OPEN` Using Strictly Date-Aware Target Cutoff ----
    def _finalize_expired_waiting_reports(
        self,
        dt_now: datetime.datetime,
        cfg: Dict[str, Any],
    ) -> int:
        now_iso = dt_now.isoformat()
        now_et_dt = dt_now.astimezone(NY_TZ)
        now_et_str = _format_et_str(dt_now)
        reports = self._load_reports()
        finalized_cnt = 0

        for rep in reports:
            rep_st = str(rep.get("status") or "")
            rep_tstage = str(rep.get("tranche_stage") or "").upper()
            is_waiting_edge = rep_st == "WAITING_FOR_EDGE"
            is_waiting_anti_chase = rep_st == "WAITING_PULLBACK_ANTI_CHASE"
            is_t1_waiting_t2 = rep_st in EXECUTED_POSITION_STATUSES and rep_tstage == "TRANCHE_1_OPEN"

            if not (is_waiting_edge or is_waiting_anti_chase or is_t1_waiting_t2):
                continue

            anchor_date = str(
                rep.get("window_anchor_date")
                or rep.get("event_settlement_date")
                or rep.get("target_date")
                or ""
            ).strip()
            if not anchor_date:
                continue
            try:
                _, rep_cutoff_dt = _build_date_aware_window_et(
                    anchor_date,
                    cfg["entry_window_start_et"],
                    cfg["entry_window_cutoff_et"],
                )
            except Exception:
                continue

            # Strictly compare full NY datetime against the target day's own cutoff datetime!
            if now_et_dt <= rep_cutoff_dt:
                continue

            if is_waiting_anti_chase:
                rep["status"] = "SKIPPED_ANTI_CHASE"
                rep["status_label_fa"] = STATUS_LABELS_FA["SKIPPED_ANTI_CHASE"]
                rep["is_locked_final"] = True
                rep["tranche_stage"] = "CYCLE_COMPLETE"
                rep["exit_reason_fa"] = (
                    f"پنجره ورود تاریخ هدف {anchor_date} ({cfg['entry_window_cutoff_et']} ET) به پایان رسید "
                    "و قیمت از محدوده Anti-Chase به زیر ۰.۴۵ ATR اصلاح نکرد (SKIPPED_ANTI_CHASE)."
                )
                rep["updated_at_utc"] = now_iso
                rep["updated_at_et"] = now_et_str
                rep["closed_at_utc"] = now_iso
                rep["closed_at_et"] = now_et_str
                rep.setdefault("decision_log", []).append(
                    f"[{now_et_str}] عبور از کات‌آف روز هدف ({anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                    "بدون پولبک به ≤ ۰.۴۵ ATR ➔ وضعیت نهایی: SKIPPED_ANTI_CHASE."
                )
                finalized_cnt += 1
                self._push_event(
                    "INFO",
                    f"پایان پنجره ورود {anchor_date} برای {rep.get('event_ticker')} تحت قفل Anti-Chase ➔ SKIPPED_ANTI_CHASE ثبت شد.",
                    now_utc=dt_now,
                    timeframe=rep.get("timeframe"),
                    target_date=rep.get("target_date"),
                    event_ticker=rep.get("event_ticker"),
                )
            elif is_waiting_edge:
                rep["status"] = "SKIPPED_NO_EDGE"
                rep["status_label_fa"] = STATUS_LABELS_FA["SKIPPED_NO_EDGE"]
                rep["is_locked_final"] = True
                rep["tranche_stage"] = "CYCLE_COMPLETE"
                rep["exit_reason_fa"] = (
                    f"پنجره ورود تاریخ هدف {anchor_date} ({cfg['entry_window_cutoff_et']} ET) به پایان رسید "
                    "و هیچ استرایکی به حد نصاب برتری خالص (Min Net Edge) نرسید."
                )
                rep["updated_at_utc"] = now_iso
                rep["updated_at_et"] = now_et_str
                rep["closed_at_utc"] = now_iso
                rep["closed_at_et"] = now_et_str
                rep.setdefault("decision_log", []).append(
                    f"[{now_et_str}] عبور از کات‌آف واقعی روز هدف ({anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                    "بدون شکار برتری خالص کافی ➔ وضعیت نهایی: SKIPPED_NO_EDGE."
                )
                finalized_cnt += 1
                self._push_event(
                    "INFO",
                    f"پایان پنجره ورود {anchor_date} برای {rep.get('event_ticker')} بدون Net Edge کافی ➔ SKIPPED_NO_EDGE ثبت شد.",
                    now_utc=dt_now,
                    timeframe=rep.get("timeframe"),
                    target_date=rep.get("target_date"),
                    event_ticker=rep.get("event_ticker"),
                )
            elif is_t1_waiting_t2:
                # Close Tranche 2 entry window permanently while keeping Tranche 1's `OPEN` position alive!
                t2_final_stage = (
                    "T2_SKIPPED_ANTI_CHASE"
                    if rep.get("t2_anti_chase_triggered")
                    else "T2_SKIPPED_NO_EDGE"
                )
                rep["tranche_stage"] = t2_final_stage
                rep["t2_waiting_status"] = t2_final_stage
                rep["updated_at_utc"] = now_iso
                rep["updated_at_et"] = now_et_str
                rep.setdefault("decision_log", []).append(
                    f"[{now_et_str}] عبور از کات‌آف ۱۵:۴۵ ET روز هدف ({anchor_date}) بدون شکار قسط دوم ➔ "
                    f"وضعیت چرخه: {t2_final_stage} (پوزیشن قسط اول تا تسویه ۱۷:۰۰ فعال می‌ماند)."
                )
                finalized_cnt += 1
                self._push_event(
                    "INFO",
                    f"کات‌آف قسط دوم {anchor_date} ({rep.get('event_ticker')}) بسته شد ({t2_final_stage})؛ قسط اول باز است.",
                    now_utc=dt_now,
                    timeframe=rep.get("timeframe"),
                    target_date=rep.get("target_date"),
                    event_ticker=rep.get("event_ticker"),
                )

        if finalized_cnt > 0:
            self._save_reports(reports)
        return finalized_cnt

    # ---- Full Synchronous Cycle (`run_once_sync`) ----
    def run_once_sync(
        self,
        *,
        ignore_time_window: bool = False,
        reset_day_lock: bool = False,
        now_utc: Optional[datetime.datetime] = None,
        trigger_source: str = "SCHEDULER",
    ) -> Dict[str, Any]:
        with self._cycle_thread_lock:
            dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            now_iso = dt_now.isoformat()
            now_et_dt = dt_now.astimezone(NY_TZ)
            now_et_str = _format_et_str(dt_now)
            today_et_date = now_et_dt.strftime("%Y-%m-%d")

            cfg = self.get_config()

            # Step 0: Automatic 7-Day `17:00 America/New_York` Bitcoin Daily Candle Sync (`17:05 / 17:20 / 18:00 ET` + catch-up)
            # Runs strictly BEFORE position settlement reconciliation and AutoPilot order evaluation!
            price_sync_summary: Optional[Dict[str, Any]] = None
            try:
                price_sync_summary = self.price_sync_manager.maybe_run_scheduled_sync(now_utc=dt_now)
                if price_sync_summary and price_sync_summary.get("synced"):
                    self._push_event(
                        "SUCCESS",
                        str(price_sync_summary.get("message") or "قیمت روزانه ۱۷:۰۰ نیویورک بیت‌کوین به‌روزرسانی شد."),
                        now_utc=dt_now,
                    )
            except Exception as exc:
                self._push_event(
                    "WARN",
                    f"هشدار همگام‌سازی خودکار قیمت ۱۷:۰۰ بیت‌کوین (ادامه امن با آخرین Parquet معتبر): {exc}",
                    now_utc=dt_now,
                )

            # Step A: Always monitor, mark-to-market, Auto-TP & settle open positions 24/7 (even when daily_enabled=False!)
            reconcile_summary = self.reconcile_open_positions(now_utc=dt_now)

            # Finalize any WAITING_FOR_EDGE / WAITING_PULLBACK_ANTI_CHASE / TRANCHE_1_OPEN records past target cutoff
            expired_waiting_cnt = self._finalize_expired_waiting_reports(dt_now, cfg)

            is_manual_run_now = trigger_source == "RUN_NOW"
            should_evaluate_entries = bool(cfg["enabled"]) or is_manual_run_now
            timeframe_outcomes: Dict[str, Any] = {}

            if not should_evaluate_entries:
                summary = {
                    "timestamp_utc": now_iso,
                    "timestamp_et": now_et_str,
                    "trigger_source": trigger_source,
                    "price_sync": price_sync_summary,
                    "reconcile": reconcile_summary,
                    "expired_waiting_finalized": expired_waiting_cnt,
                    "entry_evaluated": False,
                    "reason": "اتوپایلوت خاموش است (فقط پایش ۲۴/۷ و تسویه پوزیشن‌های باز انجام شد).",
                    "timeframes": timeframe_outcomes,
                }
                self._last_check_utc = now_iso
                self._last_check_et = now_et_str
                self._last_cycle_summary = summary
                return summary

            prof, pq_path = self._resolve_active_profile_and_parquet()

            # Optional once-per-ET-day Read-Only Google Sheet sync (safe fallback on private/missing sheet)
            if (
                cfg["auto_sync_sheets"]
                and self.sync_profile_fn is not None
                and str(prof.get("spreadsheet_url") or "").strip() != ""
                and self._last_auto_sync_et_date != today_et_date
            ):
                self._last_auto_sync_et_date = today_et_date
                try:
                    sync_res = self.sync_profile_fn(prof["id"])
                    if sync_res.get("synced"):
                        self._push_event(
                            "INFO",
                            f"همگام‌سازی خودکار Read-Only شیت اکسل بیت‌کوین برای روز {today_et_date} انجام شد.",
                            now_utc=dt_now,
                        )
                        try:
                            post_sheet_ps = self.price_sync_manager.maybe_run_scheduled_sync(now_utc=dt_now)
                            if post_sheet_ps and post_sheet_ps.get("synced"):
                                price_sync_summary = post_sheet_ps
                        except Exception:
                            pass
                except Exception as exc:
                    self._push_event(
                        "WARN",
                        f"همگام‌سازی خودکار شیت رد شد (ادامه امن با آخرین Parquet معتبر): {exc}",
                        now_utc=dt_now,
                    )

            active_timeframes: List[str] = []
            if cfg["daily_enabled"]:
                active_timeframes.append("daily")
            if cfg["weekly_enabled"]:
                active_timeframes.append("weekly")

            for tf in active_timeframes:
                try:
                    tf_res = self._evaluate_timeframe_entry(
                        prof=prof,
                        pq_path=pq_path,
                        timeframe=tf,
                        cfg=cfg,
                        dt_now=dt_now,
                        ignore_time_window=ignore_time_window,
                        reset_day_lock=reset_day_lock,
                        trigger_source=trigger_source,
                    )
                    timeframe_outcomes[tf] = tf_res
                except Exception as exc:
                    err_msg = f"خطا در بررسی افق {tf.upper()}: {exc}"
                    timeframe_outcomes[tf] = {"action": "ERROR", "message": err_msg}
                    self._push_event("ERROR", err_msg, now_utc=dt_now, timeframe=tf)

            summary = {
                "timestamp_utc": now_iso,
                "timestamp_et": now_et_str,
                "trigger_source": trigger_source,
                "ignore_time_window": ignore_time_window,
                "price_sync": price_sync_summary,
                "reconcile": reconcile_summary,
                "expired_waiting_finalized": expired_waiting_cnt,
                "entry_evaluated": True,
                "timeframes": timeframe_outcomes,
            }
            self._last_check_utc = now_iso
            self._last_check_et = now_et_str
            self._last_cycle_summary = summary
            return summary

    def _evaluate_timeframe_entry(
        self,
        *,
        prof: Dict[str, Any],
        pq_path: Path,
        timeframe: str,
        cfg: Dict[str, Any],
        dt_now: datetime.datetime,
        ignore_time_window: bool,
        reset_day_lock: bool,
        trigger_source: str,
    ) -> Dict[str, Any]:
        now_iso = dt_now.isoformat()
        now_et_dt = dt_now.astimezone(NY_TZ)
        now_et_str = _format_et_str(dt_now)
        exec_mode = str(cfg["execution_mode"]).upper()
        kalshi_mode = "live" if exec_mode == "LIVE" else "dry_run"

        if exec_mode == "LIVE" and not self.kalshi_manager.get_public_status().get("connected"):
            msg = "حالت LIVE انتخاب شده اما کلید Kalshi API متصل نیست؛ اجرای سفارش متوقف شد."
            self._push_event("ERROR", msg, now_utc=dt_now, timeframe=timeframe)
            return {"action": "BLOCKED_NO_LIVE_KEY", "message": msg}

        open_ev, target_date, skip_note, mkt_unavail = self._discover_open_event_and_pending_target(
            prof=prof,
            pq_path=pq_path,
            timeframe=timeframe,
            now_utc=dt_now,
        )
        if mkt_unavail:
            msg = skip_note or "داده تابلوی کالشی موقتاً در دسترس نیست (HTTP 429 / خطای شبکه)."
            self._push_event("WARN", msg, now_utc=dt_now, timeframe=timeframe)
            return {
                "action": "MARKET_DATA_UNAVAILABLE",
                "status": "MARKET_DATA_UNAVAILABLE",
                "is_locked_final": False,
                "message": msg,
            }
        if not open_ev or not target_date:
            return {"action": "NO_MATCHED_OPEN_EVENT", "message": skip_note or "رویداد باز منطبق یافت نشد."}

        event_ticker = str(open_ev["event_ticker"])
        series_ticker = str(open_ev["series_ticker"])
        event_settlement_date = str(open_ev.get("settlement_date") or target_date)
        # Date-aware window anchor:
        #   - Daily (`Mon..Sun`): anchored on `target_date` (`T-1 19:30 ET .. T 15:45 ET`).
        #   - Weekly (`Mon..Sun` -> Friday `17:00 ET` contract): opens from `matched_week_start_date`
        #     (`Sunday 19:30 ET`, right after Sunday `17:05 ET` price sync settles the prior week)
        #     through `event_settlement_date` (`Friday 15:45 ET`), with a final-4h expiration guard on auto ticks.
        window_anchor_date = event_settlement_date if timeframe == "weekly" else target_date

        target_window_start_dt, target_window_cutoff_dt = _build_date_aware_window_et(
            window_anchor_date,
            cfg["entry_window_start_et"],
            cfg["entry_window_cutoff_et"],
        )
        if timeframe == "weekly":
            wk_start_iso = str(open_ev.get("matched_week_start_date") or "").strip()
            if wk_start_iso and wk_start_iso <= event_settlement_date:
                try:
                    wk_open_dt, _ = _build_date_aware_window_et(
                        wk_start_iso,
                        cfg["entry_window_start_et"],
                        cfg["entry_window_cutoff_et"],
                    )
                    if wk_open_dt < target_window_cutoff_dt:
                        target_window_start_dt = wk_open_dt
                except Exception:
                    pass
            # Prevent opening a brand-new 7-day weekly position in the final 4 hours before Friday 17:00 ET expiration
            hrs_rem_weekly = self.kalshi_manager.compute_hours_to_1700_et(event_settlement_date, now_utc=dt_now)
            if not ignore_time_window and hrs_rem_weekly is not None and hrs_rem_weekly < 4.0:
                early_weekly_cutoff = datetime.datetime.combine(
                    datetime.date.fromisoformat(event_settlement_date),
                    datetime.time(13, 0, 0),
                    tzinfo=NY_TZ,
                )
                if early_weekly_cutoff < target_window_cutoff_dt and target_window_start_dt < early_weekly_cutoff:
                    target_window_cutoff_dt = early_weekly_cutoff

        _, cutoff_mins, _, _ = _parse_hhmm_minutes(cfg["entry_window_cutoff_et"], "cutoff")
        before_target_window = now_et_dt < target_window_start_dt
        in_target_window = target_window_start_dt <= now_et_dt <= target_window_cutoff_dt
        past_target_cutoff = now_et_dt > target_window_cutoff_dt

        two_tranche_active = bool(timeframe == "daily" and cfg.get("anchor_two_tranche_enabled", True))

        # Step 1 (Part 1): Capture daily reference anchor `$P_0$` from `17:05 ET` `T-1` onward
        # (even before the `19:30 ET` entry window starts!) & compute local 14-day Parquet ATR.
        atr_info = self.compute_atr_14d(prof["id"], pq_path, target_date=target_date)
        atr_14d = float(atr_info["atr_14d"])
        anchor_rec: Optional[Dict[str, Any]] = None
        if timeframe == "daily":
            anchor_rec = self._resolve_or_lock_daily_anchor(
                target_date=target_date,
                event_ticker=event_ticker,
                series_ticker=series_ticker,
                open_ev=open_ev,
                dt_now=dt_now,
            )

        idem_key = f"{timeframe}:{target_date}:{event_ticker}:{exec_mode}"
        reports = self._load_reports()

        active_strategy_mode = str(cfg.get("strategy_mode") or DUAL_V1_STRATEGY_ID).strip().upper()

        if reset_day_lock:
            changed_reset = False
            for r_old in reports:
                same_22_target = (
                    active_strategy_mode == DUAL_V1_STRATEGY_ID
                    and target_date == "2026-12-22"
                    and str(r_old.get("target_date") or "") == "2026-12-22"
                    and str(r_old.get("timeframe") or "daily").lower() == timeframe.lower()
                    and str(r_old.get("execution_mode") or "").upper() == exec_mode.upper()
                )
                if (self._matches_cycle_key(r_old, idem_key) or same_22_target) and (
                    r_old.get("is_locked_final")
                    or r_old.get("status") in TERMINAL_LOCKED_STATUSES
                    or same_22_target
                ):
                    self._cancel_linked_dry_run_orders(r_old)
                    r_old["idempotency_key"] = f"{r_old.get('idempotency_key')}:reset-{uuid.uuid4().hex[:6]}"
                    r_old["cycle_key"] = f"{idem_key}:reset-{uuid.uuid4().hex[:6]}"
                    changed_reset = True
            if changed_reset:
                self._save_reports(reports)

        cycle_state_info = self._resolve_cycle_tranche_state(
            reports=reports,
            cycle_key=idem_key,
            two_tranche_active=two_tranche_active,
            strategy_mode=active_strategy_mode,
            target_date=target_date,
            timeframe=timeframe,
            exec_mode=exec_mode,
        )
        cycle_state = str(cycle_state_info["state"])

        if cycle_state == "CYCLE_COMPLETE":
            primary_locked = cycle_state_info.get("primary_report") or {}
            return {
                "action": "IDEMPOTENT_SKIP",
                "idempotency_key": idem_key,
                "tranche_stage": "CYCLE_COMPLETE",
                "cycle_reason": cycle_state_info.get("reason"),
                "existing_report_id": primary_locked.get("report_id"),
                "existing_status": primary_locked.get("status"),
                "target_date": target_date,
                "event_ticker": event_ticker,
                "anchor_price_p0": (anchor_rec or {}).get("anchor_price_p0"),
                "atr_14d": atr_14d,
                "message": (
                    f"قفل ضدتکرار چرخه کامل است ({idem_key} · {cycle_state_info.get('reason')}) — وضعیت ثبت‌شده: "
                    f"{primary_locked.get('status_label_fa') or primary_locked.get('status')}."
                ),
            }

        # Date-Aware Window Guard on normal scheduler ticks (`ignore_time_window == False`):
        # When `T`'s contract opens at `T-1 17:05..19:29 ET`, `anchor_price_p0` is already locked above,
        # and `WAITING_FOR_WINDOW` is returned without burning any lock!
        if not ignore_time_window and before_target_window and cycle_state == "NO_POSITION":
            msg_wait_win = (
                f"رویداد {event_ticker} برای تاریخ هدف {window_anchor_date} باز شده اما هنوز به پنجره ورود "
                f"({target_window_start_dt.strftime('%Y-%m-%d %H:%M')} تا "
                f"{target_window_cutoff_dt.strftime('%Y-%m-%d %H:%M')} ET) نرسیده‌ایم "
                f"(ساعت فعلی: {now_et_dt.strftime('%Y-%m-%d %H:%M')} ET)."
            )
            return {
                "action": "WAITING_FOR_WINDOW",
                "status": "WAITING_FOR_WINDOW",
                "is_locked_final": False,
                "target_date": target_date,
                "window_anchor_date": window_anchor_date,
                "window_start_et": _format_et_str(target_window_start_dt),
                "window_cutoff_et": _format_et_str(target_window_cutoff_dt),
                "event_ticker": event_ticker,
                "anchor_price_p0": (anchor_rec or {}).get("anchor_price_p0"),
                "anchor_source": (anchor_rec or {}).get("anchor_source"),
                "atr_14d": atr_14d,
                "message": msg_wait_win,
            }

        # Resolve configured formula (or `auto_top1_ensemble`)
        conf_chain_id = cfg["weekly_chain_id"] if timeframe == "weekly" else cfg["daily_chain_id"]
        target_chain, ens_id, chains_state, top1_meta = self._resolve_chain_for_autopilot(
            profile_id=prof["id"],
            pq_path=pq_path,
            timeframe=timeframe,
            configured_chain_id=conf_chain_id,
            target_date=target_date,
        )
        fallback_builtin = next(
            (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
            target_chain,
        )
        steps = (
            fallback_builtin["steps"]
            if (target_chain.get("is_empty") and not target_chain.get("steps"))
            else target_chain["steps"]
        )
        min_s = int(target_chain.get("min_samples", 4 if timeframe == "weekly" else 5))
        max_c = target_chain.get("max_cap")
        ord_m = str(target_chain.get("order_mode") or "priority")
        cs_enabled = bool(cfg["consensus_sizing_enabled"])

        live_spot_est = self._estimate_event_live_spot(open_ev, event_ticker, series_ticker)
        locked_anchor_p0 = (
            float(anchor_rec["anchor_price_p0"])
            if (anchor_rec and _clean_num(anchor_rec.get("anchor_price_p0"), 0.0, 2) > 0.0)
            else None
        )
        daily_ref_p0 = locked_anchor_p0 if locked_anchor_p0 is not None else live_spot_est

        # Strict Walk-Forward execution (`include_today=False` -> `Date < Target` across all 7 days / `Week_End_Date < Target`)
        initial_auto = self.smart_engine.run_auto_for_target(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            target_date=target_date,
            chain_steps=steps,
            min_samples=min_s,
            max_cap=max_c,
            include_today=False,
            order_mode=ord_m,
            timeframe=timeframe,
            live_implied_spot=daily_ref_p0,
            reference_chains=chains_state["chains"],
            ensemble_id=ens_id,
            consensus_sizing_enabled=cs_enabled,
        )

        init_kt = initial_auto["kalshi_targets"]
        use_live_daily_p0 = (
            timeframe == "daily"
            and init_kt.get("actual_open_price") is None
            and daily_ref_p0 is not None
            and daily_ref_p0 > 0
        )
        if use_live_daily_p0 and (
            init_kt.get("base_price_source") != "kalshi_implied_spot"
            or abs(float(init_kt.get("base_price") or 0.0) - float(daily_ref_p0)) > 1e-2
        ):
            auto_res = self.smart_engine.run_auto_for_target(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=target_date,
                chain_steps=steps,
                min_samples=min_s,
                max_cap=max_c,
                include_today=False,
                order_mode=ord_m,
                custom_base_price=daily_ref_p0,
                timeframe=timeframe,
                live_implied_spot=daily_ref_p0,
                reference_chains=chains_state["chains"],
                ensemble_id=ens_id,
                consensus_sizing_enabled=cs_enabled,
            )
            auto_res["kalshi_targets"]["base_price_source"] = "kalshi_implied_spot"
        else:
            auto_res = initial_auto

        kalshi_targets = auto_res["kalshi_targets"]
        consensus_sizing = auto_res.get("consensus_sizing") or kalshi_targets.get("consensus_sizing") or {}
        predicted_dir = str(auto_res["predicted_dir"]).upper()
        recommended_side = "NO" if predicted_dir == "DOWN" else "YES"
        member_votes = self._extract_member_votes_snapshot(auto_res)

        def _recompute_targets(live_spot: float) -> Dict[str, Any]:
            eff_p0 = locked_anchor_p0 if (timeframe == "daily" and locked_anchor_p0 is not None) else live_spot
            r_upd = self.smart_engine.run_auto_for_target(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=target_date,
                chain_steps=steps,
                min_samples=min_s,
                max_cap=max_c,
                include_today=False,
                order_mode=ord_m,
                custom_base_price=eff_p0 if timeframe == "daily" else None,
                timeframe=timeframe,
                live_implied_spot=eff_p0,
                reference_chains=chains_state["chains"],
                ensemble_id=ens_id,
                consensus_sizing_enabled=cs_enabled,
            )["kalshi_targets"]
            if timeframe == "daily":
                r_upd["base_price_source"] = "kalshi_implied_spot"
            return r_upd

        live_bal: Optional[float] = None
        if exec_mode == "LIVE":
            try:
                live_bal = self.kalshi_manager.fetch_live_balance()["balance_dollars"]
            except Exception:
                live_bal = None

        # Use shared KalshiTradingManager board matcher & cache (with automatic HTTP 429 cache fallback)
        eff_daily_series = (
            series_ticker if timeframe == "daily" else str(prof.get("kalshi_daily_series") or "KXBTCD")
        )
        eff_weekly_series = (
            series_ticker if timeframe == "weekly" else str(prof.get("kalshi_weekly_series") or "KXBTCW")
        )
        board = self.kalshi_manager.fetch_and_match_markets(
            target_date=target_date,
            kalshi_targets=kalshi_targets,
            daily_series=eff_daily_series,
            weekly_series=eff_weekly_series,
            selected_event_ticker=event_ticker,
            execution_mode=kalshi_mode,
            live_balance_usd=live_bal,
            force_refresh=False,
            timeframe=timeframe,
            recompute_targets_fn=_recompute_targets if not use_live_daily_p0 else None,
            now_utc=dt_now,
            source_mode="auto",
            consensus_sizing_enabled=cs_enabled,
        )
        if board.get("updated_kalshi_targets"):
            kalshi_targets = board["updated_kalshi_targets"]

        # ---- Guard: HTTP 429 / Offline Board / Zero Active `Ask > 0` Quotes (`MARKET_DATA_UNAVAILABLE`) ----
        if board.get("market_board_status") == "offline" or board.get("board_error"):
            msg_off = (
                f"عدم دسترسی موقت به تابلوی کالشی برای {event_ticker} ({board.get('board_error')})؛ "
                "روز قفل نشد و در تیک بعدی تلاش مجدد انجام می‌شود."
            )
            self._push_event(
                "WARN",
                msg_off,
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": "MARKET_DATA_UNAVAILABLE",
                "status": "MARKET_DATA_UNAVAILABLE",
                "is_locked_final": False,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "active_ask_count": 0,
                "message": msg_off,
            }

        tradable_markets = [m for m in (board.get("markets") or []) if m.get("is_tradable")]
        ask_key = "yes_ask_cents" if recommended_side == "YES" else "no_ask_cents"
        bid_key = "yes_bid_cents" if recommended_side == "YES" else "no_bid_cents"
        active_ask_markets = [
            m
            for m in tradable_markets
            if m.get(ask_key) is not None and 0.0 < float(m[ask_key]) < 100.0
        ]
        if len(active_ask_markets) == 0:
            msg_no_ask = (
                f"هیچ مظنه Ask فعالی (Ask > 0) روی استرایک‌های {event_ticker} یافت نشد "
                "(احتمال خالی بودن موقت اردربوک یا محدودیت نرخ ۴۲۹)؛ قفل روز نسوخت و در تیک بعد مجدداً بررسی می‌شود."
            )
            self._push_event(
                "WARN",
                msg_no_ask,
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": "MARKET_DATA_UNAVAILABLE",
                "status": "MARKET_DATA_UNAVAILABLE",
                "is_locked_final": False,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "active_ask_count": 0,
                "message": msg_no_ask,
            }

        # Ensure `anchor_rec` (including `anchor_ticker` backfill without altering `anchor_price_p0`),
        # `spot_now`, `p0_implied_cents`, and `live_implied_move_usd` are resolved once live board quotes are confirmed
        board_implied_spot = _clean_opt_num(board.get("implied_spot_price"), 2) or live_spot_est
        if timeframe == "daily":
            anchor_rec = self._resolve_or_lock_daily_anchor(
                target_date=target_date,
                event_ticker=event_ticker,
                series_ticker=series_ticker,
                open_ev=open_ev,
                dt_now=dt_now,
                live_spot_override=board_implied_spot or _clean_num(board.get("base_price"), 0.0, 2),
                markets_override=tradable_markets,
                predicted_dir=predicted_dir,
            )

        anchor_p0_val = float(
            (anchor_rec or {}).get("anchor_price_p0")
            or board.get("base_price")
            or kalshi_targets.get("base_price")
            or 95000.0
        )
        anchor_source_val = str((anchor_rec or {}).get("anchor_source") or "FALLBACK_LIVE_ATM")
        spot_now_val = float(board_implied_spot or anchor_p0_val)
        favorable_move_atr = compute_favorable_move_atr(
            predicted_dir=predicted_dir,
            spot_now=spot_now_val,
            anchor_p0=anchor_p0_val,
            atr_14d=atr_14d,
        )

        live_p0_metrics = compute_live_p0_board_metrics(
            markets=tradable_markets,
            anchor_price_p0=anchor_p0_val,
            predicted_dir=predicted_dir,
            spot_now=spot_now_val,
            fallback_atr_14d=atr_14d,
            locked_anchor_ticker=(anchor_rec or {}).get("anchor_ticker"),
        )
        volatility_source = str(live_p0_metrics["volatility_source"])
        p0_implied_cents: Optional[float] = live_p0_metrics.get("p0_implied_cents")
        live_implied_move_usd = float(live_p0_metrics["live_implied_move_usd"])
        effective_move_ratio = float(live_p0_metrics["effective_move_ratio"])
        use_live_p0_gates = bool(
            volatility_source == "KALSHI_LIVE_LADDER" and p0_implied_cents is not None
        )
        anchor_ticker_val = (
            (anchor_rec or {}).get("anchor_ticker")
            or live_p0_metrics.get("anchor_ticker")
        )
        anchor_strike_val = _clean_opt_num(
            (anchor_rec or {}).get("anchor_strike_val")
            or live_p0_metrics.get("anchor_strike_val"),
            2,
        )
        anchor_init_ask_c = _clean_opt_num(
            (anchor_rec or {}).get("anchor_initial_ask_cents")
            or live_p0_metrics.get("nearest_anchor_dir_ask_cents"),
            2,
        )

        anti_chase_max = float(cfg.get("anti_chase_max_atr", 0.60))
        anti_chase_recovery = min(ANTI_CHASE_RECOVERY_ATR, anti_chase_max)
        gift_boost_thresh = float(cfg.get("gift_boost_atr", 0.25))
        w1_cfg = float(cfg.get("tranche1_weight", 0.60))
        w2_cfg = round(max(0.0, 1.0 - w1_cfg), 4)

        if timeframe == "daily" or not cfg.get("daily_enabled", False):
            self._last_anchor_telemetry = {
                "timeframe": timeframe,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "predicted_dir": predicted_dir,
                "anchor_price_p0": round(anchor_p0_val, 2),
                "anchor_source": anchor_source_val,
                "anchor_ticker": anchor_ticker_val,
                "anchor_strike_val": anchor_strike_val,
                "anchor_initial_ask_cents": anchor_init_ask_c,
                "anchor_current_ask_cents": live_p0_metrics.get("anchor_current_ask_cents"),
                "spot_now": round(spot_now_val, 2),
                "p0_implied_cents": p0_implied_cents,
                "p0_interp_mode": live_p0_metrics.get("p0_interp_mode"),
                "live_implied_move_usd": live_implied_move_usd,
                "volatility_source": volatility_source,
                "liquid_strikes_count": int(live_p0_metrics.get("liquid_strikes_count") or 0),
                "effective_move_ratio": effective_move_ratio,
                "atr_14d": atr_14d,
                "atr_samples": int(atr_info.get("samples_used") or 0),
                "favorable_move_atr": favorable_move_atr,
                "updated_at_et": now_et_str,
            }

        eff_cs = board.get("consensus_sizing") or consensus_sizing
        min_edge_c = float(cfg["min_net_edge_cents"])
        min_ev_d = float(cfg.get("min_ev_per_dollar", STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR))
        k_st = self.kalshi_manager.get_public_status()
        horizon_cfg_budget = (
            float(cfg.get("weekly_max_budget_usd") or cfg["max_budget_usd"])
            if timeframe == "weekly"
            else float(cfg.get("daily_max_budget_usd") or cfg["max_budget_usd"])
        )
        eff_max_budget = min(horizon_cfg_budget, float(k_st["max_order_usd"]))
        sizing_ctx = board.get("sizing_context") or {}
        bankroll_usd = float(sizing_ctx.get("bankroll_usd") or k_st["paper_available_usd"] or 1000.0)
        rem_daily_usd = float(sizing_ctx.get("remaining_daily_exposure_usd") or k_st["max_daily_exposure_usd"] or 200.0)
        eff_mult_val = float(eff_cs.get("effective_multiplier") or 1.0) if cs_enabled else 1.0
        full_effective_budget_usd = round(
            max(
                0.0,
                min(
                    eff_max_budget * eff_mult_val,
                    rem_daily_usd,
                    bankroll_usd,
                    float(k_st["max_order_usd"]),
                ),
            ),
            2,
        )

        # Near-`$P_0$` qualifying strike detector (`Ask <= 62¢` & `EV/$ >= 15%` near `anchor_p0`)
        near_p0_band_usd = max(
            1000.0,
            round(0.75 * live_implied_move_usd, 2),
            round(0.75 * atr_14d, 2),
        )
        near_p0_markets: List[Dict[str, Any]] = []
        has_near_p0_ev_strike = False
        for m_cand in active_ask_markets:
            if not is_directional_threshold_market(m_cand):
                continue
            fl_s = m_cand.get("floor_strike")
            if fl_s is None or abs(float(fl_s) - anchor_p0_val) > near_p0_band_usd + 1e-6:
                continue
            near_p0_markets.append(m_cand)
            s_ask = m_cand.get(ask_key)
            s_bid = m_cand.get(bid_key)
            if s_ask is None or s_bid is None:
                continue
            s_ask_i = int(round(float(s_ask)))
            s_spread = float(s_ask) - float(s_bid)
            if s_ask_i < STRATEGY4_MIN_ASK_CENTS or s_ask_i > STRATEGY4_MAX_ASK_CENTS or s_spread > 12.0 + 1e-9:
                continue
            q_m = float(m_cand["fair_yes_prob"] if recommended_side == "YES" else m_cand["fair_no_prob"])
            ev_chk_m = compute_strategy4_ev_metrics(q_model=q_m, ask_cents=s_ask_i, contracts=1)
            if (
                ev_chk_m["net_edge_cents"] >= min_edge_c - 1e-9
                and ev_chk_m["ev_per_dollar"] >= max(0.15, min_ev_d) - 1e-9
            ):
                has_near_p0_ev_strike = True

        best_cand_snap: Optional[Dict[str, Any]] = None
        clamp_t_cands = [
            m
            for m in active_ask_markets
            if is_directional_threshold_market(m)
            and m.get(ask_key) is not None
            and float(STRATEGY4_MIN_ASK_CENTS) - 1e-9 <= float(m[ask_key]) <= float(STRATEGY4_MAX_ASK_CENTS) + 1e-9
        ]
        snap_pool = clamp_t_cands if clamp_t_cands else [
            m for m in active_ask_markets if m.get("signal_metrics", {}).get("net_edge_cents") is not None
        ]
        if snap_pool:
            best_m = max(
                snap_pool,
                key=lambda m: (
                    float(m.get("signal_ev_per_dollar") if m.get("signal_ev_per_dollar") is not None else -1.0),
                    float((m.get("signal_metrics") or {}).get("net_edge_cents") or -100.0),
                ),
            )
            sm = best_m.get("signal_metrics") or {}
            best_cand_snap = {
                "ticker": best_m["ticker"],
                "strike_display": best_m["strike_display"],
                "side": recommended_side,
                "ask_cents": sm.get("price_cents"),
                "fair_cents": best_m["fair_no_cents"] if recommended_side == "NO" else best_m["fair_yes_cents"],
                "net_edge_cents": _clean_num(sm.get("net_edge_cents"), 0.0, 2),
                "ev_per_dollar": _clean_num(best_m.get("signal_ev_per_dollar"), 0.0, 4),
                "spread_cents": _clean_opt_num(best_m.get("signal_spread_cents"), 2),
                "win_twins": best_m["no_win_count"] if recommended_side == "NO" else best_m["yes_win_count"],
                "total_twins": best_m["total_twins"],
            }

        d_target_obj = datetime.date.fromisoformat(target_date.strip())
        now_et_mins = now_et_dt.hour * 60 + now_et_dt.minute
        is_target_day_et = now_et_dt.date() == d_target_obj

        # =====================================================================
        # BRANCH B: TRANCHE 2 (`40%`) EVALUATION WHEN `TRANCHE_1_OPEN`
        # =====================================================================
        if cycle_state == "TRANCHE_1_OPEN":
            t1_report = cycle_state_info["t1_report"]
            t1_id = str(t1_report["report_id"])
            was_t2_ac = bool(t1_report.get("t2_anti_chase_triggered"))
            if use_live_p0_gates:
                t2_ac_blocked = (float(p0_implied_cents) > P0_ANTI_CHASE_LOCK_CENTS) or (
                    was_t2_ac and float(p0_implied_cents) > P0_ANTI_CHASE_UNLOCK_CENTS
                )
            else:
                t2_ac_blocked = (effective_move_ratio > anti_chase_max) or (
                    was_t2_ac and effective_move_ratio > anti_chase_recovery
                )

            if t2_ac_blocked:
                ac_metric_txt = (
                    f"p0_implied_cents={float(p0_implied_cents):.1f}¢ > {P0_ANTI_CHASE_UNLOCK_CENTS:.0f}¢ (سقف قفل {P0_ANTI_CHASE_LOCK_CENTS:.0f}¢)"
                    if use_live_p0_gates
                    else f"effective_move_ratio={effective_move_ratio:+.2f} > {anti_chase_recovery:.2f} (سقف {anti_chase_max:.2f} ATR)"
                )
                if not ignore_time_window and past_target_cutoff:
                    t1_report["tranche_stage"] = "T2_SKIPPED_ANTI_CHASE"
                    t1_report["t2_anti_chase_triggered"] = True
                    t1_report["t2_waiting_status"] = "T2_SKIPPED_ANTI_CHASE"
                    t1_report["last_favorable_move_atr"] = favorable_move_atr
                    t1_report["last_p0_implied_cents"] = p0_implied_cents
                    t1_report["updated_at_utc"] = now_iso
                    t1_report["updated_at_et"] = now_et_str
                    msg_t2_skip_ac = (
                        f"کات‌آف ۱۵:۴۵ ET گذشت و احتمال ضمنی لنگر ({ac_metric_txt}) اصلاح نکرد؛ "
                        "قسط دوم ۴۰٪ برای همیشه بسته شد (T2_SKIPPED_ANTI_CHASE) و پوزیشن قسط اول باز می‌ماند."
                    )
                    t1_report.setdefault("decision_log", []).append(f"[{now_et_str}] {msg_t2_skip_ac}")
                    self._upsert_report(reports, t1_report)
                    self._push_event(
                        "WARN",
                        f"{event_ticker} ({target_date}): {msg_t2_skip_ac}",
                        now_utc=dt_now,
                        timeframe=timeframe,
                        target_date=target_date,
                        event_ticker=event_ticker,
                    )
                    return {
                        "action": "T2_SKIPPED_ANTI_CHASE",
                        "status": "T2_SKIPPED_ANTI_CHASE",
                        "report_id": t1_id,
                        "is_locked_final": True,
                        "tranche_stage": "T2_SKIPPED_ANTI_CHASE",
                        "target_date": target_date,
                        "event_ticker": event_ticker,
                        "anchor_price_p0": anchor_p0_val,
                        "anchor_ticker": anchor_ticker_val,
                        "p0_implied_cents": p0_implied_cents,
                        "live_implied_move_usd": live_implied_move_usd,
                        "volatility_source": volatility_source,
                        "effective_move_ratio": effective_move_ratio,
                        "atr_14d": atr_14d,
                        "favorable_move_atr": favorable_move_atr,
                        "message": msg_t2_skip_ac,
                    }

                msg_t2_wait_ac = (
                    f"قفل ضدتعقیب روی قسط دوم فعال شد ({ac_metric_txt})؛ "
                    f"ورود قسط دوم ۴۰٪ تا پولبک به ≤ {'۶۳¢' if use_live_p0_gates else f'{anti_chase_recovery:.2f} ATR'} متوقف است."
                )
                t1_report["t2_anti_chase_triggered"] = True
                t1_report["t2_waiting_status"] = "WAITING_PULLBACK_ANTI_CHASE"
                t1_report["last_favorable_move_atr"] = favorable_move_atr
                t1_report["last_p0_implied_cents"] = p0_implied_cents
                t1_report["updated_at_utc"] = now_iso
                t1_report["updated_at_et"] = now_et_str
                if not was_t2_ac:
                    t1_report.setdefault("decision_log", []).append(f"[{now_et_str}] {msg_t2_wait_ac}")
                self._upsert_report(reports, t1_report)
                return {
                    "action": "WAITING_PULLBACK_ANTI_CHASE",
                    "status": "WAITING_PULLBACK_ANTI_CHASE",
                    "report_id": t1_id,
                    "is_locked_final": False,
                    "tranche_stage": "TRANCHE_1_OPEN",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "anchor_price_p0": anchor_p0_val,
                    "anchor_ticker": anchor_ticker_val,
                    "p0_implied_cents": p0_implied_cents,
                    "live_implied_move_usd": live_implied_move_usd,
                    "volatility_source": volatility_source,
                    "effective_move_ratio": effective_move_ratio,
                    "atr_14d": atr_14d,
                    "favorable_move_atr": favorable_move_atr,
                    "message": msg_t2_wait_ac,
                }

            if was_t2_ac:
                t1_report["t2_anti_chase_triggered"] = False
                t1_report["t2_waiting_status"] = None

            if not ignore_time_window and past_target_cutoff:
                t1_report["tranche_stage"] = "T2_SKIPPED_NO_EDGE"
                t1_report["t2_waiting_status"] = "T2_SKIPPED_NO_EDGE"
                t1_report["updated_at_utc"] = now_iso
                t1_report["updated_at_et"] = now_et_str
                self._upsert_report(reports, t1_report)
                return {
                    "action": "PAST_ENTRY_CUTOFF",
                    "report_id": t1_id,
                    "is_locked_final": True,
                    "tranche_stage": "T2_SKIPPED_NO_EDGE",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": f"پنجره قسط دوم {target_date} در ساعت {cfg['entry_window_cutoff_et']} ET بسته شد.",
                }

            # Session Timing Rules for Tranche 2 (`40%`):
            #   - London Open (`02:30..04:30 ET` on `T`): `p0_implied_cents <= 53.0` (or `effective_move_ratio <= 0.10` fallback)
            #     OR `>= 6¢` Ask drop on T1 anchor strike in `[14..62¢]`.
            #   - NY Session (`08:35..cutoff ET` on `T`, or `ignore_time_window=True`): `p0_implied_cents <= 60.0`
            #     OR (`<= 68.0` with near-`$P_0$` `Ask <= 62¢` & `EV/$ >= 15%` strike).
            is_london_t2 = is_target_day_et and (2 * 60 + 30 <= now_et_mins <= 4 * 60 + 30)
            is_ny_t2 = ignore_time_window or (is_target_day_et and (8 * 60 + 35 <= now_et_mins <= cutoff_mins))

            t1_legs = list(t1_report.get("legs") or [])
            t1_anchor_leg = next(
                (lg for lg in t1_legs if lg.get("role") == "anchor_atm"),
                t1_legs[0] if t1_legs else None,
            )
            anchor_ask_dropped_6c = False
            cur_t1_anchor_ask_c: Optional[int] = None
            if t1_anchor_leg is not None:
                t1_tkr = str(t1_anchor_leg.get("ticker") or "")
                t1_side = str(t1_anchor_leg.get("side") or recommended_side).upper()
                t1_entry_c = int(round(float(t1_anchor_leg.get("entry_price_cents") or 0)))
                t1_m_now = next((m for m in tradable_markets if str(m.get("ticker")) == t1_tkr), None)
                if t1_m_now is not None:
                    raw_cur_a = t1_m_now.get("yes_ask_cents" if t1_side == "YES" else "no_ask_cents")
                    if raw_cur_a is not None:
                        cur_t1_anchor_ask_c = int(round(float(raw_cur_a)))
                        if (
                            STRATEGY4_MIN_ASK_CENTS <= cur_t1_anchor_ask_c <= STRATEGY4_MAX_ASK_CENTS
                            and (t1_entry_c - cur_t1_anchor_ask_c) >= 6
                        ):
                            anchor_ask_dropped_6c = True

            london_start_dt = datetime.datetime.combine(d_target_obj, datetime.time(2, 30, 0), tzinfo=NY_TZ)
            t1_opened_before_london = True
            try:
                t1_created_raw = str(t1_report.get("created_at_utc") or "").replace("Z", "+00:00")
                if t1_created_raw:
                    t1_created_dt = datetime.datetime.fromisoformat(t1_created_raw)
                    if t1_created_dt.tzinfo is None:
                        t1_created_dt = t1_created_dt.replace(tzinfo=datetime.timezone.utc)
                    t1_opened_before_london = t1_created_dt.astimezone(NY_TZ) < london_start_dt
            except Exception:
                t1_opened_before_london = True

            t2_session_tag = "NY_0835"
            if is_london_t2:
                t2_session_tag = "LONDON_PULLBACK"
                if use_live_p0_gates:
                    london_ok = (
                        t1_opened_before_london and float(p0_implied_cents) <= P0_LONDON_PULLBACK_MAX_CENTS
                    ) or anchor_ask_dropped_6c
                else:
                    london_ok = (
                        t1_opened_before_london and effective_move_ratio <= 0.10
                    ) or anchor_ask_dropped_6c
                if not london_ok:
                    lnd_cur_txt = (
                        f"P₀={float(p0_implied_cents):.1f}¢ > {P0_LONDON_PULLBACK_MAX_CENTS:.0f}¢"
                        if use_live_p0_gates
                        else f"move_ratio={effective_move_ratio:+.2f} > 0.10"
                    )
                    msg_lnd = (
                        f"قسط اول باز است (TRANCHE_1_OPEN)؛ در پنجره لندن (02:30..04:30 ET) منتظر پولبک به نزدیکی لنگر "
                        f"({lnd_cur_txt}) یا افت ۶¢ استرایک لنگر هستیم."
                    )
                    return {
                        "action": "WAITING_LONDON_PULLBACK",
                        "status": "TRANCHE_1_OPEN",
                        "report_id": t1_id,
                        "is_locked_final": False,
                        "tranche_stage": "TRANCHE_1_OPEN",
                        "target_date": target_date,
                        "event_ticker": event_ticker,
                        "anchor_price_p0": anchor_p0_val,
                        "anchor_ticker": anchor_ticker_val,
                        "p0_implied_cents": p0_implied_cents,
                        "live_implied_move_usd": live_implied_move_usd,
                        "volatility_source": volatility_source,
                        "effective_move_ratio": effective_move_ratio,
                        "atr_14d": atr_14d,
                        "favorable_move_atr": favorable_move_atr,
                        "message": msg_lnd,
                    }
            elif is_ny_t2:
                t2_session_tag = "NY_0835"
                if use_live_p0_gates:
                    ny_ok = (float(p0_implied_cents) <= P0_NY_DIRECT_MAX_CENTS) or (
                        float(p0_implied_cents) <= P0_ANTI_CHASE_LOCK_CENTS and has_near_p0_ev_strike
                    )
                else:
                    ny_ok = (effective_move_ratio <= 0.35) or (
                        effective_move_ratio <= anti_chase_max and has_near_p0_ev_strike
                    )
                if not ny_ok:
                    ny_cur_txt = (
                        f"P₀={float(p0_implied_cents):.1f}¢ > {P0_NY_DIRECT_MAX_CENTS:.0f}¢"
                        if use_live_p0_gates
                        else f"move_ratio={effective_move_ratio:+.2f} > 0.35"
                    )
                    msg_ny_wait = (
                        f"قسط اول باز است (TRANCHE_1_OPEN)؛ در سشن نیویورک احتمال لنگر ({ny_cur_txt}) بالاست "
                        "و استرایک معتبر نزدیک P₀ با Ask ≤ ۶۲¢ و EV/$ ≥ ۱۵٪ یافت نشد (در انتظار اصلاح قیمت)."
                    )
                    return {
                        "action": "WAITING_NY_PULLBACK",
                        "status": "TRANCHE_1_OPEN",
                        "report_id": t1_id,
                        "is_locked_final": False,
                        "tranche_stage": "TRANCHE_1_OPEN",
                        "target_date": target_date,
                        "event_ticker": event_ticker,
                        "anchor_price_p0": anchor_p0_val,
                        "anchor_ticker": anchor_ticker_val,
                        "p0_implied_cents": p0_implied_cents,
                        "live_implied_move_usd": live_implied_move_usd,
                        "volatility_source": volatility_source,
                        "effective_move_ratio": effective_move_ratio,
                        "atr_14d": atr_14d,
                        "favorable_move_atr": favorable_move_atr,
                        "message": msg_ny_wait,
                    }
            else:
                msg_hold_t2 = (
                    f"قسط اول ۶۰٪ فعال است (TRANCHE_1_OPEN)؛ در کمین پنجره پولبک لندن (02:30..04:30 ET) "
                    f"یا سشن صبح نیویورک (08:35..{cfg['entry_window_cutoff_et']} ET) برای شلیک قسط دوم ۴۰٪."
                )
                return {
                    "action": "WAITING_FOR_TRANCHE_2_WINDOW",
                    "status": "TRANCHE_1_OPEN",
                    "report_id": t1_id,
                    "is_locked_final": False,
                    "tranche_stage": "TRANCHE_1_OPEN",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "anchor_price_p0": anchor_p0_val,
                    "anchor_ticker": anchor_ticker_val,
                    "p0_implied_cents": p0_implied_cents,
                    "live_implied_move_usd": live_implied_move_usd,
                    "volatility_source": volatility_source,
                    "effective_move_ratio": effective_move_ratio,
                    "atr_14d": atr_14d,
                    "favorable_move_atr": favorable_move_atr,
                    "message": msg_hold_t2,
                }

            # Hard combined budget cap: `t1_spent_usd + t2_total_cost_usd <= full_effective_budget_usd <= max_order_usd`
            t1_spent_usd = _clean_num(t1_report.get("total_cost_usd"), 0.0, 2)
            saved_cycle_eff = _clean_num(
                t1_report.get("cycle_effective_budget_usd"),
                full_effective_budget_usd,
                2,
            )
            cycle_hard_cap = min(
                full_effective_budget_usd,
                saved_cycle_eff if saved_cycle_eff > 0 else full_effective_budget_usd,
                eff_max_budget,
                float(k_st["max_order_usd"]),
            )
            hard_rem_usd = round(max(0.0, cycle_hard_cap - t1_spent_usd), 2)
            t2_budget_usd = round(min(round(cycle_hard_cap * w2_cfg, 2), hard_rem_usd), 2)
            if t2_budget_usd < 0.20:
                t1_report["tranche_stage"] = "CYCLE_COMPLETE"
                self._upsert_report(reports, t1_report)
                return {
                    "action": "IDEMPOTENT_SKIP",
                    "report_id": t1_id,
                    "tranche_stage": "CYCLE_COMPLETE",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": "بودجه باقیمانده قسط دوم کمتر از حداقل ۱ قرارداد است؛ چرخه بسته شد.",
                }

            in_ny_conditional_band = (
                float(p0_implied_cents) > P0_NY_DIRECT_MAX_CENTS
                if use_live_p0_gates
                else (effective_move_ratio > 0.35)
            )
            t2_markets_pool = (
                near_p0_markets
                if (is_ny_t2 and in_ny_conditional_band and near_p0_markets)
                else active_ask_markets
            )
            s4_t2_plan = KalshiTradingManager.select_adaptive_hybrid_strategy4(
                markets=t2_markets_pool,
                predicted_dir=predicted_dir,
                bankroll_usd=bankroll_usd,
                max_order_usd=float(k_st["max_order_usd"]),
                remaining_daily_exposure_usd=rem_daily_usd,
                max_budget_usd=eff_max_budget,
                consensus_sizing=eff_cs,
                smart_sizing_enabled=cs_enabled,
                min_net_edge_cents=min_edge_c,
                min_ev_per_dollar=min_ev_d,
                auto_tp_enabled=bool(cfg["auto_tp_enabled"]),
                max_spread_cents=12.0,
                tranche_budget_override_usd=t2_budget_usd,
            )
            t2_plan_legs = [
                lg
                for lg in (s4_t2_plan.get("legs") or [])
                if lg is not None and int(lg.get("contracts") or 0) >= 1
            ]
            if not s4_t2_plan.get("available") or not t2_plan_legs:
                msg_t2_no_edge = (
                    f"پنجره قسط دوم فعال است اما در بودجه ${t2_budget_usd:.2f} استرایک واجد شرایط [۱۴¢..۶۲¢] با EV/$ ≥ +{min_ev_d*100:.0f}% یافت نشد (تلاش مجدد در تیک بعد)."
                )
                return {
                    "action": "WAITING_FOR_EDGE",
                    "status": "WAITING_FOR_EDGE",
                    "report_id": t1_id,
                    "is_locked_final": False,
                    "tranche_stage": "TRANCHE_1_OPEN",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "anchor_price_p0": anchor_p0_val,
                    "atr_14d": atr_14d,
                    "favorable_move_atr": favorable_move_atr,
                    "message": msg_t2_no_edge,
                }

            t2_payload: List[Dict[str, Any]] = [
                {
                    "bucket_index": lg.get("bucket_index"),
                    "role": lg["role"],
                    "ticker": lg["ticker"],
                    "side": lg["side"],
                    "count": int(lg["contracts"]),
                    "price_cents": int(lg["price_cents"]),
                    "bid_cents": lg.get("bid_cents"),
                    "time_in_force": "good_till_canceled",
                    "strike_type": lg.get("strike_type"),
                    "floor_strike": lg.get("floor_strike"),
                    "cap_strike": lg.get("cap_strike"),
                    "fair_cents": lg.get("fair_cents"),
                    "total_twins": lg.get("total_twins"),
                    "win_twins": lg.get("win_twins"),
                }
                for lg in t2_plan_legs
            ]
            exec_t2 = self.kalshi_manager.execute_strategy4_basket(
                mode=kalshi_mode,
                legs=t2_payload,
                confirm_live=(exec_mode == "LIVE"),
                target_date=target_date,
                predicted_dir=predicted_dir,
                auto_tp_enabled=bool(cfg["auto_tp_enabled"]),
                maker_first_enabled=bool(cfg.get("maker_first_enabled", True)),
                maker_wait_sec=float(cfg.get("maker_wait_sec", 5.0)),
                max_budget_usd=t2_budget_usd,
                attempt_seed=f"{idem_key}:T2",
                sleep_fn=time.sleep,
                allow_additional_tranche=True,
            )

            mkt_by_tkr = {m["ticker"]: m for m in tradable_markets}
            t2_journal_legs: List[Dict[str, Any]] = []
            for plan_lg, pay_lg, ord_res in zip(t2_plan_legs, t2_payload, exec_t2["results"]):
                tkr = str(plan_lg["ticker"])
                side = str(plan_lg["side"]).upper()
                live_m = mkt_by_tkr.get(tkr) or {}
                cur_bid = live_m.get("yes_bid_cents") if side == "YES" else live_m.get("no_bid_cents")
                if kalshi_mode == "dry_run":
                    rec = ord_res["order"]
                    oid = str(rec["order_id"])
                    tp_oid = None
                    filled_cnt = int(ord_res.get("filled_contracts") or pay_lg["count"])
                    rem_cnt = 0
                    exec_cnt = filled_cnt
                    actual_p = int(rec["price_cents"])
                    actual_fee = _clean_num(rec["fee_dollars"], 0.0, 2)
                    actual_cost = _clean_num(rec["total_cost_usd"], 0.0, 2)
                    l_stat = "RESTING" if rec.get("status") == "resting" else "OPEN"
                    entry_mode_val = "DRY_RUN"
                else:
                    oid = str(ord_res.get("order_id") or "")
                    tp_resp_obj = (ord_res.get("auto_tp_order") or {}).get("response") or {}
                    tp_ord = tp_resp_obj.get("order") if isinstance(tp_resp_obj.get("order"), dict) else tp_resp_obj
                    tp_oid = str(tp_ord.get("order_id") or "") or None
                    filled_cnt = int(ord_res.get("filled_contracts") or ord_res.get("fill_count") or 0)
                    rem_cnt = int(ord_res.get("remaining_count") or 0)
                    exec_cnt = filled_cnt + rem_cnt
                    if exec_cnt <= 0:
                        continue
                    actual_p = int(ord_res.get("avg_entry_price_cents") or pay_lg["price_cents"])
                    actual_fee = _clean_num(ord_res.get("fee_dollars"), 0.0, 2)
                    actual_cost = _clean_num(
                        float(ord_res.get("total_cost_usd") or 0.0) + float(ord_res.get("resting_cost_usd") or 0.0),
                        0.0,
                        2,
                    )
                    l_stat = "OPEN" if filled_cnt > 0 else "RESTING"
                    entry_mode_val = str(ord_res.get("entry_mode") or "TAKER")

                tp_c_out = ord_res.get("auto_tp_cents")
                tp_cnt_out = int(ord_res.get("auto_tp_contracts") or 0)
                fr_cnt_out = int(ord_res.get("freeroll_contracts") or 0)
                run_cnt_out = int(ord_res.get("runner_contracts") or 0)
                unrl_init = (
                    round(exec_cnt * (float(cur_bid) / 100.0) - actual_cost, 2)
                    if cur_bid is not None
                    else 0.0
                )
                t2_journal_legs.append(
                    {
                        "bucket_index": plan_lg.get("bucket_index"),
                        "role": plan_lg["role"],
                        "role_label": plan_lg["role_label"],
                        "weight_pct": int(plan_lg.get("weight_pct") or 0),
                        "entry_mode": entry_mode_val,
                        "exit_strategy": ord_res.get("exit_strategy") or plan_lg.get("exit_strategy"),
                        "order_id": oid,
                        "maker_order_id": ord_res.get("maker_order_id"),
                        "taker_order_id": ord_res.get("taker_order_id"),
                        "auto_tp_order_id": tp_oid,
                        "ticker": tkr,
                        "strike_display": plan_lg["strike_display"],
                        "strike_type": plan_lg.get("strike_type") or "greater",
                        "floor_strike": plan_lg.get("floor_strike"),
                        "cap_strike": plan_lg.get("cap_strike"),
                        "side": side,
                        "raw_contracts": int(plan_lg.get("raw_contracts") or exec_cnt),
                        "contracts": exec_cnt,
                        "filled_contracts": filled_cnt,
                        "freeroll_contracts": fr_cnt_out,
                        "runner_contracts": run_cnt_out,
                        "auto_tp_contracts": tp_cnt_out if tp_c_out is not None else 0,
                        "entry_price_cents": actual_p,
                        "spread_cents": _clean_opt_num(plan_lg.get("spread_cents"), 2),
                        "fair_cents": _clean_num(plan_lg.get("fair_cents"), 50.0, 2),
                        "win_twins": int(plan_lg.get("win_twins") or 0),
                        "total_twins": int(plan_lg.get("total_twins") or 0),
                        "net_edge_cents": _clean_num(plan_lg.get("net_edge_cents"), 0.0, 2),
                        "ev_per_dollar": _clean_num(plan_lg.get("ev_per_dollar"), 0.0, 4),
                        "raw_quarter_kelly_pct": _clean_num(plan_lg.get("raw_quarter_kelly_pct"), 0.0, 2),
                        "adjusted_quarter_kelly_pct": _clean_num(
                            plan_lg.get("adjusted_quarter_kelly_pct") or plan_lg.get("quarter_kelly_pct"),
                            0.0,
                            2,
                        ),
                        "fee_dollars": actual_fee,
                        "total_cost_usd": actual_cost,
                        "max_payout_usd": round(float(exec_cnt), 2),
                        "auto_tp_cents": tp_c_out,
                        "current_bid_cents": _clean_opt_num(cur_bid, 2),
                        "exit_price_cents": None,
                        "exit_fee_usd": 0.0,
                        "payout_usd": None,
                        "unrealized_pnl_usd": unrl_init,
                        "realized_pnl_usd": None,
                        "leg_status": l_stat,
                        "settlement_btc_price": None,
                        "exited_at": None,
                    }
                )

            if not t2_journal_legs:
                return {
                    "action": "WAITING_FOR_EDGE",
                    "status": "WAITING_FOR_EDGE",
                    "report_id": t1_id,
                    "is_locked_final": False,
                    "tranche_stage": "TRANCHE_1_OPEN",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": "در حین اجرای قسط دوم، ۰ قرارداد پر شد؛ قفل قسط دوم نسوخت و مجدداً بررسی می‌شود.",
                }

            t2_pct_int = int(round(w2_cfg * 100))
            t2_label = f"T2 ({t2_pct_int}%)"
            t2_rep_id = f"rep-{target_date.replace('-', '')}-t2-{uuid.uuid4().hex[:6]}"
            target_day_name_t2 = str((auto_res.get("target_row") or {}).get("day") or "")
            t2_report: Dict[str, Any] = {
                "report_id": t2_rep_id,
                "idempotency_key": f"{idem_key}:T2",
                "cycle_key": idem_key,
                "parent_report_id": t1_id,
                "tranche_number": 2,
                "tranche_label": t2_label,
                "tranche_stage": "CYCLE_COMPLETE",
                "tranche_trigger": t2_session_tag,
                "cycle_effective_budget_usd": cycle_hard_cap,
                "anchor_price_p0": round(anchor_p0_val, 2),
                "anchor_source": anchor_source_val,
                "anchor_ticker": anchor_ticker_val,
                "anchor_strike_val": anchor_strike_val,
                "p0_implied_cents": p0_implied_cents,
                "live_implied_move_usd": live_implied_move_usd,
                "volatility_source": volatility_source,
                "effective_move_ratio": effective_move_ratio,
                "atr_14d": atr_14d,
                "favorable_move_atr": favorable_move_atr,
                "is_locked_final": True,
                "created_at_utc": now_iso,
                "created_at_et": now_et_str,
                "updated_at_utc": now_iso,
                "updated_at_et": now_et_str,
                "closed_at_utc": None,
                "closed_at_et": None,
                "source": "AUTOPILOT",
                "trigger_source": trigger_source,
                "execution_mode": exec_mode,
                "profile_id": prof["id"],
                "timeframe": timeframe,
                "target_date": target_date,
                "target_day": target_day_name_t2,
                "event_settlement_date": event_settlement_date,
                "window_anchor_date": window_anchor_date,
                "event_ticker": event_ticker,
                "series_ticker": series_ticker,
                "configured_chain_id": conf_chain_id,
                "auto_top1_meta": top1_meta,
                "chain_id": str(target_chain["id"]),
                "chain_name": str(target_chain["name"]),
                "is_ensemble": bool(auto_res.get("is_ensemble")),
                "predicted_dir": predicted_dir,
                "recommended_side": recommended_side,
                "unique_twins_count": int(auto_res.get("final_count") or 0),
                "up_twins": int(auto_res.get("up_count") or 0),
                "down_twins": int(auto_res.get("down_count") or 0),
                "confidence_pct": _clean_num(auto_res.get("win_rate_pct"), 0.0, 2),
                "base_price": _clean_num(anchor_p0_val, 0.0, 2),
                "base_price_source": str(
                    board.get("base_price_source") or kalshi_targets.get("base_price_source") or "kalshi_implied_spot"
                ),
                "implied_spot_price": round(spot_now_val, 2),
                "tp1": self._compact_target_level(kalshi_targets.get("tp1")),
                "tp2": self._compact_target_level(kalshi_targets.get("tp2")),
                "tp3": self._compact_target_level(kalshi_targets.get("tp3")),
                "adverse_bound": self._compact_target_level(kalshi_targets.get("adverse_bound")),
                "consensus_sizing": eff_cs,
                "strategy_version": "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL",
                "strategy_layout_mode": s4_t2_plan.get("layout_mode"),
                "strategy_split_label": s4_t2_plan.get("active_split_label") or s4_t2_plan.get("template_split_label"),
                "waterfall_reallocated": bool(s4_t2_plan.get("waterfall_reallocated", False)),
                "member_votes": member_votes,
                "best_candidate_snapshot": best_cand_snap,
                "legs": t2_journal_legs,
                "total_contracts": 0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "open_exposure_usd": 0.0,
                "unrealized_pnl_usd": 0.0,
                "realized_pnl_usd": None,
                "net_pnl_usd": 0.0,
                "roi_pct": 0.0,
                "settlement_btc_price": None,
                "status": "OPEN",
                "status_label_fa": STATUS_LABELS_FA["OPEN"],
                "decision_log": [],
            }
            self._recompute_report_aggregates(t2_report, dt_now)
            t2_legs_desc = " + ".join(
                f"{lg['contracts']}× {lg['side']} {lg['ticker']} @ {lg['entry_price_cents']}¢"
                + (
                    f" (Free-Roll:{lg['freeroll_contracts']}×@{lg['auto_tp_cents']}¢ + Runner:{lg['runner_contracts']}×)"
                    if lg.get("role") == "anchor_atm" and lg.get("auto_tp_cents")
                    else (f" (TP:{lg['auto_tp_cents']}¢)" if lg.get("auto_tp_cents") else "")
                )
                for lg in t2_journal_legs
            )
            p0_cent_note_t2 = (
                f"P₀={float(p0_implied_cents):.1f}¢"
                if p0_implied_cents is not None
                else f"{effective_move_ratio:+.2f} ATR"
            )
            t2_msg = (
                f"شلیک قسط دوم {t2_label} ({t2_session_tag} · {exec_mode} · لینک به {t1_id}) انجام شد: "
                f"{t2_legs_desc} · تراز لنگر {p0_cent_note_t2} · "
                f"هزینه قسط دوم: ${t2_report['total_cost_usd']:.2f} "
                f"(جمع کل چرخه ۱+۲: ${round(t1_spent_usd + t2_report['total_cost_usd'], 2):.2f} ≤ ${cycle_hard_cap:.2f})."
            )
            t2_report["exit_reason_fa"] = f"پوزیشن فعال {t2_label} استراتژی ۴ — Free-Roll مستقل بدون تداخل با قسط اول"
            t2_report["decision_log"].append(f"[{now_et_str}] {t2_msg}")

            t1_report["tranche_stage"] = "CYCLE_COMPLETE"
            t1_report["linked_tranche2_report_id"] = t2_rep_id
            t1_report["t2_waiting_status"] = "EXECUTED"
            t1_report["updated_at_utc"] = now_iso
            t1_report["updated_at_et"] = now_et_str
            t1_report.setdefault("decision_log", []).append(
                f"[{now_et_str}] قسط دوم {t2_label} ثبت شد ({t2_rep_id}) ➔ چرخه روزانه کامل شد (CYCLE_COMPLETE)."
            )
            self._upsert_report(reports, t1_report)
            self._upsert_report(reports, t2_report)
            self._push_event(
                "SUCCESS",
                t2_msg,
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": "ORDER_PLACED",
                "report_id": t2_rep_id,
                "parent_report_id": t1_id,
                "tranche_number": 2,
                "tranche_label": t2_label,
                "tranche_stage": "CYCLE_COMPLETE",
                "tranche_trigger": t2_session_tag,
                "target_date": target_date,
                "target_day": target_day_name_t2,
                "event_ticker": event_ticker,
                "legs_count": len(t2_journal_legs),
                "strategy_split_label": t2_report["strategy_split_label"],
                "waterfall_reallocated": t2_report["waterfall_reallocated"],
                "total_cost_usd": t2_report["total_cost_usd"],
                "combined_cycle_cost_usd": round(t1_spent_usd + t2_report["total_cost_usd"], 2),
                "anchor_price_p0": anchor_p0_val,
                "anchor_ticker": anchor_ticker_val,
                "p0_implied_cents": p0_implied_cents,
                "live_implied_move_usd": live_implied_move_usd,
                "volatility_source": volatility_source,
                "effective_move_ratio": effective_move_ratio,
                "atr_14d": atr_14d,
                "favorable_move_atr": favorable_move_atr,
                "message": t2_msg,
            }

        # =====================================================================
        # BRANCH A: `NO_POSITION` (TRANCHE 1 `60%` OR `T1_FULL` `100%`)
        # =====================================================================
        waiting_existing = cycle_state_info.get("waiting_report")
        report_id = (
            str(waiting_existing["report_id"])
            if waiting_existing
            else f"rep-{target_date.replace('-', '')}-{uuid.uuid4().hex[:8]}"
        )
        prior_logs: List[str] = list(waiting_existing.get("decision_log") or []) if waiting_existing else []
        target_day_name = str((auto_res.get("target_row") or {}).get("day") or "")

        base_report: Dict[str, Any] = {
            "report_id": report_id,
            "idempotency_key": idem_key,
            "cycle_key": idem_key,
            "tranche_number": 1,
            "tranche_label": "T1_FULL (100%)",
            "tranche_stage": "CYCLE_COMPLETE",
            "cycle_effective_budget_usd": full_effective_budget_usd,
            "anchor_price_p0": round(anchor_p0_val, 2) if timeframe == "daily" else None,
            "anchor_source": anchor_source_val if timeframe == "daily" else None,
            "anchor_ticker": anchor_ticker_val if timeframe == "daily" else None,
            "anchor_strike_val": anchor_strike_val if timeframe == "daily" else None,
            "p0_implied_cents": p0_implied_cents if timeframe == "daily" else None,
            "live_implied_move_usd": live_implied_move_usd if timeframe == "daily" else None,
            "volatility_source": volatility_source if timeframe == "daily" else None,
            "effective_move_ratio": effective_move_ratio if timeframe == "daily" else None,
            "atr_14d": atr_14d if timeframe == "daily" else None,
            "favorable_move_atr": favorable_move_atr if timeframe == "daily" else None,
            "is_locked_final": True,
            "created_at_utc": waiting_existing["created_at_utc"] if waiting_existing else now_iso,
            "created_at_et": waiting_existing["created_at_et"] if waiting_existing else now_et_str,
            "updated_at_utc": now_iso,
            "updated_at_et": now_et_str,
            "closed_at_utc": None,
            "closed_at_et": None,
            "source": "AUTOPILOT",
            "trigger_source": trigger_source,
            "execution_mode": exec_mode,
            "profile_id": prof["id"],
            "timeframe": timeframe,
            "target_date": target_date,
            "target_day": target_day_name,
            "event_settlement_date": event_settlement_date,
            "window_anchor_date": window_anchor_date,
            "event_ticker": event_ticker,
            "series_ticker": series_ticker,
            "configured_chain_id": conf_chain_id,
            "auto_top1_meta": top1_meta,
            "chain_id": str(target_chain["id"]),
            "chain_name": str(target_chain["name"]),
            "is_ensemble": bool(auto_res.get("is_ensemble")),
            "predicted_dir": predicted_dir,
            "recommended_side": recommended_side,
            "unique_twins_count": int(auto_res.get("final_count") or 0),
            "up_twins": int(auto_res.get("up_count") or 0),
            "down_twins": int(auto_res.get("down_count") or 0),
            "confidence_pct": _clean_num(auto_res.get("win_rate_pct"), 0.0, 2),
            "base_price": _clean_num(board.get("base_price") or kalshi_targets.get("base_price"), 0.0, 2),
            "base_price_source": str(
                board.get("base_price_source") or kalshi_targets.get("base_price_source") or "latest_settled_close"
            ),
            "implied_spot_price": _clean_opt_num(board.get("implied_spot_price"), 2),
            "tp1": self._compact_target_level(kalshi_targets.get("tp1")),
            "tp2": self._compact_target_level(kalshi_targets.get("tp2")),
            "tp3": self._compact_target_level(kalshi_targets.get("tp3")),
            "adverse_bound": self._compact_target_level(kalshi_targets.get("adverse_bound")),
            "consensus_sizing": eff_cs,
            "member_votes": member_votes,
            "best_candidate_snapshot": best_cand_snap,
            "legs": [],
            "total_contracts": 0,
            "total_cost_usd": 0.0,
            "total_fee_usd": 0.0,
            "open_exposure_usd": 0.0,
            "unrealized_pnl_usd": 0.0,
            "realized_pnl_usd": 0.0,
            "net_pnl_usd": 0.0,
            "roi_pct": 0.0,
            "settlement_btc_price": None,
            "decision_log": prior_logs,
        }

        # ---- Gate 1: Minimum Consensus Level Check ----
        actual_tier = str(eff_cs.get("tier") or "FULL").upper()
        req_tier = str(cfg["min_consensus_level"]).upper()
        vote_ratio_txt = str(eff_cs.get("vote_ratio") or eff_cs.get("vote_ratio_label") or "")
        if CONSENSUS_LEVEL_RANK.get(actual_tier, 0) < CONSENSUS_LEVEL_RANK.get(req_tier, 1):
            reason = (
                f"سطح توافق فعلی ({actual_tier} · {vote_ratio_txt}) کمتر از حداقل توافق مجاز "
                f"تنظیم‌شده ({req_tier}) است؛ طبق قانون ایمنی هیچ سفارشی ارسال نشد."
            )
            base_report["status"] = "SKIPPED_LOW_CONSENSUS"
            base_report["status_label_fa"] = STATUS_LABELS_FA["SKIPPED_LOW_CONSENSUS"]
            base_report["exit_reason_fa"] = reason
            base_report["is_locked_final"] = True
            base_report["tranche_stage"] = "CYCLE_COMPLETE"
            base_report["closed_at_utc"] = now_iso
            base_report["closed_at_et"] = now_et_str
            base_report["decision_log"].append(f"[{now_et_str}] {reason}")
            self._upsert_report(reports, base_report)
            self._push_event(
                "WARN",
                f"رد خودکار {event_ticker} ({target_date}): {reason}",
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": "SKIPPED_LOW_CONSENSUS",
                "report_id": report_id,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "message": reason,
            }

        # =====================================================================
        # PRIMARY PRODUCTION STRATEGY: `DUAL_ATM_PULLBACK_V1`
        # (Leg 1 ATM ~50¢ Immediate No-TP + Leg 2 Safer Pullback Resting Limit Buy No-TP, 11:30 ET Auto-Expiry)
        # =====================================================================
        if active_strategy_mode == DUAL_V1_STRATEGY_ID:
            if not ignore_time_window and not in_target_window and past_target_cutoff:
                return {
                    "action": "PAST_ENTRY_CUTOFF",
                    "is_locked_final": False,
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": (
                        f"ساعت فعلی نیویورک از پایان پنجره ورود روز هدف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) عبور کرده است."
                    ),
                }

            sig_win_q = max(0.0, min(1.0, float(auto_res.get("win_rate_pct") or 50.0) / 100.0))
            dual_plan = KalshiTradingManager.select_dual_atm_pullback_v1(
                markets=active_ask_markets,
                predicted_dir=predicted_dir,
                bankroll_usd=bankroll_usd,
                max_order_usd=float(k_st["max_order_usd"]),
                remaining_daily_exposure_usd=rem_daily_usd,
                max_budget_usd=eff_max_budget,
                consensus_sizing=eff_cs,
                smart_sizing_enabled=cs_enabled,
                signal_win_prob_q=sig_win_q,
                max_spread_cents=12.0,
            )
            dual_plan_legs = [
                lg
                for lg in (dual_plan.get("legs") or [])
                if lg is not None and int(lg.get("contracts") or 0) >= 1
            ]
            custom_edge_blocked = bool(
                min_edge_c > 2.0 + 1e-6
                and max(
                    (float(lg.get("net_edge_cents") or -100.0) for lg in dual_plan_legs),
                    default=-100.0,
                )
                < min_edge_c - 1e-9
            )

            base_report["strategy_version"] = DUAL_V1_STRATEGY_ID
            base_report["strategy_layout_mode"] = dual_plan.get("sizing_regime")
            base_report["strategy_split_label"] = dual_plan.get("active_split_label") or "0"
            base_report["signal_win_prob_q"] = dual_plan.get("signal_win_prob_q", round(sig_win_q, 4))
            base_report["cancel_after_et"] = DUAL_V1_CANCEL_AFTER_ET
            base_report["auto_tp_enabled"] = False
            base_report["waterfall_reallocated"] = bool(dual_plan.get("single_leg_fallback", False))

            if not dual_plan.get("available") or not dual_plan_legs or custom_edge_blocked:
                if custom_edge_blocked:
                    no_edge_detail = (
                        f"بهترین برتری خالص استرایک‌های انتخابی کمتر از حد نصاب سفارشی Min Net Edge ≥ {min_edge_c:.1f}¢ بود"
                    )
                else:
                    no_edge_detail = str(
                        dual_plan.get("reason")
                        or "بدون استرایک T جهت‌دار در بازه ATM [۴۲¢..۶۰¢ / ۳۸¢..۶۴¢] با اسپرد ≤ ۱۲¢"
                    )
                if past_target_cutoff:
                    st_no_edge = "SKIPPED_NO_EDGE"
                    lock_no_edge = True
                    base_report["tranche_stage"] = "CYCLE_COMPLETE"
                    reason_dual_skip = (
                        f"عبور از کات‌آف پنجره ورود روز هدف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                        f"در استراتژی دوپوزیشنی: {no_edge_detail}."
                    )
                    base_report["closed_at_utc"] = now_iso
                    base_report["closed_at_et"] = now_et_str
                else:
                    st_no_edge = "WAITING_FOR_EDGE"
                    lock_no_edge = False
                    base_report["tranche_stage"] = "WAITING_DUAL_V1"
                    reason_dual_skip = (
                        f"در حال رصد تابلوی زنده تا کات‌آف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                        f"در استراتژی دوپوزیشنی: {no_edge_detail}."
                    )
                base_report["status"] = st_no_edge
                base_report["status_label_fa"] = STATUS_LABELS_FA[st_no_edge]
                base_report["exit_reason_fa"] = reason_dual_skip
                base_report["is_locked_final"] = lock_no_edge
                base_report["decision_log"].append(f"[{now_et_str}] {reason_dual_skip}")
                self._upsert_report(reports, base_report)
                self._push_event(
                    "INFO",
                    f"{event_ticker} ({target_date}): {reason_dual_skip}",
                    now_utc=dt_now,
                    timeframe=timeframe,
                    target_date=target_date,
                    event_ticker=event_ticker,
                )
                return {
                    "action": st_no_edge,
                    "report_id": report_id,
                    "is_locked_final": lock_no_edge,
                    "strategy_version": DUAL_V1_STRATEGY_ID,
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": reason_dual_skip,
                }

            dup_guard_dual = self.kalshi_manager.check_existing_event_position(
                event_ticker=event_ticker,
                mode=kalshi_mode,
            )
            if dup_guard_dual.get("has_existing_position"):
                msg_dup_dual = (
                    dup_guard_dual.get("warning_message")
                    or f"روی رویداد {event_ticker} از قبل پوزیشن یا سفارش باز وجود دارد؛ از ارسال سفارش تکراری جلوگیری شد."
                )
                return {
                    "action": "IDEMPOTENT_SKIP",
                    "idempotency_key": idem_key,
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": msg_dup_dual,
                }

            dual_payload_legs: List[Dict[str, Any]] = []
            for lg in dual_plan_legs:
                dual_payload_legs.append(
                    {
                        "bucket_index": lg.get("bucket_index"),
                        "role": lg["role"],
                        "role_label": lg.get("role_label"),
                        "weight_pct": lg.get("weight_pct"),
                        "ticker": lg["ticker"],
                        "side": lg["side"],
                        "count": int(lg["contracts"]),
                        "price_cents": int(lg["price_cents"]),
                        "bid_cents": lg.get("bid_cents"),
                        "current_ask_cents": lg.get("current_ask_cents"),
                        "nominal_strike": lg.get("nominal_strike"),
                        "time_in_force": "good_till_canceled",
                        "strike_type": lg.get("strike_type"),
                        "floor_strike": lg.get("floor_strike"),
                        "cap_strike": lg.get("cap_strike"),
                        "fair_cents": lg.get("fair_cents"),
                        "total_twins": lg.get("total_twins"),
                        "win_twins": lg.get("win_twins"),
                    }
                )

            exec_dual = self.kalshi_manager.execute_dual_atm_pullback_v1(
                mode=kalshi_mode,
                legs=dual_payload_legs,
                confirm_live=(exec_mode == "LIVE"),
                target_date=target_date,
                predicted_dir=predicted_dir,
                maker_first_enabled=bool(cfg.get("maker_first_enabled", True)),
                maker_wait_sec=float(cfg.get("maker_wait_sec", 5.0)),
                max_budget_usd=float(dual_plan.get("b_eff_usd") or full_effective_budget_usd),
                attempt_seed=idem_key,
                sleep_fn=time.sleep,
            )

            mkt_by_tkr_dual = {m["ticker"]: m for m in tradable_markets}
            dual_journal_legs: List[Dict[str, Any]] = []
            for plan_lg, ord_res in zip(dual_plan_legs, exec_dual["results"]):
                tkr = str(plan_lg["ticker"])
                side = str(plan_lg["side"]).upper()
                live_m = mkt_by_tkr_dual.get(tkr) or {}
                cur_bid = live_m.get("yes_bid_cents") if side == "YES" else live_m.get("no_bid_cents")
                cur_ask = live_m.get("yes_ask_cents") if side == "YES" else live_m.get("no_ask_cents")

                oid = str(ord_res.get("order_id") or (ord_res.get("order") or {}).get("order_id") or "")
                req_cnt = int(ord_res.get("requested_contracts") or plan_lg.get("requested_contracts") or plan_lg["contracts"])
                filled_cnt = int(ord_res.get("filled_contracts") if ord_res.get("filled_contracts") is not None else ord_res.get("fill_count") or 0)
                rem_cnt = int(ord_res.get("remaining_count") or 0)
                if exec_mode == "LIVE" and filled_cnt <= 0 and rem_cnt <= 0:
                    continue

                ord_st = str(ord_res.get("order_status") or ("FILLED" if filled_cnt > 0 and rem_cnt == 0 else "RESTING")).upper()
                if filled_cnt > 0 and rem_cnt == 0:
                    l_stat = "OPEN"
                elif filled_cnt > 0 and rem_cnt > 0:
                    l_stat = "PARTIAL"
                else:
                    l_stat = "RESTING"

                actual_p = int(ord_res.get("avg_entry_price_cents") or plan_lg["price_cents"])
                actual_fee = _clean_num(ord_res.get("fee_dollars"), 0.0, 2)
                actual_filled_cost = _clean_num(ord_res.get("total_cost_usd"), 0.0, 2)
                reserved_cost = _clean_num(ord_res.get("reserved_limit_cost_usd"), 0.0, 2)
                cancel_hm = ord_res.get("cancel_after_et") or plan_lg.get("cancel_after_et")
                unrl_init = (
                    round(filled_cnt * (float(cur_bid) / 100.0) - actual_filled_cost, 2)
                    if (filled_cnt > 0 and cur_bid is not None)
                    else 0.0
                )

                dual_journal_legs.append(
                    {
                        "bucket_index": plan_lg.get("bucket_index"),
                        "role": plan_lg["role"],
                        "role_label": plan_lg["role_label"],
                        "weight_pct": int(plan_lg.get("weight_pct") or 0),
                        "entry_mode": str(ord_res.get("entry_mode") or "TAKER"),
                        "order_status": ord_st,
                        "cancel_after_et": cancel_hm,
                        "hold_to_settlement": True,
                        "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                        "order_id": oid,
                        "maker_order_id": ord_res.get("maker_order_id"),
                        "taker_order_id": ord_res.get("taker_order_id"),
                        "auto_tp_order_id": None,
                        "ticker": tkr,
                        "strike_display": plan_lg["strike_display"],
                        "strike_type": plan_lg.get("strike_type") or "greater",
                        "nominal_strike": plan_lg.get("nominal_strike"),
                        "floor_strike": plan_lg.get("floor_strike"),
                        "cap_strike": plan_lg.get("cap_strike"),
                        "side": side,
                        "raw_contracts": req_cnt,
                        "requested_contracts": req_cnt,
                        "contracts": filled_cnt + rem_cnt,
                        "filled_contracts": filled_cnt,
                        "remaining_contracts": rem_cnt,
                        "freeroll_contracts": 0,
                        "runner_contracts": filled_cnt if filled_cnt > 0 else req_cnt,
                        "auto_tp_contracts": 0,
                        "entry_price_cents": actual_p,
                        "limit_price_cents": ord_res.get("limit_price_cents") or plan_lg.get("limit_price_cents"),
                        "spread_cents": _clean_opt_num(plan_lg.get("spread_cents"), 2),
                        "fair_cents": _clean_num(plan_lg.get("fair_cents"), 50.0, 2),
                        "win_twins": int(plan_lg.get("win_twins") or 0),
                        "total_twins": int(plan_lg.get("total_twins") or 0),
                        "net_edge_cents": _clean_num(plan_lg.get("net_edge_cents"), 0.0, 2),
                        "ev_per_dollar": _clean_num(plan_lg.get("ev_per_dollar"), 0.0, 4),
                        "raw_quarter_kelly_pct": _clean_num(plan_lg.get("raw_quarter_kelly_pct"), 0.0, 2),
                        "adjusted_quarter_kelly_pct": _clean_num(plan_lg.get("adjusted_quarter_kelly_pct"), 0.0, 2),
                        "fee_dollars": actual_fee,
                        "planned_maker_fee_usd": _clean_num(ord_res.get("planned_maker_fee_usd") or plan_lg.get("planned_maker_fee_usd"), 0.0, 2),
                        "total_cost_usd": actual_filled_cost,
                        "reserved_limit_cost_usd": reserved_cost,
                        "max_payout_usd": round(float(filled_cnt if filled_cnt > 0 else req_cnt), 2),
                        "auto_tp_cents": None,
                        "current_bid_cents": _clean_opt_num(cur_bid, 2),
                        "current_ask_cents": _clean_opt_num(cur_ask, 2),
                        "exit_price_cents": None,
                        "exit_fee_usd": 0.0,
                        "payout_usd": None,
                        "unrealized_pnl_usd": unrl_init,
                        "realized_pnl_usd": None,
                        "leg_status": l_stat,
                        "settlement_btc_price": None,
                        "exited_at": None,
                    }
                )

            if not dual_journal_legs:
                reason_retry_dual = (
                    "در حین ورود پله اول ATM قیمت Ask به بالای سقف ۶۴¢ پرش کرد و ۰ قرارداد پر شد؛ "
                    "قفل روز نسوخت و در تیک بعدی مجدداً بررسی می‌شود."
                )
                base_report["status"] = "WAITING_FOR_EDGE"
                base_report["status_label_fa"] = STATUS_LABELS_FA["WAITING_FOR_EDGE"]
                base_report["exit_reason_fa"] = reason_retry_dual
                base_report["is_locked_final"] = False
                base_report["tranche_stage"] = "WAITING_DUAL_V1"
                base_report["decision_log"].append(f"[{now_et_str}] {reason_retry_dual}")
                self._upsert_report(reports, base_report)
                return {
                    "action": "WAITING_FOR_EDGE",
                    "report_id": report_id,
                    "is_locked_final": False,
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "message": reason_retry_dual,
                }

            split_lbl_dual = str(dual_plan.get("active_split_label") or "100")
            base_report["tranche_label"] = f"DUAL_V1 ({split_lbl_dual})"
            base_report["tranche_trigger"] = str(dual_plan.get("sizing_regime") or "DUAL_ATM_PULLBACK_V1")
            base_report["tranche_stage"] = "CYCLE_COMPLETE"
            base_report["is_locked_final"] = True
            base_report["legs"] = dual_journal_legs
            base_report["status"] = "OPEN"
            base_report["status_label_fa"] = STATUS_LABELS_FA["OPEN"]
            base_report["realized_pnl_usd"] = None
            self._recompute_report_aggregates(base_report, dt_now)

            legs_desc_parts: List[str] = []
            for lg in dual_journal_legs:
                if lg.get("role") == "pullback_limit":
                    legs_desc_parts.append(
                        f"پله ۲ لیمیت پولبک: {lg['requested_contracts']}× {lg['side']} {lg['ticker']} @ {lg['entry_price_cents']}¢ "
                        f"({lg['order_status']} تا {lg.get('cancel_after_et') or '11:30'} ET · بدون TP)"
                    )
                else:
                    legs_desc_parts.append(
                        f"پله ۱ ATM: {lg['filled_contracts']}× {lg['side']} {lg['ticker']} @ {lg['entry_price_cents']}¢ (پرشده · بدون TP)"
                    )
            legs_desc_dual = " + ".join(legs_desc_parts)
            entry_msg_dual = (
                f"ورود خودکار دوپوزیشنی DUAL_ATM_PULLBACK_V1 ({exec_mode} · وزن {split_lbl_dual} · q={sig_win_q*100:.1f}%) ثبت شد: "
                f"{legs_desc_dual} · سرمایه پرشده: ${base_report['total_cost_usd']:.2f} | "
                f"سرمایه رزرو لیمیت: ${base_report.get('reserved_limit_cost_usd', 0.0):.2f} "
                f"(تعهد کل: ${base_report.get('committed_total_cost_usd', base_report['total_cost_usd']):.2f} ≤ ${dual_plan['b_eff_usd']:.2f})."
            )
            base_report["exit_reason_fa"] = (
                "🎯 دو پوزیشنی فعال: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضای خودکار ۱۱:۳۰ ET · نگهداری بدون TP تا تسویه ۱۷:۰۰)"
            )
            base_report["decision_log"].append(f"[{now_et_str}] {entry_msg_dual}")

            self._upsert_report(reports, base_report)
            self._push_event(
                "SUCCESS",
                entry_msg_dual,
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": "ORDER_PLACED",
                "strategy_version": DUAL_V1_STRATEGY_ID,
                "report_id": report_id,
                "tranche_number": 1,
                "tranche_label": base_report["tranche_label"],
                "tranche_stage": "CYCLE_COMPLETE",
                "tranche_trigger": base_report["tranche_trigger"],
                "target_date": target_date,
                "target_day": target_day_name,
                "event_ticker": event_ticker,
                "legs_count": len(dual_journal_legs),
                "strategy_split_label": split_lbl_dual,
                "signal_win_prob_q": round(sig_win_q, 4),
                "total_cost_usd": base_report["total_cost_usd"],
                "filled_cost_usd": base_report["total_cost_usd"],
                "reserved_limit_cost_usd": base_report.get("reserved_limit_cost_usd", 0.0),
                "committed_total_cost_usd": base_report.get("committed_total_cost_usd", base_report["total_cost_usd"]),
                "cycle_effective_budget_usd": dual_plan["b_eff_usd"],
                "anchor_price_p0": anchor_p0_val if timeframe == "daily" else None,
                "anchor_ticker": anchor_ticker_val if timeframe == "daily" else None,
                "p0_implied_cents": p0_implied_cents if timeframe == "daily" else None,
                "live_implied_move_usd": live_implied_move_usd if timeframe == "daily" else None,
                "volatility_source": volatility_source if timeframe == "daily" else None,
                "effective_move_ratio": effective_move_ratio if timeframe == "daily" else None,
                "atr_14d": atr_14d if timeframe == "daily" else None,
                "favorable_move_atr": favorable_move_atr if timeframe == "daily" else None,
                "message": entry_msg_dual,
            }

        # ---- Gate 1B (Phase 2.5 Legacy Fallback): Native P0-Cent Anti-Chase Guard ----
        if two_tranche_active:
            was_ac_triggered = bool(waiting_existing and waiting_existing.get("anti_chase_triggered"))
            if use_live_p0_gates:
                is_ac_blocked = (float(p0_implied_cents) > P0_ANTI_CHASE_LOCK_CENTS) or (
                    was_ac_triggered and float(p0_implied_cents) > P0_ANTI_CHASE_UNLOCK_CENTS
                )
            else:
                is_ac_blocked = (effective_move_ratio > anti_chase_max) or (
                    was_ac_triggered and effective_move_ratio > anti_chase_recovery
                )
            if is_ac_blocked:
                base_report["anti_chase_triggered"] = True
                ac_desc = (
                    f"P₀ Implied={float(p0_implied_cents):.1f}¢ > {P0_ANTI_CHASE_UNLOCK_CENTS:.0f}¢ (قفل > {P0_ANTI_CHASE_LOCK_CENTS:.0f}¢)"
                    if use_live_p0_gates
                    else f"move_ratio={effective_move_ratio:+.2f} > {anti_chase_recovery:.2f} (سقف {anti_chase_max:.2f} ATR)"
                )
                if not ignore_time_window and past_target_cutoff:
                    reason_ac_skip = (
                        f"قفل ضدتعقیب کالشی: احتمال ضمنی لنگر ({ac_desc} · Spot=${spot_now_val:,.2f} vs P₀=${anchor_p0_val:,.2f}) "
                        "تا کات‌آف ۱۵:۴۵ ET اصلاح نکرد؛ برای جلوگیری از خرید در انتهای حرکت، روز بسته شد (SKIPPED_ANTI_CHASE)."
                    )
                    base_report["status"] = "SKIPPED_ANTI_CHASE"
                    base_report["status_label_fa"] = STATUS_LABELS_FA["SKIPPED_ANTI_CHASE"]
                    base_report["exit_reason_fa"] = reason_ac_skip
                    base_report["is_locked_final"] = True
                    base_report["tranche_stage"] = "CYCLE_COMPLETE"
                    base_report["closed_at_utc"] = now_iso
                    base_report["closed_at_et"] = now_et_str
                    base_report["decision_log"].append(f"[{now_et_str}] {reason_ac_skip}")
                    self._upsert_report(reports, base_report)
                    self._push_event(
                        "WARN",
                        f"{event_ticker} ({target_date}): {reason_ac_skip}",
                        now_utc=dt_now,
                        timeframe=timeframe,
                        target_date=target_date,
                        event_ticker=event_ticker,
                    )
                    return {
                        "action": "SKIPPED_ANTI_CHASE",
                        "status": "SKIPPED_ANTI_CHASE",
                        "report_id": report_id,
                        "is_locked_final": True,
                        "tranche_stage": "CYCLE_COMPLETE",
                        "target_date": target_date,
                        "event_ticker": event_ticker,
                        "anchor_price_p0": anchor_p0_val,
                        "anchor_ticker": anchor_ticker_val,
                        "p0_implied_cents": p0_implied_cents,
                        "live_implied_move_usd": live_implied_move_usd,
                        "volatility_source": volatility_source,
                        "effective_move_ratio": effective_move_ratio,
                        "atr_14d": atr_14d,
                        "favorable_move_atr": favorable_move_atr,
                        "message": reason_ac_skip,
                    }

                unlock_lbl = "۶۳.۰¢" if use_live_p0_gates else f"{anti_chase_recovery:.2f} ATR"
                reason_ac_wait = (
                    f"قفل ضدتعقیب فعال است ({ac_desc} · Spot=${spot_now_val:,.2f} vs P₀=${anchor_p0_val:,.2f} · "
                    f"ImpliedMove=${live_implied_move_usd:,.0f})؛ ورود تا پولبک به ≤ {unlock_lbl} مسدود شد."
                )
                base_report["status"] = "WAITING_PULLBACK_ANTI_CHASE"
                base_report["status_label_fa"] = STATUS_LABELS_FA["WAITING_PULLBACK_ANTI_CHASE"]
                base_report["exit_reason_fa"] = reason_ac_wait
                base_report["is_locked_final"] = False
                base_report["tranche_stage"] = "WAITING_T1"
                if not was_ac_triggered:
                    base_report["decision_log"].append(f"[{now_et_str}] {reason_ac_wait}")
                self._upsert_report(reports, base_report)
                self._push_event(
                    "WARN",
                    f"{event_ticker} ({target_date}): {reason_ac_wait}",
                    now_utc=dt_now,
                    timeframe=timeframe,
                    target_date=target_date,
                    event_ticker=event_ticker,
                )
                return {
                    "action": "WAITING_PULLBACK_ANTI_CHASE",
                    "status": "WAITING_PULLBACK_ANTI_CHASE",
                    "report_id": report_id,
                    "is_locked_final": False,
                    "tranche_stage": "WAITING_T1",
                    "target_date": target_date,
                    "event_ticker": event_ticker,
                    "anchor_price_p0": anchor_p0_val,
                    "anchor_ticker": anchor_ticker_val,
                    "p0_implied_cents": p0_implied_cents,
                    "live_implied_move_usd": live_implied_move_usd,
                    "volatility_source": volatility_source,
                    "effective_move_ratio": effective_move_ratio,
                    "atr_14d": atr_14d,
                    "favorable_move_atr": favorable_move_atr,
                    "message": reason_ac_wait,
                }

        # Anti-Chase cleared (or never triggered)
        base_report["anti_chase_triggered"] = False

        # If normal scheduler tick arrived AFTER target_date's cutoff and no entry was made earlier, do not open new trades late
        if not ignore_time_window and not in_target_window and past_target_cutoff:
            return {
                "action": "PAST_ENTRY_CUTOFF",
                "is_locked_final": False,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "message": (
                    f"ساعت فعلی نیویورک از پایان پنجره ورود روز هدف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) عبور کرده است."
                ),
            }

        # ---- Step 2 (Phase 2.5): Tranche 1 Sizing (`60%` vs `100%` Gift Boost `[18..38¢]` vs `<18¢` Shock Guard `60%`) ----
        t_minus_1_2030_dt = datetime.datetime.combine(
            d_target_obj - datetime.timedelta(days=1),
            datetime.time(20, 30, 0),
            tzinfo=NY_TZ,
        )
        in_ny_final_session = ignore_time_window or (
            is_target_day_et and (8 * 60 + 35 <= now_et_mins <= cutoff_mins)
        )
        eff_max_spread = 12.0
        tranche_trigger_tag = "SINGLE_FULL"
        candidate_markets_t1 = active_ask_markets

        if not two_tranche_active:
            tranche_budget_usd = full_effective_budget_usd
            next_tranche_stage = "T1_FULL"
            tranche_label = "T1_FULL (100%)"
        elif full_effective_budget_usd < SMALL_BUDGET_FULL_TRANCHE_USD:
            tranche_budget_usd = full_effective_budget_usd
            next_tranche_stage = "T1_FULL"
            tranche_label = "T1_FULL (100% · بودجه <$18)"
            tranche_trigger_tag = "SMALL_BUDGET_100"
        elif use_live_p0_gates:
            p0_c = float(p0_implied_cents)
            if P0_GIFT_BOOST_MIN_CENTS <= p0_c <= P0_GIFT_BOOST_MAX_CENTS:
                tranche_budget_usd = full_effective_budget_usd
                next_tranche_stage = "T1_FULL"
                tranche_label = "T1_FULL (100% · Gift Boost)"
                tranche_trigger_tag = "COUNTER_TREND_GIFT_BOOST"
            elif p0_c < P0_GIFT_BOOST_MIN_CENTS:
                # Black-swan shock (< 18¢): NEVER deploy 100% boost; cap strictly at standard 60% T1!
                if not ignore_time_window and now_et_dt < t_minus_1_2030_dt:
                    eff_max_spread = 8.0
                t1_pct_int = int(round(w1_cfg * 100))
                tranche_budget_usd = round(full_effective_budget_usd * w1_cfg, 2)
                next_tranche_stage = "TRANCHE_1_OPEN"
                tranche_label = f"T1 ({t1_pct_int}%)"
                tranche_trigger_tag = "SHOCK_GUARD_T1_60"
            elif in_ny_final_session and (
                p0_c <= P0_NY_DIRECT_MAX_CENTS
                or (p0_c <= P0_ANTI_CHASE_LOCK_CENTS and has_near_p0_ev_strike)
            ):
                tranche_budget_usd = full_effective_budget_usd
                next_tranche_stage = "T1_FULL"
                tranche_label = "T1_FULL (100%)"
                tranche_trigger_tag = "NY_SESSION_FULL"
                if p0_c > P0_NY_DIRECT_MAX_CENTS and near_p0_markets:
                    candidate_markets_t1 = near_p0_markets
            else:
                # Standard Overnight Anchor Window (`38.0 < p0_implied_cents <= 68.0`): `<= 8¢` before `20:30 ET`, `<= 12¢` after
                if not ignore_time_window and now_et_dt < t_minus_1_2030_dt:
                    eff_max_spread = 8.0
                t1_pct_int = int(round(w1_cfg * 100))
                tranche_budget_usd = round(full_effective_budget_usd * w1_cfg, 2)
                next_tranche_stage = "TRANCHE_1_OPEN"
                tranche_label = f"T1 ({t1_pct_int}%)"
                tranche_trigger_tag = "OVERNIGHT_ANCHOR_T1"
        else:
            # Tier-3 `PARQUET_ATR_FALLBACK` (`< 2` liquid strikes): preserve exact `effective_move_ratio` thresholds
            if effective_move_ratio <= -gift_boost_thresh:
                tranche_budget_usd = full_effective_budget_usd
                next_tranche_stage = "T1_FULL"
                tranche_label = "T1_FULL (100% · Gift Boost)"
                tranche_trigger_tag = "COUNTER_TREND_GIFT_BOOST"
            elif in_ny_final_session and (
                effective_move_ratio <= 0.35
                or (effective_move_ratio <= anti_chase_max and has_near_p0_ev_strike)
            ):
                tranche_budget_usd = full_effective_budget_usd
                next_tranche_stage = "T1_FULL"
                tranche_label = "T1_FULL (100%)"
                tranche_trigger_tag = "NY_SESSION_FULL"
                if effective_move_ratio > 0.35 and near_p0_markets:
                    candidate_markets_t1 = near_p0_markets
            else:
                if not ignore_time_window and now_et_dt < t_minus_1_2030_dt:
                    eff_max_spread = 8.0
                t1_pct_int = int(round(w1_cfg * 100))
                tranche_budget_usd = round(full_effective_budget_usd * w1_cfg, 2)
                next_tranche_stage = "TRANCHE_1_OPEN"
                tranche_label = f"T1 ({t1_pct_int}%)"
                tranche_trigger_tag = "OVERNIGHT_ANCHOR_T1"

        base_report["tranche_label"] = tranche_label
        base_report["tranche_trigger"] = tranche_trigger_tag

        # ---- Gate 2: Strategy 4 Hard Ask Clamp [14¢..62¢] + Spread <= 8¢/12¢ + EV_per_dollar >= 0.15 + Waterfall ----
        s4_plan = KalshiTradingManager.select_adaptive_hybrid_strategy4(
            markets=candidate_markets_t1,
            predicted_dir=predicted_dir,
            bankroll_usd=bankroll_usd,
            max_order_usd=float(k_st["max_order_usd"]),
            remaining_daily_exposure_usd=rem_daily_usd,
            max_budget_usd=eff_max_budget,
            consensus_sizing=eff_cs,
            smart_sizing_enabled=cs_enabled,
            min_net_edge_cents=min_edge_c,
            min_ev_per_dollar=min_ev_d,
            auto_tp_enabled=bool(cfg["auto_tp_enabled"]),
            max_spread_cents=eff_max_spread,
            tranche_budget_override_usd=tranche_budget_usd,
        )

        selected_plan_legs = [
            lg
            for lg in (s4_plan.get("legs") or [])
            if lg is not None and int(lg.get("contracts") or 0) >= 1
        ]

        base_report["strategy_version"] = "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL"
        base_report["strategy_layout_mode"] = s4_plan.get("layout_mode")
        base_report["strategy_split_label"] = s4_plan.get("active_split_label") or s4_plan.get("template_split_label")
        base_report["waterfall_reallocated"] = bool(s4_plan.get("waterfall_reallocated", False))

        if not s4_plan.get("available") or not selected_plan_legs:
            best_edge_txt = (
                f"{best_cand_snap['net_edge_cents']:+.2f}¢ (EV/$={best_cand_snap.get('ev_per_dollar', 0.0) * 100:+.1f}% · اسپرد={best_cand_snap.get('spread_cents')}¢) روی {best_cand_snap['ticker']}"
                if best_cand_snap
                else f"بدون استرایک T واجد شرایط در [۱۴¢..۶۲¢] با اسپرد ≤ {eff_max_spread:g}¢"
            )
            # Strictly date-aware: only lock `SKIPPED_NO_EDGE` if `now_et_dt > target_window_cutoff_dt`!
            if past_target_cutoff:
                status_no_edge = "SKIPPED_NO_EDGE"
                locked_flag = True
                base_report["tranche_stage"] = "CYCLE_COMPLETE"
                reason = (
                    f"عبور از کات‌آف پنجره ورود روز هدف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                    f"بدون یافتن استرایک T در بازه [۱۴¢..۶۲¢] با اسپرد ≤ {eff_max_spread:g}¢، Net Edge ≥ {min_edge_c:.1f}¢ و EV/$ ≥ +{min_ev_d * 100:.0f}% "
                    f"(بهترین کاندیدا: {best_edge_txt})."
                )
                base_report["closed_at_utc"] = now_iso
                base_report["closed_at_et"] = now_et_str
            else:
                status_no_edge = "WAITING_FOR_EDGE"
                locked_flag = False
                base_report["tranche_stage"] = "WAITING_T1"
                reason = (
                    f"در حال رصد تابلوی زنده تا کات‌آف روز هدف ({window_anchor_date} {cfg['entry_window_cutoff_et']} ET) "
                    f"برای شکار استرایک در [۱۴¢..۶۲¢] با اسپرد ≤ {eff_max_spread:g}¢، Net Edge ≥ {min_edge_c:.1f}¢ و EV/$ ≥ +{min_ev_d * 100:.0f}% "
                    f"(بهترین کاندیدا: {best_edge_txt})."
                )

            base_report["status"] = status_no_edge
            base_report["status_label_fa"] = STATUS_LABELS_FA[status_no_edge]
            base_report["exit_reason_fa"] = reason
            base_report["is_locked_final"] = locked_flag
            base_report["decision_log"].append(f"[{now_et_str}] {reason}")
            self._upsert_report(reports, base_report)
            self._push_event(
                "INFO",
                f"{event_ticker} ({target_date}): {reason}",
                now_utc=dt_now,
                timeframe=timeframe,
                target_date=target_date,
                event_ticker=event_ticker,
            )
            return {
                "action": status_no_edge,
                "report_id": report_id,
                "is_locked_final": locked_flag,
                "max_spread_cents": eff_max_spread,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "anchor_price_p0": anchor_p0_val if timeframe == "daily" else None,
                "anchor_ticker": anchor_ticker_val if timeframe == "daily" else None,
                "p0_implied_cents": p0_implied_cents if timeframe == "daily" else None,
                "live_implied_move_usd": live_implied_move_usd if timeframe == "daily" else None,
                "volatility_source": volatility_source if timeframe == "daily" else None,
                "effective_move_ratio": effective_move_ratio if timeframe == "daily" else None,
                "atr_14d": atr_14d if timeframe == "daily" else None,
                "favorable_move_atr": favorable_move_atr if timeframe == "daily" else None,
                "message": reason,
            }

        # Check existing duplicate position on KalshiTradingManager (e.g. if user already placed a manual order on this event)
        dup_guard = self.kalshi_manager.check_existing_event_position(
            event_ticker=event_ticker,
            mode=kalshi_mode,
        )
        if dup_guard.get("has_existing_position"):
            msg_dup = (
                dup_guard.get("warning_message")
                or f"روی رویداد {event_ticker} از قبل پوزیشن باز در دفتر معاملات وجود دارد؛ از ارسال سفارش تکراری جلوگیری شد."
            )
            return {
                "action": "IDEMPOTENT_SKIP",
                "idempotency_key": idem_key,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "message": msg_dup,
            }

        # ---- Step C: Fire Strategy 4 Basket (`Maker-First` Entry + Fill-Gated Smart `Free-Roll` Exit) ----
        order_legs_payload: List[Dict[str, Any]] = []
        for lg in selected_plan_legs:
            order_legs_payload.append(
                {
                    "bucket_index": lg.get("bucket_index"),
                    "role": lg["role"],
                    "ticker": lg["ticker"],
                    "side": lg["side"],
                    "count": int(lg["contracts"]),
                    "price_cents": int(lg["price_cents"]),
                    "bid_cents": lg.get("bid_cents"),
                    "time_in_force": "good_till_canceled",
                    "strike_type": lg.get("strike_type"),
                    "floor_strike": lg.get("floor_strike"),
                    "cap_strike": lg.get("cap_strike"),
                    "fair_cents": lg.get("fair_cents"),
                    "total_twins": lg.get("total_twins"),
                    "win_twins": lg.get("win_twins"),
                }
            )

        exec_resp = self.kalshi_manager.execute_strategy4_basket(
            mode=kalshi_mode,
            legs=order_legs_payload,
            confirm_live=(exec_mode == "LIVE"),
            target_date=target_date,
            predicted_dir=predicted_dir,
            auto_tp_enabled=bool(cfg["auto_tp_enabled"]),
            maker_first_enabled=bool(cfg.get("maker_first_enabled", True)),
            maker_wait_sec=float(cfg.get("maker_wait_sec", 5.0)),
            max_budget_usd=float(s4_plan.get("effective_budget_usd") or tranche_budget_usd),
            attempt_seed=idem_key,
            sleep_fn=time.sleep,
            allow_additional_tranche=False,
        )

        mkt_by_tkr = {m["ticker"]: m for m in tradable_markets}
        journal_legs: List[Dict[str, Any]] = []
        for plan_lg, pay_lg, ord_res in zip(selected_plan_legs, order_legs_payload, exec_resp["results"]):
            tkr = str(plan_lg["ticker"])
            side = str(plan_lg["side"]).upper()
            live_m = mkt_by_tkr.get(tkr) or {}
            cur_bid = live_m.get("yes_bid_cents") if side == "YES" else live_m.get("no_bid_cents")

            if kalshi_mode == "dry_run":
                rec = ord_res["order"]
                oid = str(rec["order_id"])
                tp_oid = None
                filled_cnt = int(ord_res.get("filled_contracts") or pay_lg["count"])
                rem_cnt = 0
                exec_cnt = filled_cnt
                actual_p = int(rec["price_cents"])
                actual_fee = _clean_num(rec["fee_dollars"], 0.0, 2)
                actual_cost = _clean_num(rec["total_cost_usd"], 0.0, 2)
                l_stat = "RESTING" if rec.get("status") == "resting" else "OPEN"
                entry_mode_val = "DRY_RUN"
            else:
                oid = str(ord_res.get("order_id") or "")
                tp_resp_obj = (ord_res.get("auto_tp_order") or {}).get("response") or {}
                tp_ord = tp_resp_obj.get("order") if isinstance(tp_resp_obj.get("order"), dict) else tp_resp_obj
                tp_oid = str(tp_ord.get("order_id") or "") or None
                filled_cnt = int(ord_res.get("filled_contracts") or ord_res.get("fill_count") or 0)
                rem_cnt = int(ord_res.get("remaining_count") or 0)
                exec_cnt = filled_cnt + rem_cnt
                if exec_cnt <= 0:
                    continue
                actual_p = int(ord_res.get("avg_entry_price_cents") or pay_lg["price_cents"])
                actual_fee = _clean_num(ord_res.get("fee_dollars"), 0.0, 2)
                actual_cost = _clean_num(
                    float(ord_res.get("total_cost_usd") or 0.0) + float(ord_res.get("resting_cost_usd") or 0.0),
                    0.0,
                    2,
                )
                l_stat = "OPEN" if filled_cnt > 0 else "RESTING"
                entry_mode_val = str(ord_res.get("entry_mode") or "TAKER")

            tp_c_out = ord_res.get("auto_tp_cents")
            tp_cnt_out = int(ord_res.get("auto_tp_contracts") or 0)
            fr_cnt_out = int(ord_res.get("freeroll_contracts") or 0)
            run_cnt_out = int(ord_res.get("runner_contracts") or 0)

            unrl_init = (
                round(exec_cnt * (float(cur_bid) / 100.0) - actual_cost, 2)
                if cur_bid is not None
                else 0.0
            )
            journal_legs.append(
                {
                    "bucket_index": plan_lg.get("bucket_index"),
                    "role": plan_lg["role"],
                    "role_label": plan_lg["role_label"],
                    "weight_pct": int(plan_lg.get("weight_pct") or 0),
                    "entry_mode": entry_mode_val,
                    "exit_strategy": ord_res.get("exit_strategy") or plan_lg.get("exit_strategy"),
                    "order_id": oid,
                    "maker_order_id": ord_res.get("maker_order_id"),
                    "taker_order_id": ord_res.get("taker_order_id"),
                    "auto_tp_order_id": tp_oid,
                    "ticker": tkr,
                    "strike_display": plan_lg["strike_display"],
                    "strike_type": plan_lg.get("strike_type") or "greater",
                    "floor_strike": plan_lg.get("floor_strike"),
                    "cap_strike": plan_lg.get("cap_strike"),
                    "side": side,
                    "raw_contracts": int(plan_lg.get("raw_contracts") or exec_cnt),
                    "contracts": exec_cnt,
                    "filled_contracts": filled_cnt,
                    "freeroll_contracts": fr_cnt_out,
                    "runner_contracts": run_cnt_out,
                    "auto_tp_contracts": tp_cnt_out if tp_c_out is not None else 0,
                    "entry_price_cents": actual_p,
                    "spread_cents": _clean_opt_num(plan_lg.get("spread_cents"), 2),
                    "fair_cents": _clean_num(plan_lg.get("fair_cents"), 50.0, 2),
                    "win_twins": int(plan_lg.get("win_twins") or 0),
                    "total_twins": int(plan_lg.get("total_twins") or 0),
                    "net_edge_cents": _clean_num(plan_lg.get("net_edge_cents"), 0.0, 2),
                    "ev_per_dollar": _clean_num(plan_lg.get("ev_per_dollar"), 0.0, 4),
                    "raw_quarter_kelly_pct": _clean_num(plan_lg.get("raw_quarter_kelly_pct"), 0.0, 2),
                    "adjusted_quarter_kelly_pct": _clean_num(
                        plan_lg.get("adjusted_quarter_kelly_pct") or plan_lg.get("quarter_kelly_pct"),
                        0.0,
                        2,
                    ),
                    "fee_dollars": actual_fee,
                    "total_cost_usd": actual_cost,
                    "max_payout_usd": round(float(exec_cnt), 2),
                    "auto_tp_cents": tp_c_out,
                    "current_bid_cents": _clean_opt_num(cur_bid, 2),
                    "exit_price_cents": None,
                    "exit_fee_usd": 0.0,
                    "payout_usd": None,
                    "unrealized_pnl_usd": unrl_init,
                    "realized_pnl_usd": None,
                    "leg_status": l_stat,
                    "settlement_btc_price": None,
                    "exited_at": None,
                }
            )

        if not journal_legs:
            # All live legs finished with 0 filled & 0 resting (e.g. ask jumped > 62¢ during Maker window) -> do NOT burn day lock!
            reason_retry = (
                f"در حین ورود Maker-First قیمت Ask به بالای سقف ۶۲¢ پرش کرد و ۰ قرارداد پر شد؛ "
                f"قفل روز نسوخت و در تیک بعدی بررسی می‌شود."
            )
            base_report["status"] = "WAITING_FOR_EDGE"
            base_report["status_label_fa"] = STATUS_LABELS_FA["WAITING_FOR_EDGE"]
            base_report["exit_reason_fa"] = reason_retry
            base_report["is_locked_final"] = False
            base_report["tranche_stage"] = "WAITING_T1"
            base_report["decision_log"].append(f"[{now_et_str}] {reason_retry}")
            self._upsert_report(reports, base_report)
            return {
                "action": "WAITING_FOR_EDGE",
                "report_id": report_id,
                "is_locked_final": False,
                "target_date": target_date,
                "event_ticker": event_ticker,
                "message": reason_retry,
            }

        base_report["legs"] = journal_legs
        base_report["status"] = "OPEN"
        base_report["status_label_fa"] = STATUS_LABELS_FA["OPEN"]
        base_report["is_locked_final"] = True
        base_report["tranche_stage"] = next_tranche_stage
        base_report["realized_pnl_usd"] = None
        self._recompute_report_aggregates(base_report, dt_now)
        legs_desc = " + ".join(
            f"{lg['contracts']}× {lg['side']} {lg['ticker']} @ {lg['entry_price_cents']}¢"
            + (
                f" (Free-Roll:{lg['freeroll_contracts']}×@{lg['auto_tp_cents']}¢ + Runner:{lg['runner_contracts']}×)"
                if lg.get("role") == "anchor_atm" and lg.get("auto_tp_cents")
                else (f" (TP:{lg['auto_tp_cents']}¢)" if lg.get("auto_tp_cents") else "")
            )
            for lg in journal_legs
        )
        wf_tag = " · بازتوزیع آبشاری" if base_report["waterfall_reallocated"] else ""
        if timeframe == "daily":
            if p0_implied_cents is not None:
                atr_tag = f" · P₀=${anchor_p0_val:,.2f} (P₀={float(p0_implied_cents):.1f}¢ · Move=${live_implied_move_usd:,.0f})"
            else:
                atr_tag = f" · P₀=${anchor_p0_val:,.2f} ({favorable_move_atr:+.2f} ATR)"
        else:
            atr_tag = ""
        entry_msg = (
            f"ورود خودکار استراتژی ۴ بیت‌کوین ({tranche_label} · {exec_mode}) انجام شد: {legs_desc} · "
            f"ضریب توافق {eff_cs.get('effective_multiplier', 1.0):.2f}x "
            f"(چینش {base_report['strategy_split_label']}{wf_tag}){atr_tag} · "
            f"هزینه: ${base_report['total_cost_usd']:.2f}."
        )
        base_report["exit_reason_fa"] = (
            f"پوزیشن فعال {tranche_label} استراتژی ۴ — در انتظار شکار قسط دوم ۴۰٪ (لندن/نیویورک) و خروج Free-Roll"
            if next_tranche_stage == "TRANCHE_1_OPEN"
            else f"پوزیشن فعال {tranche_label} استراتژی ۴ — در انتظار خروج Free-Roll یا تسویه ساعت ۱۷:۰۰ نیویورک"
        )
        base_report["decision_log"].append(f"[{now_et_str}] {entry_msg}")

        self._upsert_report(reports, base_report)
        self._push_event(
            "SUCCESS",
            entry_msg,
            now_utc=dt_now,
            timeframe=timeframe,
            target_date=target_date,
            event_ticker=event_ticker,
        )
        return {
            "action": "ORDER_PLACED",
            "report_id": report_id,
            "tranche_number": 1,
            "tranche_label": tranche_label,
            "tranche_stage": next_tranche_stage,
            "tranche_trigger": tranche_trigger_tag,
            "target_date": target_date,
            "target_day": target_day_name,
            "event_ticker": event_ticker,
            "legs_count": len(journal_legs),
            "strategy_split_label": base_report["strategy_split_label"],
            "waterfall_reallocated": base_report["waterfall_reallocated"],
            "total_cost_usd": base_report["total_cost_usd"],
            "cycle_effective_budget_usd": full_effective_budget_usd,
            "anchor_price_p0": anchor_p0_val if timeframe == "daily" else None,
            "anchor_ticker": anchor_ticker_val if timeframe == "daily" else None,
            "p0_implied_cents": p0_implied_cents if timeframe == "daily" else None,
            "live_implied_move_usd": live_implied_move_usd if timeframe == "daily" else None,
            "volatility_source": volatility_source if timeframe == "daily" else None,
            "effective_move_ratio": effective_move_ratio if timeframe == "daily" else None,
            "atr_14d": atr_14d if timeframe == "daily" else None,
            "favorable_move_atr": favorable_move_atr if timeframe == "daily" else None,
            "message": entry_msg,
        }

    def _upsert_report(self, reports: List[Dict[str, Any]], record: Dict[str, Any]) -> None:
        with self._file_lock:
            fresh_reports = self._load_reports()
            rid = record["report_id"]
            replaced = False
            for i, item in enumerate(fresh_reports):
                if item.get("report_id") == rid:
                    fresh_reports[i] = record
                    replaced = True
                    break
            if not replaced:
                fresh_reports.insert(0, record)
            reports[:] = fresh_reports
            self._save_reports(fresh_reports)

    # ---- Manual One-Click Order / DUAL_V1 / Strategy 4 / Barbell Auto-Journaling (`source = "MANUAL"`) ----
    def record_manual_trade_report(
        self,
        *,
        mode: str,
        target_date: Optional[str],
        predicted_dir: Optional[str],
        legs_input: List[Dict[str, Any]],
        order_results: List[Dict[str, Any]],
        timeframe: Optional[str] = None,
        chain_id: Optional[str] = None,
        strategy_version: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if not legs_input or not order_results:
            return None
        with self._cycle_thread_lock:
            dt_now = datetime.datetime.now(datetime.timezone.utc)
            now_iso = dt_now.isoformat()
            now_et_str = _format_et_str(dt_now)
            exec_mode = "LIVE" if str(mode or "dry_run").strip().lower() == "live" else "DRY_RUN"

            first_tkr = str(legs_input[0].get("ticker") or "").strip().upper()
            event_ticker = extract_event_ticker_from_market_ticker(first_tkr)
            series_ticker = event_ticker.split("-", 1)[0] if "-" in event_ticker else "KXBTCD"

            prof, pq_path = self._resolve_active_profile_and_parquet()
            eff_tf = (
                "weekly"
                if (timeframe == "weekly" or (timeframe is None and series_ticker == "KXBTCW"))
                else "daily"
            )

            chains_state = self.storage.load_chains_state(timeframe=eff_tf)
            all_list = chains_state.get("all_chains") or chains_state.get("chains") or []
            req_cid = chain_id or chains_state["active_chain_id"]
            target_chain = next(
                (c for c in all_list if c["id"] == req_cid),
                chains_state["active_chain"],
            )
            ens_id = str(target_chain["id"]) if target_chain.get("is_ensemble") else None
            fallback_builtin = next(
                (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
                target_chain,
            )
            steps = (
                fallback_builtin["steps"]
                if (target_chain.get("is_empty") and not target_chain.get("steps"))
                else target_chain["steps"]
            )

            ev_sd, _ = extract_ny_settlement_date_and_time({}, event_ticker=event_ticker)
            eff_date = target_date or ev_sd

            auto_res: Optional[Dict[str, Any]] = None
            try:
                auto_res = self.smart_engine.run_auto_for_target(
                    profile_id=prof["id"],
                    parquet_path=pq_path,
                    conn=None,
                    tbl="",
                    target_date=eff_date,
                    chain_steps=steps,
                    min_samples=int(target_chain.get("min_samples", 4 if eff_tf == "weekly" else 5)),
                    max_cap=target_chain.get("max_cap"),
                    include_today=False,
                    order_mode=str(target_chain.get("order_mode") or "priority"),
                    timeframe=eff_tf,
                    reference_chains=chains_state["chains"],
                    ensemble_id=ens_id,
                    consensus_sizing_enabled=True,
                )
                eff_date = auto_res["target_date"]
            except Exception:
                auto_res = None

            kt = (auto_res or {}).get("kalshi_targets") or {}
            cs = (auto_res or {}).get("consensus_sizing") or kt.get("consensus_sizing") or {}
            eff_dir = str(predicted_dir or (auto_res or {}).get("predicted_dir") or "UP").upper()
            rec_side = "NO" if eff_dir == "DOWN" else "YES"
            member_votes = self._extract_member_votes_snapshot(auto_res) if auto_res else []
            target_day_name = str(((auto_res or {}).get("target_row") or {}).get("day") or "")
            is_dual_manual = str(strategy_version or "").upper() == DUAL_V1_STRATEGY_ID

            journal_legs: List[Dict[str, Any]] = []
            for idx, (pay_lg, ord_res) in enumerate(zip(legs_input, order_results), start=1):
                tkr = str(pay_lg.get("ticker") or "")
                side = str(pay_lg.get("side") or rec_side).upper()
                req_cnt_in = max(1, int(ord_res.get("requested_contracts") or pay_lg.get("count") or 1))
                if "filled_contracts" in ord_res and ord_res["filled_contracts"] is not None:
                    raw_filled = int(ord_res["filled_contracts"])
                    raw_rem = int(ord_res.get("remaining_count") or 0)
                    if exec_mode == "LIVE" and raw_filled <= 0 and raw_rem <= 0:
                        continue
                    cnt_i = max(1, raw_filled + raw_rem)
                else:
                    cnt_i = req_cnt_in
                    raw_filled = cnt_i
                    raw_rem = 0

                role = str(pay_lg.get("role") or ("manual_single" if len(legs_input) == 1 else f"barbell_leg_{idx}"))
                if pay_lg.get("role_label"):
                    role_lbl = str(pay_lg["role_label"])
                elif len(legs_input) == 1:
                    role_lbl = "سفارش تک‌کلیکی دستی"
                elif role == "atm_50":
                    role_lbl = "پله ۱ · ATM فعلی (~۵۰¢ · بدون TP)"
                elif role == "pullback_limit":
                    role_lbl = "پله ۲ · لیمیت پولبک صرافی (انقضا ۱۱:۳۰ ET · بدون TP)"
                elif role == "anchor_atm" or "anchor" in role:
                    role_lbl = "پله ۱ · Anchor ATM (دستی)"
                elif role == "convex_runner":
                    role_lbl = "پله ۳ · Convex Runner (دستی)"
                else:
                    role_lbl = "پله ۲ · Accelerator / Sniper (دستی)"

                reserved_cost_d = _clean_num(ord_res.get("reserved_limit_cost_usd"), 0.0, 2)
                cancel_hm = ord_res.get("cancel_after_et") or (DUAL_V1_CANCEL_AFTER_ET if role == "pullback_limit" else None)

                if exec_mode == "DRY_RUN":
                    rec = ord_res.get("order") or {}
                    oid = str(rec.get("order_id") or ord_res.get("order_id") or "")
                    tp_oid = None
                    p_c = int(rec.get("price_cents") or pay_lg.get("price_cents") or 50)
                    l_stat = "RESTING" if (rec.get("status") == "resting" or ord_res.get("order_status") == "RESTING") else "OPEN"
                    if l_stat == "RESTING" and (is_dual_manual or rec.get("is_resting_limit_buy")):
                        raw_filled = 0
                        raw_rem = cnt_i
                        fee_d = 0.0
                        cost_d = 0.0
                        if reserved_cost_d <= 0.0:
                            reserved_cost_d = _clean_num(rec.get("total_cost_usd"), 0.0, 2)
                    else:
                        fee_d = _clean_num(ord_res.get("fee_dollars") if "fee_dollars" in ord_res else rec.get("fee_dollars"), 0.0, 2)
                        cost_d = _clean_num(
                            ord_res.get("total_cost_usd") if "total_cost_usd" in ord_res else rec.get("total_cost_usd"),
                            round(cnt_i * (p_c / 100.0) + fee_d, 2),
                            2,
                        )
                    net_e = _clean_num(rec.get("net_edge_cents"), 0.0, 2)
                else:
                    oid = str(ord_res.get("order_id") or "")
                    tp_resp_obj = (ord_res.get("auto_tp_order") or {}).get("response") or {}
                    tp_ord = tp_resp_obj.get("order") if isinstance(tp_resp_obj.get("order"), dict) else tp_resp_obj
                    tp_oid = str(tp_ord.get("order_id") or "") or None
                    p_c = int(ord_res.get("avg_entry_price_cents") or pay_lg.get("price_cents") or 50)
                    fee_d = _clean_num(ord_res.get("fee_dollars"), 0.0, 2)
                    if "filled_contracts" in ord_res and ord_res["filled_contracts"] is not None:
                        cost_d = _clean_num(ord_res.get("total_cost_usd"), 0.0, 2)
                    else:
                        cost_d = _clean_num(ord_res.get("total_cost_usd"), round(cnt_i * (p_c / 100.0), 2), 2)
                    l_stat = "OPEN" if int(ord_res.get("fill_count") or raw_filled or 0) > 0 else "RESTING"
                    net_e = 0.0

                ord_st_lbl = str(ord_res.get("order_status") or ("FILLED" if l_stat == "OPEN" else "RESTING")).upper()
                fl_s = pay_lg.get("floor_strike")
                cp_s = pay_lg.get("cap_strike")
                st_t = str(pay_lg.get("strike_type") or "greater")
                if st_t == "between" and fl_s is not None and cp_s is not None:
                    st_disp = f"${float(fl_s):,.2f} – ${float(cp_s):,.2f}"
                elif fl_s is not None:
                    st_disp = f"> ${float(fl_s):,.2f}"
                else:
                    st_disp = tkr

                fair_c_val = _clean_num(pay_lg.get("fair_cents"), 50.0, 2)
                ev_met = compute_strategy4_ev_metrics(
                    q_model=fair_c_val / 100.0,
                    ask_cents=p_c,
                    contracts=max(1, raw_filled if raw_filled > 0 else cnt_i),
                )
                tp_val = (
                    None
                    if is_dual_manual
                    else (
                        ord_res.get("auto_tp_cents")
                        if ord_res.get("auto_tp_cents") is not None
                        else (int(pay_lg["auto_tp_cents"]) if pay_lg.get("auto_tp_cents") else None)
                    )
                )
                tp_cnt_val = (
                    0
                    if tp_val is None
                    else (
                        int(ord_res["auto_tp_contracts"])
                        if ord_res.get("auto_tp_contracts") is not None
                        else cnt_i
                    )
                )

                journal_legs.append(
                    {
                        "role": role,
                        "role_label": role_lbl,
                        "weight_pct": int(pay_lg.get("weight_pct") or round(100 / max(1, len(legs_input)))),
                        "entry_mode": str(ord_res.get("entry_mode") or ("DRY_RUN" if exec_mode == "DRY_RUN" else "TAKER")),
                        "order_status": ord_st_lbl,
                        "cancel_after_et": cancel_hm,
                        "hold_to_settlement": tp_val is None,
                        "exit_strategy": str(ord_res.get("exit_strategy") or ("AUTO_TP" if tp_val is not None else "HOLD_TO_SETTLEMENT_1700")),
                        "order_id": oid,
                        "auto_tp_order_id": tp_oid,
                        "ticker": tkr,
                        "strike_display": st_disp,
                        "strike_type": st_t,
                        "nominal_strike": pay_lg.get("nominal_strike"),
                        "floor_strike": _clean_opt_num(fl_s, 2),
                        "cap_strike": _clean_opt_num(cp_s, 2),
                        "side": side,
                        "raw_contracts": req_cnt_in,
                        "requested_contracts": req_cnt_in,
                        "contracts": cnt_i,
                        "filled_contracts": raw_filled,
                        "remaining_contracts": raw_rem,
                        "freeroll_contracts": int(ord_res.get("freeroll_contracts") or 0),
                        "runner_contracts": int(ord_res.get("runner_contracts") or (raw_filled if raw_filled > 0 else cnt_i)),
                        "auto_tp_contracts": tp_cnt_val,
                        "entry_price_cents": p_c,
                        "limit_price_cents": ord_res.get("limit_price_cents") or (p_c if role == "pullback_limit" else None),
                        "fair_cents": fair_c_val,
                        "win_twins": int(pay_lg.get("win_twins") or 0),
                        "total_twins": int(pay_lg.get("total_twins") or 0),
                        "net_edge_cents": net_e if net_e != 0.0 else _clean_num(ev_met["net_edge_cents"], 0.0, 2),
                        "ev_per_dollar": _clean_num(ev_met["ev_per_dollar"], 0.0, 4),
                        "raw_quarter_kelly_pct": 0.0,
                        "adjusted_quarter_kelly_pct": 0.0,
                        "fee_dollars": fee_d,
                        "total_cost_usd": cost_d,
                        "reserved_limit_cost_usd": reserved_cost_d,
                        "max_payout_usd": round(float(raw_filled if raw_filled > 0 else cnt_i), 2),
                        "auto_tp_cents": tp_val,
                        "current_bid_cents": None,
                        "exit_price_cents": None,
                        "exit_fee_usd": 0.0,
                        "payout_usd": None,
                        "unrealized_pnl_usd": 0.0,
                        "realized_pnl_usd": None,
                        "leg_status": l_stat,
                        "settlement_btc_price": None,
                        "exited_at": None,
                    }
                )

            if not journal_legs:
                return None

            rep_date = str(eff_date or dt_now.astimezone(NY_TZ).strftime("%Y-%m-%d"))
            report_id = f"rep-man-{rep_date.replace('-', '')}-{uuid.uuid4().hex[:8]}"
            manual_report: Dict[str, Any] = {
                "report_id": report_id,
                "idempotency_key": f"manual:{eff_tf}:{rep_date}:{event_ticker}:{exec_mode}:{uuid.uuid4().hex[:6]}",
                "strategy_version": DUAL_V1_STRATEGY_ID if is_dual_manual else strategy_version,
                "tranche_stage": "CYCLE_COMPLETE",
                "is_locked_final": True,
                "created_at_utc": now_iso,
                "created_at_et": now_et_str,
                "updated_at_utc": now_iso,
                "updated_at_et": now_et_str,
                "closed_at_utc": None,
                "closed_at_et": None,
                "source": "MANUAL",
                "trigger_source": "MANUAL_PANEL",
                "execution_mode": exec_mode,
                "profile_id": prof["id"],
                "timeframe": eff_tf,
                "target_date": rep_date,
                "target_day": target_day_name,
                "event_settlement_date": ev_sd or rep_date,
                "window_anchor_date": (ev_sd or rep_date) if eff_tf == "weekly" else rep_date,
                "event_ticker": event_ticker,
                "series_ticker": series_ticker,
                "configured_chain_id": str(target_chain["id"]),
                "auto_top1_meta": None,
                "chain_id": str(target_chain["id"]),
                "chain_name": str(target_chain["name"]),
                "is_ensemble": bool((auto_res or {}).get("is_ensemble")),
                "predicted_dir": eff_dir,
                "recommended_side": rec_side,
                "unique_twins_count": int((auto_res or {}).get("final_count") or 0),
                "up_twins": int((auto_res or {}).get("up_count") or 0),
                "down_twins": int((auto_res or {}).get("down_count") or 0),
                "confidence_pct": _clean_num((auto_res or {}).get("win_rate_pct"), 0.0, 2),
                "base_price": _clean_num(kt.get("base_price"), 0.0, 2),
                "base_price_source": str(kt.get("base_price_source") or "latest_settled_close"),
                "implied_spot_price": None,
                "tp1": self._compact_target_level(kt.get("tp1")),
                "tp2": self._compact_target_level(kt.get("tp2")),
                "tp3": self._compact_target_level(kt.get("tp3")),
                "adverse_bound": self._compact_target_level(kt.get("adverse_bound")),
                "consensus_sizing": cs,
                "member_votes": member_votes,
                "best_candidate_snapshot": None,
                "legs": journal_legs,
                "total_contracts": 0,
                "total_cost_usd": 0.0,
                "reserved_limit_cost_usd": 0.0,
                "committed_total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "open_exposure_usd": 0.0,
                "unrealized_pnl_usd": 0.0,
                "realized_pnl_usd": None,
                "net_pnl_usd": 0.0,
                "roi_pct": 0.0,
                "settlement_btc_price": None,
                "status": "OPEN",
                "status_label_fa": STATUS_LABELS_FA["OPEN"],
                "exit_reason_fa": (
                    "🎯 دو پوزیشنی دستی: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضای ۱۱:۳۰ ET · بدون TP تا تسویه ۱۷:۰۰)"
                    if is_dual_manual
                    else "پوزیشن دستی ثبت‌شده — در انتظار تسویه ساعت ۱۷:۰۰ نیویورک"
                ),
                "decision_log": [
                    f"[{now_et_str}] سفارش دستی کاربر ({exec_mode}) از پنل کالشی روی {event_ticker} ثبت شد."
                ],
            }
            self._recompute_report_aggregates(manual_report, dt_now)
            reports = self._load_reports()
            self._upsert_report(reports, manual_report)
            return manual_report

    # ---- Status, KPI Summary, Querying & 3-Sheet Excel (.xlsx) Export ----
    def _build_anchor_telemetry_snapshot(
        self,
        cfg: Dict[str, Any],
        reports: List[Dict[str, Any]],
        today_et: str,
        now_et_dt: datetime.datetime,
    ) -> Dict[str, Any]:
        strat_mode = str(cfg.get("strategy_mode") or DUAL_V1_STRATEGY_ID).strip().upper()
        is_dual_v1 = strat_mode == DUAL_V1_STRATEGY_ID
        w1_pct = int(round(float(cfg.get("tranche1_weight", 0.60)) * 100))
        w2_pct = max(0, 100 - w1_pct)
        anti_max = float(cfg.get("anti_chase_max_atr", 0.60))
        gift_atr = float(cfg.get("gift_boost_atr", 0.25))
        two_tr = bool(cfg.get("anchor_two_tranche_enabled", True))

        atr_val = ATR_14D_DEFAULT_USD
        atr_samples = 0
        try:
            prof, pq_path = self._resolve_active_profile_and_parquet()
            atr_info = self.compute_atr_14d(prof["id"], pq_path)
            atr_val = float(atr_info["atr_14d"])
            atr_samples = int(atr_info.get("samples_used") or 0)
        except Exception:
            atr_val = ATR_14D_DEFAULT_USD

        # Active target date: after 17:00 ET, the active daily cycle is tomorrow (`T+1`); otherwise today (`T`)
        default_active_target = (
            (now_et_dt.date() + datetime.timedelta(days=1)).isoformat()
            if (now_et_dt.hour > 17 or (now_et_dt.hour == 17 and now_et_dt.minute >= 5))
            else today_et
        )

        last_tel = dict(self._last_anchor_telemetry) if isinstance(self._last_anchor_telemetry, dict) else {}
        anchors_map = self._load_daily_anchors()

        active_target = str(last_tel.get("target_date") or "")
        if not active_target:
            if default_active_target in anchors_map:
                active_target = default_active_target
            elif today_et in anchors_map:
                active_target = today_et
            elif anchors_map:
                active_target = sorted(anchors_map.keys())[-1]
            else:
                active_target = default_active_target

        saved_anchor = anchors_map.get(active_target) if isinstance(anchors_map.get(active_target), dict) else {}
        active_tf = str(
            last_tel.get("timeframe")
            or ("weekly" if (cfg.get("weekly_enabled") and not cfg.get("daily_enabled")) else "daily")
        )
        daily_cycle_reps = [
            r
            for r in reports
            if r.get("source") == "AUTOPILOT"
            and r.get("timeframe") in (active_tf, "daily", "weekly")
            and str(r.get("target_date") or "") == active_target
            and str(r.get("execution_mode") or "").upper() == str(cfg.get("execution_mode") or "DRY_RUN").upper()
        ]
        latest_rep = daily_cycle_reps[0] if daily_cycle_reps else None

        anchor_p0 = _clean_opt_num(
            saved_anchor.get("anchor_price_p0")
            or (last_tel.get("anchor_price_p0") if last_tel.get("target_date") == active_target else None)
            or (latest_rep.get("anchor_price_p0") if latest_rep else None)
            or (latest_rep.get("base_price") if latest_rep else None),
            2,
        )
        anchor_src = (
            saved_anchor.get("anchor_source")
            or (last_tel.get("anchor_source") if last_tel.get("target_date") == active_target else None)
            or (latest_rep.get("anchor_source") if latest_rep else None)
        )
        is_same_tel = last_tel.get("target_date") == active_target
        anchor_ticker = (
            saved_anchor.get("anchor_ticker")
            or (last_tel.get("anchor_ticker") if is_same_tel else None)
            or (latest_rep.get("anchor_ticker") if latest_rep else None)
        )
        anchor_strike_val = _clean_opt_num(
            saved_anchor.get("anchor_strike_val")
            if saved_anchor.get("anchor_strike_val") is not None
            else (
                last_tel.get("anchor_strike_val")
                if is_same_tel and last_tel.get("anchor_strike_val") is not None
                else (latest_rep.get("anchor_strike_val") if latest_rep else None)
            ),
            2,
        )
        anchor_init_ask_c = (
            saved_anchor.get("anchor_initial_ask_cents")
            if saved_anchor.get("anchor_initial_ask_cents") is not None
            else (last_tel.get("anchor_initial_ask_cents") if is_same_tel else None)
        )
        anchor_cur_ask_c = last_tel.get("anchor_current_ask_cents") if is_same_tel else None

        spot_now = _clean_opt_num(
            (last_tel.get("spot_now") if is_same_tel else None)
            or (latest_rep.get("implied_spot_price") if latest_rep else None)
            or anchor_p0,
            2,
        )
        pred_dir = (
            (last_tel.get("predicted_dir") if is_same_tel else None)
            or (latest_rep.get("predicted_dir") if latest_rep else None)
        )
        ev_ticker = (
            saved_anchor.get("event_ticker")
            or (last_tel.get("event_ticker") if is_same_tel else None)
            or (latest_rep.get("event_ticker") if latest_rep else None)
            or build_1700_et_event_ticker("KXBTCD", active_target)
        )

        p0_implied_c = _clean_opt_num(
            last_tel.get("p0_implied_cents")
            if (is_same_tel and last_tel.get("p0_implied_cents") is not None)
            else (
                latest_rep.get("last_p0_implied_cents")
                if (latest_rep and latest_rep.get("last_p0_implied_cents") is not None)
                else (latest_rep.get("p0_implied_cents") if latest_rep else None)
            ),
            2,
        )
        vol_source = str(
            (last_tel.get("volatility_source") if is_same_tel and last_tel.get("volatility_source") else None)
            or (latest_rep.get("volatility_source") if latest_rep and latest_rep.get("volatility_source") else None)
            or ("KALSHI_LIVE_LADDER" if p0_implied_c is not None else "PARQUET_ATR_FALLBACK")
        )
        raw_live_move = (
            last_tel.get("live_implied_move_usd")
            if (is_same_tel and last_tel.get("live_implied_move_usd") is not None)
            else (latest_rep.get("live_implied_move_usd") if latest_rep else None)
        )
        live_move_usd = _clean_num(raw_live_move if raw_live_move is not None else atr_val, atr_val, 2)
        liquid_strikes_cnt = int(last_tel.get("liquid_strikes_count") or 0) if is_same_tel else 0

        fav_atr: Optional[float] = None
        if anchor_p0 is not None and spot_now is not None and pred_dir in ("UP", "DOWN"):
            fav_atr = compute_favorable_move_atr(str(pred_dir), float(spot_now), float(anchor_p0), atr_val)
        elif is_same_tel and last_tel.get("favorable_move_atr") is not None:
            fav_atr = _clean_opt_num(last_tel.get("favorable_move_atr"), 4)
        elif latest_rep and latest_rep.get("favorable_move_atr") is not None:
            fav_atr = _clean_opt_num(latest_rep.get("favorable_move_atr"), 4)

        eff_move_ratio: Optional[float] = None
        if anchor_p0 is not None and spot_now is not None and pred_dir in ("UP", "DOWN"):
            eff_move_ratio = compute_favorable_move_atr(str(pred_dir), float(spot_now), float(anchor_p0), live_move_usd)
        elif is_same_tel and last_tel.get("effective_move_ratio") is not None:
            eff_move_ratio = _clean_opt_num(last_tel.get("effective_move_ratio"), 4)
        elif latest_rep and latest_rep.get("effective_move_ratio") is not None:
            eff_move_ratio = _clean_opt_num(latest_rep.get("effective_move_ratio"), 4)
        else:
            eff_move_ratio = fav_atr

        use_live_p0 = (vol_source == "KALSHI_LIVE_LADDER") and (p0_implied_c is not None)

        exec_reps = [r for r in daily_cycle_reps if r.get("status") in EXECUTED_POSITION_STATUSES]
        t1_rep = next((r for r in exec_reps if int(r.get("tranche_number") or 1) == 1), None)
        t2_rep = next((r for r in exec_reps if int(r.get("tranche_number") or 0) == 2), None)
        wait_ac_rep = next((r for r in daily_cycle_reps if r.get("status") == "WAITING_PULLBACK_ANTI_CHASE"), None)
        skip_ac_rep = next((r for r in daily_cycle_reps if r.get("status") == "SKIPPED_ANTI_CHASE"), None)

        live_ac_breach = (
            False
            if is_dual_v1
            else (
                (float(p0_implied_c) > P0_ANTI_CHASE_LOCK_CENTS)
                if use_live_p0
                else bool(eff_move_ratio is not None and eff_move_ratio > anti_max)
            )
        )
        anti_chase_active = bool(
            not is_dual_v1
            and (
                wait_ac_rep is not None
                or (
                    t1_rep is not None
                    and t1_rep.get("t2_anti_chase_triggered")
                    and str(t1_rep.get("tranche_stage") or "") == "TRANCHE_1_OPEN"
                )
                or live_ac_breach
            )
        )
        gift_boost_active = bool(
            not is_dual_v1
            and (
                bool(P0_GIFT_BOOST_MIN_CENTS <= float(p0_implied_c) <= P0_GIFT_BOOST_MAX_CENTS)
                if use_live_p0
                else bool(eff_move_ratio is not None and eff_move_ratio <= -gift_atr)
            )
        )
        shock_guard_active = bool(not is_dual_v1 and use_live_p0 and float(p0_implied_c) < P0_GIFT_BOOST_MIN_CENTS)

        unlock_txt = "۶۳¢" if use_live_p0 else f"{min(ANTI_CHASE_RECOVERY_ATR, anti_max):.2f} ATR"
        lock_txt = "۶۸¢" if use_live_p0 else f"{anti_max:.2f} ATR"

        if is_dual_v1:
            if t1_rep is not None:
                cycle_stage = "CYCLE_COMPLETE"
                cycle_stage_fa = "تکمیل چرخه روزانه (پله ۱ ATM + پله ۲ لیمیت پولبک ۱۱:۳۰ ET) ✓"
                legs_t1 = list(t1_rep.get("legs") or [])
                lg_atm = next((lg for lg in legs_t1 if lg.get("role") == "atm_50"), legs_t1[0] if legs_t1 else None)
                lg_pb = next((lg for lg in legs_t1 if lg.get("role") == "pullback_limit"), legs_t1[1] if len(legs_t1) > 1 else None)
                t1_status = str((lg_atm or {}).get("leg_status") or t1_rep.get("status") or "OPEN")
                t1_fa = (
                    f"پله ۱ ATM · پرشده ${float(t1_rep.get('total_cost_usd') or 0):.2f} (بدون TP)"
                )
                if lg_pb is not None:
                    pb_st = str(lg_pb.get("order_status") or lg_pb.get("leg_status") or "RESTING").upper()
                    t2_status = pb_st
                    if pb_st in ("RESTING", "PARTIAL"):
                        t2_fa = f"RESTING @ {lg_pb.get('entry_price_cents')}¢ تا {lg_pb.get('cancel_after_et') or '11:30'} ET (رزرو ${float(lg_pb.get('reserved_limit_cost_usd') or 0):.2f})"
                    elif pb_st == "FILLED" or str(lg_pb.get("leg_status") or "").upper() in ("OPEN", "SETTLED_WIN", "SETTLED_LOSS"):
                        t2_fa = f"FILLED در پولبک @ {lg_pb.get('entry_price_cents')}¢ (${float(lg_pb.get('total_cost_usd') or 0):.2f})"
                    else:
                        t2_fa = "CANCELED 11:30 (۰ پرشده · $0.00 هزینه)"
                else:
                    t2_status = "SINGLE_LEG_LOCKED"
                    t2_fa = "قفل چرخه روزانه بسته است (بدون سفارش خرید مجدد)"
            else:
                cycle_stage = "NO_POSITION"
                cycle_stage_fa = "آماده ورود هم‌زمان: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)"
                t1_status = "ARMED"
                t1_fa = "پله ۱ ATM [42..60¢] فوری · بدون TP"
                t2_status = "ARMED_LIMIT"
                t2_fa = "پله ۲ لیمیت پولبک (45¢/43¢ · انقضای ۱۱:۳۰ ET)"
        elif t1_rep is not None and t2_rep is not None:
            cycle_stage = "CYCLE_COMPLETE"
            cycle_stage_fa = f"تکمیل هر دو قسط ({w1_pct}% + {w2_pct}%) ✓"
            t1_status = str(t1_rep.get("status") or "OPEN")
            t1_fa = f"{t1_rep.get('tranche_label') or f'T1 ({w1_pct}%)'} · ${float(t1_rep.get('total_cost_usd') or 0):.2f}"
            t2_status = str(t2_rep.get("status") or "OPEN")
            t2_fa = f"{t2_rep.get('tranche_label') or f'T2 ({w2_pct}%)'} · ${float(t2_rep.get('total_cost_usd') or 0):.2f}"
        elif t1_rep is not None:
            raw_ts = str(t1_rep.get("tranche_stage") or "").upper()
            t1_status = str(t1_rep.get("status") or "OPEN")
            t1_fa = f"{t1_rep.get('tranche_label') or 'T1 (100%)'} · ${float(t1_rep.get('total_cost_usd') or 0):.2f}"
            if raw_ts == "TRANCHE_1_OPEN" and two_tr:
                cycle_stage = "TRANCHE_1_OPEN"
                cycle_stage_fa = f"قسط ۱ ({w1_pct}%) فعال · در کمین قسط ۲ ({w2_pct}%)"
                t2_status = "BLOCKED_ANTI_CHASE" if anti_chase_active else "ARMED_LONDON_NY"
                t2_fa = (
                    f"مسدود موقت Anti-Chase (انتظار پولبک ≤ {unlock_txt})"
                    if anti_chase_active
                    else f"آماده شکار {w2_pct}% (لندن ≤۵۳¢ / نیویورک ≤۶۰¢)"
                )
            elif raw_ts == "T2_SKIPPED_ANTI_CHASE":
                cycle_stage = "T2_SKIPPED_ANTI_CHASE"
                cycle_stage_fa = "قسط ۱ فعال · قسط ۲ ردشده توسط Anti-Chase"
                t2_status = "SKIPPED_ANTI_CHASE"
                t2_fa = f"ردشده تا ۱۵:۴۵ ET (پیش‌خور بالای {lock_txt})"
            else:
                cycle_stage = "CYCLE_COMPLETE"
                cycle_stage_fa = "تکمیل چرخه روزانه (T1_FULL / ۱۰۰٪) ✓"
                t2_status = "NOT_NEEDED_100"
                t2_fa = "ادغام در ۱۰۰٪ قسط اول (چرخه بسته)"
        elif skip_ac_rep is not None:
            cycle_stage = "SKIPPED_ANTI_CHASE"
            cycle_stage_fa = "ردشده توسط Anti-Chase تا ۱۵:۴۵ ET"
            t1_status = "SKIPPED_ANTI_CHASE"
            t1_fa = f"ردشده (پیش‌خور بالای {lock_txt})"
            t2_status = "SKIPPED_ANTI_CHASE"
            t2_fa = f"ردشده (پیش‌خور بالای {lock_txt})"
        elif anti_chase_active:
            cycle_stage = "WAITING_PULLBACK_ANTI_CHASE"
            cycle_stage_fa = f"قفل Anti-Chase فعال (انتظار پولبک ≤ {unlock_txt})"
            t1_status = "BLOCKED_ANTI_CHASE"
            t1_fa = f"منتظر اصلاح لنگر به ≤ {unlock_txt} ({w1_pct}%)"
            t2_status = "WAITING_T1"
            t2_fa = f"پس از قسط اول ({w2_pct}%)"
        else:
            cycle_stage = "NO_POSITION"
            cycle_stage_fa = (
                f"آماده شکار ۲قسطی ({w1_pct}% از ۱۹:۳۰ + {w2_pct}% لندن/نیویورک)"
                if two_tr
                else "آماده ورود تک‌قسطی ۱۰۰٪"
            )
            t1_status = "ARMED"
            if gift_boost_active:
                t1_fa = "Gift Boost ۱۰۰٪ (تخفیف ۱۸..۳۸¢)" if use_live_p0 else f"Gift Boost ۱۰۰٪ (≤ -{gift_atr:.2f} ATR)"
            elif shock_guard_active:
                t1_fa = f"گارد شوک < ۱۸¢ · سقف قسط ۱ ({w1_pct}%)"
            else:
                t1_fa = f"آماده قسط ۱ ({w1_pct}% از ۱۹:۳۰ ET)"
            t2_status = "WAITING_T1"
            t2_fa = f"کمین لندن ≤۵۳¢ / نیویورک ≤۶۰¢ ({w2_pct}%)"

        return {
            "enabled": two_tr,
            "strategy_mode": strat_mode,
            "strategy_badge_fa": "🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)",
            "target_date": active_target,
            "event_ticker": ev_ticker,
            "predicted_dir": pred_dir,
            "anchor_price_p0": anchor_p0,
            "anchor_source": anchor_src,
            "anchor_ticker": anchor_ticker,
            "anchor_strike_val": anchor_strike_val,
            "anchor_initial_ask_cents": anchor_init_ask_c,
            "anchor_current_ask_cents": anchor_cur_ask_c,
            "spot_now": spot_now,
            "p0_implied_cents": p0_implied_c,
            "live_implied_move_usd": live_move_usd,
            "volatility_source": vol_source,
            "liquid_strikes_count": liquid_strikes_cnt,
            "effective_move_ratio": eff_move_ratio,
            "atr_14d": atr_val,
            "atr_samples": atr_samples,
            "favorable_move_atr": fav_atr,
            "anti_chase_lock_cents": P0_ANTI_CHASE_LOCK_CENTS,
            "anti_chase_unlock_cents": P0_ANTI_CHASE_UNLOCK_CENTS,
            "gift_boost_min_cents": P0_GIFT_BOOST_MIN_CENTS,
            "gift_boost_max_cents": P0_GIFT_BOOST_MAX_CENTS,
            "anti_chase_max_atr": round(anti_max, 2),
            "anti_chase_recovery_atr": round(min(ANTI_CHASE_RECOVERY_ATR, anti_max), 2),
            "gift_boost_atr": round(gift_atr, 2),
            "anti_chase_active": anti_chase_active,
            "gift_boost_active": gift_boost_active,
            "shock_guard_active": shock_guard_active,
            "tranche1_weight_pct": w1_pct,
            "tranche2_weight_pct": w2_pct,
            "cycle_stage": cycle_stage,
            "cycle_stage_label_fa": cycle_stage_fa,
            "tranche1_status": t1_status,
            "tranche1_label_fa": t1_fa,
            "tranche1_report_id": t1_rep.get("report_id") if t1_rep else None,
            "tranche1_cost_usd": _clean_opt_num(t1_rep.get("total_cost_usd"), 2) if t1_rep else None,
            "tranche2_status": t2_status,
            "tranche2_label_fa": t2_fa,
            "tranche2_report_id": t2_rep.get("report_id") if t2_rep else None,
            "tranche2_cost_usd": _clean_opt_num(
                (t1_rep.get("reserved_limit_cost_usd") if is_dual_v1 and t1_rep else None)
                if t2_rep is None
                else t2_rep.get("total_cost_usd"),
                2,
            ),
        }

    def get_status(self) -> Dict[str, Any]:
        dt_now = datetime.datetime.now(datetime.timezone.utc)
        now_et_dt = dt_now.astimezone(NY_TZ)
        now_et_str = _format_et_str(dt_now)
        now_hm = now_et_dt.strftime("%H:%M")
        now_mins = now_et_dt.hour * 60 + now_et_dt.minute
        today_et = now_et_dt.strftime("%Y-%m-%d")

        cfg = self.get_config()
        is_dual_v1_cfg = str(cfg.get("strategy_mode") or DUAL_V1_STRATEGY_ID).strip().upper() == DUAL_V1_STRATEGY_ID
        _, start_mins, _, _ = _parse_hhmm_minutes(cfg["entry_window_start_et"], "start")
        _, cutoff_mins, _, _ = _parse_hhmm_minutes(cfg["entry_window_cutoff_et"], "cutoff")
        if start_mins <= cutoff_mins:
            in_window_clock = start_mins <= now_mins <= cutoff_mins
        else:
            in_window_clock = (now_mins >= start_mins) or (now_mins <= cutoff_mins)

        reports = self._load_reports()
        open_positions_count = sum(1 for r in reports if r.get("status") == "OPEN")
        today_reports = [
            r
            for r in reports
            if r.get("source") == "AUTOPILOT"
            and (
                str(r.get("created_at_et") or "").startswith(today_et)
                or str(r.get("target_date") or "") >= today_et
            )
        ]

        anchor_telemetry = self._build_anchor_telemetry_snapshot(
            cfg=cfg,
            reports=reports,
            today_et=today_et,
            now_et_dt=now_et_dt,
        )

        tf_summary_map = (self._last_cycle_summary or {}).get("timeframes") or {}
        last_active_action = (
            (tf_summary_map.get("weekly") if (cfg["weekly_enabled"] and not cfg["daily_enabled"]) else tf_summary_map.get("daily"))
            or tf_summary_map.get("weekly")
            or tf_summary_map.get("daily")
            or {}
        )
        has_t1_waiting_t2 = (
            False
            if is_dual_v1_cfg
            else any(
                r.get("status") in EXECUTED_POSITION_STATUSES
                and str(r.get("tranche_stage") or "").upper() == "TRANCHE_1_OPEN"
                for r in today_reports
            )
        )
        if not cfg["enabled"]:
            today_cycle_code = "DISABLED"
            today_cycle_label_fa = "ربات خاموش است"
        elif has_t1_waiting_t2:
            today_cycle_code = "TRANCHE_1_OPEN"
            today_cycle_label_fa = (
                "قسط ۱ باز شد · مسدود موقت Anti-Chase برای قسط ۲"
                if anchor_telemetry.get("anti_chase_active")
                else "قسط ۱ (۶۰٪) فعال ✓ · در کمین قسط ۲ (۴۰٪ لندن/نیویورک)"
            )
        elif any(r.get("status") in EXECUTED_POSITION_STATUSES for r in today_reports):
            today_cycle_code = "POSITION_ENTERED"
            today_cycle_label_fa = "پوزیشن فعال ثبت شد ✓ (قفل چرخه کامل)"
        elif last_active_action.get("action") == "MARKET_DATA_UNAVAILABLE":
            today_cycle_code = "MARKET_DATA_UNAVAILABLE"
            today_cycle_label_fa = "مظنه تابلو موقتاً ناموجود (تلاش مجدد در تیک بعد)"
        elif last_active_action.get("action") == "WAITING_PULLBACK_ANTI_CHASE" or any(
            r.get("status") == "WAITING_PULLBACK_ANTI_CHASE" for r in today_reports
        ):
            today_cycle_code = "WAITING_PULLBACK_ANTI_CHASE"
            today_cycle_label_fa = "قفل ضدتعقیب ATR فعال (در انتظار پولبک ≤ ۰.۴۵ ATR)"
        elif last_active_action.get("action") == "WAITING_FOR_WINDOW":
            today_cycle_code = "WAITING_FOR_WINDOW"
            today_cycle_label_fa = (
                "در انتظار شروع پنجره هفتگی (یکشنبه ۱۹:۳۰ تا جمعه ۱۵:۴۵ ET)"
                if (cfg["weekly_enabled"] and not cfg["daily_enabled"])
                else f"در انتظار شروع پنجره ورود روز هدف ({cfg['entry_window_start_et']} ET)"
            )
        elif any(r.get("status") == "WAITING_FOR_EDGE" for r in today_reports):
            today_cycle_code = "WAITING_FOR_EDGE"
            today_cycle_label_fa = "در حال رصد استرایک ATM و لیمیت پولبک..."
        elif any(r.get("status") in SKIPPED_POSITION_STATUSES for r in today_reports if str(r.get("target_date")) == today_et):
            today_cycle_code = "SKIPPED_SAFETY_GATE"
            today_cycle_label_fa = "ردشده توسط فیلتر ایمنی"
        elif not in_window_clock and cfg["daily_enabled"]:
            today_cycle_code = "WAITING_FOR_WINDOW"
            today_cycle_label_fa = (
                f"در انتظار پنجره ورود ({cfg['entry_window_start_et']} تا {cfg['entry_window_cutoff_et']} ET)"
            )
        else:
            today_cycle_code = "MONITORING"
            today_cycle_label_fa = (
                f"اتوپایلوت هفتگی فعال (${float(cfg.get('weekly_max_budget_usd') or 100.0):.0f} · روزانه خاموش) — رصد قرارداد جمعه ۱۷:۰۰ NY"
                if (cfg["weekly_enabled"] and not cfg["daily_enabled"])
                else "در پنجره ورود — آماده اجرای دو پوزیشنی (ATM ~50¢ + لیمیت پولبک ۱۱:۳۰ ET)"
            )

        kalshi_st = self.kalshi_manager.get_public_status()
        price_sync_st = self.price_sync_manager.get_status(now_utc=dt_now)
        with self._file_lock:
            events_copy = list(self._recent_events[:35])

        return {
            "config": cfg,
            "strategy_mode": cfg.get("strategy_mode", DUAL_V1_STRATEGY_ID),
            "strategy_badge_fa": "🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)",
            "scheduler_running": self._scheduler_running,
            "kalshi_connected": bool(kalshi_st.get("connected")),
            "kalshi_env": kalshi_st.get("env"),
            "kalshi_risk_caps": {
                "max_order_usd": kalshi_st.get("max_order_usd"),
                "max_daily_exposure_usd": kalshi_st.get("max_daily_exposure_usd"),
            },
            "price_sync": price_sync_st,
            "now_utc": dt_now.isoformat(),
            "now_et": now_et_str,
            "now_et_hm": now_hm,
            "today_et_date": today_et,
            "in_entry_window": in_window_clock,
            "last_check_utc": self._last_check_utc,
            "last_check_et": self._last_check_et,
            "today_cycle_code": today_cycle_code,
            "today_cycle_label_fa": today_cycle_label_fa,
            "open_positions_count": open_positions_count,
            "total_reports_count": len(reports),
            "anchor_telemetry": anchor_telemetry,
            "last_cycle_summary": self._last_cycle_summary,
            "recent_events": events_copy,
        }

    @staticmethod
    def _compute_kpi_summary(reports: List[Dict[str, Any]]) -> Dict[str, Any]:
        total_cnt = len(reports)
        open_cnt = 0
        waiting_cnt = 0
        tp_hit_cnt = 0
        settled_win_cnt = 0
        settled_loss_cnt = 0
        skipped_cnt = 0

        total_fees = 0.0
        total_invested = 0.0
        open_exposure = 0.0
        reserved_limit_exposure = 0.0
        unrealized_pnl = 0.0
        realized_pnl = 0.0
        win_closed_cnt = 0
        loss_closed_cnt = 0

        for r in reports:
            st = str(r.get("status") or "")
            if st == "OPEN":
                open_cnt += 1
                open_exposure += _clean_num(r.get("open_exposure_usd") or r.get("total_cost_usd"), 0.0, 2)
                reserved_limit_exposure += _clean_num(r.get("reserved_limit_cost_usd"), 0.0, 2)
                unrealized_pnl += _clean_num(r.get("unrealized_pnl_usd"), 0.0, 2)
            elif st in (
                "WAITING_FOR_EDGE",
                "WAITING_PULLBACK_ANTI_CHASE",
                "WAITING_FOR_WINDOW",
                "MARKET_DATA_UNAVAILABLE",
            ):
                waiting_cnt += 1
            elif st == "TP_HIT":
                tp_hit_cnt += 1
            elif st == "SETTLED_WIN":
                settled_win_cnt += 1
            elif st == "SETTLED_LOSS":
                settled_loss_cnt += 1
            elif st in SKIPPED_POSITION_STATUSES:
                skipped_cnt += 1

            if st in EXECUTED_POSITION_STATUSES:
                total_fees += _clean_num(r.get("total_fee_usd"), 0.0, 2)
                total_invested += _clean_num(r.get("total_cost_usd"), 0.0, 2)

            if st in CLOSED_POSITION_STATUSES:
                rp = _clean_num(r.get("realized_pnl_usd"), 0.0, 2)
                realized_pnl += rp
                if rp >= 0:
                    win_closed_cnt += 1
                else:
                    loss_closed_cnt += 1

        closed_total = win_closed_cnt + loss_closed_cnt
        win_rate = round((win_closed_cnt / closed_total) * 100.0, 2) if closed_total > 0 else 0.0

        return {
            "total_reports": total_cnt,
            "executed_positions_count": open_cnt + closed_total,
            "open_count": open_cnt,
            "waiting_count": waiting_cnt,
            "tp_hit_count": tp_hit_cnt,
            "settled_count": settled_win_cnt + settled_loss_cnt,
            "settled_win_count": settled_win_cnt,
            "settled_loss_count": settled_loss_cnt,
            "skipped_count": skipped_cnt,
            "closed_count": closed_total,
            "win_count": win_closed_cnt,
            "loss_count": loss_closed_cnt,
            "win_rate_pct": win_rate,
            "total_fees_usd": round(total_fees, 2),
            "total_invested_usd": round(total_invested, 2),
            "open_exposure_usd": round(open_exposure, 2),
            "reserved_limit_exposure_usd": round(reserved_limit_exposure, 2),
            "committed_open_exposure_usd": round(open_exposure + reserved_limit_exposure, 2),
            "unrealized_pnl_usd": round(unrealized_pnl, 2),
            "realized_pnl_usd": round(realized_pnl, 2),
            "net_total_pnl_usd": round(realized_pnl + unrealized_pnl, 2),
        }

    def query_daily_reports(
        self,
        *,
        timeframe: str = "all",
        mode: str = "all",
        status: str = "all",
        source: str = "all",
        limit: int = 200,
    ) -> Dict[str, Any]:
        all_reports = self._load_reports()

        tf_f = str(timeframe or "all").strip().lower()
        mode_f = str(mode or "all").strip().upper().replace("-", "_")
        st_f = str(status or "all").strip().upper()
        src_f = str(source or "all").strip().upper()

        filtered: List[Dict[str, Any]] = []
        for r in all_reports:
            if tf_f not in ("all", "") and str(r.get("timeframe") or "").lower() != tf_f:
                continue
            if mode_f not in ("ALL", "") and str(r.get("execution_mode") or "").upper() != mode_f:
                continue
            if src_f not in ("ALL", "") and str(r.get("source") or "").upper() != src_f:
                continue
            if st_f not in ("ALL", ""):
                r_st = str(r.get("status") or "").upper()
                if st_f == "SETTLED" and r_st not in ("SETTLED_WIN", "SETTLED_LOSS"):
                    continue
                elif st_f == "SKIPPED" and r_st not in SKIPPED_POSITION_STATUSES:
                    continue
                elif st_f == "CLOSED" and r_st not in CLOSED_POSITION_STATUSES:
                    continue
                elif st_f not in ("SETTLED", "SKIPPED", "CLOSED") and r_st != st_f:
                    continue
            filtered.append(r)

        filtered.sort(
            key=lambda x: (str(x.get("created_at_utc") or ""), str(x.get("target_date") or "")),
            reverse=True,
        )
        safe_limit = max(1, min(1000, int(limit or 200)))
        kpi_filtered = self._compute_kpi_summary(filtered)
        kpi_global = self._compute_kpi_summary(all_reports)
        return {
            "kpi_summary": kpi_filtered,
            "global_kpi_summary": kpi_global,
            "total_matching": len(filtered),
            "reports": filtered[:safe_limit],
        }

    def export_reports_xlsx(
        self,
        *,
        timeframe: str = "all",
        mode: str = "all",
        status: str = "all",
        source: str = "all",
    ) -> bytes:
        queried = self.query_daily_reports(
            timeframe=timeframe,
            mode=mode,
            status=status,
            source=source,
            limit=1000,
        )
        reports = queried["reports"]
        kpi = queried["kpi_summary"]

        wb = openpyxl.Workbook()
        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        sub_fill = PatternFill(start_color="FEF3C7", end_color="FEF3C7", fill_type="solid")
        thin_border = Border(
            left=Side(style="thin", color="CBD5E1"),
            right=Side(style="thin", color="CBD5E1"),
            top=Side(style="thin", color="CBD5E1"),
            bottom=Side(style="thin", color="CBD5E1"),
        )

        # ---- Sheet 1: KPI_Summary ----
        ws_kpi = wb.active
        ws_kpi.title = "KPI_Summary"
        ws_kpi.append(["Metric", "Persian Label", "Value"])
        for col_idx in range(1, 4):
            cell = ws_kpi.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        kpi_rows = [
            ("Total Reports", "کل رکوردهای گزارش", kpi["total_reports"]),
            ("Executed Positions", "کل پوزیشن‌های اجراشده", kpi["executed_positions_count"]),
            ("Open Positions", "پوزیشن‌های باز فعلی", kpi["open_count"]),
            ("Auto-TP Hit Count", "نقدشده با Auto-TP", kpi["tp_hit_count"]),
            ("Settled 17:00 Win", "تسویه ۱۷:۰۰ برنده", kpi["settled_win_count"]),
            ("Settled 17:00 Loss", "تسویه ۱۷:۰۰ بازنده", kpi["settled_loss_count"]),
            ("Skipped by Safety Gates", "ردشده توسط گیت‌های ایمنی", kpi["skipped_count"]),
            ("Closed Win Rate (%)", "درصد برد پوزیشن‌های بسته‌شده (%)", kpi["win_rate_pct"]),
            ("Open Exposure ($)", "سرمایه درگیر باز ($)", kpi["open_exposure_usd"]),
            ("Unrealized PnL ($)", "سود/زیان شناور ($)", kpi["unrealized_pnl_usd"]),
            ("Realized PnL ($)", "سود/زیان تحقق‌یافته ($)", kpi["realized_pnl_usd"]),
            ("Total Kalshi Fees ($)", "مجموع کارمزدهای کالشی ($)", kpi["total_fees_usd"]),
            ("Net Total PnL ($)", "برآیند خالص کل ($)", kpi["net_total_pnl_usd"]),
        ]
        for metric_en, metric_fa, val in kpi_rows:
            ws_kpi.append([metric_en, metric_fa, val])

        # ---- Sheet 2: Daily_Position_Reports ----
        ws_rep = wb.create_sheet(title="Daily_Position_Reports")
        rep_headers = [
            "Report_ID",
            "Created_At_ET",
            "Source",
            "Execution_Mode",
            "Timeframe",
            "Target_Date",
            "Weekday",
            "Event_Ticker",
            "Formula_Name",
            "Predicted_Dir",
            "Recommended_Side",
            "Unique_Twins",
            "Confidence_Pct",
            "Consensus_Tier",
            "Vote_Ratio",
            "Size_Multiplier",
            "Barbell_Split",
            "Base_Price_P0",
            "TP1_Price",
            "TP2_Price",
            "TP3_Price",
            "Adverse_Price",
            "Total_Contracts",
            "Total_Cost_USD",
            "Total_Fee_USD",
            "Status",
            "Status_Label_FA",
            "Unrealized_PnL_USD",
            "Realized_PnL_USD",
            "ROI_Pct",
            "Settlement_BTC_Price",
            "Reason_FA",
        ]
        ws_rep.append(rep_headers)
        for col_idx in range(1, len(rep_headers) + 1):
            cell = ws_rep.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        # ---- Sheet 3: Position_Strike_Legs ----
        ws_legs = wb.create_sheet(title="Position_Strike_Legs")
        leg_headers = [
            "Report_ID",
            "Target_Date",
            "Source",
            "Execution_Mode",
            "Timeframe",
            "Event_Ticker",
            "Leg_Role",
            "Weight_Pct",
            "Order_ID",
            "Strike_Ticker",
            "Strike_Display",
            "Side",
            "Raw_Contracts",
            "Executed_Contracts",
            "Entry_Price_Cents",
            "Fair_Value_Cents",
            "Win_Twins_Ratio",
            "Net_Edge_Cents",
            "Raw_Quarter_Kelly_Pct",
            "Adjusted_Quarter_Kelly_Pct",
            "Entry_Fee_USD",
            "Total_Cost_USD",
            "Auto_TP_Cents",
            "Current_Bid_Cents",
            "Exit_Price_Cents",
            "Exit_Fee_USD",
            "Leg_Status",
            "Unrealized_PnL_USD",
            "Realized_PnL_USD",
            "Settlement_BTC_Price",
            "Entry_Mode",
            "EV_Per_Dollar",
            "FreeRoll_Contracts",
            "Runner_Contracts",
        ]
        ws_legs.append(leg_headers)
        for col_idx in range(1, len(leg_headers) + 1):
            cell = ws_legs.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center")

        for r in reports:
            cs = r.get("consensus_sizing") or {}
            ws_rep.append(
                [
                    r.get("report_id"),
                    r.get("created_at_et"),
                    r.get("source"),
                    r.get("execution_mode"),
                    str(r.get("timeframe") or "").upper(),
                    r.get("target_date"),
                    r.get("target_day") or "",
                    r.get("event_ticker"),
                    r.get("chain_name"),
                    r.get("predicted_dir"),
                    r.get("recommended_side"),
                    r.get("unique_twins_count"),
                    r.get("confidence_pct"),
                    cs.get("tier"),
                    cs.get("vote_ratio") or cs.get("vote_ratio_label"),
                    cs.get("effective_multiplier"),
                    r.get("strategy_split_label") or cs.get("barbell_split_label"),
                    r.get("base_price"),
                    (r.get("tp1") or {}).get("price"),
                    (r.get("tp2") or {}).get("price"),
                    (r.get("tp3") or {}).get("price"),
                    (r.get("adverse_bound") or {}).get("price"),
                    r.get("total_contracts"),
                    r.get("total_cost_usd"),
                    r.get("total_fee_usd"),
                    r.get("status"),
                    r.get("status_label_fa"),
                    r.get("unrealized_pnl_usd"),
                    r.get("realized_pnl_usd"),
                    r.get("roi_pct"),
                    r.get("settlement_btc_price"),
                    r.get("exit_reason_fa"),
                ]
            )
            for lg in r.get("legs") or []:
                tw_ratio = f"{lg.get('win_twins', 0)}/{lg.get('total_twins', 0)}"
                ws_legs.append(
                    [
                        r.get("report_id"),
                        r.get("target_date"),
                        r.get("source"),
                        r.get("execution_mode"),
                        str(r.get("timeframe") or "").upper(),
                        r.get("event_ticker"),
                        lg.get("role_label") or lg.get("role"),
                        lg.get("weight_pct"),
                        lg.get("order_id"),
                        lg.get("ticker"),
                        lg.get("strike_display"),
                        lg.get("side"),
                        lg.get("raw_contracts"),
                        lg.get("contracts"),
                        lg.get("entry_price_cents"),
                        lg.get("fair_cents"),
                        tw_ratio,
                        lg.get("net_edge_cents"),
                        lg.get("raw_quarter_kelly_pct"),
                        lg.get("adjusted_quarter_kelly_pct"),
                        lg.get("fee_dollars"),
                        lg.get("total_cost_usd"),
                        lg.get("auto_tp_cents"),
                        lg.get("current_bid_cents"),
                        lg.get("exit_price_cents"),
                        lg.get("exit_fee_usd"),
                        lg.get("leg_status"),
                        lg.get("unrealized_pnl_usd"),
                        lg.get("realized_pnl_usd"),
                        lg.get("settlement_btc_price"),
                        lg.get("entry_mode"),
                        lg.get("ev_per_dollar"),
                        lg.get("freeroll_contracts"),
                        lg.get("runner_contracts"),
                    ]
                )

        for ws in (ws_kpi, ws_rep, ws_legs):
            ws.freeze_panes = "A2"
            for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
                for cell in row:
                    cell.border = thin_border
                    if ws is ws_kpi and cell.column == 2:
                        cell.fill = sub_fill
            for col_idx in range(1, ws.max_column + 1):
                col_letter = get_column_letter(col_idx)
                max_len = max(
                    (len(str(ws.cell(row=r_i, column=col_idx).value or "")) for r_i in range(1, min(ws.max_row + 1, 120))),
                    default=12,
                )
                ws.column_dimensions[col_letter].width = min(44, max(13, max_len + 3))

        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

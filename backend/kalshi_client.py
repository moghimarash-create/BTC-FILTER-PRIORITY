"""Official Kalshi Trade API v2 Client, Asymmetric Auth (Ed25519 / RSA-PSS),
Empirical Twin Strike Matcher, Fee/Net-Edge/Quarter-Kelly & Barbell Execution Engine.

100% Zero External Coupling: connects ONLY to official Kalshi Trade API v2 endpoints.
100% Empirical Database Math: zero linear regression, zero Gaussian/normal distribution assumptions.
Strict Private-Key Redaction: private_key_pem is NEVER logged or returned in any response dict.
"""
from __future__ import annotations

import asyncio
import base64
import datetime
import hashlib
import json
import math
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ed25519, padding, rsa

NY_TZ = ZoneInfo("America/New_York")

PROD_PRIMARY_BASE_URL = "https://external-api.kalshi.com/trade-api/v2"
PROD_FALLBACK_BASE_URL = "https://api.elections.kalshi.com/trade-api/v2"

DEMO_PRIMARY_BASE_URL = "https://external-api.demo.kalshi.co/trade-api/v2"
DEMO_FALLBACK_BASE_URL = "https://demo-api.kalshi.co/trade-api/v2"

DEFAULT_PAPER_BANKROLL_USD = 1000.0
DEFAULT_MAX_ORDER_USD = 100.0
DEFAULT_MAX_DAILY_EXPOSURE_USD = 301.0

BTC_CLIENT_ORDER_ID_PREFIX = "bfp"
FORBIDDEN_FOREIGN_CLIENT_ORDER_PREFIXES = ("gfp", "sfp")
FORBIDDEN_FOREIGN_SERIES_PREFIXES = (
    "KXGOLDD",
    "KXGOLDW",
    "KXGOLD",
    "KXSILVERD",
    "KXSILVERW",
    "KXSILVER",
)
ALLOWED_BTC_SERIES_PREFIXES = ("KXBTCD", "KXBTCW", "KXBTC", "BTCD", "BTC")


def is_forbidden_foreign_client_order_id(client_order_id: Optional[str]) -> bool:
    """Return True if `client_order_id` carries a Gold (`gfp*`) or Silver (`sfp*`) prefix."""
    raw = str(client_order_id or "").strip().lower()
    if not raw:
        return False
    for pref in FORBIDDEN_FOREIGN_CLIENT_ORDER_PREFIXES:
        p = pref.lower()
        if raw == p or raw.startswith(f"{p}-") or raw.startswith(f"{p}_"):
            return True
    return False


def normalize_and_assert_btc_client_order_id(
    client_order_id: Optional[str],
    fallback_suffix: str = "",
) -> str:
    """
    Guarantee 100% of Bitcoin Kalshi orders carry the dedicated `bfp` prefix and
    explicitly block any foreign Gold (`gfp*`) or Silver (`sfp*`) `client_order_id`.
    """
    raw = str(client_order_id or "").strip()
    if is_forbidden_foreign_client_order_id(raw):
        raise ValueError(
            f"ایزولاسیون حساب مشترک کالشی: شناسه سفارش '{raw}' متعلق به سرویس طلا/نقره است و در سرویس بیت‌کوین مسدود شد."
        )
    if not raw:
        eff_sfx = fallback_suffix or uuid.uuid4().hex[:12]
        return f"{BTC_CLIENT_ORDER_ID_PREFIX}-{eff_sfx}"
    low = raw.lower()
    pref = BTC_CLIENT_ORDER_ID_PREFIX.lower()
    if low == pref or low.startswith(f"{pref}-"):
        return raw
    return f"{BTC_CLIENT_ORDER_ID_PREFIX}-{raw}"


def is_btc_series_ticker(
    ticker_or_event: Optional[str],
    extra_allowed_prefixes: Optional[Sequence[str]] = None,
) -> bool:
    """
    Verify a Kalshi market/event ticker belongs strictly to Bitcoin (`KXBTCD`, `KXBTCW`, etc.)
    and NEVER to Gold (`KXGOLDD`, `KXGOLDW`) or Silver (`KXSILVERD`, `KXSILVERW`).
    """
    raw = str(ticker_or_event or "").strip().upper()
    if not raw:
        return False
    series_part = raw.split("-", 1)[0]
    for bad in FORBIDDEN_FOREIGN_SERIES_PREFIXES:
        if series_part == bad or raw.startswith(bad):
            return False
    allowed = list(ALLOWED_BTC_SERIES_PREFIXES)
    if extra_allowed_prefixes:
        for ep in extra_allowed_prefixes:
            ep_up = str(ep or "").strip().upper()
            if ep_up and not any(ep_up.startswith(bad) for bad in FORBIDDEN_FOREIGN_SERIES_PREFIXES):
                if ep_up not in allowed:
                    allowed.append(ep_up)
    return any(series_part == pref or series_part.startswith(pref) for pref in allowed)


def assert_btc_ticker_isolation(
    ticker_or_event: Optional[str],
    extra_allowed_prefixes: Optional[Sequence[str]] = None,
) -> None:
    """Raise ValueError immediately if a non-Bitcoin (e.g. Gold or Silver) ticker is targeted."""
    raw = str(ticker_or_event or "").strip()
    if not is_btc_series_ticker(raw, extra_allowed_prefixes=extra_allowed_prefixes):
        raise ValueError(
            f"ایزولاسیون حساب مشترک کالشی: تیکر '{raw}' متعلق به بیت‌کوین (KXBTCD / KXBTCW) نیست و برای حفاظت از سفارش‌های طلا و نقره مسدود شد."
        )

MONTH_ABBR_MAP = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}


def normalize_pem_key(raw_pem: str) -> str:
    """Normalize escaped \\n sequences and surrounding whitespace in a PEM private key."""
    if not raw_pem:
        return ""
    cleaned = raw_pem.strip()
    if "\\n" in cleaned and "\n" not in cleaned:
        cleaned = cleaned.replace("\\n", "\n")
    elif "\\n" in cleaned:
        cleaned = cleaned.replace("\\r\\n", "\n").replace("\\n", "\n")
    cleaned = cleaned.replace("\r\n", "\n").strip()
    return cleaned + ("\n" if not cleaned.endswith("\n") else "")


def mask_api_key_id(key_id: Optional[str]) -> Optional[str]:
    """Return a safe masked identifier like 'a952...a608c' without exposing full key."""
    if not key_id:
        return None
    s = key_id.strip()
    if not s:
        return None
    if len(s) <= 9:
        return f"{s[:2]}...{s[-2:]}" if len(s) >= 4 else "***"
    return f"{s[:4]}...{s[-5:]}"


def load_and_detect_private_key(raw_pem: str) -> Tuple[Any, str]:
    """
    Load PEM private key and detect algorithm:
    - Ed25519PrivateKey -> 'Ed25519'
    - RSAPrivateKey     -> 'RSA-PSS'
    Raises ValueError on invalid or unsupported key.
    """
    pem_norm = normalize_pem_key(raw_pem)
    if not pem_norm:
        raise ValueError("کلید خصوصی PEM خالی است.")
    try:
        key_obj = serialization.load_pem_private_key(pem_norm.encode("utf-8"), password=None)
    except Exception as exc:
        raise ValueError(f"فرمت کلید خصوصی PEM نامعتبر است: {type(exc).__name__}") from exc

    if isinstance(key_obj, ed25519.Ed25519PrivateKey):
        return key_obj, "Ed25519"
    if isinstance(key_obj, rsa.RSAPrivateKey):
        return key_obj, "RSA-PSS"
    raise ValueError(
        f"نوع کلید پشتیبانی نمی‌شود ({type(key_obj).__name__}). فقط Ed25519 و RSA-PSS مجاز هستند."
    )


def strip_query_for_kalshi_signature(full_url_or_path: str) -> str:
    """
    Extract exact `path_without_query` starting with `/trade-api/v2/...` and stripping `?` and query params.
    Example:
      'https://external-api.kalshi.com/trade-api/v2/portfolio/positions?limit=100'
      -> '/trade-api/v2/portfolio/positions'
      '/portfolio/events/orders/123?market_ticker=KXBTCD-26DEC1917-T47000'
      -> '/trade-api/v2/portfolio/events/orders/123'
    """
    raw = (full_url_or_path or "").strip()
    no_q = raw.split("?", 1)[0]
    if no_q.startswith("http://") or no_q.startswith("https://"):
        parsed = urlparse(no_q)
        path = parsed.path
    else:
        path = no_q
    if not path.startswith("/"):
        path = "/" + path
    if not path.startswith("/trade-api/v2"):
        path = "/trade-api/v2" + path
    return path


def sign_kalshi_request(
    private_key_obj: Any,
    timestamp_ms: str,
    method: str,
    full_url_or_path: str,
) -> Tuple[str, str]:
    """
    Sign Kalshi Trade API v2 pre-hash string `f"{timestamp_ms}{method.upper()}{path_without_query}"`.
    Returns `(signature_b64, path_without_query)`.
    """
    path_without_query = strip_query_for_kalshi_signature(full_url_or_path)
    prehash = f"{timestamp_ms}{method.upper()}{path_without_query}"
    msg_bytes = prehash.encode("utf-8")

    if isinstance(private_key_obj, ed25519.Ed25519PrivateKey):
        sig_bytes = private_key_obj.sign(msg_bytes)
    elif isinstance(private_key_obj, rsa.RSAPrivateKey):
        sig_bytes = private_key_obj.sign(
            msg_bytes,
            padding.PSS(
                mgf=padding.MGF1(hashes.SHA256()),
                salt_length=padding.PSS.DIGEST_LENGTH,
            ),
            hashes.SHA256(),
        )
    else:
        raise ValueError("کلید خصوصی نامعتبر برای امضای کالشی.")

    return base64.b64encode(sig_bytes).decode("ascii"), path_without_query


# ---- Exact Verbatim Kalshi Fee, Net Edge, Quarter-Kelly & V2 Order Payload Functions ----
def compute_kalshi_taker_fee_dollars(contracts: int, price_dollars: float) -> float:
    """Verbatim Kalshi Taker Fee: ceil(0.07 * C * P * (1 - P) * 100) / 100."""
    c = max(0, int(contracts))
    if c <= 0 or price_dollars <= 0.0 or price_dollars >= 1.0:
        return 0.0
    return math.ceil(0.07 * c * price_dollars * (1.0 - price_dollars) * 100.0) / 100.0


def compute_kalshi_maker_fee_dollars(contracts: int, price_dollars: float) -> float:
    """Verbatim Kalshi Maker Fee: ceil(0.0175 * C * P * (1 - P) * 100) / 100."""
    c = max(0, int(contracts))
    if c <= 0 or price_dollars <= 0.0 or price_dollars >= 1.0:
        return 0.0
    return math.ceil(0.0175 * c * price_dollars * (1.0 - price_dollars) * 100.0) / 100.0


STRATEGY4_MIN_ASK_CENTS = 14
STRATEGY4_MAX_ASK_CENTS = 62
STRATEGY4_MAX_SPREAD_CENTS = 12
STRATEGY4_DEFAULT_MIN_NET_EDGE_CENTS = 2.0
STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR = 0.15

# ---- DUAL_ATM_PULLBACK_V1 Constants (Position 1 ATM ~50¢ No-TP + Position 2 Resting Pullback Limit No-TP, 11:30 ET Auto-Expiry) ----
DUAL_V1_STRATEGY_ID = "DUAL_ATM_PULLBACK_V1"
DUAL_V1_PRIMARY_MIN_ASK_CENTS = 42
DUAL_V1_PRIMARY_MAX_ASK_CENTS = 60
DUAL_V1_FALLBACK_MIN_ASK_CENTS = 38
DUAL_V1_FALLBACK_MAX_ASK_CENTS = 64
DUAL_V1_TARGET_ATM_CENTS = 50
DUAL_V1_MAX_SPREAD_CENTS = 12

DUAL_V1_PULLBACK_IDEAL_MIN_ASK_CENTS = 56
DUAL_V1_PULLBACK_IDEAL_MAX_ASK_CENTS = 78
DUAL_V1_PULLBACK_TARGET_ASK_CENTS = 63

DUAL_V1_LIMIT_TARGET_STRONG_CENTS = 45
DUAL_V1_LIMIT_TARGET_CAUTIOUS_CENTS = 43
DUAL_V1_LIMIT_MIN_CENTS = 35
DUAL_V1_LIMIT_MAX_CENTS = 48
DUAL_V1_CANCEL_AFTER_ET = "11:30"


def maker_fee_per_contract(price_cents: int) -> float:
    """
    Unit Kalshi Maker fee rate (`0.0175 * p * (1 - p)`) at `price_cents` (`p = price_cents / 100.0`).
    At `45¢`: `0.0175 * 0.45 * 0.55 = 0.00433125` USD/contract -> `c2 = 0.45433125` -> `w1 = round(1 - c2, 4) = 0.5457 (~0.546)`.
    """
    p = max(0.0, min(1.0, float(price_cents) / 100.0))
    if p <= 0.0 or p >= 1.0:
        return 0.0
    return 0.0175 * p * (1.0 - p)


def compute_dual_pullback_limit_price_cents(
    *,
    target_limit_cents: int,
    side_bid_2_cents: int,
    side_ask_2_cents: int,
) -> int:
    """
    Non-Crossing Resting Limit Guard (`گارد سخت عدم تقاطع فوری اردربوک`):
      `limit_2_cents = clamp(min(target_limit_cents, side_bid_2 - 2, side_ask_2 - 3), 35, 48)`
    Guarantees the order sits strictly below current Bid as a Resting Maker order (`75%` fee discount).
    """
    raw_lim = min(int(target_limit_cents), int(side_bid_2_cents) - 2, int(side_ask_2_cents) - 3)
    return max(DUAL_V1_LIMIT_MIN_CENTS, min(DUAL_V1_LIMIT_MAX_CENTS, int(raw_lim)))


def compute_dual_pullback_v1_sizing(
    *,
    b_eff_usd: float,
    ask_1_cents: int,
    limit_2_cents: Optional[int],
    signal_win_prob_q: float,
    is_cautious_2of3: bool,
    max_order_usd: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Exact verbatim mathematical sizing for `DUAL_ATM_PULLBACK_V1`:
      - Unit effective cost of Leg 2 with Kalshi Maker fee:
          `c2 = (limit_2_cents / 100.0) + maker_fee_per_contract(limit_2_cents)`
      - 3 Weight Regimes:
          1) `3/3` (`not is_cautious_2of3`) and `q >= 0.80`: `w1 = 0.60`, `w2 = 0.40` (`limit_2 = 45¢` target)
          2) `3/3` (`not is_cautious_2of3`) and `q < 0.80`: `w1 = round(1.0 - c2, 4)` (~0.546), `w2 = round(1.0 - w1, 4)` (~0.454)
          3) `2/3 CAUTIOUS` (`is_cautious_2of3`): `w1 = 0.50`, `w2 = 0.50` (`limit_2 = 43¢` target)
      - Integer contract counts:
          * `N1` maximized in `B_eff * w1` with exact Kalshi Taker fee ceiling (`ceil(7 * C * p1 * (1 - p1)) / 100`).
          * `N2` maximized in exact remainder `B_rem = B_eff - cost_1` with exact Kalshi Maker fee ceiling
            (`ceil(1.75 * C * p2 * (1 - p2)) / 100`) so `cost_1 + committed_cost_2 <= min(B_eff, max_order_usd)`
            without exceeding by even `$0.01`.
          * If `B_eff` is very small and `N2 < 1` (or `limit_2_cents is None`), 100% of `B_eff` is allocated to `N1`.
    """
    hard_cap = round(max(0.0, float(b_eff_usd)), 2)
    if max_order_usd is not None:
        hard_cap = round(min(hard_cap, max(0.0, float(max_order_usd))), 2)

    q_clean = max(0.0, min(1.0, float(signal_win_prob_q)))
    eff_lim2 = int(limit_2_cents) if limit_2_cents is not None else (
        DUAL_V1_LIMIT_TARGET_CAUTIOUS_CENTS if is_cautious_2of3 else DUAL_V1_LIMIT_TARGET_STRONG_CENTS
    )
    c2_unit = (eff_lim2 / 100.0) + maker_fee_per_contract(eff_lim2)

    if is_cautious_2of3:
        w1 = 0.50
        w2 = 0.50
        regime_code = "CAUTIOUS_2OF3_50_50"
        regime_label_fa = "توافق ۲ از ۳ احتیاطی (۵۰٪ / ۵۰٪ · لیمیت ۴۳¢)"
    elif q_clean >= 0.80 - 1e-9:
        w1 = 0.60
        w2 = 0.40
        regime_code = "STRONG_3OF3_HIGH_Q_60_40"
        regime_label_fa = "توافق ۳ از ۳ قوی با q ≥ ۸۰٪ (۶۰٪ / ۴۰٪ · لیمیت ۴۵¢)"
    else:
        w1 = round(1.0 - c2_unit, 4)
        w2 = round(1.0 - w1, 4)
        regime_code = "STRONG_3OF3_BREAKEVEN_W1"
        regime_label_fa = f"توافق ۳ از ۳ بیمه سربه‌سر ({w1 * 100:.1f}٪ / {w2 * 100:.1f}٪ · لیمیت ۴۵¢)"

    p1 = float(ask_1_cents) / 100.0

    def _max_taker_contracts(p_val: float, cap_usd: float) -> Tuple[int, float, float]:
        if cap_usd <= 0.0 or p_val <= 0.0 or p_val >= 1.0:
            return 0, 0.0, 0.0
        upper = int(cap_usd / p_val) + 2
        best_c = 0
        best_fee = 0.0
        best_cost = 0.0
        for cand_c in range(upper, 0, -1):
            fee_v = compute_kalshi_taker_fee_dollars(cand_c, p_val)
            cost_v = round(cand_c * p_val + fee_v, 2)
            if cost_v <= cap_usd + 1e-9:
                best_c = cand_c
                best_fee = round(fee_v, 2)
                best_cost = cost_v
                break
        return best_c, best_fee, best_cost

    def _max_maker_contracts(p_val: float, cap_usd: float) -> Tuple[int, float, float]:
        if cap_usd <= 0.0 or p_val <= 0.0 or p_val >= 1.0:
            return 0, 0.0, 0.0
        upper = int(cap_usd / p_val) + 2
        best_c = 0
        best_fee = 0.0
        best_cost = 0.0
        for cand_c in range(upper, 0, -1):
            fee_v = compute_kalshi_maker_fee_dollars(cand_c, p_val)
            cost_v = round(cand_c * p_val + fee_v, 2)
            if cost_v <= cap_usd + 1e-9:
                best_c = cand_c
                best_fee = round(fee_v, 2)
                best_cost = cost_v
                break
        return best_c, best_fee, best_cost

    single_leg_fallback = False
    if limit_2_cents is not None:
        budget_1 = round(hard_cap * w1, 4)
        n1, fee_1, cost_1 = _max_taker_contracts(p1, min(hard_cap, budget_1))
        b_rem = round(max(0.0, hard_cap - cost_1), 4)
        p2 = float(limit_2_cents) / 100.0
        n2, fee_2, committed_cost_2 = _max_maker_contracts(p2, b_rem)
        while n2 > 0 and round(cost_1 + committed_cost_2, 2) > hard_cap + 1e-9:
            n2 -= 1
            fee_2 = round(compute_kalshi_maker_fee_dollars(n2, p2), 2) if n2 > 0 else 0.0
            committed_cost_2 = round(n2 * p2 + fee_2, 2) if n2 > 0 else 0.0

        if n2 < 1 or n1 < 1:
            n1, fee_1, cost_1 = _max_taker_contracts(p1, hard_cap)
            n2 = 0
            fee_2 = 0.0
            committed_cost_2 = 0.0
            b_rem = round(max(0.0, hard_cap - cost_1), 4)
            single_leg_fallback = True
    else:
        n1, fee_1, cost_1 = _max_taker_contracts(p1, hard_cap)
        n2 = 0
        fee_2 = 0.0
        committed_cost_2 = 0.0
        b_rem = round(max(0.0, hard_cap - cost_1), 4)
        single_leg_fallback = True

    return {
        "b_eff_usd": hard_cap,
        "signal_win_prob_q": round(q_clean, 4),
        "c2_unit_effective": round(c2_unit, 6),
        "w1": w1,
        "w2": w2,
        "sizing_regime": regime_code,
        "sizing_regime_label_fa": regime_label_fa,
        "single_leg_fallback": single_leg_fallback,
        "n1": n1,
        "fee_1_usd": fee_1,
        "cost_1_usd": cost_1,
        "b_rem_usd": round(b_rem, 2),
        "n2": n2,
        "fee_2_maker_usd": fee_2,
        "committed_cost_2_usd": committed_cost_2,
        "committed_total_cost_usd": round(cost_1 + committed_cost_2, 2),
    }


def is_directional_threshold_market(market: Dict[str, Any]) -> bool:
    """
    Allow ONLY directional threshold (`T`-strike / `Above-Below`) Kalshi markets.
    Strictly reject any `B`-bracket / ranged (`between`) market.
    """
    st_type = str(market.get("strike_type") or "greater").strip().lower()
    if st_type in ("between", "bracket", "ranged", "range"):
        return False
    tkr = str(market.get("ticker") or "").strip().upper()
    if "-" in tkr:
        strike_seg = tkr.rsplit("-", 1)[-1]
        if strike_seg.startswith("B"):
            return False
    return True


def compute_strategy4_ev_metrics(
    q_model: float,
    ask_cents: Optional[float],
    contracts: int = 1,
) -> Dict[str, float]:
    """
    Verbatim Strategy 4 Post-Fee Expected Value per Dollar (`EV_per_dollar`):
      - `p = ask_cents / 100.0`
      - `fee_usd = math.ceil(7 * C * p * (1.0 - p)) / 100.0`
      - `c_eff = p + fee_usd / max(C, 1)`
      - `net_edge_cents = 100.0 * (q_model - c_eff)`
      - `ev_per_dollar = (q_model - c_eff) / c_eff`
    """
    if (
        ask_cents is None
        or math.isnan(float(ask_cents))
        or math.isinf(float(ask_cents))
        or float(ask_cents) < 1.0
        or float(ask_cents) > 99.0
    ):
        return {
            "fee_usd": 0.0,
            "c_eff": 1.0,
            "net_edge_cents": -100.0,
            "ev_per_dollar": -1.0,
        }
    C = max(1, int(contracts))
    p = float(ask_cents) / 100.0
    q = max(0.0, min(1.0, float(q_model)))
    fee_usd = math.ceil(7 * C * p * (1.0 - p)) / 100.0
    c_eff = p + fee_usd / max(C, 1)
    if c_eff <= 0.0:
        return {
            "fee_usd": 0.0,
            "c_eff": 1.0,
            "net_edge_cents": -100.0,
            "ev_per_dollar": -1.0,
        }
    net_edge_cents = 100.0 * (q - c_eff)
    ev_per_dollar = (q - c_eff) / c_eff
    return {
        "fee_usd": round(fee_usd, 2),
        "c_eff": round(c_eff, 6),
        "net_edge_cents": round(net_edge_cents, 4),
        "ev_per_dollar": round(ev_per_dollar, 6),
    }


def compute_strategy4_tp_and_freeroll_plan(
    legs: Sequence[Dict[str, Any]],
    total_filled_basket_cost_usd: float,
    auto_tp_enabled: bool = True,
) -> List[Dict[str, Any]]:
    """
    Compute Strategy 4 Smart `Free-Roll` exit parameters per leg:
      - Leg 1 (`anchor_atm`):
          `tp1_cents = min(90, max(entry1_cents + 24, fair_prob1_cents - 2, 78))` (clamped integer in `[76, 90]`)
          `freeroll_sell_count = min(filled_count_leg1, math.ceil(total_filled_basket_cost_usd / net_proceeds_per_contract))`
          `runner_contracts = filled_count_leg1 - freeroll_sell_count` (held open to `17:00 ET` `$1.00` settlement)
      - Leg 2 (`accelerator`, `26..41¢` or `18..41¢`):
          `tp2_cents = min(90, max(88, entry2_cents + 35))` (protective ceiling `88..90¢`, never sold early)
      - Leg 3 (`convex_runner`, `14..25¢`):
          `tp3_cents = 92` (held as Convex Runner to `$1.00` settlement or `92¢` protective ceiling)
    """
    total_cost = max(0.0, float(total_filled_basket_cost_usd))
    out: List[Dict[str, Any]] = []

    for lg in legs:
        role = str(lg.get("role") or "").strip().lower()
        entry_c = int(round(float(lg.get("entry_price_cents") or lg.get("price_cents") or 50)))
        fair_c = float(lg.get("fair_cents") if lg.get("fair_cents") is not None else 50.0)
        raw_filled = lg.get("filled_contracts")
        filled_c = max(
            0,
            int(raw_filled if raw_filled is not None else (lg.get("contracts") or 0)),
        )

        if role == "anchor_atm":
            raw_tp1 = min(90.0, max(float(entry_c) + 24.0, fair_c - 2.0, 78.0))
            tp_cents = max(76, min(90, int(round(raw_tp1))))
            p_tp1 = tp_cents / 100.0
            unit_exit_fee = (
                compute_kalshi_maker_fee_dollars(max(filled_c, 1), p_tp1) / max(filled_c, 1)
            )
            net_proceeds_per_contract = max(0.01, p_tp1 - unit_exit_fee)
            if filled_c >= 1 and total_cost > 0.0:
                freeroll_sell_count = min(
                    filled_c,
                    max(1, int(math.ceil(total_cost / net_proceeds_per_contract))),
                )
            else:
                freeroll_sell_count = 0
            runner_cnt = max(0, filled_c - freeroll_sell_count)
            desired_sell = freeroll_sell_count if auto_tp_enabled else 0
            exit_kind = "FREEROLL_ANCHOR"
        elif role == "convex_runner":
            tp_cents = 92
            p_tp3 = tp_cents / 100.0
            unit_exit_fee = (
                compute_kalshi_maker_fee_dollars(max(filled_c, 1), p_tp3) / max(filled_c, 1)
            )
            net_proceeds_per_contract = max(0.01, p_tp3 - unit_exit_fee)
            freeroll_sell_count = 0
            runner_cnt = filled_c
            desired_sell = filled_c if auto_tp_enabled else 0
            exit_kind = "CONVEX_RUNNER_92"
        else:
            # `accelerator` (or generic non-anchor leg)
            tp_cents = max(88, min(90, int(round(min(90.0, max(88.0, float(entry_c) + 35.0))))))
            p_tp2 = tp_cents / 100.0
            unit_exit_fee = (
                compute_kalshi_maker_fee_dollars(max(filled_c, 1), p_tp2) / max(filled_c, 1)
            )
            net_proceeds_per_contract = max(0.01, p_tp2 - unit_exit_fee)
            freeroll_sell_count = 0
            runner_cnt = 0 if auto_tp_enabled else filled_c
            desired_sell = filled_c if auto_tp_enabled else 0
            exit_kind = "ACCELERATOR_CEILING_88"

        # Guarantee TP is strictly above entry_c and <= 92 (never > 99)
        tp_cents = min(92, max(entry_c + 1, tp_cents))

        out.append(
            {
                "role": role,
                "exit_strategy": exit_kind,
                "suggested_auto_tp_cents": tp_cents,
                "auto_tp_cents": tp_cents if auto_tp_enabled else None,
                "filled_contracts": filled_c,
                "freeroll_contracts": freeroll_sell_count if auto_tp_enabled else 0,
                "planned_freeroll_contracts": freeroll_sell_count,
                "runner_contracts": runner_cnt if auto_tp_enabled else filled_c,
                "planned_runner_contracts": runner_cnt,
                "desired_sell_contracts": desired_sell,
                "net_proceeds_per_contract": round(net_proceeds_per_contract, 4),
            }
        )
    return out


def compute_fee_adjusted_edge_and_kelly(
    fair_prob: float,
    price_cents: Optional[float],
    contracts: int = 1,
    is_maker: bool = False,
) -> Dict[str, Any]:
    """
    Compute Kalshi fee, gross_edge_cents, effective_cost, net_edge_cents, and fee-adjusted Quarter-Kelly
    using the exact verbatim user formulas.
    """
    if (
        price_cents is None
        or math.isnan(price_cents)
        or math.isinf(price_cents)
        or price_cents < 1.0
        or price_cents > 99.0
    ):
        return {
            "valid_price": False,
            "price_cents": None,
            "price_dollars": None,
            "fee_dollars": 0.0,
            "maker_fee_dollars": 0.0,
            "fee_per_contract_cents": 0.0,
            "effective_cost": None,
            "gross_edge_cents": None,
            "net_edge_cents": None,
            "full_kelly": 0.0,
            "quarter_kelly": 0.0,
            "quarter_kelly_pct": 0.0,
            "is_positive_net_edge": False,
        }

    c = max(1, int(contracts))
    fp = max(0.0, min(1.0, float(fair_prob)))
    price_dollars = round(float(price_cents) / 100.0, 4)

    taker_fee = compute_kalshi_taker_fee_dollars(c, price_dollars)
    maker_fee = compute_kalshi_maker_fee_dollars(c, price_dollars)
    active_fee = maker_fee if is_maker else taker_fee

    gross_edge_cents = (fp - price_dollars) * 100.0
    effective_cost = price_dollars + (active_fee / c)
    net_edge_cents = (fp - effective_cost) * 100.0

    if fp <= effective_cost or effective_cost >= 1.0:
        full_kelly = 0.0
        quarter_kelly = 0.0
    else:
        full_kelly = (fp - effective_cost) / (1.0 - effective_cost)
        quarter_kelly = 0.25 * full_kelly

    return {
        "valid_price": True,
        "price_cents": round(float(price_cents), 2),
        "price_dollars": price_dollars,
        "fee_dollars": round(taker_fee, 2),
        "maker_fee_dollars": round(maker_fee, 2),
        "active_fee_dollars": round(active_fee, 2),
        "fee_per_contract_cents": round((active_fee / c) * 100.0, 2),
        "effective_cost": round(effective_cost, 4),
        "gross_edge_cents": round(gross_edge_cents, 2),
        "net_edge_cents": round(net_edge_cents, 2),
        "full_kelly": round(full_kelly, 6),
        "quarter_kelly": round(quarter_kelly, 6),
        "quarter_kelly_pct": round(quarter_kelly * 100.0, 2),
        "is_positive_net_edge": bool(net_edge_cents > 0.0 and quarter_kelly > 0.0),
    }


_PERSIAN_DIGITS_MAP = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _to_persian_digits(val: Any) -> str:
    return str(val).translate(_PERSIAN_DIGITS_MAP)


def build_consensus_sizing_payload(
    *,
    is_ensemble: bool,
    predicted_dir: str,
    agree_count: int,
    total_members: int,
    ref_consensus_dir: Optional[str] = None,
    ref_agree_count: Optional[int] = None,
    ref_total_members: int = 3,
    consensus_sizing_enabled: bool = True,
) -> Dict[str, Any]:
    """
    100% Empirical Consensus-Scaled Quarter-Kelly & Dynamic Barbell Split Resolver:
      - Ensemble (`is_ensemble=True`, 3 or 5 members):
          * `3/3` or `5/5` -> `FULL`       | `multiplier = 1.00` | Barbell `70/30`
          * `4/5`          -> `STRONG`     | `multiplier = 0.80` | Barbell `80/20`
          * `2/3` or `3/5` -> `CAUTIOUS`   | `multiplier = 0.50` | Barbell `85/15`
      - Single Chain (`is_ensemble=False`, compared against 3 reference formulas `Base 1 + Disc 1 + Disc 2`):
          * Aligned with `3/3` ref (`agree_count == 3`) -> `FULL`       | `multiplier = 1.00` | Barbell `70/30`
          * Aligned with `2/3` ref (`agree_count == 2`) -> `CAUTIOUS`   | `multiplier = 0.50` | Barbell `85/15`
          * Contrary to ref majority (`1/3` or `0/3`)   -> `CONTRARIAN` | `multiplier = 0.25` | Barbell `100/0` (0 Sniper)
      - When `consensus_sizing_enabled=False`, `effective_multiplier = 1.00` and effective Barbell split = `70/30`.
    """
    clean_dir = "DOWN" if str(predicted_dir or "UP").strip().upper() == "DOWN" else "UP"
    tot = max(1, int(total_members or 3))
    ag = max(0, min(tot, int(agree_count)))
    ag_fa = _to_persian_digits(ag)
    tot_fa = _to_persian_digits(tot)

    if is_ensemble:
        ref_dir_clean = clean_dir
        aligned_with_ref = True
        if ag >= tot:
            tier = "FULL"
            multiplier = 1.00
            raw_anchor_pct, raw_sniper_pct = 70, 30
            badge_text = f"توافق کامل {ag_fa} از {tot_fa} ★ · سایز ۱۰۰٪ (1.00x) · باربل ۷۰/۳۰"
        elif tot == 5 and ag == 4:
            tier = "STRONG"
            multiplier = 0.80
            raw_anchor_pct, raw_sniper_pct = 80, 20
            badge_text = "توافق قوی ۴ از ۵ · سایز ۸۰٪ (0.80x) · باربل ۸۰/۲۰"
        else:
            tier = "CAUTIOUS"
            multiplier = 0.50
            raw_anchor_pct, raw_sniper_pct = 85, 15
            badge_text = f"توافق مرزی {ag_fa} از {tot_fa} ⚠️ · سایز احتیاطی ۵۰٪ (0.50x) · باربل دفاعی ۸۵/۱۵"
    else:
        tot = 3
        tot_fa = "۳"
        ag = max(0, min(3, int(agree_count)))
        ag_fa = _to_persian_digits(ag)
        ref_dir_clean = (
            str(ref_consensus_dir).strip().upper()
            if ref_consensus_dir in ("UP", "DOWN")
            else (clean_dir if ag >= 2 else ("DOWN" if clean_dir == "UP" else "UP"))
        )
        aligned_with_ref = ag >= 2 and clean_dir == ref_dir_clean
        if ag >= 3:
            tier = "FULL"
            multiplier = 1.00
            raw_anchor_pct, raw_sniper_pct = 70, 30
            badge_text = "توافق کامل ۳ از ۳ ★ · سایز ۱۰۰٪ (1.00x) · باربل ۷۰/۳۰"
        elif ag == 2:
            tier = "CAUTIOUS"
            multiplier = 0.50
            raw_anchor_pct, raw_sniper_pct = 85, 15
            badge_text = "توافق مرزی ۲ از ۳ ⚠️ · سایز احتیاطی ۵۰٪ (0.50x) · باربل دفاعی ۸۵/۱۵"
        else:
            tier = "CONTRARIAN"
            multiplier = 0.25
            raw_anchor_pct, raw_sniper_pct = 100, 0
            badge_text = "خلاف اجماع مرجع ⛔ · سایز حداقلی ۲۵٪ (0.25x) · فقط لنگر امن ۱۰۰/۰"

    enabled = bool(consensus_sizing_enabled)
    eff_mult = round(multiplier if enabled else 1.00, 2)
    eff_anchor_pct = raw_anchor_pct if enabled else 70
    eff_sniper_pct = raw_sniper_pct if enabled else 30

    return {
        "enabled": enabled,
        "is_ensemble": bool(is_ensemble),
        "tier": tier,
        "agree_count": ag,
        "total_members": tot,
        "vote_ratio": f"{ag}/{tot}",
        "predicted_dir": clean_dir,
        "ref_consensus_dir": ref_dir_clean,
        "ref_agree_count": int(ref_agree_count if ref_agree_count is not None else max(ag, tot - ag)),
        "ref_total_members": int(ref_total_members or 3),
        "aligned_with_ref_majority": bool(aligned_with_ref),
        "multiplier": round(multiplier, 2),
        "effective_multiplier": eff_mult,
        "raw_anchor_weight_pct": raw_anchor_pct,
        "raw_sniper_weight_pct": raw_sniper_pct,
        "anchor_weight_pct": eff_anchor_pct,
        "sniper_weight_pct": eff_sniper_pct,
        "barbell_split_label": f"{eff_anchor_pct}/{eff_sniper_pct}",
        "raw_barbell_split_label": f"{raw_anchor_pct}/{raw_sniper_pct}",
        "badge_text": badge_text,
    }


def apply_consensus_sizing_toggle(
    raw_sizing: Optional[Dict[str, Any]],
    consensus_sizing_enabled: bool = True,
    fallback_dir: str = "UP",
    fallback_consensus_meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Re-apply `consensus_sizing_enabled` toggle cleanly onto an existing `consensus_sizing` dict."""
    enabled = bool(consensus_sizing_enabled)
    if isinstance(raw_sizing, dict) and raw_sizing.get("tier") in ("FULL", "STRONG", "CAUTIOUS", "CONTRARIAN"):
        raw_tier = str(raw_sizing.get("tier") or "FULL").upper()
        ag_val = raw_sizing.get("agree_count")
        tot_val = raw_sizing.get("total_members")
        if ag_val is None:
            vr_str = str(raw_sizing.get("vote_ratio") or raw_sizing.get("vote_ratio_label") or "").strip()
            if "/" in vr_str:
                try:
                    p_a, p_b = vr_str.split("/", 1)
                    ag_val = int(p_a.strip())
                    if tot_val is None:
                        tot_val = int(p_b.strip())
                except ValueError:
                    ag_val = None
        if ag_val is None:
            if raw_tier == "CAUTIOUS":
                ag_val, tot_val = 2, (tot_val or 3)
            elif raw_tier == "STRONG":
                ag_val, tot_val = 4, (tot_val or 5)
            elif raw_tier == "CONTRARIAN":
                ag_val, tot_val = 1, (tot_val or 3)
            else:
                ag_val, tot_val = 3, (tot_val or 3)
        is_ens_flag = bool(
            raw_sizing.get("is_ensemble", True if int(tot_val or 3) == 5 or raw_tier in ("CAUTIOUS", "STRONG") else False)
        )
        return build_consensus_sizing_payload(
            is_ensemble=is_ens_flag,
            predicted_dir=str(raw_sizing.get("predicted_dir") or fallback_dir),
            agree_count=int(ag_val),
            total_members=int(tot_val or 3),
            ref_consensus_dir=raw_sizing.get("ref_consensus_dir"),
            ref_agree_count=raw_sizing.get("ref_agree_count"),
            ref_total_members=int(raw_sizing.get("ref_total_members") or 3),
            consensus_sizing_enabled=enabled,
        )
    if isinstance(fallback_consensus_meta, dict):
        is_ens = bool(fallback_consensus_meta.get("ensemble_id"))
        tot_m = int(fallback_consensus_meta.get("total_evaluated") or 3)
        ag_m = int(fallback_consensus_meta.get("agree_count") if fallback_consensus_meta.get("agree_count") is not None else tot_m)
        if not is_ens and tot_m < 3:
            # When single Base 1 is in 1/1 or 2/2 mode without contrarian split, map unanimous -> 3/3 FULL, 1/2 split -> 2/3 CAUTIOUS
            mapped_ag = 3 if ag_m >= tot_m else 2
            return build_consensus_sizing_payload(
                is_ensemble=False,
                predicted_dir=fallback_dir,
                agree_count=mapped_ag,
                total_members=3,
                consensus_sizing_enabled=enabled,
            )
        return build_consensus_sizing_payload(
            is_ensemble=is_ens,
            predicted_dir=fallback_dir,
            agree_count=ag_m,
            total_members=tot_m,
            consensus_sizing_enabled=enabled,
        )
    return build_consensus_sizing_payload(
        is_ensemble=False,
        predicted_dir=fallback_dir,
        agree_count=3,
        total_members=3,
        consensus_sizing_enabled=enabled,
    )


def compute_recommended_contracts(
    fair_prob: float,
    price_cents: Optional[float],
    bankroll_usd: float,
    max_order_usd: float = DEFAULT_MAX_ORDER_USD,
    remaining_daily_exposure_usd: float = DEFAULT_MAX_DAILY_EXPOSURE_USD,
    is_maker: bool = False,
    consensus_multiplier: float = 1.0,
) -> Dict[str, Any]:
    """
    Compute recommended contracts from Quarter-Kelly bankroll sizing while strictly respecting
    `max_order_usd`, `remaining_daily_exposure_usd`, available `bankroll_usd`, and optional
    `consensus_multiplier` (`1.00`, `0.80`, `0.50`, `0.25`):
      - `net_edge_cents`, `gross_edge_cents`, and `effective_cost` remain 100% invariant to `consensus_multiplier`.
      - Exposes both `raw_quarter_kelly_pct` & `adjusted_quarter_kelly_pct` (`raw * eff_mult`)
        and `raw_recommended_contracts` & `recommended_contracts` (under `max_order_usd * eff_mult`).
    """
    eff_mult = round(max(0.0, min(1.0, float(consensus_multiplier))), 4)
    unit_metrics = compute_fee_adjusted_edge_and_kelly(
        fair_prob=fair_prob,
        price_cents=price_cents,
        contracts=1,
        is_maker=is_maker,
    )
    zero_sizing_extra = {
        "consensus_multiplier": round(eff_mult, 2),
        "effective_max_order_usd": round(float(max_order_usd) * eff_mult, 2),
        "raw_quarter_kelly": 0.0,
        "raw_quarter_kelly_pct": 0.0,
        "adjusted_quarter_kelly": 0.0,
        "adjusted_quarter_kelly_pct": 0.0,
        "raw_recommended_contracts": 0,
        "raw_recommended_cost_usd": 0.0,
        "recommended_contracts": 0,
        "recommended_cost_usd": 0.0,
    }
    if price_cents is None or price_cents < 1.0 or price_cents > 99.0:
        return {**unit_metrics, **zero_sizing_extra}

    price_dollars = round(float(price_cents) / 100.0, 4)
    fee_rate = 0.0175 if is_maker else 0.07
    asym_eff_cost = price_dollars + fee_rate * price_dollars * (1.0 - price_dollars)
    fp = max(0.0, min(1.0, float(fair_prob)))
    if fp <= asym_eff_cost or asym_eff_cost >= 1.0 or bankroll_usd <= 0:
        return {**unit_metrics, **zero_sizing_extra}

    asym_qk = 0.25 * ((fp - asym_eff_cost) / (1.0 - asym_eff_cost))

    def _solve_contracts_for_mult(m_val: float) -> Tuple[int, float, Optional[Dict[str, Any]]]:
        if m_val <= 0.0:
            return 0, 0.0, None
        eff_max_ord = float(max_order_usd) * m_val
        usable_cap = max(
            0.0,
            min(
                float(bankroll_usd) * (asym_qk * m_val),
                eff_max_ord,
                float(remaining_daily_exposure_usd),
                float(bankroll_usd),
            ),
        )
        cand_c = int(math.floor(usable_cap / price_dollars)) if price_dollars > 0 else 0
        hard_limit = max(0.0, min(eff_max_ord, float(remaining_daily_exposure_usd), float(bankroll_usd)))
        while cand_c > 0:
            fee_c = (
                compute_kalshi_maker_fee_dollars(cand_c, price_dollars)
                if is_maker
                else compute_kalshi_taker_fee_dollars(cand_c, price_dollars)
            )
            total_outlay = round(cand_c * price_dollars + fee_c, 2)
            eff_c = price_dollars + (fee_c / cand_c)
            if total_outlay <= hard_limit + 1e-9 and fp > eff_c:
                s_met = compute_fee_adjusted_edge_and_kelly(
                    fair_prob=fp,
                    price_cents=price_cents,
                    contracts=cand_c,
                    is_maker=is_maker,
                )
                return cand_c, total_outlay, s_met
            cand_c -= 1
        return 0, 0.0, None

    raw_c, raw_cost, raw_sized_met = _solve_contracts_for_mult(1.0)
    if raw_c <= 0 or raw_sized_met is None:
        if unit_metrics["is_positive_net_edge"]:
            raw_qk = float(unit_metrics["quarter_kelly"])
            raw_qk_pct = float(unit_metrics["quarter_kelly_pct"])
            adj_qk = round(raw_qk * eff_mult, 6)
            adj_qk_pct = round(raw_qk_pct * eff_mult, 2)
            return {
                **unit_metrics,
                "consensus_multiplier": round(eff_mult, 2),
                "effective_max_order_usd": round(float(max_order_usd) * eff_mult, 2),
                "raw_quarter_kelly": raw_qk,
                "raw_quarter_kelly_pct": raw_qk_pct,
                "adjusted_quarter_kelly": adj_qk,
                "adjusted_quarter_kelly_pct": adj_qk_pct,
                "quarter_kelly": adj_qk,
                "quarter_kelly_pct": adj_qk_pct,
                "raw_recommended_contracts": 0,
                "raw_recommended_cost_usd": 0.0,
                "recommended_contracts": 0,
                "recommended_cost_usd": 0.0,
            }
        return {**unit_metrics, **zero_sizing_extra}

    if abs(eff_mult - 1.0) < 1e-9:
        adj_c, adj_cost = raw_c, raw_cost
    else:
        adj_c, adj_cost, _ = _solve_contracts_for_mult(eff_mult)
        adj_c = min(raw_c, adj_c)

    raw_qk = float(raw_sized_met["quarter_kelly"])
    raw_qk_pct = float(raw_sized_met["quarter_kelly_pct"])
    adj_qk = round(raw_qk * eff_mult, 6)
    adj_qk_pct = round(raw_qk_pct * eff_mult, 2)

    adj_fee = (
        (
            compute_kalshi_maker_fee_dollars(adj_c, price_dollars)
            if is_maker
            else compute_kalshi_taker_fee_dollars(adj_c, price_dollars)
        )
        if adj_c > 0
        else 0.0
    )

    # Preserve invariant `raw_sized_met` edge fields (`net_edge_cents`, `gross_edge_cents`, `effective_cost`, `fee_per_contract_cents`)
    # so changing `consensus_multiplier` or `consensus_sizing_enabled` NEVER alters `net_edge_cents`!
    return {
        **raw_sized_met,
        "active_fee_dollars": round(adj_fee, 2) if adj_c > 0 else raw_sized_met["active_fee_dollars"],
        "unit_fee_dollars": unit_metrics["fee_dollars"],
        "unit_net_edge_cents": unit_metrics["net_edge_cents"],
        "consensus_multiplier": round(eff_mult, 2),
        "effective_max_order_usd": round(float(max_order_usd) * eff_mult, 2),
        "raw_quarter_kelly": raw_qk,
        "raw_quarter_kelly_pct": raw_qk_pct,
        "adjusted_quarter_kelly": adj_qk,
        "adjusted_quarter_kelly_pct": adj_qk_pct,
        "quarter_kelly": adj_qk,
        "quarter_kelly_pct": adj_qk_pct,
        "raw_recommended_contracts": raw_c,
        "raw_recommended_cost_usd": raw_cost,
        "recommended_contracts": adj_c,
        "recommended_cost_usd": adj_cost,
    }


def compute_fixed_budget_contracts(
    price_cents: Optional[float],
    budget_usd: float,
    hard_cap_usd: float,
    is_maker: bool = False,
) -> Tuple[int, float, float]:
    """
    Deterministic 2-tier fixed-budget integer contract sizing:
    Returns `(contracts, fee_dollars, total_cost_usd)` maximizing integer `C >= 1`
    such that `C * price_dollars + fee(C, price_dollars) <= min(budget_usd, hard_cap_usd)`.
    """
    if price_cents is None:
        return 0, 0.0, 0.0
    p_int = int(round(float(price_cents)))
    if p_int < 1 or p_int > 99:
        return 0, 0.0, 0.0
    p_dollars = round(p_int / 100.0, 4)
    eff_cap = max(0.0, min(float(budget_usd), float(hard_cap_usd)))
    if eff_cap < p_dollars or p_dollars <= 0:
        return 0, 0.0, 0.0

    cand_c = int(math.floor(eff_cap / p_dollars))
    while cand_c > 0:
        fee_c = (
            compute_kalshi_maker_fee_dollars(cand_c, p_dollars)
            if is_maker
            else compute_kalshi_taker_fee_dollars(cand_c, p_dollars)
        )
        total_outlay = round(cand_c * p_dollars + fee_c, 2)
        if total_outlay <= eff_cap + 1e-9:
            return cand_c, round(fee_c, 2), total_outlay
        cand_c -= 1
    return 0, 0.0, 0.0


def normalize_nominal_strike(raw_strike: Optional[float]) -> float:
    """
    Normalize Kalshi `.99` threshold encoding (e.g. `46999.99` representing `$47,000 or above`)
    to its clean nominal integer level (`47000.0`) for exact `<= P0` / `>= P0` ATM comparisons.
    """
    if raw_strike is None:
        return 0.0
    val = float(raw_strike)
    if math.isnan(val) or math.isinf(val):
        return 0.0
    nearest_int = round(val)
    if abs(val - nearest_int) <= 0.02:
        return float(nearest_int)
    return round(val, 2)


def extract_event_ticker_from_market_ticker(market_or_event_ticker: str) -> str:
    """
    Extract canonical Kalshi `event_ticker` (e.g. `KXBTCD-26DEC1917`) from either
    a market ticker (`KXBTCD-26DEC1917-T46999.99`) or an event ticker (`KXBTCD-26DEC1917`).
    """
    tkr = (market_or_event_ticker or "").strip().upper()
    if not tkr:
        return ""
    m = re.match(r"^([A-Z0-9]+-\d{2}[A-Z]{3}\d{2}(?:\d{2})?)(?:-[A-Z0-9.]+)?$", tkr)
    if m:
        return m.group(1)
    parts = tkr.split("-")
    if len(parts) >= 3:
        return "-".join(parts[:-1])
    return tkr


def build_v2_event_order_payload(
    ticker: str,
    action: str,  # 'buy' | 'sell'
    outcome: str,  # 'YES' | 'NO'
    count: int,
    price_cents: int,
    time_in_force: str = "good_till_canceled",
    client_order_id: Optional[str] = None,
    post_only: bool = False,
) -> Dict[str, Any]:
    """
    Convert human-centric (Buy/Sell YES/NO at `price_cents` 1..99) into Kalshi Trade API v2
    `/trade-api/v2/portfolio/events/orders` YES-basis request schema:
      - Buy YES @ `yes_price_cents`:  side="bid", price=f"{yes_price_cents / 100.0:.4f}"
      - Buy NO  @ `no_price_cents`:   side="ask", price=f"{(100 - no_price_cents) / 100.0:.4f}"
      - Sell YES @ `tp_yes_cents`:    side="ask", price=f"{tp_yes_cents / 100.0:.4f}"
      - Sell NO  @ `tp_no_cents`:     side="bid", price=f"{(100 - tp_no_cents) / 100.0:.4f}"
    """
    clean_ticker = (ticker or "").strip()
    if not clean_ticker:
        raise ValueError("تیکر مارکت کالشی الزامی است.")
    clean_action = (action or "buy").strip().lower()
    if clean_action not in ("buy", "sell"):
        raise ValueError(f"نوع عملیات سفارش نامعتبر است: {action}")
    clean_outcome = (outcome or "YES").strip().upper()
    if clean_outcome not in ("YES", "NO"):
        raise ValueError(f"سمت قرارداد باید YES یا NO باشد: {outcome}")

    c_int = int(count)
    if c_int < 1:
        raise ValueError("تعداد قرارداد باید حداقل ۱ عدد صحیح باشد.")

    p_int = int(round(float(price_cents)))
    if p_int < 1 or p_int > 99:
        raise ValueError("قیمت سفارش کالشی باید بین ۱ تا ۹۹ سنت باشد.")

    tif = (time_in_force or "good_till_canceled").strip().lower()
    if tif not in ("good_till_canceled", "immediate_or_cancel", "fill_or_kill"):
        raise ValueError(f"time_in_force نامعتبر است: {time_in_force}")

    if clean_action == "buy" and clean_outcome == "YES":
        v2_side = "bid"
        yes_basis_cents = p_int
    elif clean_action == "buy" and clean_outcome == "NO":
        v2_side = "ask"
        yes_basis_cents = 100 - p_int
    elif clean_action == "sell" and clean_outcome == "YES":
        v2_side = "ask"
        yes_basis_cents = p_int
    else:  # sell NO
        v2_side = "bid"
        yes_basis_cents = 100 - p_int

    if yes_basis_cents < 1 or yes_basis_cents > 99:
        raise ValueError("قیمت تبدیل‌شده پایه YES خارج از محدوده ۰.۰۱ تا ۰.۹۹ دلار است.")

    cid = normalize_and_assert_btc_client_order_id(client_order_id, uuid.uuid4().hex[:16])
    payload: Dict[str, Any] = {
        "ticker": clean_ticker,
        "client_order_id": cid,
        "side": v2_side,
        "count": str(int(c_int)),
        "price": f"{yes_basis_cents / 100.0:.4f}",
        "time_in_force": tif,
        "self_trade_prevention_type": "taker_at_cross",
    }
    if post_only and tif == "good_till_canceled":
        payload["post_only"] = True
    return payload


# ---- Price, Strike & Settlement Date Helpers ----
def parse_kalshi_price_to_cents(
    market: Dict[str, Any],
    dollars_key: str,
    cents_key: str,
) -> Optional[float]:
    """Safely parse either V2 fixed-point dollar strings ('0.4200') or legacy cent integers (42) into 0..100¢."""
    raw_d = market.get(dollars_key)
    if raw_d is not None and str(raw_d).strip() != "":
        try:
            val = float(raw_d) * 100.0
            if not math.isnan(val) and not math.isinf(val):
                return round(val, 2)
        except (TypeError, ValueError):
            pass
    raw_c = market.get(cents_key)
    if raw_c is not None and str(raw_c).strip() != "":
        try:
            val = float(raw_c)
            if not math.isnan(val) and not math.isinf(val):
                return round(val, 2)
        except (TypeError, ValueError):
            pass
    return None


def parse_fp_number(obj: Dict[str, Any], fp_key: str, legacy_key: str) -> float:
    for k in (fp_key, legacy_key):
        v = obj.get(k)
        if v is not None and str(v).strip() != "":
            try:
                f = float(v)
                if not math.isnan(f) and not math.isinf(f):
                    return round(f, 2)
            except (TypeError, ValueError):
                continue
    return 0.0


def extract_event_hour_suffix(ticker_or_event_ticker: str) -> Optional[str]:
    """
    Extract 2-digit ET hour suffix `HH` from Kalshi event/market ticker like `KXBTCD-26DEC1917`
    or `KXBTCD-26DEC1900-T46749.99` -> `'17'` / `'00'`. Returns `None` if no 2-digit hour suffix exists.
    """
    tkr = (ticker_or_event_ticker or "").strip().upper()
    m = re.search(r"-(\d{2})([A-Z]{3})(\d{2})(\d{2})(?:-|$)", tkr)
    if m and m.group(2) in MONTH_ABBR_MAP:
        return m.group(4)
    return None


def build_1700_et_event_ticker(series_ticker: str, iso_date: str) -> Optional[str]:
    """Build deterministic `17:00 ET` Kalshi event ticker `{SERIES}-{YY}{MMM}{DD}17` for `YYYY-MM-DD`."""
    s_clean = (series_ticker or "").strip().upper()
    if not s_clean or not iso_date:
        return None
    try:
        d_obj = datetime.date.fromisoformat(iso_date.strip())
    except ValueError:
        return None
    num_to_mon = {v: k for k, v in MONTH_ABBR_MAP.items()}
    mon_abbr = num_to_mon.get(d_obj.month)
    if not mon_abbr:
        return None
    return f"{s_clean}-{d_obj.year % 100:02d}{mon_abbr}{d_obj.day:02d}17"


def extract_ny_settlement_date_and_time(
    event_or_market: Dict[str, Any],
    event_ticker: str = "",
) -> Tuple[Optional[str], Optional[str]]:
    """
    Extract New York (America/New_York) settlement date ('YYYY-MM-DD') and time ('HH:MM ET')
    from `strike_date` / `expected_expiration_time` / `close_time` or ticker pattern like `KXBTCD-26DEC1917`.
    """
    iso_candidates = [
        event_or_market.get("strike_date"),
        (event_or_market.get("custom_strike") or {}).get("strike_date")
        if isinstance(event_or_market.get("custom_strike"), dict)
        else None,
        event_or_market.get("close_time"),
        event_or_market.get("expected_expiration_time"),
        event_or_market.get("occurrence_datetime"),
    ]
    for raw_ts in iso_candidates:
        if not raw_ts or not isinstance(raw_ts, str):
            continue
        ts_clean = raw_ts.strip()
        if not ts_clean:
            continue
        try:
            if ts_clean.endswith("Z"):
                ts_clean = ts_clean[:-1] + "+00:00"
            dt_utc = datetime.datetime.fromisoformat(ts_clean)
            if dt_utc.tzinfo is None:
                dt_utc = dt_utc.replace(tzinfo=datetime.timezone.utc)
            dt_ny = dt_utc.astimezone(NY_TZ)
            tz_abbr = dt_ny.tzname() or "ET"
            return dt_ny.strftime("%Y-%m-%d"), f"{dt_ny.strftime('%H:%M')} {tz_abbr}"
        except Exception:
            continue

    # Fallback: parse ticker token like KXBTCD-26DEC1917
    tkr = (event_ticker or event_or_market.get("event_ticker") or event_or_market.get("ticker") or "").upper()
    m = re.search(r"-(\d{2})([A-Z]{3})(\d{2})(\d{2})?(?:-|$)", tkr)
    if m:
        yy = int(m.group(1))
        mon_str = m.group(2)
        dd = int(m.group(3))
        hh = m.group(4)
        mon = MONTH_ABBR_MAP.get(mon_str)
        if mon:
            try:
                d_obj = datetime.date(2000 + yy, mon, dd)
                t_label = f"{hh}:00 ET" if hh else "17:00 ET"
                return d_obj.strftime("%Y-%m-%d"), t_label
            except ValueError:
                pass
    return None, None


def is_1700_et_settlement_event(
    event_or_market: Dict[str, Any],
    event_ticker: str = "",
) -> bool:
    """
    Strictly enforce the `17:00 ET` (`5:00 PM ET` / suffix `17`) settlement lock:
      - Any ticker with a 2-digit hour suffix `HH != '17'` (e.g. `KXBTCD-26DEC1900`, `KXBTCD-26DEC1914`) is REJECTED.
      - Any event/market with a New York settlement timestamp must resolve to hour `17` (`17:00` close / `17:05` BRTI print in `America/New_York`).
    """
    tkr = (event_ticker or event_or_market.get("event_ticker") or event_or_market.get("ticker") or "").strip().upper()
    hh = extract_event_hour_suffix(tkr)
    if hh is not None and hh != "17":
        return False
    _, ny_time = extract_ny_settlement_date_and_time(event_or_market, event_ticker=tkr)
    if ny_time:
        return ny_time.startswith("17:")
    return bool(hh == "17")


def evaluate_strike_on_twins(
    strike_type: str,
    floor_strike: Optional[float],
    cap_strike: Optional[float],
    projected_closes: List[float],
    twin_weights: Optional[Sequence[float]] = None,
) -> Tuple[int, int, float, float]:
    """
    Count empirical Excel twins winning YES and NO on a real Kalshi strike.
    When `twin_weights` is supplied (from K active reference formulas, each twin carrying `1 / (K * N_m)`),
    `fair_yes_prob` and `fair_no_prob` equal the exact `1/K` equal-weight average across the K formulas.
    """
    n_total = len(projected_closes)
    if n_total == 0:
        return 0, 0, 0.0, 0.0

    st = (strike_type or "greater").strip().lower()
    rounded = [round(float(c), 2) for c in projected_closes]

    def _is_yes_win(c: float) -> bool:
        if st == "greater" and floor_strike is not None:
            return c > float(floor_strike)
        if st == "greater_or_equal" and floor_strike is not None:
            return c >= float(floor_strike)
        if st == "less":
            threshold = float(cap_strike if cap_strike is not None else (floor_strike or 0.0))
            return c < threshold
        if st == "less_or_equal":
            threshold = float(cap_strike if cap_strike is not None else (floor_strike or 0.0))
            return c <= threshold
        if st == "between" and floor_strike is not None and cap_strike is not None:
            return float(floor_strike) <= c <= float(cap_strike)
        if floor_strike is not None:
            return c > float(floor_strike)
        return False

    win_flags = [_is_yes_win(c) for c in rounded]
    yes_wins = sum(1 for wf in win_flags if wf)
    no_wins = n_total - yes_wins

    if twin_weights is not None and len(twin_weights) == n_total:
        clean_w = [max(0.0, float(w)) for w in twin_weights]
        w_sum = sum(clean_w)
        if w_sum > 1e-12:
            fair_yes_prob = max(
                0.0,
                min(1.0, sum(w for wf, w in zip(win_flags, clean_w) if wf) / w_sum),
            )
            fair_no_prob = max(0.0, min(1.0, 1.0 - fair_yes_prob))
            return yes_wins, no_wins, fair_yes_prob, fair_no_prob

    fair_yes_prob = yes_wins / n_total
    fair_no_prob = 1.0 - fair_yes_prob
    return yes_wins, no_wins, fair_yes_prob, fair_no_prob


LIVE_LADDER_MAX_SPREAD_CENTS = 14.0
LIVE_IMPLIED_MOVE_MIN_USD = 450.0
LIVE_IMPLIED_MOVE_MAX_USD = 5500.0
LIVE_IMPLIED_MOVE_IQR_SCALE = 1.15


def compute_live_p0_board_metrics(
    *,
    markets: Sequence[Dict[str, Any]],
    anchor_price_p0: float,
    predicted_dir: str,
    spot_now: Optional[float] = None,
    fallback_atr_14d: float = 1450.0,
    locked_anchor_ticker: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Phase 2.5 Live Kalshi Ladder Metrics Engine:
      1. Anti-Outlier Liquidity Filter:
         Selects ONLY open directional threshold (`T`-strike) markets with valid quotes
         (`1 <= bid <= ask <= 99`) and logical spread (`ask - bid <= 14¢`), ignoring `B`-brackets
         and wide/illiquid outlier quotes.
      2. Nearest Anchor `T`-Strike Extraction:
         Identifies `anchor_ticker`, `anchor_strike_val`, and directional `anchor_dir_ask_cents`
         closest to `anchor_price_p0` (plus `locked_anchor_current_ask_cents` when `locked_anchor_ticker` is given).
      3. Piecewise Linear Interpolation of `p0_implied_cents` (`[1.0, 99.0]`):
         Interpolates directional midpoint probability (`yes` for `UP`, `no` for `DOWN`) right at
         `anchor_price_p0` between bracketing liquid strikes `K_low <= P0 <= K_high`, clamping cleanly
         to the boundary liquid strike when `P0` moves outside the quoted liquid range.
      4. Live Implied Move (`live_implied_move_usd`) & Tier-3 Fallback:
         Extracts quartile strikes `K_75` (`yes_mid = 75¢`) and `K_25` (`yes_mid = 25¢`) via direct
         crossing interpolation or logit slope across `[15¢..85¢]` liquid strikes:
           `live_implied_move_usd = clamp(|K_25 - K_75| * 1.15, 450.0, 5500.0)` (`KALSHI_LIVE_LADDER`).
         Falls back to `fallback_atr_14d` (`PARQUET_ATR_FALLBACK`) ONLY when `< 2` liquid strikes exist.
    """
    clean_dir = "DOWN" if str(predicted_dir or "UP").strip().upper() == "DOWN" else "UP"
    dir_side = "NO" if clean_dir == "DOWN" else "YES"

    try:
        p0 = float(anchor_price_p0)
        if math.isnan(p0) or math.isinf(p0) or p0 <= 0.0:
            p0 = 95000.0
    except (TypeError, ValueError):
        p0 = 95000.0

    try:
        raw_fb_atr = float(fallback_atr_14d if fallback_atr_14d is not None else 1450.0)
        if math.isnan(raw_fb_atr) or math.isinf(raw_fb_atr) or raw_fb_atr <= 0.0:
            raw_fb_atr = 1450.0
    except (TypeError, ValueError):
        raw_fb_atr = 1450.0
    safe_fb_atr = round(max(500.0, min(5000.0, raw_fb_atr)), 2)

    all_t_strikes: List[Dict[str, Any]] = []
    liquid_by_strike: Dict[float, Dict[str, Any]] = {}
    rejected_bracket_cnt = 0
    rejected_outlier_or_wide_cnt = 0

    for m in markets or []:
        if not isinstance(m, dict):
            continue
        if not is_directional_threshold_market(m):
            rejected_bracket_cnt += 1
            continue
        if "is_tradable" in m:
            if not m.get("is_tradable"):
                continue
        else:
            st_raw = str(m.get("status") or "open").strip().lower()
            if st_raw not in ("open", "active", ""):
                continue

        st_type = str(m.get("strike_type") or "greater").strip().lower()
        raw_k = m.get("floor_strike") if m.get("floor_strike") is not None else m.get("cap_strike")
        if raw_k is None:
            continue
        try:
            k_val = float(raw_k)
        except (TypeError, ValueError):
            continue
        if math.isnan(k_val) or math.isinf(k_val) or k_val <= 0.0:
            continue

        yb = m.get("yes_bid_cents")
        if yb is None:
            yb = parse_kalshi_price_to_cents(m, "yes_bid_dollars", "yes_bid")
        ya = m.get("yes_ask_cents")
        if ya is None:
            ya = parse_kalshi_price_to_cents(m, "yes_ask_dollars", "yes_ask")

        nb = m.get("no_bid_cents")
        if nb is None:
            nb = parse_kalshi_price_to_cents(m, "no_bid_dollars", "no_bid")
        if nb is None and ya is not None:
            nb = round(100.0 - float(ya), 2)

        na = m.get("no_ask_cents")
        if na is None:
            na = parse_kalshi_price_to_cents(m, "no_ask_dollars", "no_ask")
        if na is None and yb is not None:
            na = round(100.0 - float(yb), 2)

        tkr = str(m.get("ticker") or "").strip()
        yb_f = float(yb) if (yb is not None and not math.isnan(float(yb)) and not math.isinf(float(yb))) else None
        ya_f = float(ya) if (ya is not None and not math.isnan(float(ya)) and not math.isinf(float(ya))) else None
        nb_f = float(nb) if (nb is not None and not math.isnan(float(nb)) and not math.isinf(float(nb))) else None
        na_f = float(na) if (na is not None and not math.isnan(float(na)) and not math.isinf(float(na))) else None

        if st_type in ("less", "less_or_equal"):
            # `YES` means `< K`, so `UP` (`> K`) corresponds to `NO` and `DOWN` (`<= K`) corresponds to `YES`
            up_bid_f, up_ask_f = nb_f, na_f
            dn_bid_f, dn_ask_f = yb_f, ya_f
        else:
            up_bid_f, up_ask_f = yb_f, ya_f
            dn_bid_f, dn_ask_f = nb_f, na_f

        dir_bid_f = dn_bid_f if clean_dir == "DOWN" else up_bid_f
        dir_ask_f = dn_ask_f if clean_dir == "DOWN" else up_ask_f
        raw_sp = (
            round(dir_ask_f - dir_bid_f, 2)
            if (dir_bid_f is not None and dir_ask_f is not None)
            else 999.0
        )

        rec_any = {
            "ticker": tkr,
            "strike": k_val,
            "strike_type": st_type,
            "yes_bid_cents": yb_f,
            "yes_ask_cents": ya_f,
            "no_bid_cents": nb_f,
            "no_ask_cents": na_f,
            "dir_bid_cents": dir_bid_f,
            "dir_ask_cents": dir_ask_f,
            "spread_cents": raw_sp,
        }
        all_t_strikes.append(rec_any)

        # Strict Liquidity Filter: `1 <= bid <= ask <= 99` and `ask - bid <= 14¢`
        if (
            up_bid_f is None
            or up_ask_f is None
            or dn_bid_f is None
            or dn_ask_f is None
            or up_bid_f < 1.0 - 1e-9
            or up_ask_f > 99.0 + 1e-9
            or up_bid_f > up_ask_f + 1e-9
            or dn_bid_f < 1.0 - 1e-9
            or dn_ask_f > 99.0 + 1e-9
            or dn_bid_f > dn_ask_f + 1e-9
        ):
            rejected_outlier_or_wide_cnt += 1
            continue

        sp_up = up_ask_f - up_bid_f
        sp_dn = dn_ask_f - dn_bid_f
        sp_max = max(sp_up, sp_dn)
        if sp_max > LIVE_LADDER_MAX_SPREAD_CENTS + 1e-9:
            rejected_outlier_or_wide_cnt += 1
            continue

        above_mid = 0.5 * (up_bid_f + up_ask_f)
        below_mid = 0.5 * (dn_bid_f + dn_ask_f)
        dir_mid = below_mid if clean_dir == "DOWN" else above_mid

        liq_item = {
            **rec_any,
            "above_mid_cents": round(above_mid, 4),
            "below_mid_cents": round(below_mid, 4),
            "dir_mid_cents": round(dir_mid, 4),
            "spread_cents": round(sp_max, 2),
        }
        prev_k = liquid_by_strike.get(k_val)
        if prev_k is None or liq_item["spread_cents"] < prev_k["spread_cents"]:
            liquid_by_strike[k_val] = liq_item

    liquid = [liquid_by_strike[k] for k in sorted(liquid_by_strike.keys())]

    # Nearest `T`-strike to `anchor_price_p0` (prefer liquid strikes, fall back to all tradable `T`-strikes)
    anchor_pool = liquid if liquid else all_t_strikes
    nearest_anchor: Optional[Dict[str, Any]] = None
    if anchor_pool:
        nearest_anchor = min(
            anchor_pool,
            key=lambda s: (abs(float(s["strike"]) - p0), float(s.get("spread_cents") or 999.0)),
        )

    locked_clean = str(locked_anchor_ticker or "").strip().upper()
    locked_match: Optional[Dict[str, Any]] = None
    if locked_clean:
        locked_match = next(
            (s for s in all_t_strikes if str(s.get("ticker") or "").upper() == locked_clean),
            None,
        )

    # Piecewise linear interpolation of `p0_implied_cents` at `anchor_price_p0`
    p0_implied_cents: Optional[float] = None
    p0_interp_mode = "NO_LIQUID_STRIKES"
    bracket_low_strike: Optional[float] = None
    bracket_high_strike: Optional[float] = None

    if len(liquid) >= 2:
        if p0 <= liquid[0]["strike"]:
            raw_p0 = float(liquid[0]["dir_mid_cents"])
            p0_interp_mode = "CLAMP_LOW_BOUNDARY"
            bracket_low_strike = round(float(liquid[0]["strike"]), 2)
            bracket_high_strike = round(float(liquid[0]["strike"]), 2)
        elif p0 >= liquid[-1]["strike"]:
            raw_p0 = float(liquid[-1]["dir_mid_cents"])
            p0_interp_mode = "CLAMP_HIGH_BOUNDARY"
            bracket_low_strike = round(float(liquid[-1]["strike"]), 2)
            bracket_high_strike = round(float(liquid[-1]["strike"]), 2)
        else:
            raw_p0 = float(liquid[0]["dir_mid_cents"])
            for idx in range(len(liquid) - 1):
                s_lo = liquid[idx]
                s_hi = liquid[idx + 1]
                k_lo = float(s_lo["strike"])
                k_hi = float(s_hi["strike"])
                if k_lo - 1e-9 <= p0 <= k_hi + 1e-9:
                    dk = k_hi - k_lo
                    w = 0.5 if dk <= 1e-9 else (p0 - k_lo) / dk
                    w = max(0.0, min(1.0, w))
                    raw_p0 = float(s_lo["dir_mid_cents"]) + w * (
                        float(s_hi["dir_mid_cents"]) - float(s_lo["dir_mid_cents"])
                    )
                    bracket_low_strike = round(k_lo, 2)
                    bracket_high_strike = round(k_hi, 2)
                    p0_interp_mode = "LINEAR_BRACKET"
                    break
        p0_implied_cents = round(max(1.0, min(99.0, raw_p0)), 2)
    else:
        # `< 2` liquid strikes -> Tier-3 `PARQUET_ATR_FALLBACK` (do not use a single far-OTM strike as P0!)
        p0_implied_cents = None
        p0_interp_mode = "FALLBACK_INSUFFICIENT_LIQUID_STRIKES"

    # Live Implied Move (`live_implied_move_usd`) from `K_75` (`yes_mid=75¢`) & `K_25` (`yes_mid=25¢`)
    k_75_val: Optional[float] = None
    k_25_val: Optional[float] = None
    iqr_usd: Optional[float] = None

    if len(liquid) >= 2:
        volatility_source = "KALSHI_LIVE_LADDER"

        def _interp_crossing(target_above_cents: float) -> Optional[float]:
            for idx in range(len(liquid) - 1):
                ka = float(liquid[idx]["strike"])
                kb = float(liquid[idx + 1]["strike"])
                ya_m = float(liquid[idx]["above_mid_cents"])
                yb_m = float(liquid[idx + 1]["above_mid_cents"])
                if abs(ya_m - target_above_cents) <= 1e-9:
                    return ka
                if abs(yb_m - target_above_cents) <= 1e-9:
                    return kb
                if (ya_m - target_above_cents) * (yb_m - target_above_cents) < 0.0 and abs(yb_m - ya_m) > 1e-6:
                    frac = (target_above_cents - ya_m) / (yb_m - ya_m)
                    return ka + frac * (kb - ka)
            return None

        k_75_val = _interp_crossing(75.0)
        k_25_val = _interp_crossing(25.0)

        if k_75_val is None or k_25_val is None:
            core_pts = [
                s for s in liquid if 15.0 - 1e-9 <= float(s["above_mid_cents"]) <= 85.0 + 1e-9
            ]
            fit_pts = core_pts if len(core_pts) >= 2 else liquid
            ks = [float(s["strike"]) for s in fit_pts]
            ls = [
                math.log(
                    max(0.01, min(0.99, float(s["above_mid_cents"]) / 100.0))
                    / (1.0 - max(0.01, min(0.99, float(s["above_mid_cents"]) / 100.0)))
                )
                for s in fit_pts
            ]
            n_pts = float(len(ks))
            mean_k = sum(ks) / n_pts
            mean_l = sum(ls) / n_pts
            var_k = sum((kv - mean_k) ** 2 for kv in ks)
            cov_kl = sum((kv - mean_k) * (lv - mean_l) for kv, lv in zip(ks, ls))
            beta = (cov_kl / var_k) if var_k > 1e-6 else 0.0
            alpha = mean_l - beta * mean_k
            ln3 = math.log(3.0)
            if abs(beta) > 1e-7:
                if k_75_val is None:
                    k_75_val = (ln3 - alpha) / beta
                if k_25_val is None:
                    k_25_val = (-ln3 - alpha) / beta
            else:
                half_fb = safe_fb_atr / (2.0 * LIVE_IMPLIED_MOVE_IQR_SCALE)
                if k_75_val is None:
                    k_75_val = p0 - half_fb
                if k_25_val is None:
                    k_25_val = p0 + half_fb

        raw_iqr = abs(float(k_25_val) - float(k_75_val))
        iqr_usd = round(raw_iqr, 2)
        live_implied_move_usd = round(
            max(
                LIVE_IMPLIED_MOVE_MIN_USD,
                min(LIVE_IMPLIED_MOVE_MAX_USD, raw_iqr * LIVE_IMPLIED_MOVE_IQR_SCALE),
            ),
            2,
        )
        k_75_val = round(float(k_75_val), 2)
        k_25_val = round(float(k_25_val), 2)
    else:
        volatility_source = "PARQUET_ATR_FALLBACK"
        live_implied_move_usd = safe_fb_atr

    try:
        eff_spot = (
            float(spot_now)
            if (spot_now is not None and not math.isnan(float(spot_now)) and not math.isinf(float(spot_now)) and float(spot_now) > 0.0)
            else p0
        )
    except (TypeError, ValueError):
        eff_spot = p0

    d_sign = -1.0 if clean_dir == "DOWN" else 1.0
    effective_move_ratio = round(
        d_sign * (eff_spot - p0) / max(live_implied_move_usd, 1.0),
        4,
    )

    active_anchor_obj = locked_match if locked_match is not None else nearest_anchor
    return {
        "anchor_price_p0": round(p0, 2),
        "predicted_dir": clean_dir,
        "recommended_side": dir_side,
        "spot_now": round(eff_spot, 2),
        "p0_implied_cents": (
            p0_implied_cents if volatility_source == "KALSHI_LIVE_LADDER" else p0_implied_cents
        ),
        "p0_interp_mode": p0_interp_mode,
        "bracket_low_strike": bracket_low_strike,
        "bracket_high_strike": bracket_high_strike,
        "volatility_source": volatility_source,
        "live_implied_move_usd": live_implied_move_usd,
        "k_75_strike": k_75_val,
        "k_25_strike": k_25_val,
        "iqr_25_75_usd": iqr_usd,
        "fallback_atr_14d": safe_fb_atr,
        "effective_move_ratio": effective_move_ratio,
        "liquid_strikes_count": len(liquid),
        "rejected_bracket_count": rejected_bracket_cnt,
        "rejected_outlier_or_wide_count": rejected_outlier_or_wide_cnt,
        "nearest_anchor_ticker": str(nearest_anchor["ticker"]) if (nearest_anchor and nearest_anchor.get("ticker")) else None,
        "nearest_anchor_strike_val": round(float(nearest_anchor["strike"]), 2) if nearest_anchor else None,
        "nearest_anchor_dir_ask_cents": (
            round(float(nearest_anchor["dir_ask_cents"]), 2)
            if (nearest_anchor and nearest_anchor.get("dir_ask_cents") is not None)
            else None
        ),
        "nearest_anchor_yes_ask_cents": (
            round(float(nearest_anchor["yes_ask_cents"]), 2)
            if (nearest_anchor and nearest_anchor.get("yes_ask_cents") is not None)
            else None
        ),
        "nearest_anchor_no_ask_cents": (
            round(float(nearest_anchor["no_ask_cents"]), 2)
            if (nearest_anchor and nearest_anchor.get("no_ask_cents") is not None)
            else None
        ),
        "anchor_ticker": (
            str(active_anchor_obj["ticker"])
            if (active_anchor_obj and active_anchor_obj.get("ticker"))
            else (locked_clean or None)
        ),
        "anchor_strike_val": (
            round(float(active_anchor_obj["strike"]), 2)
            if active_anchor_obj
            else None
        ),
        "anchor_current_ask_cents": (
            round(float(active_anchor_obj["dir_ask_cents"]), 2)
            if (active_anchor_obj and active_anchor_obj.get("dir_ask_cents") is not None)
            else None
        ),
    }


class KalshiTradingManager:
    """
    Thread-safe Kalshi Trade API v2 Client, Public Market Board Cache, Empirical Twin Strike Matcher,
    Dry-Run Paper Blotter, and Live V2 Execution Manager.
    """

    def __init__(self, data_dir: Path, cache_ttl_sec: float = 8.0) -> None:
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.auth_file = self.data_dir / "kalshi_auth.json"
        self.paper_file = self.data_dir / "kalshi_paper_trades.json"
        self.cache_ttl_sec = cache_ttl_sec
        self._lock = threading.RLock()
        self._public_cache: Dict[str, Tuple[float, Any]] = {}
        self._live_active_orders: Dict[str, Dict[str, Any]] = {}
        self._last_live_positions: List[Dict[str, Any]] = []
        self._last_live_resting_orders: List[Dict[str, Any]] = []
        self._http = httpx.Client(timeout=12.0, follow_redirects=True)
        self._ensure_risk_caps_migrated_once()

    def _ensure_risk_caps_migrated_once(self) -> None:
        """
        One-time non-destructive migration on existing `/app/data/kalshi_auth.json`:
        Raises `max_order_usd` to `>= 100.0` and `max_daily_exposure_usd` to `>= 301.0` for `$100` weekly BTC orders
        without touching `api_key_id`, `private_key_pem`, `env`, `paper_bankroll_usd`, or `0600` file permissions.
        """
        with self._lock:
            if not self.auth_file.exists():
                return
            saved = self._load_saved_config_raw()
            if not saved or saved.get("btc_weekly_100_risk_migrated"):
                return
            cur_max_ord = float(saved.get("max_order_usd") or 0.0)
            cur_max_exp = float(saved.get("max_daily_exposure_usd") or 0.0)
            migrated = dict(saved)
            migrated["max_order_usd"] = round(max(cur_max_ord, DEFAULT_MAX_ORDER_USD), 2)
            migrated["max_daily_exposure_usd"] = round(max(cur_max_exp, DEFAULT_MAX_DAILY_EXPOSURE_USD), 2)
            migrated["btc_weekly_100_risk_migrated"] = True
            self._write_saved_config_raw(migrated)

    # ---- Credential & Risk Configuration Persistence (0600 Permissions, Strict Redaction) ----
    def _load_saved_config_raw(self) -> Dict[str, Any]:
        with self._lock:
            if not self.auth_file.exists():
                return {}
            try:
                with open(self.auth_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

    def _write_saved_config_raw(self, data: Dict[str, Any]) -> None:
        with self._lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.auth_file.with_suffix(".json.tmp")
            fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.auth_file)
            os.chmod(self.auth_file, 0o600)

    def _resolve_credentials_and_settings(self) -> Dict[str, Any]:
        """
        Resolve active credentials & risk settings.
        Priority for API key: `/app/data/kalshi_auth.json` if configured -> else `KALSHI_*` env vars.
        NEVER expose `private_key_pem` outside internal signing methods.
        """
        saved = self._load_saved_config_raw()
        saved_key_id = str(saved.get("api_key_id") or "").strip()
        saved_pem = str(saved.get("private_key_pem") or "").strip()

        env_key_id = os.environ.get("KALSHI_API_KEY_ID", "").strip()
        env_pem = os.environ.get("KALSHI_PRIVATE_KEY", "").strip()
        env_mode = os.environ.get("KALSHI_ENV", "prod").strip().lower()

        if saved_key_id and saved_pem:
            api_key_id = saved_key_id
            raw_pem = saved_pem
            cred_source = "volume_file"
            active_env = str(saved.get("env") or env_mode or "prod").strip().lower()
        elif env_key_id and env_pem:
            api_key_id = env_key_id
            raw_pem = env_pem
            cred_source = "env"
            active_env = str(saved.get("env") or env_mode or "prod").strip().lower()
        else:
            api_key_id = ""
            raw_pem = ""
            cred_source = "none"
            active_env = str(saved.get("env") or env_mode or "prod").strip().lower()

        if active_env not in ("prod", "demo"):
            active_env = "prod"

        key_obj = None
        key_type = "none"
        key_error: Optional[str] = None
        if api_key_id and raw_pem:
            try:
                key_obj, key_type = load_and_detect_private_key(raw_pem)
            except ValueError as exc:
                key_error = str(exc)
                key_obj = None
                key_type = "invalid"

        paper_bankroll = float(saved.get("paper_bankroll_usd") or DEFAULT_PAPER_BANKROLL_USD)
        max_order_usd = float(saved.get("max_order_usd") or DEFAULT_MAX_ORDER_USD)
        max_daily_exposure_usd = float(
            saved.get("max_daily_exposure_usd") or DEFAULT_MAX_DAILY_EXPOSURE_USD
        )

        return {
            "env": active_env,
            "api_key_id": api_key_id,
            "key_obj": key_obj,
            "key_type": key_type,
            "key_error": key_error,
            "cred_source": cred_source,
            "has_credentials": bool(api_key_id and key_obj is not None),
            "paper_bankroll_usd": round(max(10.0, paper_bankroll), 2),
            "max_order_usd": round(max(1.0, max_order_usd), 2),
            "max_daily_exposure_usd": round(max(1.0, max_daily_exposure_usd), 2),
        }

    def get_base_urls(self, env: Optional[str] = None) -> List[str]:
        """Return ordered primary + fallback Kalshi Trade API v2 base URLs."""
        override = os.environ.get("KALSHI_BASE_URL", "").strip().rstrip("/")
        if override:
            return [override]
        eff_env = (env or self._resolve_credentials_and_settings()["env"]).lower()
        if eff_env == "demo":
            return [DEMO_PRIMARY_BASE_URL, DEMO_FALLBACK_BASE_URL]
        return [PROD_PRIMARY_BASE_URL, PROD_FALLBACK_BASE_URL]

    def get_public_status(self) -> Dict[str, Any]:
        """Safe status payload for `GET /api/kalshi/status` (zero private-key exposure)."""
        cfg = self._resolve_credentials_and_settings()
        base_urls = self.get_base_urls(cfg["env"])
        paper_summary = self._compute_paper_summary(cfg["paper_bankroll_usd"])
        return {
            "connected": cfg["has_credentials"],
            "public_board_enabled": True,
            "env": cfg["env"],
            "base_url": base_urls[0],
            "fallback_base_url": base_urls[1] if len(base_urls) > 1 else None,
            "key_type": cfg["key_type"],
            "masked_key_id": mask_api_key_id(cfg["api_key_id"]) if cfg["api_key_id"] else None,
            "credential_source": cfg["cred_source"],
            "key_error": cfg["key_error"],
            "dry_run": True,  # Default execution mode lock is always Dry-Run First
            "paper_bankroll_usd": cfg["paper_bankroll_usd"],
            "paper_available_usd": paper_summary["available_cash_usd"],
            "max_order_usd": cfg["max_order_usd"],
            "max_daily_exposure_usd": cfg["max_daily_exposure_usd"],
        }

    def save_config_and_test(
        self,
        api_key_id: Optional[str] = None,
        private_key_pem: Optional[str] = None,
        env: Optional[str] = None,
        paper_bankroll_usd: Optional[float] = None,
        max_order_usd: Optional[float] = None,
        max_daily_exposure_usd: Optional[float] = None,
        test_connection: bool = True,
    ) -> Dict[str, Any]:
        """
        Save/update Kalshi auth & risk config in `<data_dir>/kalshi_auth.json` (`0600`)
        and optionally run an immediate signed test against `GET /portfolio/balance`.
        """
        existing = self._load_saved_config_raw()

        next_env = (env or existing.get("env") or "prod").strip().lower()
        if next_env not in ("prod", "demo"):
            raise ValueError("محیط کالشی باید 'prod' یا 'demo' باشد.")

        next_key_id = (
            api_key_id.strip()
            if api_key_id is not None and api_key_id.strip() != ""
            else str(existing.get("api_key_id") or "").strip()
        )
        next_pem = (
            normalize_pem_key(private_key_pem)
            if private_key_pem is not None and private_key_pem.strip() != ""
            else str(existing.get("private_key_pem") or "")
        )

        # Validate key before persisting if provided
        detected_type = "none"
        if next_pem or next_key_id:
            if not next_key_id:
                raise ValueError("شناسه کلید (API Key ID) کالشی وارد نشده است.")
            if not next_pem:
                raise ValueError("متن کلید خصوصی (Private Key PEM) وارد نشده است.")
            _, detected_type = load_and_detect_private_key(next_pem)

        updated = {
            "env": next_env,
            "api_key_id": next_key_id,
            "private_key_pem": next_pem,
            "paper_bankroll_usd": round(
                max(
                    10.0,
                    float(
                        paper_bankroll_usd
                        if paper_bankroll_usd is not None
                        else existing.get("paper_bankroll_usd", DEFAULT_PAPER_BANKROLL_USD)
                    ),
                ),
                2,
            ),
            "max_order_usd": round(
                max(
                    1.0,
                    float(
                        max_order_usd
                        if max_order_usd is not None
                        else existing.get("max_order_usd", DEFAULT_MAX_ORDER_USD)
                    ),
                ),
                2,
            ),
            "max_daily_exposure_usd": round(
                max(
                    1.0,
                    float(
                        max_daily_exposure_usd
                        if max_daily_exposure_usd is not None
                        else existing.get("max_daily_exposure_usd", DEFAULT_MAX_DAILY_EXPOSURE_USD)
                    ),
                ),
                2,
            ),
            "btc_weekly_100_risk_migrated": True,
            "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        self._write_saved_config_raw(updated)

        balance_test: Optional[Dict[str, Any]] = None
        test_ok = False
        test_message = "تنظیمات ریسک و کیف‌پول کاغذی با موفقیت ذخیره شد."
        if test_connection and next_key_id and next_pem:
            try:
                bal = self.fetch_live_balance()
                balance_test = bal
                test_ok = True
                test_message = (
                    f"اتصال و امضای دیجیتال ({detected_type}) به کالشی ({next_env.upper()}) تایید شد. "
                    f"موجودی نقد: ${bal['balance_dollars']:.2f}"
                )
            except Exception as exc:
                test_ok = False
                test_message = f"کلید ذخیره شد اما تست اتصال به کالشی خطا داد: {exc}"

        return {
            "status": self.get_public_status(),
            "connection_verified": test_ok,
            "balance": balance_test,
            "message": test_message,
        }

    def delete_saved_credentials(self) -> Dict[str, Any]:
        """Remove stored API key & PEM from volume while preserving risk/paper settings."""
        existing = self._load_saved_config_raw()
        if self.auth_file.exists():
            cleaned = {
                "env": existing.get("env", "prod"),
                "api_key_id": "",
                "private_key_pem": "",
                "paper_bankroll_usd": existing.get("paper_bankroll_usd", DEFAULT_PAPER_BANKROLL_USD),
                "max_order_usd": existing.get("max_order_usd", DEFAULT_MAX_ORDER_USD),
                "max_daily_exposure_usd": existing.get(
                    "max_daily_exposure_usd", DEFAULT_MAX_DAILY_EXPOSURE_USD
                ),
                "btc_weekly_100_risk_migrated": True,
                "updated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            self._write_saved_config_raw(cleaned)
        return self.get_public_status()

    # ---- Low-Level HTTP Dispatch with Fallback & Exact Timestamp Signing ----
    def _request_kalshi(
        self,
        method: str,
        endpoint_path: str,
        params: Optional[Dict[str, Any]] = None,
        json_body: Optional[Dict[str, Any]] = None,
        authenticated: bool = False,
        env_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Execute an HTTP request against Kalshi Trade API v2 with automatic primary -> fallback retry
        on network errors and fresh millisecond signature generation right at dispatch time.
        """
        cfg = self._resolve_credentials_and_settings()
        base_urls = self.get_base_urls(env_override or cfg["env"])
        rel_path = endpoint_path if endpoint_path.startswith("/") else f"/{endpoint_path}"

        if authenticated and not cfg["has_credentials"]:
            raise PermissionError(
                "کلید API کالشی متصل نیست. ابتدا از بخش «تنظیمات حساب Kalshi API» کلید خود را وارد کنید یا از حالت Dry-Run استفاده نمایید."
            )

        last_network_exc: Optional[Exception] = None
        for base in base_urls:
            full_url = f"{base}{rel_path}"
            headers: Dict[str, str] = {"Accept": "application/json"}
            if json_body is not None:
                headers["Content-Type"] = "application/json"

            if authenticated:
                # Generate timestamp_ms strictly at request dispatch time (±30s Kalshi window)
                timestamp_ms = str(int(time.time() * 1000))
                sig_b64, _ = sign_kalshi_request(
                    private_key_obj=cfg["key_obj"],
                    timestamp_ms=timestamp_ms,
                    method=method.upper(),
                    full_url_or_path=full_url,
                )
                headers["KALSHI-ACCESS-KEY"] = cfg["api_key_id"]
                headers["KALSHI-ACCESS-TIMESTAMP"] = timestamp_ms
                headers["KALSHI-ACCESS-SIGNATURE"] = sig_b64

            try:
                resp = self._http.request(
                    method=method.upper(),
                    url=full_url,
                    params=params,
                    json=json_body,
                    headers=headers,
                )
            except httpx.RequestError as exc:
                last_network_exc = exc
                continue

            if resp.status_code in (200, 201):
                if not resp.content:
                    return {}
                return resp.json()

            # Extract clean Kalshi V2 error details without ever echoing headers/keys
            err_detail = f"HTTP {resp.status_code}"
            try:
                err_json = resp.json()
                if isinstance(err_json, dict):
                    code = err_json.get("code") or (err_json.get("error") or {}).get("code")
                    msg = (
                        err_json.get("message")
                        or err_json.get("details")
                        or (err_json.get("error") or {}).get("message")
                        or (err_json.get("error") or {}).get("details")
                    )
                    details_extra = err_json.get("details")
                    parts = [p for p in [code, msg, details_extra if details_extra != msg else None] if p]
                    if parts:
                        err_detail = f"Kalshi API ({resp.status_code}): {' — '.join(str(p) for p in parts)}"
            except Exception:
                body_preview = (resp.text or "").strip()[:240]
                if body_preview:
                    err_detail = f"Kalshi API ({resp.status_code}): {body_preview}"
            raise RuntimeError(err_detail)

        raise ConnectionError(
            f"عدم دسترسی شبکه به سرورهای کالشی ({', '.join(base_urls)}): {last_network_exc}"
        )

    # ---- Public Read-Only Market Board & Orderbook Layer (Works 100% Without API Key) ----
    def _cached_public_get(
        self,
        cache_key: str,
        endpoint_path: str,
        params: Optional[Dict[str, Any]] = None,
        force_refresh: bool = False,
    ) -> Dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            prev_hit = self._public_cache.get(cache_key)
            if not force_refresh and prev_hit and (now - prev_hit[0]) <= self.cache_ttl_sec:
                return prev_hit[1]
        # Public market board always reads live prod market data unless KALSHI_BASE_URL overrides
        try:
            data = self._request_kalshi(
                method="GET",
                endpoint_path=endpoint_path,
                params=params,
                authenticated=False,
                env_override="prod",
            )
        except RuntimeError as exc:
            if "429" in str(exc) and prev_hit is not None:
                return prev_hit[1]
            raise
        with self._lock:
            self._public_cache[cache_key] = (time.monotonic(), data)
        return data

    @staticmethod
    def _normalize_market_dict(raw_m: Dict[str, Any], series_ticker: str = "") -> Dict[str, Any]:
        """Normalize a Kalshi V2 market object (supporting both dollar-string and legacy cent fields)."""
        ticker = str(raw_m.get("ticker") or "")
        event_ticker = str(raw_m.get("event_ticker") or "")
        inferred_series = series_ticker or (event_ticker.split("-", 1)[0] if "-" in event_ticker else "")

        yes_bid = parse_kalshi_price_to_cents(raw_m, "yes_bid_dollars", "yes_bid")
        yes_ask = parse_kalshi_price_to_cents(raw_m, "yes_ask_dollars", "yes_ask")
        no_bid = parse_kalshi_price_to_cents(raw_m, "no_bid_dollars", "no_bid")
        no_ask = parse_kalshi_price_to_cents(raw_m, "no_ask_dollars", "no_ask")
        last_price = parse_kalshi_price_to_cents(raw_m, "last_price_dollars", "last_price")

        # Derive complementary quotes if only one side was populated
        if no_ask is None and yes_bid is not None and 0.0 <= yes_bid <= 100.0:
            no_ask = round(100.0 - yes_bid, 2)
        if yes_ask is None and no_bid is not None and 0.0 <= no_bid <= 100.0:
            yes_ask = round(100.0 - no_bid, 2)

        yes_mid: Optional[float] = None
        if yes_bid is not None and yes_ask is not None and (yes_bid > 0 or yes_ask < 100):
            yes_mid = round((yes_bid + yes_ask) / 2.0, 2)
        elif last_price is not None and last_price > 0:
            yes_mid = last_price

        strike_type = str(raw_m.get("strike_type") or "greater").strip().lower()
        floor_strike: Optional[float] = None
        cap_strike: Optional[float] = None
        if raw_m.get("floor_strike") is not None and str(raw_m.get("floor_strike")) != "":
            try:
                floor_strike = float(raw_m["floor_strike"])
            except (TypeError, ValueError):
                floor_strike = None
        if raw_m.get("cap_strike") is not None and str(raw_m.get("cap_strike")) != "":
            try:
                cap_strike = float(raw_m["cap_strike"])
            except (TypeError, ValueError):
                cap_strike = None

        # Human-readable strike label
        if strike_type == "between" and floor_strike is not None and cap_strike is not None:
            strike_display = f"${floor_strike:,.2f} – ${cap_strike:,.2f}"
            sort_strike = (floor_strike + cap_strike) / 2.0
        elif strike_type in ("less", "less_or_equal"):
            k_ref = cap_strike if cap_strike is not None else (floor_strike or 0.0)
            op_sym = "≤" if strike_type == "less_or_equal" else "<"
            strike_display = f"{op_sym} ${k_ref:,.2f}"
            sort_strike = k_ref
        else:
            k_ref = floor_strike if floor_strike is not None else (cap_strike or 0.0)
            # Note: Kalshi Gold `greater` uses e.g. 3794.99 meaning ">= $3,795.00" (Above $3794.99)
            op_sym = "≥" if strike_type == "greater_or_equal" else ">"
            strike_display = f"{op_sym} ${k_ref:,.2f}"
            sort_strike = k_ref

        ny_date, ny_time = extract_ny_settlement_date_and_time(raw_m, event_ticker=event_ticker)
        status = str(raw_m.get("status") or "").lower()
        volume = parse_fp_number(raw_m, "volume_fp", "volume")
        volume_24h = parse_fp_number(raw_m, "volume_24h_fp", "volume_24h")
        open_interest = parse_fp_number(raw_m, "open_interest_fp", "open_interest")

        # Official Kalshi web market link
        series_slug = inferred_series.lower()
        event_slug = event_ticker.lower()
        kalshi_url = (
            f"https://kalshi.com/markets/{series_slug}/{event_slug}"
            if series_slug and event_slug
            else f"https://kalshi.com/markets/{ticker.lower()}"
        )

        return {
            "ticker": ticker,
            "event_ticker": event_ticker,
            "series_ticker": inferred_series,
            "title": str(raw_m.get("title") or ""),
            "subtitle": str(raw_m.get("subtitle") or ""),
            "yes_sub_title": str(raw_m.get("yes_sub_title") or ""),
            "no_sub_title": str(raw_m.get("no_sub_title") or ""),
            "status": status,
            "is_tradable": status in ("open", "active"),
            "result": str(raw_m.get("result") or ""),
            "expiration_value": str(raw_m.get("expiration_value") or ""),
            "strike_type": strike_type,
            "floor_strike": floor_strike,
            "cap_strike": cap_strike,
            "sort_strike": sort_strike,
            "strike_display": strike_display,
            "settlement_date": ny_date,
            "settlement_time_et": ny_time,
            "close_time": raw_m.get("close_time") or raw_m.get("expected_expiration_time"),
            "yes_bid_cents": yes_bid,
            "yes_ask_cents": yes_ask,
            "yes_mid_cents": yes_mid,
            "no_bid_cents": no_bid,
            "no_ask_cents": no_ask,
            "last_price_cents": last_price,
            "volume": volume,
            "volume_24h": volume_24h,
            "open_interest": open_interest,
            "kalshi_url": kalshi_url,
        }

    @staticmethod
    def _estimate_implied_spot_from_markets(markets: List[Dict[str, Any]]) -> Optional[float]:
        """
        Estimate implied live underlying price from open `greater`/`greater_or_equal` Kalshi strikes
        by finding where YES midpoint crosses 50¢ (linearly interpolating between bracketing strikes).
        """
        pts: List[Tuple[float, float]] = []
        for m in markets:
            if m.get("strike_type") not in ("greater", "greater_or_equal"):
                continue
            fl = m.get("floor_strike")
            yb = m.get("yes_bid_cents")
            ya = m.get("yes_ask_cents")
            if fl is None or yb is None or ya is None:
                continue
            # Ignore completely empty 0/100 wide quotes without any side quote
            if yb <= 0.0 and ya >= 100.0:
                continue
            mid = (yb + ya) / 2.0
            pts.append((float(fl), mid))

        if not pts:
            return None
        pts.sort(key=lambda x: x[0])

        # Look for adjacent pair crossing 50¢
        for i in range(len(pts) - 1):
            k_lo, p_lo = pts[i]
            k_hi, p_hi = pts[i + 1]
            if p_lo >= 50.0 >= p_hi and p_lo > p_hi:
                frac = (p_lo - 50.0) / (p_lo - p_hi)
                est = k_lo + frac * (k_hi - k_lo)
                return round(est, 2)

        # Fallback: strike whose midpoint is closest to 50¢ (provided 5¢ < mid < 95¢)
        interior = [pt for pt in pts if 5.0 <= pt[1] <= 95.0]
        if interior:
            best = min(interior, key=lambda pt: abs(pt[1] - 50.0))
            return round(best[0], 2)
        return None

    def fetch_orderbook(self, ticker: str, force_refresh: bool = False) -> Dict[str, Any]:
        """Fetch live orderbook depth for `ticker` (`GET /markets/{ticker}/orderbook`)."""
        clean_tkr = (ticker or "").strip()
        if not clean_tkr:
            raise ValueError("تیکر مارکت الزامی است.")
        raw = self._cached_public_get(
            cache_key=f"ob:{clean_tkr}",
            endpoint_path=f"/markets/{clean_tkr}/orderbook",
            force_refresh=force_refresh,
        )
        ob_fp = raw.get("orderbook_fp") or {}
        ob_legacy = raw.get("orderbook") or {}

        def _parse_levels(fp_list: Any, legacy_list: Any) -> List[Dict[str, float]]:
            levels: List[Dict[str, float]] = []
            if isinstance(fp_list, list) and fp_list:
                for entry in fp_list:
                    if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                        try:
                            p_c = round(float(entry[0]) * 100.0, 2)
                            qty = round(float(entry[1]), 2)
                            if qty > 0 and 0.0 < p_c < 100.0:
                                levels.append({"price_cents": p_c, "count": qty})
                        except (TypeError, ValueError):
                            continue
            elif isinstance(legacy_list, list) and legacy_list:
                for entry in legacy_list:
                    if isinstance(entry, (list, tuple)) and len(entry) >= 2:
                        try:
                            p_c = round(float(entry[0]), 2)
                            qty = round(float(entry[1]), 2)
                            if qty > 0 and 0.0 < p_c < 100.0:
                                levels.append({"price_cents": p_c, "count": qty})
                        except (TypeError, ValueError):
                            continue
            # Sort best (highest) bid first
            levels.sort(key=lambda x: x["price_cents"], reverse=True)
            return levels

        yes_bids = _parse_levels(ob_fp.get("yes_dollars"), ob_legacy.get("yes"))
        no_bids = _parse_levels(ob_fp.get("no_dollars"), ob_legacy.get("no"))

        # Implied asks: a resting NO bid at `p` is an executable YES ask at `100 - p` (lowest ask first)
        yes_asks = sorted(
            [{"price_cents": round(100.0 - lv["price_cents"], 2), "count": lv["count"]} for lv in no_bids],
            key=lambda x: x["price_cents"],
        )
        no_asks = sorted(
            [{"price_cents": round(100.0 - lv["price_cents"], 2), "count": lv["count"]} for lv in yes_bids],
            key=lambda x: x["price_cents"],
        )

        return {
            "ticker": clean_tkr,
            "best_yes_bid_cents": yes_bids[0]["price_cents"] if yes_bids else None,
            "best_yes_ask_cents": yes_asks[0]["price_cents"] if yes_asks else None,
            "best_no_bid_cents": no_bids[0]["price_cents"] if no_bids else None,
            "best_no_ask_cents": no_asks[0]["price_cents"] if no_asks else None,
            "yes_bids": yes_bids[:8],
            "yes_asks": yes_asks[:8],
            "no_bids": no_bids[:8],
            "no_asks": no_asks[:8],
            "total_yes_bid_depth": round(sum(x["count"] for x in yes_bids), 2),
            "total_no_bid_depth": round(sum(x["count"] for x in no_bids), 2),
        }

    @staticmethod
    def compute_hours_to_1700_et(
        settlement_date: Optional[str],
        now_utc: Optional[datetime.datetime] = None,
    ) -> Optional[float]:
        """Compute hours remaining from `now_utc` to `settlement_date 17:00 ET` (`America/New_York`)."""
        s_clean = (settlement_date or "").strip()
        if not s_clean:
            return None
        try:
            s_dt = datetime.date.fromisoformat(s_clean)
        except ValueError:
            return None
        settle_ny = datetime.datetime(s_dt.year, s_dt.month, s_dt.day, 17, 0, 0, tzinfo=NY_TZ)
        ref_now_ny = (now_utc or datetime.datetime.now(datetime.timezone.utc)).astimezone(NY_TZ)
        return round((settle_ny - ref_now_ny).total_seconds() / 3600.0, 2)

    @staticmethod
    def is_weekly_contract_allowed_in_daily_mode(
        target_date: str,
        event_settlement_date: Optional[str],
        now_utc: Optional[datetime.datetime] = None,
    ) -> Tuple[bool, float]:
        """
        Enforce strict 24-hour horizon guard when `timeframe == 'daily'`:
          1. Non-Friday target dates (`weekday != 4`) or mismatched dates NEVER match multi-day Friday contracts.
          2. Friday target dates (`weekday == 4`) may match Friday's `17:00 ET` contract ONLY inside
             its final 24h window (after Thursday 17:00 ET / `hours_to_settlement <= 28.0`).
        Returns `(allowed, hours_to_settlement)`.
        """
        settle_iso = (event_settlement_date or target_date or "").strip()
        try:
            t_dt = datetime.date.fromisoformat((target_date or "").strip())
            s_dt = datetime.date.fromisoformat(settle_iso)
        except ValueError:
            return False, 999.0

        settle_ny = datetime.datetime(s_dt.year, s_dt.month, s_dt.day, 17, 0, 0, tzinfo=NY_TZ)
        ref_now_ny = (now_utc or datetime.datetime.now(datetime.timezone.utc)).astimezone(NY_TZ)
        hours_remaining = round((settle_ny - ref_now_ny).total_seconds() / 3600.0, 2)

        # Non-Friday target dates or mismatched settlement dates can NEVER use a Friday multi-day contract in daily mode
        if t_dt.weekday() != 4 or s_dt.weekday() != 4 or t_dt != s_dt:
            return False, hours_remaining

        thursday_17_ny = settle_ny - datetime.timedelta(hours=24)
        allowed = (ref_now_ny >= thursday_17_ny) or (hours_remaining <= 28.0)
        return bool(allowed), hours_remaining

    def _is_daily_horizon_allowed(
        self,
        target_date: str,
        event_settlement_date: Optional[str],
        event_series: str,
        d_series: str,
        w_series: str,
        is_open_event: bool,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Tuple[bool, float]:
        """
        Evaluate whether an event is compatible with 24-hour `daily` mode:
          - If `w_series != d_series` and `event_series == w_series`: apply `is_weekly_contract_allowed_in_daily_mode`.
          - If `w_series == d_series` (e.g. `KXBTCD`, which hosts both 24h daily `17:00 ET` contracts and multi-day
            Friday `17:00 ET` contracts):
              * Settled historical contracts on `target_date` are always allowed.
              * Any OPEN Friday `17:00 ET` contract (`s_dt.weekday() == 4`) must pass `is_weekly_contract_allowed_in_daily_mode`
                (blocking mid-week or >28h multi-day Friday contracts like `KXBTCD-26DEC2517`).
              * Any OPEN non-Friday `17:00 ET` contract with `hours_remaining > 28.0` is also blocked as multi-day.
        """
        hrs_rem = self.compute_hours_to_1700_et(event_settlement_date or target_date, now_utc=now_utc)
        hrs_val = hrs_rem if hrs_rem is not None else 999.0

        if w_series != d_series and event_series == w_series:
            return self.is_weekly_contract_allowed_in_daily_mode(
                target_date, event_settlement_date, now_utc=now_utc
            )

        settle_iso = (event_settlement_date or target_date or "").strip()
        try:
            s_dt = datetime.date.fromisoformat(settle_iso)
        except ValueError:
            return True, hrs_val

        if is_open_event and s_dt.weekday() == 4:
            return self.is_weekly_contract_allowed_in_daily_mode(
                target_date, settle_iso, now_utc=now_utc
            )
        if is_open_event and hrs_val > 28.0:
            return False, hrs_val
        return True, hrs_val

    def fetch_and_match_markets(
        self,
        target_date: str,
        kalshi_targets: Dict[str, Any],
        daily_series: str = "KXBTCD",
        weekly_series: str = "KXBTCD",
        selected_event_ticker: Optional[str] = None,
        execution_mode: str = "dry_run",
        live_balance_usd: Optional[float] = None,
        force_refresh: bool = False,
        timeframe: str = "daily",
        recompute_targets_fn: Optional[Any] = None,
        now_utc: Optional[datetime.datetime] = None,
        source_mode: str = "auto",
        consensus_sizing_enabled: bool = True,
    ) -> Dict[str, Any]:
        """
        Fetch live Kalshi markets for `[daily_series, weekly_series]` (default `KXBTCD`),
        strictly lock onto **`17:00 ET` (`5:00 PM ET` / suffix `17`)** settlement events and reject all
        intraday hourly contracts (`00..16, 18..23`), enforce `daily` vs `weekly` horizon isolation,
        provide automatic `weekly` Sunday-to-Friday `17:00 ET` fallback with `weekly_anchor_note`,
        auto-anchor stale `daily` `$P_0$` to `implied_spot_price` while preserving `weekly` `Week_Open_Price`,
        evaluate exact Excel twin probabilities (`Date < Target`, `N = N_UP + N_DOWN`), and build
        Consensus-Scaled Quarter-Kelly & Dynamic Barbell Strike Recommendations.
        """
        tf = "weekly" if str(timeframe or "daily").strip().lower() == "weekly" else "daily"
        d_series = (daily_series or "KXBTCD").strip().upper()
        w_series = (weekly_series or d_series or "KXBTCD").strip().upper()

        cfg = self._resolve_credentials_and_settings()
        weekly_allowed_series = list(
            dict.fromkeys([s for s in [w_series, "KXBTCW", d_series, "KXBTCD"] if s])
        )
        series_list = [
            s
            for s in (weekly_allowed_series if tf == "weekly" else [d_series, w_series])
            if s
        ]
        seen_s = set()
        unique_series: List[str] = []
        for s in series_list:
            if s not in seen_s:
                seen_s.add(s)
                unique_series.append(s)

        open_events_map: Dict[str, Dict[str, Any]] = {}
        recent_events_by_date: Dict[str, List[Dict[str, Any]]] = {}
        open_markets_by_event: Dict[str, List[Dict[str, Any]]] = {}
        filtered_intraday_events: set[str] = set()
        board_error: Optional[str] = None
        weekly_anchor_note: Optional[str] = None

        def _register_event_summary(
            ev_obj: Dict[str, Any],
            series_tkr: str,
            force_open: Optional[bool] = None,
        ) -> Optional[Dict[str, Any]]:
            ev_tkr = str(ev_obj.get("event_ticker") or "").strip().upper()
            if not ev_tkr:
                return None
            if not is_1700_et_settlement_event(ev_obj, event_ticker=ev_tkr):
                filtered_intraday_events.add(ev_tkr)
                return None
            ny_d, ny_t = extract_ny_settlement_date_and_time(ev_obj, event_ticker=ev_tkr)
            is_open_flag = (
                bool(force_open)
                if force_open is not None
                else (ev_tkr in open_events_map)
            )
            ev_info = {
                "event_ticker": ev_tkr,
                "series_ticker": series_tkr,
                "title": str(ev_obj.get("title") or ev_tkr),
                "sub_title": str(ev_obj.get("sub_title") or ""),
                "settlement_date": ny_d,
                "settlement_time_et": ny_t,
                "is_open": is_open_flag,
            }
            if is_open_flag and ev_tkr not in open_events_map:
                open_events_map[ev_tkr] = {
                    "event_ticker": ev_tkr,
                    "series_ticker": series_tkr,
                    "title": ev_info["title"],
                    "sub_title": ev_info["sub_title"],
                    "settlement_date": ny_d,
                    "settlement_time_et": ny_t,
                    "status": "open",
                    "markets_count": len(open_markets_by_event.get(ev_tkr) or []),
                }
            elif ev_tkr in open_events_map:
                open_events_map[ev_tkr]["title"] = ev_info["title"]
                open_events_map[ev_tkr]["sub_title"] = ev_info["sub_title"]
                if ny_d:
                    open_events_map[ev_tkr]["settlement_date"] = ny_d
                if ny_t:
                    open_events_map[ev_tkr]["settlement_time_et"] = ny_t
            if ny_d:
                bucket = recent_events_by_date.setdefault(ny_d, [])
                existing_ev = next((x for x in bucket if x["event_ticker"] == ev_tkr), None)
                if existing_ev is not None:
                    existing_ev.update(ev_info)
                else:
                    bucket.append(ev_info)
            return ev_info

        def _probe_direct_1700_event(series_tkr: str, date_iso: str) -> Optional[Dict[str, Any]]:
            """
            Directly probe `{SERIES}-{YY}{MMM}{DD}17` via `GET /events/{ticker}` when 24-hourly
            series event pagination pushes historical/target `17:00 ET` events past `/events?limit=...`.
            Safely ignores 404/unlisted events without raising `board_error`.
            """
            existing = [
                c
                for c in (recent_events_by_date.get(date_iso) or [])
                if c.get("series_ticker") == series_tkr
            ]
            if existing:
                existing.sort(key=lambda c: (0 if c.get("is_open") else 1, c["event_ticker"]))
                return existing[0]

            cand_tkr = build_1700_et_event_ticker(series_tkr, date_iso)
            if not cand_tkr:
                return None

            neg_cache_key = f"event_404:{cand_tkr}"
            if not force_refresh:
                with self._lock:
                    neg_hit = self._public_cache.get(neg_cache_key)
                    if neg_hit and (time.monotonic() - neg_hit[0]) <= self.cache_ttl_sec:
                        return None

            try:
                det = self._cached_public_get(
                    cache_key=f"event_detail:{cand_tkr}",
                    endpoint_path=f"/events/{cand_tkr}",
                    force_refresh=force_refresh,
                )
            except Exception:
                with self._lock:
                    self._public_cache[neg_cache_key] = (time.monotonic(), True)
                return None

            ev_obj = det.get("event") if isinstance(det, dict) else None
            mkts_raw = (det.get("markets") or (ev_obj or {}).get("markets") or []) if isinstance(det, dict) else []
            if not ev_obj and not mkts_raw:
                return None

            ev_meta_src = dict(ev_obj or {})
            ev_meta_src.setdefault("event_ticker", cand_tkr)
            ev_meta_src.setdefault("series_ticker", series_tkr)
            norm_mkts = [
                self._normalize_market_dict(m, series_ticker=series_tkr)
                for m in mkts_raw
                if is_1700_et_settlement_event(m, event_ticker=cand_tkr)
            ]
            any_open = any(m["is_tradable"] for m in norm_mkts)
            if any_open and norm_mkts:
                open_markets_by_event[cand_tkr] = norm_mkts
            info = _register_event_summary(ev_meta_src, series_tkr, force_open=any_open)
            if any_open and cand_tkr in open_events_map:
                open_events_map[cand_tkr]["markets_count"] = len(norm_mkts)
            return info

        try:
            for s_tkr in unique_series:
                # 1) Fetch currently open markets (`GET /markets?series_ticker=...&status=open&limit=200`)
                #    and strictly filter out all non-17:00 ET intraday hourly contracts!
                open_res = self._cached_public_get(
                    cache_key=f"mkts_open:{s_tkr}",
                    endpoint_path="/markets",
                    params={"series_ticker": s_tkr, "status": "open", "limit": 200},
                    force_refresh=force_refresh,
                )
                for raw_m in open_res.get("markets") or []:
                    raw_ev_tkr = str(raw_m.get("event_ticker") or "").strip().upper()
                    if not is_1700_et_settlement_event(raw_m, event_ticker=raw_ev_tkr):
                        if raw_ev_tkr:
                            filtered_intraday_events.add(raw_ev_tkr)
                        continue
                    nm = self._normalize_market_dict(raw_m, series_ticker=s_tkr)
                    ev_tkr = nm["event_ticker"]
                    if not ev_tkr:
                        continue
                    open_markets_by_event.setdefault(ev_tkr, []).append(nm)
                    if ev_tkr not in open_events_map:
                        open_events_map[ev_tkr] = {
                            "event_ticker": ev_tkr,
                            "series_ticker": s_tkr,
                            "title": nm["title"].split("?")[0] + "?" if nm["title"] else ev_tkr,
                            "settlement_date": nm["settlement_date"],
                            "settlement_time_et": nm["settlement_time_et"],
                            "status": "open",
                            "markets_count": 0,
                        }
                    open_events_map[ev_tkr]["markets_count"] += 1

                # 2) Fetch currently open events (`GET /events?series_ticker=...&status=open&limit=50`)
                #    so 200-market series pagination never hides an open 17:00 ET event!
                open_ev_res = self._cached_public_get(
                    cache_key=f"events_open:{s_tkr}",
                    endpoint_path="/events",
                    params={"series_ticker": s_tkr, "status": "open", "limit": 50},
                    force_refresh=force_refresh,
                )
                for ev in open_ev_res.get("events") or []:
                    _register_event_summary(ev, s_tkr, force_open=True)

                # 3) Fetch recent events (`GET /events?series_ticker=...&limit=50`) and keep ONLY 17:00 ET events
                ev_res = self._cached_public_get(
                    cache_key=f"events:{s_tkr}",
                    endpoint_path="/events",
                    params={"series_ticker": s_tkr, "limit": 50},
                    force_refresh=force_refresh,
                )
                for ev in ev_res.get("events") or []:
                    ev_tkr = str(ev.get("event_ticker") or "").strip().upper()
                    _register_event_summary(ev, s_tkr, force_open=(ev_tkr in open_events_map))
        except Exception as exc:
            board_error = str(exc)

        all_open_events = sorted(
            open_events_map.values(),
            key=lambda e: (e.get("settlement_date") or "9999-99-99", e["event_ticker"]),
        )

        # Annotate open 17:00 ET events with horizon metadata and filter visible open_events per timeframe
        open_events: List[Dict[str, Any]] = []
        for oe in all_open_events:
            oe_copy = dict(oe)
            ev_sd = oe_copy.get("settlement_date")
            ev_series = str(oe_copy.get("series_ticker") or d_series).upper()
            if tf == "weekly":
                if ev_series in weekly_allowed_series:
                    oe_copy["requires_weekly_mode"] = False
                    oe_copy["hours_to_settlement"] = self.compute_hours_to_1700_et(ev_sd, now_utc=now_utc)
                    open_events.append(oe_copy)
            else:
                ok_daily, hrs_rem = self._is_daily_horizon_allowed(
                    target_date=ev_sd or target_date,
                    event_settlement_date=ev_sd,
                    event_series=ev_series,
                    d_series=d_series,
                    w_series=w_series,
                    is_open_event=True,
                    now_utc=now_utc,
                )
                oe_copy["requires_weekly_mode"] = not ok_daily
                oe_copy["hours_to_settlement"] = hrs_rem
                open_events.append(oe_copy)

        # Decide which Kalshi 17:00 ET event to load while enforcing strict 17:00 ET & DAILY vs WEEKLY rules
        chosen_event_ticker: Optional[str] = None
        market_board_status = "offline" if board_error else "unlisted_pending"
        matched_target_date_exact = False
        blocked_weekly_event: Optional[Dict[str, Any]] = None
        blocked_hours_remaining: Optional[float] = None
        rejected_intraday_ticker: Optional[str] = None

        if selected_event_ticker and selected_event_ticker.strip() and not board_error:
            req_tkr = selected_event_ticker.strip().upper()
            req_hh = extract_event_hour_suffix(req_tkr)
            if req_hh is not None and req_hh != "17":
                # Explicitly reject non-17:00 ET intraday hourly tickers even if requested directly
                filtered_intraday_events.add(req_tkr)
                rejected_intraday_ticker = req_tkr
                market_board_status = "intraday_hourly_filtered"
                req_tkr = ""

            req_series = req_tkr.split("-", 1)[0] if "-" in req_tkr else ""
            if req_tkr and tf == "weekly" and req_series and req_series not in weekly_allowed_series:
                # Ignore non-Bitcoin / mismatched series ticker when in weekly mode; fall through to weekly auto-match
                req_tkr = ""

            if req_tkr:
                known_oe = open_events_map.get(req_tkr)
                sel_sd = (
                    (known_oe or {}).get("settlement_date")
                    or extract_ny_settlement_date_and_time({}, event_ticker=req_tkr)[0]
                    or target_date
                )
                is_req_open = bool(known_oe is not None)
                if tf == "daily":
                    # Check horizon compatibility:
                    #   - Distinct weekly series (`req_series == w_series != d_series`) is ALWAYS checked against `target_date`.
                    #   - Same-series (`KXBTCD`) Friday/multi-day open contract is checked against `target_date` if Friday,
                    #     or `hrs_rem <= 28.0` if user clicked today's non-Friday compatible 24h daily pill.
                    check_friday_strict = (w_series != d_series and req_series == w_series)
                    if not check_friday_strict and sel_sd:
                        try:
                            sel_dt_obj = datetime.date.fromisoformat(sel_sd)
                            if sel_dt_obj.weekday() == 4:
                                # Block open Friday contract (>28h) OR Mon..Thu target_date selecting same-week Friday contract
                                t_dt_obj = datetime.date.fromisoformat(target_date)
                                if is_req_open or (t_dt_obj < sel_dt_obj and (sel_dt_obj - t_dt_obj).days <= 6):
                                    check_friday_strict = True
                        except ValueError:
                            pass

                    if check_friday_strict:
                        ok_24h, hrs_rem = self.is_weekly_contract_allowed_in_daily_mode(
                            target_date, sel_sd, now_utc=now_utc
                        )
                    else:
                        ok_24h, hrs_rem = self._is_daily_horizon_allowed(
                            target_date=sel_sd or target_date,
                            event_settlement_date=sel_sd,
                            event_series=req_series or d_series,
                            d_series=d_series,
                            w_series=w_series,
                            is_open_event=is_req_open,
                            now_utc=now_utc,
                        )

                    if not ok_24h:
                        market_board_status = "horizon_mismatch_use_weekly"
                        blocked_hours_remaining = hrs_rem
                        blocked_weekly_event = dict(known_oe) if known_oe else {
                            "event_ticker": req_tkr,
                            "series_ticker": req_series or w_series,
                            "settlement_date": sel_sd,
                            "hours_to_settlement": hrs_rem,
                        }
                    else:
                        chosen_event_ticker = req_tkr
                        matched_target_date_exact = sel_sd == target_date
                        market_board_status = "open_matched" if is_req_open else "selected_event"
                else:
                    chosen_event_ticker = req_tkr
                    matched_target_date_exact = any(
                        e["event_ticker"] == chosen_event_ticker and e.get("settlement_date") == target_date
                        for e in open_events
                    )
                    market_board_status = (
                        "open_matched"
                        if chosen_event_ticker in open_events_map
                        else "selected_event"
                    )

        if (
            chosen_event_ticker is None
            and market_board_status not in ("horizon_mismatch_use_weekly", "intraday_hourly_filtered")
            and not board_error
        ):
            # Ensure target_date 17:00 ET event is probed directly if 24-hourly pagination hid it
            if tf == "weekly":
                for s_cand in weekly_allowed_series:
                    if _probe_direct_1700_event(s_cand, target_date):
                        break
            else:
                _probe_direct_1700_event(d_series, target_date)

            date_cands = list(recent_events_by_date.get(target_date) or [])
            for oe in all_open_events:
                if oe.get("settlement_date") == target_date and not any(
                    c["event_ticker"] == oe["event_ticker"] for c in date_cands
                ):
                    date_cands.append({**oe, "is_open": True})

            if tf == "weekly":
                # WEEKLY mode (`MONDAY .. SUNDAY` with `P0 = Week_Open_Price`):
                #   1. First search exact `Target_Week_End_Date` (`KXBTCW` or `KXBTCD` `17:00 ET` event).
                #   2. If Kalshi has not yet listed Sunday `17:00 ET` mid-week and same-week Friday `17:00 ET`
                #      multi-day contract (`KXBTCW` or `KXBTCD-YYMMMDD17`) is open, connect to Friday `17:00 ET`
                #      with transparent `weekly_anchor_note`.
                #   3. If on Saturday (after Friday `17:00 ET` settled and before Sunday `17:00 ET` opens) an open
                #      `17:00 ET` event exists inside the same week (or next Friday's open weekly contract),
                #      connect to it with `weekly_anchor_note` so the weekly panel never goes blank.
                weekly_cands = [c for c in date_cands if c.get("series_ticker") in weekly_allowed_series]
                if weekly_cands:
                    weekly_cands.sort(
                        key=lambda c: (
                            0 if c.get("is_open") else 1,
                            0 if c.get("series_ticker") == "KXBTCW" else 1,
                            c["event_ticker"],
                        )
                    )
                    chosen_event_ticker = weekly_cands[0]["event_ticker"]
                    matched_target_date_exact = True
                    market_board_status = "open_matched" if weekly_cands[0].get("is_open") else "settled_matched"
                else:
                    monday_iso: Optional[str] = None
                    friday_iso: Optional[str] = None
                    try:
                        t_dt = datetime.date.fromisoformat(target_date)
                        monday_dt = t_dt - datetime.timedelta(days=t_dt.weekday())
                        friday_dt = monday_dt + datetime.timedelta(days=4)
                        monday_iso = monday_dt.isoformat()
                        friday_iso = friday_dt.isoformat()
                    except ValueError:
                        pass

                    fri_infos: List[Dict[str, Any]] = []
                    if friday_iso:
                        for s_cand in weekly_allowed_series:
                            f_hit = _probe_direct_1700_event(s_cand, friday_iso)
                            if f_hit:
                                fri_infos.append(f_hit)
                    fri_infos.sort(
                        key=lambda c: (
                            0 if c.get("is_open") else 1,
                            0 if c.get("series_ticker") == "KXBTCW" else 1,
                            c["event_ticker"],
                        )
                    )
                    fri_info = fri_infos[0] if fri_infos else None
                    open_fri_list = [
                        oe
                        for oe in all_open_events
                        if oe.get("series_ticker") in weekly_allowed_series
                        and oe.get("settlement_date") == friday_iso
                    ]
                    open_fri_list.sort(
                        key=lambda c: (0 if c.get("series_ticker") == "KXBTCW" else 1, c["event_ticker"])
                    )
                    open_fri = open_fri_list[0] if open_fri_list else None
                    has_known_week_open = kalshi_targets.get("actual_open_price") is not None
                    p0_note_suffix = "با حفظ قیمت پایه Week_Open_Price متصل شد." if has_known_week_open else "متصل شد."
                    if open_fri or (fri_info and fri_info.get("is_open")):
                        picked_fri = open_fri or fri_info
                        chosen_event_ticker = picked_fri["event_ticker"]
                        matched_target_date_exact = False
                        market_board_status = "open_matched"
                        weekly_anchor_note = (
                            f"رویداد یکشنبه {target_date} (ساعت ۱۷:۰۰ نیویورک) هنوز در کالشی باز نشده است؛ "
                            f"تابلوی هفتگی به‌صورت خودکار به قرارداد چندروزه پایان هفته جمعه ({friday_iso} · {chosen_event_ticker} · 17:00 ET) "
                            f"{p0_note_suffix}"
                        )
                    else:
                        same_week_open = (
                            next(
                                (
                                    oe
                                    for oe in all_open_events
                                    if oe.get("series_ticker") in weekly_allowed_series
                                    and oe.get("settlement_date")
                                    and monday_iso <= str(oe.get("settlement_date")) <= target_date
                                ),
                                None,
                            )
                            if monday_iso
                            else None
                        )
                        if same_week_open:
                            chosen_event_ticker = same_week_open["event_ticker"]
                            matched_target_date_exact = False
                            market_board_status = "open_matched"
                            weekly_anchor_note = (
                                f"رویداد یکشنبه {target_date} (17:00 ET) هنوز باز نشده و قرارداد جمعه ({friday_iso}) تسویه شده است؛ "
                                f"تابلوی هفتگی به رویداد باز ساعت ۱۷:۰۰ همین هفته ({same_week_open.get('settlement_date')} · {chosen_event_ticker}) "
                                f"{p0_note_suffix}"
                            )
                        elif fri_info:
                            chosen_event_ticker = fri_info["event_ticker"]
                            matched_target_date_exact = False
                            market_board_status = "settled_matched"
                            weekly_anchor_note = (
                                f"رویداد یکشنبه {target_date} در کالشی لیست نشده بود؛ قرارداد تسویه‌شده پایان هفته جمعه "
                                f"({friday_iso} · {chosen_event_ticker} · 17:00 ET) بارگذاری شد."
                            )
                        else:
                            market_board_status = "unlisted_pending"
            else:
                # DAILY mode: lock strictly onto 24h `17:00 ET` contracts (`KXBTCD-YYMMMDD17`),
                # and block multi-day open Friday contracts (`> 28h` remaining) via `horizon_mismatch_use_weekly`.
                daily_cands = [c for c in date_cands if c.get("series_ticker") == d_series]
                weekly_cands_on_date = (
                    [c for c in date_cands if c.get("series_ticker") == w_series]
                    if w_series != d_series
                    else []
                )
                if not daily_cands and w_series != d_series:
                    w_probe = _probe_direct_1700_event(w_series, target_date)
                    if w_probe:
                        weekly_cands_on_date.append(w_probe)

                if daily_cands:
                    daily_cands.sort(key=lambda c: (0 if c.get("is_open") else 1, c["event_ticker"]))
                    cand_d = daily_cands[0]
                    is_cand_open = bool(cand_d.get("is_open") or cand_d["event_ticker"] in open_events_map)
                    ok_daily, hrs_rem = self._is_daily_horizon_allowed(
                        target_date=target_date,
                        event_settlement_date=cand_d.get("settlement_date") or target_date,
                        event_series=d_series,
                        d_series=d_series,
                        w_series=w_series,
                        is_open_event=is_cand_open,
                        now_utc=now_utc,
                    )
                    if ok_daily:
                        chosen_event_ticker = cand_d["event_ticker"]
                        matched_target_date_exact = True
                        market_board_status = "open_matched" if is_cand_open else "settled_matched"
                    else:
                        market_board_status = "horizon_mismatch_use_weekly"
                        blocked_hours_remaining = hrs_rem
                        blocked_weekly_event = cand_d
                elif weekly_cands_on_date:
                    weekly_cands_on_date.sort(key=lambda c: (0 if c.get("is_open") else 1, c["event_ticker"]))
                    cand_w = weekly_cands_on_date[0]
                    ok_24h, hrs_rem = self.is_weekly_contract_allowed_in_daily_mode(
                        target_date, cand_w.get("settlement_date") or target_date, now_utc=now_utc
                    )
                    if ok_24h:
                        chosen_event_ticker = cand_w["event_ticker"]
                        matched_target_date_exact = True
                        market_board_status = "open_matched" if cand_w.get("is_open") else "settled_matched"
                    else:
                        market_board_status = "horizon_mismatch_use_weekly"
                        blocked_hours_remaining = hrs_rem
                        blocked_weekly_event = cand_w
                else:
                    # Check if target_date is Mon..Thu inside an active multi-day Friday week with no 24h daily contract open
                    try:
                        t_dt = datetime.date.fromisoformat(target_date)
                        fri_dt = t_dt + datetime.timedelta(days=(4 - t_dt.weekday())) if t_dt.weekday() < 4 else None
                    except ValueError:
                        fri_dt = None
                    same_week_open_w = (
                        next(
                            (
                                oe
                                for oe in all_open_events
                                if oe.get("series_ticker") in (w_series, d_series)
                                and oe.get("settlement_date") == fri_dt.isoformat()
                            ),
                            None,
                        )
                        if fri_dt is not None
                        else None
                    )
                    any_open_24h_daily = any(
                        not oe_pill.get("requires_weekly_mode") for oe_pill in open_events
                    )
                    if same_week_open_w and not any_open_24h_daily:
                        _, hrs_rem = self.is_weekly_contract_allowed_in_daily_mode(
                            target_date, same_week_open_w.get("settlement_date"), now_utc=now_utc
                        )
                        market_board_status = "horizon_mismatch_use_weekly"
                        blocked_hours_remaining = hrs_rem
                        blocked_weekly_event = same_week_open_w
                    else:
                        market_board_status = "unlisted_pending"

        # Fetch full markets for chosen_event_ticker (`GET /events/{event_ticker}`) if not already loaded
        active_event_meta: Optional[Dict[str, Any]] = None
        raw_norm_markets: List[Dict[str, Any]] = []

        if chosen_event_ticker and not board_error:
            try:
                ev_detail = self._cached_public_get(
                    cache_key=f"event_detail:{chosen_event_ticker}",
                    endpoint_path=f"/events/{chosen_event_ticker}",
                    force_refresh=force_refresh,
                )
                ev_obj = ev_detail.get("event") or {}
                s_tkr = str(
                    ev_obj.get("series_ticker")
                    or (chosen_event_ticker.split("-", 1)[0] if "-" in chosen_event_ticker else "")
                )
                if ev_obj and not is_1700_et_settlement_event(ev_obj, event_ticker=chosen_event_ticker):
                    filtered_intraday_events.add(chosen_event_ticker)
                    rejected_intraday_ticker = chosen_event_ticker
                    chosen_event_ticker = None
                    market_board_status = "intraday_hourly_filtered"
                else:
                    ny_d, ny_t = extract_ny_settlement_date_and_time(ev_obj, event_ticker=chosen_event_ticker)
                    embedded_mkts = ev_detail.get("markets") or ev_obj.get("markets") or []
                    if embedded_mkts:
                        raw_norm_markets = [
                            self._normalize_market_dict(m, series_ticker=s_tkr)
                            for m in embedded_mkts
                            if is_1700_et_settlement_event(m, event_ticker=chosen_event_ticker)
                        ]
                    elif chosen_event_ticker in open_markets_by_event:
                        raw_norm_markets = list(open_markets_by_event[chosen_event_ticker])
                    else:
                        m_res = self._cached_public_get(
                            cache_key=f"mkts_by_ev:{chosen_event_ticker}",
                            endpoint_path="/markets",
                            params={"event_ticker": chosen_event_ticker, "limit": 200},
                            force_refresh=force_refresh,
                        )
                        raw_norm_markets = [
                            self._normalize_market_dict(m, series_ticker=s_tkr)
                            for m in (m_res.get("markets") or [])
                            if is_1700_et_settlement_event(m, event_ticker=chosen_event_ticker)
                        ]

                    if raw_norm_markets:
                        dedup_mkts: List[Dict[str, Any]] = []
                        seen_mkt_tkrs: Set[str] = set()
                        for m_cand in raw_norm_markets:
                            m_tkr_key = str(m_cand.get("ticker") or "").strip().upper()
                            if m_tkr_key and m_tkr_key in seen_mkt_tkrs:
                                continue
                            if m_tkr_key:
                                seen_mkt_tkrs.add(m_tkr_key)
                            dedup_mkts.append(m_cand)
                        raw_norm_markets = dedup_mkts

                    any_open = any(m["is_tradable"] for m in raw_norm_markets)
                    if market_board_status == "selected_event":
                        market_board_status = "open_selected" if any_open else "settled_selected"
                    elif market_board_status == "open_matched" and not any_open:
                        market_board_status = "settled_matched"

                    active_event_meta = {
                        "event_ticker": chosen_event_ticker,
                        "series_ticker": s_tkr,
                        "title": str(ev_obj.get("title") or chosen_event_ticker),
                        "sub_title": str(ev_obj.get("sub_title") or ""),
                        "settlement_date": ny_d,
                        "settlement_time_et": ny_t,
                        "is_open": any_open,
                        "matched_target_date": matched_target_date_exact,
                        "markets_count": len(raw_norm_markets),
                        "kalshi_url": f"https://kalshi.com/markets/{s_tkr.lower()}/{chosen_event_ticker.lower()}",
                    }
            except Exception as exc:
                board_error = str(exc)
                market_board_status = "offline"

        # Compute implied live spot from chosen open 17:00 ET event, OR from the nearest open 17:00 ET event on Kalshi!
        implied_spot_price = self._estimate_implied_spot_from_markets(
            [m for m in raw_norm_markets if m.get("is_tradable")]
        )
        implied_spot_event = chosen_event_ticker if implied_spot_price is not None else None
        if implied_spot_price is None and all_open_events:
            for cand_oe in all_open_events:
                cand_ev = cand_oe["event_ticker"]
                cand_mkts = open_markets_by_event.get(cand_ev) or []
                est = self._estimate_implied_spot_from_markets(cand_mkts)
                if est is None and not board_error:
                    try:
                        det_oe = self._cached_public_get(
                            cache_key=f"event_detail:{cand_ev}",
                            endpoint_path=f"/events/{cand_ev}",
                            force_refresh=force_refresh,
                        )
                        det_mkts = [
                            self._normalize_market_dict(m, series_ticker=str(cand_oe.get("series_ticker") or d_series))
                            for m in (det_oe.get("markets") or (det_oe.get("event") or {}).get("markets") or [])
                            if is_1700_et_settlement_event(m, event_ticker=cand_ev)
                        ]
                        if det_mkts:
                            open_markets_by_event[cand_ev] = det_mkts
                            est = self._estimate_implied_spot_from_markets(det_mkts)
                    except Exception:
                        est = None
                if est is not None:
                    implied_spot_price = est
                    implied_spot_event = cand_ev
                    break

        # Auto-reanchor `$P_0$` when appropriate:
        #   - DAILY mode: if PENDING target has stale Excel sheet (>= 2 trading days behind) and no user override,
        #     re-anchor `$P_0$` to `implied_spot_price` (`base_price_source = 'kalshi_implied_spot'`).
        #   - WEEKLY mode: NEVER overwrite known `Week_Open_Price` (`base_price_source == 'week_open'`);
        #     only unstarted future `PENDING` weeks without `Week_Open_Price` re-anchor to `implied_spot_price`.
        reanchored_to_implied_spot = False
        if (
            implied_spot_price is not None
            and implied_spot_price > 0
            and recompute_targets_fn is not None
            and kalshi_targets.get("base_price_source") == "latest_settled_close"
            and kalshi_targets.get("actual_dir") == "PENDING"
        ):
            if tf == "daily" and int(kalshi_targets.get("stale_trading_days_gap") or 0) >= 2:
                kalshi_targets = recompute_targets_fn(implied_spot_price)
                reanchored_to_implied_spot = True
            elif tf == "weekly" and kalshi_targets.get("actual_open_price") is None:
                kalshi_targets = recompute_targets_fn(implied_spot_price)
                reanchored_to_implied_spot = True

        # Extract leak-free Excel twins (`Date < Target`), 1/K weights & scaling mode from `kalshi_targets`
        scaling_mode = str(kalshi_targets.get("scaling_mode") or "pct").lower()
        twins = kalshi_targets.get("twins") or []
        proj_key = "projected_close_dollar" if scaling_mode == "dollar" else "projected_close_pct"
        projected_closes: List[float] = []
        twin_weights: List[float] = []
        has_explicit_weights = False
        for tw in twins:
            pv = tw.get(proj_key)
            if pv is None:
                continue
            f_pv = float(pv)
            if math.isnan(f_pv) or math.isinf(f_pv):
                continue
            projected_closes.append(f_pv)
            raw_w = tw.get("weight")
            if raw_w is not None:
                try:
                    fw = float(raw_w)
                    if not math.isnan(fw) and not math.isinf(fw) and fw >= 0.0:
                        twin_weights.append(fw)
                        has_explicit_weights = True
                    else:
                        twin_weights.append(1.0)
                except (TypeError, ValueError):
                    twin_weights.append(1.0)
            else:
                twin_weights.append(1.0)

        n_twins = len(projected_closes)
        eff_twin_weights: Optional[List[float]] = (
            twin_weights if (has_explicit_weights and len(twin_weights) == n_twins and sum(twin_weights) > 1e-12) else None
        )
        predicted_dir = str(kalshi_targets.get("predicted_dir") or "UP").upper()
        recommended_side = "NO" if predicted_dir == "DOWN" else "YES"

        # Determine active bankroll & remaining daily exposure for contract sizing
        is_live_mode = str(execution_mode).lower() == "live" and cfg["has_credentials"]
        eff_mode_str = "live" if is_live_mode else "dry_run"
        if is_live_mode and live_balance_usd is not None and live_balance_usd > 0:
            active_bankroll = float(live_balance_usd)
        else:
            paper_sum = self._compute_paper_summary(cfg["paper_bankroll_usd"])
            active_bankroll = paper_sum["available_cash_usd"]

        today_exposure = self._compute_today_exposure_usd(mode=eff_mode_str)
        remaining_daily_exp = max(0.0, cfg["max_daily_exposure_usd"] - today_exposure)

        # Evaluate every real Kalshi market against the Excel twin distribution (using 1/K equal weights when active)
        tp1_price = (kalshi_targets.get("tp1") or {}).get("price")
        tp2_price = (kalshi_targets.get("tp2") or {}).get("price")
        tp3_price = (kalshi_targets.get("tp3") or {}).get("price")
        base_price = float(kalshi_targets.get("base_price") or 0.0)
        base_price_source = str(kalshi_targets.get("base_price_source") or "latest_settled_close")
        eff_step_for_tags = float(kalshi_targets.get("strike_step") or (500.0 if tf == "weekly" else 250.0))

        consensus_meta = kalshi_targets.get("consensus_meta")
        active_consensus_sizing = apply_consensus_sizing_toggle(
            raw_sizing=kalshi_targets.get("consensus_sizing"),
            consensus_sizing_enabled=consensus_sizing_enabled,
            fallback_dir=predicted_dir,
            fallback_consensus_meta=consensus_meta if isinstance(consensus_meta, dict) else None,
        )
        eff_consensus_mult = float(active_consensus_sizing["effective_multiplier"])

        enriched_markets: List[Dict[str, Any]] = []
        raw_norm_markets.sort(key=lambda m: m.get("sort_strike") or 0.0)

        for m in raw_norm_markets:
            yes_wins, no_wins, fair_yes_prob, fair_no_prob = evaluate_strike_on_twins(
                strike_type=m["strike_type"],
                floor_strike=m["floor_strike"],
                cap_strike=m["cap_strike"],
                projected_closes=projected_closes,
                twin_weights=eff_twin_weights,
            )
            fair_yes_cents = round(fair_yes_prob * 100.0, 2)
            fair_no_cents = round(fair_no_prob * 100.0, 2)

            yes_eval = compute_recommended_contracts(
                fair_prob=fair_yes_prob,
                price_cents=m["yes_ask_cents"],
                bankroll_usd=active_bankroll,
                max_order_usd=cfg["max_order_usd"],
                remaining_daily_exposure_usd=remaining_daily_exp,
                is_maker=False,
                consensus_multiplier=eff_consensus_mult,
            )
            no_eval = compute_recommended_contracts(
                fair_prob=fair_no_prob,
                price_cents=m["no_ask_cents"],
                bankroll_usd=active_bankroll,
                max_order_usd=cfg["max_order_usd"],
                remaining_daily_exposure_usd=remaining_daily_exp,
                is_maker=False,
                consensus_multiplier=eff_consensus_mult,
            )

            # Proximity tags to P0 / TP1 / TP2 / TP3 scaled accurately for 5-digit BTC $250/$500 strike spacing
            k_val = float(m["sort_strike"] or 0.0)
            nom_k = normalize_nominal_strike(k_val)
            tags: List[str] = []
            if base_price >= 10000:
                tol_tag = max(135.0, min(eff_step_for_tags * 0.55, 300.0))
            elif base_price >= 500:
                tol_tag = 12.0
            else:
                tol_tag = max(1.0, base_price * 0.004)
            if base_price > 0 and abs(nom_k - base_price) <= tol_tag:
                tags.append("P0")
            if tp1_price is not None and abs(nom_k - float(tp1_price)) <= tol_tag:
                tags.append("TP1")
            if tp2_price is not None and abs(nom_k - float(tp2_price)) <= tol_tag:
                tags.append("TP2")
            if tp3_price is not None and abs(nom_k - float(tp3_price)) <= tol_tag:
                tags.append("TP3")

            sig_eval = yes_eval if recommended_side == "YES" else no_eval
            is_t_strike = is_directional_threshold_market(m)
            yes_ev_met = compute_strategy4_ev_metrics(
                q_model=fair_yes_prob,
                ask_cents=m["yes_ask_cents"],
                contracts=max(1, int(yes_eval.get("recommended_contracts") or 1)),
            )
            no_ev_met = compute_strategy4_ev_metrics(
                q_model=fair_no_prob,
                ask_cents=m["no_ask_cents"],
                contracts=max(1, int(no_eval.get("recommended_contracts") or 1)),
            )
            sig_ask_c = m["yes_ask_cents"] if recommended_side == "YES" else m["no_ask_cents"]
            sig_bid_c = m["yes_bid_cents"] if recommended_side == "YES" else m["no_bid_cents"]
            sig_spread_c = (
                round(max(0.0, float(sig_ask_c) - float(sig_bid_c)), 2)
                if (sig_ask_c is not None and sig_bid_c is not None)
                else None
            )
            sig_ev_val = (
                yes_ev_met["ev_per_dollar"]
                if recommended_side == "YES"
                else no_ev_met["ev_per_dollar"]
            )
            enriched_markets.append(
                {
                    **m,
                    "nominal_strike": nom_k,
                    "is_directional_t_strike": is_t_strike,
                    "total_twins": n_twins,
                    "yes_win_count": yes_wins,
                    "no_win_count": no_wins,
                    "fair_yes_prob": round(fair_yes_prob, 6),
                    "fair_no_prob": round(fair_no_prob, 6),
                    "fair_yes_cents": fair_yes_cents,
                    "fair_no_cents": fair_no_cents,
                    "yes_metrics": yes_eval,
                    "no_metrics": no_eval,
                    "yes_ev_per_dollar": round(yes_ev_met["ev_per_dollar"], 4),
                    "no_ev_per_dollar": round(no_ev_met["ev_per_dollar"], 4),
                    "signal_ev_per_dollar": round(sig_ev_val, 4),
                    "signal_spread_cents": sig_spread_c,
                    "signal_side": recommended_side,
                    "signal_metrics": sig_eval,
                    "fair_value_cents": fair_yes_cents if recommended_side == "YES" else fair_no_cents,
                    "net_edge_cents": sig_eval.get("net_edge_cents"),
                    "raw_quarter_kelly_pct": sig_eval.get("raw_quarter_kelly_pct", 0.0),
                    "adjusted_quarter_kelly_pct": sig_eval.get("adjusted_quarter_kelly_pct", 0.0),
                    "raw_recommended_contracts": sig_eval.get("raw_recommended_contracts", 0),
                    "recommended_contracts": sig_eval.get("recommended_contracts", 0),
                    "tags": tags,
                }
            )

        active_ev_tkr = str((active_event_meta or {}).get("event_ticker") or chosen_event_ticker or "")
        duplicate_guard = self.check_existing_event_position(
            event_ticker=active_ev_tkr,
            mode=eff_mode_str,
        )

        atm_plan = self._select_atm_direct_order(
            markets=enriched_markets,
            predicted_dir=predicted_dir,
            base_price=base_price,
            bankroll_usd=active_bankroll,
            max_order_usd=cfg["max_order_usd"],
            remaining_daily_exposure_usd=remaining_daily_exp,
            consensus_meta=consensus_meta,
            source_mode=source_mode,
            duplicate_event_guard=duplicate_guard,
            max_buy_price_cents=75,
        )

        barbell_plan = self._select_barbell_pair(
            markets=enriched_markets,
            predicted_dir=predicted_dir,
            tp1_price=tp1_price,
            tp3_price=tp3_price,
            bankroll_usd=active_bankroll,
            max_order_usd=cfg["max_order_usd"],
            remaining_daily_exposure_usd=remaining_daily_exp,
            consensus_sizing=active_consensus_sizing,
            consensus_sizing_enabled=consensus_sizing_enabled,
        )

        strategy4_plan = self.select_adaptive_hybrid_strategy4(
            markets=enriched_markets,
            predicted_dir=predicted_dir,
            bankroll_usd=active_bankroll,
            max_order_usd=cfg["max_order_usd"],
            remaining_daily_exposure_usd=remaining_daily_exp,
            max_budget_usd=cfg["max_order_usd"],
            consensus_sizing=active_consensus_sizing,
            smart_sizing_enabled=consensus_sizing_enabled,
            min_net_edge_cents=STRATEGY4_DEFAULT_MIN_NET_EDGE_CENTS,
            min_ev_per_dollar=STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR,
            auto_tp_enabled=False,
        )

        up_twins_cnt = int(kalshi_targets.get("up_twins") or 0)
        down_twins_cnt = int(kalshi_targets.get("down_twins") or 0)
        if isinstance(consensus_meta, dict) and consensus_meta.get("confidence_pct") is not None:
            sig_win_q = max(0.0, min(1.0, float(consensus_meta["confidence_pct"]) / 100.0))
        elif n_twins > 0:
            aligned_twins_cnt = up_twins_cnt if predicted_dir == "UP" else down_twins_cnt
            sig_win_q = max(0.0, min(1.0, float(aligned_twins_cnt) / float(n_twins)))
        else:
            sig_win_q = 0.50

        dual_pullback_plan = self.select_dual_atm_pullback_v1(
            markets=enriched_markets,
            predicted_dir=predicted_dir,
            bankroll_usd=active_bankroll,
            max_order_usd=cfg["max_order_usd"],
            remaining_daily_exposure_usd=remaining_daily_exp,
            max_budget_usd=cfg["max_order_usd"],
            consensus_sizing=active_consensus_sizing,
            smart_sizing_enabled=consensus_sizing_enabled,
            signal_win_prob_q=sig_win_q,
        )

        blocked_tkr_lbl = (blocked_weekly_event or {}).get("event_ticker") or w_series
        hrs_txt = f" ({blocked_hours_remaining:.0f} ساعت مانده به تسویه جمعه ۱۷:۰۰)" if blocked_hours_remaining else ""
        unit_lbl = "هفته" if tf == "weekly" else "روز"
        status_messages = {
            "open_matched": (
                weekly_anchor_note
                if (tf == "weekly" and weekly_anchor_note)
                else f"تابلوی زنده کالشی ({chosen_event_ticker} · 17:00 ET) برای {unit_lbl} هدف {target_date} باز و آماده معامله است."
            ),
            "open_selected": f"تابلوی زنده رویداد انتخابی {chosen_event_ticker} (17:00 ET) باز و فعال است.",
            "settled_matched": (
                weekly_anchor_note
                if (tf == "weekly" and weekly_anchor_note)
                else f"رویداد کالشی {unit_lbl} {target_date} ({chosen_event_ticker} · 17:00 ET) تسویه شده است. برای معامله زنده می‌توانید به تابلوی باز فعلی سوییچ کنید."
            ),
            "settled_selected": f"رویداد انتخابی {chosen_event_ticker} (17:00 ET) تسویه/بسته شده است.",
            "horizon_mismatch_use_weekly": (
                f"قرارداد چندروزه {blocked_tkr_lbl}{hrs_txt} دارای افق هفتگی است و در «حالت روزانه (DAILY — افق ۲۴ ساعته)» "
                f"مطلقاً بازده ۱ روزه روی آن اعمال نمی‌شود. برای معامله دقیق با همزادهای هفتگی، روی دکمه «سوییچ به حالت هفتگی (WEEKLY)» کلیک کنید."
            ),
            "intraday_hourly_filtered": (
                f"قرارداد ساعتی میان‌روزی ({rejected_intraday_ticker}) فیلتر و رد شد؛ موتور بیت‌کوین اکیداً فقط روی قراردادهای تسویه ساعت ۱۷:۰۰ نیویورک (5:00 PM ET / پسوند 17) قفل است."
            ),
            "unlisted_pending": (
                f"برای {unit_lbl} {target_date} هنوز رویداد تسویه ساعت ۱۷:۰۰ نیویورک در سری {w_series if tf == 'weekly' else d_series} باز نشده است؛ "
                f"می‌توانید از نردبان شبیه‌ساز اکسل استفاده کنید یا به تابلوی باز ۱۷:۰۰ فعلی کالشی سوییچ نمایید."
            ),
            "offline": f"عدم دسترسی موقت به تابلوی عمومی کالشی ({board_error})؛ نردبان شبیه‌ساز اکسل کاملاً فعال است.",
        }

        return {
            "timeframe": tf,
            "source_mode": str(source_mode or "auto").lower(),
            "target_date": target_date,
            "daily_series": d_series,
            "weekly_series": w_series,
            "settlement_hour_filter": "17:00 ET",
            "filtered_intraday_events_count": len(filtered_intraday_events),
            "weekly_anchor_note": weekly_anchor_note,
            "market_board_status": market_board_status,
            "market_board_message": status_messages.get(market_board_status, ""),
            "suggest_switch_timeframe": "weekly" if market_board_status == "horizon_mismatch_use_weekly" else None,
            "blocked_weekly_event": blocked_weekly_event,
            "board_error": board_error,
            "active_event": active_event_meta,
            "open_events": open_events,
            "implied_spot_price": implied_spot_price,
            "implied_spot_event": implied_spot_event,
            "reanchored_to_implied_spot": reanchored_to_implied_spot,
            "predicted_dir": predicted_dir,
            "recommended_side": recommended_side,
            "scaling_mode": scaling_mode,
            "base_price": base_price,
            "base_price_source": base_price_source,
            "consensus_meta": consensus_meta,
            "consensus_sizing_enabled": bool(consensus_sizing_enabled),
            "consensus_sizing": active_consensus_sizing,
            "duplicate_event_guard": duplicate_guard,
            "updated_kalshi_targets": kalshi_targets if reanchored_to_implied_spot else None,
            "total_twins": n_twins,
            "up_twins": up_twins_cnt,
            "down_twins": down_twins_cnt,
            "signal_win_prob_q": round(sig_win_q, 4),
            "sizing_context": {
                "mode": eff_mode_str,
                "bankroll_usd": round(active_bankroll, 2),
                "max_order_usd": cfg["max_order_usd"],
                "effective_max_order_usd": round(cfg["max_order_usd"] * eff_consensus_mult, 2),
                "consensus_sizing_enabled": bool(consensus_sizing_enabled),
                "consensus_multiplier": eff_consensus_mult,
                "max_daily_exposure_usd": cfg["max_daily_exposure_usd"],
                "today_exposure_usd": round(today_exposure, 2),
                "remaining_daily_exposure_usd": round(remaining_daily_exp, 2),
            },
            "markets": enriched_markets,
            "atm_recommendation": atm_plan,
            "barbell_recommendation": barbell_plan,
            "strategy4_recommendation": strategy4_plan,
            "dual_pullback_recommendation": dual_pullback_plan,
            "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    def check_existing_event_position(
        self,
        event_ticker: str,
        mode: str = "dry_run",
    ) -> Dict[str, Any]:
        """
        Duplicate Position Guard (`محافظ ضد بت تکراری`):
        Detect any active open position or resting BUY order on the same `event_ticker`
        in either `dry_run` (`kalshi_paper_trades.json`) or `live` (tracked + synced live blotter).
        """
        ev_clean = extract_event_ticker_from_market_ticker(event_ticker)
        clean_mode = "live" if str(mode or "dry_run").strip().lower() == "live" else "dry_run"
        if not ev_clean:
            return {
                "has_existing_position": False,
                "event_ticker": "",
                "mode": clean_mode,
                "existing_count": 0,
                "existing_items": [],
                "warning_message": None,
            }

        existing_items: List[Dict[str, Any]] = []
        if clean_mode == "dry_run":
            trades = self._load_paper_trades()
            sold_by_ticker: Dict[str, int] = {}
            for tr in trades:
                if tr.get("status") in ("open", "resting") and str(tr.get("action") or "").lower() == "sell":
                    tkr_s = str(tr.get("ticker") or "").strip().upper()
                    sold_by_ticker[tkr_s] = sold_by_ticker.get(tkr_s, 0) + int(tr.get("count") or 0)

            for tr in trades:
                st = str(tr.get("status") or "").lower()
                act = str(tr.get("action") or "buy").lower()
                if st not in ("open", "resting") or act != "buy":
                    continue
                tkr = str(tr.get("ticker") or "").strip().upper()
                tr_ev = extract_event_ticker_from_market_ticker(str(tr.get("event_ticker") or tkr))
                if tr_ev != ev_clean:
                    continue
                cnt = int(tr.get("count") or 0)
                if st == "open" and sold_by_ticker.get(tkr, 0) >= cnt:
                    sold_by_ticker[tkr] -= cnt
                    continue
                existing_items.append(
                    {
                        "source": "paper_trade",
                        "order_id": str(tr.get("order_id") or ""),
                        "ticker": tkr,
                        "event_ticker": tr_ev,
                        "side": str(tr.get("side") or "YES"),
                        "count": cnt,
                        "price_cents": tr.get("price_cents"),
                        "status": st,
                    }
                )
        else:
            seen_keys: set[str] = set()
            with self._lock:
                active_live = list(self._live_active_orders.values())
                synced_pos = list(self._last_live_positions)
                synced_ord = list(self._last_live_resting_orders)

            for ao in active_live:
                if extract_event_ticker_from_market_ticker(str(ao.get("event_ticker") or ao.get("ticker") or "")) == ev_clean:
                    oid = str(ao.get("order_id") or ao.get("ticker") or "")
                    seen_keys.add(oid)
                    existing_items.append(
                        {
                            "source": "live_session_order",
                            "order_id": str(ao.get("order_id") or ""),
                            "ticker": str(ao.get("ticker") or ""),
                            "event_ticker": ev_clean,
                            "side": str(ao.get("side") or "YES"),
                            "count": int(ao.get("count") or 0),
                            "price_cents": ao.get("price_cents"),
                            "status": str(ao.get("status") or "open"),
                        }
                    )

            for mp in synced_pos:
                tkr = str(mp.get("ticker") or "").strip().upper()
                if extract_event_ticker_from_market_ticker(tkr) == ev_clean and int(mp.get("contracts") or 0) > 0:
                    if tkr not in seen_keys and not any(it.get("ticker") == tkr for it in existing_items):
                        existing_items.append(
                            {
                                "source": "live_position",
                                "order_id": "",
                                "ticker": tkr,
                                "event_ticker": ev_clean,
                                "side": str(mp.get("side") or "YES"),
                                "count": int(mp.get("contracts") or 0),
                                "price_cents": None,
                                "status": "open",
                            }
                        )

            for ro in synced_ord:
                tkr = str(ro.get("ticker") or "").strip().upper()
                act = str(ro.get("action") or "buy").lower()
                oid = str(ro.get("order_id") or "")
                if (
                    act == "buy"
                    and int(ro.get("remaining_count") or 0) > 0
                    and extract_event_ticker_from_market_ticker(tkr) == ev_clean
                    and oid not in seen_keys
                ):
                    existing_items.append(
                        {
                            "source": "live_resting_order",
                            "order_id": oid,
                            "ticker": tkr,
                            "event_ticker": ev_clean,
                            "side": str(ro.get("side") or "YES"),
                            "count": int(ro.get("remaining_count") or 0),
                            "price_cents": ro.get("price_cents"),
                            "status": "resting",
                        }
                    )

        has_dup = len(existing_items) > 0
        warn_msg: Optional[str] = None
        if has_dup:
            first_it = existing_items[0]
            mode_lbl = "زنده (LIVE)" if clean_mode == "live" else "کاغذی (Dry-Run)"
            warn_msg = (
                f"محافظ ضد بت تکراری: روی رویداد {ev_clean} در حالت {mode_lbl} از قبل پوزیشن/سفارش باز وجود دارد "
                f"({first_it['count']}× {first_it['side']} روی {first_it['ticker']}). برای جلوگیری از بت تکراری، ارسال سفارش جدید مسدود است."
            )

        return {
            "has_existing_position": has_dup,
            "event_ticker": ev_clean,
            "mode": clean_mode,
            "existing_count": len(existing_items),
            "existing_items": existing_items,
            "warning_message": warn_msg,
        }

    @staticmethod
    def _select_atm_direct_order(
        markets: List[Dict[str, Any]],
        predicted_dir: str,
        base_price: float,
        bankroll_usd: float,
        max_order_usd: float,
        remaining_daily_exposure_usd: float,
        consensus_meta: Optional[Dict[str, Any]] = None,
        source_mode: str = "auto",
        duplicate_event_guard: Optional[Dict[str, Any]] = None,
        max_buy_price_cents: int = 75,
    ) -> Dict[str, Any]:
        """
        Simple 1-Order ATM Hold-to-17:00 Selector (`تک‌سفارش مستقیم هم‌تراز قیمت پایه`):
          - Selects ONLY 1 liquid strike & 1 atomic order closest to `$P_0$` with positive fee-adjusted Net Edge
            and buy price cap `<= max_buy_price_cents` (default `75¢` to protect Risk/Reward):
              * `UP` consensus: `BUY YES` on closest strike `nominal_strike <= P0`
              * `DOWN` consensus: `BUY NO` on closest strike `nominal_strike >= P0`
          - 2-Tier Fixed Sizing:
              * Unanimous (`3/3`, `2/2`, `1/1`, or manual): `100%` of `max_order_usd` (including Taker fee)
              * Majority (`2/3` or `1/2` split): `50%` of `max_order_usd` (including Taker fee)
          - Default `auto_tp_cents = None` (`Hold to 17:00 ET Cash Settlement`, zero resting sell orders).
          - Default `lock_3of3_default = True` (`قفل ورود فقط در توافق کامل ۳ از ۳ ★`).
        """
        clean_dir = "DOWN" if str(predicted_dir or "UP").upper() == "DOWN" else "UP"
        side = "NO" if clean_dir == "DOWN" else "YES"
        clean_source = str(source_mode or "auto").strip().lower()

        if clean_source == "manual" or not isinstance(consensus_meta, dict):
            agree_cnt = 1
            total_eval = 1
            is_unanimous = True
            is_full_3of3 = False
        else:
            agree_cnt = int(consensus_meta.get("agree_count") or 1)
            total_eval = int(consensus_meta.get("total_evaluated") or 1)
            is_unanimous = bool(consensus_meta.get("is_unanimous", agree_cnt == total_eval))
            is_full_3of3 = bool(consensus_meta.get("is_full_3of3", total_eval == 3 and agree_cnt == 3))

        if is_unanimous:
            budget_mult = 1.0
            sizing_tier = "full_100pct"
            sizing_tier_label = (
                f"توافق کامل ({agree_cnt} از {total_eval}) ➔ ۱۰۰٪ بودجه پایه"
                if clean_source != "manual"
                else "فیلتر دستی ➔ ۱۰۰٪ بودجه پایه"
            )
        else:
            budget_mult = 0.5
            sizing_tier = "majority_50pct"
            sizing_tier_label = f"اکثریت ({agree_cnt} از {total_eval}) ➔ ۵۰٪ بودجه پایه"

        locked_by_3of3 = bool(clean_source != "manual" and not is_full_3of3)
        if not locked_by_3of3:
            lock_reason = None
        elif total_eval < 3:
            lock_reason = (
                f"قفل «توافق کامل ۳ از ۳ ★» روشن است و فعلاً {total_eval} فرمول مرجع فعال است "
                f"(اسلات‌های کشف ۱ و ۲ را پر کنید یا تیک قفل ۳ از ۳ را برای معامله با {agree_cnt} از {total_eval} بردارید)."
            )
        else:
            lock_reason = (
                f"توافق فعلی {agree_cnt} از {total_eval} (اکثریت · سایز ۵۰٪) است و قفل «فقط توافق کامل ۳ از ۳ ★» روشن است "
                f"(با برداشتن تیک قفل می‌توانید ورود ۵۰٪ را اجرا کنید)."
            )

        hard_cap_usd = max(0.0, min(float(max_order_usd), float(remaining_daily_exposure_usd), float(bankroll_usd)))
        tier_budget_usd = round(float(max_order_usd) * budget_mult, 2)
        price_cap_c = max(1, min(99, int(max_buy_price_cents)))

        base_empty = {
            "available": False,
            "strategy": "ATM_DIRECT_1700_HOLD_TO_SETTLEMENT",
            "strategy_label": "تک‌سفارش مستقیم ATM · نگهداری تا تسویه ۱۷:۰۰ نیویورک",
            "side": side,
            "predicted_dir": clean_dir,
            "base_price": round(float(base_price or 0.0), 2),
            "max_buy_price_cents": price_cap_c,
            "auto_tp_cents": None,
            "auto_tp_enabled": False,
            "hold_to_settlement": True,
            "sizing_tier": sizing_tier,
            "sizing_tier_label": sizing_tier_label,
            "budget_multiplier": budget_mult,
            "tier_budget_usd": tier_budget_usd,
            "source_mode": clean_source,
            "consensus_agree_count": agree_cnt,
            "consensus_total_evaluated": total_eval,
            "is_unanimous": is_unanimous,
            "is_full_3of3": is_full_3of3,
            "lock_3of3_default": True,
            "locked_by_3of3": locked_by_3of3,
            "lock_3of3_reason": lock_reason,
            "duplicate_event_guard": duplicate_event_guard,
        }

        if not markets or base_price <= 0:
            return {
                **base_empty,
                "reason": "هیچ استرایک فعالی روی تابلوی ساعت ۱۷:۰۰ نیویورک برای انتخاب ATM یافت نشد.",
            }

        # Prefer threshold strikes (`greater` / `greater_or_equal`), falling back to all tradable strikes only if none exist
        threshold_mkts = [
            m for m in markets if str(m.get("strike_type") or "greater").lower() in ("greater", "greater_or_equal")
        ]
        pool_mkts = threshold_mkts if threshold_mkts else markets

        atm_candidates: List[Dict[str, Any]] = []
        for m in pool_mkts:
            if not m.get("is_tradable"):
                continue
            ask_raw = m.get("yes_ask_cents") if side == "YES" else m.get("no_ask_cents")
            bid_raw = m.get("yes_bid_cents") if side == "YES" else m.get("no_bid_cents")
            if ask_raw is None:
                continue
            p_cents = int(round(float(ask_raw)))
            if p_cents < 1 or p_cents > price_cap_c:
                continue

            nom_k = float(m.get("nominal_strike") or normalize_nominal_strike(m.get("sort_strike")))
            if nom_k <= 0:
                continue

            # Directional ATM alignment:
            #   UP   -> BUY YES on closest strike below or equal to P0 (`nominal_strike <= P0`)
            #   DOWN -> BUY NO  on closest strike above or equal to P0 (`nominal_strike >= P0`)
            if clean_dir == "UP" and nom_k > base_price + 1e-6:
                continue
            if clean_dir == "DOWN" and nom_k < base_price - 1e-6:
                continue

            fair_p = float(m["fair_yes_prob"] if side == "YES" else m["fair_no_prob"])
            fair_c = float(m["fair_yes_cents"] if side == "YES" else m["fair_no_cents"])

            cnt_active, fee_active, cost_active = compute_fixed_budget_contracts(
                price_cents=p_cents,
                budget_usd=tier_budget_usd,
                hard_cap_usd=hard_cap_usd,
                is_maker=False,
            )
            if cnt_active < 1:
                continue

            sized_eval = compute_fee_adjusted_edge_and_kelly(
                fair_prob=fair_p,
                price_cents=p_cents,
                contracts=cnt_active,
                is_maker=False,
            )
            if not sized_eval["is_positive_net_edge"] or sized_eval["net_edge_cents"] <= 0.0:
                continue

            cnt_100, fee_100, cost_100 = compute_fixed_budget_contracts(
                price_cents=p_cents,
                budget_usd=float(max_order_usd),
                hard_cap_usd=hard_cap_usd,
                is_maker=False,
            )
            cnt_50, fee_50, cost_50 = compute_fixed_budget_contracts(
                price_cents=p_cents,
                budget_usd=round(float(max_order_usd) * 0.5, 2),
                hard_cap_usd=hard_cap_usd,
                is_maker=False,
            )

            spread_c = (
                round(max(0.0, float(ask_raw) - float(bid_raw)), 2)
                if bid_raw is not None
                else 0.0
            )
            dist_p0 = abs(nom_k - base_price)

            atm_candidates.append(
                {
                    "market": m,
                    "nominal_strike": nom_k,
                    "dist_p0": dist_p0,
                    "spread_cents": spread_c,
                    "price_cents": p_cents,
                    "fair_prob": fair_p,
                    "fair_cents": fair_c,
                    "sized_eval": sized_eval,
                    "contracts": cnt_active,
                    "fee_dollars": fee_active,
                    "total_cost_usd": cost_active,
                    "contracts_100pct": cnt_100,
                    "cost_100pct_usd": cost_100,
                    "fee_100pct_usd": fee_100,
                    "contracts_50pct": cnt_50,
                    "cost_50pct_usd": cost_50,
                    "fee_50pct_usd": fee_50,
                }
            )

        if not atm_candidates:
            dir_cond_lbl = "زیر یا هم‌سطح P0" if clean_dir == "UP" else "بالا یا هم‌سطح P0"
            return {
                **base_empty,
                "reason": (
                    f"در حال حاضر استرایک نقدشونده‌ای ({dir_cond_lbl}) با قیمت خرید حداکثر {price_cap_c}¢ "
                    f"و برتری خالص مثبت (+Net Edge پس از کارمزد) یافت نشد."
                ),
            }

        # Filter out illiquid wide-spread (>45¢) books when at least one tight liquid candidate exists
        liquid_tight = [c for c in atm_candidates if c["spread_cents"] <= 45.0]
        final_pool = liquid_tight if liquid_tight else atm_candidates

        # Closest strike to P0 first; tie-break by tighter spread, then higher net edge
        best = min(
            final_pool,
            key=lambda c: (
                round(c["dist_p0"], 4),
                round(c["spread_cents"], 2),
                -c["sized_eval"]["net_edge_cents"],
            ),
        )
        bm = best["market"]
        cnt = best["contracts"]
        cost_usd = best["total_cost_usd"]

        return {
            **base_empty,
            "available": True,
            "reason": None,
            "ticker": bm["ticker"],
            "event_ticker": bm["event_ticker"],
            "strike_type": bm["strike_type"],
            "strike_display": bm["strike_display"],
            "floor_strike": bm["floor_strike"],
            "cap_strike": bm["cap_strike"],
            "nominal_strike": best["nominal_strike"],
            "distance_from_p0": round(best["dist_p0"], 2),
            "offset_from_p0": round(best["nominal_strike"] - base_price, 2),
            "price_cents": best["price_cents"],
            "fair_cents": best["fair_cents"],
            "fair_prob": round(best["fair_prob"], 6),
            "gross_edge_cents": best["sized_eval"]["gross_edge_cents"],
            "net_edge_cents": best["sized_eval"]["net_edge_cents"],
            "quarter_kelly_pct": best["sized_eval"]["quarter_kelly_pct"],
            "spread_cents": best["spread_cents"],
            "contracts": cnt,
            "fee_dollars": best["fee_dollars"],
            "total_cost_usd": cost_usd,
            "max_payout_usd": round(float(cnt), 2),
            "max_profit_usd": round(float(cnt) - cost_usd, 2),
            "contracts_100pct": best["contracts_100pct"],
            "cost_100pct_usd": best["cost_100pct_usd"],
            "fee_100pct_usd": best["fee_100pct_usd"],
            "contracts_50pct": best["contracts_50pct"],
            "cost_50pct_usd": best["cost_50pct_usd"],
            "fee_50pct_usd": best["fee_50pct_usd"],
            "win_twins": bm["yes_win_count"] if side == "YES" else bm["no_win_count"],
            "total_twins": bm["total_twins"],
        }

    @staticmethod
    def _select_barbell_pair(
        markets: List[Dict[str, Any]],
        predicted_dir: str,
        tp1_price: Optional[float],
        tp3_price: Optional[float],
        bankroll_usd: float,
        max_order_usd: float,
        remaining_daily_exposure_usd: float,
        consensus_sizing: Optional[Dict[str, Any]] = None,
        consensus_sizing_enabled: bool = True,
    ) -> Dict[str, Any]:
        """
        Consensus-Scaled Dynamic Barbell Strike Selector (`70/30`, `80/20`, `85/15`, or `100/0`)
        on real open Kalshi markets in `predicted_dir` (`YES` for `UP`, `NO` for `DOWN`) strictly requiring `net_edge_cents > 0`.
        Default `auto_tp_cents` is `None` (`Hold to 17:00 ET Settlement`), with `suggested_auto_tp_cents` available if manually enabled.
        """
        side = "NO" if predicted_dir == "DOWN" else "YES"
        cs = apply_consensus_sizing_toggle(
            consensus_sizing,
            consensus_sizing_enabled=consensus_sizing_enabled,
            fallback_dir=predicted_dir,
        )
        eff_mult = float(cs["effective_multiplier"])
        raw_mult = float(cs["multiplier"])
        eff_anchor_pct = int(cs["anchor_weight_pct"])
        eff_sniper_pct = int(cs["sniper_weight_pct"])
        raw_anchor_pct = int(cs["raw_anchor_weight_pct"])
        raw_sniper_pct = int(cs["raw_sniper_weight_pct"])
        eff_max_budget = round(float(max_order_usd) * eff_mult, 2)

        barbell_meta: Dict[str, Any] = {
            "consensus_sizing_enabled": bool(consensus_sizing_enabled),
            "consensus_tier": cs["tier"],
            "consensus_multiplier": raw_mult,
            "effective_multiplier": eff_mult,
            "consensus_badge_text": cs["badge_text"],
            "vote_ratio": cs["vote_ratio"],
            "anchor_weight_pct": eff_anchor_pct,
            "sniper_weight_pct": eff_sniper_pct,
            "raw_anchor_weight_pct": raw_anchor_pct,
            "raw_sniper_weight_pct": raw_sniper_pct,
            "split_label": f"{eff_anchor_pct}/{eff_sniper_pct}",
            "effective_max_budget_usd": eff_max_budget,
        }

        pos_candidates: List[Dict[str, Any]] = []
        for m in markets:
            if not m.get("is_tradable"):
                continue
            met = m["yes_metrics"] if side == "YES" else m["no_metrics"]
            fair_p = m["fair_yes_prob"] if side == "YES" else m["fair_no_prob"]
            fair_c = m["fair_yes_cents"] if side == "YES" else m["fair_no_cents"]
            ask_c = met.get("price_cents")
            net_e = met.get("net_edge_cents")
            if (
                met.get("valid_price")
                and ask_c is not None
                and 1.0 <= ask_c <= 99.0
                and net_e is not None
                and net_e > 0.0
            ):
                pos_candidates.append(
                    {
                        "market": m,
                        "metrics": met,
                        "fair_prob": fair_p,
                        "fair_cents": fair_c,
                        "ask_cents": float(ask_c),
                        "net_edge_cents": float(net_e),
                    }
                )

        if not pos_candidates:
            return {
                **barbell_meta,
                "available": False,
                "side": side,
                "reason": "در حال حاضر هیچ استرایک بازی با برتری خالص مثبت (+Net Edge پس از کارمزد) در این رویداد یافت نشد.",
                "safe_anchor": None,
                "sniper_leg": None,
                "anchor_contracts": 0,
                "sniper_contracts": 0,
                "total_budget_usd": 0.0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
            }

        anchor_band = [c for c in pos_candidates if 0.55 <= c["fair_prob"] <= 0.85]
        anchor_pool = anchor_band if anchor_band else pos_candidates
        if tp1_price is not None:
            anchor_pick = min(
                anchor_pool,
                key=lambda c: (
                    abs(float(c["market"]["sort_strike"] or 0.0) - float(tp1_price)),
                    -c["net_edge_cents"],
                ),
            )
        else:
            anchor_pick = max(anchor_pool, key=lambda c: c["net_edge_cents"])

        remaining_cands = [
            c for c in pos_candidates if c["market"]["ticker"] != anchor_pick["market"]["ticker"]
        ]
        cheap_sniper_pool = [c for c in remaining_cands if 5.0 <= c["ask_cents"] <= 35.0]
        if not cheap_sniper_pool:
            cheap_sniper_pool = [
                c for c in remaining_cands if c["ask_cents"] <= anchor_pick["ask_cents"]
            ] or remaining_cands

        sniper_pick: Optional[Dict[str, Any]] = None
        if cheap_sniper_pool:
            if tp3_price is not None:
                sniper_pick = min(
                    cheap_sniper_pool,
                    key=lambda c: (
                        abs(float(c["market"]["sort_strike"] or 0.0) - float(tp3_price)),
                        -(c["net_edge_cents"] / max(1.0, c["ask_cents"])),
                    ),
                )
            else:
                sniper_pick = max(
                    cheap_sniper_pool,
                    key=lambda c: c["net_edge_cents"] / max(1.0, c["ask_cents"]),
                )

        # Use unadjusted raw Quarter-Kelly (`1.0x`) so `eff_mult` is applied exactly once
        raw_qk_anchor = float(
            anchor_pick["metrics"].get("raw_quarter_kelly", anchor_pick["metrics"]["quarter_kelly"])
        )
        raw_qk_sniper = (
            float(sniper_pick["metrics"].get("raw_quarter_kelly", sniper_pick["metrics"]["quarter_kelly"]))
            if sniper_pick
            else 0.0
        )

        has_active_sniper = bool(sniper_pick is not None and eff_sniper_pct > 0)
        eff_anchor_w = (eff_anchor_pct / 100.0) if has_active_sniper else 1.0
        eff_sniper_w = (eff_sniper_pct / 100.0) if has_active_sniper else 0.0

        # Raw 1.00x (70/30) reference basket budget for unadjusted contract comparison
        raw_anchor_w = 0.70 if sniper_pick is not None else 1.0
        raw_sniper_w = 0.30 if sniper_pick is not None else 0.0
        raw_blended_qk = raw_anchor_w * raw_qk_anchor + raw_sniper_w * raw_qk_sniper
        raw_basket_hard_cap = max(
            0.0,
            min(float(max_order_usd), float(remaining_daily_exposure_usd), float(bankroll_usd)),
        )
        raw_total_budget = max(
            0.0,
            min(float(bankroll_usd) * raw_blended_qk, raw_basket_hard_cap),
        )

        # Adjusted consensus-scaled basket budget strictly capped at `max_order_usd * eff_mult <= max_order_usd`
        adj_blended_qk = (eff_anchor_w * raw_qk_anchor + eff_sniper_w * raw_qk_sniper) * eff_mult
        eff_basket_hard_cap = max(
            0.0,
            min(
                float(max_order_usd) * eff_mult,
                float(remaining_daily_exposure_usd),
                float(bankroll_usd),
            ),
        )
        total_barbell_budget = max(
            0.0,
            min(float(bankroll_usd) * adj_blended_qk, eff_basket_hard_cap),
        )

        def _solve_leg_count(
            pick: Optional[Dict[str, Any]],
            target_leg_budget: float,
            hard_remaining_cap: float,
            allow_min_one: bool,
        ) -> int:
            if not pick or hard_remaining_cap <= 0.0:
                return 0
            p_cents = int(round(pick["ask_cents"]))
            p_dollars = round(p_cents / 100.0, 4)
            if p_dollars <= 0.0:
                return 0
            cap = max(0.0, min(target_leg_budget, hard_remaining_cap))
            cnt = int(math.floor(cap / p_dollars)) if cap >= p_dollars else 0
            while cnt > 0:
                fee_chk = compute_kalshi_taker_fee_dollars(cnt, p_dollars)
                if cnt * p_dollars + fee_chk <= cap + 1e-9:
                    break
                cnt -= 1
            if cnt == 0 and allow_min_one:
                fee_one = compute_kalshi_taker_fee_dollars(1, p_dollars)
                if p_dollars + fee_one <= hard_remaining_cap + 1e-9:
                    cnt = 1
            return cnt

        raw_anchor_cnt = _solve_leg_count(
            anchor_pick,
            raw_total_budget * raw_anchor_w,
            raw_basket_hard_cap,
            allow_min_one=True,
        )
        raw_anchor_outlay = (
            round(
                raw_anchor_cnt * round(int(round(anchor_pick["ask_cents"])) / 100.0, 4)
                + compute_kalshi_taker_fee_dollars(
                    raw_anchor_cnt, round(int(round(anchor_pick["ask_cents"])) / 100.0, 4)
                ),
                2,
            )
            if raw_anchor_cnt > 0
            else 0.0
        )
        raw_sniper_cnt = (
            _solve_leg_count(
                sniper_pick,
                raw_total_budget * raw_sniper_w,
                max(0.0, raw_basket_hard_cap - raw_anchor_outlay),
                allow_min_one=True,
            )
            if sniper_pick is not None
            else 0
        )

        def _build_leg(
            pick: Optional[Dict[str, Any]],
            weight: float,
            weight_pct_display: int,
            raw_cnt: int,
            remaining_cap: float,
            role_code: str,
            role_title: str,
        ) -> Optional[Dict[str, Any]]:
            if not pick:
                return None
            p_cents = int(round(pick["ask_cents"]))
            p_dollars = round(p_cents / 100.0, 4)
            unit_eval = compute_fee_adjusted_edge_and_kelly(
                fair_prob=pick["fair_prob"],
                price_cents=p_cents,
                contracts=1,
                is_maker=False,
            )
            if not unit_eval["is_positive_net_edge"]:
                return None

            suggested_tp = min(99, max(p_cents + 1, int(round(pick["fair_cents"]))))
            raw_qk_pct = float(
                pick["metrics"].get("raw_quarter_kelly_pct", unit_eval["quarter_kelly_pct"])
            )
            adj_qk_pct = round(raw_qk_pct * eff_mult, 2)

            if weight_pct_display <= 0 or weight <= 0.0:
                # 100/0 CONTRARIAN defensive mode: Sniper leg explicitly receives 0 contracts
                return {
                    "role": role_code,
                    "role_label": role_title,
                    "weight_pct": 0,
                    "ticker": pick["market"]["ticker"],
                    "event_ticker": pick["market"]["event_ticker"],
                    "strike_type": pick["market"]["strike_type"],
                    "strike_display": pick["market"]["strike_display"],
                    "floor_strike": pick["market"]["floor_strike"],
                    "cap_strike": pick["market"]["cap_strike"],
                    "side": side,
                    "price_cents": p_cents,
                    "fair_cents": pick["fair_cents"],
                    "auto_tp_cents": None,
                    "suggested_auto_tp_cents": suggested_tp,
                    "auto_tp_enabled": False,
                    "contracts": 0,
                    "raw_contracts": raw_cnt,
                    "fee_dollars": 0.0,
                    "total_cost_usd": 0.0,
                    "max_payout_usd": 0.0,
                    "max_profit_usd": 0.0,
                    "net_edge_cents": float(pick["metrics"].get("net_edge_cents", unit_eval["net_edge_cents"])),
                    "raw_quarter_kelly_pct": raw_qk_pct,
                    "adjusted_quarter_kelly_pct": adj_qk_pct,
                    "quarter_kelly_pct": adj_qk_pct,
                    "win_twins": (
                        pick["market"]["yes_win_count"]
                        if side == "YES"
                        else pick["market"]["no_win_count"]
                    ),
                    "total_twins": pick["market"]["total_twins"],
                }

            cnt = _solve_leg_count(
                pick,
                total_barbell_budget * weight,
                remaining_cap,
                allow_min_one=True,
            )
            if cnt <= 0:
                return None
            fee_usd = compute_kalshi_taker_fee_dollars(cnt, p_dollars)
            cost_usd = round(cnt * p_dollars + fee_usd, 2)
            leg_eval = compute_fee_adjusted_edge_and_kelly(
                fair_prob=pick["fair_prob"],
                price_cents=p_cents,
                contracts=cnt,
                is_maker=False,
            )
            if not leg_eval["is_positive_net_edge"] or cost_usd > remaining_cap + 1e-9:
                return None

            return {
                "role": role_code,
                "role_label": role_title,
                "weight_pct": weight_pct_display,
                "ticker": pick["market"]["ticker"],
                "event_ticker": pick["market"]["event_ticker"],
                "strike_type": pick["market"]["strike_type"],
                "strike_display": pick["market"]["strike_display"],
                "floor_strike": pick["market"]["floor_strike"],
                "cap_strike": pick["market"]["cap_strike"],
                "side": side,
                "price_cents": p_cents,
                "fair_cents": pick["fair_cents"],
                "auto_tp_cents": None,
                "suggested_auto_tp_cents": suggested_tp,
                "auto_tp_enabled": False,
                "contracts": cnt,
                "raw_contracts": max(cnt, raw_cnt),
                "fee_dollars": round(fee_usd, 2),
                "total_cost_usd": cost_usd,
                "max_payout_usd": round(float(cnt), 2),
                "max_profit_usd": round(float(cnt) - cost_usd, 2),
                "net_edge_cents": float(pick["metrics"].get("net_edge_cents", leg_eval["net_edge_cents"])),
                "raw_quarter_kelly_pct": raw_qk_pct,
                "adjusted_quarter_kelly_pct": adj_qk_pct,
                "quarter_kelly_pct": adj_qk_pct,
                "win_twins": (
                    pick["market"]["yes_win_count"]
                    if side == "YES"
                    else pick["market"]["no_win_count"]
                ),
                "total_twins": pick["market"]["total_twins"],
            }

        disp_anchor_pct = int(round(eff_anchor_w * 100))
        disp_sniper_pct = int(round(eff_sniper_w * 100))
        anchor_pct_fa = _to_persian_digits(disp_anchor_pct)
        sniper_pct_fa = _to_persian_digits(disp_sniper_pct)

        anchor_leg = _build_leg(
            anchor_pick,
            eff_anchor_w,
            disp_anchor_pct,
            raw_anchor_cnt,
            eff_basket_hard_cap,
            "safe_anchor",
            f"پایه ۱ · لنگر امن ({anchor_pct_fa}٪ · نزدیک TP1)",
        )
        rem_after_anchor = max(
            0.0,
            eff_basket_hard_cap - (float(anchor_leg["total_cost_usd"]) if anchor_leg else 0.0),
        )
        sniper_title = (
            "پایه ۲ · اسنایپر (۰٪ · غیرفعال در حالت دفاعی ۱۰۰/۰)"
            if disp_sniper_pct == 0
            else f"پایه ۲ · اسنایپر ({sniper_pct_fa}٪ · نزدیک TP3)"
        )
        sniper_leg = (
            _build_leg(
                sniper_pick,
                eff_sniper_w,
                disp_sniper_pct,
                raw_sniper_cnt,
                rem_after_anchor,
                "sniper",
                sniper_title,
            )
            if sniper_pick is not None
            else None
        )

        active_legs = [
            lg for lg in [anchor_leg, sniper_leg] if lg is not None and int(lg.get("contracts") or 0) > 0
        ]
        return {
            **barbell_meta,
            "anchor_weight_pct": disp_anchor_pct,
            "sniper_weight_pct": disp_sniper_pct,
            "split_label": f"{disp_anchor_pct}/{disp_sniper_pct}",
            "available": len(active_legs) > 0,
            "side": side,
            "reason": None if len(active_legs) > 0 else "بودجه مجاز برای حداقل ۱ قرارداد باربل کافی نیست.",
            "safe_anchor": anchor_leg,
            "sniper_leg": sniper_leg,
            "anchor_contracts": int(anchor_leg["contracts"]) if anchor_leg else 0,
            "sniper_contracts": int(sniper_leg["contracts"]) if sniper_leg else 0,
            "total_budget_usd": round(total_barbell_budget, 2),
            "total_cost_usd": round(sum(lg["total_cost_usd"] for lg in active_legs), 2),
            "total_fee_usd": round(sum(lg["fee_dollars"] for lg in active_legs), 2),
            "total_max_payout_usd": round(sum(lg["max_payout_usd"] for lg in active_legs), 2),
            "total_max_profit_usd": round(sum(lg["max_profit_usd"] for lg in active_legs), 2),
        }

    @staticmethod
    def select_adaptive_hybrid_strategy4(
        markets: List[Dict[str, Any]],
        predicted_dir: str,
        bankroll_usd: float,
        max_order_usd: float,
        remaining_daily_exposure_usd: float,
        max_budget_usd: Optional[float] = None,
        consensus_sizing: Optional[Dict[str, Any]] = None,
        smart_sizing_enabled: bool = True,
        min_net_edge_cents: float = STRATEGY4_DEFAULT_MIN_NET_EDGE_CENTS,
        min_ev_per_dollar: float = STRATEGY4_DEFAULT_MIN_EV_PER_DOLLAR,
        auto_tp_enabled: bool = True,
        max_spread_cents: float = STRATEGY4_MAX_SPREAD_CENTS,
        tranche_budget_override_usd: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Strategy 4 — Consensus-Adaptive Hybrid + `EV_per_dollar` Quant Ranking + `Free-Roll` Exit:
          1. Directional `T`-strikes ONLY (strictly rejects `B`-bracket / `between` markets).
          2. Hard Ask Clamp `[14¢, 62¢]` (blocks `63¢..99¢` and `< 14¢`) & Spread Filter `ask - bid <= max_spread_cents`.
          3. Post-Taker-Fee gate: BOTH `net_edge_cents >= min_net_edge_cents` (`2.0¢`) AND `ev_per_dollar >= 0.15` (`+15%`),
             ranked inside each bucket by highest `ev_per_dollar`.
          4. Consensus-Adaptive Hybrid buckets:
             - `FULL` / `STRONG` (`3/3`, `5/5`, `4/5`): 3 convex legs `50% [42..62¢] / 30% [26..41¢] / 20% [14..25¢]`
             - `CAUTIOUS` (`2/3`, `3/5`): 2 concentrated legs `75% [42..62¢] / 25% [18..41¢]` (`0.50x` with `smart_sizing_enabled`)
          5. Waterfall Reallocation: unique tickers, proportional weight reallocation on empty buckets,
             fractional dollar remainder routed to primary Leg 1, hard cap `total_cost_usd <= effective_budget_usd <= max_order_usd`.
        """
        clean_dir = "DOWN" if str(predicted_dir or "UP").strip().upper() == "DOWN" else "UP"
        side = "NO" if clean_dir == "DOWN" else "YES"
        eff_max_spread = float(max_spread_cents if max_spread_cents is not None else STRATEGY4_MAX_SPREAD_CENTS)

        cs = apply_consensus_sizing_toggle(
            consensus_sizing,
            consensus_sizing_enabled=smart_sizing_enabled,
            fallback_dir=clean_dir,
        )
        tier = str(cs.get("tier") or "FULL").upper()
        raw_mult = float(cs.get("multiplier") or 1.0)
        eff_mult = float(cs.get("effective_multiplier") or 1.0)

        if tier in ("FULL", "STRONG"):
            layout_mode = "STRONG_3LEG_50_30_20"
            layout_label_fa = "توافق قوی (۳ پله محدب ۵۰/۳۰/۲۰)"
            template_split_label = "50/30/20"
            bucket_templates = [
                {
                    "bucket_index": 1,
                    "role": "anchor_atm",
                    "title_base": "پله ۱ · Anchor ATM",
                    "range_label": "42..62¢",
                    "min_ask": 42,
                    "max_ask": 62,
                    "base_weight": 0.50,
                },
                {
                    "bucket_index": 2,
                    "role": "accelerator",
                    "title_base": "پله ۲ · Accelerator",
                    "range_label": "26..41¢",
                    "min_ask": 26,
                    "max_ask": 41,
                    "base_weight": 0.30,
                },
                {
                    "bucket_index": 3,
                    "role": "convex_runner",
                    "title_base": "پله ۳ · Convex Runner",
                    "range_label": "14..25¢",
                    "min_ask": 14,
                    "max_ask": 25,
                    "base_weight": 0.20,
                },
            ]
        else:
            layout_mode = "CAUTIOUS_2LEG_75_25"
            layout_label_fa = "توافق احتیاطی (۲ پله متمرکز ۷۵/۲۵)"
            template_split_label = "75/25"
            bucket_templates = [
                {
                    "bucket_index": 1,
                    "role": "anchor_atm",
                    "title_base": "پله ۱ · Anchor ATM",
                    "range_label": "42..62¢",
                    "min_ask": 42,
                    "max_ask": 62,
                    "base_weight": 0.75,
                },
                {
                    "bucket_index": 2,
                    "role": "accelerator",
                    "title_base": "پله ۲ · Accelerator",
                    "range_label": "18..41¢",
                    "min_ask": 18,
                    "max_ask": 41,
                    "base_weight": 0.25,
                },
            ]

        req_budget = float(max_budget_usd) if max_budget_usd is not None else float(max_order_usd)
        base_cap_usd = max(0.0, min(req_budget, float(max_order_usd)))
        if tranche_budget_override_usd is not None:
            effective_budget_usd = round(
                max(
                    0.0,
                    min(
                        float(tranche_budget_override_usd),
                        float(max_order_usd),
                        float(remaining_daily_exposure_usd),
                        float(bankroll_usd),
                    ),
                ),
                2,
            )
        else:
            effective_budget_usd = round(
                max(
                    0.0,
                    min(
                        base_cap_usd * eff_mult,
                        float(remaining_daily_exposure_usd),
                        float(bankroll_usd),
                    ),
                ),
                2,
            )
        raw_1x_budget_usd = round(
            max(
                0.0,
                min(
                    base_cap_usd,
                    float(remaining_daily_exposure_usd),
                    float(bankroll_usd),
                ),
            ),
            2,
        )

        rejected_brackets = 0
        rejected_ask_clamp = 0
        rejected_spread = 0
        rejected_ev_or_edge = 0
        screened_pool: List[Dict[str, Any]] = []

        for m in markets or []:
            if not m.get("is_tradable"):
                continue
            if not is_directional_threshold_market(m):
                rejected_brackets += 1
                continue

            raw_ask = m.get("yes_ask_cents") if side == "YES" else m.get("no_ask_cents")
            raw_bid = m.get("yes_bid_cents") if side == "YES" else m.get("no_bid_cents")
            if raw_ask is None:
                continue
            ask_f = float(raw_ask)
            if math.isnan(ask_f) or math.isinf(ask_f):
                continue
            ask_int = int(round(ask_f))
            if (
                ask_f < float(STRATEGY4_MIN_ASK_CENTS) - 1e-9
                or ask_f > float(STRATEGY4_MAX_ASK_CENTS) + 1e-9
                or ask_int < STRATEGY4_MIN_ASK_CENTS
                or ask_int > STRATEGY4_MAX_ASK_CENTS
            ):
                rejected_ask_clamp += 1
                continue

            bid_f = float(raw_bid) if (raw_bid is not None and not math.isnan(float(raw_bid))) else 0.0
            spread_f = round(max(0.0, ask_f - bid_f), 2)
            if raw_bid is None or spread_f > eff_max_spread + 1e-9:
                rejected_spread += 1
                continue

            q_model = float(m["fair_yes_prob"] if side == "YES" else m["fair_no_prob"])
            fair_c = float(m["fair_yes_cents"] if side == "YES" else m["fair_no_cents"])
            screened_pool.append(
                {
                    "market": m,
                    "ask_cents": ask_int,
                    "bid_cents": int(round(bid_f)),
                    "spread_cents": spread_f,
                    "fair_prob": q_model,
                    "fair_cents": fair_c,
                }
            )

        base_meta: Dict[str, Any] = {
            "strategy": "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL",
            "strategy_label": "استراتژی ۴ · هیبرید تطبیقی با قدرت توافق + خروج Free-Roll",
            "layout_mode": layout_mode,
            "layout_label_fa": layout_label_fa,
            "template_split_label": template_split_label,
            "predicted_dir": clean_dir,
            "side": side,
            "consensus_tier": tier,
            "vote_ratio": cs.get("vote_ratio"),
            "consensus_badge_text": cs.get("badge_text"),
            "smart_sizing_enabled": bool(smart_sizing_enabled),
            "consensus_multiplier": round(raw_mult, 2),
            "effective_multiplier": round(eff_mult, 2),
            "ask_clamp_range_cents": [STRATEGY4_MIN_ASK_CENTS, STRATEGY4_MAX_ASK_CENTS],
            "max_spread_cents": round(eff_max_spread, 2),
            "min_net_edge_cents": round(float(min_net_edge_cents), 2),
            "min_ev_per_dollar": round(float(min_ev_per_dollar), 4),
            "effective_budget_usd": effective_budget_usd,
            "max_order_usd": round(float(max_order_usd), 2),
            "filter_diagnostics": {
                "rejected_bracket_count": rejected_brackets,
                "rejected_ask_clamp_count": rejected_ask_clamp,
                "rejected_spread_count": rejected_spread,
                "rejected_ev_or_edge_count": 0,
                "in_clamp_tight_spread_count": len(screened_pool),
            },
        }

        if not screened_pool or effective_budget_usd <= 0.0:
            return {
                **base_meta,
                "available": False,
                "status_code": "WAITING_FOR_EDGE",
                "waterfall_reallocated": False,
                "empty_buckets": [b["role"] for b in bucket_templates],
                "active_split_label": "0",
                "legs": [],
                "safe_anchor": None,
                "sniper_leg": None,
                "runner_leg": None,
                "total_contracts": 0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
                "reason": (
                    f"در بازه مجاز [۱۴¢ تا ۶۲¢] با اسپرد ≤ {eff_max_spread:g}¢ هیچ استرایک T جهت‌داری واجد شرایط یافت نشد "
                    "(وضعیت: WAITING_FOR_EDGE)."
                ),
            }

        used_tickers: set[str] = set()
        surviving_buckets: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
        ev_fail_tickers: set[str] = set()

        for b_tmpl in bucket_templates:
            lo_c = int(b_tmpl["min_ask"])
            hi_c = int(b_tmpl["max_ask"])
            est_slice_usd = max(effective_budget_usd * float(b_tmpl["base_weight"]), lo_c / 100.0)
            bucket_cands: List[Dict[str, Any]] = []

            for cand in screened_pool:
                tkr = str(cand["market"]["ticker"])
                if tkr in used_tickers:
                    continue
                p_c = int(cand["ask_cents"])
                if p_c < lo_c or p_c > hi_c:
                    continue
                c_est, _, _ = compute_fixed_budget_contracts(
                    price_cents=p_c,
                    budget_usd=est_slice_usd,
                    hard_cap_usd=max(effective_budget_usd, est_slice_usd),
                    is_maker=False,
                )
                ev_m = compute_strategy4_ev_metrics(
                    q_model=cand["fair_prob"],
                    ask_cents=p_c,
                    contracts=max(1, c_est),
                )
                if (
                    ev_m["net_edge_cents"] >= float(min_net_edge_cents) - 1e-9
                    and ev_m["ev_per_dollar"] >= float(min_ev_per_dollar) - 1e-9
                ):
                    bucket_cands.append({**cand, **ev_m})
                else:
                    ev_fail_tickers.add(tkr)

            if bucket_cands:
                best_in_bucket = max(
                    bucket_cands,
                    key=lambda x: (
                        round(float(x["ev_per_dollar"]), 6),
                        round(float(x["net_edge_cents"]), 4),
                        -round(float(x["spread_cents"]), 2),
                    ),
                )
                used_tickers.add(str(best_in_bucket["market"]["ticker"]))
                surviving_buckets.append((b_tmpl, best_in_bucket))

        base_meta["filter_diagnostics"]["rejected_ev_or_edge_count"] = len(ev_fail_tickers - used_tickers)

        if not surviving_buckets:
            return {
                **base_meta,
                "available": False,
                "status_code": "WAITING_FOR_EDGE",
                "waterfall_reallocated": False,
                "empty_buckets": [b["role"] for b in bucket_templates],
                "active_split_label": "0",
                "legs": [],
                "safe_anchor": None,
                "sniper_leg": None,
                "runner_leg": None,
                "total_contracts": 0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
                "reason": (
                    f"هیچ استرایکی در بازه [۱۴¢ تا ۶۲¢] به طور هم‌زمان شرط Net Edge ≥ {float(min_net_edge_cents):.1f}¢ "
                    f"و EV/$ ≥ +{float(min_ev_per_dollar) * 100:.0f}% را احراز نکرد (WAITING_FOR_EDGE)."
                ),
            }

        # Waterfall Reallocation: proportional weight normalization + fractional dollar remainder to primary Leg 1
        active_pairs = list(surviving_buckets)
        solved_entries: List[Tuple[Dict[str, Any], Dict[str, Any], float, int, float, float, Dict[str, float]]] = []

        while active_pairs:
            w_sum = sum(float(b["base_weight"]) for b, _ in active_pairs)
            norm_weights = [float(b["base_weight"]) / w_sum for b, _ in active_pairs]

            secondary_solved: List[
                Tuple[Dict[str, Any], Dict[str, Any], float, int, float, float, Dict[str, float]]
            ] = []
            drop_idx: Optional[int] = None
            spent_secondary = 0.0

            for idx in range(1, len(active_pairs)):
                b_obj, pick_obj = active_pairs[idx]
                slice_usd = round(effective_budget_usd * norm_weights[idx], 4)
                rem_cap = max(0.0, round(effective_budget_usd - spent_secondary, 4))
                cnt_i, fee_i, cost_i = compute_fixed_budget_contracts(
                    price_cents=pick_obj["ask_cents"],
                    budget_usd=slice_usd,
                    hard_cap_usd=rem_cap,
                    is_maker=False,
                )
                if cnt_i >= 1:
                    ev_chk = compute_strategy4_ev_metrics(
                        q_model=pick_obj["fair_prob"],
                        ask_cents=pick_obj["ask_cents"],
                        contracts=cnt_i,
                    )
                    if (
                        ev_chk["net_edge_cents"] >= float(min_net_edge_cents) - 1e-9
                        and ev_chk["ev_per_dollar"] >= float(min_ev_per_dollar) - 1e-9
                    ):
                        secondary_solved.append(
                            (b_obj, pick_obj, norm_weights[idx], cnt_i, fee_i, cost_i, ev_chk)
                        )
                        spent_secondary = round(spent_secondary + cost_i, 2)
                    else:
                        drop_idx = idx
                        break
                else:
                    drop_idx = idx
                    break

            if drop_idx is not None:
                active_pairs.pop(drop_idx)
                continue

            b0, pick0 = active_pairs[0]
            rem_for_leg1 = max(0.0, round(effective_budget_usd - spent_secondary, 4))
            cnt_0, fee_0, cost_0 = compute_fixed_budget_contracts(
                price_cents=pick0["ask_cents"],
                budget_usd=rem_for_leg1,
                hard_cap_usd=rem_for_leg1,
                is_maker=False,
            )
            if cnt_0 >= 1:
                ev_chk0 = compute_strategy4_ev_metrics(
                    q_model=pick0["fair_prob"],
                    ask_cents=pick0["ask_cents"],
                    contracts=cnt_0,
                )
                if (
                    ev_chk0["net_edge_cents"] >= float(min_net_edge_cents) - 1e-9
                    and ev_chk0["ev_per_dollar"] >= float(min_ev_per_dollar) - 1e-9
                ):
                    solved_entries = [
                        (b0, pick0, norm_weights[0], cnt_0, fee_0, cost_0, ev_chk0),
                        *secondary_solved,
                    ]
                    break

            active_pairs.pop(0)

        if not solved_entries:
            return {
                **base_meta,
                "available": False,
                "status_code": "WAITING_FOR_EDGE",
                "waterfall_reallocated": False,
                "empty_buckets": [b["role"] for b in bucket_templates],
                "active_split_label": "0",
                "legs": [],
                "safe_anchor": None,
                "sniper_leg": None,
                "runner_leg": None,
                "total_contracts": 0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
                "reason": "بودجه مؤثر مجاز برای خرید حداقل ۱ قرارداد در بازه [۱۴¢ تا ۶۲¢] با حفظ شرط EV/$ ≥ +15% کافی نیست.",
            }

        surviving_roles = {b["role"] for b, *_ in solved_entries}
        empty_buckets = [b["role"] for b in bucket_templates if b["role"] not in surviving_roles]
        waterfall_reallocated = len(solved_entries) < len(bucket_templates)

        prelim_legs: List[Dict[str, Any]] = []
        for b_obj, pick_obj, norm_w, cnt_i, fee_i, cost_i, ev_chk in solved_entries:
            mkt = pick_obj["market"]
            p_cents = int(pick_obj["ask_cents"])
            base_w_pct = int(round(float(b_obj["base_weight"]) * 100))
            norm_w_pct = int(round(norm_w * 100))
            w_fa = _to_persian_digits(norm_w_pct)
            role_lbl = (
                f"{b_obj['title_base']} ({w_fa}٪ بازتوزیع آبشاری · {b_obj['range_label']})"
                if waterfall_reallocated
                else f"{b_obj['title_base']} ({w_fa}٪ · {b_obj['range_label']})"
            )

            raw_1x_cnt, _, _ = compute_fixed_budget_contracts(
                price_cents=p_cents,
                budget_usd=round(raw_1x_budget_usd * norm_w, 4),
                hard_cap_usd=raw_1x_budget_usd,
                is_maker=False,
            )
            met_side = mkt.get("yes_metrics") if side == "YES" else mkt.get("no_metrics")
            raw_qk_pct = float((met_side or {}).get("raw_quarter_kelly_pct") or 0.0)
            adj_qk_pct = round(raw_qk_pct * eff_mult, 2)

            prelim_legs.append(
                {
                    "bucket_index": int(b_obj["bucket_index"]),
                    "role": str(b_obj["role"]),
                    "role_label": role_lbl,
                    "bucket_range_cents": [int(b_obj["min_ask"]), int(b_obj["max_ask"])],
                    "base_weight_pct": base_w_pct,
                    "weight_pct": norm_w_pct,
                    "ticker": str(mkt["ticker"]),
                    "event_ticker": str(mkt["event_ticker"]),
                    "strike_type": str(mkt.get("strike_type") or "greater"),
                    "strike_display": str(mkt["strike_display"]),
                    "floor_strike": mkt.get("floor_strike"),
                    "cap_strike": mkt.get("cap_strike"),
                    "side": side,
                    "price_cents": p_cents,
                    "entry_price_cents": p_cents,
                    "bid_cents": int(pick_obj["bid_cents"]),
                    "spread_cents": float(pick_obj["spread_cents"]),
                    "fair_cents": round(float(pick_obj["fair_cents"]), 2),
                    "fair_prob": round(float(pick_obj["fair_prob"]), 6),
                    "contracts": int(cnt_i),
                    "filled_contracts": int(cnt_i),
                    "raw_contracts": max(int(cnt_i), int(raw_1x_cnt)),
                    "fee_dollars": round(float(fee_i), 2),
                    "total_cost_usd": round(float(cost_i), 2),
                    "max_payout_usd": round(float(cnt_i), 2),
                    "max_profit_usd": round(float(cnt_i) - float(cost_i), 2),
                    "net_edge_cents": round(float(ev_chk["net_edge_cents"]), 2),
                    "ev_per_dollar": round(float(ev_chk["ev_per_dollar"]), 4),
                    "ev_per_dollar_pct": round(float(ev_chk["ev_per_dollar"]) * 100.0, 2),
                    "raw_quarter_kelly_pct": raw_qk_pct,
                    "adjusted_quarter_kelly_pct": adj_qk_pct,
                    "quarter_kelly_pct": adj_qk_pct,
                    "win_twins": int(
                        mkt["yes_win_count"] if side == "YES" else mkt["no_win_count"]
                    ),
                    "total_twins": int(mkt["total_twins"]),
                }
            )

        total_cost_usd = round(sum(lg["total_cost_usd"] for lg in prelim_legs), 2)
        total_fee_usd = round(sum(lg["fee_dollars"] for lg in prelim_legs), 2)
        exit_plans = compute_strategy4_tp_and_freeroll_plan(
            legs=prelim_legs,
            total_filled_basket_cost_usd=total_cost_usd,
            auto_tp_enabled=auto_tp_enabled,
        )

        final_legs: List[Dict[str, Any]] = []
        for lg, ex in zip(prelim_legs, exit_plans):
            final_legs.append(
                {
                    **lg,
                    "exit_strategy": ex["exit_strategy"],
                    "suggested_auto_tp_cents": ex["suggested_auto_tp_cents"],
                    "auto_tp_cents": ex["auto_tp_cents"],
                    "auto_tp_enabled": bool(auto_tp_enabled),
                    "auto_tp_contracts": ex["desired_sell_contracts"],
                    "freeroll_contracts": ex["freeroll_contracts"],
                    "planned_freeroll_contracts": ex["planned_freeroll_contracts"],
                    "runner_contracts": ex["runner_contracts"],
                    "planned_runner_contracts": ex["planned_runner_contracts"],
                    "net_proceeds_per_contract": ex["net_proceeds_per_contract"],
                }
            )

        active_split_label = "/".join(str(lg["weight_pct"]) for lg in final_legs)
        anchor_leg = next((lg for lg in final_legs if lg["role"] == "anchor_atm"), final_legs[0])
        accel_leg = next((lg for lg in final_legs if lg["role"] == "accelerator"), None)
        runner_leg = next((lg for lg in final_legs if lg["role"] == "convex_runner"), None)

        return {
            **base_meta,
            "available": True,
            "status_code": "READY",
            "waterfall_reallocated": waterfall_reallocated,
            "empty_buckets": empty_buckets,
            "active_split_label": active_split_label,
            "legs": final_legs,
            "legs_count": len(final_legs),
            "safe_anchor": anchor_leg,
            "sniper_leg": accel_leg or runner_leg,
            "runner_leg": runner_leg,
            "total_contracts": sum(int(lg["contracts"]) for lg in final_legs),
            "total_freeroll_contracts": sum(int(lg["freeroll_contracts"]) for lg in final_legs),
            "total_runner_contracts": sum(int(lg["runner_contracts"]) for lg in final_legs),
            "total_cost_usd": total_cost_usd,
            "total_fee_usd": total_fee_usd,
            "total_max_payout_usd": round(sum(lg["max_payout_usd"] for lg in final_legs), 2),
            "total_max_profit_usd": round(sum(lg["max_profit_usd"] for lg in final_legs), 2),
            "reason": None,
        }

    @staticmethod
    def select_dual_atm_pullback_v1(
        *,
        markets: Sequence[Dict[str, Any]],
        predicted_dir: str,
        bankroll_usd: float,
        max_order_usd: float,
        remaining_daily_exposure_usd: float,
        max_budget_usd: Optional[float] = None,
        consensus_sizing: Optional[Dict[str, Any]] = None,
        smart_sizing_enabled: bool = True,
        signal_win_prob_q: Optional[float] = None,
        max_spread_cents: float = float(DUAL_V1_MAX_SPREAD_CENTS),
    ) -> Dict[str, Any]:
        """
        DUAL_ATM_PULLBACK_V1 — 2-Position Hold-to-Settlement Strategy (Zero Auto-TP + 11:30 ET Resting Expiry):
          1. Directional `T`-strikes ONLY (rejects all `B`-bracket markets) with valid quotes
             `1 <= side_bid <= side_ask <= 99` and `side_ask - side_bid <= 12¢`.
          2. Leg 1 (`atm_50`): `side_ask_cents` in `[42, 60]` closest to `50¢` (fallback `[38, 64]` ONLY if `[42, 60]` empty;
             strictly forbids `< 38¢` lottery strikes and `> 64¢` expensive strikes). Executed immediately, `hold_to_settlement=True`.
          3. Leg 2 (`pullback_limit`): Always locked to the **1st adjacent safer `T`-strike bracket**
             (`UP` / `BUY YES`: largest `strike_2 < strike_1`, i.e., 1 bracket immediately below `strike_1`;
              `DOWN` / `BUY NO`: smallest `strike_2 > strike_1`, i.e., 1 bracket immediately above `strike_1`)
             satisfying `1 <= side_bid_2 <= side_ask_2 <= 99`, `spread <= 12¢`, and `side_ask_2 > side_ask_1`
             (stepping to the next adjacent safer bracket ONLY if the 1st adjacent bracket lacks liquidity or has spread `> 12¢`),
             priced via Non-Crossing Resting Limit Guard `clamp(min(target, side_bid_2 - 2, side_ask_2 - 3), 35, 48)` (`target = 45¢` for `3/3`, `43¢` for `2/3`),
             resting Maker Limit Buy with `cancel_after_et = "11:30"` and `hold_to_settlement = True`.
          4. Mathematical 3-regime sizing (`60/40` for `3/3` & `q>=0.80`; `round(1-c2,4)/round(1-w1,4)` for `3/3` & `q<0.80`;
             `50/50` on `0.50x` budget for `2/3 CAUTIOUS`) ensuring `cost_1 + committed_cost_2 <= min(B_eff, max_order_usd)`.
        """
        clean_dir = "DOWN" if str(predicted_dir or "UP").strip().upper() == "DOWN" else "UP"
        side = "NO" if clean_dir == "DOWN" else "YES"
        eff_max_spread = float(max_spread_cents if max_spread_cents is not None else DUAL_V1_MAX_SPREAD_CENTS)

        raw_cs_in = consensus_sizing if isinstance(consensus_sizing, dict) else {}
        if (
            str(raw_cs_in.get("tier") or "").strip().upper() == "STRONG"
            and raw_cs_in.get("agree_count") is None
            and raw_cs_in.get("total_members") is None
            and not raw_cs_in.get("vote_ratio")
            and raw_cs_in.get("multiplier") is None
        ):
            raw_cs_in = {**raw_cs_in, "agree_count": 3, "total_members": 3}

        cs = apply_consensus_sizing_toggle(
            raw_cs_in,
            consensus_sizing_enabled=smart_sizing_enabled,
            fallback_dir=clean_dir,
        )
        tier = str(cs.get("tier") or "FULL").upper()
        is_cautious_2of3 = tier not in ("FULL", "STRONG")
        raw_mult = float(cs.get("multiplier") or (0.50 if is_cautious_2of3 else 1.00))
        eff_mult = float(cs.get("effective_multiplier") or (raw_mult if smart_sizing_enabled else 1.00))

        req_budget = float(max_budget_usd) if max_budget_usd is not None else float(max_order_usd)
        base_cap_usd = max(0.0, min(req_budget, float(max_order_usd)))
        b_eff_usd = round(
            max(
                0.0,
                min(
                    base_cap_usd * eff_mult,
                    float(max_order_usd),
                    float(remaining_daily_exposure_usd),
                    float(bankroll_usd),
                ),
            ),
            2,
        )

        rejected_brackets = 0
        rejected_quotes = 0
        rejected_spread = 0
        all_t_strike_values: set[float] = set()
        screened_pool: List[Dict[str, Any]] = []

        for m in markets or []:
            if m.get("is_tradable") is False:
                continue
            if not is_directional_threshold_market(m):
                rejected_brackets += 1
                continue

            raw_strike = m.get("nominal_strike")
            if raw_strike is None:
                raw_strike = m.get("floor_strike")
            if raw_strike is None:
                raw_strike = m.get("sort_strike")
            if raw_strike is None:
                raw_strike = m.get("cap_strike")
            if raw_strike is None:
                tkr_u = str(m.get("ticker") or "").strip().upper()
                if "-T" in tkr_u:
                    try:
                        raw_strike = float(tkr_u.rsplit("-T", 1)[-1])
                    except ValueError:
                        raw_strike = None
            if raw_strike is None:
                rejected_quotes += 1
                continue
            try:
                strike_val = normalize_nominal_strike(float(raw_strike))
            except (TypeError, ValueError):
                rejected_quotes += 1
                continue
            if strike_val <= 0.0:
                rejected_quotes += 1
                continue

            all_t_strike_values.add(strike_val)

            raw_ask = m.get("yes_ask_cents") if side == "YES" else m.get("no_ask_cents")
            raw_bid = m.get("yes_bid_cents") if side == "YES" else m.get("no_bid_cents")
            if raw_ask is None or raw_bid is None:
                rejected_quotes += 1
                continue
            try:
                ask_f = float(raw_ask)
                bid_f = float(raw_bid)
            except (TypeError, ValueError):
                rejected_quotes += 1
                continue
            if math.isnan(ask_f) or math.isinf(ask_f) or math.isnan(bid_f) or math.isinf(bid_f):
                rejected_quotes += 1
                continue

            ask_int = int(round(ask_f))
            bid_int = int(round(bid_f))
            if not (1 <= bid_int <= ask_int <= 99):
                rejected_quotes += 1
                continue

            spread_f = round(max(0.0, ask_f - bid_f), 2)
            if (ask_int - bid_int) > eff_max_spread + 1e-9 or spread_f > eff_max_spread + 1e-9:
                rejected_spread += 1
                continue

            q_Key = "fair_yes_prob" if side == "YES" else "fair_no_prob"
            c_Key = "fair_yes_cents" if side == "YES" else "fair_no_cents"
            q_model = float(m[q_Key]) if m.get(q_Key) is not None else 0.50
            fair_c = float(m[c_Key]) if m.get(c_Key) is not None else round(q_model * 100.0, 2)

            screened_pool.append(
                {
                    "market": m,
                    "strike_val": strike_val,
                    "ask_cents": ask_int,
                    "bid_cents": bid_int,
                    "spread_cents": spread_f,
                    "fair_prob": q_model,
                    "fair_cents": fair_c,
                }
            )

        # Deterministically sort valid directional `T`-strikes by strike price (`strike_val`)
        screened_pool.sort(key=lambda c: (float(c["strike_val"]), float(c["spread_cents"])))

        primary_leg1 = [
            c
            for c in screened_pool
            if DUAL_V1_PRIMARY_MIN_ASK_CENTS <= c["ask_cents"] <= DUAL_V1_PRIMARY_MAX_ASK_CENTS
        ]
        fallback_leg1 = [
            c
            for c in screened_pool
            if DUAL_V1_FALLBACK_MIN_ASK_CENTS <= c["ask_cents"] <= DUAL_V1_FALLBACK_MAX_ASK_CENTS
        ]
        rejected_lottery_under_38 = sum(
            1 for c in screened_pool if c["ask_cents"] < DUAL_V1_FALLBACK_MIN_ASK_CENTS
        )
        rejected_expensive_over_64 = sum(
            1 for c in screened_pool if c["ask_cents"] > DUAL_V1_FALLBACK_MAX_ASK_CENTS
        )
        rejected_leg1_clamp = rejected_lottery_under_38 + rejected_expensive_over_64
        leg1_cands = primary_leg1 if primary_leg1 else fallback_leg1
        leg1_band = (
            "PRIMARY_42_60"
            if primary_leg1
            else ("FALLBACK_38_64" if fallback_leg1 else "NONE")
        )

        init_q_val = max(
            0.0,
            min(1.0, float(signal_win_prob_q) if signal_win_prob_q is not None else 0.50),
        )
        strategy_badge_fa = "🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)"
        base_meta: Dict[str, Any] = {
            "strategy": DUAL_V1_STRATEGY_ID,
            "strategy_label": strategy_badge_fa,
            "predicted_dir": clean_dir,
            "side": side,
            "consensus_tier": tier,
            "is_cautious_2of3": is_cautious_2of3,
            "vote_ratio": cs.get("vote_ratio"),
            "consensus_badge_text": cs.get("badge_text"),
            "smart_sizing_enabled": bool(smart_sizing_enabled),
            "consensus_multiplier": round(raw_mult, 2),
            "effective_multiplier": round(eff_mult, 2),
            "effective_budget_usd": b_eff_usd,
            "b_eff_usd": b_eff_usd,
            "signal_win_prob_q": round(init_q_val, 4),
            "max_order_usd": round(float(max_order_usd), 2),
            "max_spread_cents": round(eff_max_spread, 2),
            "leg1_band": leg1_band,
            "cancel_after_et": DUAL_V1_CANCEL_AFTER_ET,
            "auto_tp_enabled": False,
            "hold_to_settlement": True,
            "filter_diagnostics": {
                "rejected_bracket_count": rejected_brackets,
                "rejected_quote_count": rejected_quotes,
                "rejected_spread_count": rejected_spread,
                "rejected_leg1_ask_clamp_count": rejected_leg1_clamp,
                "rejected_lottery_under_38_count": rejected_lottery_under_38,
                "rejected_expensive_over_64_count": rejected_expensive_over_64,
                "valid_t_strike_count": len(screened_pool),
            },
        }

        if not leg1_cands or b_eff_usd <= 0.0:
            return {
                **base_meta,
                "available": False,
                "status_code": "WAITING_FOR_EDGE",
                "regime_label_fa": "توافق ۲ از ۳ احتیاطی (۵۰٪ / ۵۰٪)" if is_cautious_2of3 else "توافق ۳ از ۳ قوی",
                "sizing_regime_label_fa": "توافق ۲ از ۳ احتیاطی (۵۰٪ / ۵۰٪)" if is_cautious_2of3 else "توافق ۳ از ۳ قوی",
                "leg2_band": "NONE",
                "active_split_label": "0",
                "legs": [],
                "legs_count": 0,
                "atm_leg": None,
                "pullback_leg": None,
                "strike_1_val": None,
                "strike_2_val": None,
                "limit_2_cents": None,
                "total_contracts": 0,
                "filled_contracts": 0,
                "reserved_limit_contracts": 0,
                "filled_cost_usd": 0.0,
                "reserved_limit_cost_usd": 0.0,
                "committed_total_cost_usd": 0.0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
                "reason": (
                    f"در بازه ATM مجاز [۴۲¢ تا ۶۰¢] (و پشتیبان [۳۸¢ تا ۶۴¢]) با اسپرد ≤ {eff_max_spread:g}¢ "
                    "هیچ استرایک T جهت‌داری یافت نشد (خرید زیر ۳۸¢ و بالای ۶۴¢ مطلقاً ممنوع است · WAITING_FOR_EDGE)."
                ),
            }

        pick1 = min(
            leg1_cands,
            key=lambda c: (
                abs(int(c["ask_cents"]) - DUAL_V1_TARGET_ATM_CENTS),
                float(c["spread_cents"]),
                -float(c["fair_prob"]),
            ),
        )
        mkt1 = pick1["market"]
        tkr_1 = str(mkt1["ticker"])
        strike_1 = float(pick1["strike_val"])
        ask_1 = int(pick1["ask_cents"])

        target_lim_2 = (
            DUAL_V1_LIMIT_TARGET_CAUTIOUS_CENTS
            if is_cautious_2of3
            else DUAL_V1_LIMIT_TARGET_STRONG_CENTS
        )

        # Always lock Leg 2 on the **1st adjacent safer `T`-strike bracket** sorted by strike price:
        #   - `UP` (`BUY YES`): largest `strike_2 < strike_1` (1st strike immediately below `strike_1`, e.g. $44,750 below $45,000)
        #   - `DOWN` (`BUY NO`): smallest `strike_2 > strike_1` (1st strike immediately above `strike_1`)
        # Steps to the next adjacent safer bracket ONLY if the 1st adjacent bracket lacked liquidity/spread <= 12¢
        # (already excluded from `screened_pool`), failed `side_ask_2 > side_ask_1`, or failed the non-crossing Bid guard.
        if clean_dir == "UP":
            ordered_safer = sorted(
                [
                    c
                    for c in screened_pool
                    if str(c["market"]["ticker"]) != tkr_1 and float(c["strike_val"]) < strike_1 - 1e-6
                ],
                key=lambda c: (-float(c["strike_val"]), float(c["spread_cents"])),
            )
            board_safer_strikes = sorted(
                [sv for sv in all_t_strike_values if sv < strike_1 - 1e-6],
                reverse=True,
            )
        else:
            ordered_safer = sorted(
                [
                    c
                    for c in screened_pool
                    if str(c["market"]["ticker"]) != tkr_1 and float(c["strike_val"]) > strike_1 + 1e-6
                ],
                key=lambda c: (float(c["strike_val"]), float(c["spread_cents"])),
            )
            board_safer_strikes = sorted(
                [sv for sv in all_t_strike_values if sv > strike_1 + 1e-6]
            )

        pick2: Optional[Dict[str, Any]] = None
        limit_2_cents: Optional[int] = None
        leg2_band = "NONE_SINGLE_LEG"
        for cand in ordered_safer:
            if int(cand["ask_cents"]) <= ask_1:
                continue
            cand_lim = compute_dual_pullback_limit_price_cents(
                target_limit_cents=target_lim_2,
                side_bid_2_cents=int(cand["bid_cents"]),
                side_ask_2_cents=int(cand["ask_cents"]),
            )
            if cand_lim < int(cand["bid_cents"]) and cand_lim < int(cand["ask_cents"]):
                pick2 = cand
                limit_2_cents = cand_lim
                is_first_board_adj = bool(
                    board_safer_strikes and abs(float(cand["strike_val"]) - board_safer_strikes[0]) <= 1e-6
                )
                leg2_band = "ADJACENT_1ST" if is_first_board_adj else "ADJACENT_NEXT_LIQUID"
                break
            else:
                leg2_band = "NONE_CROSSING_GUARD"

        eff_q = float(signal_win_prob_q) if signal_win_prob_q is not None else float(pick1["fair_prob"])
        sizing = compute_dual_pullback_v1_sizing(
            b_eff_usd=b_eff_usd,
            ask_1_cents=ask_1,
            limit_2_cents=limit_2_cents,
            signal_win_prob_q=eff_q,
            is_cautious_2of3=is_cautious_2of3,
            max_order_usd=max_order_usd,
        )

        n1 = int(sizing["n1"])
        n2 = int(sizing["n2"])
        if n1 < 1:
            return {
                **base_meta,
                **sizing,
                "regime_label_fa": sizing["sizing_regime_label_fa"],
                "available": False,
                "status_code": "WAITING_FOR_EDGE",
                "leg2_band": leg2_band,
                "active_split_label": "0",
                "legs": [],
                "legs_count": 0,
                "atm_leg": None,
                "pullback_leg": None,
                "strike_1_val": strike_1,
                "strike_2_val": float(pick2["strike_val"]) if pick2 else None,
                "limit_2_cents": limit_2_cents,
                "total_contracts": 0,
                "filled_contracts": 0,
                "reserved_limit_contracts": 0,
                "filled_cost_usd": 0.0,
                "reserved_limit_cost_usd": 0.0,
                "committed_total_cost_usd": 0.0,
                "total_cost_usd": 0.0,
                "total_fee_usd": 0.0,
                "total_max_payout_usd": 0.0,
                "total_max_profit_usd": 0.0,
                "reason": "بودجه مؤثر مجاز برای خرید حداقل ۱ قرارداد ATM در بازه [۳۸¢ تا ۶۴¢] کافی نیست.",
            }

        w1_disp_pct = 100 if n2 == 0 else int(round(float(sizing["w1"]) * 100))
        w2_disp_pct = 0 if n2 == 0 else int(round(float(sizing["w2"]) * 100))
        ev1 = compute_strategy4_ev_metrics(q_model=pick1["fair_prob"], ask_cents=ask_1, contracts=n1)
        met1_side = mkt1.get("yes_metrics") if side == "YES" else mkt1.get("no_metrics")
        raw_qk1 = float((met1_side or {}).get("raw_quarter_kelly_pct") or 0.0)
        adj_qk1 = round(raw_qk1 * eff_mult, 2)
        st_disp_1 = str(mkt1.get("strike_display") or f"> ${strike_1:,.2f}")

        atm_leg: Dict[str, Any] = {
            "bucket_index": 1,
            "role": "atm_50",
            "role_label": f"پله ۱ · ATM فعلی (~۵۰¢ · بدون TP · {_to_persian_digits(w1_disp_pct)}٪)",
            "order_execution_type": "IMMEDIATE_MAKER_FIRST",
            "weight_pct": w1_disp_pct,
            "weight_fraction": 1.0 if n2 == 0 else float(sizing["w1"]),
            "ticker": tkr_1,
            "event_ticker": str(mkt1.get("event_ticker") or extract_event_ticker_from_market_ticker(tkr_1)),
            "strike_type": str(mkt1.get("strike_type") or "greater"),
            "strike_display": st_disp_1,
            "nominal_strike": strike_1,
            "floor_strike": mkt1.get("floor_strike") if mkt1.get("floor_strike") is not None else strike_1,
            "cap_strike": mkt1.get("cap_strike"),
            "side": side,
            "price_cents": ask_1,
            "entry_price_cents": ask_1,
            "current_ask_cents": ask_1,
            "bid_cents": int(pick1["bid_cents"]),
            "spread_cents": float(pick1["spread_cents"]),
            "fair_cents": round(float(pick1["fair_cents"]), 2),
            "fair_prob": round(float(pick1["fair_prob"]), 6),
            "contracts": n1,
            "requested_contracts": n1,
            "filled_contracts": n1,
            "remaining_contracts": 0,
            "raw_contracts": n1,
            "fee_dollars": float(sizing["fee_1_usd"]),
            "total_cost_usd": float(sizing["cost_1_usd"]),
            "reserved_limit_cost_usd": 0.0,
            "committed_cost_usd": float(sizing["cost_1_usd"]),
            "max_payout_usd": round(float(n1), 2),
            "max_profit_usd": round(float(n1) - float(sizing["cost_1_usd"]), 2),
            "net_edge_cents": round(float(ev1["net_edge_cents"]), 2),
            "ev_per_dollar": round(float(ev1["ev_per_dollar"]), 4),
            "raw_quarter_kelly_pct": raw_qk1,
            "adjusted_quarter_kelly_pct": adj_qk1,
            "win_twins": int(mkt1.get("yes_win_count" if side == "YES" else "no_win_count") or 0),
            "total_twins": int(mkt1.get("total_twins") or 0),
            "auto_tp_cents": None,
            "auto_tp_enabled": False,
            "auto_tp_contracts": 0,
            "freeroll_contracts": 0,
            "runner_contracts": n1,
            "hold_to_settlement": True,
            "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
            "order_status": "FILLED",
            "cancel_after_et": None,
        }

        final_legs: List[Dict[str, Any]] = [atm_leg]
        pullback_leg: Optional[Dict[str, Any]] = None

        if pick2 is not None and limit_2_cents is not None and n2 >= 1:
            mkt2 = pick2["market"]
            tkr_2 = str(mkt2["ticker"])
            strike_2 = float(pick2["strike_val"])
            lim_2 = int(limit_2_cents)
            p2_usd = lim_2 / 100.0
            c2_eff = p2_usd + (float(sizing["fee_2_maker_usd"]) / max(1, n2))
            net_edge_2_c = round(100.0 * (float(pick2["fair_prob"]) - c2_eff), 2)
            ev2_per_d = round((float(pick2["fair_prob"]) - c2_eff) / max(0.01, c2_eff), 4)
            met2_side = mkt2.get("yes_metrics") if side == "YES" else mkt2.get("no_metrics")
            raw_qk2 = float((met2_side or {}).get("raw_quarter_kelly_pct") or 0.0)
            adj_qk2 = round(raw_qk2 * eff_mult, 2)
            st_disp_2 = str(mkt2.get("strike_display") or f"> ${strike_2:,.2f}")

            pullback_leg = {
                "bucket_index": 2,
                "role": "pullback_limit",
                "role_label": (
                    f"پله ۲ · لیمیت پولبک صرافی (@ {lim_2}¢ · انقضا ۱۱:۳۰ ET · بدون TP · "
                    f"{_to_persian_digits(w2_disp_pct)}٪)"
                ),
                "order_execution_type": "RESTING_MAKER_LIMIT",
                "weight_pct": w2_disp_pct,
                "weight_fraction": float(sizing["w2"]),
                "ticker": tkr_2,
                "event_ticker": str(mkt2.get("event_ticker") or extract_event_ticker_from_market_ticker(tkr_2)),
                "strike_type": str(mkt2.get("strike_type") or "greater"),
                "strike_display": st_disp_2,
                "nominal_strike": strike_2,
                "floor_strike": mkt2.get("floor_strike") if mkt2.get("floor_strike") is not None else strike_2,
                "cap_strike": mkt2.get("cap_strike"),
                "side": side,
                "price_cents": lim_2,
                "entry_price_cents": lim_2,
                "limit_price_cents": lim_2,
                "target_limit_cents": target_lim_2,
                "current_ask_cents": int(pick2["ask_cents"]),
                "bid_cents": int(pick2["bid_cents"]),
                "spread_cents": float(pick2["spread_cents"]),
                "fair_cents": round(float(pick2["fair_cents"]), 2),
                "fair_prob": round(float(pick2["fair_prob"]), 6),
                "contracts": n2,
                "requested_contracts": n2,
                "filled_contracts": 0,
                "remaining_contracts": n2,
                "raw_contracts": n2,
                "fee_dollars": 0.0,
                "planned_maker_fee_usd": float(sizing["fee_2_maker_usd"]),
                "total_cost_usd": 0.0,
                "reserved_limit_cost_usd": float(sizing["committed_cost_2_usd"]),
                "committed_cost_usd": float(sizing["committed_cost_2_usd"]),
                "max_payout_usd": round(float(n2), 2),
                "max_profit_usd": round(float(n2) - float(sizing["committed_cost_2_usd"]), 2),
                "net_edge_cents": net_edge_2_c,
                "ev_per_dollar": ev2_per_d,
                "raw_quarter_kelly_pct": raw_qk2,
                "adjusted_quarter_kelly_pct": adj_qk2,
                "win_twins": int(mkt2.get("yes_win_count" if side == "YES" else "no_win_count") or 0),
                "total_twins": int(mkt2.get("total_twins") or 0),
                "auto_tp_cents": None,
                "auto_tp_enabled": False,
                "auto_tp_contracts": 0,
                "freeroll_contracts": 0,
                "runner_contracts": n2,
                "hold_to_settlement": True,
                "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                "order_status": "RESTING",
                "cancel_after_et": DUAL_V1_CANCEL_AFTER_ET,
            }
            final_legs.append(pullback_leg)

        filled_cost_usd = float(sizing["cost_1_usd"])
        reserved_cost_usd = float(sizing["committed_cost_2_usd"]) if pullback_leg is not None else 0.0
        committed_total_usd = round(filled_cost_usd + reserved_cost_usd, 2)
        active_split_label = f"{w1_disp_pct}/{w2_disp_pct}" if pullback_leg is not None else "100"

        return {
            **base_meta,
            **sizing,
            "regime_label_fa": sizing["sizing_regime_label_fa"],
            "available": True,
            "status_code": "READY",
            "leg2_band": leg2_band if pullback_leg is not None else "SINGLE_LEG_100",
            "active_split_label": active_split_label,
            "legs": final_legs,
            "legs_count": len(final_legs),
            "atm_leg": atm_leg,
            "pullback_leg": pullback_leg,
            "strike_1_val": strike_1,
            "strike_2_val": float(pullback_leg["nominal_strike"]) if pullback_leg else None,
            "target_limit_2_cents": target_lim_2 if pullback_leg else None,
            "limit_2_cents": int(limit_2_cents) if (pullback_leg and limit_2_cents is not None) else None,
            "total_contracts": n1 + (n2 if pullback_leg else 0),
            "filled_contracts": n1,
            "reserved_limit_contracts": n2 if pullback_leg else 0,
            "filled_cost_usd": filled_cost_usd,
            "reserved_limit_cost_usd": reserved_cost_usd,
            "committed_total_cost_usd": committed_total_usd,
            "total_cost_usd": filled_cost_usd,
            "total_fee_usd": float(sizing["fee_1_usd"]),
            "planned_maker_fee_2_usd": float(sizing["fee_2_maker_usd"]) if pullback_leg else 0.0,
            "total_max_payout_usd": round(float(n1 + (n2 if pullback_leg else 0)), 2),
            "total_max_profit_usd": round(float(n1 + (n2 if pullback_leg else 0)) - committed_total_usd, 2),
            "reason": None,
        }

    # ---- Dry-Run Paper Trading Storage & Automatic Settlement PnL Updater ----
    def _load_paper_trades(self) -> List[Dict[str, Any]]:
        with self._lock:
            if not self.paper_file.exists():
                return []
            try:
                with open(self.paper_file, "r", encoding="utf-8") as f:
                    items = json.load(f)
                return items if isinstance(items, list) else []
            except Exception:
                return []

    def _save_paper_trades(self, items: List[Dict[str, Any]]) -> None:
        with self._lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            tmp = self.paper_file.with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=2)
            os.replace(tmp, self.paper_file)

    def _compute_paper_summary(self, paper_bankroll_usd: float) -> Dict[str, Any]:
        trades = self._load_paper_trades()
        open_exposure = 0.0
        realized_pnl = 0.0
        open_count = 0
        settled_count = 0
        for tr in trades:
            st = tr.get("status")
            if st in ("open", "resting"):
                open_exposure += float(tr.get("total_cost_usd") or 0.0)
                open_count += 1
            elif st == "settled":
                realized_pnl += float(tr.get("pnl_usd") or 0.0)
                settled_count += 1
        available = max(0.0, round(paper_bankroll_usd + realized_pnl - open_exposure, 2))
        equity = round(paper_bankroll_usd + realized_pnl, 2)
        return {
            "starting_bankroll_usd": round(paper_bankroll_usd, 2),
            "available_cash_usd": available,
            "open_exposure_usd": round(open_exposure, 2),
            "realized_pnl_usd": round(realized_pnl, 2),
            "total_equity_usd": equity,
            "open_trades_count": open_count,
            "settled_trades_count": settled_count,
        }

    def _compute_today_exposure_usd(self, mode: str = "dry_run") -> float:
        today_prefix = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        if mode == "dry_run":
            trades = self._load_paper_trades()
            return round(
                sum(
                    float(t.get("total_cost_usd") or 0.0)
                    for t in trades
                    if t.get("status") in ("open", "resting", "settled")
                    and str(t.get("created_at") or "").startswith(today_prefix)
                    and (not t.get("ticker") or is_btc_series_ticker(str(t.get("ticker"))))
                ),
                2,
            )
        return 0.0

    def reconcile_paper_trades_settlement(
        self,
        settled_close_by_date: Optional[Dict[str, float]] = None,
    ) -> List[Dict[str, Any]]:
        """
        Auto-update open Dry-Run paper trades whenever either:
        1) The Excel dataset has a settled `Close_Price` (> 0) for `target_date`, OR
        2) The Kalshi market itself has `status == 'finalized'` / `result in ('yes', 'no')`.
        Unfilled resting pullback limit buys (`is_resting_limit_buy=True`, `status=='resting'`, `filled_count==0`)
        are safely marked `canceled` with `$0.00` cost/loss when the market finalizes.
        """
        trades = self._load_paper_trades()
        if not trades:
            return []
        changed = False
        settled_map = settled_close_by_date or {}

        for tr in trades:
            if tr.get("status") not in ("open", "resting"):
                continue
            if tr.get("action") == "sell":
                continue

            t_date = str(tr.get("target_date") or "")
            won_yes: Optional[bool] = None
            settle_source: Optional[str] = None
            settle_price_val: Optional[float] = None

            if t_date and t_date in settled_map and settled_map[t_date] > 0:
                settle_price_val = round(float(settled_map[t_date]), 2)
                st_type = str(tr.get("strike_type") or "greater").lower()
                fl = tr.get("floor_strike")
                cp = tr.get("cap_strike")
                if st_type in ("greater", "greater_or_equal", "less", "less_or_equal", "between") and (
                    fl is not None or cp is not None
                ):
                    yw, _, _, _ = evaluate_strike_on_twins(
                        strike_type=st_type,
                        floor_strike=float(fl) if fl is not None else None,
                        cap_strike=float(cp) if cp is not None else None,
                        projected_closes=[settle_price_val],
                    )
                    won_yes = bool(yw == 1)
                    settle_source = f"excel_close:{settle_price_val}"

            if won_yes is None:
                # Lightweight cached check if Kalshi market finalized
                tkr = str(tr.get("ticker") or "")
                if tkr:
                    try:
                        m_raw = self._cached_public_get(
                            cache_key=f"mkt_single:{tkr}",
                            endpoint_path=f"/markets/{tkr}",
                        )
                        m_obj = m_raw.get("market") or m_raw
                        res_str = str(m_obj.get("result") or "").lower()
                        if res_str in ("yes", "no"):
                            won_yes = res_str == "yes"
                            exp_v = m_obj.get("expiration_value")
                            settle_source = f"kalshi_finalized:{exp_v or res_str}"
                    except Exception:
                        pass

            if won_yes is not None:
                if tr.get("is_resting_limit_buy") and tr.get("status") == "resting" and int(tr.get("filled_count") or 0) == 0:
                    tr["status"] = "canceled"
                    tr["outcome"] = "EXPIRED_CANCELED"
                    tr["payout_usd"] = 0.0
                    tr["pnl_usd"] = 0.0
                    tr["settled_source"] = settle_source
                    tr["canceled_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                    changed = True
                    continue
                side = str(tr.get("side") or "YES").upper()
                cnt = int(tr.get("filled_count") or tr.get("count") or 0)
                cost = float(tr.get("total_cost_usd") or 0.0)
                user_won = (won_yes and side == "YES") or ((not won_yes) and side == "NO")
                payout = round(float(cnt) if user_won else 0.0, 2)
                pnl = round(payout - cost, 2)
                tr["status"] = "settled"
                tr["outcome"] = "WIN" if user_won else "LOSS"
                tr["payout_usd"] = payout
                tr["pnl_usd"] = pnl
                tr["settled_source"] = settle_source
                tr["settled_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
                changed = True

        if changed:
            self._save_paper_trades(trades)
        return list(reversed(trades))

    # ---- Live Portfolio (Balance, Unsettled Positions, Resting Orders) + Paper Blotter ----
    def fetch_live_balance(self) -> Dict[str, Any]:
        raw = self._request_kalshi("GET", "/portfolio/balance", authenticated=True)
        if raw.get("balance_dollars") is not None:
            bal_d = float(raw["balance_dollars"])
        else:
            bal_d = float(raw.get("balance") or 0.0) / 100.0

        if raw.get("portfolio_value_dollars") is not None:
            pv_d = float(raw["portfolio_value_dollars"])
        else:
            pv_d = float(raw.get("portfolio_value") or 0.0) / 100.0

        return {
            "balance_dollars": round(bal_d, 2),
            "portfolio_value_dollars": round(pv_d, 2),
            "total_equity_dollars": round(bal_d + pv_d, 2),
            "updated_ts": raw.get("updated_ts"),
        }

    def fetch_portfolio_blotter(
        self,
        settled_close_by_date: Optional[Dict[str, float]] = None,
        gold_series_prefixes: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """
        Return unified portfolio view (`GET /api/kalshi/portfolio`):
        - Live Kalshi balance, unsettled BTC positions (`GET /portfolio/positions?limit=100&settlement_status=unsettled`),
          and BTC resting orders (`GET /portfolio/orders?status=resting`) when API key is connected.
        - Strict Shared-Account Isolation: excludes foreign Gold (`KXGOLDD`, `KXGOLDW`, `gfp-*`) and
          Silver (`KXSILVERD`, `KXSILVERW`, `sfp-*`) positions/orders on shared Kalshi accounts.
        """
        cfg = self._resolve_credentials_and_settings()
        paper_trades = self.reconcile_paper_trades_settlement(settled_close_by_date=settled_close_by_date)
        paper_summary = self._compute_paper_summary(cfg["paper_bankroll_usd"])
        prefixes = [p.upper() for p in (gold_series_prefixes or ["KXBTCD", "KXBTCW", "KXBTC"]) if p]

        live_connected = cfg["has_credentials"]
        live_error: Optional[str] = None
        balance: Optional[Dict[str, Any]] = None
        positions: List[Dict[str, Any]] = []
        gold_positions_count = 0
        resting_orders: List[Dict[str, Any]] = []

        if live_connected:
            try:
                balance = self.fetch_live_balance()
                pos_raw = self._request_kalshi(
                    "GET",
                    "/portfolio/positions",
                    params={"limit": 100, "settlement_status": "unsettled"},
                    authenticated=True,
                )
                for mp in pos_raw.get("market_positions") or []:
                    tkr = str(mp.get("ticker") or "")
                    if not is_btc_series_ticker(tkr, extra_allowed_prefixes=prefixes):
                        continue
                    pos_qty = parse_fp_number(mp, "position_fp", "position")
                    if abs(pos_qty) < 1e-6:
                        continue
                    side = "YES" if pos_qty > 0 else "NO"
                    abs_qty = abs(pos_qty)
                    exp_usd = parse_fp_number(mp, "market_exposure_dollars", "market_exposure")
                    if "market_exposure_dollars" not in mp and "market_exposure" in mp:
                        exp_usd = round(exp_usd / 100.0, 2)
                    realized_usd = parse_fp_number(mp, "realized_pnl_dollars", "realized_pnl")
                    if "realized_pnl_dollars" not in mp and "realized_pnl" in mp:
                        realized_usd = round(realized_usd / 100.0, 2)
                    fees_usd = parse_fp_number(mp, "fees_paid_dollars", "fees_paid")
                    if "fees_paid_dollars" not in mp and "fees_paid" in mp:
                        fees_usd = round(fees_usd / 100.0, 2)

                    is_btc = is_btc_series_ticker(tkr, extra_allowed_prefixes=prefixes)
                    if is_btc:
                        gold_positions_count += 1
                    positions.append(
                        {
                            "ticker": tkr,
                            "side": side,
                            "contracts": int(round(abs_qty)),
                            "position_fp": pos_qty,
                            "market_exposure_dollars": round(exp_usd, 2),
                            "realized_pnl_dollars": round(realized_usd, 2),
                            "fees_paid_dollars": round(fees_usd, 2),
                            "is_gold": is_btc,
                            "is_btc": is_btc,
                            "last_updated_ts": mp.get("last_updated_ts"),
                        }
                    )

                ord_raw = self._request_kalshi(
                    "GET",
                    "/portfolio/orders",
                    params={"status": "resting", "limit": 100},
                    authenticated=True,
                )
                for od in ord_raw.get("orders") or []:
                    tkr = str(od.get("ticker") or "")
                    cid_str = str(od.get("client_order_id") or "")
                    if not is_btc_series_ticker(tkr, extra_allowed_prefixes=prefixes):
                        continue
                    if is_forbidden_foreign_client_order_id(cid_str):
                        continue
                    yes_p = parse_kalshi_price_to_cents(od, "yes_price_dollars", "yes_price")
                    no_p = parse_kalshi_price_to_cents(od, "no_price_dollars", "no_price")
                    rem_cnt = parse_fp_number(od, "remaining_count_fp", "remaining_count")
                    fill_cnt = parse_fp_number(od, "fill_count_fp", "fill_count")
                    init_cnt = parse_fp_number(od, "initial_count_fp", "initial_count") or (
                        rem_cnt + fill_cnt
                    )
                    side_str = str(od.get("outcome_side") or od.get("side") or "yes").upper()
                    act_str = str(od.get("action") or "buy").lower()
                    disp_price = yes_p if side_str == "YES" else (no_p if no_p is not None else (100.0 - (yes_p or 0.0)))
                    resting_orders.append(
                        {
                            "order_id": str(od.get("order_id") or ""),
                            "client_order_id": cid_str,
                            "ticker": tkr,
                            "side": side_str,
                            "action": act_str,
                            "book_side": str(od.get("book_side") or ""),
                            "price_cents": disp_price,
                            "yes_price_cents": yes_p,
                            "no_price_cents": no_p,
                            "remaining_count": int(round(rem_cnt)),
                            "fill_count": int(round(fill_cnt)),
                            "initial_count": int(round(init_cnt)),
                            "status": str(od.get("status") or "resting"),
                            "created_time": od.get("created_time"),
                        }
                    )
                with self._lock:
                    self._last_live_positions = list(positions)
                    self._last_live_resting_orders = list(resting_orders)
            except Exception as exc:
                live_error = str(exc)

        return {
            "connected": live_connected,
            "env": cfg["env"],
            "live_error": live_error,
            "balance": balance,
            "positions": positions,
            "gold_positions_count": gold_positions_count,
            "btc_positions_count": gold_positions_count,
            "resting_orders": resting_orders,
            "paper_summary": paper_summary,
            "paper_trades": paper_trades[:100],
        }

    # ---- Order Execution (Dry-Run First Safety Lock + Live V2 Order + 3/3 Lock + Duplicate Guard + Cancel) ----
    def place_order(
        self,
        mode: str,  # 'dry_run' | 'live'
        ticker: str,
        side: str,  # 'YES' | 'NO'
        action: str = "buy",  # 'buy' | 'sell'
        count: int = 1,
        price_cents: int = 50,
        time_in_force: str = "good_till_canceled",
        confirm_live: bool = False,
        auto_tp_cents: Optional[int] = None,
        target_date: Optional[str] = None,
        strike_type: Optional[str] = None,
        floor_strike: Optional[float] = None,
        cap_strike: Optional[float] = None,
        fair_cents: Optional[float] = None,
        predicted_dir: Optional[str] = None,
        total_twins: Optional[int] = None,
        win_twins: Optional[int] = None,
        barbell_leg: Optional[str] = None,
        require_3of3_lock: bool = False,
        consensus_agree_count: Optional[int] = None,
        consensus_total_evaluated: Optional[int] = None,
        prevent_duplicate_event: bool = True,
        _allow_same_event_basket: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute a single order in either `dry_run` (default safety lock, zero requests sent to Kalshi)
        or `live` (requires `confirm_live == True`, enforces `max_order_usd`, posts V2 payload to
        `POST /trade-api/v2/portfolio/events/orders`).
        - Default `auto_tp_cents = None` (`Hold to 17:00 ET Settlement`, zero resting sell orders).
        - Enforces optional `require_3of3_lock` (`قفل ورود فقط در توافق کامل ۳ از ۳ ★`).
        - Enforces `Duplicate Position Guard` on `event_ticker` before submitting BUY orders.
        """
        assert_btc_ticker_isolation(ticker)
        cfg = self._resolve_credentials_and_settings()
        clean_mode = (mode or "dry_run").strip().lower()
        if clean_mode not in ("dry_run", "live"):
            raise ValueError("حالت اجرا باید 'dry_run' یا 'live' باشد.")

        clean_side = (side or "YES").strip().upper()
        clean_action = (action or "buy").strip().lower()
        c_int = int(count)
        p_int = int(round(float(price_cents)))
        ev_ticker = extract_event_ticker_from_market_ticker(ticker)

        # Validate & construct exact V2 payload upfront (verifies 1..99¢, count>=1, bid/ask conversion)
        v2_payload = build_v2_event_order_payload(
            ticker=ticker,
            action=clean_action,
            outcome=clean_side,
            count=c_int,
            price_cents=p_int,
            time_in_force=time_in_force,
        )

        price_dollars = round(p_int / 100.0, 4)
        est_fee = (
            compute_kalshi_taker_fee_dollars(c_int, price_dollars)
            if clean_action == "buy"
            else compute_kalshi_maker_fee_dollars(c_int, price_dollars)
        )
        total_cost_usd = round(c_int * price_dollars + est_fee, 2) if clean_action == "buy" else 0.0

        # Enforce 3/3 Lock, Duplicate Position Guard, and Risk Caps on BUY orders
        if clean_action == "buy":
            if require_3of3_lock:
                ag_val = int(consensus_agree_count or 0)
                tot_val = int(consensus_total_evaluated or 0)
                if tot_val != 3 or ag_val != 3:
                    raise ValueError(
                        f"قفل «فقط توافق کامل ۳ از ۳ ★» فعال است (توافق فعلی: {ag_val} از {tot_val}). "
                        f"برای ارسال سفارش در این وضعیت، ابتدا تیک قفل ۳ از ۳ را باز کنید."
                    )

            if prevent_duplicate_event and not _allow_same_event_basket and ev_ticker:
                dup_chk = self.check_existing_event_position(event_ticker=ev_ticker, mode=clean_mode)
                if dup_chk["has_existing_position"]:
                    raise ValueError(
                        dup_chk["warning_message"]
                        or f"روی رویداد {ev_ticker} از قبل پوزیشن یا سفارش باز وجود دارد (محافظ ضد بت تکراری)."
                    )

            if total_cost_usd > cfg["max_order_usd"] + 1e-9:
                raise ValueError(
                    f"مبلغ سفارش (${total_cost_usd:.2f} با کارمزد) از سقف مجاز هر سفارش (${cfg['max_order_usd']:.2f}) بیشتر است."
                )
            today_exp = self._compute_today_exposure_usd(mode=clean_mode)
            if today_exp + total_cost_usd > cfg["max_daily_exposure_usd"] + 1e-9:
                raise ValueError(
                    f"مجموع ریسک روزانه (${today_exp + total_cost_usd:.2f}) از سقف روزانه (${cfg['max_daily_exposure_usd']:.2f}) عبور می‌کند."
                )

        auto_tp_clean: Optional[int] = None
        if auto_tp_cents is not None and clean_action == "buy":
            tp_i = int(round(float(auto_tp_cents)))
            if tp_i <= p_int or tp_i > 99:
                raise ValueError(f"حد سود خودکار (Auto-TP = {tp_i}¢) باید بزرگ‌تر از قیمت خرید ({p_int}¢) و حداکثر ۹۹ سنت باشد.")
            auto_tp_clean = tp_i

        # ---- Branch A: DRY-RUN Paper Execution (Zero External Order Sent) ----
        if clean_mode == "dry_run":
            ob_snap: Optional[Dict[str, Any]] = None
            paper_status = "open"
            exec_price_cents = p_int
            try:
                ob_snap = self.fetch_orderbook(ticker)
                best_ask = (
                    ob_snap.get("best_yes_ask_cents")
                    if clean_side == "YES"
                    else ob_snap.get("best_no_ask_cents")
                )
                if clean_action == "buy" and best_ask is not None:
                    if p_int >= int(round(best_ask)):
                        exec_price_cents = int(round(best_ask))
                        paper_status = "open"
                    else:
                        paper_status = "resting"
            except Exception:
                paper_status = "open"

            exec_p_dollars = round(exec_price_cents / 100.0, 4)
            paper_fee = (
                compute_kalshi_taker_fee_dollars(c_int, exec_p_dollars)
                if paper_status == "open"
                else compute_kalshi_maker_fee_dollars(c_int, exec_p_dollars)
            )
            paper_total_cost = round(c_int * exec_p_dollars + paper_fee, 2) if clean_action == "buy" else 0.0

            fair_prob = (float(fair_cents) / 100.0) if fair_cents is not None else 0.5
            edge_info = compute_fee_adjusted_edge_and_kelly(
                fair_prob=fair_prob,
                price_cents=exec_price_cents,
                contracts=c_int,
                is_maker=(paper_status == "resting"),
            )

            paper_id = f"paper-{uuid.uuid4().hex[:12]}"
            record: Dict[str, Any] = {
                "order_id": paper_id,
                "client_order_id": v2_payload["client_order_id"],
                "mode": "dry_run",
                "ticker": ticker.strip(),
                "event_ticker": ev_ticker,
                "side": clean_side,
                "action": clean_action,
                "count": c_int,
                "requested_price_cents": p_int,
                "price_cents": exec_price_cents,
                "fee_dollars": round(paper_fee, 2),
                "total_cost_usd": paper_total_cost,
                "max_payout_usd": round(float(c_int), 2),
                "auto_tp_cents": auto_tp_clean,
                "hold_to_settlement": auto_tp_clean is None,
                "time_in_force": time_in_force,
                "v2_preview": v2_payload,
                "status": paper_status,
                "outcome": "PENDING",
                "payout_usd": None,
                "pnl_usd": None,
                "target_date": target_date,
                "predicted_dir": predicted_dir,
                "strike_type": strike_type,
                "floor_strike": floor_strike,
                "cap_strike": cap_strike,
                "fair_cents": fair_cents,
                "net_edge_cents": edge_info["net_edge_cents"] if fair_cents is not None else None,
                "total_twins": total_twins,
                "win_twins": win_twins,
                "barbell_leg": barbell_leg,
                "orderbook_best_ask_cents": (
                    ob_snap.get("best_yes_ask_cents")
                    if (ob_snap and clean_side == "YES")
                    else (ob_snap.get("best_no_ask_cents") if ob_snap else None)
                ),
                "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            }
            trades = self._load_paper_trades()
            trades.append(record)
            self._save_paper_trades(trades)

            return {
                "mode": "dry_run",
                "live_sent": False,
                "order": record,
                "auto_tp_order": (
                    build_v2_event_order_payload(
                        ticker=ticker,
                        action="sell",
                        outcome=clean_side,
                        count=c_int,
                        price_cents=auto_tp_clean,
                        time_in_force="good_till_canceled",
                    )
                    if auto_tp_clean is not None
                    else None
                ),
                "message": (
                    f"سفارش کاغذی (Dry-Run) ثبت شد: {clean_action.upper()} {c_int}× {clean_side} "
                    f"روی {ticker} به قیمت {exec_price_cents}¢ (کارمزد واقعی کالشی: ${paper_fee:.2f})."
                ),
            }

        # ---- Branch B: LIVE Kalshi Trade API v2 Execution (`POST /portfolio/events/orders`) ----
        if not confirm_live:
            raise ValueError(
                "برای ارسال سفارش واقعی (LIVE) به صرافی کالشی، پرچم تایید صریح `confirm_live: true` الزامی است."
            )
        if not cfg["has_credentials"]:
            raise PermissionError("کلید API کالشی متصل نیست. ابتدا کلید معتبر را در تنظیمات حساب ثبت کنید.")

        live_resp = self._request_kalshi(
            method="POST",
            endpoint_path="/portfolio/events/orders",
            json_body=v2_payload,
            authenticated=True,
        )
        ord_body = live_resp.get("order") if isinstance(live_resp.get("order"), dict) else live_resp
        order_id = str(ord_body.get("order_id") or "")
        fill_count_int = int(round(float(ord_body.get("fill_count") or 0)))
        rem_count_int = int(round(float(ord_body.get("remaining_count") or 0)))

        with self._lock:
            if clean_action == "buy" and (fill_count_int > 0 or rem_count_int > 0):
                track_key = order_id or f"live-{uuid.uuid4().hex[:10]}"
                self._live_active_orders[track_key] = {
                    "order_id": track_key,
                    "ticker": ticker.strip().upper(),
                    "event_ticker": ev_ticker,
                    "side": clean_side,
                    "action": "buy",
                    "count": fill_count_int + rem_count_int,
                    "price_cents": p_int,
                    "status": "resting" if rem_count_int > 0 and fill_count_int == 0 else "open",
                }
            elif clean_action == "sell" and fill_count_int > 0:
                tkr_up = ticker.strip().upper()
                for k_ord in list(self._live_active_orders.keys()):
                    if self._live_active_orders[k_ord].get("ticker") == tkr_up:
                        self._live_active_orders.pop(k_ord, None)

        auto_tp_result: Optional[Dict[str, Any]] = None
        auto_tp_error: Optional[str] = None
        if auto_tp_clean is not None and fill_count_int > 0:
            tp_payload = build_v2_event_order_payload(
                ticker=ticker,
                action="sell",
                outcome=clean_side,
                count=fill_count_int,
                price_cents=auto_tp_clean,
                time_in_force="good_till_canceled",
            )
            try:
                tp_resp = self._request_kalshi(
                    method="POST",
                    endpoint_path="/portfolio/events/orders",
                    json_body=tp_payload,
                    authenticated=True,
                )
                auto_tp_result = {
                    "tp_price_cents": auto_tp_clean,
                    "filled_contracts_covered": fill_count_int,
                    "v2_payload": tp_payload,
                    "response": tp_resp,
                }
            except Exception as exc:
                auto_tp_error = str(exc)

        return {
            "mode": "live",
            "live_sent": True,
            "order_id": order_id,
            "fill_count": fill_count_int,
            "remaining_count": rem_count_int,
            "v2_payload": v2_payload,
            "kalshi_response": ord_body,
            "auto_tp_order": auto_tp_result,
            "auto_tp_error": auto_tp_error,
            "message": (
                f"سفارش واقعی در کالشی ثبت شد (ID: {order_id[:8]}...): "
                f"پرشده={fill_count_int} | استراحت‌کننده={rem_count_int}"
                + (
                    f" + سفارش حد سود Auto-TP در {auto_tp_clean}¢ ثبت شد."
                    if auto_tp_result
                    else ""
                )
            ),
        }

    def place_barbell_orders(
        self,
        mode: str,
        legs: List[Dict[str, Any]],
        confirm_live: bool = False,
        target_date: Optional[str] = None,
        predicted_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Execute a dynamic Barbell order basket (`70/30`, `80/20`, `85/15`, or `100/0`) in `dry_run` or `live` mode."""
        if not legs:
            raise ValueError("سبد باربل حداقل باید شامل یک پایه سفارش معتبر باشد.")
        active_legs = [lg for lg in legs if int(lg.get("count") or 0) > 0]
        if not active_legs:
            raise ValueError("تعداد قراردادهای فعال در سبد باربل باید بزرگ‌تر از صفر باشد.")
        clean_mode = (mode or "dry_run").strip().lower()
        if clean_mode == "live" and not confirm_live:
            raise ValueError("تایید صریح `confirm_live: true` برای اجرای زنده سبد باربل الزامی است.")

        cfg = self._resolve_credentials_and_settings()
        total_basket_cost = 0.0
        for lg in active_legs:
            c_leg = int(lg["count"])
            p_leg = int(lg["price_cents"])
            if p_leg < 1 or p_leg > 99:
                raise ValueError("قیمت لیمیت هر پایه باربل باید بین 1 تا 99 سنت باشد.")
            p_usd = round(p_leg / 100.0, 4)
            total_basket_cost += round(c_leg * p_usd + compute_kalshi_taker_fee_dollars(c_leg, p_usd), 2)
        if total_basket_cost > float(cfg["max_order_usd"]) + 1e-9:
            raise ValueError(
                f"جمع هزینه کل سبد باربل با کارمزد (${total_basket_cost:.2f}) از سقف مجاز سفارش (${cfg['max_order_usd']:.2f}) بیشتر است."
            )

        results: List[Dict[str, Any]] = []
        for idx, lg in enumerate(active_legs, start=1):
            res = self.place_order(
                mode=clean_mode,
                ticker=str(lg["ticker"]),
                side=str(lg.get("side") or "YES"),
                action="buy",
                count=int(lg["count"]),
                price_cents=int(lg["price_cents"]),
                time_in_force=str(lg.get("time_in_force") or "good_till_canceled"),
                confirm_live=confirm_live,
                auto_tp_cents=int(lg["auto_tp_cents"]) if lg.get("auto_tp_cents") else None,
                target_date=target_date,
                strike_type=lg.get("strike_type"),
                floor_strike=lg.get("floor_strike"),
                cap_strike=lg.get("cap_strike"),
                fair_cents=lg.get("fair_cents"),
                predicted_dir=predicted_dir,
                total_twins=lg.get("total_twins"),
                win_twins=lg.get("win_twins"),
                barbell_leg=str(lg.get("role") or f"leg_{idx}"),
                _allow_same_event_basket=(idx > 1),
            )
            results.append(res)

        return {
            "mode": clean_mode,
            "live_sent": clean_mode == "live",
            "legs_executed": len(results),
            "total_basket_cost_usd": round(total_basket_cost, 2),
            "total_cost_usd": round(total_basket_cost, 2),
            "results": results,
            "message": (
                f"سبد باربل ({len(results)} پایه) در حالت "
                f"{'زنده کالشی (LIVE)' if clean_mode == 'live' else 'معامله کاغذی (DRY-RUN)'} با موفقیت ثبت شد."
            ),
        }

    def cancel_order(
        self,
        order_id: str,
        market_ticker: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Cancel either:
        - A Dry-Run paper order (`order_id.startswith('paper-')`) in `kalshi_paper_trades.json`, OR
        - A live resting Kalshi order via `DELETE /trade-api/v2/portfolio/events/orders/{order_id}?market_ticker={ticker}`
          (signing path WITHOUT `?market_ticker=...` while passing `market_ticker` query param for shard auto-routing).
        """
        oid = (order_id or "").strip()
        if not oid:
            raise ValueError("شناسه سفارش (`order_id`) الزامی است.")

        if oid.startswith("paper-"):
            trades = self._load_paper_trades()
            target = next((t for t in trades if t.get("order_id") == oid), None)
            if not target:
                raise KeyError(f"سفارش کاغذی '{oid}' یافت نشد.")
            if target.get("ticker"):
                assert_btc_ticker_isolation(str(target.get("ticker")))
            if target.get("status") == "settled":
                raise ValueError("این معامله کاغذی قبلاً تسویه شده و قابل لغو نیست.")
            target["status"] = "canceled"
            target["canceled_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
            self._save_paper_trades(trades)
            return {
                "mode": "dry_run",
                "order_id": oid,
                "status": "canceled",
                "message": f"سفارش کاغذی {oid} لغو و بودجه کاغذی آزاد شد.",
            }

        clean_mkt = (market_ticker or "").strip()
        if clean_mkt:
            assert_btc_ticker_isolation(clean_mkt)
        else:
            st_chk = self.fetch_live_order_state(oid)
            if st_chk.get("lookup_ok") and isinstance(st_chk.get("raw_order"), dict):
                raw_od = st_chk["raw_order"]
                live_tkr = str(raw_od.get("ticker") or "").strip()
                live_cid = str(raw_od.get("client_order_id") or "").strip()
                if is_forbidden_foreign_client_order_id(live_cid):
                    raise ValueError(
                        f"ایزولاسیون حساب مشترک کالشی: سفارش '{oid}' دارای پیشوند طلا/نقره ('{live_cid}') است و لغو آن در سرویس بیت‌کوین مسدود شد."
                    )
                if live_tkr:
                    assert_btc_ticker_isolation(live_tkr)
                    clean_mkt = live_tkr

        params: Optional[Dict[str, Any]] = None
        if clean_mkt:
            params = {"market_ticker": clean_mkt}

        resp = self._request_kalshi(
            method="DELETE",
            endpoint_path=f"/portfolio/events/orders/{oid}",
            params=params,
            authenticated=True,
        )
        with self._lock:
            self._live_active_orders.pop(oid, None)
            self._last_live_resting_orders = [
                ro for ro in self._last_live_resting_orders if str(ro.get("order_id") or "") != oid
            ]
        return {
            "mode": "live",
            "order_id": oid,
            "market_ticker": market_ticker,
            "kalshi_response": resp,
            "message": f"سفارش باز کالشی ({oid[:8]}...) با موفقیت لغو شد.",
        }

    # ---- Strategy 4: Live Order Fill Lookup, Resting Sell Count, Maker-First & Fill-Gated Free-Roll Exit ----
    def fetch_live_order_state(
        self,
        order_id: str,
        ticker: str = "",
    ) -> Dict[str, Any]:
        """
        Query authoritative fill & remaining contract count for a live Kalshi order (`GET /portfolio/orders/{order_id}`
        with fallback to `GET /portfolio/orders?ticker={ticker}`).
        """
        oid = (order_id or "").strip()
        if not oid:
            return {
                "lookup_ok": False,
                "order_id": "",
                "status": "unknown",
                "fill_count": 0,
                "remaining_count": 0,
            }

        ord_obj: Optional[Dict[str, Any]] = None
        try:
            raw = self._request_kalshi(
                method="GET",
                endpoint_path=f"/portfolio/orders/{oid}",
                authenticated=True,
            )
            cand = raw.get("order") if isinstance(raw.get("order"), dict) else raw
            if isinstance(cand, dict) and (cand.get("order_id") or "fill_count" in cand or "fill_count_fp" in cand):
                ord_obj = cand
        except Exception:
            ord_obj = None

        if ord_obj is None and ticker and ticker.strip():
            try:
                list_raw = self._request_kalshi(
                    method="GET",
                    endpoint_path="/portfolio/orders",
                    params={"ticker": ticker.strip(), "limit": 100},
                    authenticated=True,
                )
                for od in list_raw.get("orders") or []:
                    if str(od.get("order_id") or "") == oid:
                        ord_obj = od
                        break
            except Exception:
                ord_obj = None

        if ord_obj is None:
            return {
                "lookup_ok": False,
                "order_id": oid,
                "status": "unknown",
                "fill_count": 0,
                "remaining_count": 0,
            }

        fill_cnt = int(round(parse_fp_number(ord_obj, "fill_count_fp", "fill_count")))
        rem_cnt = int(round(parse_fp_number(ord_obj, "remaining_count_fp", "remaining_count")))
        st_str = str(ord_obj.get("status") or ("resting" if rem_cnt > 0 else "executed")).strip().lower()
        return {
            "lookup_ok": True,
            "order_id": oid,
            "status": st_str,
            "fill_count": max(0, fill_cnt),
            "remaining_count": max(0, rem_cnt),
            "raw_order": ord_obj,
        }

    def count_live_resting_sell_contracts(
        self,
        ticker: str,
        side: str,
    ) -> int:
        """
        Count active resting SELL contracts on `ticker` for `side` (`YES` or `NO`) from Kalshi API
        (`GET /portfolio/orders?status=resting&ticker={ticker}`) so Fill-Gated Sell NEVER exceeds
        `filled_count - resting_sell_count`.
        """
        tkr_clean = (ticker or "").strip()
        side_clean = (side or "YES").strip().upper()
        if not tkr_clean:
            return 0
        try:
            ord_raw = self._request_kalshi(
                method="GET",
                endpoint_path="/portfolio/orders",
                params={"status": "resting", "ticker": tkr_clean, "limit": 100},
                authenticated=True,
            )
        except Exception:
            return 0

        resting_sells = 0
        for od in ord_raw.get("orders") or []:
            od_tkr = str(od.get("ticker") or "").strip().upper()
            if od_tkr != tkr_clean.upper():
                continue
            act_str = str(od.get("action") or "").strip().lower()
            od_side = str(od.get("outcome_side") or od.get("side") or "").strip().upper()
            # Note: in V2 event order book representation, if `action` is omitted, `book_side`/`side` may be 'ask'/'bid'
            is_sell = act_str == "sell"
            if not is_sell:
                continue
            if od_side in ("YES", "NO") and od_side != side_clean:
                continue
            rem_cnt = int(round(parse_fp_number(od, "remaining_count_fp", "remaining_count")))
            if rem_cnt > 0:
                resting_sells += rem_cnt
        return resting_sells

    def fetch_live_position_contracts(
        self,
        ticker: str,
        side: str,
    ) -> Optional[int]:
        """
        Query unsettled live Kalshi contract inventory on `ticker` for `side` (`YES` or `NO`)
        via `GET /portfolio/positions?settlement_status=unsettled&ticker={ticker}`.
        Returns `None` if `/portfolio/positions` is unavailable or unpopulated so single-tranche
        fallback (`filled_count - resting_sell_count`) remains lossless, or the exact non-negative
        held contract count so multi-tranche `Free-Roll` checks `kalshi_position_count - resting_sells`.
        """
        tkr_clean = (ticker or "").strip()
        side_clean = (side or "YES").strip().upper()
        if not tkr_clean:
            return None
        try:
            pos_raw = self._request_kalshi(
                method="GET",
                endpoint_path="/portfolio/positions",
                params={"settlement_status": "unsettled", "ticker": tkr_clean, "limit": 100},
                authenticated=True,
            )
        except Exception:
            return None

        if not isinstance(pos_raw, dict) or "market_positions" not in pos_raw:
            return None

        held = 0
        for mp in pos_raw.get("market_positions") or []:
            mp_tkr = str(mp.get("ticker") or "").strip().upper()
            if mp_tkr != tkr_clean.upper():
                continue
            pos_qty = parse_fp_number(mp, "position_fp", "position")
            if abs(pos_qty) < 1e-6:
                continue
            explicit_side = str(mp.get("side") or "").strip().upper()
            mp_side = explicit_side if explicit_side in ("YES", "NO") else ("YES" if pos_qty > 0 else "NO")
            if mp_side == side_clean:
                held += int(round(abs(pos_qty)))
        return max(0, held)

    def _fetch_live_side_ask_bid_cents(
        self,
        ticker: str,
        side: str,
        fallback_ask: Optional[int] = None,
        fallback_bid: Optional[int] = None,
    ) -> Tuple[Optional[int], Optional[int]]:
        clean_side = (side or "YES").strip().upper()
        try:
            ob = self.fetch_orderbook(ticker, force_refresh=True)
            ask_v = ob.get("best_yes_ask_cents") if clean_side == "YES" else ob.get("best_no_ask_cents")
            bid_v = ob.get("best_yes_bid_cents") if clean_side == "YES" else ob.get("best_no_bid_cents")
            if ask_v is not None or bid_v is not None:
                return (
                    int(round(float(ask_v))) if ask_v is not None else fallback_ask,
                    int(round(float(bid_v))) if bid_v is not None else fallback_bid,
                )
        except Exception:
            pass

        try:
            m_raw = self._cached_public_get(
                cache_key=f"mkt_single:{ticker}",
                endpoint_path=f"/markets/{ticker}",
                force_refresh=True,
            )
            m_obj = m_raw.get("market") if isinstance(m_raw.get("market"), dict) else m_raw
            if isinstance(m_obj, dict) and m_obj:
                s_pref = ticker.split("-", 1)[0] if "-" in ticker else ""
                nm = self._normalize_market_dict(m_obj, series_ticker=s_pref)
                ask_v = nm.get("yes_ask_cents") if clean_side == "YES" else nm.get("no_ask_cents")
                bid_v = nm.get("yes_bid_cents") if clean_side == "YES" else nm.get("no_bid_cents")
                return (
                    int(round(float(ask_v))) if ask_v is not None else fallback_ask,
                    int(round(float(bid_v))) if bid_v is not None else fallback_bid,
                )
        except Exception:
            pass

        return fallback_ask, fallback_bid

    def execute_strategy4_basket(
        self,
        *,
        mode: str,
        legs: List[Dict[str, Any]],
        confirm_live: bool = False,
        target_date: Optional[str] = None,
        predicted_dir: Optional[str] = None,
        auto_tp_enabled: bool = True,
        maker_first_enabled: bool = True,
        maker_wait_sec: float = 5.0,
        max_budget_usd: Optional[float] = None,
        attempt_seed: Optional[str] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
        allow_additional_tranche: bool = False,
    ) -> Dict[str, Any]:
        """
        Execute a 1–3 leg Strategy 4 basket with:
          - Hard `[14¢, 62¢]` Ask Clamp & unique ticker enforcement across legs
          - Hard budget cap `sum(cost + fee) <= min(max_budget_usd, max_order_usd)`
          - Safe `Maker-First` entry in `LIVE` (`ask - 1¢` with deterministic `client_order_id`, up to 5s wait,
            Cancel-before-remainder, authoritative `confirmed_filled` re-read, remainder ONLY at `ask <= 62¢`)
          - Fill-Gated Smart `Free-Roll` exit (`confirmed_filled >= 1`, capped by real free inventory
            `kalshi_position_count - resting_sell_count` and `confirmed_filled`,
            Leg 1 sells only `freeroll_sell_count` at `[76..90¢]` leaving `runner_contracts` open to `17:00 ET` `$1.00`,
            Leg 2 protective ceiling at `88..90¢`, Leg 3 Convex Runner ceiling at `92¢`).
        """
        if not legs:
            raise ValueError("سبد استراتژی ۴ حداقل باید شامل یک پله سفارش معتبر باشد.")
        active_legs = [lg for lg in legs if int(lg.get("count") or lg.get("contracts") or 0) > 0]
        if not active_legs:
            raise ValueError("تعداد قراردادهای فعال در سبد استراتژی ۴ باید حداقل ۱ باشد.")

        clean_mode = (mode or "dry_run").strip().lower()
        if clean_mode not in ("dry_run", "live"):
            raise ValueError("حالت اجرا باید 'dry_run' یا 'live' باشد.")
        if clean_mode == "live" and not confirm_live:
            raise ValueError("تایید صریح `confirm_live: true` برای اجرای زنده سبد استراتژی ۴ الزامی است.")

        cfg = self._resolve_credentials_and_settings()
        if clean_mode == "live" and not cfg["has_credentials"]:
            raise PermissionError("کلید API کالشی متصل نیست. ابتدا کلید معتبر را در تنظیمات حساب ثبت کنید.")

        hard_order_cap = float(cfg["max_order_usd"])
        if max_budget_usd is not None:
            hard_order_cap = min(hard_order_cap, float(max_budget_usd))

        seen_tickers: set[str] = set()
        planned_total_cost = 0.0
        for lg in active_legs:
            tkr_chk = str(lg.get("ticker") or "").strip().upper()
            if not tkr_chk:
                raise ValueError("تیکر استرایک در پله استراتژی ۴ خالی است.")
            assert_btc_ticker_isolation(tkr_chk)
            if tkr_chk in seen_tickers:
                raise ValueError(f"تیکر تکراری در سبد استراتژی ۴ مجاز نیست: {tkr_chk}")
            seen_tickers.add(tkr_chk)

            if not is_directional_threshold_market(lg):
                raise ValueError(f"مارکت بازه‌ای B-bracket در استراتژی ۴ مجاز نیست ({tkr_chk})؛ فقط T-strike جهت‌دار مجاز است.")

            c_leg = int(lg.get("count") or lg.get("contracts") or 0)
            p_leg = int(round(float(lg.get("price_cents") or lg.get("entry_price_cents") or 0)))
            if p_leg < STRATEGY4_MIN_ASK_CENTS or p_leg > STRATEGY4_MAX_ASK_CENTS:
                raise ValueError(
                    f"قفل سخت قیمت ورود استراتژی ۴: قیمت خرید {p_leg}¢ روی {tkr_chk} خارج از بازه مجاز [۱۴¢ تا ۶۲¢] است."
                )
            p_usd = round(p_leg / 100.0, 4)
            planned_total_cost = round(
                planned_total_cost + round(c_leg * p_usd + compute_kalshi_taker_fee_dollars(c_leg, p_usd), 2),
                2,
            )

        if planned_total_cost > float(cfg["max_order_usd"]) + 1e-9 or planned_total_cost > hard_order_cap + 1e-9:
            raise ValueError(
                f"جمع هزینه کل سبد استراتژی ۴ با کارمزد (${planned_total_cost:.2f}) از سقف مجاز (${hard_order_cap:.2f}) بیشتر است."
            )

        today_exp = self._compute_today_exposure_usd(mode=clean_mode)
        if today_exp + planned_total_cost > float(cfg["max_daily_exposure_usd"]) + 1e-9:
            raise ValueError(
                f"مجموع ریسک روزانه (${today_exp + planned_total_cost:.2f}) از سقف روزانه (${cfg['max_daily_exposure_usd']:.2f}) عبور می‌کند."
            )

        first_ev_tkr = extract_event_ticker_from_market_ticker(str(active_legs[0]["ticker"]))
        if first_ev_tkr and not allow_additional_tranche:
            dup_chk = self.check_existing_event_position(event_ticker=first_ev_tkr, mode=clean_mode)
            if dup_chk["has_existing_position"]:
                raise ValueError(
                    dup_chk["warning_message"]
                    or f"روی رویداد {first_ev_tkr} از قبل پوزیشن یا سفارش باز وجود دارد (محافظ ضد بت تکراری)."
                )

        # ---- Branch A: DRY-RUN Paper Execution ----
        if clean_mode == "dry_run":
            dry_entries: List[Dict[str, Any]] = []
            for idx, lg in enumerate(active_legs, start=1):
                c_leg = int(lg.get("count") or lg.get("contracts") or 1)
                p_leg = int(round(float(lg.get("price_cents") or lg.get("entry_price_cents") or 50)))
                res = self.place_order(
                    mode="dry_run",
                    ticker=str(lg["ticker"]),
                    side=str(lg.get("side") or "YES"),
                    action="buy",
                    count=c_leg,
                    price_cents=p_leg,
                    time_in_force=str(lg.get("time_in_force") or "good_till_canceled"),
                    confirm_live=False,
                    auto_tp_cents=None,
                    target_date=target_date,
                    strike_type=lg.get("strike_type"),
                    floor_strike=lg.get("floor_strike"),
                    cap_strike=lg.get("cap_strike"),
                    fair_cents=lg.get("fair_cents"),
                    predicted_dir=predicted_dir,
                    total_twins=lg.get("total_twins"),
                    win_twins=lg.get("win_twins"),
                    barbell_leg=str(lg.get("role") or f"leg_{idx}"),
                    _allow_same_event_basket=(allow_additional_tranche or idx > 1),
                )
                ord_rec = res["order"]
                dry_entries.append(
                    {
                        "input_leg": lg,
                        "place_res": res,
                        "role": str(lg.get("role") or f"leg_{idx}"),
                        "entry_price_cents": int(ord_rec["price_cents"]),
                        "fair_cents": float(lg.get("fair_cents") if lg.get("fair_cents") is not None else 50.0),
                        "filled_contracts": c_leg,
                        "filled_cost_usd": float(ord_rec["total_cost_usd"]),
                        "fee_dollars": float(ord_rec["fee_dollars"]),
                    }
                )

            total_filled_cost = round(sum(e["filled_cost_usd"] for e in dry_entries), 2)
            exit_plans = compute_strategy4_tp_and_freeroll_plan(
                legs=dry_entries,
                total_filled_basket_cost_usd=total_filled_cost,
                auto_tp_enabled=auto_tp_enabled,
            )

            # Sync paper trade records on disk with Strategy 4 Free-Roll & TP metadata
            paper_trades = self._load_paper_trades()
            paper_by_id = {str(t.get("order_id")): t for t in paper_trades if t.get("order_id")}
            paper_dirty = False
            results_out: List[Dict[str, Any]] = []

            for entry_item, ex in zip(dry_entries, exit_plans):
                rec = entry_item["place_res"]["order"]
                oid = str(rec["order_id"])
                tp_c = ex["auto_tp_cents"]
                sell_cnt = int(ex["desired_sell_contracts"])
                if oid in paper_by_id:
                    pt = paper_by_id[oid]
                    pt["auto_tp_cents"] = tp_c
                    pt["auto_tp_contracts"] = sell_cnt
                    pt["freeroll_contracts"] = int(ex["freeroll_contracts"])
                    pt["runner_contracts"] = int(ex["runner_contracts"])
                    pt["hold_to_settlement"] = tp_c is None
                    paper_dirty = True
                rec["auto_tp_cents"] = tp_c
                rec["auto_tp_contracts"] = sell_cnt
                rec["freeroll_contracts"] = int(ex["freeroll_contracts"])
                rec["runner_contracts"] = int(ex["runner_contracts"])

                tp_preview = (
                    build_v2_event_order_payload(
                        ticker=str(entry_item["input_leg"]["ticker"]),
                        action="sell",
                        outcome=str(entry_item["input_leg"].get("side") or "YES"),
                        count=sell_cnt,
                        price_cents=int(tp_c),
                        time_in_force="good_till_canceled",
                    )
                    if (tp_c is not None and sell_cnt >= 1)
                    else None
                )
                results_out.append(
                    {
                        **entry_item["place_res"],
                        "entry_mode": "DRY_RUN",
                        "order_id": oid,
                        "fill_count": entry_item["filled_contracts"],
                        "filled_contracts": entry_item["filled_contracts"],
                        "maker_filled_contracts": 0,
                        "taker_filled_contracts": entry_item["filled_contracts"],
                        "avg_entry_price_cents": entry_item["entry_price_cents"],
                        "fee_dollars": round(entry_item["fee_dollars"], 2),
                        "total_cost_usd": round(entry_item["filled_cost_usd"], 2),
                        "auto_tp_cents": tp_c,
                        "auto_tp_contracts": sell_cnt,
                        "freeroll_contracts": int(ex["freeroll_contracts"]),
                        "runner_contracts": int(ex["runner_contracts"]),
                        "exit_strategy": ex["exit_strategy"],
                        "auto_tp_order": tp_preview,
                    }
                )

            if paper_dirty:
                self._save_paper_trades(paper_trades)

            return {
                "mode": "dry_run",
                "live_sent": False,
                "strategy": "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL",
                "legs_executed": len(results_out),
                "total_basket_cost_usd": total_filled_cost,
                "total_cost_usd": total_filled_cost,
                "results": results_out,
                "message": (
                    f"سبد استراتژی ۴ ({len(results_out)} پله · خروج Free-Roll) در حالت معامله کاغذی (DRY-RUN) با موفقیت ثبت شد."
                ),
            }

        # ---- Branch B: LIVE Maker-First Entry + Fill-Gated Free-Roll Exit ----
        wait_fn = sleep_fn if sleep_fn is not None else time.sleep
        wait_budget_sec = max(0.0, min(5.0, float(maker_wait_sec)))
        seed_base = (attempt_seed or f"{target_date or ''}:{first_ev_tkr}:{int(time.time())}").strip()

        live_entries: List[Dict[str, Any]] = []
        spent_live_so_far = 0.0

        for idx, lg in enumerate(active_legs, start=1):
            tkr = str(lg["ticker"]).strip()
            ev_tkr = extract_event_ticker_from_market_ticker(tkr)
            side = str(lg.get("side") or "YES").strip().upper()
            role = str(lg.get("role") or f"leg_{idx}")
            target_cnt = int(lg.get("count") or lg.get("contracts") or 1)
            ask_c = int(round(float(lg.get("price_cents") or lg.get("entry_price_cents") or 50)))
            raw_bid = lg.get("bid_cents")
            if raw_bid is not None:
                bid_c: Optional[int] = int(round(float(raw_bid)))
            else:
                _, bid_c = self._fetch_live_side_ask_bid_cents(tkr, side, fallback_ask=ask_c, fallback_bid=None)

            spread_c = (ask_c - bid_c) if (bid_c is not None and ask_c >= bid_c) else 0
            seed_hex = hashlib.sha256(
                f"{seed_base}:{tkr}:{side}:{role}:{idx}".encode("utf-8")
            ).hexdigest()[:18]
            mk_cid = f"bfp-mk-{seed_hex}"
            tk_cid = f"bfp-tk-{seed_hex}"
            tp_cid = f"bfp-tp-{seed_hex}"

            mk_oid = ""
            tk_oid = ""
            mk_filled = 0
            tk_filled = 0
            tk_rem = 0
            maker_price = max(1, ask_c - 1)
            taker_price = ask_c
            entry_mode = "TAKER"
            taker_skip_note: Optional[str] = None
            raw_order_responses: List[Dict[str, Any]] = []

            use_maker_first = bool(maker_first_enabled and bid_c is not None and spread_c >= 2)

            if use_maker_first:
                mk_payload = build_v2_event_order_payload(
                    ticker=tkr,
                    action="buy",
                    outcome=side,
                    count=target_cnt,
                    price_cents=maker_price,
                    time_in_force="good_till_canceled",
                    client_order_id=mk_cid,
                )
                mk_resp = self._request_kalshi(
                    method="POST",
                    endpoint_path="/portfolio/events/orders",
                    json_body=mk_payload,
                    authenticated=True,
                )
                mk_body = mk_resp.get("order") if isinstance(mk_resp.get("order"), dict) else mk_resp
                raw_order_responses.append(mk_body)
                mk_oid = str(mk_body.get("order_id") or "")
                mk_filled = int(round(parse_fp_number(mk_body, "fill_count_fp", "fill_count")))
                mk_rem = int(round(parse_fp_number(mk_body, "remaining_count_fp", "remaining_count")))

                if mk_filled >= target_cnt:
                    entry_mode = "MAKER_FILLED"
                elif mk_oid:
                    # Wait non-blockingly up to 5.0 seconds polling fill status
                    elapsed = 0.0
                    poll_slice = min(1.0, wait_budget_sec) if wait_budget_sec > 0.0 else 0.0
                    latest_state: Optional[Dict[str, Any]] = None
                    if wait_budget_sec > 0.0 and poll_slice > 0.0:
                        while elapsed + 1e-9 < wait_budget_sec:
                            step_s = min(poll_slice, wait_budget_sec - elapsed)
                            wait_fn(step_s)
                            elapsed += step_s
                            latest_state = self.fetch_live_order_state(mk_oid, tkr)
                            if latest_state["lookup_ok"]:
                                mk_filled = max(mk_filled, int(latest_state["fill_count"]))
                                if mk_filled >= target_cnt or latest_state["status"] in ("executed", "canceled"):
                                    break
                    else:
                        latest_state = self.fetch_live_order_state(mk_oid, tkr)
                        if latest_state["lookup_ok"]:
                            mk_filled = max(mk_filled, int(latest_state["fill_count"]))

                    if mk_filled >= target_cnt:
                        entry_mode = "MAKER_FILLED"
                    else:
                        # Anti-Twin-Order Lock:
                        # 1) Cancel resting Maker order FIRST
                        cancel_succeeded = False
                        try:
                            self.cancel_order(mk_oid, market_ticker=tkr)
                            cancel_succeeded = True
                        except Exception as cancel_exc:
                            # May raise 400/404 if order just finished executing; verified below via re-read
                            err_l = str(cancel_exc).lower()
                            if "404" in err_l or "400" in err_l or "not found" in err_l or "executed" in err_l or "canceled" in err_l:
                                cancel_succeeded = True

                        # 2) Re-query authoritative `confirmed_filled` from Kalshi API AFTER cancel
                        after_cancel_st = self.fetch_live_order_state(mk_oid, tkr)
                        if after_cancel_st["lookup_ok"]:
                            mk_filled = max(mk_filled, int(after_cancel_st["fill_count"]))

                        maker_safely_closed = bool(
                            after_cancel_st["lookup_ok"]
                            and (
                                after_cancel_st["remaining_count"] == 0
                                or after_cancel_st["status"] in ("canceled", "executed")
                            )
                        ) or (cancel_succeeded and not after_cancel_st["lookup_ok"] and mk_rem == 0)

                        unfilled = max(0, target_cnt - mk_filled)
                        if unfilled == 0:
                            entry_mode = "MAKER_FILLED"
                        elif not maker_safely_closed:
                            # Strictly refuse to send a second order if resting maker cancel could not be confirmed!
                            entry_mode = "MAKER_PARTIAL_LOCKED"
                            taker_skip_note = "عدم تایید لغو کامل سفارش Maker؛ برای جلوگیری از سفارش دوقلو سفارش تکمیلی ارسال نشد."
                        else:
                            # 3) Check live ask <= 62¢ and remaining budget cap before sending remainder order
                            live_ask_now, _ = self._fetch_live_side_ask_bid_cents(
                                tkr, side, fallback_ask=ask_c, fallback_bid=bid_c
                            )
                            eff_tk_ask = int(live_ask_now) if live_ask_now is not None else ask_c
                            if eff_tk_ask < STRATEGY4_MIN_ASK_CENTS or eff_tk_ask > STRATEGY4_MAX_ASK_CENTS:
                                entry_mode = "MAKER_PARTIAL_CLAMPED" if mk_filled > 0 else "SKIPPED_ASK_CLAMP"
                                taker_skip_note = (
                                    f"قیمت Ask لحظه‌ای ({eff_tk_ask}¢) از سقف ۶۲¢ عبور کرد؛ مانده {unfilled} قرارداد ارسال نشد."
                                )
                            else:
                                mk_cost_so_far = (
                                    round(
                                        mk_filled * (maker_price / 100.0)
                                        + compute_kalshi_maker_fee_dollars(mk_filled, maker_price / 100.0),
                                        2,
                                    )
                                    if mk_filled > 0
                                    else 0.0
                                )
                                rem_budget_cap = max(0.0, round(hard_order_cap - spent_live_so_far - mk_cost_so_far, 4))
                                max_affordable_rem, _, _ = compute_fixed_budget_contracts(
                                    price_cents=eff_tk_ask,
                                    budget_usd=rem_budget_cap,
                                    hard_cap_usd=rem_budget_cap,
                                    is_maker=False,
                                )
                                send_rem_cnt = min(unfilled, max_affordable_rem)
                                if send_rem_cnt >= 1:
                                    taker_price = eff_tk_ask
                                    tk_payload = build_v2_event_order_payload(
                                        ticker=tkr,
                                        action="buy",
                                        outcome=side,
                                        count=send_rem_cnt,
                                        price_cents=taker_price,
                                        time_in_force="good_till_canceled",
                                        client_order_id=tk_cid,
                                    )
                                    tk_resp = self._request_kalshi(
                                        method="POST",
                                        endpoint_path="/portfolio/events/orders",
                                        json_body=tk_payload,
                                        authenticated=True,
                                    )
                                    tk_body = tk_resp.get("order") if isinstance(tk_resp.get("order"), dict) else tk_resp
                                    raw_order_responses.append(tk_body)
                                    tk_oid = str(tk_body.get("order_id") or "")
                                    tk_filled = int(round(parse_fp_number(tk_body, "fill_count_fp", "fill_count")))
                                    tk_rem = int(round(parse_fp_number(tk_body, "remaining_count_fp", "remaining_count")))
                                    if tk_oid and tk_filled < send_rem_cnt:
                                        tk_st = self.fetch_live_order_state(tk_oid, tkr)
                                        if tk_st["lookup_ok"]:
                                            tk_filled = max(tk_filled, int(tk_st["fill_count"]))
                                            tk_rem = int(tk_st["remaining_count"])
                                    entry_mode = "MAKER_PARTIAL_TAKER" if mk_filled > 0 else "MAKER_TIMEOUT_TAKER"
                                else:
                                    entry_mode = "MAKER_PARTIAL_CAP" if mk_filled > 0 else "UNFILLED_CAP"
            else:
                # Direct Taker Limit BUY at `ask_c <= 62¢` with deterministic `client_order_id`
                tk_payload = build_v2_event_order_payload(
                    ticker=tkr,
                    action="buy",
                    outcome=side,
                    count=target_cnt,
                    price_cents=ask_c,
                    time_in_force="good_till_canceled",
                    client_order_id=tk_cid,
                )
                tk_resp = self._request_kalshi(
                    method="POST",
                    endpoint_path="/portfolio/events/orders",
                    json_body=tk_payload,
                    authenticated=True,
                )
                tk_body = tk_resp.get("order") if isinstance(tk_resp.get("order"), dict) else tk_resp
                raw_order_responses.append(tk_body)
                tk_oid = str(tk_body.get("order_id") or "")
                tk_filled = int(round(parse_fp_number(tk_body, "fill_count_fp", "fill_count")))
                tk_rem = int(round(parse_fp_number(tk_body, "remaining_count_fp", "remaining_count")))
                if tk_oid and tk_filled < target_cnt:
                    tk_st = self.fetch_live_order_state(tk_oid, tkr)
                    if tk_st["lookup_ok"]:
                        tk_filled = max(tk_filled, int(tk_st["fill_count"]))
                        tk_rem = int(tk_st["remaining_count"])
                entry_mode = "TAKER"

            confirmed_filled = max(0, mk_filled + tk_filled)
            mk_fee = compute_kalshi_maker_fee_dollars(mk_filled, maker_price / 100.0) if mk_filled > 0 else 0.0
            tk_fee = compute_kalshi_taker_fee_dollars(tk_filled, taker_price / 100.0) if tk_filled > 0 else 0.0
            filled_fee_usd = round(mk_fee + tk_fee, 2)
            filled_principal_usd = mk_filled * (maker_price / 100.0) + tk_filled * (taker_price / 100.0)
            filled_cost_usd = round(filled_principal_usd + filled_fee_usd, 2)

            if confirmed_filled > 0:
                avg_entry_cents = int(
                    round((mk_filled * maker_price + tk_filled * taker_price) / confirmed_filled)
                )
            else:
                avg_entry_cents = taker_price if tk_oid else maker_price

            # Account for any resting taker remainder against the hard order cap
            resting_tk_cost = (
                round(
                    tk_rem * (taker_price / 100.0)
                    + compute_kalshi_taker_fee_dollars(tk_rem, taker_price / 100.0),
                    2,
                )
                if tk_rem > 0
                else 0.0
            )
            spent_live_so_far = round(spent_live_so_far + filled_cost_usd + resting_tk_cost, 2)

            primary_oid = tk_oid if (tk_oid and mk_filled == 0) else (mk_oid or tk_oid)
            with self._lock:
                if confirmed_filled > 0 or tk_rem > 0:
                    track_key = primary_oid or f"live-{uuid.uuid4().hex[:10]}"
                    self._live_active_orders[track_key] = {
                        "order_id": track_key,
                        "ticker": tkr.upper(),
                        "event_ticker": ev_tkr,
                        "side": side,
                        "action": "buy",
                        "count": confirmed_filled + tk_rem,
                        "price_cents": avg_entry_cents,
                        "status": "open" if confirmed_filled > 0 else "resting",
                    }

            live_entries.append(
                {
                    "input_leg": lg,
                    "role": role,
                    "ticker": tkr,
                    "event_ticker": ev_tkr,
                    "side": side,
                    "requested_contracts": target_cnt,
                    "filled_contracts": confirmed_filled,
                    "remaining_contracts": tk_rem,
                    "maker_order_id": mk_oid or None,
                    "taker_order_id": tk_oid or None,
                    "primary_order_id": primary_oid,
                    "maker_client_order_id": mk_cid if use_maker_first else None,
                    "taker_client_order_id": tk_cid if (not use_maker_first or tk_oid) else None,
                    "tp_client_order_id": tp_cid,
                    "maker_filled_contracts": mk_filled,
                    "taker_filled_contracts": tk_filled,
                    "entry_price_cents": avg_entry_cents,
                    "fair_cents": float(lg.get("fair_cents") if lg.get("fair_cents") is not None else 50.0),
                    "fee_dollars": filled_fee_usd,
                    "filled_cost_usd": filled_cost_usd,
                    "resting_cost_usd": resting_tk_cost,
                    "entry_mode": entry_mode,
                    "taker_skip_note": taker_skip_note,
                    "raw_order_responses": raw_order_responses,
                }
            )

        # ---- Phase 2: Fill-Gated Smart Free-Roll Exit Orders ----
        total_filled_basket_cost_usd = round(sum(e["filled_cost_usd"] for e in live_entries), 2)
        exit_plans = compute_strategy4_tp_and_freeroll_plan(
            legs=live_entries,
            total_filled_basket_cost_usd=total_filled_basket_cost_usd,
            auto_tp_enabled=auto_tp_enabled,
        )

        live_results: List[Dict[str, Any]] = []
        for entry_item, ex in zip(live_entries, exit_plans):
            tkr = entry_item["ticker"]
            side = entry_item["side"]
            filled_c = int(entry_item["filled_contracts"])
            tp_c = ex["auto_tp_cents"]
            desired_sell = int(ex["desired_sell_contracts"])

            auto_tp_result: Optional[Dict[str, Any]] = None
            auto_tp_error: Optional[str] = None
            placed_sell_cnt = 0

            if auto_tp_enabled and filled_c >= 1 and tp_c is not None and desired_sell >= 1:
                resting_sells = self.count_live_resting_sell_contracts(tkr, side)
                live_pos_cnt = self.fetch_live_position_contracts(tkr, side)
                if live_pos_cnt is not None:
                    free_inventory = max(0, live_pos_cnt - resting_sells)
                    max_sellable = min(filled_c, free_inventory)
                else:
                    free_inventory = max(0, filled_c - resting_sells)
                    max_sellable = free_inventory
                sell_qty = min(desired_sell, max_sellable)
                if sell_qty >= 1:
                    tp_int = max(1, min(92, int(tp_c)))
                    tp_payload = build_v2_event_order_payload(
                        ticker=tkr,
                        action="sell",
                        outcome=side,
                        count=sell_qty,
                        price_cents=tp_int,
                        time_in_force="good_till_canceled",
                        client_order_id=entry_item["tp_client_order_id"],
                    )
                    try:
                        tp_resp = self._request_kalshi(
                            method="POST",
                            endpoint_path="/portfolio/events/orders",
                            json_body=tp_payload,
                            authenticated=True,
                        )
                        placed_sell_cnt = sell_qty
                        auto_tp_result = {
                            "tp_price_cents": tp_int,
                            "filled_contracts_covered": sell_qty,
                            "resting_sell_existing": resting_sells,
                            "kalshi_position_count": live_pos_cnt,
                            "free_inventory_contracts": free_inventory,
                            "v2_payload": tp_payload,
                            "response": tp_resp,
                        }
                    except Exception as exc:
                        auto_tp_error = str(exc)

            eff_freeroll_cnt = (
                placed_sell_cnt
                if entry_item["role"] == "anchor_atm" and auto_tp_enabled
                else int(ex["freeroll_contracts"])
            )
            eff_runner_cnt = (
                max(0, filled_c - placed_sell_cnt)
                if entry_item["role"] == "anchor_atm" and auto_tp_enabled
                else int(ex["runner_contracts"])
            )

            live_results.append(
                {
                    "mode": "live",
                    "live_sent": True,
                    "role": entry_item["role"],
                    "ticker": tkr,
                    "side": side,
                    "entry_mode": entry_item["entry_mode"],
                    "order_id": entry_item["primary_order_id"],
                    "maker_order_id": entry_item["maker_order_id"],
                    "taker_order_id": entry_item["taker_order_id"],
                    "maker_client_order_id": entry_item["maker_client_order_id"],
                    "taker_client_order_id": entry_item["taker_client_order_id"],
                    "requested_contracts": entry_item["requested_contracts"],
                    "fill_count": filled_c,
                    "filled_contracts": filled_c,
                    "remaining_count": entry_item["remaining_contracts"],
                    "maker_filled_contracts": entry_item["maker_filled_contracts"],
                    "taker_filled_contracts": entry_item["taker_filled_contracts"],
                    "avg_entry_price_cents": entry_item["entry_price_cents"],
                    "fee_dollars": entry_item["fee_dollars"],
                    "total_cost_usd": entry_item["filled_cost_usd"],
                    "resting_cost_usd": entry_item["resting_cost_usd"],
                    "exit_strategy": ex["exit_strategy"],
                    "auto_tp_cents": tp_c,
                    "auto_tp_contracts": placed_sell_cnt,
                    "freeroll_contracts": eff_freeroll_cnt,
                    "runner_contracts": eff_runner_cnt,
                    "auto_tp_order": auto_tp_result,
                    "auto_tp_error": auto_tp_error,
                    "taker_skip_note": entry_item["taker_skip_note"],
                    "kalshi_responses": entry_item["raw_order_responses"],
                }
            )

        return {
            "mode": "live",
            "live_sent": True,
            "strategy": "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL",
            "legs_executed": len(live_results),
            "total_basket_cost_usd": total_filled_basket_cost_usd,
            "total_cost_usd": total_filled_basket_cost_usd,
            "results": live_results,
            "message": (
                f"سبد زنده استراتژی ۴ ({len(live_results)} پله · Maker-First + خروج Free-Roll) در کالشی ثبت شد "
                f"(هزینه پرشده کل: ${total_filled_basket_cost_usd:.2f})."
            ),
        }

    async def execute_strategy4_basket_async(
        self,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Non-blocking async entrypoint running `execute_strategy4_basket` on a worker thread."""
        return await asyncio.to_thread(self.execute_strategy4_basket, **kwargs)

    def execute_dual_atm_pullback_v1(
        self,
        *,
        mode: str,
        legs: List[Dict[str, Any]],
        confirm_live: bool = False,
        target_date: Optional[str] = None,
        predicted_dir: Optional[str] = None,
        maker_first_enabled: bool = True,
        maker_wait_sec: float = 5.0,
        max_budget_usd: Optional[float] = None,
        attempt_seed: Optional[str] = None,
        sleep_fn: Optional[Callable[[float], None]] = None,
    ) -> Dict[str, Any]:
        """
        Execute `DUAL_ATM_PULLBACK_V1` atomically with ZERO Take-Profit (`hold_to_settlement = True`):
          - Leg 1 (`role == 'atm_50'`): Hard `[38¢, 64¢]` clamp (`< 38¢` & `> 64¢` strictly forbidden),
            immediate execution (in `LIVE`: 5s `Maker-First` at `ask - 1` when `spread >= 2`, cancel-before-remainder,
            authoritative fill re-read, remainder Taker buy ONLY at `38 <= ask <= 64`). Zero Auto-TP orders.
          - Leg 2 (`role == 'pullback_limit'`, optional): Unique `T`-strike, symmetric geometric pullback direction
            (`strike_2 < strike_1` for `UP`, `strike_2 > strike_1` for `DOWN`), Non-Crossing Resting Limit Guard
            (`35 <= limit_2 <= 48` and `< bid_2`), submitted simultaneously as a real Resting Limit Buy with
            `order_status = 'RESTING'` and `cancel_after_et = '11:30'`. Zero Auto-TP orders.
          - Hard Penny Budget Invariant: `cost_1 + committed_cost_2 <= min(max_budget_usd, max_order_usd)`.
        """
        if not legs:
            raise ValueError("سبد دوپوزیشنی DUAL_ATM_PULLBACK_V1 حداقل باید شامل پله اول ATM باشد.")
        active_legs = [lg for lg in legs if int(lg.get("count") or lg.get("contracts") or 0) > 0]
        if not active_legs:
            raise ValueError("تعداد قراردادهای فعال در سبد دوپوزیشنی باید حداقل ۱ باشد.")
        if len(active_legs) > 2:
            raise ValueError("استراتژی DUAL_ATM_PULLBACK_V1 حداکثر شامل ۲ پوزیشن (ATM + لیمیت پولبک) است.")

        clean_mode = (mode or "dry_run").strip().lower()
        if clean_mode not in ("dry_run", "live"):
            raise ValueError("حالت اجرا باید 'dry_run' یا 'live' باشد.")
        if clean_mode == "live" and not confirm_live:
            raise ValueError("تایید صریح `confirm_live: true` برای اجرای زنده DUAL_ATM_PULLBACK_V1 الزامی است.")

        cfg = self._resolve_credentials_and_settings()
        if clean_mode == "live" and not cfg["has_credentials"]:
            raise PermissionError("کلید API کالشی متصل نیست. ابتدا کلید معتبر را در تنظیمات حساب ثبت کنید.")

        hard_order_cap = float(cfg["max_order_usd"])
        if max_budget_usd is not None:
            hard_order_cap = min(hard_order_cap, float(max_budget_usd))
        hard_order_cap = round(max(0.0, hard_order_cap), 2)

        def _extract_leg_strike(lg_obj: Dict[str, Any]) -> Optional[float]:
            for k_s in ("nominal_strike", "floor_strike", "cap_strike"):
                if lg_obj.get(k_s) is not None:
                    try:
                        return normalize_nominal_strike(float(lg_obj[k_s]))
                    except (TypeError, ValueError):
                        pass
            t_u = str(lg_obj.get("ticker") or "").strip().upper()
            if "-T" in t_u:
                try:
                    return normalize_nominal_strike(float(t_u.rsplit("-T", 1)[-1]))
                except ValueError:
                    return None
            return None

        seen_tickers: set[str] = set()
        planned_committed_total = 0.0
        leg1_in = active_legs[0]
        leg1_strike = _extract_leg_strike(leg1_in)
        eff_dir = "DOWN" if str(predicted_dir or ("DOWN" if str(leg1_in.get("side") or "YES").upper() == "NO" else "UP")).strip().upper() == "DOWN" else "UP"

        for idx, lg in enumerate(active_legs, start=1):
            tkr_chk = str(lg.get("ticker") or "").strip().upper()
            if not tkr_chk:
                raise ValueError("تیکر استرایک در پله DUAL_ATM_PULLBACK_V1 خالی است.")
            assert_btc_ticker_isolation(tkr_chk)
            if tkr_chk in seen_tickers:
                raise ValueError(f"تیکر تکراری در سبد دوپوزیشنی مجاز نیست: {tkr_chk}")
            seen_tickers.add(tkr_chk)

            if not is_directional_threshold_market(lg):
                raise ValueError(
                    f"مارکت بازه‌ای B-bracket در DUAL_ATM_PULLBACK_V1 مجاز نیست ({tkr_chk})؛ فقط T-strike جهت‌دار مجاز است."
                )

            c_leg = int(lg.get("count") or lg.get("contracts") or 0)
            p_leg = int(round(float(lg.get("price_cents") or lg.get("entry_price_cents") or 0)))
            role_str = str(lg.get("role") or ("atm_50" if idx == 1 else "pullback_limit")).strip().lower()
            is_pullback = idx == 2 or role_str == "pullback_limit"

            if not is_pullback:
                if p_leg < DUAL_V1_FALLBACK_MIN_ASK_CENTS or p_leg > DUAL_V1_FALLBACK_MAX_ASK_CENTS:
                    raise ValueError(
                        f"قفل سخت پوزیشن اول ATM: قیمت خرید {p_leg}¢ روی {tkr_chk} خارج از بازه مجاز [۳۸¢ تا ۶۴¢] است."
                    )
                p_usd = round(p_leg / 100.0, 4)
                leg_cost = round(c_leg * p_usd + compute_kalshi_taker_fee_dollars(c_leg, p_usd), 2)
            else:
                if p_leg < DUAL_V1_LIMIT_MIN_CENTS or p_leg > DUAL_V1_LIMIT_MAX_CENTS:
                    raise ValueError(
                        f"قفل سخت لیمیت پولبک پوزیشن دوم: قیمت سفارش {p_leg}¢ روی {tkr_chk} خارج از بازه مجاز [۳۵¢ تا ۴۸¢] است."
                    )
                if lg.get("bid_cents") is not None and p_leg >= int(round(float(lg["bid_cents"]))):
                    raise ValueError(
                        f"گارد عدم تقاطع اردربوک: قیمت لیمیت پوزیشن دوم ({p_leg}¢) باید اکیداً زیر Bid فعلی ({lg['bid_cents']}¢) باشد."
                    )
                leg2_strike = _extract_leg_strike(lg)
                if leg1_strike is not None and leg2_strike is not None:
                    if eff_dir == "UP" and not (leg2_strike < leg1_strike - 1e-6):
                        raise ValueError(
                            f"قانون هندسی پولبک UP نقض شد: استرایک پله دوم ({leg2_strike}) باید کوچک‌تر از استرایک اول ({leg1_strike}) باشد."
                        )
                    if eff_dir == "DOWN" and not (leg2_strike > leg1_strike + 1e-6):
                        raise ValueError(
                            f"قانون هندسی پولبک DOWN نقض شد: استرایک پله دوم ({leg2_strike}) باید بزرگ‌تر از استرایک اول ({leg1_strike}) باشد."
                        )
                p_usd = round(p_leg / 100.0, 4)
                leg_cost = round(c_leg * p_usd + compute_kalshi_maker_fee_dollars(c_leg, p_usd), 2)

            planned_committed_total = round(planned_committed_total + leg_cost, 2)

        if planned_committed_total > float(cfg["max_order_usd"]) + 1e-9 or planned_committed_total > hard_order_cap + 1e-9:
            raise ValueError(
                f"جمع هزینه کل تعهدشده سبد دوپوزیشنی با کارمزد (${planned_committed_total:.2f}) از سقف مجاز (${hard_order_cap:.2f}) بیشتر است."
            )

        today_exp = self._compute_today_exposure_usd(mode=clean_mode)
        if today_exp + planned_committed_total > float(cfg["max_daily_exposure_usd"]) + 1e-9:
            raise ValueError(
                f"مجموع ریسک روزانه (${today_exp + planned_committed_total:.2f}) از سقف روزانه (${cfg['max_daily_exposure_usd']:.2f}) عبور می‌کند."
            )

        first_ev_tkr = extract_event_ticker_from_market_ticker(str(active_legs[0]["ticker"]))
        if first_ev_tkr:
            dup_chk = self.check_existing_event_position(event_ticker=first_ev_tkr, mode=clean_mode)
            if dup_chk["has_existing_position"]:
                raise ValueError(
                    dup_chk["warning_message"]
                    or f"روی رویداد {first_ev_tkr} از قبل پوزیشن یا سفارش باز وجود دارد (محافظ ضد بت تکراری)."
                )

        # ---- Branch A: DRY-RUN Paper Execution (Leg 1 Immediate Fill + Leg 2 Resting Maker Limit Buy, Zero TP) ----
        if clean_mode == "dry_run":
            results_out: List[Dict[str, Any]] = []
            total_filled_cost = 0.0
            total_reserved_cost = 0.0

            # Leg 1: Immediate ATM execution (`status = 'open'`, `hold_to_settlement = True`, `auto_tp_cents = None`)
            lg1 = active_legs[0]
            c1 = int(lg1.get("count") or lg1.get("contracts") or 1)
            p1 = int(round(float(lg1.get("price_cents") or lg1.get("entry_price_cents") or 50)))
            tkr1 = str(lg1["ticker"]).strip()
            side1 = str(lg1.get("side") or ("NO" if eff_dir == "DOWN" else "YES")).strip().upper()
            ev1_tkr = extract_event_ticker_from_market_ticker(tkr1)
            p1_usd = round(p1 / 100.0, 4)
            fee1 = round(compute_kalshi_taker_fee_dollars(c1, p1_usd), 2)
            cost1 = round(c1 * p1_usd + fee1, 2)
            fair1_c = lg1.get("fair_cents")
            fair1_prob = (float(fair1_c) / 100.0) if fair1_c is not None else 0.50
            edge1 = compute_fee_adjusted_edge_and_kelly(
                fair_prob=fair1_prob,
                price_cents=p1,
                contracts=c1,
                is_maker=False,
            )
            v2_p1 = build_v2_event_order_payload(
                ticker=tkr1,
                action="buy",
                outcome=side1,
                count=c1,
                price_cents=p1,
                time_in_force="good_till_canceled",
            )
            oid1 = f"paper-{uuid.uuid4().hex[:12]}"
            now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
            rec1: Dict[str, Any] = {
                "order_id": oid1,
                "client_order_id": v2_p1["client_order_id"],
                "mode": "dry_run",
                "strategy": DUAL_V1_STRATEGY_ID,
                "ticker": tkr1,
                "event_ticker": ev1_tkr,
                "side": side1,
                "action": "buy",
                "count": c1,
                "filled_count": c1,
                "remaining_count": 0,
                "requested_price_cents": p1,
                "price_cents": p1,
                "fee_dollars": fee1,
                "total_cost_usd": cost1,
                "max_payout_usd": round(float(c1), 2),
                "auto_tp_cents": None,
                "auto_tp_contracts": 0,
                "hold_to_settlement": True,
                "is_resting_limit_buy": False,
                "cancel_after_et": None,
                "time_in_force": "good_till_canceled",
                "v2_preview": v2_p1,
                "status": "open",
                "outcome": "PENDING",
                "payout_usd": None,
                "pnl_usd": None,
                "target_date": target_date,
                "predicted_dir": eff_dir,
                "strike_type": lg1.get("strike_type") or "greater",
                "floor_strike": lg1.get("floor_strike"),
                "cap_strike": lg1.get("cap_strike"),
                "fair_cents": fair1_c,
                "net_edge_cents": edge1["net_edge_cents"] if fair1_c is not None else None,
                "total_twins": lg1.get("total_twins"),
                "win_twins": lg1.get("win_twins"),
                "barbell_leg": "atm_50",
                "created_at": now_iso,
            }

            paper_records_to_append: List[Dict[str, Any]] = [rec1]
            total_filled_cost = round(total_filled_cost + cost1, 2)
            results_out.append(
                {
                    "mode": "dry_run",
                    "live_sent": False,
                    "role": "atm_50",
                    "ticker": tkr1,
                    "side": side1,
                    "entry_mode": "DRY_RUN_IMMEDIATE",
                    "order_status": "FILLED",
                    "order": rec1,
                    "order_id": oid1,
                    "requested_contracts": c1,
                    "fill_count": c1,
                    "filled_contracts": c1,
                    "remaining_count": 0,
                    "avg_entry_price_cents": p1,
                    "fee_dollars": fee1,
                    "total_cost_usd": cost1,
                    "reserved_limit_cost_usd": 0.0,
                    "cancel_after_et": None,
                    "hold_to_settlement": True,
                    "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                    "auto_tp_cents": None,
                    "auto_tp_contracts": 0,
                    "freeroll_contracts": 0,
                    "runner_contracts": c1,
                    "auto_tp_order": None,
                }
            )

            # Leg 2 (if present): Resting Pullback Maker Limit Buy (`status = 'resting'`, `cancel_after_et = '11:30'`, Zero TP)
            if len(active_legs) == 2:
                lg2 = active_legs[1]
                c2 = int(lg2.get("count") or lg2.get("contracts") or 1)
                lim2 = int(round(float(lg2.get("price_cents") or lg2.get("limit_price_cents") or lg2.get("entry_price_cents") or 45)))
                tkr2 = str(lg2["ticker"]).strip()
                side2 = str(lg2.get("side") or side1).strip().upper()
                ev2_tkr = extract_event_ticker_from_market_ticker(tkr2)
                p2_usd = round(lim2 / 100.0, 4)
                fee2_maker = round(compute_kalshi_maker_fee_dollars(c2, p2_usd), 2)
                committed2 = round(c2 * p2_usd + fee2_maker, 2)
                fair2_c = lg2.get("fair_cents")
                fair2_prob = (float(fair2_c) / 100.0) if fair2_c is not None else 0.50
                edge2 = compute_fee_adjusted_edge_and_kelly(
                    fair_prob=fair2_prob,
                    price_cents=lim2,
                    contracts=c2,
                    is_maker=True,
                )
                v2_p2 = build_v2_event_order_payload(
                    ticker=tkr2,
                    action="buy",
                    outcome=side2,
                    count=c2,
                    price_cents=lim2,
                    time_in_force="good_till_canceled",
                )
                oid2 = f"paper-{uuid.uuid4().hex[:12]}"
                rec2: Dict[str, Any] = {
                    "order_id": oid2,
                    "client_order_id": v2_p2["client_order_id"],
                    "mode": "dry_run",
                    "strategy": DUAL_V1_STRATEGY_ID,
                    "ticker": tkr2,
                    "event_ticker": ev2_tkr,
                    "side": side2,
                    "action": "buy",
                    "count": c2,
                    "filled_count": 0,
                    "remaining_count": c2,
                    "requested_price_cents": lim2,
                    "price_cents": lim2,
                    "fee_dollars": fee2_maker,
                    "total_cost_usd": committed2,
                    "max_payout_usd": round(float(c2), 2),
                    "auto_tp_cents": None,
                    "auto_tp_contracts": 0,
                    "hold_to_settlement": True,
                    "is_resting_limit_buy": True,
                    "cancel_after_et": DUAL_V1_CANCEL_AFTER_ET,
                    "time_in_force": "good_till_canceled",
                    "v2_preview": v2_p2,
                    "status": "resting",
                    "outcome": "PENDING",
                    "payout_usd": None,
                    "pnl_usd": None,
                    "target_date": target_date,
                    "predicted_dir": eff_dir,
                    "strike_type": lg2.get("strike_type") or "greater",
                    "floor_strike": lg2.get("floor_strike"),
                    "cap_strike": lg2.get("cap_strike"),
                    "fair_cents": fair2_c,
                    "net_edge_cents": edge2["net_edge_cents"] if fair2_c is not None else None,
                    "total_twins": lg2.get("total_twins"),
                    "win_twins": lg2.get("win_twins"),
                    "barbell_leg": "pullback_limit",
                    "created_at": now_iso,
                }
                paper_records_to_append.append(rec2)
                total_reserved_cost = round(total_reserved_cost + committed2, 2)
                results_out.append(
                    {
                        "mode": "dry_run",
                        "live_sent": False,
                        "role": "pullback_limit",
                        "ticker": tkr2,
                        "side": side2,
                        "entry_mode": "DRY_RUN_RESTING_LIMIT",
                        "order_status": "RESTING",
                        "order": rec2,
                        "order_id": oid2,
                        "requested_contracts": c2,
                        "fill_count": 0,
                        "filled_contracts": 0,
                        "remaining_count": c2,
                        "avg_entry_price_cents": lim2,
                        "limit_price_cents": lim2,
                        "fee_dollars": 0.0,
                        "planned_maker_fee_usd": fee2_maker,
                        "total_cost_usd": 0.0,
                        "reserved_limit_cost_usd": committed2,
                        "cancel_after_et": DUAL_V1_CANCEL_AFTER_ET,
                        "hold_to_settlement": True,
                        "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                        "auto_tp_cents": None,
                        "auto_tp_contracts": 0,
                        "freeroll_contracts": 0,
                        "runner_contracts": c2,
                        "auto_tp_order": None,
                    }
                )

            trades = self._load_paper_trades()
            trades.extend(paper_records_to_append)
            self._save_paper_trades(trades)

            return {
                "mode": "dry_run",
                "live_sent": False,
                "strategy": DUAL_V1_STRATEGY_ID,
                "legs_executed": len(results_out),
                "total_basket_cost_usd": total_filled_cost,
                "total_cost_usd": total_filled_cost,
                "filled_cost_usd": total_filled_cost,
                "reserved_limit_cost_usd": total_reserved_cost,
                "committed_total_cost_usd": round(total_filled_cost + total_reserved_cost, 2),
                "results": results_out,
                "message": (
                    f"سبد دوپوزیشنی DUAL_ATM_PULLBACK_V1 ({len(results_out)} پله · بدون TP · انقضای لیمیت ۱۱:۳۰ ET) "
                    f"در حالت معامله کاغذی (DRY-RUN) ثبت شد (پرشده: ${total_filled_cost:.2f} | رزرو لیمیت: ${total_reserved_cost:.2f})."
                ),
            }

        # ---- Branch B: LIVE Execution (Leg 1 5s Maker-First [38..64¢] + Leg 2 Real Resting Limit Buy [35..48¢], Zero TP) ----
        wait_fn = sleep_fn if sleep_fn is not None else time.sleep
        wait_budget_sec = max(0.0, min(5.0, float(maker_wait_sec)))
        seed_base = (attempt_seed or f"{target_date or ''}:{first_ev_tkr}:{int(time.time())}").strip()

        live_results: List[Dict[str, Any]] = []

        # -- Live Leg 1 (`atm_50`) --
        lg1 = active_legs[0]
        tkr1 = str(lg1["ticker"]).strip()
        ev1_tkr = extract_event_ticker_from_market_ticker(tkr1)
        side1 = str(lg1.get("side") or ("NO" if eff_dir == "DOWN" else "YES")).strip().upper()
        target_cnt1 = int(lg1.get("count") or lg1.get("contracts") or 1)
        ask1_c = int(round(float(lg1.get("price_cents") or lg1.get("entry_price_cents") or 50)))
        raw_bid1 = lg1.get("bid_cents")
        if raw_bid1 is not None:
            bid1_c: Optional[int] = int(round(float(raw_bid1)))
        else:
            _, bid1_c = self._fetch_live_side_ask_bid_cents(tkr1, side1, fallback_ask=ask1_c, fallback_bid=None)

        spread1_c = (ask1_c - bid1_c) if (bid1_c is not None and ask1_c >= bid1_c) else 0
        seed_hex1 = hashlib.sha256(f"{seed_base}:{tkr1}:{side1}:atm_50:1".encode("utf-8")).hexdigest()[:18]
        mk_cid1 = f"bfp-d1mk-{seed_hex1}"
        tk_cid1 = f"bfp-d1tk-{seed_hex1}"

        mk_oid1 = ""
        tk_oid1 = ""
        mk_filled1 = 0
        tk_filled1 = 0
        tk_rem1 = 0
        maker_price1 = max(1, ask1_c - 1)
        taker_price1 = ask1_c
        entry_mode1 = "TAKER"
        taker_skip_note1: Optional[str] = None
        raw_responses1: List[Dict[str, Any]] = []

        use_maker_first1 = bool(maker_first_enabled and bid1_c is not None and spread1_c >= 2)
        if use_maker_first1:
            mk_payload1 = build_v2_event_order_payload(
                ticker=tkr1,
                action="buy",
                outcome=side1,
                count=target_cnt1,
                price_cents=maker_price1,
                time_in_force="good_till_canceled",
                client_order_id=mk_cid1,
            )
            mk_resp1 = self._request_kalshi(
                method="POST",
                endpoint_path="/portfolio/events/orders",
                json_body=mk_payload1,
                authenticated=True,
            )
            mk_body1 = mk_resp1.get("order") if isinstance(mk_resp1.get("order"), dict) else mk_resp1
            raw_responses1.append(mk_body1)
            mk_oid1 = str(mk_body1.get("order_id") or "")
            mk_filled1 = int(round(parse_fp_number(mk_body1, "fill_count_fp", "fill_count")))
            mk_rem1 = int(round(parse_fp_number(mk_body1, "remaining_count_fp", "remaining_count")))

            if mk_filled1 >= target_cnt1:
                entry_mode1 = "MAKER_FILLED"
            elif mk_oid1:
                elapsed = 0.0
                poll_slice = min(1.0, wait_budget_sec) if wait_budget_sec > 0.0 else 0.0
                if wait_budget_sec > 0.0 and poll_slice > 0.0:
                    while elapsed + 1e-9 < wait_budget_sec:
                        step_s = min(poll_slice, wait_budget_sec - elapsed)
                        wait_fn(step_s)
                        elapsed += step_s
                        st_now = self.fetch_live_order_state(mk_oid1, tkr1)
                        if st_now["lookup_ok"]:
                            mk_filled1 = max(mk_filled1, int(st_now["fill_count"]))
                            if mk_filled1 >= target_cnt1 or st_now["status"] in ("executed", "canceled"):
                                break
                else:
                    st_now = self.fetch_live_order_state(mk_oid1, tkr1)
                    if st_now["lookup_ok"]:
                        mk_filled1 = max(mk_filled1, int(st_now["fill_count"]))

                if mk_filled1 >= target_cnt1:
                    entry_mode1 = "MAKER_FILLED"
                else:
                    cancel_ok = False
                    try:
                        self.cancel_order(mk_oid1, market_ticker=tkr1)
                        cancel_ok = True
                    except Exception as cancel_exc:
                        err_l = str(cancel_exc).lower()
                        if any(tok in err_l for tok in ("404", "400", "not found", "executed", "canceled")):
                            cancel_ok = True

                    after_st = self.fetch_live_order_state(mk_oid1, tkr1)
                    if after_st["lookup_ok"]:
                        mk_filled1 = max(mk_filled1, int(after_st["fill_count"]))

                    maker_closed = bool(
                        after_st["lookup_ok"]
                        and (after_st["remaining_count"] == 0 or after_st["status"] in ("canceled", "executed"))
                    ) or (cancel_ok and not after_st["lookup_ok"] and mk_rem1 == 0)

                    unfilled1 = max(0, target_cnt1 - mk_filled1)
                    if unfilled1 == 0:
                        entry_mode1 = "MAKER_FILLED"
                    elif not maker_closed:
                        entry_mode1 = "MAKER_PARTIAL_LOCKED"
                        taker_skip_note1 = "عدم تایید لغو کامل سفارش Maker؛ برای جلوگیری از سفارش دوقلو سفارش تکمیلی ارسال نشد."
                    else:
                        live_ask_now, _ = self._fetch_live_side_ask_bid_cents(
                            tkr1, side1, fallback_ask=ask1_c, fallback_bid=bid1_c
                        )
                        eff_tk_ask = int(live_ask_now) if live_ask_now is not None else ask1_c
                        if eff_tk_ask < DUAL_V1_FALLBACK_MIN_ASK_CENTS or eff_tk_ask > DUAL_V1_FALLBACK_MAX_ASK_CENTS:
                            entry_mode1 = "MAKER_PARTIAL_CLAMPED" if mk_filled1 > 0 else "SKIPPED_ASK_CLAMP"
                            taker_skip_note1 = (
                                f"قیمت Ask لحظه‌ای ({eff_tk_ask}¢) از سقف ۶۴¢ عبور کرد؛ مانده {unfilled1} قرارداد ارسال نشد."
                            )
                        else:
                            mk_cost1 = (
                                round(
                                    mk_filled1 * (maker_price1 / 100.0)
                                    + compute_kalshi_maker_fee_dollars(mk_filled1, maker_price1 / 100.0),
                                    2,
                                )
                                if mk_filled1 > 0
                                else 0.0
                            )
                            rem_cap1 = max(0.0, round(hard_order_cap - mk_cost1, 4))
                            max_aff1, _, _ = compute_fixed_budget_contracts(
                                price_cents=eff_tk_ask,
                                budget_usd=rem_cap1,
                                hard_cap_usd=rem_cap1,
                                is_maker=False,
                            )
                            send_rem1 = min(unfilled1, max_aff1)
                            if send_rem1 >= 1:
                                taker_price1 = eff_tk_ask
                                tk_payload1 = build_v2_event_order_payload(
                                    ticker=tkr1,
                                    action="buy",
                                    outcome=side1,
                                    count=send_rem1,
                                    price_cents=taker_price1,
                                    time_in_force="good_till_canceled",
                                    client_order_id=tk_cid1,
                                )
                                tk_resp1 = self._request_kalshi(
                                    method="POST",
                                    endpoint_path="/portfolio/events/orders",
                                    json_body=tk_payload1,
                                    authenticated=True,
                                )
                                tk_body1 = tk_resp1.get("order") if isinstance(tk_resp1.get("order"), dict) else tk_resp1
                                raw_responses1.append(tk_body1)
                                tk_oid1 = str(tk_body1.get("order_id") or "")
                                tk_filled1 = int(round(parse_fp_number(tk_body1, "fill_count_fp", "fill_count")))
                                tk_rem1 = int(round(parse_fp_number(tk_body1, "remaining_count_fp", "remaining_count")))
                                if tk_oid1 and tk_filled1 < send_rem1:
                                    tk_st1 = self.fetch_live_order_state(tk_oid1, tkr1)
                                    if tk_st1["lookup_ok"]:
                                        tk_filled1 = max(tk_filled1, int(tk_st1["fill_count"]))
                                        tk_rem1 = int(tk_st1["remaining_count"])
                                entry_mode1 = "MAKER_PARTIAL_TAKER" if mk_filled1 > 0 else "MAKER_TIMEOUT_TAKER"
                            else:
                                entry_mode1 = "MAKER_PARTIAL_CAP" if mk_filled1 > 0 else "UNFILLED_CAP"
        else:
            tk_payload1 = build_v2_event_order_payload(
                ticker=tkr1,
                action="buy",
                outcome=side1,
                count=target_cnt1,
                price_cents=ask1_c,
                time_in_force="good_till_canceled",
                client_order_id=tk_cid1,
            )
            tk_resp1 = self._request_kalshi(
                method="POST",
                endpoint_path="/portfolio/events/orders",
                json_body=tk_payload1,
                authenticated=True,
            )
            tk_body1 = tk_resp1.get("order") if isinstance(tk_resp1.get("order"), dict) else tk_resp1
            raw_responses1.append(tk_body1)
            tk_oid1 = str(tk_body1.get("order_id") or "")
            tk_filled1 = int(round(parse_fp_number(tk_body1, "fill_count_fp", "fill_count")))
            tk_rem1 = int(round(parse_fp_number(tk_body1, "remaining_count_fp", "remaining_count")))
            if tk_oid1 and tk_filled1 < target_cnt1:
                tk_st1 = self.fetch_live_order_state(tk_oid1, tkr1)
                if tk_st1["lookup_ok"]:
                    tk_filled1 = max(tk_filled1, int(tk_st1["fill_count"]))
                    tk_rem1 = int(tk_st1["remaining_count"])
            entry_mode1 = "TAKER"

        confirmed_filled1 = max(0, mk_filled1 + tk_filled1)
        mk_fee1 = compute_kalshi_maker_fee_dollars(mk_filled1, maker_price1 / 100.0) if mk_filled1 > 0 else 0.0
        tk_fee1 = compute_kalshi_taker_fee_dollars(tk_filled1, taker_price1 / 100.0) if tk_filled1 > 0 else 0.0
        filled_fee1_usd = round(mk_fee1 + tk_fee1, 2)
        filled_cost1_usd = round(
            mk_filled1 * (maker_price1 / 100.0) + tk_filled1 * (taker_price1 / 100.0) + filled_fee1_usd,
            2,
        )
        avg_entry1_cents = (
            int(round((mk_filled1 * maker_price1 + tk_filled1 * taker_price1) / confirmed_filled1))
            if confirmed_filled1 > 0
            else (taker_price1 if tk_oid1 else maker_price1)
        )
        resting_tk1_cost = (
            round(
                tk_rem1 * (taker_price1 / 100.0)
                + compute_kalshi_taker_fee_dollars(tk_rem1, taker_price1 / 100.0),
                2,
            )
            if tk_rem1 > 0
            else 0.0
        )
        spent_leg1_total = round(filled_cost1_usd + resting_tk1_cost, 2)
        primary_oid1 = tk_oid1 if (tk_oid1 and mk_filled1 == 0) else (mk_oid1 or tk_oid1)

        with self._lock:
            if confirmed_filled1 > 0 or tk_rem1 > 0:
                track_key1 = primary_oid1 or f"live-{uuid.uuid4().hex[:10]}"
                self._live_active_orders[track_key1] = {
                    "order_id": track_key1,
                    "ticker": tkr1.upper(),
                    "event_ticker": ev1_tkr,
                    "side": side1,
                    "action": "buy",
                    "count": confirmed_filled1 + tk_rem1,
                    "price_cents": avg_entry1_cents,
                    "status": "open" if confirmed_filled1 > 0 else "resting",
                }

        live_results.append(
            {
                "mode": "live",
                "live_sent": True,
                "role": "atm_50",
                "ticker": tkr1,
                "side": side1,
                "entry_mode": entry_mode1,
                "order_status": "FILLED" if (confirmed_filled1 > 0 and tk_rem1 == 0) else ("PARTIAL" if confirmed_filled1 > 0 else "RESTING"),
                "order_id": primary_oid1,
                "maker_order_id": mk_oid1 or None,
                "taker_order_id": tk_oid1 or None,
                "maker_client_order_id": mk_cid1 if use_maker_first1 else None,
                "taker_client_order_id": tk_cid1 if (not use_maker_first1 or tk_oid1) else None,
                "requested_contracts": target_cnt1,
                "fill_count": confirmed_filled1,
                "filled_contracts": confirmed_filled1,
                "remaining_count": tk_rem1,
                "maker_filled_contracts": mk_filled1,
                "taker_filled_contracts": tk_filled1,
                "avg_entry_price_cents": avg_entry1_cents,
                "fee_dollars": filled_fee1_usd,
                "total_cost_usd": filled_cost1_usd,
                "resting_cost_usd": resting_tk1_cost,
                "reserved_limit_cost_usd": resting_tk1_cost,
                "cancel_after_et": None,
                "hold_to_settlement": True,
                "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                "auto_tp_cents": None,
                "auto_tp_contracts": 0,
                "freeroll_contracts": 0,
                "runner_contracts": confirmed_filled1,
                "auto_tp_order": None,
                "auto_tp_error": None,
                "taker_skip_note": taker_skip_note1,
                "kalshi_responses": raw_responses1,
            }
        )

        # -- Live Leg 2 (`pullback_limit`: Simultaneous Resting Maker Limit Buy, `cancel_after_et = '11:30'`, Zero TP) --
        total_reserved_limit_usd = resting_tk1_cost
        total_filled_basket_usd = filled_cost1_usd

        if len(active_legs) == 2 and (confirmed_filled1 > 0 or tk_rem1 > 0):
            lg2 = active_legs[1]
            tkr2 = str(lg2["ticker"]).strip()
            ev2_tkr = extract_event_ticker_from_market_ticker(tkr2)
            side2 = str(lg2.get("side") or side1).strip().upper()
            req_cnt2 = int(lg2.get("count") or lg2.get("contracts") or 1)
            lim2_c = int(round(float(lg2.get("price_cents") or lg2.get("limit_price_cents") or lg2.get("entry_price_cents") or 45)))

            # Live Non-Crossing Resting Limit re-check right before submission
            live_ask2, live_bid2 = self._fetch_live_side_ask_bid_cents(
                tkr2,
                side2,
                fallback_ask=int(lg2["current_ask_cents"]) if lg2.get("current_ask_cents") is not None else None,
                fallback_bid=int(lg2["bid_cents"]) if lg2.get("bid_cents") is not None else None,
            )
            non_crossing_ok = True
            if live_bid2 is not None and live_ask2 is not None:
                lim2_c = compute_dual_pullback_limit_price_cents(
                    target_limit_cents=lim2_c,
                    side_bid_2_cents=int(live_bid2),
                    side_ask_2_cents=int(live_ask2),
                )
                if lim2_c >= int(live_bid2) or lim2_c >= int(live_ask2):
                    non_crossing_ok = False

            rem_cap2 = round(max(0.0, hard_order_cap - spent_leg1_total), 4)
            p2_usd = round(lim2_c / 100.0, 4)
            send_cnt2 = req_cnt2
            while send_cnt2 > 0:
                cand_c2_cost = round(send_cnt2 * p2_usd + compute_kalshi_maker_fee_dollars(send_cnt2, p2_usd), 2)
                if round(spent_leg1_total + cand_c2_cost, 2) <= hard_order_cap + 1e-9 and cand_c2_cost <= rem_cap2 + 1e-9:
                    break
                send_cnt2 -= 1

            if non_crossing_ok and send_cnt2 >= 1:
                seed_hex2 = hashlib.sha256(f"{seed_base}:{tkr2}:{side2}:pullback_limit:2".encode("utf-8")).hexdigest()[:18]
                pb_cid2 = f"bfp-d2pb-{seed_hex2}"
                pb_payload2 = build_v2_event_order_payload(
                    ticker=tkr2,
                    action="buy",
                    outcome=side2,
                    count=send_cnt2,
                    price_cents=lim2_c,
                    time_in_force="good_till_canceled",
                    client_order_id=pb_cid2,
                )
                pb_resp2 = self._request_kalshi(
                    method="POST",
                    endpoint_path="/portfolio/events/orders",
                    json_body=pb_payload2,
                    authenticated=True,
                )
                pb_body2 = pb_resp2.get("order") if isinstance(pb_resp2.get("order"), dict) else pb_resp2
                pb_oid2 = str(pb_body2.get("order_id") or "")
                pb_filled2 = int(round(parse_fp_number(pb_body2, "fill_count_fp", "fill_count")))
                raw_pb_rem2 = pb_body2.get("remaining_count_fp") if pb_body2.get("remaining_count_fp") is not None else pb_body2.get("remaining_count")
                if raw_pb_rem2 is not None:
                    pb_rem2 = int(round(parse_fp_number(pb_body2, "remaining_count_fp", "remaining_count")))
                else:
                    pb_rem2 = max(0, send_cnt2 - pb_filled2)

                filled_fee2 = round(compute_kalshi_maker_fee_dollars(pb_filled2, p2_usd), 2) if pb_filled2 > 0 else 0.0
                filled_cost2 = round(pb_filled2 * p2_usd + filled_fee2, 2) if pb_filled2 > 0 else 0.0
                reserved_fee2 = round(compute_kalshi_maker_fee_dollars(pb_rem2, p2_usd), 2) if pb_rem2 > 0 else 0.0
                reserved_cost2 = round(pb_rem2 * p2_usd + reserved_fee2, 2) if pb_rem2 > 0 else 0.0

                total_filled_basket_usd = round(total_filled_basket_usd + filled_cost2, 2)
                total_reserved_limit_usd = round(total_reserved_limit_usd + reserved_cost2, 2)

                if pb_filled2 >= send_cnt2 and pb_rem2 == 0:
                    ord_st2 = "FILLED"
                elif pb_filled2 > 0 and pb_rem2 > 0:
                    ord_st2 = "PARTIAL"
                else:
                    ord_st2 = "RESTING"

                with self._lock:
                    if pb_filled2 > 0 or pb_rem2 > 0:
                        track_key2 = pb_oid2 or f"live-{uuid.uuid4().hex[:10]}"
                        self._live_active_orders[track_key2] = {
                            "order_id": track_key2,
                            "ticker": tkr2.upper(),
                            "event_ticker": ev2_tkr,
                            "side": side2,
                            "action": "buy",
                            "count": pb_filled2 + pb_rem2,
                            "price_cents": lim2_c,
                            "status": "resting" if pb_rem2 > 0 and pb_filled2 == 0 else "open",
                        }

                live_results.append(
                    {
                        "mode": "live",
                        "live_sent": True,
                        "role": "pullback_limit",
                        "ticker": tkr2,
                        "side": side2,
                        "entry_mode": "RESTING_MAKER_LIMIT",
                        "order_status": ord_st2,
                        "order_id": pb_oid2,
                        "maker_order_id": pb_oid2 or None,
                        "taker_order_id": None,
                        "maker_client_order_id": pb_cid2,
                        "taker_client_order_id": None,
                        "requested_contracts": send_cnt2,
                        "fill_count": pb_filled2,
                        "filled_contracts": pb_filled2,
                        "remaining_count": pb_rem2,
                        "maker_filled_contracts": pb_filled2,
                        "taker_filled_contracts": 0,
                        "avg_entry_price_cents": lim2_c,
                        "limit_price_cents": lim2_c,
                        "fee_dollars": filled_fee2,
                        "planned_maker_fee_usd": round(filled_fee2 + reserved_fee2, 2),
                        "total_cost_usd": filled_cost2,
                        "resting_cost_usd": reserved_cost2,
                        "reserved_limit_cost_usd": reserved_cost2,
                        "cancel_after_et": DUAL_V1_CANCEL_AFTER_ET,
                        "hold_to_settlement": True,
                        "exit_strategy": "HOLD_TO_SETTLEMENT_1700",
                        "auto_tp_cents": None,
                        "auto_tp_contracts": 0,
                        "freeroll_contracts": 0,
                        "runner_contracts": pb_filled2 + pb_rem2,
                        "auto_tp_order": None,
                        "auto_tp_error": None,
                        "taker_skip_note": None,
                        "kalshi_responses": [pb_body2],
                    }
                )

        return {
            "mode": "live",
            "live_sent": True,
            "strategy": DUAL_V1_STRATEGY_ID,
            "legs_executed": len(live_results),
            "total_basket_cost_usd": total_filled_basket_usd,
            "total_cost_usd": total_filled_basket_usd,
            "filled_cost_usd": total_filled_basket_usd,
            "reserved_limit_cost_usd": total_reserved_limit_usd,
            "committed_total_cost_usd": round(total_filled_basket_usd + total_reserved_limit_usd, 2),
            "results": live_results,
            "message": (
                f"سبد زنده دوپوزیشنی DUAL_ATM_PULLBACK_V1 ({len(live_results)} پله · بدون TP · انقضای لیمیت ۱۱:۳۰ ET) "
                f"در کالشی ثبت شد (سرمایه پرشده: ${total_filled_basket_usd:.2f} | رزرو لیمیت: ${total_reserved_limit_usd:.2f})."
            ),
        }

    async def execute_dual_atm_pullback_v1_async(
        self,
        **kwargs: Any,
    ) -> Dict[str, Any]:
        """Non-blocking async entrypoint running `execute_dual_atm_pullback_v1` on a worker thread."""
        return await asyncio.to_thread(self.execute_dual_atm_pullback_v1, **kwargs)



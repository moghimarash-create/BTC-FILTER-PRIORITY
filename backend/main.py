"""FastAPI Application for BTC-FILTER-PRIORITY (100% Database-Driven 94-Column DuckDB/Parquet Bitcoin & KXBTCD 17:00 ET Engine)."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import datetime
import hashlib
import hmac
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
from fastapi import Body, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from . import __version__
from .autopilot import AutoPilotScheduler
from .engine import DuckDBEngine
from .ingestion import (
    fetch_google_sheet_readonly,
    parse_csv_text,
    parse_xlsx_bytes,
    rows_to_parquet,
)
from .safe_json import SafeJSONResponse
from .schema import COLUMNS_94, CORE_3X3_COLUMNS, DRAWER_TITLES, GROUP_TITLES, KEY_GRID_COLUMNS
from .smart_narrowing import ALL_BUILTIN_CHAIN_IDS, ALL_ENSEMBLE_CHAIN_IDS, SmartNarrowingEngine
from .storage import StorageManager
from .kalshi_client import KalshiTradingManager
from .price_sync import BitcoinPriceSyncManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

AUTH_COOKIE_NAME = "btc_fp_auth"
AUTH_COOKIE_MAX_AGE = 2592000  # 30 days in seconds (30 * 24 * 60 * 60)
_AUTH_HMAC_CONTEXT = b"btc-filter-priority:app-password-session:v1"


def _get_app_password() -> str:
    """Dynamically read APP_PASSWORD from environment on every request (never cached or logged)."""
    return os.environ.get("APP_PASSWORD", "").strip()


def _derive_auth_cookie_token(app_password: str) -> str:
    """Derive deterministic HMAC-SHA256 session token from APP_PASSWORD so rotating APP_PASSWORD invalidates all sessions."""
    return hmac.new(
        app_password.encode("utf-8"),
        _AUTH_HMAC_CONTEXT,
        hashlib.sha256,
    ).hexdigest()


def _is_https_request(request: Request) -> bool:
    """Detect HTTPS either directly or behind Railway / reverse-proxy X-Forwarded-Proto."""
    if request.url.scheme.lower() == "https":
        return True
    fwd_proto = request.headers.get("x-forwarded-proto", "")
    if fwd_proto:
        first_hop = fwd_proto.split(",")[0].strip().lower()
        if first_hop == "https":
            return True
    return False


def _is_request_authenticated(request: Request, app_password: str) -> bool:
    """Validate either btc_fp_auth HMAC-SHA256 cookie or Authorization: Bearer <APP_PASSWORD> in constant time."""
    if not app_password:
        return True

    expected_token = _derive_auth_cookie_token(app_password)
    cookie_token = request.cookies.get(AUTH_COOKIE_NAME, "")
    if cookie_token and hmac.compare_digest(
        cookie_token.encode("utf-8"),
        expected_token.encode("utf-8"),
    ):
        return True

    auth_header = request.headers.get("authorization", "")
    if len(auth_header) > 7 and auth_header[:7].lower() == "bearer ":
        bearer_secret = auth_header[7:].strip()
        if bearer_secret and hmac.compare_digest(
            bearer_secret.encode("utf-8"),
            app_password.encode("utf-8"),
        ):
            return True

    return False


_LOGIN_PAGE_HTML = """<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <meta name="robots" content="noindex, nofollow" />
  <title>ورود امن · BTC-FILTER-PRIORITY</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    body {
      margin: 0;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      padding: 1.25rem;
      font-family: 'Vazirmatn', 'IRANSansX', 'Segoe UI', Tahoma, sans-serif;
      background:
        radial-gradient(circle at 15% 15%, rgba(14, 165, 233, 0.10), transparent 42%),
        radial-gradient(circle at 85% 85%, rgba(245, 158, 11, 0.12), transparent 42%),
        #f8fafc;
      color: #0f172a;
    }
    .card {
      width: 100%;
      max-width: 420px;
      background: #ffffff;
      border: 1px solid #cbd5e1;
      border-radius: 18px;
      box-shadow: 0 14px 34px -12px rgba(15, 23, 42, 0.12), 0 2px 6px rgba(15, 23, 42, 0.04);
      overflow: hidden;
    }
    .top-accent {
      height: 5px;
      background: linear-gradient(90deg, #0284c7 0%, #0f172a 50%, #f59e0b 100%);
    }
    .card-body {
      padding: 1.75rem 1.65rem 1.5rem;
    }
    .brand-row {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 0.75rem;
      margin-bottom: 1.1rem;
    }
    .brand-badge {
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      direction: ltr;
    }
    .brand-title {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.98rem;
      font-weight: 800;
      color: #0f172a;
      letter-spacing: -0.02em;
    }
    .ticker-pill {
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 0.68rem;
      font-weight: 800;
      background: #0f172a;
      color: #fbbf24;
      padding: 0.22rem 0.52rem;
      border-radius: 6px;
      direction: ltr;
    }
    h1 {
      margin: 0 0 0.4rem;
      font-size: 1.12rem;
      font-weight: 800;
      color: #0f172a;
    }
    .subtitle {
      margin: 0 0 1.25rem;
      font-size: 0.80rem;
      line-height: 1.65;
      color: #475569;
    }
    .field-label {
      display: block;
      font-size: 0.78rem;
      font-weight: 700;
      color: #334155;
      margin-bottom: 0.45rem;
    }
    .input-wrap {
      position: relative;
      display: flex;
      align-items: center;
    }
    .pw-input {
      width: 100%;
      height: 44px;
      padding: 0 2.85rem 0 0.9rem;
      border: 1.5px solid #cbd5e1;
      border-radius: 11px;
      font-size: 0.95rem;
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      color: #0f172a;
      background: #f8fafc;
      direction: ltr;
      text-align: left;
      transition: border-color 0.15s ease, box-shadow 0.15s ease, background 0.15s ease;
    }
    .pw-input::placeholder {
      font-family: 'Vazirmatn', 'IRANSansX', 'Segoe UI', Tahoma, sans-serif;
      font-size: 0.80rem;
      color: #94a3b8;
    }
    .pw-input:focus {
      outline: none;
      background: #ffffff;
      border-color: #0284c7;
      box-shadow: 0 0 0 3px rgba(2, 132, 199, 0.16);
    }
    .toggle-btn {
      position: absolute;
      right: 0.45rem;
      height: 32px;
      padding: 0 0.55rem;
      border: 1px solid #e2e8f0;
      border-radius: 8px;
      background: #ffffff;
      color: #475569;
      font-family: inherit;
      font-size: 0.72rem;
      font-weight: 700;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      gap: 0.25rem;
      transition: background 0.15s ease, color 0.15s ease;
    }
    .toggle-btn:hover {
      background: #f1f5f9;
      color: #0f172a;
    }
    .error-box {
      display: none;
      margin-top: 0.75rem;
      padding: 0.6rem 0.75rem;
      border-radius: 10px;
      border: 1px solid #fecdd3;
      background: #fff1f2;
      color: #be123c;
      font-size: 0.78rem;
      font-weight: 700;
      line-height: 1.5;
    }
    .error-box.visible {
      display: block;
    }
    .submit-btn {
      margin-top: 1.1rem;
      width: 100%;
      height: 44px;
      border: none;
      border-radius: 11px;
      background: #0369a1;
      color: #ffffff;
      font-family: inherit;
      font-size: 0.88rem;
      font-weight: 800;
      cursor: pointer;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.45rem;
      box-shadow: 0 2px 6px rgba(3, 105, 161, 0.25);
      transition: background 0.15s ease, opacity 0.15s ease;
    }
    .submit-btn:hover:not(:disabled) {
      background: #075985;
    }
    .submit-btn:disabled {
      opacity: 0.65;
      cursor: not-allowed;
    }
    .footer-note {
      margin-top: 1.1rem;
      padding-top: 0.85rem;
      border-top: 1px solid #f1f5f9;
      display: flex;
      align-items: center;
      justify-content: space-between;
      font-size: 0.71rem;
      color: #64748b;
    }
  </style>
</head>
<body>
  <main class="card" data-testid="btc-auth-login-card">
    <div class="top-accent"></div>
    <div class="card-body">
      <div class="brand-row">
        <div class="brand-badge">
          <svg width="28" height="28" viewBox="0 0 28 28" fill="none" aria-hidden="true">
            <rect x="1" y="1" width="26" height="26" rx="6" fill="rgba(2,132,199,0.10)" stroke="rgba(2,132,199,0.45)" stroke-width="1.2"/>
            <path d="M5 7h18l-6.5 7.5v5.5l-5 2v-7.5L5 7z" stroke="#0369a1" fill="rgba(2,132,199,0.16)" stroke-width="1.6" stroke-linejoin="round"/>
            <circle cx="20.5" cy="19.5" r="2.3" fill="#f59e0b"/>
          </svg>
          <span class="brand-title">BTC-FILTER-PRIORITY</span>
        </div>
        <span class="ticker-pill">KXBTCD · 17:00 ET</span>
      </div>

      <h1>قفل امنیتی ورود به داشبورد</h1>
      <p class="subtitle">
        دسترسی به موتور ۹۴ ستونی بیت‌کوین و پنل معاملاتی کالشی محافظت شده است. لطفاً رمز عبور سیستم را وارد نمایید.
      </p>

      <form id="btc-login-form" autocomplete="on" novalidate>
        <label class="field-label" for="app-password-input">رمز عبور دسترسی</label>
        <div class="input-wrap">
          <input
            id="app-password-input"
            name="password"
            type="password"
            class="pw-input"
            placeholder="Password..."
            autocomplete="current-password"
            autofocus
            required
          />
          <button
            id="toggle-password-visibility"
            type="button"
            class="toggle-btn"
            aria-label="نمایش یا مخفی کردن رمز عبور"
          >
            نمایش
          </button>
        </div>

        <div id="login-error-msg" class="error-box" role="alert"></div>

        <button id="login-submit-btn" type="submit" class="submit-btn">
          <span>🔒 ورود به داشبورد</span>
        </button>
      </form>

      <div class="footer-note">
        <span>نشست امن ۳۰ روزه · HttpOnly</span>
        <span dir="ltr">HMAC-SHA256</span>
      </div>
    </div>
  </main>

  <script>
    (function () {
      var form = document.getElementById('btc-login-form');
      var input = document.getElementById('app-password-input');
      var toggleBtn = document.getElementById('toggle-password-visibility');
      var errBox = document.getElementById('login-error-msg');
      var submitBtn = document.getElementById('login-submit-btn');

      function showError(msg) {
        errBox.textContent = msg;
        errBox.classList.add('visible');
      }

      toggleBtn.addEventListener('click', function () {
        var isPw = input.type === 'password';
        input.type = isPw ? 'text' : 'password';
        toggleBtn.textContent = isPw ? 'مخفی' : 'نمایش';
        input.focus();
      });

      form.addEventListener('submit', function (ev) {
        ev.preventDefault();
        errBox.classList.remove('visible');
        var pw = input.value || '';
        if (!pw.trim()) {
          showError('لطفاً رمز عبور را وارد کنید.');
          input.focus();
          return;
        }
        submitBtn.disabled = true;
        fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'same-origin',
          cache: 'no-store',
          body: JSON.stringify({ password: pw })
        })
          .then(function (res) {
            return res.json().catch(function () { return {}; }).then(function (body) {
              return { ok: res.ok, status: res.status, body: body };
            });
          })
          .then(function (result) {
            if (result.ok) {
              window.location.reload();
              return;
            }
            submitBtn.disabled = false;
            showError((result.body && result.body.detail) || 'رمز عبور واردشده نادرست است. لطفاً دوباره تلاش کنید.');
            input.select();
            input.focus();
          })
          .catch(function () {
            submitBtn.disabled = false;
            showError('خطا در برقراری ارتباط با سرور. لطفاً دوباره تلاش کنید.');
          });
      });
    })();
  </script>
</body>
</html>
"""


def _normalize_scale_mode_alias(data: Any) -> Any:
    if isinstance(data, dict) and "scale_mode" in data and "scaling_mode" not in data:
        return {**data, "scaling_mode": data["scale_mode"]}
    return data


# ---- Pydantic Request Models ----
class FilterStepModel(BaseModel):
    id: Optional[str] = None
    col_key: str
    mode: str = "categorical"  # 'categorical' | 'range' | 'exact'
    values: List[str] = Field(default_factory=list)
    min: Optional[float | str] = None
    max: Optional[float | str] = None
    tolerance: Optional[float | str] = None
    lock_target: bool = False
    negate: bool = False
    enabled: bool = True


class ChainStepModel(BaseModel):
    col_key: str
    mode: str = "exact"
    tolerance: float = 0.0
    enabled: bool = True
    label: Optional[str] = None


class ChainSaveRequest(BaseModel):
    chain_id: Optional[str] = None
    name: Optional[str] = None
    method_badge: Optional[str] = None
    order_mode: Optional[str] = None
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    steps: Optional[List[ChainStepModel]] = None
    reset_defaults: bool = False
    delete_chain_id: Optional[str] = None
    timeframe: str = "daily"


class AutoFilterFacetRequest(BaseModel):
    profile_id: Optional[str] = None
    col_key: str
    target_date: Optional[str] = None
    day_filter: str = "TARGET_DAY"
    include_today: bool = True
    filters: List[FilterStepModel] = Field(default_factory=list)
    search: str = ""
    limit: int = 250
    timeframe: str = "daily"


class ManualDayQueryRequest(BaseModel):
    profile_id: Optional[str] = None
    target_date: Optional[str] = None
    day_filter: str = "TARGET_DAY"
    include_today: bool = True
    filters: List[FilterStepModel] = Field(default_factory=list)
    date_search: str = ""
    page: int = 1
    page_size: int = 20
    full_columns: bool = False
    extra_dropdown_cols: List[str] = Field(default_factory=list)
    custom_base_price: Optional[float] = None
    scaling_mode: str = "pct"
    strike_step: Optional[float] = None
    custom_strike: Optional[float] = None
    consensus_sizing_enabled: bool = True
    simulator_market_cents: Optional[float] = None
    timeframe: str = "daily"

    _alias_scale = model_validator(mode="before")(_normalize_scale_mode_alias)


class AutoRunRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    target_date: Optional[str] = None
    include_today: bool = False
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    method_badge: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    use_consensus: Optional[bool] = None
    custom_base_price: Optional[float] = None
    scaling_mode: str = "pct"
    strike_step: Optional[float] = None
    custom_strike: Optional[float] = None
    consensus_sizing_enabled: bool = True
    simulator_market_cents: Optional[float] = None
    timeframe: str = "daily"

    _alias_scale = model_validator(mode="before")(_normalize_scale_mode_alias)


class WeeklyScheduleRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    window: str = "1m"
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    include_pending_52: bool = True
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    use_consensus: Optional[bool] = None
    scaling_mode: str = "pct"
    timeframe: str = "daily"

    _alias_scale = model_validator(mode="before")(_normalize_scale_mode_alias)


class OptimizerRequest(BaseModel):
    profile_id: Optional[str] = None
    min_samples: int = 5
    max_steps: int = 6
    require_day_first: bool = False
    target_window: str = "composite"
    timeframe: str = "daily"


class WorkbenchQueryRequest(BaseModel):
    profile_id: Optional[str] = None
    chain_id: Optional[str] = None
    filters: List[FilterStepModel] = Field(default_factory=list)
    target_date: Optional[str] = None
    walk_forward: bool = False
    daily_only: bool = True
    include_pending_in_grid: bool = True
    page: int = 1
    page_size: int = 50
    sort_by: str = "Date"
    sort_dir: str = "DESC"
    search_text: str = ""
    full_columns: bool = False
    day_filter: Optional[str] = None
    custom_base_price: Optional[float] = None
    scaling_mode: str = "pct"
    strike_step: Optional[float] = None
    custom_strike: Optional[float] = None
    consensus_sizing_enabled: bool = True
    simulator_market_cents: Optional[float] = None
    timeframe: str = "daily"

    _alias_scale = model_validator(mode="before")(_normalize_scale_mode_alias)


class ScannerRequest(BaseModel):
    profile_id: Optional[str] = None
    target_date: Optional[str] = None
    min_win_rate: float = 80.0
    min_samples: int = 15
    max_combo_size: int = 3
    walk_forward: bool = False
    daily_only: bool = True
    direction_filter: str = "ALL"
    limit: int = 60


class ProfileCreateRequest(BaseModel):
    profile_id: Optional[str] = None
    name: str
    symbol: Optional[str] = None
    spreadsheet_url: str
    sheet_tab: str
    gid: Optional[str] = None
    kalshi_daily_series: Optional[str] = None
    kalshi_weekly_series: Optional[str] = None
    auto_sync: bool = False


class ProfileActivateRequest(BaseModel):
    profile_id: str


class FormulaCreateRequest(BaseModel):
    name: str
    description: str = ""
    expected_dir: Optional[str] = None
    filters: List[FilterStepModel]


class FormulaUpdateRequest(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    enabled: Optional[bool] = None
    expected_dir: Optional[str] = None
    filters: Optional[List[FilterStepModel]] = None


class FormulaReorderRequest(BaseModel):
    ordered_ids: List[str]


class KalshiConfigRequest(BaseModel):
    api_key_id: Optional[str] = None
    private_key_pem: Optional[str] = None
    env: Optional[str] = None
    paper_bankroll_usd: Optional[float] = None
    max_order_usd: Optional[float] = None
    max_daily_exposure_usd: Optional[float] = None
    test_connection: bool = True


class KalshiOrderRequest(BaseModel):
    mode: str = "dry_run"  # 'dry_run' | 'live'
    ticker: str
    side: str = "YES"  # 'YES' | 'NO'
    action: str = "buy"  # 'buy' | 'sell'
    count: int = 1
    price_cents: int
    time_in_force: str = "good_till_canceled"
    confirm_live: bool = False
    auto_tp_cents: Optional[int] = None
    target_date: Optional[str] = None
    strike_type: Optional[str] = None
    floor_strike: Optional[float] = None
    cap_strike: Optional[float] = None
    fair_cents: Optional[float] = None
    predicted_dir: Optional[str] = None
    total_twins: Optional[int] = None
    win_twins: Optional[int] = None
    require_3of3_lock: bool = False
    consensus_agree_count: Optional[int] = None
    consensus_total_evaluated: Optional[int] = None
    prevent_duplicate_event: bool = True
    timeframe: Optional[str] = None
    chain_id: Optional[str] = None


class KalshiBarbellLegModel(BaseModel):
    role: Optional[str] = None
    role_label: Optional[str] = None
    weight_pct: Optional[int] = None
    ticker: str
    side: str = "YES"
    count: int
    price_cents: int
    bid_cents: Optional[int] = None
    current_ask_cents: Optional[int] = None
    nominal_strike: Optional[float] = None
    time_in_force: str = "good_till_canceled"
    auto_tp_cents: Optional[int] = None
    strike_type: Optional[str] = None
    floor_strike: Optional[float] = None
    cap_strike: Optional[float] = None
    fair_cents: Optional[float] = None
    total_twins: Optional[int] = None
    win_twins: Optional[int] = None


class KalshiBarbellRequest(BaseModel):
    mode: str = "dry_run"
    legs: List[KalshiBarbellLegModel]
    confirm_live: bool = False
    target_date: Optional[str] = None
    predicted_dir: Optional[str] = None
    timeframe: Optional[str] = None
    chain_id: Optional[str] = None
    use_dual_pullback_v1: bool = False
    use_strategy4: bool = False
    auto_tp_enabled: bool = False
    maker_first_enabled: bool = True
    maker_wait_sec: float = 5.0


class AutoPilotConfigRequest(BaseModel):
    enabled: Optional[bool] = None
    execution_mode: Optional[str] = None  # 'DRY_RUN' | 'LIVE'
    strategy_mode: Optional[str] = None  # 'DUAL_ATM_PULLBACK_V1' | 'LEGACY_STRATEGY4_2TRANCHE'
    daily_enabled: Optional[bool] = None
    weekly_enabled: Optional[bool] = None
    daily_chain_id: Optional[str] = None
    weekly_chain_id: Optional[str] = None
    entry_window_start_et: Optional[str] = None
    entry_window_cutoff_et: Optional[str] = None
    poll_interval_sec: Optional[int] = None
    min_consensus_level: Optional[str] = None  # 'ANY' | 'CAUTIOUS' | 'STRONG' | 'FULL'
    min_net_edge_cents: Optional[float] = None
    min_ev_per_dollar: Optional[float] = None
    max_budget_usd: Optional[float] = None
    daily_max_budget_usd: Optional[float] = None
    weekly_max_budget_usd: Optional[float] = None
    consensus_sizing_enabled: Optional[bool] = None
    smart_sizing_enabled: Optional[bool] = None
    anchor_two_tranche_enabled: Optional[bool] = None
    tranche1_weight: Optional[float] = None
    anti_chase_max_atr: Optional[float] = None
    gift_boost_atr: Optional[float] = None
    auto_tp_enabled: Optional[bool] = None
    maker_first_enabled: Optional[bool] = None
    maker_wait_sec: Optional[float] = None
    auto_sync_sheets: Optional[bool] = None


class AutoPilotRunNowRequest(BaseModel):
    ignore_time_window: bool = True
    reset_day_lock: bool = False
    now_utc: Optional[str] = None


def create_app(data_dir: Optional[Path] = None) -> FastAPI:
    storage = StorageManager(data_dir=data_dir)
    engine = DuckDBEngine()
    smart_engine = SmartNarrowingEngine()
    kalshi_manager = KalshiTradingManager(data_dir=storage.data_dir)

    def _invalidate_profile_caches(profile_id: str) -> None:
        engine.invalidate(profile_id)
        smart_engine.invalidate(profile_id)

    price_sync_manager = BitcoinPriceSyncManager(
        storage=storage,
        invalidate_profile_fn=_invalidate_profile_caches,
    )

    def _sync_gsheet_with_1700_settlement(prof: Dict[str, Any], trigger_tag: str) -> Dict[str, Any]:
        raw_rows, auth_mode = fetch_google_sheet_readonly(
            spreadsheet_url_or_id=prof["spreadsheet_url"],
            sheet_tab=prof["sheet_tab"],
            gid=prof.get("gid"),
        )
        pq_path = storage.parquet_path(prof["id"])
        staged_pq = pq_path.with_name(f".gsheet_stage_{pq_path.name}")
        try:
            summary = rows_to_parquet(raw_rows, staged_pq, source_label=f"gsheet:{auth_mode}")
            if not os.environ.get("PYTEST_CURRENT_TEST"):
                try:
                    from .price_sync import (
                        fetch_btc_1700_ny_closes_resilient,
                        latest_closed_1700_et_date,
                        settle_parquet_closed_candles_in_place,
                    )

                    now_u = datetime.datetime.now(datetime.timezone.utc)
                    cutoff_d = latest_closed_1700_et_date(now_u)
                    closes_m, _ = fetch_btc_1700_ny_closes_resilient(
                        cutoff_d - datetime.timedelta(days=45),
                        cutoff_d,
                        now_utc=now_u,
                    )
                    if closes_m:
                        settle_parquet_closed_candles_in_place(
                            staged_pq,
                            closes_m,
                            settled_cutoff_iso=cutoff_d.isoformat(),
                        )
                except Exception:
                    pass
            os.replace(staged_pq, pq_path)
        finally:
            if staged_pq.exists():
                try:
                    staged_pq.unlink()
                except Exception:
                    pass
        storage.update_profile_sync_meta(prof["id"], f"gsheet:{auth_mode}")
        if not os.environ.get("PYTEST_CURRENT_TEST"):
            try:
                price_sync_manager.sync_closed_1700_candles(
                    profile_id=prof["id"],
                    trigger_source=trigger_tag,
                )
            except Exception:
                pass
        engine.invalidate(prof["id"])
        smart_engine.invalidate(prof["id"])
        return {"synced": True, "summary": summary, "auth_mode": auth_mode}

    def _autopilot_sync_sheets(profile_id: str) -> Dict[str, Any]:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return {"synced": False, "skipped_pytest": True}
        prof = storage.get_profile(profile_id)
        if not str(prof.get("spreadsheet_url") or "").strip():
            return {"synced": False, "skipped_no_sheet_url": True}
        return _sync_gsheet_with_1700_settlement(prof, "POST_GSHEET_AUTO_SYNC")

    autopilot = AutoPilotScheduler(
        storage=storage,
        engine=engine,
        smart_engine=smart_engine,
        kalshi_manager=kalshi_manager,
        sync_profile_fn=_autopilot_sync_sheets,
        price_sync_manager=price_sync_manager,
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        await autopilot.start_background_loop()
        try:
            yield
        finally:
            await autopilot.stop_background_loop()

    app = FastAPI(
        title="BTC-FILTER-PRIORITY",
        version=__version__,
        description="100% Database-Driven 94-Column DuckDB/Parquet Bitcoin (BTCUSD · KXBTCD 17:00 ET) Smart Narrowing & Priority Engine (Zero External Coupling)",
        default_response_class=SafeJSONResponse,
        lifespan=lifespan,
    )
    app.state.storage = storage
    app.state.engine = engine
    app.state.smart_engine = smart_engine
    app.state.kalshi_manager = kalshi_manager
    app.state.price_sync_manager = price_sync_manager
    app.state.autopilot = autopilot

    @app.middleware("http")
    async def app_password_auth_middleware(request: Request, call_next: Any) -> Response:
        app_password = _get_app_password()
        if not app_password or request.method == "OPTIONS":
            return await call_next(request)

        path = request.url.path
        if (path == "/api/health" and request.method in ("GET", "HEAD")) or path in (
            "/api/auth/login",
            "/api/auth/logout",
            "/api/auth/status",
        ):
            return await call_next(request)

        if _is_request_authenticated(request, app_password):
            return await call_next(request)

        if path == "/api" or path.startswith("/api/"):
            return SafeJSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "detail": "احراز هویت الزامی است. لطفاً رمز عبور سیستم را وارد کنید.",
                },
                headers={"Cache-Control": "no-store"},
            )

        return HTMLResponse(
            content=_LOGIN_PAGE_HTML,
            status_code=200,
            headers={"Cache-Control": "no-store"},
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(Exception)
    async def global_exception_handler(_req: Request, exc: Exception) -> SafeJSONResponse:
        if isinstance(exc, HTTPException):
            return SafeJSONResponse(status_code=exc.status_code, content={"ok": False, "detail": exc.detail})
        return SafeJSONResponse(
            status_code=500,
            content={"ok": False, "detail": f"خطای داخلی سرور: {str(exc)}"},
        )

    def _resolve_active_parquet(profile_id: Optional[str] = None) -> tuple[Dict[str, Any], Path]:
        try:
            prof = storage.get_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        pq_path = storage.parquet_path(prof["id"])
        if not pq_path.exists():
            raise HTTPException(
                status_code=404,
                detail=(
                    f"فایل Parquet برای پروفایل '{prof['name']}' هنوز ساخته نشده است. "
                    "لطفاً روی «Sync از Google Sheet» یا «آپلود اکسل (.xlsx)» کلیک کنید."
                ),
            )
        return prof, pq_path

    # ---- Optional Dynamic APP_PASSWORD Authentication Endpoints ----
    @app.get("/api/auth/status")
    def api_auth_status(request: Request) -> Response:
        app_password = _get_app_password()
        auth_enabled = bool(app_password)
        authenticated = _is_request_authenticated(request, app_password) if auth_enabled else True
        return SafeJSONResponse(
            status_code=200,
            content={"auth_enabled": auth_enabled, "authenticated": authenticated},
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/auth/login")
    async def api_auth_login(request: Request) -> Response:
        app_password = _get_app_password()
        no_store = {"Cache-Control": "no-store"}
        if not app_password:
            return SafeJSONResponse(
                status_code=200,
                content={"ok": True, "auth_enabled": False, "authenticated": True},
                headers=no_store,
            )

        submitted_pw = ""
        ctype = request.headers.get("content-type", "").lower()
        try:
            if "application/json" in ctype:
                body = await request.json()
                if isinstance(body, dict):
                    submitted_pw = str(body.get("password") or "")
            elif "application/x-www-form-urlencoded" in ctype or "multipart/form-data" in ctype:
                form_data = await request.form()
                submitted_pw = str(form_data.get("password") or "")
            else:
                raw_bytes = await request.body()
                if raw_bytes:
                    parsed = json.loads(raw_bytes.decode("utf-8"))
                    if isinstance(parsed, dict):
                        submitted_pw = str(parsed.get("password") or "")
        except Exception:
            submitted_pw = ""

        if not submitted_pw or not hmac.compare_digest(
            submitted_pw.encode("utf-8"),
            app_password.encode("utf-8"),
        ):
            return SafeJSONResponse(
                status_code=401,
                content={
                    "ok": False,
                    "authenticated": False,
                    "detail": "رمز عبور واردشده نادرست است. لطفاً دوباره تلاش کنید.",
                },
                headers=no_store,
            )

        token = _derive_auth_cookie_token(app_password)
        resp = SafeJSONResponse(
            status_code=200,
            content={"ok": True, "auth_enabled": True, "authenticated": True},
            headers=no_store,
        )
        resp.set_cookie(
            key=AUTH_COOKIE_NAME,
            value=token,
            max_age=AUTH_COOKIE_MAX_AGE,
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
            path="/",
        )
        return resp

    @app.post("/api/auth/logout")
    def api_auth_logout(request: Request) -> Response:
        resp = SafeJSONResponse(
            status_code=200,
            content={"ok": True, "authenticated": False},
            headers={"Cache-Control": "no-store"},
        )
        resp.delete_cookie(
            key=AUTH_COOKIE_NAME,
            path="/",
            httponly=True,
            samesite="lax",
            secure=_is_https_request(request),
        )
        return resp

    # ---- Health & Schema ----
    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        state = storage.load_profiles_state()
        active_id = state["active_profile_id"]
        pq_path = storage.parquet_path(active_id)
        audit: Optional[Dict[str, Any]] = None
        if pq_path.exists():
            full_audit = engine.get_dataset_audit(active_id, pq_path)
            audit = {k: v for k, v in full_audit.items() if k not in ("dates", "weekly_dates")}
        ap_cfg = autopilot.get_config()
        k_pub = kalshi_manager.get_public_status()
        return {
            "ok": True,
            "service": "BTC-FILTER-PRIORITY",
            "version": __version__,
            "architecture": "100% Database-Driven · Zero Coupling",
            "duckdb_version": duckdb.__version__,
            "data_dir": str(storage.data_dir),
            "active_profile_id": active_id,
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
            "dataset": audit,
            "price_sync": price_sync_manager.get_status(),
            "autopilot_summary": {
                "enabled": bool(ap_cfg.get("enabled")),
                "execution_mode": ap_cfg.get("execution_mode"),
                "daily_enabled": bool(ap_cfg.get("daily_enabled")),
                "weekly_enabled": bool(ap_cfg.get("weekly_enabled")),
                "daily_max_budget_usd": ap_cfg.get("daily_max_budget_usd"),
                "weekly_max_budget_usd": ap_cfg.get("weekly_max_budget_usd"),
                "weekly_chain_id": ap_cfg.get("weekly_chain_id"),
                "strategy_mode": ap_cfg.get("strategy_mode"),
                "kalshi_connected": bool(k_pub.get("connected")),
                "kalshi_env": k_pub.get("env"),
                "max_order_usd": k_pub.get("max_order_usd"),
                "max_daily_exposure_usd": k_pub.get("max_daily_exposure_usd"),
            },
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }

    @app.get("/api/schema")
    def api_schema() -> Dict[str, Any]:
        return {
            "ok": True,
            "columns_count": len(COLUMNS_94),
            "groups": [{"id": gid, "title": title} for gid, title in GROUP_TITLES.items()],
            "drawers": [{"id": did, "title": title} for did, title in DRAWER_TITLES.items()],
            "key_grid_columns": KEY_GRID_COLUMNS,
            "columns": [c.to_dict() for c in COLUMNS_94],
        }

    # ---- Profiles & Sync / Upload ----
    @app.get("/api/profiles")
    def api_list_profiles() -> Dict[str, Any]:
        state = storage.load_profiles_state()
        active_id = state["active_profile_id"]
        pq_path = storage.parquet_path(active_id)
        audit = None
        if pq_path.exists():
            audit = engine.get_dataset_audit(active_id, pq_path)
        return {
            "ok": True,
            **state,
            "active_audit": audit,
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
        }

    @app.post("/api/profiles")
    def api_upsert_profile(payload: ProfileCreateRequest) -> Dict[str, Any]:
        try:
            prof = storage.upsert_profile(
                name=payload.name,
                spreadsheet_url=payload.spreadsheet_url,
                sheet_tab=payload.sheet_tab,
                profile_id=payload.profile_id,
                symbol=payload.symbol,
                gid=payload.gid,
                kalshi_daily_series=payload.kalshi_daily_series,
                kalshi_weekly_series=payload.kalshi_weekly_series,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        sync_result = None
        sync_error = None
        if payload.auto_sync:
            try:
                raw_rows, auth_mode = fetch_google_sheet_readonly(
                    spreadsheet_url_or_id=prof["spreadsheet_url"],
                    sheet_tab=prof["sheet_tab"],
                    gid=prof.get("gid"),
                )
                pq_path = storage.parquet_path(prof["id"])
                sync_result = rows_to_parquet(raw_rows, pq_path, source_label=f"gsheet:{auth_mode}")
                storage.update_profile_sync_meta(prof["id"], f"gsheet:{auth_mode}")
                engine.invalidate(prof["id"])
            except Exception as exc:
                sync_error = str(exc)

        state = storage.load_profiles_state()
        return {
            "ok": True,
            "profile": storage.get_profile(prof["id"]),
            "sync_result": sync_result,
            "sync_error": sync_error,
            **state,
        }

    @app.post("/api/profiles/activate")
    def api_activate_profile(payload: ProfileActivateRequest) -> Dict[str, Any]:
        try:
            state = storage.set_active_profile(payload.profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        pq_path = storage.parquet_path(state["active_profile_id"])
        audit = engine.get_dataset_audit(state["active_profile_id"], pq_path) if pq_path.exists() else None
        return {"ok": True, **state, "active_audit": audit}

    @app.delete("/api/profiles/{profile_id}")
    def api_delete_profile(profile_id: str) -> Dict[str, Any]:
        try:
            state = storage.delete_profile(profile_id)
            engine.invalidate(profile_id)
            smart_engine.invalidate(profile_id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, **state}

    @app.post("/api/datasets/{profile_id}/sync")
    def api_sync_dataset(profile_id: str) -> Dict[str, Any]:
        try:
            prof = storage.get_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        try:
            res_sync = _sync_gsheet_with_1700_settlement(prof, "POST_GSHEET_MANUAL_SYNC")
            summary = res_sync["summary"]
            pq_path = storage.parquet_path(prof["id"])
            audit = engine.get_dataset_audit(prof["id"], pq_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))

        return {
            "ok": True,
            "message": f"همگام‌سازی Read-Only از تب '{prof['sheet_tab']}' با موفقیت انجام و در Parquet ذخیره شد.",
            "summary": summary,
            "audit": audit,
            "profile": storage.get_profile(prof["id"]),
        }

    @app.post("/api/datasets/{profile_id}/upload")
    async def api_upload_dataset(
        profile_id: str,
        file: UploadFile = File(...),
        sheet_tab: Optional[str] = Form(default=None),
    ) -> Dict[str, Any]:
        try:
            prof = storage.get_profile(profile_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

        fname = (file.filename or "").lower()
        raw_bytes = await file.read()
        if not raw_bytes:
            raise HTTPException(status_code=400, detail="فایل آپلودشده خالی است.")

        try:
            if fname.endswith(".csv") or fname.endswith(".tsv"):
                text = raw_bytes.decode("utf-8-sig", errors="replace")
                raw_rows = parse_csv_text(text)
                used_sheet = file.filename or "CSV"
            elif fname.endswith(".xlsx") or fname.endswith(".xlsm"):
                preferred = (sheet_tab or "").strip() or prof.get("sheet_tab")
                raw_rows, used_sheet = parse_xlsx_bytes(raw_bytes, preferred_sheet=preferred)
            else:
                raise ValueError("فرمت فایل باید .xlsx یا .csv باشد.")

            pq_path = storage.parquet_path(prof["id"])
            summary = rows_to_parquet(raw_rows, pq_path, source_label=f"upload:{used_sheet}")
            storage.update_profile_sync_meta(prof["id"], f"upload:{used_sheet}")
            engine.invalidate(prof["id"])
            smart_engine.invalidate(prof["id"])
            audit = engine.get_dataset_audit(prof["id"], pq_path)
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"خطا در پردازش فایل آپلودشده: {exc}")

        return {
            "ok": True,
            "message": f"فایل '{file.filename}' (تب '{used_sheet}') با موفقیت به Parquet تبدیل و بارگذاری شد.",
            "summary": summary,
            "audit": audit,
            "profile": storage.get_profile(prof["id"]),
        }

    # ---- Audit & Workbench Metadata ----
    @app.get("/api/audit")
    def api_audit(profile_id: Optional[str] = Query(default=None)) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id)
        audit = engine.get_dataset_audit(prof["id"], pq_path)
        return {"ok": True, "profile": prof, "audit": audit}

    @app.get("/api/workbench/columns")
    def api_workbench_columns(
        profile_id: Optional[str] = Query(default=None),
        target_date: Optional[str] = Query(default=None),
        daily_only: bool = Query(default=True),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id)
        res = engine.get_columns_workbench(
            profile_id=prof["id"],
            parquet_path=pq_path,
            target_date=target_date,
            daily_only=daily_only,
        )
        return {"ok": True, "profile": prof, **res}

    # ---- Core Filter Query (Funnel + 4 KPIs + Target Verdict + Grid) ----
    @app.post("/api/workbench/query")
    def api_workbench_query(payload: WorkbenchQueryRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        try:
            res = engine.query_workbench(
                profile_id=prof["id"],
                parquet_path=pq_path,
                filters=[f.model_dump() for f in payload.filters],
                target_date=payload.target_date,
                walk_forward=payload.walk_forward,
                daily_only=payload.daily_only,
                include_pending_in_grid=payload.include_pending_in_grid,
                page=payload.page,
                page_size=payload.page_size,
                sort_by=payload.sort_by,
                sort_dir=payload.sort_dir,
                search_text=payload.search_text,
                full_columns=payload.full_columns,
            )
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/workbench/query")
    def api_workbench_query_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = WorkbenchQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid query payload: {exc}")
        return api_workbench_query(parsed)

    # ---- Auto-Rule Scanner 80%+ ----
    @app.post("/api/scanner/scan")
    def api_scanner_scan(payload: ScannerRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        res = engine.scan_target_rules(
            profile_id=prof["id"],
            parquet_path=pq_path,
            target_date=payload.target_date,
            min_win_rate=payload.min_win_rate,
            min_samples=payload.min_samples,
            max_combo_size=payload.max_combo_size,
            walk_forward=payload.walk_forward,
            daily_only=payload.daily_only,
            direction_filter=payload.direction_filter,
            limit=payload.limit,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/scanner/scan")
    def api_scanner_scan_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = ScannerRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid scanner payload: {exc}")
        return api_scanner_scan(parsed)

    # ---- Priority Formula Bank & 52-Day Forward Radar ----
    @app.get("/api/formulas")
    def api_get_formulas_and_radar(
        profile_id: Optional[str] = Query(default=None),
        walk_forward: bool = Query(default=False),
        target_date: Optional[str] = Query(default=None),
        daily_only: bool = Query(default=True),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id)
        formulas = storage.load_formulas()
        res = engine.evaluate_formulas_and_radar(
            profile_id=prof["id"],
            parquet_path=pq_path,
            formulas=formulas,
            walk_forward=walk_forward,
            target_date=target_date,
            daily_only=daily_only,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.post("/api/formulas")
    def api_create_formula(payload: FormulaCreateRequest) -> Dict[str, Any]:
        if not payload.filters:
            raise HTTPException(status_code=400, detail="حداقل یک فیلتر فعال برای ذخیره فرمول لازم است.")
        created = storage.add_formula(
            name=payload.name,
            description=payload.description,
            expected_dir=payload.expected_dir,
            filters=[f.model_dump() for f in payload.filters],
        )
        return {"ok": True, "formula": created}

    @app.put("/api/formulas/reorder")
    def api_reorder_formulas(payload: FormulaReorderRequest) -> Dict[str, Any]:
        formulas = storage.reorder_formulas(payload.ordered_ids)
        return {"ok": True, "formulas": formulas}

    @app.post("/api/formulas/reset-defaults")
    def api_reset_default_formulas() -> Dict[str, Any]:
        formulas = storage.reset_default_formulas()
        return {"ok": True, "formulas": formulas}

    @app.put("/api/formulas/{formula_id}")
    def api_update_formula(formula_id: str, payload: FormulaUpdateRequest) -> Dict[str, Any]:
        patch = payload.model_dump(exclude_unset=True)
        if "filters" in patch and patch["filters"] is not None:
            patch["filters"] = [
                f.model_dump() if hasattr(f, "model_dump") else f for f in patch["filters"]
            ]
        try:
            updated = storage.update_formula(formula_id, patch)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return {"ok": True, "formula": updated}

    @app.delete("/api/formulas/{formula_id}")
    def api_delete_formula(formula_id: str) -> Dict[str, Any]:
        formulas = storage.delete_formula(formula_id)
        return {"ok": True, "formulas": formulas}

    # ---- 4-Sheet Excel (.xlsx) Export (Including Kalshi_Targets_Strikes) ----
    @app.post("/api/export/xlsx")
    def api_export_xlsx(payload: WorkbenchQueryRequest) -> Response:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        formulas = storage.load_formulas()
        dumped_filters = [f.model_dump() for f in payload.filters]
        is_weekly = str(payload.timeframe or "daily").strip().lower() == "weekly"
        eff_tf = "weekly" if is_weekly else "daily"
        chains_state_exp = storage.load_chains_state(timeframe=eff_tf)
        req_ens_id = (
            payload.chain_id
            if (payload.chain_id and payload.chain_id in ALL_ENSEMBLE_CHAIN_IDS)
            else (
                chains_state_exp["active_chain"]["id"]
                if (not dumped_filters and chains_state_exp["active_chain"].get("is_ensemble"))
                else None
            )
        )
        if req_ens_id:
            export_kalshi = smart_engine.run_auto_for_target(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=payload.target_date,
                chain_steps=[],
                include_today=not payload.walk_forward,
                custom_base_price=payload.custom_base_price,
                scaling_mode=payload.scaling_mode,
                strike_step=payload.strike_step,
                custom_strike=payload.custom_strike,
                timeframe=eff_tf,
                reference_chains=chains_state_exp["chains"],
                ensemble_id=req_ens_id,
            ).get("kalshi_targets")
        else:
            export_kalshi = smart_engine.query_manual_day(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=payload.target_date,
                day_filter=payload.day_filter or "ALL",
                include_today=not payload.walk_forward,
                filters=dumped_filters,
                custom_base_price=payload.custom_base_price,
                scaling_mode=payload.scaling_mode,
                strike_step=payload.strike_step,
                custom_strike=payload.custom_strike,
                timeframe=eff_tf,
            ).get("kalshi_targets")

        xlsx_bytes = engine.export_filtered_xlsx(
            profile=prof,
            parquet_path=pq_path,
            filters=dumped_filters,
            formulas=formulas,
            target_date=payload.target_date,
            walk_forward=payload.walk_forward,
            daily_only=payload.daily_only and not is_weekly,
            weekly_only=is_weekly,
            kalshi_targets=export_kalshi,
        )
        t_str = (payload.target_date or "latest").replace("-", "")
        tf_tag = "_WEEKLY" if is_weekly else ""
        filename = f"BTC_FILTER_PRIORITY_{prof['id'].upper()}{tf_tag}_{t_str}.xlsx"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @app.get("/api/export/xlsx")
    def api_export_xlsx_get(q: str = Query(default="{}")) -> Response:
        try:
            parsed = WorkbenchQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid export payload: {exc}")
        return api_export_xlsx(parsed)

    # ---- Smart Narrowing Priority Chains, 94-Col Excel AutoFilter, Manual Day Tab, Auto Run, Weekly Schedule & Optimizer ----
    def _build_chains_response(timeframe: str, profile_id: Optional[str] = None) -> Dict[str, Any]:
        st = storage.load_chains_state(timeframe=timeframe)
        col_defaults: Dict[str, Dict[str, Any]] = {}
        try:
            prof, pq_path = _resolve_active_parquet(profile_id)
            col_defaults = smart_engine.get_column_default_tolerances(
                profile_id=prof["id"],
                parquet_path=pq_path,
                timeframe=st["timeframe"],
            )
        except Exception:
            col_defaults = {}
        return {
            "ok": True,
            "core_3x3_columns": CORE_3X3_COLUMNS,
            "column_defaults": col_defaults,
            **st,
        }

    @app.get("/api/priority-chains")
    @app.get("/api/chains")
    def api_get_priority_chains(
        timeframe: str = Query(default="daily"),
        profile_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        return _build_chains_response(timeframe=timeframe, profile_id=profile_id)

    def _attach_col_defaults_to_chain_state(state: Dict[str, Any]) -> Dict[str, Any]:
        col_defaults: Dict[str, Dict[str, Any]] = {}
        try:
            prof, pq_path = _resolve_active_parquet(None)
            col_defaults = smart_engine.get_column_default_tolerances(
                profile_id=prof["id"],
                parquet_path=pq_path,
                timeframe=state["timeframe"],
            )
        except Exception:
            col_defaults = {}
        return {"ok": True, "column_defaults": col_defaults, **state}

    @app.post("/api/priority-chains")
    @app.post("/api/chains")
    def api_save_priority_chain(payload: ChainSaveRequest) -> Dict[str, Any]:
        steps_dumped = [s.model_dump() for s in payload.steps] if payload.steps is not None else None
        try:
            state = storage.save_chain_or_activate(
                chain_id=payload.chain_id,
                name=payload.name,
                method_badge=payload.method_badge,
                order_mode=payload.order_mode,
                min_samples=payload.min_samples,
                max_cap=payload.max_cap,
                steps=steps_dumped,
                reset_defaults=payload.reset_defaults,
                delete_chain_id=payload.delete_chain_id,
                timeframe=payload.timeframe,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return _attach_col_defaults_to_chain_state(state)

    @app.put("/api/priority-chains")
    @app.put("/api/chains")
    @app.put("/api/priority-chains/{chain_id}")
    @app.put("/api/chains/{chain_id}")
    def api_put_priority_chain(
        payload: Optional[ChainSaveRequest] = None,
        chain_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        eff_payload = payload or ChainSaveRequest()
        target_id = str(chain_id or eff_payload.chain_id or "").strip()
        if target_id in ALL_ENSEMBLE_CHAIN_IDS:
            raise HTTPException(
                status_code=400,
                detail="فرمول‌های توافقی چندپایه مجازی قفل (Read-Only) هستند و قابل ویرایش یا بازنویسی نمی‌باشند.",
            )
        if target_id in ALL_BUILTIN_CHAIN_IDS:
            raise HTTPException(
                status_code=400,
                detail="فرمول‌های پایه پیش‌فرض قفل هستند و قابل ویرایش یا بازنویسی نمی‌باشند.",
            )
        if not target_id:
            raise HTTPException(status_code=400, detail="شناسه فرمول جهت ویرایش مشخص نشده است.")
        steps_dumped = [s.model_dump() for s in eff_payload.steps] if eff_payload.steps is not None else None
        if all(
            v is None
            for v in (
                steps_dumped,
                eff_payload.name,
                eff_payload.method_badge,
                eff_payload.min_samples,
                eff_payload.order_mode,
                eff_payload.max_cap,
            )
        ):
            raise HTTPException(status_code=400, detail="هیچ فیلدی برای ویرایش فرمول ارسال نشده است.")
        try:
            state = storage.save_chain_or_activate(
                chain_id=target_id,
                name=eff_payload.name,
                method_badge=eff_payload.method_badge,
                order_mode=eff_payload.order_mode,
                min_samples=eff_payload.min_samples,
                max_cap=eff_payload.max_cap,
                steps=steps_dumped,
                timeframe=eff_payload.timeframe,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return _attach_col_defaults_to_chain_state(state)

    @app.delete("/api/priority-chains")
    @app.delete("/api/chains")
    @app.delete("/api/priority-chains/{chain_id}")
    @app.delete("/api/chains/{chain_id}")
    def api_delete_priority_chain(
        chain_id: Optional[str] = None,
        delete_chain_id: Optional[str] = Query(default=None),
        timeframe: str = Query(default="daily"),
    ) -> Dict[str, Any]:
        target_id = str(chain_id or delete_chain_id or "").strip()
        if not target_id:
            raise HTTPException(status_code=400, detail="شناسه فرمول جهت حذف مشخص نشده است.")
        try:
            state = storage.save_chain_or_activate(
                delete_chain_id=target_id,
                timeframe=timeframe,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return _attach_col_defaults_to_chain_state(state)

    @app.get("/api/ensemble-leaderboard")
    def api_get_ensemble_leaderboard(
        profile_id: Optional[str] = Query(default=None),
        timeframe: str = Query(default="daily"),
        target_date: Optional[str] = Query(default=None),
        include_self: bool = Query(default=False),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id)
        chains_state = storage.load_chains_state(timeframe=timeframe)
        res = smart_engine.compute_ensemble_leaderboard(
            profile_id=prof["id"],
            parquet_path=pq_path,
            chains_for_tf=chains_state["chains"],
            timeframe=timeframe,
            target_date=target_date,
            include_self=include_self,
            active_chain_id=chains_state["active_chain_id"],
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/priority-chains/consensus")
    @app.get("/api/chains/consensus")
    def api_get_formula_consensus(
        timeframe: str = Query(default="daily"),
        target_date: Optional[str] = Query(default=None),
        profile_id: Optional[str] = Query(default=None),
        window: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(profile_id)
        chains_state = storage.load_chains_state(timeframe=timeframe)
        res = smart_engine.compute_formula_consensus(
            profile_id=prof["id"],
            parquet_path=pq_path,
            chains_for_tf=chains_state["chains"],
            target_date=target_date,
            timeframe=timeframe,
            window=window,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.post("/api/autofilter/facet")
    def api_autofilter_facet(payload: AutoFilterFacetRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        try:
            res = smart_engine.get_autofilter_column_facet(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                col_key=payload.col_key,
                target_date=payload.target_date,
                day_filter=payload.day_filter,
                include_today=payload.include_today,
                filters=[f.model_dump() for f in payload.filters],
                search=payload.search,
                limit=payload.limit,
                timeframe=payload.timeframe,
            )
        except KeyError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/autofilter/facet")
    def api_autofilter_facet_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = AutoFilterFacetRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid autofilter facet payload: {exc}")
        return api_autofilter_facet(parsed)

    @app.post("/api/manual/query")
    def api_manual_day_query(payload: ManualDayQueryRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        chains_state = storage.load_chains_state(timeframe=payload.timeframe)
        res = smart_engine.query_manual_day(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            target_date=payload.target_date,
            day_filter=payload.day_filter,
            include_today=payload.include_today,
            filters=[f.model_dump() for f in payload.filters],
            date_search=payload.date_search,
            page=payload.page,
            page_size=payload.page_size,
            full_columns=payload.full_columns,
            extra_dropdown_cols=payload.extra_dropdown_cols,
            custom_base_price=payload.custom_base_price,
            scaling_mode=payload.scaling_mode,
            strike_step=payload.strike_step,
            custom_strike=payload.custom_strike,
            timeframe=payload.timeframe,
            reference_chains=chains_state["chains"],
            consensus_sizing_enabled=payload.consensus_sizing_enabled,
            simulator_market_cents=payload.simulator_market_cents,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/manual/query")
    def api_manual_day_query_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = ManualDayQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid manual query payload: {exc}")
        return api_manual_day_query(parsed)

    def _resolve_requested_chain(
        chains_state: Dict[str, Any],
        requested_chain_id: Optional[str],
    ) -> Dict[str, Any]:
        if requested_chain_id:
            clean_req = str(requested_chain_id).strip()
            found = next((c for c in chains_state["all_chains"] if c["id"] == clean_req), None)
            if found is not None:
                return found
        return chains_state["active_chain"]

    @app.post("/api/auto/run")
    def api_auto_run(payload: AutoRunRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        chains_state = storage.load_chains_state(timeframe=payload.timeframe)
        selected_chain = _resolve_requested_chain(chains_state, payload.chain_id)
        is_ens_chain = bool(selected_chain.get("is_ensemble") and payload.steps is None)
        eff_ens_id = selected_chain["id"] if is_ens_chain else None
        eff_tf = selected_chain["timeframe"] if is_ens_chain else payload.timeframe

        fallback_builtin = next(
            (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
            selected_chain,
        )
        default_steps = (
            fallback_builtin["steps"]
            if (selected_chain.get("is_empty") and not selected_chain.get("steps"))
            else selected_chain["steps"]
        )
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else default_steps
        min_s = payload.min_samples if payload.min_samples is not None else selected_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else selected_chain.get("max_cap")
        ord_m = payload.order_mode or selected_chain.get("order_mode", "priority")
        badge = payload.method_badge or selected_chain.get("method_badge", "BTC-MULTI-1Y")
        eff_use_consensus = (
            False
            if is_ens_chain
            else (
                payload.use_consensus
                if payload.use_consensus is not None
                else (payload.steps is None and payload.order_mode is None and payload.chain_id is None)
            )
        )

        res = smart_engine.run_auto_for_target(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            target_date=payload.target_date,
            chain_steps=steps,
            min_samples=min_s,
            max_cap=max_c,
            include_today=payload.include_today,
            method_badge=badge,
            order_mode=ord_m,
            custom_base_price=payload.custom_base_price,
            scaling_mode=payload.scaling_mode,
            strike_step=payload.strike_step,
            custom_strike=payload.custom_strike,
            timeframe=eff_tf,
            reference_chains=chains_state["chains"] if eff_tf == chains_state["timeframe"] else storage.load_chains_state(timeframe=eff_tf)["chains"],
            use_consensus=eff_use_consensus,
            ensemble_id=eff_ens_id,
            consensus_sizing_enabled=payload.consensus_sizing_enabled,
            simulator_market_cents=payload.simulator_market_cents,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/auto/run")
    def api_auto_run_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = AutoRunRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid auto run payload: {exc}")
        return api_auto_run(parsed)

    @app.post("/api/weekly/schedule")
    def api_weekly_schedule(payload: WeeklyScheduleRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        chains_state = storage.load_chains_state(timeframe=payload.timeframe)
        selected_chain = _resolve_requested_chain(chains_state, payload.chain_id)
        is_ens_chain = bool(selected_chain.get("is_ensemble") and payload.steps is None)
        eff_ens_id = selected_chain["id"] if is_ens_chain else None
        eff_tf = selected_chain["timeframe"] if is_ens_chain else payload.timeframe

        fallback_builtin = next(
            (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
            selected_chain,
        )
        default_steps = (
            fallback_builtin["steps"]
            if (selected_chain.get("is_empty") and not selected_chain.get("steps"))
            else selected_chain["steps"]
        )
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else default_steps
        min_s = payload.min_samples if payload.min_samples is not None else selected_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else selected_chain.get("max_cap")
        ord_m = payload.order_mode or selected_chain.get("order_mode", "priority")
        eff_use_consensus = (
            False
            if is_ens_chain
            else (
                payload.use_consensus
                if payload.use_consensus is not None
                else (payload.steps is None and payload.order_mode is None and payload.chain_id is None)
            )
        )

        res = smart_engine.run_weekly_schedule(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            chain_steps=steps,
            window=payload.window,
            min_samples=min_s,
            max_cap=max_c,
            order_mode=ord_m,
            include_pending_52=payload.include_pending_52,
            start_date=payload.start_date,
            end_date=payload.end_date,
            scaling_mode=payload.scaling_mode,
            timeframe=eff_tf,
            reference_chains=chains_state["chains"] if eff_tf == chains_state["timeframe"] else storage.load_chains_state(timeframe=eff_tf)["chains"],
            use_consensus=eff_use_consensus,
            ensemble_id=eff_ens_id,
        )
        return {"ok": True, "profile_id": prof["id"], "chain_name": selected_chain["name"], **res}

    @app.get("/api/weekly/schedule")
    def api_weekly_schedule_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = WeeklyScheduleRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid weekly schedule payload: {exc}")
        return api_weekly_schedule(parsed)

    @app.post("/api/optimizer/optimize")
    def api_optimizer_optimize(payload: OptimizerRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        res = smart_engine.optimize_priority_columns(
            profile_id=prof["id"],
            parquet_path=pq_path,
            conn=None,
            tbl="",
            min_samples=payload.min_samples,
            max_steps=payload.max_steps,
            require_day_first=payload.require_day_first,
            target_window=payload.target_window,
            timeframe=payload.timeframe,
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/optimizer/optimize")
    def api_optimizer_optimize_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = OptimizerRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid optimizer payload: {exc}")
        return api_optimizer_optimize(parsed)

    # ---- Level 2: Official Kalshi Trade API v2 Live Board, Auth, Portfolio & Execution ----
    @app.get("/api/kalshi/status")
    def api_kalshi_status() -> Dict[str, Any]:
        return {"ok": True, **kalshi_manager.get_public_status()}

    @app.post("/api/kalshi/config")
    def api_kalshi_save_config(payload: KalshiConfigRequest) -> Dict[str, Any]:
        try:
            res = kalshi_manager.save_config_and_test(
                api_key_id=payload.api_key_id,
                private_key_pem=payload.private_key_pem,
                env=payload.env,
                paper_bankroll_usd=payload.paper_bankroll_usd,
                max_order_usd=payload.max_order_usd,
                max_daily_exposure_usd=payload.max_daily_exposure_usd,
                test_connection=payload.test_connection,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, **res}

    @app.delete("/api/kalshi/config")
    def api_kalshi_delete_config() -> Dict[str, Any]:
        status = kalshi_manager.delete_saved_credentials()
        return {
            "ok": True,
            "status": status,
            "message": "کلید ذخیره‌شده Kalshi API از والیوم سرور پاک شد و سیستم به حالت Dry-Run برگشت.",
        }

    @app.get("/api/kalshi/portfolio")
    def api_kalshi_portfolio(
        profile_id: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        settled_map: Dict[str, float] = {}
        prefixes = ["KXBTCD", "KXBTC"]
        try:
            prof, pq_path = _resolve_active_parquet(profile_id)
            settled_map = smart_engine.get_settled_closes_map(prof["id"], pq_path)
            prefixes = [
                str(prof.get("kalshi_daily_series") or "KXBTCD"),
                str(prof.get("kalshi_weekly_series") or "KXBTCD"),
            ]
        except Exception:
            pass
        blotter = kalshi_manager.fetch_portfolio_blotter(
            settled_close_by_date=settled_map,
            gold_series_prefixes=prefixes,
        )
        return {"ok": True, **blotter}

    @app.get("/api/kalshi/markets")
    def api_kalshi_markets(
        profile_id: Optional[str] = Query(default=None),
        chain_id: Optional[str] = Query(default=None),
        target_date: Optional[str] = Query(default=None),
        event_ticker: Optional[str] = Query(default=None),
        scaling_mode: str = Query(default="pct"),
        custom_base_price: Optional[float] = Query(default=None),
        execution_mode: str = Query(default="dry_run"),
        source_mode: str = Query(default="auto"),
        timeframe: str = Query(default="daily"),
        consensus_sizing_enabled: bool = Query(default=True),
        force_refresh: bool = Query(default=False),
        q: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        extra: Dict[str, Any] = {}
        if q:
            try:
                extra = json.loads(q)
                if not isinstance(extra, dict):
                    extra = {}
            except Exception as exc:
                raise HTTPException(status_code=400, detail=f"Invalid kalshi markets q payload: {exc}")

        eff_profile_id = extra.get("profile_id") or profile_id
        eff_chain_id = extra.get("chain_id") or chain_id
        eff_target_date = extra.get("target_date") or target_date
        eff_event_ticker = extra.get("event_ticker") or event_ticker
        eff_scaling = str(extra.get("scaling_mode") or scaling_mode or "pct")
        eff_base_price = (
            extra.get("custom_base_price")
            if extra.get("custom_base_price") is not None
            else custom_base_price
        )
        eff_exec_mode = str(extra.get("execution_mode") or execution_mode or "dry_run")
        eff_source = str(extra.get("source_mode") or source_mode or "auto").lower()
        eff_timeframe = "weekly" if str(extra.get("timeframe") or timeframe or "daily").strip().lower() == "weekly" else "daily"
        if "consensus_sizing_enabled" in extra and extra["consensus_sizing_enabled"] is not None:
            eff_consensus_sizing_enabled = bool(extra["consensus_sizing_enabled"])
        else:
            eff_consensus_sizing_enabled = bool(consensus_sizing_enabled)
        eff_force = bool(extra.get("force_refresh", force_refresh))

        prof, pq_path = _resolve_active_parquet(eff_profile_id)
        daily_series = str(prof.get("kalshi_daily_series") or "KXBTCD")
        weekly_series = str(prof.get("kalshi_weekly_series") or "KXBTCD")

        # Resolve leak-free Excel twins (`Date < Target`, `N = N_UP + N_DOWN`) for Manual AutoFilter, Virtual Ensemble, or Reference Consensus
        if eff_source == "manual":
            raw_filters = extra.get("filters") or []
            day_filter_val = str(extra.get("day_filter") or ("ALL" if eff_timeframe == "weekly" else "TARGET_DAY"))
            chains_state_man = storage.load_chains_state(timeframe=eff_timeframe)
            man_res = smart_engine.query_manual_day(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=eff_target_date,
                day_filter=day_filter_val,
                include_today=False,
                filters=raw_filters,
                page=1,
                page_size=5,
                custom_base_price=eff_base_price,
                scaling_mode=eff_scaling,
                timeframe=eff_timeframe,
                reference_chains=chains_state_man["chains"],
                consensus_sizing_enabled=eff_consensus_sizing_enabled,
            )
            kalshi_targets = man_res["kalshi_targets"]
            resolved_date = man_res["target_date"]

            def _recompute_targets(live_spot: float) -> Dict[str, Any]:
                return smart_engine.query_manual_day(
                    profile_id=prof["id"],
                    parquet_path=pq_path,
                    conn=None,
                    tbl="",
                    target_date=resolved_date,
                    day_filter=day_filter_val,
                    include_today=False,
                    filters=raw_filters,
                    page=1,
                    page_size=5,
                    custom_base_price=eff_base_price,
                    scaling_mode=eff_scaling,
                    timeframe=eff_timeframe,
                    live_implied_spot=live_spot,
                    reference_chains=chains_state_man["chains"],
                    consensus_sizing_enabled=eff_consensus_sizing_enabled,
                )["kalshi_targets"]
        else:
            chains_state = storage.load_chains_state(timeframe=eff_timeframe)
            selected_chain = _resolve_requested_chain(chains_state, eff_chain_id)
            is_ens_chain = bool(selected_chain.get("is_ensemble") and extra.get("steps") is None)
            eff_ens_id = selected_chain["id"] if is_ens_chain else None
            fallback_builtin = next(
                (c for c in chains_state["chains"] if c.get("locked_builtin") and not c.get("is_ensemble")),
                selected_chain,
            )
            default_steps = (
                fallback_builtin["steps"]
                if (selected_chain.get("is_empty") and not selected_chain.get("steps"))
                else selected_chain["steps"]
            )
            steps = extra.get("steps") if extra.get("steps") is not None else default_steps
            min_s = (
                int(extra["min_samples"])
                if extra.get("min_samples") is not None
                else int(selected_chain.get("min_samples", 4 if eff_timeframe == "weekly" else 5))
            )
            max_c = (
                extra.get("max_cap")
                if "max_cap" in extra
                else selected_chain.get("max_cap")
            )
            ord_m = str(extra.get("order_mode") or selected_chain.get("order_mode", "priority"))
            eff_use_consensus = (
                False
                if is_ens_chain
                else (
                    bool(extra["use_consensus"])
                    if extra.get("use_consensus") is not None
                    else (extra.get("steps") is None and extra.get("order_mode") is None and eff_chain_id is None)
                )
            )
            auto_res = smart_engine.run_auto_for_target(
                profile_id=prof["id"],
                parquet_path=pq_path,
                conn=None,
                tbl="",
                target_date=eff_target_date,
                chain_steps=steps,
                min_samples=min_s,
                max_cap=max_c,
                include_today=False,
                order_mode=ord_m,
                custom_base_price=eff_base_price,
                scaling_mode=eff_scaling,
                timeframe=eff_timeframe,
                reference_chains=chains_state["chains"],
                use_consensus=eff_use_consensus,
                ensemble_id=eff_ens_id,
                consensus_sizing_enabled=eff_consensus_sizing_enabled,
            )
            kalshi_targets = auto_res["kalshi_targets"]
            resolved_date = auto_res["target_date"]

            def _recompute_targets(live_spot: float) -> Dict[str, Any]:
                return smart_engine.run_auto_for_target(
                    profile_id=prof["id"],
                    parquet_path=pq_path,
                    conn=None,
                    tbl="",
                    target_date=resolved_date,
                    chain_steps=steps,
                    min_samples=min_s,
                    max_cap=max_c,
                    include_today=False,
                    order_mode=ord_m,
                    custom_base_price=eff_base_price,
                    scaling_mode=eff_scaling,
                    timeframe=eff_timeframe,
                    live_implied_spot=live_spot,
                    reference_chains=chains_state["chains"],
                    use_consensus=eff_use_consensus,
                    ensemble_id=eff_ens_id,
                    consensus_sizing_enabled=eff_consensus_sizing_enabled,
                )["kalshi_targets"]

        live_bal: Optional[float] = None
        if eff_exec_mode.lower() == "live" and kalshi_manager.get_public_status()["connected"]:
            try:
                live_bal = kalshi_manager.fetch_live_balance()["balance_dollars"]
            except Exception:
                live_bal = None

        board = kalshi_manager.fetch_and_match_markets(
            target_date=resolved_date,
            kalshi_targets=kalshi_targets,
            daily_series=daily_series,
            weekly_series=weekly_series,
            selected_event_ticker=eff_event_ticker,
            execution_mode=eff_exec_mode,
            live_balance_usd=live_bal,
            force_refresh=eff_force,
            timeframe=eff_timeframe,
            recompute_targets_fn=_recompute_targets if eff_base_price is None else None,
            source_mode=eff_source,
            consensus_sizing_enabled=eff_consensus_sizing_enabled,
        )
        return {"ok": True, "profile_id": prof["id"], **board}

    @app.get("/api/kalshi/orderbook/{ticker}")
    def api_kalshi_orderbook(
        ticker: str,
        force_refresh: bool = Query(default=False),
    ) -> Dict[str, Any]:
        try:
            ob = kalshi_manager.fetch_orderbook(ticker=ticker, force_refresh=force_refresh)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=f"خطا در دریافت اردربوک کالشی: {exc}")
        return {"ok": True, **ob}

    @app.post("/api/kalshi/order")
    def api_kalshi_place_order(payload: KalshiOrderRequest) -> Dict[str, Any]:
        try:
            res = kalshi_manager.place_order(
                mode=payload.mode,
                ticker=payload.ticker,
                side=payload.side,
                action=payload.action,
                count=payload.count,
                price_cents=payload.price_cents,
                time_in_force=payload.time_in_force,
                confirm_live=payload.confirm_live,
                auto_tp_cents=payload.auto_tp_cents,
                target_date=payload.target_date,
                strike_type=payload.strike_type,
                floor_strike=payload.floor_strike,
                cap_strike=payload.cap_strike,
                fair_cents=payload.fair_cents,
                predicted_dir=payload.predicted_dir,
                total_twins=payload.total_twins,
                win_twins=payload.win_twins,
                require_3of3_lock=payload.require_3of3_lock,
                consensus_agree_count=payload.consensus_agree_count,
                consensus_total_evaluated=payload.consensus_total_evaluated,
                prevent_duplicate_event=payload.prevent_duplicate_event,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        report_id: Optional[str] = None
        if str(payload.action or "buy").strip().lower() == "buy":
            try:
                man_rep = autopilot.record_manual_trade_report(
                    mode=payload.mode,
                    target_date=payload.target_date,
                    predicted_dir=payload.predicted_dir,
                    legs_input=[payload.model_dump()],
                    order_results=[res],
                    timeframe=payload.timeframe,
                    chain_id=payload.chain_id,
                )
                if man_rep:
                    report_id = str(man_rep["report_id"])
            except Exception:
                report_id = None
        return {"ok": True, "report_id": report_id, **res}

    @app.post("/api/kalshi/barbell")
    async def api_kalshi_place_barbell(payload: KalshiBarbellRequest) -> Dict[str, Any]:
        legs_dumped = [lg.model_dump() for lg in payload.legs]
        try:
            if payload.use_dual_pullback_v1:
                res = await kalshi_manager.execute_dual_atm_pullback_v1_async(
                    mode=payload.mode,
                    legs=legs_dumped,
                    confirm_live=payload.confirm_live,
                    target_date=payload.target_date,
                    predicted_dir=payload.predicted_dir,
                    maker_first_enabled=payload.maker_first_enabled,
                    maker_wait_sec=payload.maker_wait_sec,
                    attempt_seed=f"manual-dualv1:{payload.timeframe or 'daily'}:{payload.target_date or ''}:{uuid.uuid4().hex[:8]}",
                )
            elif payload.use_strategy4:
                res = await kalshi_manager.execute_strategy4_basket_async(
                    mode=payload.mode,
                    legs=legs_dumped,
                    confirm_live=payload.confirm_live,
                    target_date=payload.target_date,
                    predicted_dir=payload.predicted_dir,
                    auto_tp_enabled=payload.auto_tp_enabled,
                    maker_first_enabled=payload.maker_first_enabled,
                    maker_wait_sec=payload.maker_wait_sec,
                    attempt_seed=f"manual-s4:{payload.timeframe or 'daily'}:{payload.target_date or ''}:{uuid.uuid4().hex[:8]}",
                )
            else:
                res = kalshi_manager.place_barbell_orders(
                    mode=payload.mode,
                    legs=legs_dumped,
                    confirm_live=payload.confirm_live,
                    target_date=payload.target_date,
                    predicted_dir=payload.predicted_dir,
                )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc))

        report_id: Optional[str] = None
        try:
            active_legs_in = [lg for lg in legs_dumped if int(lg.get("count") or 0) > 0]
            man_rep = autopilot.record_manual_trade_report(
                mode=payload.mode,
                target_date=payload.target_date,
                predicted_dir=payload.predicted_dir,
                legs_input=active_legs_in,
                order_results=res.get("results") or [],
                timeframe=payload.timeframe,
                chain_id=payload.chain_id,
                strategy_version="DUAL_ATM_PULLBACK_V1" if payload.use_dual_pullback_v1 else None,
            )
            if man_rep:
                report_id = str(man_rep["report_id"])
        except Exception:
            report_id = None
        return {"ok": True, "report_id": report_id, **res}

    @app.delete("/api/kalshi/order/{order_id}")
    def api_kalshi_cancel_order(
        order_id: str,
        market_ticker: Optional[str] = Query(default=None),
    ) -> Dict[str, Any]:
        try:
            res = kalshi_manager.cancel_order(order_id=order_id, market_ticker=market_ticker)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        except PermissionError as exc:
            raise HTTPException(status_code=401, detail=str(exc))
        except Exception as exc:
            raise HTTPException(status_code=502, detail=str(exc))
        return {"ok": True, **res}

    # ---- 7-Day 17:00 America/New_York Automatic Daily Bitcoin Price Sync Endpoints ----
    @app.get("/api/prices/status")
    def api_prices_status() -> Dict[str, Any]:
        return {"ok": True, **price_sync_manager.get_status()}

    @app.post("/api/prices/sync")
    async def api_prices_sync() -> Dict[str, Any]:
        sync_res = await asyncio.to_thread(
            price_sync_manager.sync_closed_1700_candles,
            None,
            "API_MANUAL_SYNC",
        )
        state = storage.load_profiles_state()
        active_id = state["active_profile_id"]
        pq_path = storage.parquet_path(active_id)
        engine.invalidate(active_id)
        smart_engine.invalidate(active_id)
        audit = engine.get_dataset_audit(active_id, pq_path) if pq_path.exists() else None
        if sync_res.get("daily_settled_count", 0) > 0 or sync_res.get("weekly_settled_count", 0) > 0:
            autopilot._push_event(
                "INFO",
                (
                    f"همگام‌سازی ۱۷:۰۰ NY بیت‌کوین: {sync_res.get('daily_settled_count', 0)} روز و "
                    f"{sync_res.get('weekly_settled_count', 0)} هفته تسویه شد "
                    f"(آخرین تاریخ تسویه: {sync_res.get('last_settled_date')})."
                ),
            )
        return {
            "ok": bool(sync_res.get("ok", True)),
            **sync_res,
            "price_sync": price_sync_manager.get_status(),
            "dataset": audit,
        }

    # ---- Autonomous 24/7 Bitcoin AutoPilot & Tab 5 Daily Position Reports Endpoints ----
    @app.get("/api/autopilot/status")
    def api_autopilot_status() -> Dict[str, Any]:
        return {"ok": True, **autopilot.get_status()}

    @app.post("/api/autopilot/config")
    def api_autopilot_save_config(payload: AutoPilotConfigRequest) -> Dict[str, Any]:
        try:
            saved_cfg = autopilot.save_config(payload.model_dump(exclude_none=True))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {
            "ok": True,
            "config": saved_cfg,
            "status": autopilot.get_status(),
            "message": "تنظیمات ربات اتوپایلوت ۲۴/۷ بیت‌کوین با موفقیت ذخیره شد.",
        }

    @app.post("/api/autopilot/run-now")
    async def api_autopilot_run_now(
        payload: Optional[AutoPilotRunNowRequest] = Body(default=None),
    ) -> Dict[str, Any]:
        req_obj = payload or AutoPilotRunNowRequest()
        parsed_now: Optional[datetime.datetime] = None
        if req_obj.now_utc and req_obj.now_utc.strip():
            try:
                raw_ts = req_obj.now_utc.strip().replace("Z", "+00:00")
                dt_cand = datetime.datetime.fromisoformat(raw_ts)
                parsed_now = (
                    dt_cand.replace(tzinfo=datetime.timezone.utc)
                    if dt_cand.tzinfo is None
                    else dt_cand.astimezone(datetime.timezone.utc)
                )
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=f"فرمت زمان now_utc معتبر نیست: {exc}")
        cycle = await autopilot.run_once(
            force_window=req_obj.ignore_time_window,
            reset_day_lock=req_obj.reset_day_lock,
            now_utc=parsed_now,
            trigger_source="RUN_NOW",
        )
        return {
            "ok": True,
            "cycle": cycle,
            "status": autopilot.get_status(),
        }

    @app.get("/api/reports/daily")
    def api_get_daily_reports(
        timeframe: str = Query(default="all"),
        mode: str = Query(default="all"),
        status: str = Query(default="all"),
        source: str = Query(default="all"),
        limit: int = Query(default=200, ge=1, le=1000),
    ) -> Dict[str, Any]:
        res = autopilot.query_daily_reports(
            timeframe=timeframe,
            mode=mode,
            status=status,
            source=source,
            limit=limit,
        )
        return {"ok": True, **res}

    @app.post("/api/reports/reconcile")
    async def api_reconcile_daily_reports() -> Dict[str, Any]:
        rec = await autopilot.reconcile_open_positions_async()
        queried = autopilot.query_daily_reports()
        return {
            "ok": True,
            "reconcile": rec,
            **queried,
            "message": (
                f"همگام‌سازی انجام شد ({rec['checked_open_reports']} پوزیشن باز بررسی شد، "
                f"{rec['closed_now']} پوزیشن بسته/نقد شد)."
            ),
        }

    @app.delete("/api/reports/daily/{report_id}")
    def api_delete_daily_report(report_id: str) -> Dict[str, Any]:
        try:
            res = autopilot.delete_report(report_id=report_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, **res}

    @app.get("/api/reports/export.xlsx")
    def api_export_daily_reports_xlsx(
        timeframe: str = Query(default="all"),
        mode: str = Query(default="all"),
        status: str = Query(default="all"),
        source: str = Query(default="all"),
    ) -> Response:
        xlsx_bytes = autopilot.export_reports_xlsx(
            timeframe=timeframe,
            mode=mode,
            status=status,
            source=source,
        )
        date_tag = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
        filename = f"BTC_DAILY_POSITION_REPORTS_{date_tag}.xlsx"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    # ---- Serve Compiled React SPA in Single-Container Production Mode ----
    if FRONTEND_DIST.exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            spa_headers = {"Cache-Control": "no-store"} if _get_app_password() else None
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
                return FileResponse(str(candidate), headers=spa_headers)
            index_html = FRONTEND_DIST / "index.html"
            if index_html.exists():
                return FileResponse(str(index_html), headers=spa_headers)
            return SafeJSONResponse({"ok": True, "service": "BTC-FILTER-PRIORITY API"})

    return app


app = create_app()

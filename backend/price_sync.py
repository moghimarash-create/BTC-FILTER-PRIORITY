"""
Automatic 24/7 7-Day (`Monday..Sunday`) `17:00 America/New_York` Bitcoin Price Sync & Historical Candle Settlement Engine.

100% Standalone & Zero External Coupling:
- Preserves 100% of astronomical, Decan (`ELE-P/FINAL/PRIM`), 4-digit geomancy (`GEO-FIG` with leading zeros),
  Chaldean rulers, 30-cell gematria (`Channel_B/C/D`), and resonance predictor columns (`A..CI` except `C / DAILY PRIC`) untouched.
- Matches `ASTRO-DATA-PIPELINE` & existing `btc.parquet` conventions 100%:
  * `Open_Price` (Col 89 / `CK`) == previous day's `Close_Price` (`round(prev_close, 2)`)
  * `Close_Price` (Col 90 / `CL`) == exact `17:00 America/New_York` BTCUSD close across all 7 days (`Mon..Sun` + holidays)
  * `Price_Change` (Col 91 / `CM`) & `DAILY PRIC` (Col 3 / `C`) == `round(Close_Price - Open_Price, 2)`
  * `Return_Pct` (Col 92 / `CN`) == `round((Price_Change / Open_Price) * 100.0, 3)` on `DAILY`, `4` decimals on `WEEKLY`
  * `Actual_Dir` (Col 93 / `CO`) == `'UP'` if `Price_Change >= 0` else `'DOWN'`
  * Updates completed `WEEKLY` (`MONDAY..SUNDAY`) rows and populates `Week_Open_Price` on the in-progress `PENDING` week.
"""
from __future__ import annotations

import datetime
import json
import math
import os
import threading
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

import httpx
import pyarrow as pa
import pyarrow.parquet as pq

from .schema import clean_numeric_value
from .storage import StorageManager

NY_TZ = ZoneInfo("America/New_York")
PRICE_SYNC_SCHEDULE_ET: Tuple[str, ...] = ("17:05", "17:20", "18:00")
RETRY_COOLDOWN_SEC = 300.0  # 5-minute polite retry cooldown if an external feed is temporarily unreachable


def _fmt_num(val: float, max_decimals: int = 2) -> str:
    if abs(val) < 1e-12:
        return "0"
    rounded = round(float(val), max_decimals)
    if abs(rounded - round(rounded)) < 1e-9:
        return str(int(round(rounded)))
    txt = f"{rounded:.{max_decimals}f}".rstrip("0").rstrip(".")
    return "0" if txt in ("", "-0") else txt


def _format_et_str(dt_val: datetime.datetime) -> str:
    ny = dt_val.astimezone(NY_TZ)
    tz_abbr = ny.tzname() or "ET"
    return f"{ny.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"


def _atomic_write_json(target_path: Path, payload: Dict[str, Any]) -> None:
    target_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target_path.with_name(f".{target_path.name}.{uuid.uuid4().hex[:8]}.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    os.replace(tmp_path, target_path)


def latest_closed_1700_et_date(now_utc: Optional[datetime.datetime] = None) -> datetime.date:
    """
    Return the latest calendar date (`Mon..Sun`, 7-day 24h calendar) whose `17:00 America/New_York`
    daily session has definitively closed (`now_ny >= 17:01:00 America/New_York`).
    """
    dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if dt_now.tzinfo is None:
        dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
    now_ny = dt_now.astimezone(NY_TZ)
    close_cutoff_today = datetime.datetime(
        now_ny.year,
        now_ny.month,
        now_ny.day,
        17,
        1,
        0,
        tzinfo=NY_TZ,
    )
    if now_ny >= close_cutoff_today:
        return now_ny.date()
    return now_ny.date() - datetime.timedelta(days=1)


def fetch_coinbase_1700_ny_closes(
    start_date: datetime.date,
    end_date: datetime.date,
    *,
    now_utc: Optional[datetime.datetime] = None,
    timeout_sec: float = 12.0,
) -> Dict[str, float]:
    """
    Fetch exact `17:00 America/New_York` daily BTC-USD closes across all 7 days (`Mon..Sun` + holidays)
    from Coinbase Exchange `1h` (`granularity=3600`) candles (`[ts_start, ts_start + 3600)` ending at `17:00 ET`).
    """
    if end_date < start_date:
        return {}

    ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=datetime.timezone.utc)

    # Query 10-day (`240h <= 300 Coinbase candle limit`) chunks in UTC covering `[start_date - 1d .. end_date + 1d]`
    cur_start_ny = datetime.datetime(
        start_date.year,
        start_date.month,
        start_date.day,
        17,
        0,
        0,
        tzinfo=NY_TZ,
    ) - datetime.timedelta(days=1, hours=2)
    final_end_ny = datetime.datetime(
        end_date.year,
        end_date.month,
        end_date.day,
        18,
        0,
        0,
        tzinfo=NY_TZ,
    )

    bars_by_ts: Dict[int, Tuple[float, float, float, float]] = {}
    headers = {"Accept": "application/json", "User-Agent": "BTC-FILTER-PRIORITY/1.0"}
    chunk_span = datetime.timedelta(hours=240)

    with httpx.Client(timeout=timeout_sec, headers=headers, follow_redirects=True) as client:
        cursor_utc = cur_start_ny.astimezone(datetime.timezone.utc)
        limit_utc = min(final_end_ny.astimezone(datetime.timezone.utc), ref_now + datetime.timedelta(hours=1))
        while cursor_utc < limit_utc:
            nxt_utc = min(cursor_utc + chunk_span, limit_utc)
            url = (
                "https://api.exchange.coinbase.com/products/BTC-USD/candles"
                f"?granularity=3600"
                f"&start={cursor_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}"
                f"&end={nxt_utc.strftime('%Y-%m-%dT%H:%M:%SZ')}"
            )
            resp = client.get(url)
            if resp.status_code != 200:
                raise RuntimeError(f"Coinbase BTC-USD HTTP {resp.status_code}")
            arr = resp.json()
            if isinstance(arr, list):
                for item in arr:
                    if not isinstance(item, (list, tuple)) or len(item) < 5:
                        continue
                    ts_i = int(item[0])
                    op_f = float(item[3])
                    cl_f = float(item[4])
                    lo_f = float(item[1])
                    hi_f = float(item[2])
                    if math.isfinite(cl_f) and cl_f > 0:
                        bars_by_ts[ts_i] = (op_f, hi_f, lo_f, cl_f)
            cursor_utc = nxt_utc
            if cursor_utc < limit_utc:
                time.sleep(0.08)

    if not bars_by_ts:
        return {}

    # Bucket `1h` bars into `(D-1 17:00 ET .. D 17:00 ET]` sessions (`end_ny = ts_start + 3600s`)
    exact_1700: Dict[str, float] = {}
    session_last_bar: Dict[str, Tuple[int, float]] = {}

    for ts_start in sorted(bars_by_ts.keys()):
        ts_end = ts_start + 3600
        if ts_end > int(ref_now.timestamp()) + 30:
            # Skip any still-forming current hour candle
            continue
        cl_val = round(float(bars_by_ts[ts_start][3]), 2)
        start_ny = datetime.datetime.fromtimestamp(ts_start, tz=datetime.timezone.utc).astimezone(NY_TZ)
        end_ny = datetime.datetime.fromtimestamp(ts_end, tz=datetime.timezone.utc).astimezone(NY_TZ)

        sess_date = start_ny.date() if start_ny.hour < 17 else (start_ny.date() + datetime.timedelta(days=1))
        if start_date <= sess_date <= end_date:
            session_last_bar[sess_date.isoformat()] = (ts_end, cl_val)

        if end_ny.hour == 17 and end_ny.minute == 0 and start_date <= end_ny.date() <= end_date:
            exact_1700[end_ny.date().isoformat()] = cl_val

    out: Dict[str, float] = {}
    d_cur = start_date
    while d_cur <= end_date:
        d_iso = d_cur.isoformat()
        target_1700_utc = datetime.datetime(
            d_cur.year,
            d_cur.month,
            d_cur.day,
            17,
            0,
            0,
            tzinfo=NY_TZ,
        ).astimezone(datetime.timezone.utc)
        if ref_now >= target_1700_utc:
            if d_iso in exact_1700:
                out[d_iso] = exact_1700[d_iso]
            elif d_iso in session_last_bar:
                last_end_ts, last_cl = session_last_bar[d_iso]
                # Allow fallback only if session's final bar ended within 2h of 17:00 ET
                if abs(int(target_1700_utc.timestamp()) - last_end_ts) <= 7200:
                    out[d_iso] = last_cl
        d_cur += datetime.timedelta(days=1)

    return out


def fetch_yahoo_1700_ny_closes(
    start_date: datetime.date,
    end_date: datetime.date,
    *,
    now_utc: Optional[datetime.datetime] = None,
    timeout_sec: float = 12.0,
) -> Dict[str, float]:
    """
    Fallback `17:00 America/New_York` session builder matching `ASTRO-DATA-PIPELINE/backend/pipeline/price_feed.py`
    (`fetch_yahoo_1700_ny_sessions` on `BTC-USD` `1h` bars).
    """
    if end_date < start_date:
        return {}

    ref_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=datetime.timezone.utc)

    age_days = min(60, max(5, (ref_now.date() - start_date).days + 6))
    sym_enc = urllib.parse.quote("BTC-USD", safe="")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym_enc}?interval=1h&range={age_days}d"
    headers = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}

    with httpx.Client(timeout=timeout_sec, headers=headers, follow_redirects=True) as client:
        resp = client.get(url)
        if resp.status_code != 200:
            raise RuntimeError(f"Yahoo Finance BTC-USD HTTP {resp.status_code}")
        payload = resp.json()

    res_list = ((payload or {}).get("chart") or {}).get("result") or []
    if not res_list:
        return {}
    res = res_list[0]
    ts_list = res.get("timestamp") or []
    quote_arr = (res.get("indicators") or {}).get("quote") or [{}]
    quotes = quote_arr[0] if quote_arr else {}
    closes = quotes.get("close") or []

    sess_bars: Dict[datetime.date, List[Tuple[int, float]]] = {}
    for idx, ts in enumerate(ts_list):
        cl = closes[idx] if idx < len(closes) else None
        if cl is None:
            continue
        cl_f = float(cl)
        if not math.isfinite(cl_f) or cl_f <= 0:
            continue
        ts_i = int(ts)
        # Exclude incomplete current hour bar
        if ts_i + 3500 > int(ref_now.timestamp()):
            continue
        dt_ny = datetime.datetime.fromtimestamp(ts_i, tz=datetime.timezone.utc).astimezone(NY_TZ)
        s_date = dt_ny.date() if dt_ny.hour < 17 else (dt_ny.date() + datetime.timedelta(days=1))
        sess_bars.setdefault(s_date, []).append((dt_ny.hour, cl_f))

    out: Dict[str, float] = {}
    for sd, bars in sorted(sess_bars.items()):
        if not (start_date <= sd <= end_date):
            continue
        target_1700_utc = datetime.datetime(sd.year, sd.month, sd.day, 17, 0, 0, tzinfo=NY_TZ).astimezone(
            datetime.timezone.utc
        )
        if ref_now < target_1700_utc:
            continue
        # Confirm the session reached the final `15:00/16:00 ET` window before `17:00 ET`
        if any(hr in (15, 16) for hr, _ in bars):
            out[sd.isoformat()] = round(float(bars[-1][1]), 2)
    return out


def fetch_btc_1700_ny_closes_resilient(
    start_date: datetime.date,
    end_date: datetime.date,
    *,
    now_utc: Optional[datetime.datetime] = None,
) -> Tuple[Dict[str, float], str]:
    """
    Fetch `17:00 America/New_York` 7-day BTCUSD close prices for `[start_date .. end_date]`
    using Coinbase Exchange `1h` (`17:00 ET` exact close) as primary and Yahoo Finance `1h`
    (`ASTRO-DATA-PIPELINE` `17:00 NY` session) as automatic per-day fallback.
    """
    if end_date < start_date:
        return {}, "no_pending_window"

    merged: Dict[str, float] = {}
    sources_used: List[str] = []
    errors: List[str] = []

    try:
        cb_map = fetch_coinbase_1700_ny_closes(start_date, end_date, now_utc=now_utc)
        if cb_map:
            merged.update(cb_map)
            sources_used.append("Coinbase Exchange BTC-USD (17:00 America/New_York)")
    except Exception as exc:
        errors.append(f"Coinbase: {exc}")

    total_expected_days = (end_date - start_date).days + 1
    if len(merged) < total_expected_days:
        try:
            yh_map = fetch_yahoo_1700_ny_closes(start_date, end_date, now_utc=now_utc)
            added_yh = 0
            for d_iso, px in yh_map.items():
                if d_iso not in merged and px > 0:
                    merged[d_iso] = px
                    added_yh += 1
            if added_yh > 0:
                sources_used.append("Yahoo Finance BTC-USD (17:00 America/New_York)")
        except Exception as exc:
            errors.append(f"Yahoo: {exc}")

    if not merged and errors:
        raise RuntimeError(f"خطا در دریافت کندل‌های ۱۷:۰۰ نیویورک بیت‌کوین ({' | '.join(errors)})")

    source_label = " + ".join(sources_used) if sources_used else "Coinbase Exchange BTC-USD (17:00 America/New_York)"
    return merged, source_label


def settle_parquet_closed_candles_in_place(
    parquet_path: Path,
    closes_by_date: Dict[str, float],
    *,
    settled_cutoff_iso: str,
) -> Dict[str, Any]:
    """
    Settle all contiguous `PENDING` daily rows (`<= settled_cutoff_iso`, all 7 days `Mon..Sun`) and
    update `WEEKLY` row price/outcome aggregations in `parquet_path` atomically.

    STRICT RED-LINE INVARIANT:
    - ZERO modification to any predictor column (`s01, s02, s04..s88, s94` & `n01, n02, n04..n88, n94`),
      including astronomical positions, Decan (`ELE-P/FINAL/PRIM`), 4-digit `GEO-FIG` leading zeros,
      Chaldean rulers, gematria (`Channel_B/C/D`, `BCD_Phase`), and `Astro_Power_Pct`.
    - ONLY outcome/price fields (`s03/n03 DAILY PRIC`, `s89/n89 Open_Price`, `s90/n90 Close_Price`,
      `s91/n91 Price_Change`, `s92/n92 Return_Pct`, `s93 Actual_Dir`, `actual_dir_norm`) on newly settled
      `PENDING` rows (plus `Week_Open_Price` `s89/n89` on the active in-progress `PENDING` week) are updated.
    """
    table = pq.read_table(parquet_path)
    schema = table.schema
    col_lists: Dict[str, List[Any]] = {name: table[name].to_pylist() for name in table.column_names}
    n_total = table.num_rows

    is_daily_col = col_lists["is_daily"]
    is_weekly_col = col_lists["is_weekly"]
    norm_date_col = col_lists["norm_date"]
    actual_dir_norm_col = col_lists["actual_dir_norm"]

    # 1. Gather daily row indices sorted chronologically
    daily_indices = [i for i in range(n_total) if bool(is_daily_col[i]) and str(norm_date_col[i] or "").strip()]
    daily_indices.sort(key=lambda idx: str(norm_date_col[idx]))

    last_settled_pos = -1
    running_prev_close: Optional[float] = None
    last_settled_date_before: Optional[str] = None

    for pos, r_idx in enumerate(daily_indices):
        d_dir = str(actual_dir_norm_col[r_idx] or "").strip().upper()
        if d_dir in ("UP", "DOWN"):
            cl_existing = col_lists["n90"][r_idx]
            if cl_existing is None:
                cl_existing = clean_numeric_value(str(col_lists["s90"][r_idx] or ""))
            if cl_existing is not None and float(cl_existing) > 0:
                last_settled_pos = pos
                running_prev_close = round(float(cl_existing), 2)
                last_settled_date_before = str(norm_date_col[r_idx])

    if running_prev_close is None or running_prev_close <= 0:
        raise ValueError(f"هیچ ردیف تسویه‌شده معتبری در دیتاست '{parquet_path.name}' برای زنجیره Open=PrevClose یافت نشد.")

    newly_settled_daily: List[Dict[str, Any]] = []
    dirty = False

    # 2. Settle contiguous PENDING daily rows (`Mon..Sun` 7-day calendar) up to `settled_cutoff_iso`
    for r_idx in daily_indices[last_settled_pos + 1 :]:
        d_iso = str(norm_date_col[r_idx]).strip()
        d_dir = str(actual_dir_norm_col[r_idx] or "").strip().upper()
        if d_iso > settled_cutoff_iso:
            break
        if d_dir in ("UP", "DOWN"):
            cl_ex = col_lists["n90"][r_idx] or clean_numeric_value(str(col_lists["s90"][r_idx] or ""))
            if cl_ex is not None and float(cl_ex) > 0:
                running_prev_close = round(float(cl_ex), 2)
                continue
        if d_dir != "PENDING":
            continue

        cl_new_raw = closes_by_date.get(d_iso)
        if cl_new_raw is None or not math.isfinite(float(cl_new_raw)) or float(cl_new_raw) <= 0:
            # Stop at the first missing day so `Open_Price == prev_day Close_Price` never skips a day!
            break

        op_v = round(float(running_prev_close), 2)
        cl_v = round(float(cl_new_raw), 2)
        chg_v = round(cl_v - op_v, 2)
        ret_v = round((chg_v / op_v) * 100.0, 3) if op_v > 0 else 0.0
        dir_v = "UP" if chg_v >= 0.0 else "DOWN"

        col_lists["s03"][r_idx] = _fmt_num(chg_v, 2)
        col_lists["n03"][r_idx] = float(chg_v)
        col_lists["s89"][r_idx] = _fmt_num(op_v, 2)
        col_lists["n89"][r_idx] = float(op_v)
        col_lists["s90"][r_idx] = _fmt_num(cl_v, 2)
        col_lists["n90"][r_idx] = float(cl_v)
        col_lists["s91"][r_idx] = _fmt_num(chg_v, 2)
        col_lists["n91"][r_idx] = float(chg_v)
        col_lists["s92"][r_idx] = _fmt_num(ret_v, 3)
        col_lists["n92"][r_idx] = float(ret_v)
        col_lists["s93"][r_idx] = dir_v
        col_lists["actual_dir_norm"][r_idx] = dir_v

        running_prev_close = cl_v
        dirty = True
        newly_settled_daily.append(
            {
                "date": d_iso,
                "day": str(col_lists["s01"][r_idx] or ""),
                "open_price": op_v,
                "close_price": cl_v,
                "price_change": chg_v,
                "return_pct": ret_v,
                "actual_dir": dir_v,
            }
        )

    # 3. Reconcile `WEEKLY` rows (`MONDAY..SUNDAY` raw-sum price/outcome columns ONLY; zero predictor changes!)
    weekly_indices = [i for i in range(n_total) if bool(is_weekly_col[i]) and str(norm_date_col[i] or "").strip()]
    weekly_indices.sort(key=lambda idx: str(norm_date_col[idx]))

    newly_settled_weekly: List[Dict[str, Any]] = []
    updated_in_progress_weeks: List[str] = []
    prev_settled_week_close: Optional[float] = None
    prev_settled_week_end: Optional[str] = None

    for w_idx in weekly_indices:
        w_end = str(col_lists["week_end_date"][w_idx] or norm_date_col[w_idx] or "").strip()
        w_start = str(col_lists["week_start_date"][w_idx] or "").strip()
        w_dir_cur = str(actual_dir_norm_col[w_idx] or "").strip().upper()

        if w_dir_cur in ("UP", "DOWN"):
            w_cl_ex = col_lists["n90"][w_idx]
            if w_cl_ex is None:
                w_cl_ex = clean_numeric_value(str(col_lists["s90"][w_idx] or ""))
            if w_cl_ex is not None and float(w_cl_ex) > 0:
                prev_settled_week_close = round(float(w_cl_ex), 2)
                prev_settled_week_end = w_end
            continue

        if not w_start or not w_end:
            prev_settled_week_close = None
            prev_settled_week_end = None
            continue

        week_day_indices = [
            d_i
            for d_i in daily_indices
            if w_start <= str(norm_date_col[d_i]) <= w_end
        ]
        if not week_day_indices:
            prev_settled_week_close = None
            prev_settled_week_end = None
            continue

        first_d = week_day_indices[0]
        last_d = week_day_indices[-1]

        first_open_val = col_lists["n89"][first_d]
        if first_open_val is None:
            first_open_val = clean_numeric_value(str(col_lists["s89"][first_d] or ""))
        last_close_val = col_lists["n90"][last_d]
        if last_close_val is None:
            last_close_val = clean_numeric_value(str(col_lists["s90"][last_d] or ""))

        all_days_settled = all(
            str(actual_dir_norm_col[d_i] or "").strip().upper() in ("UP", "DOWN")
            for d_i in week_day_indices
        )

        week_open_val: Optional[float] = (
            round(float(first_open_val), 2)
            if (first_open_val is not None and float(first_open_val) > 0)
            else None
        )
        if (
            week_open_val is None
            and prev_settled_week_close is not None
            and prev_settled_week_close > 0
            and prev_settled_week_end
        ):
            try:
                gap_days = (
                    datetime.date.fromisoformat(w_start) - datetime.date.fromisoformat(prev_settled_week_end)
                ).days
                if 0 <= gap_days <= 4:
                    week_open_val = round(float(prev_settled_week_close), 2)
            except ValueError:
                pass

        if (
            all_days_settled
            and week_open_val is not None
            and week_open_val > 0
            and last_close_val is not None
            and float(last_close_val) > 0
        ):
            w_cl = round(float(last_close_val), 2)
            w_chg = round(w_cl - week_open_val, 2)
            w_daily_pric_sum = round(
                sum(
                    float(
                        col_lists["n03"][d_i]
                        if col_lists["n03"][d_i] is not None
                        else (clean_numeric_value(str(col_lists["s03"][d_i] or "")) or 0.0)
                    )
                    for d_i in week_day_indices
                ),
                2,
            )
            w_ret = round((w_chg / week_open_val) * 100.0, 4)
            w_dir = "UP" if w_chg >= 0.0 else "DOWN"

            col_lists["s03"][w_idx] = _fmt_num(w_daily_pric_sum, 2)
            col_lists["n03"][w_idx] = float(w_daily_pric_sum)
            col_lists["s89"][w_idx] = _fmt_num(week_open_val, 2)
            col_lists["n89"][w_idx] = float(week_open_val)
            col_lists["s90"][w_idx] = _fmt_num(w_cl, 2)
            col_lists["n90"][w_idx] = float(w_cl)
            col_lists["s91"][w_idx] = _fmt_num(w_chg, 2)
            col_lists["n91"][w_idx] = float(w_chg)
            col_lists["s92"][w_idx] = _fmt_num(w_ret, 4)
            col_lists["n92"][w_idx] = float(w_ret)
            col_lists["s93"][w_idx] = w_dir
            col_lists["actual_dir_norm"][w_idx] = w_dir

            prev_settled_week_close = w_cl
            prev_settled_week_end = w_end
            dirty = True
            newly_settled_weekly.append(
                {
                    "week_start_date": w_start,
                    "week_end_date": w_end,
                    "open_price": week_open_val,
                    "close_price": w_cl,
                    "price_change": w_chg,
                    "daily_pric_sum": w_daily_pric_sum,
                    "return_pct": w_ret,
                    "actual_dir": w_dir,
                }
            )
        else:
            # Incomplete in-progress week: stays PENDING, while populating known `Week_Open_Price` (`s89/n89`)!
            if week_open_val is not None and week_open_val > 0:
                fmt_wo = _fmt_num(week_open_val, 2)
                if str(col_lists["s89"][w_idx] or "") != fmt_wo or col_lists["n89"][w_idx] != float(week_open_val):
                    col_lists["s89"][w_idx] = fmt_wo
                    col_lists["n89"][w_idx] = float(week_open_val)
                    dirty = True
                    updated_in_progress_weeks.append(w_end)
            prev_settled_week_close = None
            prev_settled_week_end = None

    if dirty:
        updated_table = pa.Table.from_pydict(col_lists, schema=schema)
        tmp_pq = parquet_path.with_name(f".{parquet_path.name}.{uuid.uuid4().hex[:8]}.sync.tmp")
        pq.write_table(updated_table, tmp_pq, compression="zstd")
        os.replace(tmp_pq, parquet_path)

    # Compute final settled summary
    settled_daily_after = sum(
        1 for d_i in daily_indices if str(col_lists["actual_dir_norm"][d_i] or "").upper() in ("UP", "DOWN")
    )
    pending_daily_after = sum(
        1 for d_i in daily_indices if str(col_lists["actual_dir_norm"][d_i] or "").upper() == "PENDING"
    )
    last_settled_daily_after = next(
        (
            str(norm_date_col[d_i])
            for d_i in reversed(daily_indices)
            if str(col_lists["actual_dir_norm"][d_i] or "").upper() in ("UP", "DOWN")
        ),
        last_settled_date_before,
    )
    first_pending_daily_after = next(
        (
            str(norm_date_col[d_i])
            for d_i in daily_indices
            if str(col_lists["actual_dir_norm"][d_i] or "").upper() == "PENDING"
        ),
        None,
    )
    settled_weekly_after = sum(
        1 for w_i in weekly_indices if str(col_lists["actual_dir_norm"][w_i] or "").upper() in ("UP", "DOWN")
    )
    pending_weekly_after = sum(
        1 for w_i in weekly_indices if str(col_lists["actual_dir_norm"][w_i] or "").upper() == "PENDING"
    )
    last_settled_weekly_after = next(
        (
            str(norm_date_col[w_i])
            for w_i in reversed(weekly_indices)
            if str(col_lists["actual_dir_norm"][w_i] or "").upper() in ("UP", "DOWN")
        ),
        None,
    )

    return {
        "updated": dirty,
        "settled_cutoff_date": settled_cutoff_iso,
        "last_settled_date_before": last_settled_date_before,
        "last_settled_date": last_settled_daily_after,
        "first_pending_date": first_pending_daily_after,
        "settled_daily_rows": settled_daily_after,
        "pending_daily_rows": pending_daily_after,
        "settled_weekly_rows": settled_weekly_after,
        "pending_weekly_rows": pending_weekly_after,
        "weekly_last_settled_date": last_settled_weekly_after,
        "newly_settled_daily_count": len(newly_settled_daily),
        "newly_settled_daily": newly_settled_daily,
        "newly_settled_weekly_count": len(newly_settled_weekly),
        "newly_settled_weekly": newly_settled_weekly,
        "updated_in_progress_weeks": updated_in_progress_weeks,
    }


class BitcoinPriceSyncManager:
    """
    Thread-safe 24/7 7-Day (`Mon..Sun`) `17:00 America/New_York` Bitcoin Daily Price Updater.
    """

    def __init__(
        self,
        storage: StorageManager,
        candle_fetcher: Optional[
            Callable[[datetime.date, datetime.date, Optional[datetime.datetime]], Tuple[Dict[str, float], str]]
        ] = None,
        invalidate_profile_fn: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.storage = storage
        self.data_dir = storage.data_dir
        self.status_file = self.data_dir / "price_sync_status.json"
        self._candle_fetcher = candle_fetcher
        self._invalidate_profile_fn = invalidate_profile_fn
        self._lock = threading.RLock()
        self._completed_slots_by_date: Dict[str, List[str]] = {}
        self._last_failed_attempt_mono: float = 0.0

    def _load_persisted_status(self) -> Dict[str, Any]:
        with self._lock:
            if not self.status_file.exists():
                return {}
            try:
                with open(self.status_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

    def _save_persisted_status(self, data: Dict[str, Any]) -> None:
        with self._lock:
            _atomic_write_json(self.status_file, data)

    def _inspect_active_parquet_dates(self, profile_id: Optional[str] = None) -> Dict[str, Any]:
        prof = self.storage.get_profile(profile_id)
        pq_path = self.storage.parquet_path(prof["id"])
        if not pq_path.exists():
            return {
                "profile_id": prof["id"],
                "parquet_exists": False,
                "last_settled_date": None,
                "first_pending_date": None,
                "weekly_last_settled_date": None,
                "weekly_first_pending_date": None,
                "settled_daily_rows": 0,
                "pending_daily_rows": 0,
                "settled_weekly_rows": 0,
                "pending_weekly_rows": 0,
            }
        tbl = pq.read_table(
            pq_path,
            columns=["is_daily", "is_weekly", "norm_date", "actual_dir_norm"],
        )
        cols = {k: tbl[k].to_pylist() for k in tbl.column_names}
        n = tbl.num_rows
        last_d: Optional[str] = None
        first_p: Optional[str] = None
        last_w: Optional[str] = None
        first_wp: Optional[str] = None
        settled_d_cnt = 0
        pending_d_cnt = 0
        settled_w_cnt = 0
        pending_w_cnt = 0
        for i in range(n):
            nd = str(cols["norm_date"][i] or "").strip()
            ad = str(cols["actual_dir_norm"][i] or "").strip().upper()
            if not nd:
                continue
            if cols["is_daily"][i]:
                if ad in ("UP", "DOWN"):
                    settled_d_cnt += 1
                    if last_d is None or nd > last_d:
                        last_d = nd
                elif ad == "PENDING":
                    pending_d_cnt += 1
                    if first_p is None or nd < first_p:
                        first_p = nd
            elif cols["is_weekly"][i]:
                if ad in ("UP", "DOWN"):
                    settled_w_cnt += 1
                    if last_w is None or nd > last_w:
                        last_w = nd
                elif ad == "PENDING":
                    pending_w_cnt += 1
                    if first_wp is None or nd < first_wp:
                        first_wp = nd
        return {
            "profile_id": prof["id"],
            "parquet_path": pq_path,
            "parquet_exists": True,
            "last_settled_date": last_d,
            "first_pending_date": first_p,
            "weekly_last_settled_date": last_w,
            "weekly_first_pending_date": first_wp,
            "settled_daily_rows": settled_d_cnt,
            "pending_daily_rows": pending_d_cnt,
            "settled_weekly_rows": settled_w_cnt,
            "pending_weekly_rows": pending_w_cnt,
        }

    def get_status(
        self,
        profile_id: Optional[str] = None,
        now_utc: Optional[datetime.datetime] = None,
    ) -> Dict[str, Any]:
        dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if dt_now.tzinfo is None:
            dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
        cutoff_dt = latest_closed_1700_et_date(dt_now)
        cutoff_iso = cutoff_dt.isoformat()
        persisted = self._load_persisted_status()
        pq_info = self._inspect_active_parquet_dates(profile_id)
        first_p = pq_info.get("first_pending_date")
        has_unsettled_closed = bool(first_p and str(first_p) <= cutoff_iso)
        return {
            "auto_daily_sync_enabled": True,
            "calendar_mode": "7D_24H_MON_SUN",
            "session_close_et": "17:00 America/New_York",
            "schedule_et": list(PRICE_SYNC_SCHEDULE_ET),
            "profile_id": pq_info.get("profile_id"),
            "active_profile_id": str(pq_info.get("profile_id") or "btc"),
            "settled_cutoff_date": cutoff_iso,
            "latest_closed_1700_et_date": cutoff_iso,
            "last_settled_date": pq_info.get("last_settled_date") or persisted.get("last_settled_date"),
            "first_pending_date": first_p,
            "weekly_last_settled_date": pq_info.get("weekly_last_settled_date")
            or persisted.get("weekly_last_settled_date"),
            "weekly_first_pending_date": pq_info.get("weekly_first_pending_date"),
            "settled_daily_rows": int(pq_info.get("settled_daily_rows") or 0),
            "pending_daily_rows": int(pq_info.get("pending_daily_rows") or 0),
            "settled_weekly_rows": int(pq_info.get("settled_weekly_rows") or 0),
            "pending_weekly_rows": int(pq_info.get("pending_weekly_rows") or 0),
            "is_up_to_date": not has_unsettled_closed,
            "has_unsettled_closed_candles": has_unsettled_closed,
            "now_utc": dt_now.isoformat(),
            "now_et": _format_et_str(dt_now),
            "last_synced_at_utc": persisted.get("last_synced_at_utc"),
            "last_synced_at_et": persisted.get("last_synced_at_et"),
            "last_attempt_at_et": persisted.get("last_attempt_at_et"),
            "last_trigger_source": persisted.get("last_trigger_source"),
            "last_feed_source": persisted.get("last_feed_source"),
            "last_daily_settled_count": int(persisted.get("last_newly_settled_daily_count") or 0),
            "last_weekly_settled_count": int(persisted.get("last_newly_settled_weekly_count") or 0),
            "last_newly_settled_daily_count": int(persisted.get("last_newly_settled_daily_count") or 0),
            "last_newly_settled_weekly_count": int(persisted.get("last_newly_settled_weekly_count") or 0),
            "last_error": persisted.get("last_error"),
        }

    def sync_closed_1700_candles(
        self,
        now_utc: Optional[datetime.datetime] = None,
        trigger_source: str = "MANUAL",
        *,
        profile_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Fetch all closed `17:00 America/New_York` 7-day Bitcoin candles up to `latest_closed_1700_et_date(now_utc)`
        and settle every contiguous `PENDING` daily and completed weekly row on `/app/data`.
        """
        with self._lock:
            dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
            if dt_now.tzinfo is None:
                dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
            now_iso = dt_now.isoformat()
            now_et_str = _format_et_str(dt_now)
            cutoff_dt = latest_closed_1700_et_date(dt_now)
            cutoff_iso = cutoff_dt.isoformat()

            pq_info = self._inspect_active_parquet_dates(profile_id)
            if not pq_info.get("parquet_exists"):
                raise FileNotFoundError("فایل Parquet دیتاست بیت‌کوین برای همگام‌سازی قیمت یافت نشد.")

            active_prof_id = str(pq_info["profile_id"])
            active_pq: Path = pq_info["parquet_path"]
            first_pending = pq_info.get("first_pending_date")

            # Identify all BTC Parquet files in `storage.datasets_dir` (`btcusd.parquet`, `btc.parquet`) to keep in sync
            target_parquets: List[Tuple[Optional[str], Path]] = [(active_prof_id, active_pq)]
            try:
                p_state = self.storage.load_profiles_state()
                known_btc_ids = {
                    str(p["id"])
                    for p in (p_state.get("profiles") or [])
                    if str(p.get("symbol") or "BTCUSD").upper() in ("BTCUSD", "BTC-USD", "BTC")
                    or str(p.get("id") or "").lower() in ("btc", "btcusd")
                }
                for pid in sorted(known_btc_ids):
                    cand_p = self.storage.parquet_path(pid)
                    if cand_p.exists() and all(cand_p != existing_p for _, existing_p in target_parquets):
                        target_parquets.append((pid, cand_p))
                for extra_name in ("btc.parquet", "btcusd.parquet"):
                    extra_p = self.storage.datasets_dir / extra_name
                    if extra_p.exists() and all(extra_p != existing_p for _, existing_p in target_parquets):
                        target_parquets.append((None, extra_p))
            except Exception:
                pass

            if not first_pending or str(first_pending) > cutoff_iso:
                prev_st = self._load_persisted_status()
                status_payload = {
                    **prev_st,
                    "last_attempt_at_utc": now_iso,
                    "last_attempt_at_et": now_et_str,
                    "last_synced_at_utc": now_iso,
                    "last_synced_at_et": now_et_str,
                    "last_trigger_source": trigger_source,
                    "settled_cutoff_date": cutoff_iso,
                    "last_settled_date": pq_info.get("last_settled_date"),
                    "weekly_last_settled_date": pq_info.get("weekly_last_settled_date"),
                    "last_newly_settled_daily_count": int(prev_st.get("last_newly_settled_daily_count") or 0),
                    "last_newly_settled_weekly_count": int(prev_st.get("last_newly_settled_weekly_count") or 0),
                    "last_error": None,
                }
                self._save_persisted_status(status_payload)
                return {
                    "ok": True,
                    "synced": False,
                    "already_up_to_date": True,
                    "trigger_source": trigger_source,
                    "profile_id": active_prof_id,
                    "settled_cutoff_date": cutoff_iso,
                    "last_settled_date": pq_info.get("last_settled_date"),
                    "first_pending_date": first_pending,
                    "weekly_last_settled_date": pq_info.get("weekly_last_settled_date"),
                    "weekly_first_pending_date": pq_info.get("weekly_first_pending_date"),
                    "daily_settled_count": 0,
                    "weekly_settled_count": 0,
                    "newly_settled_daily_count": 0,
                    "newly_settled_daily": [],
                    "newly_settled_weekly_count": 0,
                    "newly_settled_weekly": [],
                    "feed_source": prev_st.get("last_feed_source")
                    or "Coinbase Exchange BTC-USD (17:00 America/New_York)",
                    "synced_at_utc": now_iso,
                    "synced_at_et": now_et_str,
                    "status": self.get_status(active_prof_id, now_utc=dt_now),
                    "message": (
                        f"دیتاست ۷روزه بیت‌کوین تا آخرین کندل بسته‌شده ۱۷:۰۰ نیویورک ({pq_info.get('last_settled_date')}) کاملاً به‌روز است."
                    ),
                }

            start_dt = datetime.date.fromisoformat(str(first_pending))
            try:
                if self._candle_fetcher is not None:
                    closes_map, feed_source = self._candle_fetcher(start_dt, cutoff_dt, dt_now)
                else:
                    closes_map, feed_source = fetch_btc_1700_ny_closes_resilient(
                        start_dt,
                        cutoff_dt,
                        now_utc=dt_now,
                    )
            except Exception as exc:
                self._last_failed_attempt_mono = time.monotonic()
                prev_st = self._load_persisted_status()
                self._save_persisted_status(
                    {
                        **prev_st,
                        "last_attempt_at_utc": now_iso,
                        "last_attempt_at_et": now_et_str,
                        "last_trigger_source": trigger_source,
                        "last_error": str(exc),
                    }
                )
                raise

            primary_result: Optional[Dict[str, Any]] = None
            for pid_opt, pq_target in target_parquets:
                res_item = settle_parquet_closed_candles_in_place(
                    pq_target,
                    closes_map,
                    settled_cutoff_iso=cutoff_iso,
                )
                if primary_result is None:
                    primary_result = res_item
                if res_item.get("updated") and pid_opt:
                    try:
                        self.storage.mark_profile_synced(pid_opt, source="auto_price_sync_1700_et")
                    except Exception:
                        pass
                    if self._invalidate_profile_fn is not None:
                        try:
                            self._invalidate_profile_fn(pid_opt)
                        except Exception:
                            pass

            assert primary_result is not None
            post_info = self._inspect_active_parquet_dates(active_prof_id)
            self._last_failed_attempt_mono = 0.0
            status_payload = {
                "last_attempt_at_utc": now_iso,
                "last_attempt_at_et": now_et_str,
                "last_synced_at_utc": now_iso,
                "last_synced_at_et": now_et_str,
                "last_trigger_source": trigger_source,
                "last_feed_source": feed_source,
                "settled_cutoff_date": cutoff_iso,
                "last_settled_date": primary_result["last_settled_date"],
                "weekly_last_settled_date": primary_result["weekly_last_settled_date"],
                "last_newly_settled_daily_count": primary_result["newly_settled_daily_count"],
                "last_newly_settled_weekly_count": primary_result["newly_settled_weekly_count"],
                "last_error": None,
            }
            self._save_persisted_status(status_payload)

            d_cnt = primary_result["newly_settled_daily_count"]
            w_cnt = primary_result["newly_settled_weekly_count"]
            msg = (
                f"همگام‌سازی خودکار قیمت ۱۷:۰۰ نیویورک بیت‌کوین انجام شد: "
                f"{d_cnt} کندل روزانه و {w_cnt} ردیف هفتگی تا {primary_result['last_settled_date']} تسویه شد."
                if d_cnt > 0 or w_cnt > 0
                else f"بررسی کندل ۱۷:۰۰ نیویورک انجام شد (آخرین تاریخ تسویه‌شده: {primary_result['last_settled_date']})."
            )
            return {
                "ok": True,
                "synced": bool(primary_result["updated"]),
                "already_up_to_date": not bool(primary_result["updated"]),
                "trigger_source": trigger_source,
                "profile_id": active_prof_id,
                "feed_source": feed_source,
                "synced_at_utc": now_iso,
                "synced_at_et": now_et_str,
                "daily_settled_count": d_cnt,
                "weekly_settled_count": w_cnt,
                "weekly_first_pending_date": post_info.get("weekly_first_pending_date"),
                **primary_result,
                "status": self.get_status(active_prof_id, now_utc=dt_now),
                "message": msg,
            }

    def maybe_run_scheduled_sync(
        self,
        *,
        now_utc: Optional[datetime.datetime] = None,
        allow_in_pytest: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Check 7-day (`Mon..Sun`) post-17:00 ET schedule (`17:05`, `17:20`, `18:00 ET`) AND
        any unsettled closed candles (`first_pending_date <= settled_cutoff_date`) before AutoPilot
        order evaluation. Safely skipped during offline `pytest` runs unless `allow_in_pytest=True`
        or a mock `candle_fetcher` was injected.
        """
        if os.environ.get("PYTEST_CURRENT_TEST") and not allow_in_pytest and self._candle_fetcher is None:
            return None

        dt_now = now_utc or datetime.datetime.now(datetime.timezone.utc)
        if dt_now.tzinfo is None:
            dt_now = dt_now.replace(tzinfo=datetime.timezone.utc)
        now_ny = dt_now.astimezone(NY_TZ)
        today_ny_iso = now_ny.date().isoformat()
        now_hm = now_ny.strftime("%H:%M")

        with self._lock:
            done_today = self._completed_slots_by_date.setdefault(today_ny_iso, [])
            due_slot: Optional[str] = None
            for slot_hm in PRICE_SYNC_SCHEDULE_ET:
                if now_hm >= slot_hm and slot_hm not in done_today:
                    due_slot = slot_hm

            st = self.get_status(now_utc=dt_now)
            needs_catchup = bool(st.get("has_unsettled_closed_candles"))
            if due_slot is None and not needs_catchup:
                return None

            if (
                due_slot is None
                and self._last_failed_attempt_mono > 0
                and (time.monotonic() - self._last_failed_attempt_mono) < RETRY_COOLDOWN_SEC
            ):
                return None

            trig = f"SCHEDULE_{due_slot}_ET" if due_slot else "AUTO_CATCHUP_PRE_AUTOPILOT"
            res = self.sync_closed_1700_candles(now_utc=dt_now, trigger_source=trig)
            if due_slot:
                for slot_hm in PRICE_SYNC_SCHEDULE_ET:
                    if now_hm >= slot_hm and slot_hm not in done_today:
                        done_today.append(slot_hm)
            # Keep only last 7 days in memory map
            if len(self._completed_slots_by_date) > 8:
                for old_k in sorted(self._completed_slots_by_date.keys())[:-7]:
                    self._completed_slots_by_date.pop(old_k, None)
            return res

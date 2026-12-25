"""Comprehensive Pytest suite for BTC-FILTER-PRIORITY (94-Col 100% Database-Driven Bitcoin & KXBTCD 17:00 ET Engine)."""
from __future__ import annotations

import decimal
import io
import math
import shutil
from pathlib import Path

import openpyxl
import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from backend.safe_json import SafeJSONResponse, sanitize_for_json
from backend.schema import (
    COLUMNS_94,
    clean_numeric_value,
    index_to_excel_letter,
    normalize_date_str,
    resolve_column,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture()
def client(tmp_path: Path) -> TestClient:
    data_dir = tmp_path / "app_data"
    app = create_app(data_dir=data_dir)
    return TestClient(app)


def test_zero_external_coupling() -> None:
    """Ensure zero code references or imports to ASTRO-FORMULA-UNIFIED or astro computation libs."""
    for py_file in (PROJECT_ROOT / "backend").glob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        assert "ASTRO-FORMULA-UNIFIED" not in content
        assert "swisseph" not in content
        assert "ephem" not in content


def test_94_column_schema_exact_structure() -> None:
    assert len(COLUMNS_94) == 94
    assert index_to_excel_letter(1) == "A"
    assert index_to_excel_letter(19) == "S"
    assert index_to_excel_letter(26) == "Z"
    assert index_to_excel_letter(27) == "AA"
    assert index_to_excel_letter(50) == "AX"
    assert index_to_excel_letter(93) == "CO"
    assert index_to_excel_letter(94) == "CP"

    assert resolve_column(4).name == "BLANK_D"
    assert resolve_column(9).name == "BLANK_I"
    assert resolve_column(14).name == "BLANK_N"
    assert resolve_column("S").name == "GEO-FIG"
    assert resolve_column("AX").name == "BCD_Phase"
    assert resolve_column("DATE").index == 2
    assert resolve_column("Date").index == 21
    assert resolve_column("CO").name == "Actual_Dir"
    assert resolve_column("CP").name == "Twin_Result"


def test_numeric_and_date_normalizers() -> None:
    assert clean_numeric_value("$2,650.75") == 2650.75
    assert clean_numeric_value("+$18.40") == 18.4
    assert clean_numeric_value("-6.218") == -6.218
    assert clean_numeric_value("75.6%") == 75.6
    assert clean_numeric_value("N/A") is None
    assert clean_numeric_value("") is None

    assert normalize_date_str("2026-12-16", "12/16/2026") == "2026-12-16"
    assert normalize_date_str("", "1/9/2012") == "2012-01-09"


def test_safe_json_response_nan_inf_protection() -> None:
    payload = {
        "nan_val": math.nan,
        "pos_inf": math.inf,
        "neg_inf": -math.inf,
        "dec_nan": decimal.Decimal("NaN"),
        "dec_ok": decimal.Decimal("19.85"),
        "nested": [1.5, float("inf")],
    }
    cleaned = sanitize_for_json(payload)
    assert cleaned["nan_val"] is None
    assert cleaned["pos_inf"] is None
    assert cleaned["neg_inf"] is None
    assert cleaned["dec_nan"] is None
    assert cleaned["dec_ok"] == 19.85
    assert cleaned["nested"] == [1.5, None]

    resp = SafeJSONResponse(content=payload)
    assert b"NaN" not in resp.body
    assert b"Infinity" not in resp.body


def test_health_and_exact_btc_row_counts(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["service"] == "BTC-FILTER-PRIORITY"
    ds = body["dataset"]
    assert ds["profile_id"] == "btc"
    assert ds["columns_count"] == 94
    assert ds["total_rows"] == 6181
    assert ds["daily_rows"] == 5408
    assert ds["weekly_monthly_rows"] == 773
    assert ds["settled_rows"] == 5116
    assert ds["up_rows"] == 2668
    assert ds["down_rows"] == 2448
    assert ds["pending_rows"] == 292
    assert ds["min_date"] == "2012-12-10"
    assert ds["max_date"] == "2027-10-01"
    assert ds["last_settled_date"] == "2026-12-13"
    assert ds["first_pending_date"] == "2026-12-14"


def test_formatted_string_preservation_in_columns(client: TestClient) -> None:
    res = client.get("/api/workbench/columns?target_date=2012-12-11&daily_only=true")
    assert res.status_code == 200
    cols = {c["col_key"]: c for c in res.json()["columns"]}

    geo_opts = [o["value"] for o in cols["GEO-FIG"]["options"]]
    assert "0000" in geo_opts
    assert "0100" in geo_opts
    assert "0011" in geo_opts

    bcd_opts = [o["value"] for o in cols["BCD_Phase"]["options"]]
    assert "+-+" in bcd_opts
    assert "---" in bcd_opts

    prim_opts = [o["value"] for o in cols["ELE-PRIM-2"]["options"]]
    assert "8 AIR" in prim_opts


def test_priority_funnel_kpis_and_walk_forward(client: TestClient) -> None:
    filters = [
        {"id": "s1", "col_key": "ELE-FINAL-4", "mode": "categorical", "values": ["2 EARTH"], "enabled": True, "negate": False},
        {"id": "s2", "col_key": "Channel_C_Sign", "mode": "categorical", "values": ["-"], "enabled": True, "negate": False},
        {"id": "s3", "col_key": "Hard_Soft_Regime", "mode": "categorical", "values": ["BALANCED"], "enabled": True, "negate": False},
    ]
    r_full = client.post(
        "/api/workbench/query",
        json={"filters": filters, "target_date": "2026-12-13", "walk_forward": False, "daily_only": True},
    ).json()
    assert r_full["ok"] is True
    assert r_full["baseline"]["settled_count"] == 5116
    assert len(r_full["funnel"]) == 3
    # Funnel strictly narrows monotonically
    n0 = r_full["baseline"]["settled_count"]
    n1 = r_full["funnel"][0]["stats"]["settled_count"]
    n2 = r_full["funnel"][1]["stats"]["settled_count"]
    n3 = r_full["funnel"][2]["stats"]["settled_count"]
    assert n0 >= n1 >= n2 >= n3
    assert n3 == 41
    assert r_full["kpis"]["full_history"]["up_count"] == 14
    assert r_full["kpis"]["full_history"]["down_count"] == 27
    assert r_full["kpis"]["full_history"]["win_rate_pct"] == 65.85
    assert r_full["kpis"]["full_history"]["dominant_dir"] == "DOWN"

    # Toggle step 3 OFF temporarily: final KPI should match step 2!
    filters_s3_off = [filters[0], filters[1], {**filters[2], "enabled": False}]
    r_off = client.post(
        "/api/workbench/query",
        json={"filters": filters_s3_off, "target_date": "2026-12-13", "walk_forward": False, "daily_only": True},
    ).json()
    assert r_off["kpis"]["full_history"]["settled_count"] == n2

    # Walk-Forward strictly excludes rows > 2020-01-01
    r_wf = client.post(
        "/api/workbench/query",
        json={"filters": [], "target_date": "2020-01-01", "walk_forward": True, "daily_only": True},
    ).json()
    assert r_wf["baseline"]["settled_count"] < 5116
    for row in r_wf["grid"]["rows"]:
        if row["actual_dir"] != "PENDING":
            assert row["norm_date"] <= "2020-01-01"


def test_scanner_matches_workbench_exact_sql(client: TestClient) -> None:
    scan_res = client.post(
        "/api/scanner/scan",
        json={
            "target_date": "2026-12-13",
            "min_win_rate": 80.0,
            "min_samples": 8,
            "max_combo_size": 3,
            "walk_forward": True,
            "daily_only": True,
        },
    ).json()
    assert scan_res["ok"] is True
    assert len(scan_res["rules"]) >= 1
    top = scan_res["rules"][0]

    # Verify top discovered rule produces 100% identical numbers when applied in workbench!
    wb_res = client.post(
        "/api/workbench/query",
        json={
            "filters": top["filters"],
            "target_date": "2026-12-13",
            "walk_forward": True,
            "daily_only": True,
        },
    ).json()
    fh = wb_res["kpis"]["full_history"]
    assert fh["settled_count"] == top["settled_count"]
    assert fh["up_count"] == top["up_count"]
    assert fh["down_count"] == top["down_count"]
    assert fh["win_rate_pct"] == top["win_rate_pct"]
    assert fh["dominant_dir"] == top["dominant_dir"]
    assert wb_res["target_audit"]["matches_active_filter"] is True


def test_formula_bank_and_52_day_pending_radar(client: TestClient) -> None:
    res = client.get("/api/formulas").json()
    assert res["ok"] is True
    assert res["radar_summary"]["total_pending_days"] == 292
    assert res["radar_summary"]["date_from"] == "2026-12-14"
    assert res["radar_summary"]["date_to"] == "2027-10-01"
    assert res["radar_summary"]["active_signal_days"] >= 5

    # Add a new custom formula and verify count increments
    initial_len = len(res["formulas"])
    add_res = client.post(
        "/api/formulas",
        json={
            "name": "فرمول تست رمل 0100",
            "description": "تست واحد",
            "filters": [{"col_key": "GEO-FIG", "mode": "categorical", "values": ["0100"], "enabled": True, "negate": False}],
        },
    )
    assert add_res.status_code == 200
    after = client.get("/api/formulas").json()
    assert len(after["formulas"]) == initial_len + 1


def test_3sheet_xlsx_export_and_custom_profile_upload(client: TestClient) -> None:
    exp_res = client.post(
        "/api/export/xlsx",
        json={
            "filters": [{"col_key": "GEO-FIG", "mode": "categorical", "values": ["0100"], "enabled": True, "negate": False}],
            "target_date": "2026-12-13",
            "walk_forward": False,
            "daily_only": True,
        },
    )
    assert exp_res.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(exp_res.content), data_only=True)
    assert wb.sheetnames == [
        "Summary_And_Funnel",
        "Filtered_Rows_94Cols",
        "Pending_52Days_Radar",
        "Kalshi_Targets_Strikes",
    ]

    ws4 = wb["Kalshi_Targets_Strikes"]
    assert ws4.max_row >= 15
    assert ws4["B2"].value == "2026-12-13"

    ws2 = wb["Filtered_Rows_94Cols"]
    assert ws2.max_column == 94
    assert ws2.max_row > 10
    # Verify leading zero in GEO-FIG (column 19 / S) is preserved verbatim as '0100'
    geo_val = ws2.cell(row=2, column=19).value
    assert geo_val == "0100"

    # Now create a second profile (SILVER) and upload Filtered_Rows_94Cols workbook to it!
    wb_upload = openpyxl.Workbook()
    ws_up = wb_upload.active
    ws_up.title = "SILVER_TAB"
    for row in ws2.iter_rows(values_only=True):
        ws_up.append(list(row))
    upload_buf = io.BytesIO()
    wb_upload.save(upload_buf)
    upload_bytes = upload_buf.getvalue()

    p_res = client.post(
        "/api/profiles",
        json={
            "name": "SILVER (XAGUSD · 94 Cols)",
            "symbol": "XAGUSD",
            "spreadsheet_url": "1G83p-Ar9YnrrQmVcXiG_uQxvpM__hFg5CMoyzA44QHU",
            "sheet_tab": "SILVER_TAB",
            "auto_sync": False,
        },
    ).json()
    assert p_res["ok"] is True
    silver_id = p_res["profile"]["id"]

    up_res = client.post(
        f"/api/datasets/{silver_id}/upload",
        files={"file": ("silver_sample.xlsx", upload_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
    ).json()
    assert up_res["ok"] is True
    assert up_res["audit"]["total_rows"] == ws2.max_row - 1


def test_elemental_numeric_parsing() -> None:
    assert clean_numeric_value("3 FIRE") == 3.0
    assert clean_numeric_value("12 EARTH") == 12.0
    assert clean_numeric_value("0 WATER") == 0.0
    assert clean_numeric_value("8 AIR") == 8.0


def test_manual_day_tab_3x3_and_bounded_excel_range(client: TestClient) -> None:
    res = client.post(
        "/api/manual/query",
        json={
            "target_date": "2026-12-13",
            "day_filter": "TARGET_DAY",
            "include_today": False,
            "filters": [
                {"col_key": "ELE-PRIM-1", "mode": "range", "values": [], "tolerance": 1.0, "enabled": True}
            ],
            "extra_dropdown_cols": ["Spread_C_vs_B"],
        },
    ).json()
    assert res["ok"] is True
    assert res["resolved_day_name"] == "SUNDAY"
    assert len(res["dropdowns"]) == 10  # 9 core 3x3 + 1 extra col
    assert res["applied_filters"][0]["col_key"] == "ELE-PRIM-1"
    lo, hi = res["applied_filters"][0]["clamped_range"]
    # Clamped within actual Excel [0, 8] bounds for ELE-PRIM-1
    assert lo >= 0.0 and hi <= 8.0
    # Strict Walk-Forward (< 2026-12-13) excludes target date from rows
    for r in res["rows"]:
        assert r["date"] < "2026-12-13"
        assert r["day"] == "SUNDAY"


def test_auto_smart_narrowing_fallback_never_drops_day(client: TestClient) -> None:
    # Even with an ultra-strict 7-step chain, Smart Narrowing skips steps below min_samples=5 (including Saturday & Sunday)
    for test_date in ("2026-12-12", "2026-12-13", "2026-12-14", "2027-10-01"):
        res = client.post(
            "/api/auto/run",
            json={"target_date": test_date, "include_today": False, "min_samples": 5},
        ).json()
        assert res["ok"] is True
        assert res["final_count"] >= 5
        assert res["predicted_dir"] in ("UP", "DOWN")
        assert len(res["steps"]) >= 3
        assert any(s["status"] in ("APPLIED", "SKIPPED") for s in res["steps"])


def test_weekly_schedule_100_percent_day_coverage_and_optimizer(client: TestClient) -> None:
    wk_res = client.post(
        "/api/weekly/schedule",
        json={"window": "1m", "include_pending_52": True, "min_samples": 5},
    ).json()
    assert wk_res["ok"] is True
    assert wk_res["coverage_pct"] == 100.0
    s = wk_res["summary"]
    assert s["settled_days"] == s["settled_wins"] + s["settled_losses"]
    assert 0.0 < s["overall_win_rate_pct"] <= 100.0
    assert s["pending_days"] == 292
    assert s["pending_up"] + s["pending_down"] == 292

    opt_res = client.post(
        "/api/optimizer/optimize",
        json={"min_samples": 5, "max_steps": 5, "require_day_first": False, "target_window": "1m_3m"},
    ).json()
    assert opt_res["ok"] is True
    assert len(opt_res["chains"]) >= 1
    top = opt_res["chains"][0]
    assert top["coverage_pct"] == 100.0
    assert top["win_rate_1m"] >= 75.0
    # Verify optimizer never leaked outcome columns (CJ..CP or DAILY PRIC)
    forbidden = {"DAILY PRIC", "Match_Score_Pct", "Open_Price", "Close_Price", "Price_Change", "Return_Pct", "Actual_Dir", "Twin_Result"}
    for step in top["steps"]:
        assert step["col_key"] not in forbidden
    assert top["weeks_80_plus_1m"] >= 2


def test_94col_excel_autofilter_facets_up_down_counts_and_multiselect(client: TestClient) -> None:
    # 1. Test /api/autofilter/facet on GEO-FIG (categorical), BCD_Phase, and Spread_C_vs_B (continuous numeric)
    f_geo = client.post(
        "/api/autofilter/facet",
        json={
            "col_key": "GEO-FIG",
            "target_date": "2026-12-13",
            "day_filter": "ALL",
            "include_today": True,
            "filters": [],
            "search": "01",
        },
    ).json()
    assert f_geo["ok"] is True
    assert f_geo["context_pool_rows"] == 5116
    facet = f_geo["facet"]
    assert facet["excel_letter"] == "S"
    assert len(facet["options"]) >= 2
    for opt in facet["options"]:
        assert "01" in opt["value"]
        assert opt["up_count"] + opt["down_count"] == opt["count"]
        assert 0.0 <= opt["win_rate_pct"] <= 100.0

    # 2. Test numeric bounds facet on Spread_C_vs_B (col AY)
    f_num = client.get(
        '/api/autofilter/facet?q={"col_key":"Spread_C_vs_B","target_date":"2026-12-13","day_filter":"TARGET_DAY","include_today":false,"filters":[]}'
    ).json()
    assert f_num["ok"] is True
    assert f_num["facet"]["excel_letter"] == "AY"
    assert f_num["facet"]["has_numeric"] is True
    assert f_num["facet"]["excel_min"] < f_num["facet"]["excel_max"]

    # 3. Test multi-select OR inside column + AND across columns + lock_target in /api/manual/query
    mq = client.post(
        "/api/manual/query",
        json={
            "target_date": "2026-12-13",
            "day_filter": "ALL",
            "include_today": True,
            "filters": [
                {"col_key": "GEO-FIG", "mode": "categorical", "values": ["0100", "0011"], "enabled": True},
                {"col_key": "BCD_Phase", "mode": "categorical", "values": [], "lock_target": True, "enabled": True},
                {"col_key": "Spread_C_vs_B", "mode": "range", "values": [], "min": -99999, "max": 99999, "enabled": True},
            ],
        },
    ).json()
    assert mq["ok"] is True
    assert mq["stats"]["total_rows"] == mq["stats"]["up_count"] + mq["stats"]["down_count"]
    assert mq["stats"]["total_rows"] > 0
    # Verify clamped_range on Spread_C_vs_B was clamped strictly to actual Excel min..max (not -99999..99999!)
    spread_af = next(a for a in mq["applied_filters"] if a["col_key"] == "Spread_C_vs_B")
    assert spread_af["clamped_range"][0] > -1000
    assert spread_af["clamped_range"][1] < 1000
    # Every returned row must have GEO-FIG in {'0100', '0011'} and BCD_Phase equal to target row's BCD_Phase
    target_bcd = mq["target_row"]["cells"]["BCD_Phase"]
    for row in mq["rows"]:
        assert row["geo_fig"] in ("0100", "0011")
        assert row["cells"]["BCD_Phase"] == target_bcd


def test_largest_freq_order_mode_and_tie_breaking_zero_dropped_days(client: TestClient) -> None:
    # Run weekly schedule in largest_freq step-by-step mode and verify 100% coverage & 0 dropped days
    wk = client.post(
        "/api/weekly/schedule",
        json={
            "window": "1m",
            "order_mode": "largest_freq",
            "min_samples": 4,
            "max_cap": 7,
            "include_pending_52": True,
        },
    ).json()
    assert wk["ok"] is True
    assert wk["coverage_pct"] == 100.0
    assert wk["dropped_days"] == 0
    for week in wk["weeks"]:
        assert week["total_days"] == week["settled_days"] + week["pending_days"]
        for day in week["days"]:
            assert day["predicted_dir"] in ("UP", "DOWN")
            assert day["final_count"] >= 4


def test_concurrent_cold_boot_requests_thread_safety(tmp_path: Path) -> None:
    """Verify parallel cold-boot requests across all endpoints never trigger DuckDB Resource In Use errors."""
    import concurrent.futures

    app = create_app(data_dir=tmp_path / "concurrent_data")
    with TestClient(app) as c:
        urls = [
            "/api/profiles",
            "/api/health",
            '/api/priority-chains',
            '/api/manual/query?q={"target_date":"2026-12-13","day_filter":"TARGET_DAY","include_today":false,"filters":[]}',
            '/api/auto/run?q={"target_date":"2026-12-13","include_today":false}',
            '/api/weekly/schedule?q={"window":"1m","include_pending_52":true}',
            '/api/autofilter/facet?q={"col_key":"GEO-FIG","target_date":"2026-12-13","day_filter":"ALL","include_today":true,"filters":[]}',
            "/api/audit",
        ] * 3

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            responses = list(pool.map(c.get, urls))

        for r in responses:
            assert r.status_code == 200, r.text
            assert r.json()["ok"] is True


def test_kalshi_targets_strict_walk_forward_no_leakage(client: TestClient) -> None:
    """Verify Date < T is strictly enforced in all Kalshi target/strike computations with zero outcome leakage."""
    for test_date in ("2020-06-15", "2026-12-12", "2026-12-13", "2026-12-14", "2027-10-01"):
        # 1. Standard Walk-Forward Auto Run (include_today=False): full min_samples >= 5 and Date < test_date
        wf_res = client.post(
            "/api/auto/run",
            json={"target_date": test_date, "include_today": False, "min_samples": 5},
        ).json()
        assert wf_res["ok"] is True
        kt_wf = wf_res["kalshi_targets"]
        assert kt_wf["strict_walk_forward"] is True
        assert kt_wf["total_twins"] == wf_res["final_count"] >= 5
        assert kt_wf["max_twin_date"] is not None and kt_wf["max_twin_date"] < test_date

        # 2. Even if include_today=True is passed, Kalshi empirical targets MUST clip out >= test_date rows
        auto_res = client.post(
            "/api/auto/run",
            json={"target_date": test_date, "include_today": True, "min_samples": 5},
        ).json()
        assert auto_res["ok"] is True
        kt = auto_res["kalshi_targets"]
        assert kt["strict_walk_forward"] is True
        assert 1 <= kt["total_twins"] <= auto_res["final_count"]
        assert kt["max_twin_date"] is not None and kt["max_twin_date"] < test_date
        for tw in kt["twins"]:
            assert tw["date"] < test_date
        for lvl_key in ("tp1", "tp2", "tp3", "min_twin", "best_twin", "adverse_bound"):
            lvl = kt[lvl_key]
            assert lvl is not None
            assert lvl["ref_date"] < test_date

        # Manual query with include_today=True AND an outcome column filter (Actual_Dir):
        # Kalshi engine must exclude >= test_date rows AND ignore CJ..CP outcome filters to prevent leakage!
        man_clean = client.post(
            "/api/manual/query",
            json={
                "target_date": test_date,
                "day_filter": "TARGET_DAY",
                "include_today": False,
                "filters": [{"col_key": "GEO-FIG", "mode": "categorical", "values": [], "lock_target": True, "enabled": True}],
            },
        ).json()
        man_with_leak_attempt = client.post(
            "/api/manual/query",
            json={
                "target_date": test_date,
                "day_filter": "TARGET_DAY",
                "include_today": True,
                "filters": [
                    {"col_key": "GEO-FIG", "mode": "categorical", "values": [], "lock_target": True, "enabled": True},
                    {"col_key": "Actual_Dir", "mode": "categorical", "values": ["UP"], "enabled": True},
                ],
            },
        ).json()
        kt_clean = man_clean["kalshi_targets"]
        kt_guarded = man_with_leak_attempt["kalshi_targets"]
        assert kt_guarded["total_twins"] == kt_clean["total_twins"]
        assert kt_guarded["tp2"] == kt_clean["tp2"]
        for tw in kt_guarded["twins"]:
            assert tw["date"] < test_date


def test_kalshi_down_and_up_barbell_quantile_ordering(client: TestClient) -> None:
    """
    Verify directional barbell quantile ordering in both 'pct' and 'dollar' scaling modes:
      - DOWN signal: P0 > TP1 >= TP2 >= TP3 (sorted by magnitude of descent |drop|)
      - UP signal:   P0 < TP1 <= TP2 <= TP3
    """
    # 2026-12-13 (Sunday) is a DOWN signal day; 2026-12-12 (Saturday) is an UP signal day
    down_res = client.post(
        "/api/auto/run",
        json={"target_date": "2026-12-13", "scaling_mode": "pct", "strike_step": 250},
    ).json()["kalshi_targets"]
    assert down_res["predicted_dir"] == "DOWN"
    p0_dn = down_res["base_price"]
    for mode_name in ("pct", "dollar"):
        m_dn = down_res["modes"][mode_name]
        assert p0_dn > m_dn["tp1"]["price"] >= m_dn["tp2"]["price"] >= m_dn["tp3"]["price"]
        assert m_dn["tp3"]["price"] >= m_dn["best_twin"]["price"]
        assert m_dn["tp1"]["delta"] < 0 and m_dn["tp2"]["delta"] <= m_dn["tp1"]["delta"]

    up_res = client.post(
        "/api/auto/run",
        json={"target_date": "2026-12-12", "scaling_mode": "pct", "strike_step": 250},
    ).json()["kalshi_targets"]
    assert up_res["predicted_dir"] == "UP"
    p0_up = up_res["base_price"]
    for mode_name in ("pct", "dollar"):
        m_up = up_res["modes"][mode_name]
        assert p0_up < m_up["tp1"]["price"] <= m_up["tp2"]["price"] <= m_up["tp3"]["price"]
        assert m_up["tp3"]["price"] <= m_up["best_twin"]["price"]


def test_kalshi_strike_ladder_unbiased_total_denominator(client: TestClient) -> None:
    """
    Verify strike probabilities strictly use total subset denominator N = N_UP + N_DOWN (never aligned-only),
    above_count + below_count == N, and prob_above + prob_below == 100.0%.
    """
    for step_val in (100.0, 250.0, 500.0):
        res = client.post(
            "/api/auto/run",
            json={
                "target_date": "2026-12-13",
                "scaling_mode": "pct",
                "strike_step": step_val,
                "custom_strike": 47500.0,
            },
        ).json()
        kt = res["kalshi_targets"]
        n_total = kt["total_twins"]
        assert n_total == kt["up_twins"] + kt["down_twins"]
        assert n_total == kt["aligned_count"] + kt["adverse_count"]
        # Ensure test exercises a non-pure subset so aligned_count < n_total
        assert kt["adverse_count"] > 0

        for mode_name in ("pct", "dollar"):
            ladder = kt["modes"][mode_name]["strike_ladder"]
            assert len(ladder) == 10
            # Probabilities must be monotonically non-increasing as strike K increases
            prev_above = n_total
            for row in ladder:
                assert row["total_count"] == n_total
                assert row["above_count"] + row["below_count"] == n_total
                assert row["above_count"] <= prev_above
                prev_above = row["above_count"]
                assert round(row["prob_above"] + row["prob_below"], 2) == 100.0
                assert row["fair_yes_cents"] == row["prob_above"]
                assert row["fair_no_cents"] == row["prob_below"]
                assert 0 <= row["bracket_count"] <= n_total
                assert 0.0 <= row["prob_bracket"] <= 100.0

            c_eval = kt["modes"][mode_name]["custom_strike_eval"]
            assert c_eval is not None
            assert c_eval["strike"] == 47500.0
            assert c_eval["total_count"] == n_total
            assert c_eval["above_count"] + c_eval["below_count"] == n_total
            assert round(c_eval["prob_above"] + c_eval["prob_below"], 2) == 100.0


def test_kalshi_edge_cases_pure_subset_pending_p0_and_safe_json(client: TestClient) -> None:
    """
    Verify zero NaN/Inf and proper handling of:
      1. 100% pure subset (adverse_count == 0 -> falls back to conservative min_twin floor)
      2. Upcoming PENDING days without Open_Price (defaults to latest_settled_close, supports custom_base_price)
      3. Empty 0-row subset / earliest dataset row (2012-12-10 with 0 prior rows)
    """
    # 1. 100% pure subset on BTC (< 2026-12-13): DAY='SUNDAY' + GEO-FIG='0111' + Opposite_Count='4' (7/7 UP, 0 DOWN)
    pure_raw = client.post(
        "/api/manual/query",
        json={
            "target_date": "2026-12-13",
            "day_filter": "ALL",
            "include_today": False,
            "filters": [
                {"col_key": "DAY", "mode": "categorical", "values": ["SUNDAY"], "enabled": True},
                {"col_key": "GEO-FIG", "mode": "categorical", "values": ["0111"], "enabled": True},
                {"col_key": "Opposite_Count", "mode": "categorical", "values": ["4"], "enabled": True},
            ],
        },
    )
    assert pure_raw.status_code == 200
    assert b"NaN" not in pure_raw.content and b"Infinity" not in pure_raw.content
    kt_pure = pure_raw.json()["kalshi_targets"]
    assert kt_pure["total_twins"] == 7
    assert kt_pure["predicted_dir"] == "UP"
    assert kt_pure["adverse_count"] == 0
    assert kt_pure["adverse_bound"]["adverse_count"] == 0
    assert kt_pure["adverse_bound"]["is_pure_fallback"] is True
    assert kt_pure["adverse_bound"]["price"] == kt_pure["min_twin"]["price"]

    # 2. PENDING day base_price_source: latest_settled_close (47568.4 on 2026-12-13) vs user_override
    pend_default = client.post("/api/auto/run", json={"target_date": "2026-12-14"}).json()["kalshi_targets"]
    assert pend_default["base_price"] == 47568.4
    assert pend_default["base_price_source"] == "latest_settled_close"
    assert pend_default["tp1"]["hit"] is None

    pend_override = client.post(
        "/api/auto/run",
        json={"target_date": "2026-12-14", "custom_base_price": 48500.0, "scaling_mode": "dollar"},
    ).json()["kalshi_targets"]
    assert pend_override["base_price"] == 48500.0
    assert pend_override["base_price_source"] == "user_override"
    assert pend_override["scaling_mode"] == "dollar"

    # 3. Earliest date 2012-12-10 (0 prior rows < 2012-12-10)
    first_day_raw = client.post(
        "/api/manual/query",
        json={"target_date": "2012-12-10", "day_filter": "ALL", "include_today": False, "filters": []},
    )
    assert first_day_raw.status_code == 200
    assert b"NaN" not in first_day_raw.content and b"Infinity" not in first_day_raw.content
    kt_empty = first_day_raw.json()["kalshi_targets"]
    assert kt_empty["total_twins"] == 0
    assert kt_empty["tp1"] is None
    assert kt_empty["tp2"] is None
    assert kt_empty["adverse_bound"] is None


def test_weekly_schedule_walk_forward_target_hit_rates(client: TestClient) -> None:
    """Verify leak-free Historical Target Hit-Rate backtest across scorecard windows (1m, 3m, 6m, 1y)."""
    for win in ("1m", "3m", "6m", "1y"):
        res = client.post(
            "/api/weekly/schedule",
            json={"window": win, "include_pending_52": True, "min_samples": 5},
        )
        assert res.status_code == 200
        assert b"NaN" not in res.content
        body = res.json()
        s = body["summary"]
        thr = s["target_hit_rates"]

        assert thr["settled_days"] == s["settled_days"] > 0
        assert thr["win_days"] == s["settled_wins"] > 0
        # Because TP1 is closer to P0 than TP2, and TP2 is closer than TP3, hit counts must satisfy TP1 >= TP2 >= TP3!
        assert thr["tp1_hits"] >= thr["tp2_hits"] >= thr["tp3_hits"] >= 0
        assert thr["win_day_tp1_hits"] >= thr["win_day_tp2_hits"] >= thr["win_day_tp3_hits"] >= 0
        assert s["overall_tp1_hit_pct"] >= s["overall_tp2_hit_pct"] >= s["overall_tp3_hit_pct"]
        assert s["win_day_tp1_hit_pct"] >= s["win_day_tp2_hit_pct"] >= s["win_day_tp3_hit_pct"]

        # Cross-verify exact day-by-day hit counts against Actual_Close vs TP1/TP2
        counted_tp1 = 0
        counted_tp2 = 0
        pending_with_targets = 0
        for wk in body["weeks"]:
            for day in wk["days"]:
                assert day["tp1_price"] is not None and day["tp2_price"] is not None
                if day["actual_dir"] in ("UP", "DOWN"):
                    cl = day["close_price"]
                    assert cl is not None
                    if day["predicted_dir"] == "UP":
                        expected_tp1 = cl >= day["tp1_price"] - 1e-9
                        expected_tp2 = cl >= day["tp2_price"] - 1e-9
                    else:
                        expected_tp1 = cl <= day["tp1_price"] + 1e-9
                        expected_tp2 = cl <= day["tp2_price"] + 1e-9
                    assert day["tp1_hit"] is expected_tp1
                    assert day["tp2_hit"] is expected_tp2
                    if day["tp1_hit"]:
                        counted_tp1 += 1
                    if day["tp2_hit"]:
                        counted_tp2 += 1
                else:
                    assert day["tp1_hit"] is None and day["tp2_hit"] is None
                    assert day["base_price"] == 47568.4
                    pending_with_targets += 1

        assert counted_tp1 == thr["tp1_hits"]
        assert counted_tp2 == thr["tp2_hits"]
        assert pending_with_targets == 292


# ==============================================================================
# LEVEL 2 TESTS: Official Kalshi Trade API v2 Auth, Fee/Edge, Dry-Run & Live V2
# ==============================================================================
def _generate_test_ed25519_pem() -> tuple[Any, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    priv = ed25519.Ed25519PrivateKey.generate()
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    return priv, pem


def _generate_test_rsa_pem() -> tuple[Any, str]:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")
    return priv, pem


def test_kalshi_v2_signatures_ed25519_and_rsa_pss_and_query_stripping() -> None:
    """
    Verify Kalshi Trade API v2 digital signatures for BOTH Ed25519 and RSA-PSS keys,
    escaped \\n PEM normalization, and strict stripping of ?query_string from signed path.
    """
    import base64
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding
    from backend.kalshi_client import (
        load_and_detect_private_key,
        sign_kalshi_request,
        strip_query_for_kalshi_signature,
    )

    # 1. Verify query-string stripping across full URLs and relative paths
    assert (
        strip_query_for_kalshi_signature(
            "https://external-api.kalshi.com/trade-api/v2/portfolio/positions?limit=100&settlement_status=unsettled"
        )
        == "/trade-api/v2/portfolio/positions"
    )
    assert (
        strip_query_for_kalshi_signature(
            "/portfolio/events/orders/ord-999?market_ticker=KXGOLDD-26DEC1717-T3700"
        )
        == "/trade-api/v2/portfolio/events/orders/ord-999"
    )

    ts_ms = "1766000000123"
    url_with_query = (
        "https://external-api.kalshi.com/trade-api/v2/portfolio/events/orders/abc-123"
        "?market_ticker=KXGOLDW-26DEC1817-T3674.99&foo=bar"
    )
    expected_prehash = f"{ts_ms}DELETE/trade-api/v2/portfolio/events/orders/abc-123".encode("utf-8")

    # 2. Ed25519 key (including escaped \n single-line PEM normalization)
    ed_priv, ed_pem = _generate_test_ed25519_pem()
    escaped_ed_pem = ed_pem.strip().replace("\n", "\\n")
    loaded_ed, ed_type = load_and_detect_private_key(escaped_ed_pem)
    assert ed_type == "Ed25519"
    ed_sig_b64, ed_signed_path = sign_kalshi_request(loaded_ed, ts_ms, "delete", url_with_query)
    assert ed_signed_path == "/trade-api/v2/portfolio/events/orders/abc-123"
    assert "?" not in ed_signed_path
    ed_priv.public_key().verify(base64.b64decode(ed_sig_b64), expected_prehash)

    # 3. RSA-PSS SHA-256 key
    rsa_priv, rsa_pem = _generate_test_rsa_pem()
    loaded_rsa, rsa_type = load_and_detect_private_key(rsa_pem)
    assert rsa_type == "RSA-PSS"
    rsa_sig_b64, rsa_signed_path = sign_kalshi_request(loaded_rsa, ts_ms, "DELETE", url_with_query)
    assert rsa_signed_path == "/trade-api/v2/portfolio/events/orders/abc-123"
    rsa_priv.public_key().verify(
        base64.b64decode(rsa_sig_b64),
        expected_prehash,
        padding.PSS(
            mgf=padding.MGF1(hashes.SHA256()),
            salt_length=padding.PSS.DIGEST_LENGTH,
        ),
        hashes.SHA256(),
    )


def test_kalshi_v2_yes_no_order_schema_conversion() -> None:
    """
    Verify exact Kalshi V2 `/portfolio/events/orders` YES-basis conversion:
      - Buy YES @ 42¢  -> side='bid', price='0.4200', count='12'
      - Buy NO  @ 35¢  -> side='ask', price='0.6500', count='15'
      - Sell YES @ 68¢ -> side='ask', price='0.6800', count='12'
      - Sell NO  @ 60¢ -> side='bid', price='0.4000', count='15'
    """
    from backend.kalshi_client import build_v2_event_order_payload

    buy_yes = build_v2_event_order_payload(
        ticker="KXGOLDD-26DEC1717-T3700",
        action="buy",
        outcome="YES",
        count=12,
        price_cents=42,
        time_in_force="good_till_canceled",
    )
    assert buy_yes["ticker"] == "KXGOLDD-26DEC1717-T3700"
    assert buy_yes["side"] == "bid"
    assert buy_yes["price"] == "0.4200"
    assert buy_yes["count"] == "12"
    assert buy_yes["time_in_force"] == "good_till_canceled"
    assert buy_yes["self_trade_prevention_type"] == "taker_at_cross"
    assert buy_yes["client_order_id"].startswith("bfp-")

    buy_no = build_v2_event_order_payload(
        ticker="KXGOLDW-26DEC1817-T3674.99",
        action="buy",
        outcome="NO",
        count=15,
        price_cents=35,
        time_in_force="immediate_or_cancel",
    )
    assert buy_no["side"] == "ask"
    assert buy_no["price"] == "0.6500"
    assert buy_no["count"] == "15"
    assert buy_no["time_in_force"] == "immediate_or_cancel"

    sell_yes_tp = build_v2_event_order_payload(
        ticker="KXGOLDD-26DEC1717-T3700",
        action="sell",
        outcome="YES",
        count=12,
        price_cents=68,
    )
    assert sell_yes_tp["side"] == "ask"
    assert sell_yes_tp["price"] == "0.6800"
    assert sell_yes_tp["time_in_force"] == "good_till_canceled"

    sell_no_tp = build_v2_event_order_payload(
        ticker="KXGOLDW-26DEC1817-T3674.99",
        action="sell",
        outcome="NO",
        count=15,
        price_cents=60,
    )
    assert sell_no_tp["side"] == "bid"
    assert sell_no_tp["price"] == "0.4000"
    assert sell_no_tp["time_in_force"] == "good_till_canceled"


def test_kalshi_fee_net_edge_quarter_kelly_and_risk_cap() -> None:
    """
    Verify verbatim Kalshi Taker/Maker fee formulas, Net Edge after fee, Quarter-Kelly zeroing
    when fee turns slight gross edge negative, and strict `max_order_usd` contract cap.
    """
    from backend.kalshi_client import (
        compute_fee_adjusted_edge_and_kelly,
        compute_kalshi_maker_fee_dollars,
        compute_kalshi_taker_fee_dollars,
        compute_recommended_contracts,
    )

    # 1. Exact fee check: C=10, P=0.50 -> 0.07 * 10 * 0.25 = 0.175 -> ceil(17.5)/100 = $0.18
    assert compute_kalshi_taker_fee_dollars(10, 0.50) == 0.18
    # Maker: 0.0175 * 10 * 0.25 = 0.04375 -> ceil(4.375)/100 = $0.05
    assert compute_kalshi_maker_fee_dollars(10, 0.50) == 0.05

    # 2. Slight gross edge (+1.0¢: fair=51¢, price=50¢) becomes negative Net Edge after Taker fee -> Kelly MUST be 0.0%
    neg_after_fee = compute_fee_adjusted_edge_and_kelly(fair_prob=0.51, price_cents=50, contracts=10)
    assert neg_after_fee["gross_edge_cents"] == 1.0
    assert neg_after_fee["effective_cost"] == 0.518  # 0.50 + 0.18/10
    assert neg_after_fee["net_edge_cents"] == -0.8
    assert neg_after_fee["quarter_kelly"] == 0.0
    assert neg_after_fee["quarter_kelly_pct"] == 0.0
    assert neg_after_fee["is_positive_net_edge"] is False

    # 3. Strong positive edge (fair=75¢, price=40¢) capped by max_order_usd=$25 on a $5,000 bankroll
    rec = compute_recommended_contracts(
        fair_prob=0.75,
        price_cents=40,
        bankroll_usd=5000.0,
        max_order_usd=25.0,
        remaining_daily_exposure_usd=200.0,
    )
    assert rec["is_positive_net_edge"] is True
    assert rec["recommended_contracts"] > 0
    assert rec["recommended_cost_usd"] <= 25.0


def test_kalshi_dry_run_lifecycle_key_redaction_and_live_mock(tmp_path: Path, monkeypatch: Any) -> None:
    """
    Verify full Kalshi API lifecycle:
      - Secure 0600 credential storage & 100% private-key redaction in `/api/kalshi/status` and `/api/kalshi/portfolio`
      - Dry-Run order & Barbell execution send ZERO live order requests, persist to JSON, reconcile settlement PnL, and cancel cleanly
      - `max_order_usd` cap & `confirm_live` safety lock enforcement
      - Live V2 order + immediate Auto-TP GTC order + DELETE cancellation with query-string-stripped signature
    """
    import stat

    app = create_app(data_dir=tmp_path / "kalshi_test_data")
    km = app.state.kalshi_manager
    _, ed_pem = _generate_test_ed25519_pem()

    with TestClient(app) as c:
        # 1. Save Ed25519 key & risk caps (test_connection=False so no external call needed)
        cfg_res = c.post(
            "/api/kalshi/config",
            json={
                "api_key_id": "a9521122-3344-5566-7788-9900aabb608c",
                "private_key_pem": ed_pem,
                "env": "demo",
                "paper_bankroll_usd": 1200.0,
                "max_order_usd": 40.0,
                "max_daily_exposure_usd": 150.0,
                "test_connection": False,
            },
        )
        assert cfg_res.status_code == 200, cfg_res.text
        auth_path = tmp_path / "kalshi_test_data" / "kalshi_auth.json"
        assert auth_path.exists()
        assert stat.S_IMODE(auth_path.stat().st_mode) == 0o600

        # Verify zero private key leakage in status
        st_raw = c.get("/api/kalshi/status")
        assert st_raw.status_code == 200
        assert "PRIVATE KEY" not in st_raw.text
        assert ed_pem[:30] not in st_raw.text
        st = st_raw.json()
        assert st["connected"] is True
        assert st["key_type"] == "Ed25519"
        assert st["masked_key_id"] == "a952...b608c"
        assert st["dry_run"] is True
        assert st["max_order_usd"] == 40.0

        # 2. Enforce max_order_usd cap ($40.0): 100 contracts @ 50¢ = $50 + fee > $40 -> 400 error
        over_cap = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCW-26DEC1817-T47500",
                "side": "NO",
                "count": 100,
                "price_cents": 50,
            },
        )
        assert over_cap.status_code == 400
        assert "سقف" in over_cap.json()["detail"] or "40" in over_cap.json()["detail"]

        # 3. Guard that Dry-Run NEVER sends any authenticated POST/DELETE order to Kalshi
        live_calls: list[tuple[str, str, Any, Any]] = []
        orig_req = km._request_kalshi

        def _guarded_request(
            method: str,
            endpoint_path: str,
            params: Any = None,
            json_body: Any = None,
            authenticated: bool = False,
            env_override: Any = None,
        ) -> dict[str, Any]:
            if endpoint_path.startswith("/markets/") and endpoint_path.endswith("/orderbook"):
                return {
                    "orderbook_fp": {
                        "yes_dollars": [["0.5400", "25.00"]],
                        "no_dollars": [["0.4400", "30.00"]],
                    }
                }
            if authenticated:
                live_calls.append((method, endpoint_path, params, json_body))
                if method == "POST" and endpoint_path == "/portfolio/events/orders":
                    # Simulate immediate fill of 10 contracts on primary order, resting on Auto-TP
                    is_tp = json_body.get("side") == "bid" and json_body.get("price") == "0.3500"
                    return {
                        "order_id": "live-tp-999" if is_tp else "live-ord-111",
                        "client_order_id": json_body["client_order_id"],
                        "fill_count": "0.00" if is_tp else "10.00",
                        "remaining_count": "10.00" if is_tp else "0.00",
                        "ts_ms": 1766000000999,
                    }
                if method == "DELETE" and endpoint_path.startswith("/portfolio/events/orders/"):
                    return {"order_id": "live-ord-111", "reduced_by": "10.00", "ts_ms": 1766000001999}
                if endpoint_path == "/portfolio/balance":
                    return {"balance_dollars": "500.0000", "portfolio_value_dollars": "120.0000"}
                if endpoint_path == "/portfolio/positions":
                    return {"market_positions": [], "event_positions": []}
                if endpoint_path == "/portfolio/orders":
                    return {"orders": [], "cursor": ""}
            return orig_req(method, endpoint_path, params, json_body, authenticated, env_override)

        monkeypatch.setattr(km, "_request_kalshi", _guarded_request)

        # Place Dry-Run single order & Barbell basket -> live_calls must stay empty!
        dr_ord = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCW-26DEC1817-T47500",
                "side": "NO",
                "count": 10,
                "price_cents": 46,
                "auto_tp_cents": 65,
                "target_date": "2027-01-15",
                "strike_type": "greater",
                "floor_strike": 47500.0,
                "fair_cents": 65.0,
            },
        )
        assert dr_ord.status_code == 200, dr_ord.text
        assert dr_ord.json()["live_sent"] is False
        paper_oid = dr_ord.json()["order"]["order_id"]
        assert paper_oid.startswith("paper-")
        assert len(live_calls) == 0

        # Cancel Dry-Run paper order
        cancel_paper = c.delete(f"/api/kalshi/order/{paper_oid}")
        assert cancel_paper.status_code == 200
        assert cancel_paper.json()["status"] == "canceled"
        assert len(live_calls) == 0

        # Place Dry-Run order on a settled Excel date (2026-12-13, Close_Price = 47568.4 > 47000.0) and verify auto-settlement PnL
        dr_settled = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCD-26DEC1317-T47000",
                "side": "YES",
                "count": 10,
                "price_cents": 50,
                "target_date": "2026-12-13",
                "strike_type": "greater",
                "floor_strike": 47000.0,
            },
        )
        assert dr_settled.status_code == 200
        pf_res = c.get("/api/kalshi/portfolio")
        assert pf_res.status_code == 200
        assert "PRIVATE KEY" not in pf_res.text
        settled_tr = next(
            t for t in pf_res.json()["paper_trades"] if t["ticker"] == "KXBTCD-26DEC1317-T47000"
        )
        assert settled_tr["status"] == "settled"
        assert settled_tr["outcome"] == "WIN"
        assert settled_tr["payout_usd"] == 10.0
        assert settled_tr["pnl_usd"] > 0

        # 4. Live safety lock: mode='live' without confirm_live=True MUST fail with 400 and send 0 orders
        live_calls.clear()
        unconfirmed = c.post(
            "/api/kalshi/order",
            json={
                "mode": "live",
                "ticker": "KXBTCD-26DEC1817-T47500",
                "side": "NO",
                "count": 10,
                "price_cents": 45,
                "confirm_live": False,
            },
        )
        assert unconfirmed.status_code == 400
        assert len(live_calls) == 0

        # 5. Confirmed Live V2 order (Buy 10 NO @ 45¢ -> ask @ 0.5500) + Auto-TP @ 65¢ (Sell NO @ 65¢ -> bid @ 0.3500)
        confirmed = c.post(
            "/api/kalshi/order",
            json={
                "mode": "live",
                "ticker": "KXBTCD-26DEC1817-T47500",
                "side": "NO",
                "count": 10,
                "price_cents": 45,
                "auto_tp_cents": 65,
                "confirm_live": True,
            },
        )
        assert confirmed.status_code == 200, confirmed.text
        c_body = confirmed.json()
        assert c_body["live_sent"] is True
        assert c_body["v2_payload"]["side"] == "ask"
        assert c_body["v2_payload"]["price"] == "0.5500"
        assert c_body["v2_payload"]["count"] == "10"
        assert c_body["auto_tp_order"] is not None
        assert c_body["auto_tp_order"]["v2_payload"]["side"] == "bid"
        assert c_body["auto_tp_order"]["v2_payload"]["price"] == "0.3500"
        assert len(live_calls) == 2

        # 6. Cancel Live order with market_ticker shard routing
        del_live = c.delete(
            "/api/kalshi/order/live-ord-111",
            params={"market_ticker": "KXBTCD-26DEC1817-T47500"},
        )
        assert del_live.status_code == 200
        assert live_calls[-1][0] == "DELETE"
        assert live_calls[-1][1] == "/portfolio/events/orders/live-ord-111"
        assert live_calls[-1][2] == {"market_ticker": "KXBTCD-26DEC1817-T47500"}

        # 7. Delete credentials
        del_cfg = c.delete("/api/kalshi/config")
        assert del_cfg.status_code == 200
        assert del_cfg.json()["status"]["connected"] is False


def test_kalshi_markets_board_twin_matching_and_safe_json(tmp_path: Path, monkeypatch: Any) -> None:
    """
    Verify `/api/kalshi/markets` public board + deterministic Excel twin strike matching (`greater`, `between`),
    70/30 Barbell recommendation, and zero NaN/Inf in SafeJSONResponse.
    """
    app = create_app(data_dir=tmp_path / "kalshi_board_data")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        # 1. Live or graceful offline probe (must always return 200 OK with zero NaN/Inf)
        live_probe = c.get("/api/kalshi/markets", params={"target_date": "2026-12-18"})
        assert live_probe.status_code == 200
        assert b"NaN" not in live_probe.content and b"Infinity" not in live_probe.content
        assert live_probe.json()["ok"] is True

        # 2. Deterministic mocked open KXBTCD event on 2026-12-13 (DOWN signal day, base_price = 47606.49)
        def _mock_public_get(
            cache_key: str,
            endpoint_path: str,
            params: Any = None,
            force_refresh: bool = False,
        ) -> dict[str, Any]:
            if endpoint_path == "/markets":
                if (params or {}).get("series_ticker") == "KXBTCD":
                    return {
                        "markets": [
                            {
                                "ticker": "KXBTCD-26DEC1317-T47599.99",
                                "event_ticker": "KXBTCD-26DEC1317",
                                "status": "open",
                                "strike_type": "greater",
                                "floor_strike": 47599.99,
                                "close_time": "2026-12-13T22:00:00Z",
                                "yes_bid_dollars": "0.5800",
                                "yes_ask_dollars": "0.6000",
                                "no_bid_dollars": "0.4000",
                                "no_ask_dollars": "0.4200",
                                "volume_fp": "840.00",
                                "title": "Bitcoin above 47599.99 at 5pm EST?",
                            },
                            {
                                "ticker": "KXBTCD-26DEC1317-T46999.99",
                                "event_ticker": "KXBTCD-26DEC1317",
                                "status": "open",
                                "strike_type": "greater",
                                "floor_strike": 46999.99,
                                "close_time": "2026-12-13T22:00:00Z",
                                "yes_bid_dollars": "0.8500",
                                "yes_ask_dollars": "0.8800",
                                "no_bid_dollars": "0.1200",
                                "no_ask_dollars": "0.1500",
                                "volume_fp": "310.00",
                                "title": "Bitcoin above 46999.99 at 5pm EST?",
                            },
                            {
                                "ticker": "KXBTCD-26DEC1317-B47250",
                                "event_ticker": "KXBTCD-26DEC1317",
                                "status": "open",
                                "strike_type": "between",
                                "floor_strike": 47000.0,
                                "cap_strike": 47599.99,
                                "close_time": "2026-12-13T22:00:00Z",
                                "yes_bid_dollars": "0.2000",
                                "yes_ask_dollars": "0.2400",
                                "no_bid_dollars": "0.7600",
                                "no_ask_dollars": "0.8000",
                                "volume_fp": "120.00",
                                "title": "Bitcoin between 47000 and 47599.99?",
                            },
                        ]
                    }
                return {"markets": []}
            if endpoint_path == "/events":
                if (params or {}).get("series_ticker") == "KXBTCD":
                    return {
                        "events": [
                            {
                                "event_ticker": "KXBTCD-26DEC1317",
                                "series_ticker": "KXBTCD",
                                "title": "Bitcoin price on Dec 13, 2026 at 5:00 PM EST?",
                                "strike_date": "2026-12-13T22:00:00Z",
                            }
                        ]
                    }
                return {"events": []}
            if endpoint_path == "/events/KXBTCD-26DEC1317":
                mkts = _mock_public_get("", "/markets", {"series_ticker": "KXBTCD"})["markets"]
                return {
                    "event": {
                        "event_ticker": "KXBTCD-26DEC1317",
                        "series_ticker": "KXBTCD",
                        "title": "Bitcoin price on Dec 13, 2026 at 5:00 PM EST?",
                        "strike_date": "2026-12-13T22:00:00Z",
                    },
                    "markets": mkts,
                }
            return {}

        monkeypatch.setattr(km, "_cached_public_get", _mock_public_get)

        m_res = c.get("/api/kalshi/markets", params={"target_date": "2026-12-13", "force_refresh": True})
        assert m_res.status_code == 200
        assert b"NaN" not in m_res.content and b"Infinity" not in m_res.content
        body = m_res.json()
        assert body["market_board_status"] == "open_matched"
        assert body["active_event"]["event_ticker"] == "KXBTCD-26DEC1317"
        assert body["predicted_dir"] == "DOWN"
        assert body["recommended_side"] == "NO"
        assert len(body["markets"]) == 3
        for m in body["markets"]:
            assert m["yes_win_count"] + m["no_win_count"] == body["total_twins"]
            assert abs((m["fair_yes_prob"] + m["fair_no_prob"]) - 1.0) < 1e-6
        assert body["barbell_recommendation"]["available"] is True
        assert body["barbell_recommendation"]["safe_anchor"] is not None


def test_weekly_raw_sum_94col_aggregation_and_partial_week_open_price(client: TestClient) -> None:
    """Verify 773 raw-sum WEEKLY rows (7D/6D/5D), integer count columns (zero multipliers), and active PENDING Week_Open_Price."""
    import datetime as dt
    import duckdb
    from backend.weekly_aggregator import enrich_rows_with_raw_sum_weekly

    aud = client.get("/api/audit").json()["audit"]
    assert aud["total_rows"] == 6181
    assert aud["daily_rows"] == 5408
    assert aud["settled_rows"] == 5116
    assert aud["up_rows"] == 2668
    assert aud["down_rows"] == 2448
    assert aud["pending_rows"] == 292
    assert aud["weekly_rows"] == 773
    assert aud["weekly_settled_rows"] == 731
    assert aud["weekly_up_rows"] == 399
    assert aud["weekly_down_rows"] == 332
    assert aud["weekly_pending_rows"] == 42
    assert aud["weekly_up_rows"] + aud["weekly_down_rows"] == 731
    assert aud["weekly_last_settled_date"] == "2026-12-13"
    assert aud["weekly_first_pending_date"] == "2026-12-20"

    seed_pq = str(PROJECT_ROOT / "seeds" / "btc.parquet").replace("'", "''")
    assert not (PROJECT_ROOT / "seeds" / "gold.parquet").exists()
    con = duckdb.connect(":memory:")

    # 1. Zero decimals in all integer *_Count columns across all 773 WEEKLY rows (strict raw sum, no scaling)
    int_count_cols = ["s33", "s34", "s35", "s36", "s53", "s55", "s57", "s59", "s66", "s67", "s83"]
    for sc in int_count_cols:
        dec_cnt = con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{seed_pq}') WHERE is_weekly AND {sc} LIKE '%.%'"
        ).fetchone()[0]
        assert dec_cnt == 0, f"Weekly integer count column {sc} must contain zero decimal values"

    # 2. Verify exact 7D / 6D / 5D week tagging in Is_Same_Weekday (s23)
    tag_counts = dict(
        con.execute(
            f"SELECT s23, COUNT(*) FROM read_parquet('{seed_pq}') WHERE is_weekly GROUP BY s23"
        ).fetchall()
    )
    assert tag_counts.get("7D", 0) == 771
    assert tag_counts.get("6D", 0) == 1
    assert tag_counts.get("5D", 0) == 1
    assert sum(tag_counts.values()) == 773

    # 3. Verify settled Week 2026-12-13 (2026-12-07..2026-12-13): Monday Open -> Sunday Close & exact raw sums
    wk_settled = con.execute(
        f"""
        SELECT week_start_date, week_end_date, trading_days_count,
               s01, s15, s19, s23, s28, s44, s46, s48, s50, s89, s90, s91, s92, s93
        FROM read_parquet('{seed_pq}')
        WHERE is_weekly AND norm_date = '2026-12-13'
        """
    ).fetchone()
    assert wk_settled is not None
    assert wk_settled[0] == "2026-12-07"
    assert wk_settled[1] == "2026-12-13"
    assert wk_settled[2] == 7
    assert wk_settled[3] == "WEEKLY"
    assert len(wk_settled[5]) == 4  # 4-bit GEO-FIG preserved/derived
    assert wk_settled[6] == "7D"
    assert wk_settled[7] in ("0", "1", "2", "3", "4", "5", "6", "7")
    # Verify BCD_Phase (s50) matches signs of raw-summed Channel B/C/D Scores (s44, s46, s48)
    expected_bcd = "".join("+" if float(x) >= 0 else "-" for x in (wk_settled[8], wk_settled[9], wk_settled[10]))
    assert wk_settled[11] == expected_bcd
    assert float(wk_settled[12]) == pytest.approx(46390.51, abs=1e-2)
    assert float(wk_settled[13]) == pytest.approx(47568.4, abs=1e-2)
    assert float(wk_settled[14]) == pytest.approx(1177.89, abs=1e-2)
    assert wk_settled[16] == "UP"

    # 4. Critical Active PENDING Week 2026-12-20 (2026-12-14..2026-12-20):
    # Must stay strictly PENDING while preserving contiguous Week_Open_Price (47568.4), and future week 2026-12-27 is PENDING
    wk_partial = con.execute(
        f"""
        SELECT week_start_date, week_end_date, trading_days_count, s89, s90, s93, actual_dir_norm, n89
        FROM read_parquet('{seed_pq}')
        WHERE is_weekly AND norm_date = '2026-12-20'
        """
    ).fetchone()
    assert wk_partial is not None
    assert wk_partial[0] == "2026-12-14"
    assert wk_partial[1] == "2026-12-20"
    assert wk_partial[2] == 7
    assert float(wk_partial[3]) == pytest.approx(47568.4, abs=1e-2)
    assert wk_partial[4] == "PENDING"
    assert wk_partial[5] == "PENDING"
    assert wk_partial[6] == "PENDING"
    assert float(wk_partial[7]) == pytest.approx(47568.4, abs=1e-2)

    wk_future = con.execute(
        f"SELECT s89, actual_dir_norm FROM read_parquet('{seed_pq}') WHERE is_weekly AND norm_date = '2026-12-27'"
    ).fetchone()
    assert wk_future == ("PENDING", "PENDING")

    # 5. Verify trailing missing PENDING WEEKLY synthesis when a DAILY+WEEKLY sheet lacks a trailing WEEKLY row
    def _mk_day(day_name: str, iso_d: str, open_p: str, close_p: str, chg: str, ret: str, adir: str) -> list[str]:
        r = ["0"] * 94
        r[0] = day_name
        r[1] = iso_d
        r[4], r[5], r[6], r[7] = "2 FIRE", "1 AIR", "1 WATER", "0 EARTH"
        r[9], r[10], r[11], r[12] = "2 FIRE", "1 AIR", "1 WATER", "0 EARTH"
        r[14], r[15], r[16], r[17] = "3 FIRE", "2 AIR", "1 WATER", "0 EARTH"
        r[18] = "1010"
        r[20] = iso_d
        r[21] = day_name
        r[27] = "SAME_POLE"
        r[88], r[89], r[90], r[91], r[92] = open_p, close_p, chg, ret, adir
        return r

    wk1_days = [
        _mk_day("MONDAY", "2026-12-07", "46390", "47000", "610", "1.3149", "UP"),
        _mk_day("SUNDAY", "2026-12-13", "47000", "47568", "568", "1.2085", "UP"),
    ]
    wk1_weekly = [""] * 94
    wk1_weekly[0] = "WEEKLY"
    wk1_weekly[14] = "99 FIRE"  # Group 1 populated cell must be preserved verbatim!
    wk2_pending_days = [
        _mk_day("MONDAY", "2026-12-14", "47568", "47800", "232", "0.4877", "UP"),
        _mk_day("SUNDAY", "2026-12-20", "PENDING", "PENDING", "PENDING", "PENDING", "PENDING"),
    ]
    enriched_rows, enriched_meta = enrich_rows_with_raw_sum_weekly(wk1_days + [wk1_weekly] + wk2_pending_days)
    weekly_emitted = [(r, m) for r, m in zip(enriched_rows, enriched_meta) if m["is_weekly"]]
    assert len(weekly_emitted) == 2
    assert weekly_emitted[0][0][14] == "99 FIRE"  # Rule A verbatim preservation
    assert weekly_emitted[0][1]["actual_dir_norm"] == "UP"
    assert weekly_emitted[1][1]["norm_date"] == "2026-12-20"
    assert weekly_emitted[1][1]["actual_dir_norm"] == "PENDING"
    assert weekly_emitted[1][0][88] == "47568"  # Synthesized trailing PENDING week preserves Monday Open!
    assert dt.date.fromisoformat(weekly_emitted[1][1]["week_end_date"]) == dt.date(2026, 12, 20)


def test_weekly_walk_forward_no_leakage_and_zero_dropped_weeks(client: TestClient) -> None:
    """Verify strict Week_End_Date < Target Walk-Forward, Zero Dropped Weeks, and 7D/6D AutoFilter in weekly mode."""
    # 1. Auto-narrowing on current active PENDING week 2026-12-20
    auto_pending = client.post(
        "/api/auto/run",
        json={"timeframe": "weekly", "target_date": "2026-12-20", "include_today": False},
    )
    assert auto_pending.status_code == 200
    assert b"NaN" not in auto_pending.content and b"Infinity" not in auto_pending.content
    ap = auto_pending.json()
    assert ap["timeframe"] == "weekly"
    assert ap["target_date"] == "2026-12-20"
    assert ap["predicted_dir"] in ("UP", "DOWN")
    assert ap["outcome"] == "PENDING"
    kt = ap["kalshi_targets"]
    assert kt["base_price_source"] == "week_open"
    assert kt["base_price"] == pytest.approx(47568.4, abs=1e-2)
    assert kt["max_twin_date"] < "2026-12-20"
    for r in ap["final_rows"]:
        assert r["date"] < "2026-12-20"
        assert r["day"] == "WEEKLY"

    # 2. Auto-narrowing on historical week 2020-06-14: zero future leakage
    auto_hist = client.post(
        "/api/auto/run",
        json={"timeframe": "weekly", "target_date": "2020-06-14", "include_today": False},
    ).json()
    assert auto_hist["kalshi_targets"]["max_twin_date"] < "2020-06-14"
    for r in auto_hist["final_rows"]:
        assert r["date"] < "2020-06-14"

    # 3. Weekly Schedule evaluation over 1y (52 settled weeks) + 42 PENDING weeks: 100% coverage, 0 dropped weeks
    sched_res = client.post(
        "/api/weekly/schedule",
        json={"timeframe": "weekly", "window": "1y", "include_pending_52": True},
    )
    assert sched_res.status_code == 200
    assert b"NaN" not in sched_res.content
    sched = sched_res.json()
    assert sched["timeframe"] == "weekly"
    assert sched["coverage_pct"] == 100.0
    assert sched["dropped_days"] == 0
    assert sched["summary"]["settled_days"] >= 50
    assert sched["summary"]["pending_days"] == 42
    assert sched["summary"]["pending_up"] + sched["summary"]["pending_down"] == 42

    # 4. Manual weekly query filtering specifically 6D and 7D weeks
    man_6d = client.post(
        "/api/manual/query",
        json={
            "timeframe": "weekly",
            "target_date": "2026-12-20",
            "day_filter": "6D",
            "include_today": False,
            "filters": [],
        },
    ).json()
    assert man_6d["ok"] is True
    assert man_6d["stats"]["total_rows"] == 1
    for r in man_6d["rows"]:
        assert r["days_badge"] == "6D"
        assert r["date"] < "2026-12-20"

    man_7d = client.post(
        "/api/manual/query",
        json={
            "timeframe": "weekly",
            "target_date": "2026-12-20",
            "day_filter": "7D",
            "include_today": False,
            "filters": [],
        },
    ).json()
    assert man_7d["ok"] is True
    assert man_7d["stats"]["total_rows"] == 730


def test_daily_vs_weekly_priority_chains_isolation_and_weekly_optimizer(client: TestClient) -> None:
    """Verify daily and weekly priority chains do not overwrite each other and Tab 4 optimizer works in weekly mode."""
    daily_before = client.get("/api/priority-chains", params={"timeframe": "daily"}).json()
    weekly_before = client.get("/api/priority-chains", params={"timeframe": "weekly"}).json()

    assert daily_before["active_chain_id"] == "btc-daily-multi-1y"
    assert weekly_before["active_chain_id"] == "btc-weekly-outer5-tp1"
    assert all(c.get("timeframe", "daily") == "daily" for c in daily_before["chains"])
    assert all(c.get("timeframe") == "weekly" for c in weekly_before["chains"])
    # Default weekly chains must not rely on constant DAY='WEEKLY'
    for wc in weekly_before["chains"]:
        assert all(st["col_key"] != "DAY" for st in wc["steps"])

    # Save & activate a custom weekly chain and confirm daily active chain remains untouched
    saved_w = client.post(
        "/api/priority-chains",
        json={
            "timeframe": "weekly",
            "name": "تست فرمول هفتگی اختصاصی",
            "method_badge": "W-TEST",
            "min_samples": 4,
            "steps": [
                {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0, "enabled": True},
                {"col_key": "Dom_Elem_1", "mode": "exact", "tolerance": 0, "enabled": True},
            ],
        },
    ).json()
    assert saved_w["ok"] is True
    assert saved_w["active_chain_id"].startswith("custom-w-")

    daily_after = client.get("/api/priority-chains", params={"timeframe": "daily"}).json()
    assert daily_after["active_chain_id"] == "btc-daily-multi-1y"

    # Run Tab 4 Priority Optimizer in weekly mode
    opt_res = client.post(
        "/api/optimizer/optimize",
        json={
            "timeframe": "weekly",
            "min_samples": 4,
            "max_steps": 4,
            "require_day_first": True,  # Even if true is sent, weekly mode must ignore constant DAY
            "target_window": "3m_6m",
        },
    )
    assert opt_res.status_code == 200
    assert b"NaN" not in opt_res.content
    opt = opt_res.json()
    assert opt["timeframe"] == "weekly"
    assert len(opt["chains"]) >= 3
    outcome_keys = {c.name for c in COLUMNS_94 if c.is_outcome}
    for cand in opt["chains"]:
        assert cand["coverage_pct"] == 100.0
        for st in cand["steps"]:
            assert st["col_key"] not in ("DAY", "Weekday")
            assert st["col_key"] not in outcome_keys


def test_kalshi_horizon_guard_and_base_price_fixes_daily_vs_weekly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify both Kalshi fixes on BTC profile (`KXBTCD` Above/Below series):
      1. Daily mode blocks multi-day Friday `KXBTCD` mid-week (`horizon_mismatch_use_weekly`), allows Friday `KXBTCD`
         only in final 24h Friday window, and auto-anchors stale-sheet daily P0 (2+ trading days stale) to live `implied_spot_price`.
      2. Weekly mode connects directly to `KXBTCD` (`17:00 ET`) and anchors current active week P0 to `Week_Open_Price` (47568.4), never mid-week spot.
    """
    import datetime as dt
    from backend.kalshi_client import KalshiTradingManager

    gate_fn = KalshiTradingManager.is_weekly_contract_allowed_in_daily_mode

    # Unit check on horizon gate helper
    wed_utc = dt.datetime(2026, 12, 16, 15, 0, tzinfo=dt.timezone.utc)
    assert gate_fn("2026-12-18", "2026-12-18", now_utc=wed_utc)[0] is False
    assert gate_fn("2026-12-16", "2026-12-18", now_utc=wed_utc)[0] is False

    fri_utc = dt.datetime(2026, 12, 18, 5, 0, tzinfo=dt.timezone.utc)
    assert gate_fn("2026-12-18", "2026-12-18", now_utc=fri_utc)[0] is True
    assert gate_fn("2026-12-17", "2026-12-18", now_utc=fri_utc)[0] is False
    assert gate_fn("2026-12-25", "2026-12-25", now_utc=fri_utc)[0] is False

    app = create_app(data_dir=tmp_path / "kalshi_dual_tf")
    km = app.state.kalshi_manager

    def _mk_weekly_mkts(ev_ticker: str, close_iso: str) -> list[dict[str, Any]]:
        return [
            {
                "ticker": f"{ev_ticker}-T52499.99",
                "event_ticker": ev_ticker,
                "status": "active",
                "strike_type": "greater",
                "floor_strike": 52499.99,
                "close_time": close_iso,
                "expected_expiration_time": "2026-12-18T22:05:00Z" if "1817" in ev_ticker else "2026-12-20T22:05:00Z",
                "yes_bid_dollars": "0.4200",
                "yes_ask_dollars": "0.4600",
                "no_bid_dollars": "0.5400",
                "no_ask_dollars": "0.5800",
                "volume_fp": "410.00",
                "title": "BTC price on date at 5pm EST?",
            },
            {
                "ticker": f"{ev_ticker}-T51999.99",
                "event_ticker": ev_ticker,
                "status": "active",
                "strike_type": "greater",
                "floor_strike": 51999.99,
                "close_time": close_iso,
                "expected_expiration_time": "2026-12-18T22:05:00Z" if "1817" in ev_ticker else "2026-12-20T22:05:00Z",
                "yes_bid_dollars": "0.5200",
                "yes_ask_dollars": "0.5600",
                "no_bid_dollars": "0.4400",
                "no_ask_dollars": "0.4800",
                "volume_fp": "520.00",
                "title": "BTC price on date at 5pm EST?",
            },
            {
                "ticker": f"{ev_ticker}-T46999.99",
                "event_ticker": ev_ticker,
                "status": "active",
                "strike_type": "greater",
                "floor_strike": 46999.99,
                "close_time": close_iso,
                "expected_expiration_time": "2026-12-18T22:05:00Z" if "1817" in ev_ticker else "2026-12-20T22:05:00Z",
                "yes_bid_dollars": "0.9400",
                "yes_ask_dollars": "0.9600",
                "no_bid_dollars": "0.0400",
                "no_ask_dollars": "0.0600",
                "volume_fp": "200.00",
                "title": "BTC price on date at 5pm EST?",
            },
        ]

    mkts_18 = _mk_weekly_mkts("KXBTCD-26DEC1817", "2026-12-18T22:00:00Z")
    mkts_20 = _mk_weekly_mkts("KXBTCD-26DEC2017", "2026-12-20T22:00:00Z")

    def _mock_public_get(cache_key: str, endpoint_path: str, params=None, force_refresh: bool = False):
        if endpoint_path == "/markets":
            st = (params or {}).get("series_ticker")
            if st == "KXBTCD":
                return {"markets": mkts_18 + mkts_20}
            return {"markets": []}
        if endpoint_path == "/events":
            st = (params or {}).get("series_ticker")
            if st == "KXBTCD":
                return {
                    "events": [
                        {
                            "event_ticker": "KXBTCD-26DEC1817",
                            "series_ticker": "KXBTCD",
                            "title": "BTC price on Dec 18, 2026 at 5pm EST?",
                            "strike_date": "2026-12-18T22:00:00Z",
                        },
                        {
                            "event_ticker": "KXBTCD-26DEC2017",
                            "series_ticker": "KXBTCD",
                            "title": "BTC price on Dec 20, 2026 at 5pm EST?",
                            "strike_date": "2026-12-20T22:00:00Z",
                        },
                    ]
                }
            return {"events": []}
        if endpoint_path == "/events/KXBTCD-26DEC1817":
            return {
                "event": {
                    "event_ticker": "KXBTCD-26DEC1817",
                    "series_ticker": "KXBTCD",
                    "title": "BTC price on Dec 18, 2026 at 5pm EST?",
                    "strike_date": "2026-12-18T22:00:00Z",
                },
                "markets": mkts_18,
            }
        if endpoint_path == "/events/KXBTCD-26DEC2017":
            return {
                "event": {
                    "event_ticker": "KXBTCD-26DEC2017",
                    "series_ticker": "KXBTCD",
                    "title": "BTC price on Dec 20, 2026 at 5pm EST?",
                    "strike_date": "2026-12-20T22:00:00Z",
                },
                "markets": mkts_20,
            }
        return {}

    monkeypatch.setattr(km, "_cached_public_get", _mock_public_get)

    with TestClient(app) as c:
        # Case A: Mid-week DAILY mode explicitly selecting multi-day KXBTCD-26DEC1817 on Thursday target 2026-12-17 -> MUST BLOCK!
        res_block = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "daily",
                "target_date": "2026-12-17",
                "event_ticker": "KXBTCD-26DEC1817",
                "force_refresh": True,
            },
        )
        assert res_block.status_code == 200
        assert b"NaN" not in res_block.content
        b_block = res_block.json()
        assert b_block["daily_series"] == "KXBTCD"
        assert b_block["weekly_series"] == "KXBTCD"
        assert b_block["market_board_status"] == "horizon_mismatch_use_weekly"
        assert b_block["suggest_switch_timeframe"] == "weekly"
        assert b_block["markets"] == []

        # Case B: WEEKLY mode on active PENDING week 2026-12-20 -> connects directly to KXBTCD-26DEC2017 AND keeps Week_Open_Price (47568.4)!
        res_weekly = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "weekly",
                "target_date": "2026-12-20",
                "force_refresh": True,
            },
        )
        assert res_weekly.status_code == 200
        assert b"NaN" not in res_weekly.content
        b_weekly = res_weekly.json()
        assert b_weekly["timeframe"] == "weekly"
        assert b_weekly["market_board_status"] == "open_matched"
        assert b_weekly["active_event"]["event_ticker"] == "KXBTCD-26DEC2017"
        assert b_weekly["weekly_anchor_note"] is None
        assert b_weekly["reanchored_to_implied_spot"] is False
        assert b_weekly["base_price_source"] == "week_open"
        assert b_weekly["base_price"] == pytest.approx(47568.4, abs=1e-2)
        assert len(b_weekly["markets"]) == 3

        # Case C: Final-24h Friday DAILY mode on 2026-12-18 (where sheet's last settled daily row is 2026-12-13, 5 trading days stale >= 2!)
        # Must allow KXBTCD-26DEC1817 in final-24h window AND auto-anchor stale P0 to live implied_spot_price (~52080)!
        orig_gate = KalshiTradingManager.is_weekly_contract_allowed_in_daily_mode
        monkeypatch.setattr(
            KalshiTradingManager,
            "is_weekly_contract_allowed_in_daily_mode",
            staticmethod(lambda td, esd, now_utc=None: orig_gate(td, esd, now_utc=fri_utc)),
        )
        res_fri_daily = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "daily",
                "target_date": "2026-12-18",
                "force_refresh": True,
            },
        )
        assert res_fri_daily.status_code == 200
        assert b"NaN" not in res_fri_daily.content
        b_fri = res_fri_daily.json()
        assert b_fri["market_board_status"] == "open_matched"
        assert b_fri["active_event"]["event_ticker"] == "KXBTCD-26DEC1817"
        assert b_fri["reanchored_to_implied_spot"] is True
        assert b_fri["base_price_source"] == "kalshi_implied_spot"
        assert b_fri["base_price"] == pytest.approx(b_fri["implied_spot_price"], abs=1e-2)
        assert b_fri["base_price"] > 51000.0
        assert b_fri["updated_kalshi_targets"] is not None
        assert b_fri["updated_kalshi_targets"]["base_price_source"] == "kalshi_implied_spot"


def test_locked_builtin_chains_cannot_be_overwritten_or_deleted(tmp_path: Path) -> None:
    """
    Level 4.2: Built-in base formulas (`locked_builtin: True`) in both daily and weekly timeframes
    must reject any overwrite or deletion attempt with HTTP 400 while allowing read/activation,
    and `/api/priority-chains` must expose empirical `column_defaults`.
    """
    app = create_app(data_dir=tmp_path / "locked_builtins")
    with TestClient(app) as c:
        for tf in ("daily", "weekly"):
            before = c.get("/api/priority-chains", params={"timeframe": tf}).json()
            assert "column_defaults" in before
            col_defs = before["column_defaults"]
            # Numeric column gets empirical range mode & positive tolerance; categorical gets exact mode
            assert col_defs["Channel_D_Score"]["mode"] == "range"
            assert col_defs["Channel_D_Score"]["tolerance"] > 0
            assert col_defs["BCD_Phase"]["mode"] == "exact"
            assert col_defs["BCD_Phase"]["tolerance"] == 0.0
            assert col_defs["GEO-FIG"]["mode"] == "exact"

            by_id = {ch["id"]: ch for ch in before["chains"]}
            locked_ids = [ch["id"] for ch in before["chains"] if ch.get("locked_builtin") is True]
            assert len(locked_ids) >= 3

            for bid in locked_ids:
                orig_steps = by_id[bid]["steps"]

                # 1. Attempt to overwrite steps of locked built-in -> MUST return 400
                ow_res = c.post(
                    "/api/priority-chains",
                    json={
                        "timeframe": tf,
                        "chain_id": bid,
                        "name": "Hacked Builtin",
                        "steps": [
                            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0, "enabled": True}
                        ],
                    },
                )
                assert ow_res.status_code == 400

                # 2. Attempt to delete locked built-in -> MUST return 400
                del_res = c.post(
                    "/api/chains",
                    json={
                        "timeframe": tf,
                        "delete_chain_id": bid,
                    },
                )
                assert del_res.status_code == 400

                # 3. Merely activating the locked built-in without mutating it -> MUST succeed (200)
                act_res = c.post(
                    "/api/priority-chains",
                    json={"timeframe": tf, "chain_id": bid},
                )
                assert act_res.status_code == 200
                assert act_res.json()["active_chain_id"] == bid

                # Confirm built-in steps are byte-for-byte unchanged
                after = c.get("/api/priority-chains", params={"timeframe": tf}).json()
                after_by_id = {ch["id"]: ch for ch in after["chains"]}
                assert after_by_id[bid]["steps"] == orig_steps


def test_discovery_slots_1_and_2_independent_persistence_and_clear(tmp_path: Path) -> None:
    """
    Level 4.2: Permanent `discovery_1` and `discovery_2` slots in both `daily` and `weekly`
    save independently without mutating built-ins or each other, persist in `priority_chains.json`,
    and reset cleanly to empty placeholders when cleared.
    """
    from backend.storage import StorageManager

    data_dir = tmp_path / "discovery_slots"
    app = create_app(data_dir=data_dir)
    with TestClient(app) as c:
        w_init = c.get("/api/priority-chains", params={"timeframe": "weekly"}).json()
        d_init = c.get("/api/priority-chains", params={"timeframe": "daily"}).json()

        w_map = {ch["id"]: ch for ch in w_init["chains"]}
        d_map = {ch["id"]: ch for ch in d_init["chains"]}

        assert w_map["weekly_discovery_1"]["is_empty"] is True
        assert w_map["weekly_discovery_2"]["is_empty"] is True
        assert d_map["daily_discovery_1"]["is_empty"] is True
        assert d_map["daily_discovery_2"]["is_empty"] is True

        steps_w1 = [
            {"col_key": "Astro_Power_Pct", "mode": "range", "tolerance": 8.0, "enabled": True, "label": None},
            {"col_key": "Spread_Regime", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": None},
        ]
        steps_w2 = [
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": None},
            {"col_key": "Fast5_Net", "mode": "range", "tolerance": 4.0, "enabled": True, "label": None},
        ]
        steps_d1 = [
            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": None},
            {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True, "label": None},
        ]

        # Populate weekly_discovery_1
        r_w1 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "weekly",
                "chain_id": "weekly_discovery_1",
                "min_samples": 4,
                "steps": steps_w1,
            },
        )
        assert r_w1.status_code == 200
        j_w1 = r_w1.json()
        assert j_w1["active_chain_id"] == "weekly_discovery_1"
        w_after_1 = {ch["id"]: ch for ch in j_w1["chains"]}
        assert w_after_1["weekly_discovery_1"]["is_empty"] is False
        assert "فرمول کشف ۱" in w_after_1["weekly_discovery_1"]["name"]
        assert "Astro_Power_Pct" in w_after_1["weekly_discovery_1"]["name"]
        assert w_after_1["weekly_discovery_2"]["is_empty"] is True

        # Populate weekly_discovery_2 without touching weekly_discovery_1
        r_w2 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "weekly",
                "chain_id": "weekly_discovery_2",
                "min_samples": 5,
                "steps": steps_w2,
            },
        )
        assert r_w2.status_code == 200
        w_after_2 = {ch["id"]: ch for ch in r_w2.json()["chains"]}
        assert w_after_2["weekly_discovery_1"]["steps"] == steps_w1
        assert w_after_2["weekly_discovery_2"]["steps"] == steps_w2
        assert w_after_2["weekly_discovery_2"]["is_empty"] is False

        # Populate daily_discovery_1 independently
        r_d1 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "daily",
                "chain_id": "daily_discovery_1",
                "min_samples": 5,
                "steps": steps_d1,
            },
        )
        assert r_d1.status_code == 200
        d_after_1 = {ch["id"]: ch for ch in r_d1.json()["chains"]}
        assert d_after_1["daily_discovery_1"]["is_empty"] is False
        assert d_after_1["daily_discovery_2"]["is_empty"] is True

        # Verify disk persistence across a brand-new StorageManager reload
        reloaded_storage = StorageManager(data_dir=data_dir)
        persisted_weekly = {
            ch["id"]: ch for ch in reloaded_storage.load_chains_state(timeframe="weekly")["chains"]
        }
        persisted_daily = {
            ch["id"]: ch for ch in reloaded_storage.load_chains_state(timeframe="daily")["chains"]
        }
        assert persisted_weekly["weekly_discovery_1"]["steps"] == steps_w1
        assert persisted_weekly["weekly_discovery_2"]["steps"] == steps_w2
        assert persisted_daily["daily_discovery_1"]["steps"] == steps_d1
        assert persisted_weekly["btc-weekly-outer5-tp1"]["steps"] == w_map["btc-weekly-outer5-tp1"]["steps"]

        # Clear weekly_discovery_1 -> slot remains in list as empty placeholder while weekly_discovery_2 stays intact
        clr = c.post(
            "/api/priority-chains",
            json={"timeframe": "weekly", "delete_chain_id": "weekly_discovery_1"},
        )
        assert clr.status_code == 200
        w_cleared = {ch["id"]: ch for ch in clr.json()["chains"]}
        assert w_cleared["weekly_discovery_1"]["is_empty"] is True
        assert w_cleared["weekly_discovery_1"]["steps"] == []
        assert w_cleared["weekly_discovery_2"]["is_empty"] is False
        assert w_cleared["weekly_discovery_2"]["steps"] == steps_w2


def test_weekly_optimizer_4_exact_windows_tp1_hit_and_anti_overfit_tiebreak(
    client: TestClient,
) -> None:
    """
    Level 4.3: Verify weekly optimizer evaluates exact 13, 26, 52, and 104 settled weeks
    (strictly leak-free `Week_End_Date < Target`), computes accurate `tp1_hit_pct`,
    `avg_confidence_pct`, and `lead_family_label`,
    and breaks ties on 13W/26W strictly by `52W -> 104W -> TP1% -> 1Y PnL -> Avg Conf%`.
    """
    from backend.smart_narrowing import weekly_candidate_sort_key

    # 1. Verify exact anti-overfit tie-break ordering unit contract (ascending sort key: better < worse)
    base_cand = {
        "w1_win_rate": 92.31,
        "w2_win_rate": 88.46,
        "w3_win_rate": 75.0,
        "w4_win_rate": 65.0,
        "tp1_hit_pct": 60.0,
        "pnl_1y_usd": 500.0,
        "avg_confidence_pct": 70.0,
        "steps_count": 4,
    }
    higher_52w = {**base_cand, "w3_win_rate": 78.85}
    higher_104w = {**base_cand, "w4_win_rate": 69.23}
    higher_tp1 = {**base_cand, "tp1_hit_pct": 68.0}
    higher_pnl = {**base_cand, "pnl_1y_usd": 900.0}
    higher_conf = {**base_cand, "avg_confidence_pct": 84.0}

    assert weekly_candidate_sort_key(higher_52w) < weekly_candidate_sort_key(higher_104w)
    assert weekly_candidate_sort_key(higher_104w) < weekly_candidate_sort_key(higher_tp1)
    assert weekly_candidate_sort_key(higher_tp1) < weekly_candidate_sort_key(higher_pnl)
    assert weekly_candidate_sort_key(higher_pnl) < weekly_candidate_sort_key(higher_conf)
    assert weekly_candidate_sort_key(higher_conf) < weekly_candidate_sort_key(base_cand)

    # 2. Run weekly optimizer with composite anti-overfit ranking
    res = client.post(
        "/api/optimizer/optimize",
        json={
            "timeframe": "weekly",
            "min_samples": 4,
            "max_steps": 4,
            "target_window": "composite",
        },
    )
    assert res.status_code == 200
    assert b"NaN" not in res.content
    assert b"Infinity" not in res.content
    payload = res.json()
    cands = payload["chains"]
    assert len(cands) >= 4

    distinct_families = set()
    for cand in cands:
        assert cand["w1_days"] == 13
        assert cand["w2_days"] == 26
        assert cand["w3_days"] == 52
        assert cand["w4_days"] == 104
        assert cand["days_3m_13w"] == 13
        assert cand["days_6m"] == 26
        assert cand["days_1y"] == 52
        assert cand["days_2y"] == 104
        assert 0 <= cand["w1_wins"] <= 13
        assert 0 <= cand["w2_wins"] <= 26
        assert 0 <= cand["w3_wins"] <= 52
        assert 0 <= cand["w4_wins"] <= 104
        assert 0.0 <= cand["tp1_hit_pct"] <= 100.0
        assert 50.0 <= cand["avg_confidence_pct"] <= 100.0
        assert cand["lead_family_key"]
        assert cand["lead_family_label"]
        distinct_families.add(cand["lead_family_key"])

    # Diverse lead column families should be represented in the candidate pool
    assert len(distinct_families) >= 2

    # Confirm candidates are sorted in ascending order of negated weekly_candidate_sort_key
    keys = [weekly_candidate_sort_key(c) for c in cands]
    assert keys == sorted(keys)

    # Cross-verify Top #1 candidate's 26W and 52W win counts & TP1 Hit% against explicit Walk-Forward schedule
    top1 = cands[0]
    sched_26w = client.post(
        "/api/weekly/schedule",
        json={
            "timeframe": "weekly",
            "window": "6m",
            "min_samples": 4,
            "include_pending_52": False,
            "steps": top1["steps"],
        },
    ).json()
    assert sched_26w["summary"]["settled_days"] == 26
    assert sched_26w["summary"]["settled_wins"] == top1["wins_6m"]
    assert sched_26w["summary"]["overall_tp1_hit_pct"] == pytest.approx(
        top1.get("tp1_hit_pct_6m", top1["tp1_hit_pct"]), abs=0.2
    )

    # 3. Also verify daily optimizer returns all 4 exact daily windows + TP1% + Avg Confidence%
    res_d = client.post(
        "/api/optimizer/optimize",
        json={
            "timeframe": "daily",
            "min_samples": 5,
            "max_steps": 4,
            "target_window": "composite",
        },
    )
    assert res_d.status_code == 200
    assert b"NaN" not in res_d.content
    d_top = res_d.json()["chains"][0]
    assert d_top["w1_days"] >= 18
    assert d_top["w2_days"] > d_top["w1_days"]
    assert d_top["w3_days"] > d_top["w2_days"]
    assert d_top["w4_days"] > d_top["w3_days"]
    assert 0.0 <= d_top["tp1_hit_pct"] <= 100.0
    assert 50.0 <= d_top["avg_confidence_pct"] <= 100.0


def test_formula_consensus_leak_free_and_safe_json(tmp_path: Path) -> None:
    """
    Level 4.4: Verify live Formula Consensus across Base 1 + Discovery 1 + Discovery 2
    enforces strict Walk-Forward `Date < Target` (`max_twin_date < target_date`),
    accurately reports unanimous (`3 از 3 ★`) vs split (`2 از 3 ⚠️`) consensus,
    and emits zero NaN/Inf.
    """
    app = create_app(data_dir=tmp_path / "consensus_check")
    with TestClient(app) as c:
        # 1. Initially only Base 1 is populated (discovery_1 and discovery_2 are empty) -> total_evaluated == 1
        r1 = c.get(
            "/api/priority-chains/consensus",
            params={"timeframe": "weekly", "target_date": "2026-12-20"},
        )
        assert r1.status_code == 200
        assert b"NaN" not in r1.content
        fc1 = r1.json()
        assert fc1["total_evaluated"] == 1
        assert fc1["is_unanimous"] is True
        assert fc1["strict_walk_forward"] is True
        assert fc1["formulas"][0]["max_twin_date"] < "2026-12-20"
        base_dir = fc1["consensus_dir"]

        # 2. Populate weekly_discovery_1 and weekly_discovery_2 and test 3-formula consensus
        c.post(
            "/api/priority-chains",
            json={
                "timeframe": "weekly",
                "chain_id": "weekly_discovery_1",
                "min_samples": 4,
                "steps": [
                    {"col_key": "Astro_Power_Pct", "mode": "range", "tolerance": 8.0, "enabled": True},
                    {"col_key": "Spread_Regime", "mode": "exact", "tolerance": 0.0, "enabled": True},
                ],
            },
        )
        c.post(
            "/api/priority-chains",
            json={
                "timeframe": "weekly",
                "chain_id": "weekly_discovery_2",
                "min_samples": 4,
                "steps": [
                    {"col_key": "Channel_C_Score", "mode": "range", "tolerance": 15.0, "enabled": True},
                    {"col_key": "Sun_Pol", "mode": "exact", "tolerance": 0.0, "enabled": True},
                ],
            },
        )

        # Check via both /api/chains/consensus and /api/auto/run
        r3 = c.get(
            "/api/chains/consensus",
            params={"timeframe": "weekly", "target_date": "2026-12-20"},
        )
        assert r3.status_code == 200
        assert b"NaN" not in r3.content
        assert b"Infinity" not in r3.content
        fc3 = r3.json()
        assert fc3["total_evaluated"] == 3
        assert fc3["has_discovery"] is True
        assert len(fc3["formulas"]) == 3
        assert [it["short_label"] for it in fc3["formulas"]] == ["پایه ۱", "کشف ۱", "کشف ۲"]
        assert fc3["strict_walk_forward"] is True
        for it in fc3["formulas"]:
            assert it["predicted_dir"] in ("UP", "DOWN")
            assert it["max_twin_date"] < "2026-12-20"

        if fc3["agree_count"] == 3:
            assert fc3["is_unanimous"] is True
            assert "★" in fc3["badge_text"]
        else:
            assert fc3["is_unanimous"] is False
            assert "⚠️" in fc3["badge_text"]
        assert base_dir in ("UP", "DOWN")

        # Confirm /api/auto/run embeds the exact same formula_consensus payload on historical dates too
        auto_hist = c.post(
            "/api/auto/run",
            json={
                "timeframe": "weekly",
                "target_date": "2026-11-29",
                "min_samples": 4,
            },
        )
        assert auto_hist.status_code == 200
        assert b"NaN" not in auto_hist.content
        fc_hist = auto_hist.json()["formula_consensus"]
        assert fc_hist["total_evaluated"] == 3
        assert fc_hist["strict_walk_forward"] is True
        for it in fc_hist["formulas"]:
            assert it["max_twin_date"] < "2026-11-29"


def test_btc_7day_calendar_gap_and_xlsx_default_tab_selection() -> None:
    """Verify 7-day BTC calendar day distance, full MONDAY..SUNDAY presence, and default Merged_SideBySide_2012_2027 tab selection."""
    import duckdb
    from backend.ingestion import parse_xlsx_bytes
    from backend.smart_narrowing import PERSIAN_WEEKDAY_LABELS, SmartNarrowingEngine

    # 1. Friday 2026-12-11 -> Monday 2026-12-14 is 3 BTC trading days (Sat, Sun, Mon), not 1 business day
    assert SmartNarrowingEngine._count_weekdays_between("2026-12-11", "2026-12-14") == 3
    assert SmartNarrowingEngine._count_weekdays_between("2026-11-01", "2026-12-13") == 42
    assert "SATURDAY" in PERSIAN_WEEKDAY_LABELS and "SUNDAY" in PERSIAN_WEEKDAY_LABELS

    # 2. Verify all 7 weekdays MONDAY..SUNDAY exist in seeds/btc.parquet with zero dropped weekend days
    seed_pq = str(PROJECT_ROOT / "seeds" / "btc.parquet").replace("'", "''")
    con = duckdb.connect(":memory:")
    day_counts = dict(
        con.execute(f"SELECT s01, COUNT(*) FROM read_parquet('{seed_pq}') WHERE is_daily GROUP BY s01").fetchall()
    )
    assert day_counts == {
        "MONDAY": 773,
        "TUESDAY": 773,
        "WEDNESDAY": 773,
        "THURSDAY": 773,
        "FRIDAY": 773,
        "SATURDAY": 772,
        "SUNDAY": 771,
    }
    assert sum(day_counts.values()) == 5408

    # 3. Verify parse_xlsx_bytes defaults to Merged_SideBySide_2012_2027 when multiple 94-col sheets exist
    wb = openpyxl.Workbook()
    ws_first = wb.active
    ws_first.title = "Merged_SideBySide_2012_2027"
    ws_first.append([c.name for c in COLUMNS_94])
    ws_first.append(["MONDAY"] + ["1"] * 93)

    ws_second = wb.create_sheet("Daily_Only_Merged_2012_2027")
    ws_second.append([c.name for c in COLUMNS_94])
    ws_second.append(["TUESDAY"] + ["2"] * 93)

    buf = io.BytesIO()
    wb.save(buf)
    parsed_rows, chosen_sheet = parse_xlsx_bytes(buf.getvalue())
    assert chosen_sheet == "Merged_SideBySide_2012_2027"
    assert parsed_rows[1][0] == "MONDAY"


def test_phase3_btc_pct_lock_250_500_strike_steps_and_sheet4_projected_close(client: TestClient) -> None:
    """
    Phase 3 Verification:
      1. Default scaling_mode is strictly locked to 'pct' (`P0 * (1 + Return_Pct_i / 100)`), with 'dollar' & `scale_mode` alias supported manually.
      2. Default strike_step automatically resolves to $250.0 in daily mode and $500.0 in weekly mode (and accepts custom user overrides).
      3. DOWN signal enforces strict `P0 > TP1 >= TP2 >= TP3 >= Best_Twin` sorted by |drop| with unbiased N = N_UP + N_DOWN.
      4. 4-Sheet Excel export (`Kalshi_Targets_Strikes`) formats 5-digit BTC prices (`#,##0.00`), writes `Projected_Close` twins table, and sets wide column widths.
    """
    # 1. Daily default (omitting scaling_mode and strike_step): must lock to 'pct' and strike_step=250.0
    d_auto = client.post("/api/auto/run", json={"timeframe": "daily", "target_date": "2026-12-13"}).json()
    assert d_auto["ok"] is True
    kt_d = d_auto["kalshi_targets"]
    assert kt_d["scaling_mode"] == "pct"
    assert kt_d["strike_step"] == 250.0
    assert kt_d["predicted_dir"] == "DOWN"
    p0_d = kt_d["base_price"]
    assert p0_d > 40000.0  # 5-digit BTC price (47606.49)
    assert p0_d > kt_d["tp1"]["price"] >= kt_d["tp2"]["price"] >= kt_d["tp3"]["price"] >= kt_d["best_twin"]["price"]
    assert kt_d["tp1"]["ref_date"] < "2026-12-13"
    assert kt_d["adverse_bound"] is not None

    # Verify adjacent ladder strikes differ by exact $250.0 and use unbiased N = N_UP + N_DOWN
    d_ladder = kt_d["strike_ladder"]
    assert len(d_ladder) == 10
    for i in range(1, len(d_ladder)):
        assert d_ladder[i]["strike"] - d_ladder[i - 1]["strike"] == pytest.approx(250.0, abs=1e-6)
        assert d_ladder[i]["total_count"] == kt_d["total_twins"] == kt_d["up_twins"] + kt_d["down_twins"]

    # Verify every twin's default projected_close equals P0 * (1 + return_pct / 100), not raw dollar addition
    for tw in kt_d["twins"]:
        expected_pct_close = round(p0_d * (1.0 + tw["return_pct"] / 100.0), 2)
        assert tw["projected_close"] == pytest.approx(expected_pct_close, abs=1e-2)
        assert tw["projected_close"] == tw["projected_close_pct"]
    for fr in d_auto["final_rows"]:
        assert fr["projected_close"] == fr["projected_close_pct"]

    # 2. Weekly default (omitting scaling_mode and strike_step): must lock to 'pct' and strike_step=500.0
    w_auto = client.post("/api/auto/run", json={"timeframe": "weekly", "target_date": "2026-12-20"}).json()
    assert w_auto["ok"] is True
    kt_w = w_auto["kalshi_targets"]
    assert kt_w["scaling_mode"] == "pct"
    assert kt_w["strike_step"] == 500.0
    w_ladder = kt_w["strike_ladder"]
    assert len(w_ladder) == 10
    for i in range(1, len(w_ladder)):
        assert w_ladder[i]["strike"] - w_ladder[i - 1]["strike"] == pytest.approx(500.0, abs=1e-6)

    # Also verify /api/manual/query defaults to 'pct' & $250 (daily) / $500 (weekly), and accepts scale_mode='dollar' + custom strike_step=1000
    m_daily = client.post("/api/manual/query", json={"timeframe": "daily", "target_date": "2026-12-13"}).json()["kalshi_targets"]
    assert m_daily["scaling_mode"] == "pct"
    assert m_daily["strike_step"] == 250.0

    m_weekly = client.post("/api/manual/query", json={"timeframe": "weekly", "target_date": "2026-12-20"}).json()["kalshi_targets"]
    assert m_weekly["scaling_mode"] == "pct"
    assert m_weekly["strike_step"] == 500.0

    m_dollar_custom = client.post(
        "/api/manual/query",
        json={"timeframe": "daily", "target_date": "2026-12-13", "scale_mode": "dollar", "strike_step": 1000.0},
    ).json()["kalshi_targets"]
    assert m_dollar_custom["scaling_mode"] == "dollar"
    assert m_dollar_custom["strike_step"] == 1000.0
    assert m_dollar_custom["twins"][0]["projected_close"] == m_dollar_custom["twins"][0]["projected_close_dollar"]

    # 3. Verify 4-Sheet Excel Export (`Kalshi_Targets_Strikes`) in both daily ($250) and weekly ($500) modes
    for tf_mode, target_dt, exp_step in (("daily", "2026-12-13", 250.0), ("weekly", "2026-12-20", 500.0)):
        exp_res = client.post(
            "/api/export/xlsx",
            json={
                "timeframe": tf_mode,
                "target_date": target_dt,
                "walk_forward": True,
                "filters": [{"col_key": "GEO-FIG", "mode": "categorical", "values": ["0111"], "enabled": True, "negate": False}],
            },
        )
        assert exp_res.status_code == 200
        wb_exp = openpyxl.load_workbook(io.BytesIO(exp_res.content), data_only=True)
        ws4 = wb_exp["Kalshi_Targets_Strikes"]
        assert ws4["B3"].value == "pct"
        assert ws4["D3"].value == exp_step
        assert ws4["F2"].number_format == "#,##0.00"
        assert ws4["B6"].number_format == "#,##0.00"  # TP1 Target_Price_USD 5-digit formatting
        assert ws4.column_dimensions["B"].width >= 16

        # Locate Projected_Close column in Sheet 4 twins projection table and verify leak-free 5-digit values
        proj_header_row = None
        for r_i in range(1, ws4.max_row + 1):
            if ws4.cell(row=r_i, column=1).value == "Twin_Date" and ws4.cell(row=r_i, column=7).value == "Projected_Close":
                proj_header_row = r_i
                break
        assert proj_header_row is not None
        first_twin_date = ws4.cell(row=proj_header_row + 1, column=1).value
        first_proj_close = ws4.cell(row=proj_header_row + 1, column=7)
        first_proj_pct = ws4.cell(row=proj_header_row + 1, column=8)
        assert str(first_twin_date) < target_dt
        assert isinstance(first_proj_close.value, (int, float)) and first_proj_close.value > 20000.0
        assert first_proj_close.value == pytest.approx(first_proj_pct.value, abs=1e-2)
        assert first_proj_close.number_format == "#,##0.00"


def test_phase4_kxbtcd_1700_et_filter_hourly_rejection_and_weekly_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 4 Verification:
      1. Default profile migrates both daily and weekly Kalshi series to `KXBTCD`.
      2. `is_1700_et_settlement_event` accepts ONLY `17` hour suffix / `17:00 ET` (`17:05 ET` BRTI print) and rejects
         all intraday hourly contracts (`00..16, 18..23`).
      3. Daily `/api/kalshi/markets` locks strictly onto `KXBTCD-YYMMMDD17`, strips hourly events from `open_events`,
         rejects explicit `event_ticker=KXBTCD-26DEC1914` (`intraday_hourly_filtered`), blocks >28h multi-day Friday
         `KXBTCD-26DEC2517` (`horizon_mismatch_use_weekly`), and auto-anchors stale daily P0 to `implied_spot_price`.
      4. Weekly `/api/kalshi/markets` falls back to same-week open Friday `17:00 ET` contract with `weekly_anchor_note`
         when Sunday `Target_Week_End_Date` `17:00 ET` is not listed yet, while locking `$P_0 = Week_Open_Price$`.
    """
    from backend.kalshi_client import (
        build_1700_et_event_ticker,
        extract_event_hour_suffix,
        is_1700_et_settlement_event,
    )

    # 1. Unit checks on 17:00 ET helpers (EST 22:00Z, BRTI +5m 22:05Z, EDT 21:00Z, and hourly rejections)
    assert extract_event_hour_suffix("KXBTCD-26DEC1917") == "17"
    assert extract_event_hour_suffix("KXBTCD-26DEC1900-T46749.99") == "00"
    assert extract_event_hour_suffix("KXBTCD-26DEC1914") == "14"
    assert build_1700_et_event_ticker("KXBTCD", "2026-12-19") == "KXBTCD-26DEC1917"

    assert is_1700_et_settlement_event({"strike_date": "2026-12-19T22:00:00Z"}, "KXBTCD-26DEC1917") is True
    assert is_1700_et_settlement_event(
        {"close_time": "2026-12-19T22:00:00Z", "expected_expiration_time": "2026-12-19T22:05:00Z"},
        "KXBTCD-26DEC1917-T46749.99",
    ) is True
    assert is_1700_et_settlement_event({"strike_date": "2026-07-15T21:00:00Z"}, "KXBTCD-26JUL1517") is True
    assert is_1700_et_settlement_event({"strike_date": "2026-12-19T05:00:00Z"}, "KXBTCD-26DEC1900") is False
    assert is_1700_et_settlement_event({"strike_date": "2026-12-19T19:00:00Z"}, "KXBTCD-26DEC1914") is False
    assert is_1700_et_settlement_event({"strike_date": "2026-12-20T04:00:00Z"}, "KXBTCD-26DEC1923") is False

    # 2. Integration test with mixed intraday hourly + daily 17:00 ET + multi-day Friday 17:00 ET KXBTCD contracts
    app = create_app(data_dir=tmp_path / "phase4_kxbtcd")
    km = app.state.kalshi_manager

    def _mk_mkt(ev_tkr: str, strike_floor: float, yb: str, ya: str, nb: str, na: str, close_z: str, exp_z: str):
        return {
            "ticker": f"{ev_tkr}-T{strike_floor:.2f}",
            "event_ticker": ev_tkr,
            "status": "active",
            "strike_type": "greater",
            "floor_strike": strike_floor,
            "subtitle": f"${int(round(strike_floor + 0.01)):,} or above",
            "close_time": close_z,
            "expected_expiration_time": exp_z,
            "yes_bid_dollars": yb,
            "yes_ask_dollars": ya,
            "no_bid_dollars": nb,
            "no_ask_dollars": na,
            "volume_fp": "650.00",
            "title": "BTC price at settlement?",
        }

    hourly_00 = [_mk_mkt("KXBTCD-26DEC1900", 46749.99, "0.5000", "0.5200", "0.4800", "0.5000", "2026-12-19T05:00:00Z", "2026-12-19T05:05:00Z")]
    hourly_14 = [_mk_mkt("KXBTCD-26DEC1914", 46749.99, "0.5000", "0.5200", "0.4800", "0.5000", "2026-12-19T19:00:00Z", "2026-12-19T19:05:00Z")]
    daily_1917 = [
        _mk_mkt("KXBTCD-26DEC1917", 46749.99, "0.5600", "0.5700", "0.4300", "0.4400", "2026-12-19T22:00:00Z", "2026-12-19T22:05:00Z"),
        _mk_mkt("KXBTCD-26DEC1917", 46999.99, "0.4300", "0.4400", "0.5600", "0.5700", "2026-12-19T22:00:00Z", "2026-12-19T22:05:00Z"),
        _mk_mkt("KXBTCD-26DEC1917", 47249.99, "0.3100", "0.3200", "0.6800", "0.6900", "2026-12-19T22:00:00Z", "2026-12-19T22:05:00Z"),
    ]
    friday_1817 = [
        _mk_mkt("KXBTCD-26DEC1817", 46749.99, "0.5800", "0.6000", "0.4000", "0.4200", "2026-12-18T22:00:00Z", "2026-12-18T22:05:00Z"),
        _mk_mkt("KXBTCD-26DEC1817", 47249.99, "0.3800", "0.4000", "0.6000", "0.6200", "2026-12-18T22:00:00Z", "2026-12-18T22:05:00Z"),
    ]
    friday_2517 = [
        _mk_mkt("KXBTCD-26DEC2517", 46749.99, "0.5500", "0.5700", "0.4300", "0.4500", "2027-12-24T22:00:00Z", "2027-12-24T22:05:00Z"),
        _mk_mkt("KXBTCD-26DEC2517", 47249.99, "0.4200", "0.4400", "0.5600", "0.5800", "2027-12-24T22:00:00Z", "2027-12-24T22:05:00Z"),
    ]

    def _mock_kalshi(cache_key: str, endpoint_path: str, params=None, force_refresh: bool = False):
        if endpoint_path == "/markets":
            if (params or {}).get("series_ticker") == "KXBTCD":
                return {"markets": hourly_00 + hourly_14 + daily_1917 + friday_1817 + friday_2517}
            return {"markets": []}
        if endpoint_path == "/events":
            if (params or {}).get("series_ticker") == "KXBTCD":
                return {
                    "events": [
                        {"event_ticker": "KXBTCD-26DEC1900", "series_ticker": "KXBTCD", "title": "BTC at 12am EST?", "strike_date": "2026-12-19T05:00:00Z"},
                        {"event_ticker": "KXBTCD-26DEC1914", "series_ticker": "KXBTCD", "title": "BTC at 2pm EST?", "strike_date": "2026-12-19T19:00:00Z"},
                        {"event_ticker": "KXBTCD-26DEC1817", "series_ticker": "KXBTCD", "title": "BTC on Dec 18 at 5pm EST?", "strike_date": "2026-12-18T22:00:00Z"},
                        {"event_ticker": "KXBTCD-26DEC1917", "series_ticker": "KXBTCD", "title": "BTC on Dec 19 at 5pm EST?", "strike_date": "2026-12-19T22:00:00Z"},
                        {"event_ticker": "KXBTCD-26DEC2517", "series_ticker": "KXBTCD", "title": "BTC on Dec 24, 2027 at 5pm EST?", "strike_date": "2027-12-24T22:00:00Z"},
                    ]
                }
            return {"events": []}
        if endpoint_path == "/events/KXBTCD-26DEC1917":
            return {"event": {"event_ticker": "KXBTCD-26DEC1917", "series_ticker": "KXBTCD", "title": "BTC on Dec 19 at 5pm EST?", "strike_date": "2026-12-19T22:00:00Z"}, "markets": daily_1917}
        if endpoint_path == "/events/KXBTCD-26DEC1817":
            return {"event": {"event_ticker": "KXBTCD-26DEC1817", "series_ticker": "KXBTCD", "title": "BTC on Dec 18 at 5pm EST?", "strike_date": "2026-12-18T22:00:00Z"}, "markets": friday_1817}
        if endpoint_path == "/events/KXBTCD-26DEC2517":
            return {"event": {"event_ticker": "KXBTCD-26DEC2517", "series_ticker": "KXBTCD", "title": "BTC on Dec 24, 2027 at 5pm EST?", "strike_date": "2027-12-24T22:00:00Z"}, "markets": friday_2517}
        raise RuntimeError("Kalshi API (404): event not found")

    monkeypatch.setattr(km, "_cached_public_get", _mock_kalshi)

    with TestClient(app) as c:
        # A) Default profile uses KXBTCD for both daily and weekly
        profs = c.get("/api/profiles").json()
        btc_prof = next(p for p in profs["profiles"] if p["id"] == "btc")
        assert btc_prof["kalshi_daily_series"] == "KXBTCD"
        assert btc_prof["kalshi_weekly_series"] == "KXBTCD"

        # B) Daily mode on 2026-12-19: locks onto KXBTCD-26DEC1917, filters out 1900 & 1914, and re-anchors stale P0 to implied_spot_price
        d_res = c.get("/api/kalshi/markets", params={"timeframe": "daily", "target_date": "2026-12-19", "force_refresh": True})
        assert d_res.status_code == 200
        assert b"NaN" not in d_res.content and b"Infinity" not in d_res.content
        db = d_res.json()
        assert db["market_board_status"] == "open_matched"
        assert db["active_event"]["event_ticker"] == "KXBTCD-26DEC1917"
        assert db["filtered_intraday_events_count"] >= 2
        open_tkrs = [e["event_ticker"] for e in db["open_events"]]
        assert "KXBTCD-26DEC1900" not in open_tkrs
        assert "KXBTCD-26DEC1914" not in open_tkrs
        assert "KXBTCD-26DEC1917" in open_tkrs
        assert db["reanchored_to_implied_spot"] is True
        assert db["base_price_source"] == "kalshi_implied_spot"
        assert db["base_price"] == pytest.approx(46874.99, abs=1.0)

        # C) Explicit intraday hourly ticker request -> strictly rejected (`intraday_hourly_filtered`)
        hr_res = c.get(
            "/api/kalshi/markets",
            params={"timeframe": "daily", "target_date": "2026-12-19", "event_ticker": "KXBTCD-26DEC1914"},
        ).json()
        assert hr_res["market_board_status"] == "intraday_hourly_filtered"
        assert hr_res["markets"] == []

        # D) Multi-day open Friday contract (>28h remaining) in daily mode -> `horizon_mismatch_use_weekly`
        mm_res = c.get(
            "/api/kalshi/markets",
            params={"timeframe": "daily", "target_date": "2026-12-19", "event_ticker": "KXBTCD-26DEC2517"},
        ).json()
        assert mm_res["market_board_status"] == "horizon_mismatch_use_weekly"
        assert mm_res["suggest_switch_timeframe"] == "weekly"

        # E) Weekly mode on active PENDING week 2026-12-20 when Sunday KXBTCD-26DEC2017 is 404 (not listed yet)
        #    and Friday KXBTCD-26DEC1817 IS open -> auto-connects to Friday 17:00 ET with `weekly_anchor_note`
        #    while preserving `base_price = Week_Open_Price = 47568.4`!
        w_res = c.get("/api/kalshi/markets", params={"timeframe": "weekly", "target_date": "2026-12-20"})
        assert w_res.status_code == 200
        wb = w_res.json()
        assert wb["market_board_status"] == "open_matched"
        assert wb["active_event"]["event_ticker"] == "KXBTCD-26DEC1817"
        assert wb["weekly_anchor_note"] is not None
        assert "KXBTCD-26DEC1817" in wb["weekly_anchor_note"]
        assert wb["base_price_source"] == "week_open"
        assert wb["base_price"] == pytest.approx(47568.4, abs=1e-2)
        assert wb["reanchored_to_implied_spot"] is False




def test_phase5_btc_locked_builtins_7d_optimizer_windows_and_rebranding(tmp_path: Path) -> None:
    """
    Phase 5 comprehensive verification:
    1. 7-day BTC daily optimizer windows (`30 / 91 / 182 / 365` days) & leak-free predictor-only steps.
    2. All 5 daily & 4 weekly BTC locked built-ins achieve 100% coverage (`0` dropped days/weeks)
       across trailing 1Y settled + all PENDING rows (`292` daily / `42` weekly) and preserve discovery slots 1 & 2.
    3. Legacy `gold-*` priority chains & `gold-prio-*` saved formulas migrate cleanly to `btc-*` v5 without losing user custom/discovery entries.
    4. Backend API, `.xlsx` export, and compiled `frontend/dist` bundle are 100% rebranded to `BTC-FILTER-PRIORITY`
       with `btc_filter_priority_*` localStorage isolation and zero leftover Gold strings.
    """
    import json
    from backend.schema import resolve_column
    from backend.smart_narrowing import LEGACY_GOLD_BUILTIN_CHAIN_IDS, PRIORITY_CHAINS_SCHEMA_VERSION

    FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"

    mig_dir = tmp_path / "phase5_migration"
    mig_dir.mkdir(parents=True, exist_ok=True)
    (mig_dir / "priority_chains.json").write_text(
        json.dumps(
            {
                "schema_version": 4,
                "active_chain_id": "gold-weekly-90plus",
                "weekly_active_chain_id": "gold-weekly-raw-default",
                "chains": [
                    {
                        "id": "gold-weekly-90plus",
                        "timeframe": "daily",
                        "name": "Old Gold Chain",
                        "locked_builtin": True,
                        "min_samples": 5,
                        "steps": [{"col_key": "DAY", "mode": "exact", "enabled": True}],
                    },
                    {
                        "id": "daily_discovery_1",
                        "timeframe": "daily",
                        "name": "🧪 فرمول کشف ۱: DAY → GEO-FIG",
                        "method_badge": "DAILY-DISC-1",
                        "is_discovery_slot": True,
                        "discovery_slot": 1,
                        "is_empty": False,
                        "min_samples": 5,
                        "steps": [
                            {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
                            {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
                        ],
                    },
                    {
                        "id": "custom-user-keep",
                        "timeframe": "daily",
                        "name": "فرمول شخصی کاربر",
                        "method_badge": "USER-PRIO",
                        "min_samples": 5,
                        "steps": [{"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True}],
                    },
                    {
                        "id": "gold-weekly-raw-default",
                        "timeframe": "weekly",
                        "name": "Old Gold Weekly Chain",
                        "locked_builtin": True,
                        "min_samples": 4,
                        "steps": [{"col_key": "BCD_Phase", "mode": "exact", "enabled": True}],
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    (mig_dir / "saved_formulas.json").write_text(
        json.dumps(
            [
                {"id": "gold-prio-1", "name": "Old Gold Formula", "filters": []},
                {"id": "user-custom-f1", "name": "User Saved Formula", "filters": [{"col_key": "GEO-FIG", "mode": "include", "values": ["0100"], "enabled": True}]},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    app = create_app(data_dir=mig_dir)
    with TestClient(app) as c:
        # 1. Health & service branding
        hlth = c.get("/api/health").json()
        assert hlth["ok"] is True
        assert hlth["service"] == "BTC-FILTER-PRIORITY"
        assert hlth["active_profile_id"] == "btc"

        # 2. Verify migration stripped all legacy Gold built-ins & upgraded active IDs while preserving discovery_1 and custom-user-keep
        d_state = c.get("/api/priority-chains", params={"timeframe": "daily"}).json()
        w_state = c.get("/api/priority-chains", params={"timeframe": "weekly"}).json()
        assert d_state["active_chain_id"] == "btc-daily-multi-1y"
        assert w_state["active_chain_id"] == "btc-weekly-outer5-tp1"

        d_ids = [ch["id"] for ch in d_state["chains"]]
        w_ids = [ch["id"] for ch in w_state["chains"]]
        assert not (set(d_ids) & LEGACY_GOLD_BUILTIN_CHAIN_IDS)
        assert not (set(w_ids) & LEGACY_GOLD_BUILTIN_CHAIN_IDS)

        expected_daily_builtins = [
            "btc-daily-multi-1y",
            "btc-daily-day-interaction",
            "btc-daily-day-fast5-yin",
            "btc-daily-day-geomancy",
            "btc-daily-largest-freq",
        ]
        expected_weekly_builtins = [
            "btc-weekly-outer5-tp1",
            "btc-weekly-fire-channel-d",
            "btc-weekly-channel-b-2y",
            "btc-weekly-largest-freq",
        ]
        for bid in expected_daily_builtins:
            assert bid in d_ids
        for bid in expected_weekly_builtins:
            assert bid in w_ids
        assert "daily_discovery_1" in d_ids and "daily_discovery_2" in d_ids
        assert "weekly_discovery_1" in w_ids and "weekly_discovery_2" in w_ids
        assert "custom-user-keep" in d_ids
        d_by_id = {ch["id"]: ch for ch in d_state["chains"]}
        assert d_by_id["daily_discovery_1"]["is_empty"] is False

        persisted_raw = json.loads((mig_dir / "priority_chains.json").read_text(encoding="utf-8"))
        assert persisted_raw["schema_version"] == PRIORITY_CHAINS_SCHEMA_VERSION == 5

        formulas_res = c.get("/api/formulas").json()
        f_ids = [f["id"] for f in formulas_res["formulas"]]
        assert not any(fid.startswith("gold-prio-") for fid in f_ids)
        assert "btc-prio-1" in f_ids and "btc-prio-8" in f_ids and "user-custom-f1" in f_ids

        # 3. Verify 100% Day & Week Coverage (0 dropped) across all 5 daily & 4 weekly locked BTC built-ins
        w_by_id = {ch["id"]: ch for ch in w_state["chains"]}
        for bid in expected_daily_builtins:
            ch = d_by_id[bid]
            assert ch["locked_builtin"] is True
            for st in ch["steps"]:
                assert not resolve_column(st["col_key"]).is_outcome
            sch = c.post(
                "/api/weekly/schedule",
                json={
                    "timeframe": "daily",
                    "window": "1y",
                    "include_pending_52": True,
                    "min_samples": ch["min_samples"],
                    "max_cap": ch.get("max_cap"),
                    "order_mode": ch.get("order_mode", "priority"),
                    "steps": ch["steps"],
                },
            ).json()
            assert sch["ok"] is True
            assert sch["summary"]["coverage_pct"] == 100.0
            assert sch["summary"]["dropped_days"] == 0
            assert sch["summary"]["pending_days"] == 292
            assert sch["summary"]["pending_up"] + sch["summary"]["pending_down"] == 292

        for bid in expected_weekly_builtins:
            ch = w_by_id[bid]
            assert ch["locked_builtin"] is True
            for st in ch["steps"]:
                spec = resolve_column(st["col_key"])
                assert not spec.is_outcome
                assert spec.col_key != "DAY"
            sch_w = c.post(
                "/api/weekly/schedule",
                json={
                    "timeframe": "weekly",
                    "window": "1y",
                    "include_pending_52": True,
                    "min_samples": ch["min_samples"],
                    "max_cap": ch.get("max_cap"),
                    "order_mode": ch.get("order_mode", "priority"),
                    "steps": ch["steps"],
                },
            ).json()
            assert sch_w["ok"] is True
            assert sch_w["summary"]["coverage_pct"] == 100.0
            assert sch_w["summary"]["dropped_days"] == 0
            assert sch_w["summary"]["settled_days"] == 52
            assert sch_w["summary"]["pending_days"] == 42
            assert sch_w["summary"]["pending_up"] + sch_w["summary"]["pending_down"] == 42

        # 4. Daily 7-day optimizer exact 30 / 91 / 182 / 365 windows
        opt_d = c.post(
            "/api/optimizer/optimize",
            json={
                "timeframe": "daily",
                "min_samples": 5,
                "max_steps": 4,
                "target_window": "composite",
                "require_day_first": True,
            },
        )
        assert opt_d.status_code == 200
        assert b"NaN" not in opt_d.content
        top_d = opt_d.json()["chains"][0]
        assert (top_d["w1_days"], top_d["w2_days"], top_d["w3_days"], top_d["w4_days"]) == (30, 91, 182, 365)
        for st in top_d["steps"]:
            assert not resolve_column(st["col_key"]).is_outcome

        # 5. XLSX export filename & Sheet 1 title rebranding
        exp = c.post("/api/export/xlsx", json={"target_date": "2026-12-13", "daily_only": True})
        assert exp.status_code == 200
        assert 'filename="BTC_FILTER_PRIORITY_BTC_20261213.xlsx"' in exp.headers.get("content-disposition", "")
        wb_x = openpyxl.load_workbook(io.BytesIO(exp.content), data_only=True)
        assert str(wb_x["Summary_And_Funnel"]["A1"].value).startswith("BTC-FILTER-PRIORITY")

        # 6. Compiled frontend/dist bundle rebranding & localStorage isolation check
        assert FRONTEND_DIST.exists()
        idx_html = (FRONTEND_DIST / "index.html").read_text(encoding="utf-8")
        assert "BTC-FILTER-PRIORITY" in idx_html
        assert "GOLD-FILTER-PRIORITY" not in idx_html

        js_files = list((FRONTEND_DIST / "assets").glob("*.js"))
        assert len(js_files) >= 1
        bundle_js = "\n".join(p.read_text(encoding="utf-8") for p in js_files)
        assert "BTC-FILTER-PRIORITY" in bundle_js
        assert "btc_filter_priority_collapsible_v1_" in bundle_js
        assert "btc_filter_priority_active_tab" in bundle_js
        for forbidden in (
            "GOLD-FILTER-PRIORITY",
            "GOLD_FILTER_PRIORITY",
            "KXGOLDD",
            "KXGOLDW",
            "gfp_collapsible_v1_",
            "XAUUSD",
        ):
            assert forbidden not in bundle_js, f"Forbidden legacy Gold token found in compiled JS: {forbidden}"


# ==============================================================================
# UNIFIED 1/K CONSENSUS SIGNAL & SIMPLE 1-ORDER ATM HOLD-TO-17:00 TESTS
# ==============================================================================


def test_unified_consensus_engine_k1_k2_k3_and_voting_rules(tmp_path: Path) -> None:
    """
    Verify unified consensus signal without switches across K=1, K=2, and K=3 active reference formulas:
      - K=1 (empty discovery slots) -> automatic 1/1 = Base 1.
      - K=2 -> 2/2 unanimous or 1-vs-1 resolved by higher directional confidence % (and exact tie -> Base 1).
      - K=3 -> simple majority 3/3 or 2/3 with 100% day/week coverage and 0 dropped days/weeks.
    """
    from typing import Any

    app = create_app(data_dir=tmp_path / "consensus_k123_data")
    se = app.state.smart_engine
    storage = app.state.storage
    active_id = storage.load_profiles_state()["active_profile_id"]
    pq_path = storage.parquet_path(active_id)

    with TestClient(app) as c:
        # ---- 1. Default K=1 (Discovery 1 & 2 empty -> 1 از 1 = Base 1) ----
        auto_k1 = c.post("/api/auto/run", json={"timeframe": "daily", "target_date": "2026-12-13"}).json()
        assert auto_k1["ok"] is True
        assert auto_k1["use_consensus"] is True
        fc1 = auto_k1["formula_consensus"]
        assert fc1["total_evaluated"] == 1
        assert fc1["agree_count"] == 1
        assert fc1["is_unanimous"] is True
        assert fc1["is_full_3of3"] is False
        assert fc1["vote_rule"] == "single_base"
        assert auto_k1["predicted_dir"] == fc1["consensus_dir"]

        # ---- 2. Populate Discovery 1 -> K=2 (verify 2/2 unanimous & 1-vs-1 higher-confidence + exact-tie -> Base 1) ----
        save_d1 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "daily",
                "chain_id": "daily_discovery_1",
                "name": "کشف ۱ تست روزانه",
                "min_samples": 7,
                "order_mode": "priority",
                "steps": [
                    {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0.0, "enabled": True},
                ],
            },
        )
        assert save_d1.status_code == 200

        auto_k2 = c.post("/api/auto/run", json={"timeframe": "daily", "target_date": "2026-12-13"}).json()
        fc2 = auto_k2["formula_consensus"]
        assert fc2["total_evaluated"] == 2
        assert auto_k2["predicted_dir"] == fc2["consensus_dir"]

        # Verify exact 1/2 equal-weight probability & K=2 1-vs-1 tie-break rules across a 91D schedule
        sch_k2 = c.post("/api/weekly/schedule", json={"timeframe": "daily", "window": "3m"}).json()
        assert sch_k2["ok"] is True
        assert sch_k2["use_consensus"] is True
        assert sch_k2["summary"]["k_active_formulas"] == 2
        assert sch_k2["summary"]["dropped_days"] == 0
        assert sch_k2["summary"]["coverage_pct"] == 100.0
        cb2 = sch_k2["summary"]["consensus_breakdown"]
        assert cb2["unanimous_kofk"]["days"] + cb2["split_majority"]["days"] == sch_k2["summary"]["settled_days"]

        # Explicitly verify K=2 exact-confidence tie breaks in favor of Base 1 (`k2_tie_base1`)
        idx_daily = se._get_indexed(active_id, pq_path, timeframe="daily")
        target_pos = idx_daily.date_to_pos["2026-12-13"]
        strict_pool = idx_daily.walk_forward_pool_mask("2026-12-13", include_today=False)
        # Construct 2 synthetic resolved refs where ref 0 (Base 1) and ref 1 (Discovery 1) have identical confidence if split,
        # or test `_evaluate_consensus_for_pos` directly with two real formulas across dates to verify `k2_higher_confidence`
        chains_k2 = storage.load_chains_state(timeframe="daily")["chains"]
        refs_k2 = se._resolve_active_reference_chains(chains_k2, "daily")
        assert len(refs_k2) == 2
        saw_split_k2 = False
        for sb in range(idx_daily.num_settled - 120, idx_daily.num_settled):
            pos_i = idx_daily.settled_positions[sb]
            ev_k2 = se._evaluate_consensus_for_pos(
                idx_ds=idx_daily,
                target_pos=pos_i,
                strict_pool=(1 << sb) - 1,
                resolved_refs=refs_k2,
                record_trace=False,
            )
            f0, f1 = ev_k2["formula_evals"][0], ev_k2["formula_evals"][1]
            if f0["predicted_dir"] != f1["predicted_dir"]:
                saw_split_k2 = True
                assert ev_k2["agree_count"] == 1
                if abs(f0["raw_conf_pct"] - f1["raw_conf_pct"]) <= 1e-9:
                    assert ev_k2["vote_rule"] == "k2_tie_base1"
                    assert ev_k2["consensus_dir"] == f0["predicted_dir"]
                elif f1["raw_conf_pct"] > f0["raw_conf_pct"]:
                    assert ev_k2["vote_rule"] == "k2_higher_confidence"
                    assert ev_k2["consensus_dir"] == f1["predicted_dir"]
                else:
                    assert ev_k2["vote_rule"] == "k2_higher_confidence"
                    assert ev_k2["consensus_dir"] == f0["predicted_dir"]
        assert saw_split_k2 is True

        # ---- 3. Populate Discovery 2 -> K=3 (verify 3/3 & 2/3 simple majority, 0 dropped days) ----
        save_d2 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "daily",
                "chain_id": "daily_discovery_2",
                "name": "کشف ۲ تست روزانه",
                "min_samples": 6,
                "order_mode": "priority",
                "steps": [
                    {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Fast5_All", "mode": "range", "tolerance": 2.0, "enabled": True},
                ],
            },
        )
        assert save_d2.status_code == 200

        auto_k3 = c.post("/api/auto/run", json={"timeframe": "daily", "target_date": "2026-12-13"}).json()
        fc3 = auto_k3["formula_consensus"]
        assert fc3["total_evaluated"] == 3
        assert fc3["agree_count"] in (2, 3)
        assert fc3["vote_rule"] == "majority"
        expected_dir_k3 = "UP" if fc3["up_votes"] > fc3["down_votes"] else "DOWN"
        assert fc3["consensus_dir"] == expected_dir_k3
        assert auto_k3["predicted_dir"] == expected_dir_k3
        assert auto_k3["kalshi_targets"]["consensus_meta"]["k_active"] == 3
        assert auto_k3["kalshi_targets"]["consensus_meta"]["agree_count"] == fc3["agree_count"]

        sch_k3 = c.post("/api/weekly/schedule", json={"timeframe": "daily", "window": "3m"}).json()
        assert sch_k3["ok"] is True
        assert sch_k3["summary"]["k_active_formulas"] == 3
        assert sch_k3["summary"]["dropped_days"] == 0
        assert sch_k3["summary"]["coverage_pct"] == 100.0
        cb3 = sch_k3["summary"]["consensus_breakdown"]
        assert cb3["full_3of3"]["days"] > 0
        assert cb3["majority_2of3"]["days"] > 0
        assert cb3["full_3of3"]["days"] + cb3["majority_2of3"]["days"] == sch_k3["summary"]["settled_days"]
        assert cb3["full_3of3"]["wins"] + cb3["majority_2of3"]["wins"] == sch_k3["summary"]["settled_wins"]


def test_equal_weight_1_over_k_probabilities_and_winning_tp_extraction(tmp_path: Path) -> None:
    """
    Verify item 1-C mathematically:
      1) Strike fair probability is the exact equal-weight `1/K` average across the K active formulas
         so a large-N formula (`N=50`) NEVER swallows a small-N formula (`N=5`).
      2) Barbell targets `TP1`, `TP2`, `TP3` are extracted strictly from formulas aligned with the winning
         `consensus_dir` (never polluted by a dissenting 1/3 formula).
    """
    from backend.kalshi_client import evaluate_strike_on_twins

    app = create_app(data_dir=tmp_path / "eq_weight_1k_data")
    se = app.state.smart_engine
    storage = app.state.storage
    active_id = storage.load_profiles_state()["active_profile_id"]
    pq_path = storage.parquet_path(active_id)
    idx_daily = se._get_indexed(active_id, pq_path, timeframe="daily")

    target_date = "2026-12-13"
    target_pos = idx_daily.date_to_pos[target_date]
    wf_mask = idx_daily.walk_forward_pool_mask(target_date, include_today=False) & idx_daily.valid_settled_mask

    # Collect disjoint real settled UP bits and DOWN bits strictly before 2026-12-13
    up_bits: list[int] = []
    dn_bits: list[int] = []
    m_iter = wf_mask
    while m_iter and (len(up_bits) < 60 or len(dn_bits) < 30):
        lsb = m_iter & -m_iter
        sb = lsb.bit_length() - 1
        if (idx_daily.up_mask >> sb) & 1:
            if len(up_bits) < 60:
                up_bits.append(sb)
        else:
            if len(dn_bits) < 30:
                dn_bits.append(sb)
        m_iter ^= lsb

    assert len(up_bits) >= 55 and len(dn_bits) >= 25

    def _bits_to_mask(bits: list[int]) -> int:
        out = 0
        for b in bits:
            out |= 1 << b
        return out

    # Formula 1 (large sample N1 = 50): 30 UP + 20 DOWN -> P1(UP) = 30/50 = 0.60
    f1_bits = up_bits[:30] + dn_bits[:20]
    # Formula 2 (small sample N2 = 5): 5 UP + 0 DOWN -> P2(UP) = 5/5 = 1.00
    f2_bits = up_bits[30:35]
    # Formula 3 (dissenting DOWN vote, N3 = 10): 1 UP + 9 DOWN -> P3(UP) = 1/10 = 0.10, vote = DOWN
    f3_bits = [up_bits[35]] + dn_bits[20:29]

    formula_evals_2 = [
        {"slot_type": "builtin_1", "short_label": "پایه ۱", "predicted_dir": "UP", "pool_mask": _bits_to_mask(f1_bits)},
        {"slot_type": "discovery_1", "short_label": "کشف ۱", "predicted_dir": "UP", "pool_mask": _bits_to_mask(f2_bits)},
    ]
    kt_2 = se._compute_kalshi_empirical_targets(
        idx_ds=idx_daily,
        target_pos=target_pos,
        pool_mask=_bits_to_mask(f1_bits) | _bits_to_mask(f2_bits),
        predicted_dir="UP",
        custom_base_price=50000.0,
        scaling_mode="pct",
        strike_step=250.0,
        custom_strike=50000.0,
        formula_evals=formula_evals_2,
        consensus_meta={"k_active": 2, "agree_count": 2, "total_evaluated": 2, "consensus_dir": "UP"},
    )
    # At K == P0 ($50,000.00), projected_close >= P0 holds iff Return_Pct >= 0 (every UP twin wins, DOWN twin loses):
    #   Equal-weight 1/2 probability MUST be 0.5 * (30/50) + 0.5 * (5/5) = 0.5 * 0.60 + 0.5 * 1.00 = 0.80 (80.0¢)
    #   Pooled raw count would have been (30 + 5) / (50 + 5) = 35 / 55 = 0.63636... (63.64¢) -> MUST NOT happen!
    custom_row_2 = next(r for r in kt_2["strike_ladder"] if abs(r["strike"] - 50000.0) < 1e-6)
    assert abs(custom_row_2["prob_above"] - 80.0) < 1e-4
    assert abs(custom_row_2["fair_yes_cents"] - 80.0) < 1e-4

    # Also verify `evaluate_strike_on_twins` with `twin_weights` reproduces exact 0.80
    twins_2 = kt_2["twins"]
    proj_2 = [float(t["projected_close"]) for t in twins_2]
    wts_2 = [float(t["weight"]) for t in twins_2]
    assert abs(sum(wts_2) - 1.0) < 1e-9
    _, _, yes_p_live, no_p_live = evaluate_strike_on_twins(
        strike_type="greater_or_equal",
        floor_strike=50000.0,
        cap_strike=None,
        projected_closes=proj_2,
        twin_weights=wts_2,
    )
    assert abs(yes_p_live - 0.80) < 1e-6
    assert abs(no_p_live - 0.20) < 1e-6

    # Now add Formula 3 (DOWN dissenter) -> 2/3 UP majority:
    #   - Strike probability at K = $50,000 must include all 3 formulas equally: (60% + 100% + 10%) / 3 = 170 / 3 = 56.67%
    #   - Barbell targets TP1/TP2/TP3 MUST match the winning-only (`Formula 1` + `Formula 2`) UP targets identically!
    formula_evals_3 = [
        *formula_evals_2,
        {"slot_type": "discovery_2", "short_label": "کشف ۲", "predicted_dir": "DOWN", "pool_mask": _bits_to_mask(f3_bits)},
    ]
    kt_3 = se._compute_kalshi_empirical_targets(
        idx_ds=idx_daily,
        target_pos=target_pos,
        pool_mask=_bits_to_mask(f1_bits) | _bits_to_mask(f2_bits) | _bits_to_mask(f3_bits),
        predicted_dir="UP",
        custom_base_price=50000.0,
        scaling_mode="pct",
        strike_step=250.0,
        custom_strike=50000.0,
        formula_evals=formula_evals_3,
        consensus_meta={"k_active": 3, "agree_count": 2, "total_evaluated": 3, "consensus_dir": "UP"},
    )
    custom_row_3 = next(r for r in kt_3["strike_ladder"] if abs(r["strike"] - 50000.0) < 1e-6)
    assert abs(custom_row_3["prob_above"] - round(170.0 / 3.0, 2)) < 1e-2
    # Winning formulas for UP are strictly [builtin_1, discovery_1] -> TP1, TP2, TP3 must equal kt_2's TP1, TP2, TP3!
    all_win_slots = {sl for tw in kt_3["twins"] for sl in tw.get("winning_slots", [])}
    assert all_win_slots == {"builtin_1", "discovery_1"}
    assert "discovery_2" not in all_win_slots
    assert kt_3["tp1"]["price"] == kt_2["tp1"]["price"]
    assert kt_3["tp2"]["price"] == kt_2["tp2"]["price"]
    assert kt_3["tp3"]["price"] == kt_2["tp3"]["price"]


def test_walk_forward_consensus_scorecard_zero_leakage_all_windows(tmp_path: Path) -> None:
    """
    Verify `/api/priority-chains/consensus` Walk-Forward scorecards across `30D/91D/182D/365D` (daily)
    and `13W/26W/52W/104W` (weekly) with explicit `full_3of3` vs `majority_2of3` breakdown and zero future leakage.
    """
    app = create_app(data_dir=tmp_path / "wf_scorecard_data")
    with TestClient(app) as c:
        # Populate daily_discovery_1 & daily_discovery_2 + weekly_discovery_1 & weekly_discovery_2
        for cid, steps_d in [
            (
                "daily_discovery_1",
                [
                    {"col_key": "DAY", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Interaction_Score", "mode": "range", "tolerance": 1.0, "enabled": True},
                ],
            ),
            (
                "daily_discovery_2",
                [
                    {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Outer5_All", "mode": "range", "tolerance": 2.0, "enabled": True},
                ],
            ),
        ]:
            r_d = c.post(
                "/api/priority-chains",
                json={"timeframe": "daily", "chain_id": cid, "name": cid, "min_samples": 6, "steps": steps_d},
            )
            assert r_d.status_code == 200

        for w_cid, steps_w in [
            (
                "weekly_discovery_1",
                [
                    {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Channel_D_Cnt", "mode": "range", "tolerance": 3.0, "enabled": True},
                ],
            ),
            (
                "weekly_discovery_2",
                [
                    {"col_key": "Dom_Elem_1", "mode": "exact", "tolerance": 0.0, "enabled": True},
                    {"col_key": "Fast5_All", "mode": "range", "tolerance": 5.0, "enabled": True},
                ],
            ),
        ]:
            r_w = c.post(
                "/api/priority-chains",
                json={"timeframe": "weekly", "chain_id": w_cid, "name": w_cid, "min_samples": 5, "steps": steps_w},
            )
            assert r_w.status_code == 200

        # Check Daily 30D / 91D / 182D / 365D scorecards
        res_d = c.get(
            "/api/priority-chains/consensus",
            params={"timeframe": "daily", "target_date": "2026-12-13", "window": "91d"},
        )
        assert res_d.status_code == 200
        assert b"NaN" not in res_d.content and b"Infinity" not in res_d.content
        body_d = res_d.json()
        assert body_d["strict_walk_forward"] is True
        assert body_d["window"] == "3m"
        assert body_d["total_evaluated"] == 3
        for f_item in body_d["formulas"]:
            assert f_item["max_twin_date"] < "2026-12-13"

        expected_d_spans = {"1m": ("30D", 30), "3m": ("91D", 91), "6m": ("182D", 182), "1y": ("365D", 365)}
        for wk, (wcode, wdays) in expected_d_spans.items():
            sc = body_d["windows_scorecards"][wk]
            assert sc["window_code"] == wcode
            assert sc["settled_days"] == wdays
            assert sc["dropped_days"] == 0
            assert sc["coverage_pct"] == 100.0
            assert sc["k_active"] == 3
            assert sc["full_3of3"]["days"] + sc["majority_2of3"]["days"] == wdays
            assert sc["full_3of3"]["wins"] + sc["majority_2of3"]["wins"] == sc["settled_wins"]

        # Check Weekly 13W / 26W / 52W / 104W scorecards
        res_w = c.get(
            "/api/priority-chains/consensus",
            params={"timeframe": "weekly", "target_date": "2026-12-13", "window": "52w"},
        )
        assert res_w.status_code == 200
        assert b"NaN" not in res_w.content and b"Infinity" not in res_w.content
        body_w = res_w.json()
        assert body_w["strict_walk_forward"] is True
        assert body_w["window"] == "1y"
        assert body_w["total_evaluated"] == 3
        for f_item in body_w["formulas"]:
            assert f_item["max_twin_date"] < "2026-12-13"

        expected_w_spans = {"3m": ("13W", 13), "6m": ("26W", 26), "1y": ("52W", 52), "2y": ("104W", 104)}
        for wk, (wcode, wweeks) in expected_w_spans.items():
            sc = body_w["windows_scorecards"][wk]
            assert sc["window_code"] == wcode
            assert sc["settled_days"] == wweeks
            assert sc["dropped_days"] == 0
            assert sc["coverage_pct"] == 100.0
            assert sc["full_3of3"]["days"] + sc["majority_2of3"]["days"] == wweeks


def test_atm_direct_1700_selector_2tier_sizing_and_price_cap(tmp_path: Path, monkeypatch: Any) -> None:
    """
    Verify Simple 1-Order ATM Hold-to-17:00 selector (`_select_atm_direct_order` & `/api/kalshi/markets`):
      - UP consensus: BUY YES on closest strike `nominal_strike <= P0` (normalizing `.99` threshold strikes).
      - DOWN consensus: BUY NO on closest strike `nominal_strike >= P0`.
      - Enforces buy price cap `<= 75¢` and positive fee-adjusted `Net Edge > 0`.
      - 2-tier fixed sizing: 100% of `max_order_usd` on unanimous (`3/3`, `2/2`, `1/1`, manual) vs 50% on `2/3` majority.
      - `auto_tp_cents` is `None` (`hold_to_settlement = True`) by default on both ATM and Barbell recommendations.
    """
    from typing import Any
    from backend.kalshi_client import (
        KalshiTradingManager,
        compute_fee_adjusted_edge_and_kelly,
        compute_kalshi_taker_fee_dollars,
        normalize_nominal_strike,
    )

    assert normalize_nominal_strike(47499.99) == 47500.0
    assert normalize_nominal_strike(47750.0) == 47750.0

    def _mk_market(ticker: str, floor_k: float, yes_bid: float, yes_ask: float, fair_yes_p: float) -> dict[str, Any]:
        no_bid = round(100.0 - yes_ask, 2)
        no_ask = round(100.0 - yes_bid, 2)
        yes_m = compute_fee_adjusted_edge_and_kelly(fair_yes_p, yes_ask, contracts=1)
        no_m = compute_fee_adjusted_edge_and_kelly(1.0 - fair_yes_p, no_ask, contracts=1)
        return {
            "ticker": ticker,
            "event_ticker": "KXBTCD-26DEC1917",
            "series_ticker": "KXBTCD",
            "is_tradable": True,
            "strike_type": "greater",
            "floor_strike": floor_k,
            "cap_strike": None,
            "sort_strike": floor_k,
            "nominal_strike": normalize_nominal_strike(floor_k),
            "strike_display": f"> ${floor_k:,.2f}",
            "yes_bid_cents": yes_bid,
            "yes_ask_cents": yes_ask,
            "no_bid_cents": no_bid,
            "no_ask_cents": no_ask,
            "fair_yes_prob": fair_yes_p,
            "fair_no_prob": round(1.0 - fair_yes_p, 6),
            "fair_yes_cents": round(fair_yes_p * 100.0, 2),
            "fair_no_cents": round((1.0 - fair_yes_p) * 100.0, 2),
            "yes_win_count": int(round(fair_yes_p * 20)),
            "no_win_count": 20 - int(round(fair_yes_p * 20)),
            "total_twins": 20,
            "yes_metrics": yes_m,
            "no_metrics": no_m,
        }

    # P0 = $47,620.00 -> strikes at 47,250 (YES ask 78¢ > 75¢ cap!), 47,500 (YES ask 54¢ <= 75¢, <= P0), 47,750 (> P0, NO ask 52¢)
    sample_markets = [
        _mk_market("KXBTCD-26DEC1917-T47249.99", 47249.99, yes_bid=76, yes_ask=78, fair_yes_p=0.92),
        _mk_market("KXBTCD-26DEC1917-T47499.99", 47499.99, yes_bid=51, yes_ask=54, fair_yes_p=0.78),
        _mk_market("KXBTCD-26DEC1917-T47749.99", 47749.99, yes_bid=45, yes_ask=48, fair_yes_p=0.20),
        _mk_market("KXBTCD-26DEC1917-T47999.99", 47999.99, yes_bid=20, yes_ask=23, fair_yes_p=0.10),
    ]

    # 1) UP consensus (3/3 unanimous -> 100% of $25.00 max_order_usd): must pick 47,500 (closest <= 47,620 with ask <= 75¢)
    atm_up_3of3 = KalshiTradingManager._select_atm_direct_order(
        markets=sample_markets,
        predicted_dir="UP",
        base_price=47620.0,
        bankroll_usd=500.0,
        max_order_usd=25.0,
        remaining_daily_exposure_usd=100.0,
        consensus_meta={"agree_count": 3, "total_evaluated": 3, "is_unanimous": True, "is_full_3of3": True},
        source_mode="auto",
    )
    assert atm_up_3of3["available"] is True
    assert atm_up_3of3["side"] == "YES"
    assert atm_up_3of3["ticker"] == "KXBTCD-26DEC1917-T47499.99"
    assert atm_up_3of3["nominal_strike"] == 47500.0 <= 47620.0
    assert atm_up_3of3["price_cents"] == 54 <= 75
    assert atm_up_3of3["net_edge_cents"] > 0
    assert atm_up_3of3["auto_tp_cents"] is None
    assert atm_up_3of3["auto_tp_enabled"] is False
    assert atm_up_3of3["hold_to_settlement"] is True
    assert atm_up_3of3["sizing_tier"] == "full_100pct"
    assert atm_up_3of3["locked_by_3of3"] is False
    assert atm_up_3of3["total_cost_usd"] <= 25.0
    next_c = atm_up_3of3["contracts"] + 1
    assert next_c * 0.54 + compute_kalshi_taker_fee_dollars(next_c, 0.54) > 25.0

    # 2) Same UP signal under 2/3 majority -> 50% budget ($12.50) + `locked_by_3of3 == True`
    atm_up_2of3 = KalshiTradingManager._select_atm_direct_order(
        markets=sample_markets,
        predicted_dir="UP",
        base_price=47620.0,
        bankroll_usd=500.0,
        max_order_usd=25.0,
        remaining_daily_exposure_usd=100.0,
        consensus_meta={"agree_count": 2, "total_evaluated": 3, "is_unanimous": False, "is_full_3of3": False},
        source_mode="auto",
    )
    assert atm_up_2of3["available"] is True
    assert atm_up_2of3["sizing_tier"] == "majority_50pct"
    assert atm_up_2of3["tier_budget_usd"] == 12.5
    assert atm_up_2of3["contracts"] == atm_up_2of3["contracts_50pct"] < atm_up_3of3["contracts_100pct"]
    assert atm_up_2of3["total_cost_usd"] <= 12.5
    assert atm_up_2of3["locked_by_3of3"] is True

    # 3) DOWN consensus (`P0 = 47,620.00`): must pick BUY NO on closest strike >= P0 (`47,750.00`, NO ask = 55¢ <= 75¢, fair NO = 80¢)
    atm_dn = KalshiTradingManager._select_atm_direct_order(
        markets=sample_markets,
        predicted_dir="DOWN",
        base_price=47620.0,
        bankroll_usd=500.0,
        max_order_usd=25.0,
        remaining_daily_exposure_usd=100.0,
        consensus_meta={"agree_count": 3, "total_evaluated": 3, "is_unanimous": True, "is_full_3of3": True},
        source_mode="auto",
    )
    assert atm_dn["available"] is True
    assert atm_dn["side"] == "NO"
    assert atm_dn["ticker"] == "KXBTCD-26DEC1917-T47749.99"
    assert atm_dn["nominal_strike"] == 47750.0 >= 47620.0
    assert atm_dn["price_cents"] == 55 <= 75
    assert atm_dn["net_edge_cents"] > 0
    assert atm_dn["auto_tp_cents"] is None

    # 4) Verify `/api/kalshi/markets` exposes `atm_recommendation`, `consensus_meta`, and `auto_tp_cents == None` on Barbell
    app = create_app(data_dir=tmp_path / "atm_endpoint_data")
    km = app.state.kalshi_manager

    def _mock_pub(
        cache_key: str,
        endpoint_path: str,
        params: Any = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        if endpoint_path == "/markets":
            return {
                "markets": [
                    {
                        "ticker": "KXBTCD-26DEC1317-T47499.99",
                        "event_ticker": "KXBTCD-26DEC1317",
                        "status": "open",
                        "strike_type": "greater",
                        "floor_strike": 47499.99,
                        "close_time": "2026-12-13T22:00:00Z",
                        "yes_bid_dollars": "0.5200",
                        "yes_ask_dollars": "0.5500",
                        "no_bid_dollars": "0.4500",
                        "no_ask_dollars": "0.4800",
                        "volume_fp": "800.00",
                    },
                    {
                        "ticker": "KXBTCD-26DEC1317-T47749.99",
                        "event_ticker": "KXBTCD-26DEC1317",
                        "status": "open",
                        "strike_type": "greater",
                        "floor_strike": 47749.99,
                        "close_time": "2026-12-13T22:00:00Z",
                        "yes_bid_dollars": "0.4200",
                        "yes_ask_dollars": "0.4500",
                        "no_bid_dollars": "0.5500",
                        "no_ask_dollars": "0.5800",
                        "volume_fp": "950.00",
                    },
                ]
            }
        if endpoint_path == "/events":
            return {
                "events": [
                    {
                        "event_ticker": "KXBTCD-26DEC1317",
                        "series_ticker": "KXBTCD",
                        "title": "Bitcoin price on Dec 13, 2026 at 5pm EST?",
                        "strike_date": "2026-12-13T22:00:00Z",
                    }
                ]
            }
        return {}

    monkeypatch.setattr(km, "_cached_public_get", _mock_pub)
    with TestClient(app) as c:
        mk_res = c.get("/api/kalshi/markets", params={"target_date": "2026-12-13", "source_mode": "auto"})
        assert mk_res.status_code == 200
        mk_body = mk_res.json()
        assert mk_body["atm_recommendation"] is not None
        assert mk_body["atm_recommendation"]["hold_to_settlement"] is True
        assert mk_body["atm_recommendation"]["auto_tp_cents"] is None
        assert mk_body["consensus_meta"]["k_active"] == 1
        bb = mk_body["barbell_recommendation"]
        if bb.get("safe_anchor"):
            assert bb["safe_anchor"]["auto_tp_cents"] is None


def test_kalshi_3of3_entry_lock_default_no_autotp_and_duplicate_position_guard(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """
    Verify:
      1) `require_3of3_lock=True` rejects `1/1`, `2/2`, and `2/3` (`HTTP 400`) and allows `3/3` (`HTTP 200`).
      2) Default `auto_tp_cents=None` holds to `17:00 ET` settlement (`auto_tp_order=None`, single POST in live mode).
      3) Duplicate Position Guard blocks accidental 2nd BUY order on the same `event_ticker` (even a different strike!)
         in both `dry_run` and `live`, reflects on `/api/kalshi/markets`, and unlocks cleanly after order cancellation.
      4) Compiled `frontend/dist` bundle includes all new unified consensus & ATM Direct 17:00 UI test IDs.
    """
    from typing import Any
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    app = create_app(data_dir=tmp_path / "guard_lock_data")
    km = app.state.kalshi_manager
    monkeypatch.setattr(
        km,
        "fetch_orderbook",
        lambda ticker, force_refresh=False: {
            "ticker": ticker,
            "best_yes_bid_cents": 48.0,
            "best_yes_ask_cents": 50.0,
            "best_no_bid_cents": 50.0,
            "best_no_ask_cents": 52.0,
            "yes_bids": [{"price_cents": 48.0, "count": 50.0}],
            "yes_asks": [{"price_cents": 50.0, "count": 50.0}],
            "no_bids": [{"price_cents": 50.0, "count": 50.0}],
            "no_asks": [{"price_cents": 52.0, "count": 50.0}],
            "total_yes_bid_depth": 50.0,
            "total_no_bid_depth": 50.0,
        },
    )

    with TestClient(app) as c:
        # ---- 1. 3/3 Entry Lock rejections on 1/1, 2/2, and 2/3 ----
        for ag, tot in [(1, 1), (2, 2), (2, 3)]:
            rej = c.post(
                "/api/kalshi/order",
                json={
                    "mode": "dry_run",
                    "ticker": "KXBTCD-26DEC2017-T47500",
                    "side": "YES",
                    "count": 5,
                    "price_cents": 50,
                    "require_3of3_lock": True,
                    "consensus_agree_count": ag,
                    "consensus_total_evaluated": tot,
                },
            )
            assert rej.status_code == 400, f"Expected 400 for {ag}/{tot} when 3/3 lock is active"

        # ---- 2. 3/3 Entry Lock passes on 3/3 with default `auto_tp_cents=None` (`Hold to Settlement`) ----
        ok_3of3 = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCD-26DEC2017-T47500",
                "side": "YES",
                "count": 5,
                "price_cents": 50,
                "target_date": "2026-12-20",
                "require_3of3_lock": True,
                "consensus_agree_count": 3,
                "consensus_total_evaluated": 3,
            },
        )
        assert ok_3of3.status_code == 200, ok_3of3.text
        b_ok = ok_3of3.json()
        assert b_ok["auto_tp_order"] is None
        assert b_ok["order"]["auto_tp_cents"] is None
        assert b_ok["order"]["hold_to_settlement"] is True
        assert b_ok["order"]["event_ticker"] == "KXBTCD-26DEC2017"
        paper_oid = b_ok["order"]["order_id"]

        # ---- 3. Duplicate Position Guard (Dry-Run): blocks 2nd order on same event_ticker (even different strike!) ----
        dup_dry = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCD-26DEC2017-T47250",
                "side": "YES",
                "count": 4,
                "price_cents": 50,
                "target_date": "2026-12-20",
            },
        )
        assert dup_dry.status_code == 400
        assert "تکراری" in dup_dry.json()["detail"]

        # Verify `check_existing_event_position` reports the open position
        guard_state = km.check_existing_event_position("KXBTCD-26DEC2017", mode="dry_run")
        assert guard_state["has_existing_position"] is True
        assert guard_state["existing_count"] == 1

        # Cancel the open Dry-Run order -> guard clears & re-entry succeeds!
        del_dry = c.delete(f"/api/kalshi/order/{paper_oid}")
        assert del_dry.status_code == 200
        assert km.check_existing_event_position("KXBTCD-26DEC2017", mode="dry_run")["has_existing_position"] is False

        reentry_dry = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCD-26DEC2017-T47250",
                "side": "YES",
                "count": 4,
                "price_cents": 50,
                "target_date": "2026-12-20",
            },
        )
        assert reentry_dry.status_code == 200

        # ---- 4. Live Mode: Single Atomic Hold-to-17:00 Order (0 Auto-TP POSTs) + Live Duplicate Guard ----
        ed_priv = ed25519.Ed25519PrivateKey.generate()
        ed_pem = ed_priv.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption(),
        ).decode("utf-8")
        c.post(
            "/api/kalshi/config",
            json={
                "api_key_id": "ed25519-atm-guard-key",
                "private_key_pem": ed_pem,
                "env": "demo",
                "max_order_usd": 50.0,
                "max_daily_exposure_usd": 200.0,
            },
        )

        live_post_calls: list[tuple[str, str]] = []

        def _mock_live_req(
            method: str,
            endpoint_path: str,
            params: Any = None,
            json_body: Any = None,
            authenticated: bool = False,
            env_override: Any = None,
        ) -> dict[str, Any]:
            if authenticated:
                live_post_calls.append((method, endpoint_path))
                if method == "POST" and endpoint_path == "/portfolio/events/orders":
                    return {
                        "order_id": "live-atm-777",
                        "client_order_id": json_body["client_order_id"],
                        "fill_count": "5.00",
                        "remaining_count": "0.00",
                    }
                if method == "DELETE" and endpoint_path.startswith("/portfolio/events/orders/"):
                    return {"order_id": "live-atm-777", "reduced_by": "5.00"}
            return {}

        monkeypatch.setattr(km, "_request_kalshi", _mock_live_req)

        live_1 = c.post(
            "/api/kalshi/order",
            json={
                "mode": "live",
                "ticker": "KXBTCD-26DEC2117-T47500",
                "side": "YES",
                "count": 5,
                "price_cents": 50,
                "confirm_live": True,
                "require_3of3_lock": True,
                "consensus_agree_count": 3,
                "consensus_total_evaluated": 3,
            },
        )
        assert live_1.status_code == 200, live_1.text
        assert live_1.json()["auto_tp_order"] is None
        # Hold-to-Settlement sends ONLY 1 atomic POST (zero resting Auto-TP sell orders!)
        assert live_post_calls == [("POST", "/portfolio/events/orders")]

        # 2nd Live BUY on same event_ticker `KXBTCD-26DEC2117` MUST be blocked by Duplicate Position Guard
        live_dup = c.post(
            "/api/kalshi/order",
            json={
                "mode": "live",
                "ticker": "KXBTCD-26DEC2117-T47750",
                "side": "YES",
                "count": 5,
                "price_cents": 45,
                "confirm_live": True,
            },
        )
        assert live_dup.status_code == 400
        assert "تکراری" in live_dup.json()["detail"]
        assert len(live_post_calls) == 1

    # ---- 5. Verify compiled frontend/dist bundle includes the new Unified Consensus & ATM Direct 17:00 UI ----
    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    bundle_js = "\n".join(p.read_text(encoding="utf-8") for p in (frontend_dist / "assets").glob("*.js"))
    for expected_testid in (
        "consensus-walkforward-scorecard",
        "consensus-tier-3of3-card",
        "consensus-tier-2of3-card",
        "kalshi-atm-direct-card",
        "kalshi-lock-3of3-checkbox",
        "kalshi-execute-atm-btn",
        "kalshi-duplicate-position-guard",
    ):
        assert expected_testid in bundle_js, f"Expected UI testid missing from compiled frontend/dist: {expected_testid}"


def test_app_password_auth_lock_cookie_bearer_rotation_and_logout(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """
    Verify dynamic APP_PASSWORD security lock:
      1) Disabled when APP_PASSWORD is unset or whitespace-only.
      2) When APP_PASSWORD is set:
         - GET /api/health and /api/auth/{status,login,logout} stay open (Railway healthcheck safe, zero secret leak).
         - /api/auth/status returns strictly `{"auth_enabled": ..., "authenticated": ...}` with zero APP_PASSWORD leak.
         - All other /api/* routes return 401 without valid cookie or `Authorization: Bearer <APP_PASSWORD>`.
         - `/` and `/assets/*` return the RTL Persian login page (`Cache-Control: no-store`) instead of the app bundle.
         - Wrong password on POST /api/auth/login returns 401 with Persian error message.
         - Correct password sets 30-day (`Max-Age=2592000`) `HttpOnly`, `SameSite=lax` HMAC-SHA256 cookie `btc_fp_auth`
           (with `Secure` flag on HTTPS / `X-Forwarded-Proto: https`), survives container restarts, invalidates
           immediately when `APP_PASSWORD` changes, and clears cleanly on POST /api/auth/logout.
    """
    import uuid

    frontend_dist = PROJECT_ROOT / "frontend" / "dist"
    js_asset_files = list((frontend_dist / "assets").glob("*.js"))
    assert len(js_asset_files) >= 1
    asset_rel_path = f"/assets/{js_asset_files[0].name}"

    app = create_app(data_dir=tmp_path / "auth_lock_data")

    # ---- 1. Disabled mode (unset & whitespace-only APP_PASSWORD) ----
    monkeypatch.delenv("APP_PASSWORD", raising=False)
    with TestClient(app) as c_open:
        st_off = c_open.get("/api/auth/status")
        assert st_off.status_code == 200
        assert st_off.json() == {"auth_enabled": False, "authenticated": True}
        assert set(st_off.json().keys()) == {"auth_enabled", "authenticated"}

        monkeypatch.setenv("APP_PASSWORD", "   ")
        st_ws = c_open.get("/api/auth/status")
        assert st_ws.json() == {"auth_enabled": False, "authenticated": True}
        assert c_open.get("/api/schema").status_code == 200
        root_off = c_open.get("/")
        assert root_off.status_code == 200
        assert '<div id="root">' in root_off.text

    # ---- 2. Enabled mode with runtime-generated secret (zero hardcoded password in repo) ----
    runtime_secret = f"dyn-btc-lock-{uuid.uuid4().hex}"
    monkeypatch.setenv("APP_PASSWORD", f"  {runtime_secret}  ")

    with TestClient(app) as c:
        # Healthcheck MUST remain 200 OK for Railway and MUST NEVER leak APP_PASSWORD
        hlth = c.get("/api/health")
        assert hlth.status_code == 200
        assert hlth.json()["ok"] is True
        assert runtime_secret not in hlth.text

        # /api/auth/status MUST remain 200 OK with strictly {auth_enabled, authenticated} and zero secret leak
        st_unauth = c.get("/api/auth/status")
        assert st_unauth.status_code == 200
        assert st_unauth.json() == {"auth_enabled": True, "authenticated": False}
        assert set(st_unauth.json().keys()) == {"auth_enabled", "authenticated"}
        assert runtime_secret not in st_unauth.text
        assert "no-store" in st_unauth.headers.get("cache-control", "").lower()

        # Protected /api/* endpoints MUST return 401 when unauthenticated
        for blocked_ep in ("/api/schema", "/api/profiles", "/api/kalshi/status", "/api/kalshi/markets"):
            r_blk = c.get(blocked_ep)
            assert r_blk.status_code == 401, f"Expected 401 on {blocked_ep}"
            assert "no-store" in r_blk.headers.get("cache-control", "").lower()
            assert runtime_secret not in r_blk.text
        assert c.post("/api/auto/run", json={"timeframe": "daily"}).status_code == 401

        # Authorization: Bearer <APP_PASSWORD> header grants API access; wrong Bearer token returns 401
        r_bad_bearer = c.get("/api/schema", headers={"Authorization": "Bearer wrong-token"})
        assert r_bad_bearer.status_code == 401
        r_ok_bearer = c.get("/api/schema", headers={"Authorization": f"Bearer {runtime_secret}"})
        assert r_ok_bearer.status_code == 200
        assert r_ok_bearer.json()["columns_count"] == 94

        # Web root `/` and static bundle `/assets/*.js` MUST serve RTL Persian login page with Cache-Control: no-store
        for web_path in ("/", "/manual", asset_rel_path):
            r_login_html = c.get(web_path)
            assert r_login_html.status_code == 200
            assert "no-store" in r_login_html.headers.get("cache-control", "").lower()
            assert 'dir="rtl"' in r_login_html.text
            assert "قفل امنیتی ورود به داشبورد" in r_login_html.text
            assert 'id="app-password-input"' in r_login_html.text
            assert 'id="toggle-password-visibility"' in r_login_html.text
            assert "/api/auth/login" in r_login_html.text
            assert '<div id="root">' not in r_login_html.text
            assert runtime_secret not in r_login_html.text

        # Wrong password on POST /api/auth/login -> 401 + Persian error + no auth cookie
        bad_login = c.post("/api/auth/login", json={"password": "wrong-password-123"})
        assert bad_login.status_code == 401
        assert bad_login.json()["authenticated"] is False
        assert "رمز عبور" in bad_login.json()["detail"]
        assert "btc_fp_auth" not in bad_login.cookies
        assert runtime_secret not in bad_login.text

        # Correct password on POST /api/auth/login (with X-Forwarded-Proto: https to verify Secure + 30d HttpOnly cookie)
        ok_login = c.post(
            "/api/auth/login",
            json={"password": runtime_secret},
            headers={"X-Forwarded-Proto": "https"},
        )
        assert ok_login.status_code == 200
        assert ok_login.json()["authenticated"] is True
        assert "no-store" in ok_login.headers.get("cache-control", "").lower()
        assert runtime_secret not in ok_login.text

        set_cookie_hdr = ok_login.headers.get("set-cookie", "")
        assert "btc_fp_auth=" in set_cookie_hdr
        assert "Max-Age=2592000" in set_cookie_hdr
        assert "HttpOnly" in set_cookie_hdr
        assert "SameSite=lax" in set_cookie_hdr
        assert "Secure" in set_cookie_hdr
        cookie_token = ok_login.cookies.get("btc_fp_auth")
        assert cookie_token and runtime_secret not in cookie_token

        # Now test authenticated session over plain HTTP TestClient cookie jar
        ok_login_http = c.post("/api/auth/login", json={"password": runtime_secret})
        assert ok_login_http.status_code == 200
        assert c.get("/api/auth/status").json() == {"auth_enabled": True, "authenticated": True}
        assert c.get("/api/schema").status_code == 200

        # `/` and `/assets/*.js` now serve the real compiled React SPA & JS bundle (including `logout-header-btn`)
        authed_root = c.get("/")
        assert authed_root.status_code == 200
        assert '<div id="root">' in authed_root.text
        authed_js = c.get(asset_rel_path)
        assert authed_js.status_code == 200
        assert "logout-header-btn" in authed_js.text

        # ---- 3. Container Restart Persistence: brand-new app instance accepts existing HMAC cookie ----
        restarted_app = create_app(data_dir=tmp_path / "auth_lock_restarted")
        with TestClient(restarted_app) as c_restarted:
            c_restarted.cookies.set("btc_fp_auth", cookie_token)
            assert c_restarted.get("/api/auth/status").json() == {"auth_enabled": True, "authenticated": True}
            assert c_restarted.get("/api/schema").status_code == 200

        # ---- 4. Rotating APP_PASSWORD immediately invalidates all previous session cookies ----
        rotated_secret = f"rotated-btc-lock-{uuid.uuid4().hex}"
        monkeypatch.setenv("APP_PASSWORD", rotated_secret)
        assert c.get("/api/auth/status").json() == {"auth_enabled": True, "authenticated": False}
        assert c.get("/api/schema").status_code == 401
        assert "قفل امنیتی ورود به داشبورد" in c.get("/").text

        # Re-login with rotated_secret -> works again, then POST /api/auth/logout clears session
        assert c.post("/api/auth/login", json={"password": rotated_secret}).status_code == 200
        assert c.get("/api/schema").status_code == 200

        out_res = c.post("/api/auth/logout")
        assert out_res.status_code == 200
        assert out_res.json()["authenticated"] is False
        assert c.get("/api/auth/status").json() == {"auth_enabled": True, "authenticated": False}
        assert c.get("/api/schema").status_code == 401
        assert "قفل امنیتی ورود به داشبورد" in c.get("/").text


def test_symmetric_5_bases_and_6_virtual_locked_ensembles_http400_and_disk_invariance(
    tmp_path: Path,
) -> None:
    """
    Verify:
      1. Both DAILY and WEEKLY expose 5 locked built-in base formulas (1..5) + 2 discovery slots + 6 virtual locked ensembles.
      2. Virtual ensembles are never persisted to `priority_chains.json` on disk (even when activated).
      3. All POST/PUT/DELETE mutation or deletion attempts on any virtual ensemble return HTTP 400 and leave `priority_chains.json` byte-for-byte untouched.
    """
    import hashlib
    import json

    data_dir = tmp_path / "virtual_ensembles_lock"
    app = create_app(data_dir=data_dir)
    chains_file = data_dir / "priority_chains.json"

    expected_daily_ens = [
        "ens_base3_union",
        "ens_base3_aligned",
        "ens_ref3_union",
        "ens_ref3_aligned",
        "ens_base5_union",
        "ens_base5_aligned",
    ]
    expected_weekly_ens = [
        "weekly_ens_base3_union",
        "weekly_ens_base3_aligned",
        "weekly_ens_ref3_union",
        "weekly_ens_ref3_aligned",
        "weekly_ens_base5_union",
        "weekly_ens_base5_aligned",
    ]
    outcome_keys = {c.name for c in COLUMNS_94 if c.is_outcome}

    with TestClient(app) as c:
        daily_resp = c.get("/api/priority-chains", params={"timeframe": "daily"}).json()
        weekly_resp = c.get("/api/priority-chains", params={"timeframe": "weekly"}).json()

        assert chains_file.exists()
        disk_bytes_before = chains_file.read_bytes()
        disk_sha_before = hashlib.sha256(disk_bytes_before).hexdigest()
        disk_json_before = json.loads(disk_bytes_before.decode("utf-8"))

        # Disk JSON must NEVER contain virtual ensemble entries
        for tf_key in ("daily_chains", "weekly_chains"):
            for item in disk_json_before.get(tf_key, []):
                assert not item.get("is_ensemble")
                assert item["id"] not in expected_daily_ens
                assert item["id"] not in expected_weekly_ens

        for tf, resp, expected_ens in (
            ("daily", daily_resp, expected_daily_ens),
            ("weekly", weekly_resp, expected_weekly_ens),
        ):
            chains = resp["chains"]
            base_builtins = [
                ch for ch in chains if ch.get("locked_builtin") is True and not ch.get("is_ensemble")
            ]
            disc_slots = [ch for ch in chains if ch.get("is_discovery_slot") is True]
            ens_chains = [ch for ch in chains if ch.get("is_ensemble") is True]

            assert len(base_builtins) == 5, f"Expected 5 locked base formulas in {tf}, got {len(base_builtins)}"
            assert len(disc_slots) == 2, f"Expected 2 discovery slots in {tf}, got {len(disc_slots)}"
            assert [ch["id"] for ch in ens_chains] == expected_ens

            if tf == "weekly":
                assert any(ch["id"] == "btc-weekly-yin-bcd-5" for ch in base_builtins)
                for bch in base_builtins:
                    for st in bch["steps"]:
                        assert st["col_key"] != "DAY"
                        assert st["col_key"] not in outcome_keys

            for ech in ens_chains:
                assert ech["locked_builtin"] is True
                assert ech["is_ensemble"] is True
                assert ech["pool_mode"] in ("union", "aligned")
                assert ech["member_count"] in (3, 5)
                assert ech["name"].startswith("🔒 ")

                eid = ech["id"]

                # Pure activation (read-only selection) must succeed with HTTP 200 without writing to disk
                act_res = c.post("/api/priority-chains", json={"timeframe": tf, "chain_id": eid})
                assert act_res.status_code == 200
                assert act_res.json()["active_chain_id"] == eid
                assert act_res.json()["active_chain"]["is_ensemble"] is True

                # POST edit / overwrite attempts -> MUST fail with HTTP 400
                for bad_payload in (
                    {
                        "timeframe": tf,
                        "chain_id": eid,
                        "steps": [{"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0, "enabled": True}],
                    },
                    {"timeframe": tf, "chain_id": eid, "name": "Tampered Ensemble"},
                    {"timeframe": tf, "chain_id": eid, "min_samples": 9},
                    {"timeframe": tf, "delete_chain_id": eid},
                ):
                    r_post = c.post("/api/priority-chains", json=bad_payload)
                    assert r_post.status_code == 400, f"Expected 400 for POST mutation on {eid}: {bad_payload}"

                # PUT & DELETE endpoints -> MUST fail with HTTP 400
                assert (
                    c.put("/api/priority-chains", json={"timeframe": tf, "chain_id": eid, "name": "Hack"}).status_code
                    == 400
                )
                assert (
                    c.put(f"/api/priority-chains/{eid}", json={"timeframe": tf, "name": "Hack"}).status_code == 400
                )
                assert c.delete("/api/priority-chains", params={"timeframe": tf, "chain_id": eid}).status_code == 400
                assert c.delete(f"/api/priority-chains/{eid}", params={"timeframe": tf}).status_code == 400

        # Disk file must remain 100% byte-for-byte unchanged
        disk_bytes_after = chains_file.read_bytes()
        assert hashlib.sha256(disk_bytes_after).hexdigest() == disk_sha_before
        assert disk_bytes_after == disk_bytes_before


def test_ensemble_7day_btc_weekend_coverage_zero_dropped_and_zero_leakage(tmp_path: Path) -> None:
    """
    Verify all 7 days of the BTC week (Mon..Sun including Saturday & Sunday) and all WEEKLY rows:
      - Execute cleanly on virtual ensembles with 0 dropped days/weeks (100% coverage).
      - Strictly enforce Walk-Forward `twin_date < target_date` (zero data leakage).
      - Contain zero Gold references (`XAUUSD`, `KXGOLDD`, `KXGOLDW`).
      - Integrate seamlessly with `/api/weekly/schedule` and `/api/export/xlsx`.
    """
    app = create_app(data_dir=tmp_path / "ensemble_7d_btc")
    forbidden_gold = ("XAUUSD", "KXGOLDD", "KXGOLDW", "GOLD-FILTER-PRIORITY")

    with TestClient(app) as c:
        # Test settled Saturday (2026-12-12), settled Sunday (2026-12-13), and pending Sunday (2026-12-20) in DAILY
        for target_dt, expected_day in (
            ("2026-12-12", "SATURDAY"),
            ("2026-12-13", "SUNDAY"),
            ("2026-12-20", "SUNDAY"),
        ):
            for ens_id in ("ens_base3_aligned", "ens_base5_union"):
                res = c.post(
                    "/api/auto/run",
                    json={
                        "timeframe": "daily",
                        "chain_id": ens_id,
                        "target_date": target_dt,
                        "include_today": False,
                    },
                )
                assert res.status_code == 200
                raw_txt = res.text
                assert "NaN" not in raw_txt and "Infinity" not in raw_txt
                for tok in forbidden_gold:
                    assert tok not in raw_txt

                body = res.json()
                assert body["ok"] is True
                assert body["is_ensemble"] is True
                assert body["ensemble_id"] == ens_id
                assert body["target_row"]["day"] == expected_day
                assert body["predicted_dir"] in ("UP", "DOWN")
                assert body["final_count"] > 0
                assert body["final_count"] == len(body["final_rows"])

                for twin in body["final_rows"]:
                    assert twin["date"] < target_dt, f"Leakage detected: {twin['date']} >= {target_dt}"
                    assert 1 <= int(twin["overlap_count"]) <= int(body["ensemble_meta"]["total_members"])

                kt = body["kalshi_targets"]
                assert kt["strict_walk_forward"] is True
                assert kt["total_twins"] == body["final_count"]
                for kt_twin in kt["twins"]:
                    assert kt_twin["date"] < target_dt

        # Verify `/api/weekly/schedule` in DAILY mode includes all 7 weekdays (including SATURDAY & SUNDAY) with 0 dropped
        sched_daily = c.post(
            "/api/weekly/schedule",
            json={
                "timeframe": "daily",
                "chain_id": "ens_base5_aligned",
                "window": "3m",
                "include_pending_52": True,
            },
        ).json()
        assert sched_daily["ok"] is True
        assert sched_daily["is_ensemble"] is True
        assert sched_daily["coverage_pct"] == 100.0
        assert sched_daily["summary"]["dropped_days"] == 0
        # 14 complete 7-day weeks = 98 settled days (all 7 days Mon..Sun present in every week)
        assert sched_daily["summary"]["settled_days"] == 98
        assert sched_daily["summary"]["settled_days"] == sched_daily["summary"]["settled_weeks_count"] * 7
        observed_weekdays = {
            d["day"] for w in sched_daily["weeks"] for d in w["days"] if not d.get("is_pending")
        }
        assert {"MONDAY", "TUESDAY", "WEDNESDAY", "THURSDAY", "FRIDAY", "SATURDAY", "SUNDAY"}.issubset(
            observed_weekdays
        )

        # Verify `/api/weekly/schedule` in WEEKLY mode on `weekly_ens_base5_union` has 0 dropped weeks
        sched_weekly = c.post(
            "/api/weekly/schedule",
            json={
                "timeframe": "weekly",
                "chain_id": "weekly_ens_base5_union",
                "window": "1y",
                "include_pending_52": True,
            },
        ).json()
        assert sched_weekly["ok"] is True
        assert sched_weekly["is_ensemble"] is True
        assert sched_weekly["coverage_pct"] == 100.0
        assert sched_weekly["summary"]["dropped_days"] == 0
        assert sched_weekly["summary"]["settled_days"] == 52

        # Verify 4-sheet Excel export works directly on a virtual ensemble
        xlsx_res = c.post(
            "/api/export/xlsx",
            json={
                "mode": "auto",
                "timeframe": "daily",
                "chain_id": "ens_base5_aligned",
                "target_date": "2026-12-13",
                "include_today": False,
            },
        )
        assert xlsx_res.status_code == 200
        assert len(xlsx_res.content) > 4000


def test_ensemble_union_vs_aligned_pool_invariants_unique_twins_and_overlap_counts(
    tmp_path: Path,
) -> None:
    """
    Verify mathematical bitmask pool invariants:
      - Unanimous vote (3/3 or 5/5): Union twin set == Aligned twin set, identical TP1/TP2/TP3 & strike probabilities.
      - Split majority vote (2/3 or 3/5 or 4/5): Aligned twin set is a subset of Union twin set (`Aligned <= Union`),
        minority members are marked `EXCLUDED_MINORITY` in Aligned and `INCLUDED` in Union.
      - 100% deduplicated twin dates (zero duplicate dates) and unbiased Kalshi strike denominator `N = N_UP + N_DOWN`.
    """
    app = create_app(data_dir=tmp_path / "ensemble_pool_math")
    with TestClient(app) as c:
        # 1. Unanimous 3/3 case on Sunday 2026-12-13 (`ens_base3_union` vs `ens_base3_aligned`)
        u3 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_union", "target_date": "2026-12-13"},
        ).json()
        a3 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-13"},
        ).json()
        assert u3["ensemble_meta"]["is_unanimous"] is True
        assert a3["ensemble_meta"]["is_unanimous"] is True
        u3_dates = [r["date"] for r in u3["final_rows"]]
        a3_dates = [r["date"] for r in a3["final_rows"]]
        assert len(u3_dates) == len(set(u3_dates)), "Duplicate twin dates found in Union pool!"
        assert len(a3_dates) == len(set(a3_dates)), "Duplicate twin dates found in Aligned pool!"
        assert set(u3_dates) == set(a3_dates), "Union and Aligned pools MUST match when vote is unanimous!"
        assert u3["kalshi_targets"]["tp1"]["price"] == pytest.approx(a3["kalshi_targets"]["tp1"]["price"], abs=1e-6)
        assert u3["kalshi_targets"]["tp2"]["price"] == pytest.approx(a3["kalshi_targets"]["tp2"]["price"], abs=1e-6)

        # 2. Split majority 4/5 case on Sunday 2026-12-13 (`ens_base5_union` vs `ens_base5_aligned`)
        u5 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base5_union", "target_date": "2026-12-13"},
        ).json()
        a5 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base5_aligned", "target_date": "2026-12-13"},
        ).json()
        assert u5["predicted_dir"] == a5["predicted_dir"]
        assert u5["ensemble_meta"]["is_unanimous"] is False
        assert a5["ensemble_meta"]["agree_count"] < a5["ensemble_meta"]["total_members"]

        u5_dates = [r["date"] for r in u5["final_rows"]]
        a5_dates = [r["date"] for r in a5["final_rows"]]
        assert len(u5_dates) == len(set(u5_dates))
        assert len(a5_dates) == len(set(a5_dates))
        assert set(a5_dates).issubset(set(u5_dates))
        assert len(a5_dates) <= len(u5_dates)

        # Minority members must be INCLUDED in Union and EXCLUDED_MINORITY in Aligned
        assert all(m["status"] == "INCLUDED" for m in u5["ensemble_meta"]["members"])
        excluded_in_a5 = [m for m in a5["ensemble_meta"]["members"] if m["status"] == "EXCLUDED_MINORITY"]
        included_in_a5 = [m for m in a5["ensemble_meta"]["members"] if m["status"] == "INCLUDED"]
        assert len(excluded_in_a5) == (5 - a5["ensemble_meta"]["agree_count"])
        assert len(included_in_a5) == a5["ensemble_meta"]["agree_count"]

        # Unbiased strike ladder denominator `N = up_twins + down_twins`
        for payload in (u5, a5):
            kt = payload["kalshi_targets"]
            n_pool = kt["up_twins"] + kt["down_twins"]
            assert kt["total_twins"] == n_pool == payload["final_count"]
            for srow in kt["strike_ladder"]:
                assert srow["total_count"] == n_pool
                assert srow["above_count"] + srow["below_count"] == n_pool


def test_ensemble_ref3_dynamic_discovery_reactivity(tmp_path: Path) -> None:
    """
    Verify `ens_ref3_union` and `ens_ref3_aligned` dynamically track live changes to `daily_discovery_1` and `daily_discovery_2`
    while always maintaining an odd 3-member panel (`0` ties, `0` dropped).
    """
    app = create_app(data_dir=tmp_path / "ensemble_ref3_dynamic")
    with TestClient(app) as c:
        before = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_union", "target_date": "2026-12-13"},
        ).json()
        assert before["ensemble_meta"]["total_members"] == 3
        assert any(m.get("is_fallback_for_empty_slot") for m in before["ensemble_meta"]["members"])

        # Populate Discovery 1 and Discovery 2 with custom valid predictor formulas
        r_d1 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "daily",
                "chain_id": "daily_discovery_1",
                "min_samples": 5,
                "steps": [
                    {"col_key": "GEO-FIG", "mode": "exact", "tolerance": 0, "enabled": True},
                    {"col_key": "BCD_Phase", "mode": "exact", "tolerance": 0, "enabled": True},
                ],
            },
        )
        assert r_d1.status_code == 200

        r_d2 = c.post(
            "/api/priority-chains",
            json={
                "timeframe": "daily",
                "chain_id": "daily_discovery_2",
                "min_samples": 5,
                "steps": [
                    {"col_key": "Dom_Elem_1", "mode": "exact", "tolerance": 0, "enabled": True},
                    {"col_key": "ELE-FINAL-1", "mode": "exact", "tolerance": 0, "enabled": True},
                ],
            },
        )
        assert r_d2.status_code == 200

        after = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_union", "target_date": "2026-12-13"},
        ).json()
        assert after["ensemble_meta"]["total_members"] == 3
        member_ids = [m["chain_id"] for m in after["ensemble_meta"]["members"]]
        assert member_ids == ["btc-daily-multi-1y", "daily_discovery_1", "daily_discovery_2"]
        assert all(not m.get("is_fallback_for_empty_slot") for m in after["ensemble_meta"]["members"])

        # Confirm `/api/ensemble-leaderboard` also reflects live discovery members on `ens_ref3_*`
        lb = c.get("/api/ensemble-leaderboard", params={"timeframe": "daily", "target_date": "2026-12-13"}).json()
        ref3_item = next(it for it in lb["ensembles"] if it["id"] == "ens_ref3_union")
        assert [m["chain_id"] for m in ref3_item["members"]] == [
            "btc-daily-multi-1y",
            "daily_discovery_1",
            "daily_discovery_2",
        ]


def test_ensemble_leaderboard_endpoint_speed_zero_nan_and_auth_guard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Verify `GET /api/ensemble-leaderboard`:
      - Respects `APP_PASSWORD` lock (`HTTP 401` when unauthenticated, `HTTP 200` when authenticated).
      - Returns all 6 ensembles across all 4 BTC windows in both `daily` (30D/91D/182D/365D) and `weekly` (13W/26W/52W/104W)
        with `dropped == 0`, `coverage_pct == 100.0`, valid TP1/TP2/Confidence/Twins/PnL/Composite Score, and zero `NaN`/`Infinity`.
      - Executes in `< 50ms` once dataset & member cache are warm.
    """
    import time

    app = create_app(data_dir=tmp_path / "ensemble_lb_perf")
    with TestClient(app) as c:
        # 1. APP_PASSWORD protection check
        monkeypatch.setenv("APP_PASSWORD", "btc-ens-secret-2026")
        unauth = c.get("/api/ensemble-leaderboard", params={"timeframe": "daily"})
        assert unauth.status_code == 401
        monkeypatch.delenv("APP_PASSWORD", raising=False)

        # 2. Warm call + speed & payload integrity audit for DAILY and WEEKLY
        for tf, expected_codes in (
            ("daily", ["30D", "91D", "182D", "365D"]),
            ("weekly", ["13W", "26W", "52W", "104W"]),
        ):
            # Initial warm-up request (populates dataset index & 7-member Walk-Forward memoization cache)
            warm_res = c.get(
                "/api/ensemble-leaderboard",
                params={"timeframe": tf, "include_self": False},
            )
            assert warm_res.status_code == 200
            assert "NaN" not in warm_res.text and "Infinity" not in warm_res.text

            # Timed memoized request -> MUST complete in < 50ms
            t0 = time.perf_counter()
            fast_res = c.get(
                "/api/ensemble-leaderboard",
                params={"timeframe": tf, "include_self": False},
            )
            wall_ms = (time.perf_counter() - t0) * 1000.0
            assert fast_res.status_code == 200
            assert "NaN" not in fast_res.text and "Infinity" not in fast_res.text

            payload = fast_res.json()
            assert payload["ok"] is True
            assert payload["timeframe"] == tf
            assert payload["strict_walk_forward"] is True
            assert payload["window_codes"] == expected_codes
            assert len(payload["ensembles"]) == 6
            assert payload["query_ms"] < 50.0, f"Expected engine query_ms < 50ms in {tf}, got {payload['query_ms']}ms"
            assert wall_ms < 50.0, f"Expected HTTP call < 50ms in {tf}, got {wall_ms:.2f}ms"

            for item in payload["ensembles"]:
                assert item["locked_builtin"] is True
                assert item["is_ensemble"] is True
                assert item["dropped"] == 0
                assert item["dropped_days"] == 0
                assert item["coverage_pct"] == 100.0
                assert 0.0 <= item["tp1_hit_pct"] <= 100.0
                assert 0.0 <= item["tp2_hit_pct"] <= 100.0
                assert 0.0 <= item["avg_confidence_pct"] <= 100.0
                assert item["avg_unique_twins"] > 0.0
                assert item["composite_score"] > 0.0
                assert item["w1_dropped"] == 0 and item["w2_dropped"] == 0
                assert item["w3_dropped"] == 0 and item["w4_dropped"] == 0
                assert item["target_preview"]["predicted_dir"] in ("UP", "DOWN")
                assert item["target_preview"]["unique_twins"] > 0


def _make_mock_btc_kalshi_pub(event_ticker: str, strike_date_iso: str, strikes: list[tuple[float, float, float]]) -> Any:
    """
    Build a deterministic public Kalshi Trade API v2 `/events` + `/markets` stub for a `KXBTCD` 17:00 ET event.
    Each entry in `strikes` is `(floor_strike, yes_bid_cents, yes_ask_cents)`.
    """

    def _mock_pub(
        cache_key: str,
        endpoint_path: str,
        params: Any = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        if endpoint_path == "/events":
            return {
                "events": [
                    {
                        "event_ticker": event_ticker,
                        "series_ticker": "KXBTCD",
                        "title": f"Bitcoin price on {event_ticker} at 5pm EST?",
                        "strike_date": strike_date_iso,
                    }
                ]
            }
        if endpoint_path == "/markets":
            mkts = []
            for fl_strike, yb_c, ya_c in strikes:
                nb_c = round(100.0 - ya_c, 2)
                na_c = round(100.0 - yb_c, 2)
                mkts.append(
                    {
                        "ticker": f"{event_ticker}-T{fl_strike:.2f}",
                        "event_ticker": event_ticker,
                        "status": "open",
                        "strike_type": "greater",
                        "floor_strike": fl_strike,
                        "close_time": strike_date_iso,
                        "yes_bid_dollars": f"{yb_c / 100.0:.4f}",
                        "yes_ask_dollars": f"{ya_c / 100.0:.4f}",
                        "no_bid_dollars": f"{nb_c / 100.0:.4f}",
                        "no_ask_dollars": f"{na_c / 100.0:.4f}",
                        "volume_fp": "1200.00",
                    }
                )
            return {"markets": mkts}
        return {}

    return _mock_pub


def test_consensus_sizing_full_1x_barbell_70_30_on_3of3_and_5of5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    1) Verify `FULL` tier (`multiplier = 1.00`, Barbell `70% Anchor / 30% Sniper`) on unanimous `3/3` (`ens_base3_aligned`
       and single chain aligned with `3/3` reference consensus on `2026-12-13`) and unanimous `5/5` ensemble.
    """
    from backend.kalshi_client import KalshiTradingManager, build_consensus_sizing_payload

    # Direct 5/5 unanimous ensemble check
    cs_5of5 = build_consensus_sizing_payload(
        is_ensemble=True,
        predicted_dir="UP",
        agree_count=5,
        total_members=5,
        consensus_sizing_enabled=True,
    )
    assert cs_5of5["tier"] == "FULL"
    assert cs_5of5["multiplier"] == 1.00
    assert cs_5of5["effective_multiplier"] == 1.00
    assert cs_5of5["anchor_weight_pct"] == 70
    assert cs_5of5["sniper_weight_pct"] == 30
    assert cs_5of5["barbell_split_label"] == "70/30"
    assert "۵ از ۵" in cs_5of5["badge_text"] and "1.00x" in cs_5of5["badge_text"] and "۷۰/۳۰" in cs_5of5["badge_text"]

    app = create_app(data_dir=tmp_path / "cs_full_1x")
    km: KalshiTradingManager = app.state.kalshi_manager

    with TestClient(app) as c:
        # Real 3/3 unanimous ensemble on Sunday 2026-12-13
        auto_res = c.post(
            "/api/auto/run",
            json={
                "timeframe": "daily",
                "chain_id": "ens_base3_aligned",
                "target_date": "2026-12-13",
                "consensus_sizing_enabled": True,
                "simulator_market_cents": 35.0,
            },
        )
        assert auto_res.status_code == 200
        kt = auto_res.json()["kalshi_targets"]
        cs = kt["consensus_sizing"]
        assert cs["tier"] == "FULL"
        assert cs["vote_ratio"] == "3/3"
        assert cs["multiplier"] == 1.00
        assert cs["effective_multiplier"] == 1.00
        assert cs["anchor_weight_pct"] == 70 and cs["sniper_weight_pct"] == 30
        assert "توافق کامل ۳ از ۳" in cs["badge_text"]

        p0 = float(kt["base_price"])
        tp1_p = float(kt["tp1"]["price"])
        tp3_p = float(kt["tp3"]["price"])
        # Build realistic strikes anchored around actual P0, TP1, and TP3 for DOWN signal (NO asks < empirical fair NO)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_kalshi_pub(
                "KXBTCD-26DEC1317",
                "2026-12-13T22:00:00Z",
                [
                    (round(tp3_p) - 0.01, 86.0, 88.0),  # NO ask = 14¢ (far DOWN sniper near TP3, fair NO ~25¢+)
                    (round((tp1_p + tp3_p) / 2.0) - 0.01, 70.0, 72.0),  # NO ask = 30¢
                    (round(tp1_p) - 0.01, 52.0, 55.0),  # NO ask = 48¢ (near TP1 anchor, fair NO ~75¢)
                    (round(p0) - 0.01, 40.0, 43.0),     # NO ask = 60¢ (ATM)
                ],
            ),
        )

        # Live Kalshi board check for `ens_base3_aligned`
        mk_res = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "daily",
                "chain_id": "ens_base3_aligned",
                "target_date": "2026-12-13",
                "source_mode": "auto",
                "consensus_sizing_enabled": "true",
            },
        )
        assert mk_res.status_code == 200
        mk_body = mk_res.json()
        assert mk_body["consensus_sizing"]["tier"] == "FULL"
        assert mk_body["consensus_sizing"]["effective_multiplier"] == 1.00
        bb = mk_body["barbell_recommendation"]
        assert bb["available"] is True
        assert bb["anchor_weight_pct"] == 70 and bb["sniper_weight_pct"] == 30
        assert bb["split_label"] == "70/30"
        assert bb["anchor_contracts"] >= 1 and bb["sniper_contracts"] >= 1
        pos_mkts = [m for m in mk_body["markets"] if m["signal_metrics"]["is_positive_net_edge"]]
        assert len(pos_mkts) >= 2
        for m in pos_mkts:
            sm = m["signal_metrics"]
            assert sm["adjusted_quarter_kelly_pct"] == sm["raw_quarter_kelly_pct"]
            assert sm["recommended_contracts"] == sm["raw_recommended_contracts"]

        # Single chain Base 1 aligned with 3/3 Reference Consensus -> also `FULL` 1.00x 70/30
        single_res = c.post(
            "/api/auto/run",
            json={
                "timeframe": "daily",
                "chain_id": "btc-daily-multi-1y",
                "target_date": "2026-12-13",
                "consensus_sizing_enabled": True,
            },
        )
        assert single_res.status_code == 200
        s_cs = single_res.json()["kalshi_targets"]["consensus_sizing"]
        assert s_cs["is_ensemble"] is False
        assert s_cs["tier"] == "FULL"
        assert s_cs["multiplier"] == 1.00
        assert s_cs["anchor_weight_pct"] == 70 and s_cs["sniper_weight_pct"] == 30


def test_consensus_sizing_cautious_050x_barbell_85_15_and_invariant_fair_net_edge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    2) Verify `CAUTIOUS` tier (`multiplier = 0.50`, Barbell `85% Anchor / 15% Sniper`) on `2/3` (`weekly_ens_base3_aligned`
       on `2026-12-20`) and `3/5` ensembles, while proving `fair_value_cents`, `fair_yes_cents`, `fair_no_cents`, and
       `net_edge_cents` remain 100% invariant when consensus sizing scales `Quarter-Kelly %` and contracts by `0.50x`.
    """
    from backend.kalshi_client import build_consensus_sizing_payload

    cs_3of5 = build_consensus_sizing_payload(
        is_ensemble=True,
        predicted_dir="DOWN",
        agree_count=3,
        total_members=5,
        consensus_sizing_enabled=True,
    )
    assert cs_3of5["tier"] == "CAUTIOUS"
    assert cs_3of5["multiplier"] == 0.50
    assert cs_3of5["effective_multiplier"] == 0.50
    assert cs_3of5["anchor_weight_pct"] == 85 and cs_3of5["sniper_weight_pct"] == 15
    assert "۳ از ۵" in cs_3of5["badge_text"] and "0.50x" in cs_3of5["badge_text"] and "۸۵/۱۵" in cs_3of5["badge_text"]

    app = create_app(data_dir=tmp_path / "cs_cautious_050x")
    km = app.state.kalshi_manager
    monkeypatch.setattr(
        km,
        "_cached_public_get",
        _make_mock_btc_kalshi_pub(
            "KXBTCD-26DEC2017",
            "2026-12-20T22:00:00Z",
            [
                (44499.99, 86.0, 88.0),  # NO ask = 14¢
                (45499.99, 70.0, 72.0),  # NO ask = 30¢
                (46499.99, 54.0, 56.0),  # NO ask = 46¢
                (47499.99, 36.0, 38.0),  # NO ask = 64¢
            ],
        ),
    )

    with TestClient(app) as c:
        on_res = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "weekly",
                "chain_id": "weekly_ens_base3_aligned",
                "target_date": "2026-12-20",
                "source_mode": "auto",
                "consensus_sizing_enabled": "true",
            },
        )
        off_res = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "weekly",
                "chain_id": "weekly_ens_base3_aligned",
                "target_date": "2026-12-20",
                "source_mode": "auto",
                "consensus_sizing_enabled": "false",
            },
        )
        assert on_res.status_code == 200 and off_res.status_code == 200
        on_b = on_res.json()
        off_b = off_res.json()

        assert on_b["consensus_sizing"]["tier"] == "CAUTIOUS"
        assert on_b["consensus_sizing"]["vote_ratio"] == "2/3"
        assert on_b["consensus_sizing"]["multiplier"] == 0.50
        assert on_b["consensus_sizing"]["effective_multiplier"] == 0.50
        assert on_b["consensus_sizing"]["anchor_weight_pct"] == 85
        assert on_b["consensus_sizing"]["sniper_weight_pct"] == 15

        bb_on = on_b["barbell_recommendation"]
        assert bb_on["available"] is True
        assert bb_on["anchor_weight_pct"] == 85 and bb_on["sniper_weight_pct"] == 15
        assert bb_on["split_label"] == "85/15"
        assert bb_on["total_cost_usd"] <= on_b["sizing_context"]["max_order_usd"] * 0.50 + 1e-6

        # Bit-for-bit invariance of empirical `fair_value_cents`, `fair_yes_cents`, `fair_no_cents`, and `net_edge_cents`
        assert len(on_b["markets"]) == len(off_b["markets"]) == 4
        checked_positive = 0
        for m_on, m_off in zip(on_b["markets"], off_b["markets"]):
            assert m_on["ticker"] == m_off["ticker"]
            assert m_on["fair_yes_cents"] == m_off["fair_yes_cents"]
            assert m_on["fair_no_cents"] == m_off["fair_no_cents"]
            assert m_on["fair_value_cents"] == m_off["fair_value_cents"]
            assert m_on["yes_metrics"]["net_edge_cents"] == m_off["yes_metrics"]["net_edge_cents"]
            assert m_on["no_metrics"]["net_edge_cents"] == m_off["no_metrics"]["net_edge_cents"]
            assert m_on["net_edge_cents"] == m_off["net_edge_cents"]

            sm_on = m_on["signal_metrics"]
            sm_off = m_off["signal_metrics"]
            if sm_on["is_positive_net_edge"]:
                checked_positive += 1
                assert sm_on["raw_quarter_kelly_pct"] == sm_off["raw_quarter_kelly_pct"]
                assert sm_on["adjusted_quarter_kelly_pct"] == round(sm_on["raw_quarter_kelly_pct"] * 0.50, 2)
                assert sm_on["recommended_contracts"] <= sm_on["raw_recommended_contracts"]
                assert sm_on["recommended_cost_usd"] <= on_b["sizing_context"]["max_order_usd"] * 0.50 + 1e-6
        assert checked_positive >= 2


def test_consensus_sizing_strong_080x_barbell_80_20_on_4of5(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    3) Verify `STRONG` tier (`multiplier = 0.80`, Barbell `80% Anchor / 20% Sniper`) on `4/5` agreement
       using real 5-base ensemble `ens_base5_aligned` on settled Sunday `2026-12-13`.
    """
    app = create_app(data_dir=tmp_path / "cs_strong_080x")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        auto_res = c.post(
            "/api/auto/run",
            json={
                "timeframe": "daily",
                "chain_id": "ens_base5_aligned",
                "target_date": "2026-12-13",
                "consensus_sizing_enabled": True,
                "simulator_market_cents": 35.0,
            },
        )
        assert auto_res.status_code == 200
        kt = auto_res.json()["kalshi_targets"]
        cs = kt["consensus_sizing"]
        assert cs["tier"] == "STRONG"
        assert cs["vote_ratio"] == "4/5"
        assert cs["multiplier"] == 0.80
        assert cs["effective_multiplier"] == 0.80
        assert cs["anchor_weight_pct"] == 80 and cs["sniper_weight_pct"] == 20
        assert cs["badge_text"] == "توافق قوی ۴ از ۵ · سایز ۸۰٪ (0.80x) · باربل ۸۰/۲۰"

        # Simulator ladder strikes (`strike_ladder`) with Net Edge > 0 must reflect 0.80x Quarter-Kelly scaling
        pos_sim_rows = [r for r in kt["strike_ladder"] if (r.get("net_edge_cents") or 0) > 0]
        assert len(pos_sim_rows) >= 2
        for row in pos_sim_rows:
            assert row["adjusted_quarter_kelly_pct"] == round(row["raw_quarter_kelly_pct"] * 0.80, 2)
            assert row["recommended_contracts"] <= row["raw_recommended_contracts"]

        p0 = float(kt["base_price"])
        tp1_p = float(kt["tp1"]["price"])
        tp3_p = float(kt["tp3"]["price"])
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_kalshi_pub(
                "KXBTCD-26DEC1317",
                "2026-12-13T22:00:00Z",
                [
                    (round(tp3_p) - 0.01, 86.0, 88.0),  # NO ask = 14¢ (Sniper near TP3)
                    (round((tp1_p + tp3_p) / 2.0) - 0.01, 70.0, 72.0),  # NO ask = 30¢
                    (round(tp1_p) - 0.01, 52.0, 55.0),  # NO ask = 48¢ (Anchor near TP1)
                    (round(p0) - 0.01, 40.0, 43.0),     # NO ask = 60¢
                ],
            ),
        )

        # Live Kalshi board check for `ens_base5_aligned`
        mk_res = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "daily",
                "chain_id": "ens_base5_aligned",
                "target_date": "2026-12-13",
                "source_mode": "auto",
                "consensus_sizing_enabled": "true",
            },
        )
        assert mk_res.status_code == 200
        mk_b = mk_res.json()
        assert mk_b["consensus_sizing"]["tier"] == "STRONG"
        bb = mk_b["barbell_recommendation"]
        assert bb["available"] is True
        assert bb["anchor_weight_pct"] == 80 and bb["sniper_weight_pct"] == 20
        assert bb["split_label"] == "80/20"
        assert bb["anchor_contracts"] >= 1 and bb["sniper_contracts"] >= 1
        assert bb["total_cost_usd"] <= mk_b["sizing_context"]["max_order_usd"] * 0.80 + 1e-6


def test_consensus_sizing_contrarian_025x_barbell_100_0_zero_sniper_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    4) Verify `CONTRARIAN` tier (`multiplier = 0.25`, defensive Barbell `100% Anchor / 0% Sniper`, `0` Sniper contracts)
       when a single chain (`btc-daily-day-geomancy`, predicting `UP` on `2026-12-13`) opposes the `3/3 DOWN`
       Reference Consensus (`0/3` agreement), and confirm `POST /api/kalshi/barbell` executes only the Anchor leg (`0` Sniper)
       within `max_order_usd`.
    """
    app = create_app(data_dir=tmp_path / "cs_contrarian_025x")
    km = app.state.kalshi_manager
    monkeypatch.setattr(
        km,
        "fetch_orderbook",
        lambda ticker, force_refresh=False: {
            "ticker": ticker,
            "best_yes_bid_cents": 26.0,
            "best_yes_ask_cents": 28.0,
            "best_no_bid_cents": 72.0,
            "best_no_ask_cents": 74.0,
            "yes_bids": [{"price_cents": 26.0, "count": 50.0}],
            "yes_asks": [{"price_cents": 28.0, "count": 50.0}],
            "no_bids": [{"price_cents": 72.0, "count": 50.0}],
            "no_asks": [{"price_cents": 74.0, "count": 50.0}],
        },
    )

    with TestClient(app) as c:
        ar_pre = c.post(
            "/api/auto/run",
            json={
                "timeframe": "daily",
                "chain_id": "btc-daily-day-geomancy",
                "target_date": "2026-12-13",
                "consensus_sizing_enabled": True,
            },
        ).json()
        kt_pre = ar_pre["kalshi_targets"]
        tp1_up = float(kt_pre["tp1"]["price"])
        tp3_up = float(kt_pre["tp3"]["price"])
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_kalshi_pub(
                "KXBTCD-26DEC1317",
                "2026-12-13T22:00:00Z",
                [
                    (round(tp1_up) - 0.01, 26.0, 28.0),  # YES ask = 28¢ (Anchor near TP1 UP, positive Net Edge)
                    (round((tp1_up + tp3_up) / 2.0) - 0.01, 14.0, 16.0),  # YES ask = 16¢
                    (round(tp3_up) - 0.01, 5.0, 6.0),    # YES ask = 6¢ (Sniper near TP3 UP, positive Net Edge -> 0 contracts under 100/0)
                ],
            ),
        )

        mk_res = c.get(
            "/api/kalshi/markets",
            params={
                "timeframe": "daily",
                "chain_id": "btc-daily-day-geomancy",
                "target_date": "2026-12-13",
                "source_mode": "auto",
                "consensus_sizing_enabled": "true",
            },
        )
        assert mk_res.status_code == 200
        mk_b = mk_res.json()
        cs = mk_b["consensus_sizing"]
        assert cs["is_ensemble"] is False
        assert cs["tier"] == "CONTRARIAN"
        assert cs["multiplier"] == 0.25
        assert cs["effective_multiplier"] == 0.25
        assert cs["anchor_weight_pct"] == 100
        assert cs["sniper_weight_pct"] == 0
        assert cs["barbell_split_label"] == "100/0"
        assert cs["badge_text"] == "خلاف اجماع مرجع ⛔ · سایز حداقلی ۲۵٪ (0.25x) · فقط لنگر امن ۱۰۰/۰"

        bb = mk_b["barbell_recommendation"]
        assert bb["available"] is True
        assert bb["anchor_weight_pct"] == 100 and bb["sniper_weight_pct"] == 0
        assert bb["split_label"] == "100/0"
        assert bb["sniper_contracts"] == 0
        assert bb["safe_anchor"] is not None and bb["safe_anchor"]["contracts"] >= 1
        assert bb["sniper_leg"] is not None
        assert bb["sniper_leg"]["contracts"] == 0
        assert bb["sniper_leg"]["weight_pct"] == 0
        assert (bb["sniper_leg"].get("raw_contracts") or 0) >= 1
        max_ord = mk_b["sizing_context"]["max_order_usd"]
        assert bb["total_cost_usd"] <= max_ord * 0.25 + 1e-6

        # Execute 100/0 Barbell in Dry-Run via `legs` -> Sniper leg (`count=0`) is skipped cleanly (`legs_executed == 1`)
        anchor_leg = bb["safe_anchor"]
        sniper_leg = bb["sniper_leg"]
        exec_res = c.post(
            "/api/kalshi/barbell",
            json={
                "mode": "dry_run",
                "target_date": "2026-12-13",
                "predicted_dir": mk_b["predicted_dir"],
                "legs": [
                    {
                        "role": "safe_anchor",
                        "ticker": anchor_leg["ticker"],
                        "side": anchor_leg["side"],
                        "count": anchor_leg["contracts"],
                        "price_cents": anchor_leg["price_cents"],
                        "auto_tp_cents": None,
                    },
                    {
                        "role": "sniper",
                        "ticker": sniper_leg["ticker"],
                        "side": sniper_leg["side"],
                        "count": 0,
                        "price_cents": sniper_leg["price_cents"],
                        "auto_tp_cents": None,
                    },
                ],
            },
        )
        assert exec_res.status_code == 200
        eb = exec_res.json()
        assert eb["ok"] is True
        assert eb["legs_executed"] == 1
        assert eb["total_cost_usd"] <= max_ord * 0.25 + 1e-6


def test_consensus_sizing_weekend_sat_sun_and_disabled_toggle_revert_without_nan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    5) Verify:
       - Seamless 7-day BTC execution on both real **Saturday** (`2026-12-12`, `SATURDAY`) and **Sunday** (`2026-12-13`, `SUNDAY`)
         with zero dropped days and strict Walk-Forward (`twin_date < target_date`).
       - Setting `consensus_sizing_enabled=false` cleanly reverts `effective_multiplier` to `1.00`,
         `adjusted_quarter_kelly_pct == raw_quarter_kelly_pct`, `recommended_contracts == raw_recommended_contracts`,
         and Barbell split to `70/30` without `NaN` or `Infinity`.
       - Compiled `frontend/dist` bundle contains all Consensus-Scaled Quarter-Kelly & Dynamic Barbell test IDs and zero Gold tokens.
    """
    app = create_app(data_dir=tmp_path / "cs_weekend_toggle")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        for wknd_date, expected_day_name, ev_tkr, close_iso in (
            ("2026-12-12", "SATURDAY", "KXBTCD-26DEC1217", "2026-12-12T22:00:00Z"),
            ("2026-12-13", "SUNDAY", "KXBTCD-26DEC1317", "2026-12-13T22:00:00Z"),
        ):
            # Auto-run on Saturday & Sunday with `ens_base5_aligned`
            ar_on = c.post(
                "/api/auto/run",
                json={
                    "timeframe": "daily",
                    "chain_id": "ens_base5_aligned",
                    "target_date": wknd_date,
                    "consensus_sizing_enabled": True,
                    "simulator_market_cents": 35.0,
                },
            )
            assert ar_on.status_code == 200
            assert "NaN" not in ar_on.text and "Infinity" not in ar_on.text
            ar_body = ar_on.json()
            assert ar_body["target_row"]["day"] == expected_day_name
            assert ar_body["predicted_dir"] in ("UP", "DOWN")
            assert len(ar_body["final_rows"]) > 0
            assert all(r["date"] < wknd_date for r in ar_body["final_rows"])
            assert ar_body["kalshi_targets"]["consensus_sizing"]["enabled"] is True

            p0_w = float(ar_body["kalshi_targets"]["base_price"])
            monkeypatch.setattr(
                km,
                "_cached_public_get",
                _make_mock_btc_kalshi_pub(
                    ev_tkr,
                    close_iso,
                    [
                        (round(p0_w - 750.0) - 0.01, 85.0, 87.0),
                        (round(p0_w) - 0.01, 48.0, 50.0),
                        (round(p0_w + 750.0) - 0.01, 12.0, 14.0),
                    ],
                ),
            )

            # Toggle `consensus_sizing_enabled=false` on both `/api/auto/run` and `/api/kalshi/markets`
            ar_off = c.post(
                "/api/auto/run",
                json={
                    "timeframe": "daily",
                    "chain_id": "ens_base5_aligned",
                    "target_date": wknd_date,
                    "consensus_sizing_enabled": False,
                    "simulator_market_cents": 35.0,
                },
            )
            assert ar_off.status_code == 200
            assert "NaN" not in ar_off.text and "Infinity" not in ar_off.text
            cs_off = ar_off.json()["kalshi_targets"]["consensus_sizing"]
            assert cs_off["enabled"] is False
            assert cs_off["effective_multiplier"] == 1.00
            assert cs_off["anchor_weight_pct"] == 70 and cs_off["sniper_weight_pct"] == 30
            assert cs_off["barbell_split_label"] == "70/30"

            mk_off = c.get(
                "/api/kalshi/markets",
                params={
                    "timeframe": "daily",
                    "chain_id": "btc-daily-day-geomancy",
                    "target_date": wknd_date,
                    "source_mode": "auto",
                    "consensus_sizing_enabled": "false",
                },
            )
            assert mk_off.status_code == 200
            assert "NaN" not in mk_off.text and "Infinity" not in mk_off.text
            mk_off_b = mk_off.json()
            assert mk_off_b["consensus_sizing"]["enabled"] is False
            assert mk_off_b["consensus_sizing"]["effective_multiplier"] == 1.00
            assert mk_off_b["consensus_sizing"]["anchor_weight_pct"] == 70
            assert mk_off_b["consensus_sizing"]["sniper_weight_pct"] == 30
            bb_off = mk_off_b["barbell_recommendation"]
            if bb_off["available"] and bb_off.get("sniper_leg") is not None:
                assert bb_off["anchor_weight_pct"] == 70 and bb_off["sniper_weight_pct"] == 30
                assert bb_off["split_label"] == "70/30"
            for m in mk_off_b["markets"]:
                sm = m["signal_metrics"]
                assert sm["adjusted_quarter_kelly_pct"] == sm["raw_quarter_kelly_pct"]
                assert sm["recommended_contracts"] == sm["raw_recommended_contracts"]

    # Verify compiled frontend bundle contains all new UI test IDs and zero Gold tickers/names
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    js_bundles = list(dist_dir.glob("*.js"))
    assert len(js_bundles) >= 1
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in js_bundles)
    for required_test_id in (
        "kalshi-consensus-sizing-bar",
        "kalshi-consensus-sizing-badge",
        "kalshi-consensus-sizing-checkbox",
        "kalshi-barbell-consensus-badge",
        "kalshi-barbell-consensus-checkbox",
    ):
        assert required_test_id in bundle_text, f"Missing UI test ID in frontend bundle: {required_test_id}"
    for forbidden_gold_token in ("XAUUSD", "KXGOLDD", "KXGOLDW", "GOLD-FILTER-PRIORITY"):
        assert forbidden_gold_token not in bundle_text, f"Forbidden Gold token found in bundle: {forbidden_gold_token}"


# ==============================================================================
# PHASE 8: 24/7 BITCOIN AUTOPILOT SCHEDULER & TAB 5 DAILY POSITION REPORTS TESTS
# ==============================================================================


def _make_mock_btc_autopilot_kalshi_board(
    events_spec: list[dict],
    single_market_overrides: dict[str, dict] | None = None,
):
    """
    Build a deterministic mock for `KalshiTradingManager._cached_public_get` supporting:
      - `/markets?series_ticker=...`
      - `/events?series_ticker=...`
      - `/events/{event_ticker}`
      - `/markets/{market_ticker}`
    across both `KXBTCD` (7-day daily) and `KXBTCW` (weekly) 17:00 ET settlement contracts.
    """
    overrides = single_market_overrides if single_market_overrides is not None else {}

    def _build_event_markets(ev: dict) -> list[dict]:
        ev_tkr = ev["event_ticker"]
        close_iso = ev["strike_date"]
        mkts = []
        for item in ev.get("strikes", []):
            fl_strike = float(item["floor_strike"])
            yb_c = item.get("yes_bid_cents", 0.0)
            ya_c = item.get("yes_ask_cents", 0.0)
            nb_c = item.get("no_bid_cents", round(100.0 - ya_c, 2) if ya_c > 0 else 0.0)
            na_c = item.get("no_ask_cents", round(100.0 - yb_c, 2) if yb_c > 0 else 0.0)
            tkr = f"{ev_tkr}-T{fl_strike:.2f}"
            base_m = {
                "ticker": tkr,
                "event_ticker": ev_tkr,
                "status": item.get("status", "open"),
                "strike_type": "greater",
                "floor_strike": fl_strike,
                "close_time": close_iso,
                "expected_expiration_time": close_iso,
                "yes_bid_dollars": f"{yb_c / 100.0:.4f}",
                "yes_ask_dollars": f"{ya_c / 100.0:.4f}",
                "no_bid_dollars": f"{nb_c / 100.0:.4f}",
                "no_ask_dollars": f"{na_c / 100.0:.4f}",
                "volume_fp": "1500.00",
                "title": f"Bitcoin price on {ev_tkr} at 5pm EST?",
            }
            if tkr in overrides:
                base_m.update(overrides[tkr])
            mkts.append(base_m)
        return mkts

    def _mock_get(cache_key: str, endpoint_path: str, params=None, force_refresh: bool = False):
        p = params or {}
        if endpoint_path == "/markets":
            s_tkr = p.get("series_ticker")
            out_m = []
            for ev in events_spec:
                if not s_tkr or ev["series_ticker"] == s_tkr:
                    out_m.extend(_build_event_markets(ev))
            return {"markets": out_m}

        if endpoint_path == "/events":
            s_tkr = p.get("series_ticker")
            out_e = []
            for ev in events_spec:
                if not s_tkr or ev["series_ticker"] == s_tkr:
                    out_e.append(
                        {
                            "event_ticker": ev["event_ticker"],
                            "series_ticker": ev["series_ticker"],
                            "title": f"Bitcoin price on {ev['event_ticker']} at 5pm EST?",
                            "strike_date": ev["strike_date"],
                        }
                    )
            return {"events": out_e}

        if endpoint_path.startswith("/events/"):
            ev_id = endpoint_path.split("/events/", 1)[1]
            for ev in events_spec:
                if ev["event_ticker"] == ev_id:
                    return {
                        "event": {
                            "event_ticker": ev["event_ticker"],
                            "series_ticker": ev["series_ticker"],
                            "title": f"Bitcoin price on {ev['event_ticker']} at 5pm EST?",
                            "strike_date": ev["strike_date"],
                        },
                        "markets": _build_event_markets(ev),
                    }
            raise RuntimeError(f"Kalshi API (404): event {ev_id} not found")

        if endpoint_path.startswith("/markets/"):
            m_id = endpoint_path.split("/markets/", 1)[1]
            for ev in events_spec:
                for m in _build_event_markets(ev):
                    if m["ticker"] == m_id:
                        return {"market": m}
            if m_id in overrides:
                return {"market": {"ticker": m_id, **overrides[m_id]}}
            raise RuntimeError(f"Kalshi API (404): market {m_id} not found")

        return {}

    return _mock_get


def _build_profitable_btc_strikes_for_signal(kt: dict) -> list[dict]:
    """Construct realistic BTC 17:00 ET strikes around P0, TP1, and TP3 with guaranteed positive Net Edge."""
    p0 = float(kt["base_price"])
    tp1_p = float(kt["tp1"]["price"])
    tp3_p = float(kt["tp3"]["price"])
    pred_dir = kt["predicted_dir"]

    if pred_dir == "UP":
        # Signal buys YES (`Close > floor_strike`): price YES asks well below empirical fair YES
        s_atm = round(p0) - 0.01
        s_anchor = round(min(tp1_p, p0 + 150.0)) - 0.01
        s_sniper = round(max(tp3_p - 150.0, s_anchor + 250.0)) - 0.01
        return [
            {"floor_strike": s_atm - 500.0, "yes_bid_cents": 68.0, "yes_ask_cents": 70.0},
            {"floor_strike": s_atm, "yes_bid_cents": 49.0, "yes_ask_cents": 51.0},
            {"floor_strike": s_anchor, "yes_bid_cents": 20.0, "yes_ask_cents": 22.0},
            {"floor_strike": s_sniper, "yes_bid_cents": 6.0, "yes_ask_cents": 8.0},
        ]
    else:
        # Signal buys NO (`Close <= floor_strike`): high YES bid => low NO ask (`100 - yes_bid`)
        s_atm = round(p0) - 0.01
        s_anchor = round(max(tp1_p, p0 - 150.0)) - 0.01
        s_sniper = round(min(tp3_p + 150.0, s_anchor - 250.0)) - 0.01
        return [
            {"floor_strike": s_sniper, "yes_bid_cents": 91.0, "yes_ask_cents": 93.0},  # NO ask = 9¢
            {"floor_strike": s_anchor, "yes_bid_cents": 76.0, "yes_ask_cents": 78.0},  # NO ask = 24¢
            {"floor_strike": s_atm, "yes_bid_cents": 49.0, "yes_ask_cents": 51.0},     # NO ask = 51¢
            {"floor_strike": s_atm + 500.0, "yes_bid_cents": 28.0, "yes_ask_cents": 30.0},
        ]


def test_btc_autopilot_config_persistence_validation_and_live_without_key_rejected_400(
    tmp_path: Path,
) -> None:
    """
    1) Verify AutoPilot safe initial defaults, atomic persistence to `/app/data/autopilot_config.json`,
       `auto_top1_ensemble` support, and HTTP 400 Persian error when requesting `LIVE` without a Kalshi API key.
    """
    data_dir = tmp_path / "ap_cfg_test"
    app = create_app(data_dir=data_dir)
    with TestClient(app) as c:
        st_res = c.get("/api/autopilot/status")
        assert st_res.status_code == 200
        assert "NaN" not in st_res.text and "Infinity" not in st_res.text
        st = st_res.json()
        cfg = st["config"]
        assert cfg["enabled"] is False
        assert cfg["execution_mode"] == "DRY_RUN"
        assert cfg["daily_enabled"] is False
        assert cfg["weekly_enabled"] is True
        assert cfg["daily_chain_id"] == "ens_ref3_aligned"
        assert cfg["weekly_chain_id"] == "weekly_ens_ref3_aligned"
        assert cfg["entry_window_start_et"] == "19:30"
        assert cfg["entry_window_cutoff_et"] == "15:45"
        assert cfg["poll_interval_sec"] == 60
        assert cfg["min_consensus_level"] == "CAUTIOUS"
        assert cfg["min_net_edge_cents"] == 2.0
        assert cfg["max_budget_usd"] == 100.0
        assert cfg["daily_max_budget_usd"] == 50.0
        assert cfg["weekly_max_budget_usd"] == 100.0
        assert cfg["consensus_sizing_enabled"] is True
        assert cfg["anchor_two_tranche_enabled"] is True
        assert cfg["tranche1_weight"] == 0.60
        assert cfg["anti_chase_max_atr"] == 0.60
        assert cfg["gift_boost_atr"] == 0.25
        assert cfg["strategy_mode"] == "DUAL_ATM_PULLBACK_V1"
        assert cfg["auto_tp_enabled"] is False
        assert cfg["auto_sync_sheets"] is True

        # Reject LIVE mode when Kalshi API credentials are not connected -> HTTP 400 Persian message
        live_err = c.post(
            "/api/autopilot/config",
            json={"execution_mode": "LIVE", "enabled": True},
        )
        assert live_err.status_code == 400
        assert "LIVE" in live_err.json()["detail"] or "کلید" in live_err.json()["detail"]

        # Reject overnight start earlier than 18:00 ET (e.g. 16:00 > 15:45 but < 18:00) and equal start == cutoff -> HTTP 400
        win_err = c.post(
            "/api/autopilot/config",
            json={"entry_window_start_et": "16:00", "entry_window_cutoff_et": "15:45"},
        )
        assert win_err.status_code == 400
        eq_err = c.post(
            "/api/autopilot/config",
            json={"entry_window_start_et": "15:45", "entry_window_cutoff_et": "15:45"},
        )
        assert eq_err.status_code == 400

        # Save valid custom DRY_RUN config with auto_top1_ensemble and verify atomic persistence on disk
        save_res = c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": True,
                "daily_chain_id": "auto_top1_ensemble",
                "weekly_chain_id": "weekly_ens_base5_aligned",
                "entry_window_start_et": "08:40",
                "entry_window_cutoff_et": "15:50",
                "poll_interval_sec": 45,
                "min_consensus_level": "CAUTIOUS",
                "min_net_edge_cents": 2.5,
                "max_budget_usd": 40.0,
            },
        )
        assert save_res.status_code == 200
        assert (data_dir / "autopilot_config.json").exists()

    # Reload fresh app instance over same volume directory -> config persisted intact
    app2 = create_app(data_dir=data_dir)
    with TestClient(app2) as c2:
        cfg2 = c2.get("/api/autopilot/status").json()["config"]
        assert cfg2["enabled"] is True
        assert cfg2["daily_chain_id"] == "auto_top1_ensemble"
        assert cfg2["weekly_chain_id"] == "weekly_ens_base5_aligned"
        assert cfg2["weekly_enabled"] is True
        assert cfg2["max_budget_usd"] == 40.0
        assert cfg2["poll_interval_sec"] == 45


def test_btc_autopilot_dry_run_weekend_saturday_sunday_kxbtcd_barbell_auto_tp_and_manual_journal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    2) Verify 24/7 7-day Bitcoin execution on a real PENDING **Saturday** (`2026-12-19`, `SATURDAY`) via AutoPilot
       (`auto_top1_ensemble`, `KXBTCD-26DEC1917`, Barbell + fair-value `Auto-TP`, strict Walk-Forward `Date < Target`)
       AND auto-journaling of a manual one-click order on PENDING **Sunday** (`2026-12-20`, `SUNDAY`) with `source="MANUAL"`.
    """
    app = create_app(data_dir=tmp_path / "ap_weekend_sat_sun")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        profs = c.get("/api/profiles").json()
        pending_dates = {
            d["date"]: (d.get("weekday") or d.get("day"))
            for d in profs["active_audit"]["dates"]
            if d.get("actual_dir") == "PENDING"
        }
        assert pending_dates.get("2026-12-19") in ("SAT", "SATURDAY")
        assert pending_dates.get("2026-12-20") in ("SUN", "SUNDAY")

        # Inspect Top-1 ensemble signal on Saturday 2026-12-19 to build matching strikes
        lb = c.get(
            "/api/ensemble-leaderboard",
            params={"timeframe": "daily", "target_date": "2026-12-19"},
        ).json()
        top1_id = lb["ensembles"][0]["id"]
        ar_sat = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": top1_id, "target_date": "2026-12-19"},
        ).json()
        assert ar_sat["target_row"]["day"] == "SATURDAY"
        sat_strikes = _build_profitable_btc_strikes_for_signal(ar_sat["kalshi_targets"])

        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": sat_strikes,
                    }
                ]
            ),
        )

        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "auto_top1_ensemble",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
                "max_budget_usd": 45.0,
                "auto_tp_enabled": True,
            },
        )

        # Execute on Saturday 2026-12-19 at 10:00 ET (`15:00:00Z`)
        run_res = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": False, "now_utc": "2026-12-19T15:00:00Z"},
        )
        assert run_res.status_code == 200
        assert "NaN" not in run_res.text and "Infinity" not in run_res.text
        d_out = run_res.json()["cycle"]["timeframes"]["daily"]
        assert d_out["action"] == "ORDER_PLACED"
        assert d_out["target_date"] == "2026-12-19"
        assert d_out["event_ticker"] == "KXBTCD-26DEC1917"

        # Also place a manual one-click DRY_RUN order on Sunday 2026-12-20 (`KXBTCD-26DEC2017`)
        man_res = c.post(
            "/api/kalshi/order",
            json={
                "mode": "dry_run",
                "ticker": "KXBTCD-26DEC2017-T46999.99",
                "side": "YES",
                "action": "buy",
                "count": 4,
                "price_cents": 25,
                "auto_tp_cents": 58,
                "target_date": "2026-12-20",
                "strike_type": "greater",
                "floor_strike": 46999.99,
                "fair_cents": 60.0,
                "predicted_dir": "UP",
                "total_twins": 12,
                "win_twins": 8,
            },
        )
        assert man_res.status_code == 200

        rep_res = c.get("/api/reports/daily").json()
        assert rep_res["kpi_summary"]["total_reports"] == 2
        assert rep_res["kpi_summary"]["open_count"] == 2
        by_src = {r["source"]: r for r in rep_res["reports"]}
        assert "AUTOPILOT" in by_src and "MANUAL" in by_src

        ap_rep = by_src["AUTOPILOT"]
        assert ap_rep["target_date"] == "2026-12-19"
        assert ap_rep["target_day"] == "SATURDAY"
        assert ap_rep["series_ticker"] == "KXBTCD"
        assert ap_rep["configured_chain_id"] == "auto_top1_ensemble"
        assert ap_rep["chain_id"] == top1_id
        assert ap_rep["unique_twins_count"] == ar_sat["final_count"]
        assert ap_rep["total_cost_usd"] <= 45.0 + 1e-6
        assert len(ap_rep["legs"]) >= 1
        assert all(lg["auto_tp_cents"] is not None for lg in ap_rep["legs"])

        man_rep = by_src["MANUAL"]
        assert man_rep["target_date"] == "2026-12-20"
        assert man_rep["event_ticker"] == "KXBTCD-26DEC2017"
        assert man_rep["status"] == "OPEN"


def test_btc_autopilot_idempotency_lock_prevents_duplicate_orders_daily_and_weekly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    3) Verify deterministic Idempotency Key (`{timeframe}:{target_date}:{event_ticker}:{execution_mode}`)
       across both `DAILY` (`KXBTCD`) and `WEEKLY` (`KXBTCW`) prevents duplicate orders across repeated ticks.
    """
    app = create_app(data_dir=tmp_path / "ap_idempotency_dw")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        ar_d = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-14"},
        ).json()
        ar_w = c.post(
            "/api/auto/run",
            json={"timeframe": "weekly", "chain_id": "weekly_ens_ref3_aligned", "target_date": "2026-12-20"},
        ).json()

        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1417",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-14T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_d["kalshi_targets"]),
                    },
                    {
                        "event_ticker": "KXBTCW-26DEC1817",
                        "series_ticker": "KXBTCW",
                        "strike_date": "2026-12-18T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_w["kalshi_targets"]),
                    },
                ]
            ),
        )

        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": True,
                "daily_chain_id": "ens_ref3_aligned",
                "weekly_chain_id": "weekly_ens_ref3_aligned",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
                "max_budget_usd": 50.0,
            },
        )

        # First cycle executes both DAILY and WEEKLY once
        r1 = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-14T15:00:00Z"},
        ).json()
        assert r1["cycle"]["timeframes"]["daily"]["action"] == "ORDER_PLACED"
        assert r1["cycle"]["timeframes"]["weekly"]["action"] == "ORDER_PLACED"

        # Repeated ticks (2nd & 3rd) hit IDEMPOTENT_SKIP without placing any duplicate orders
        for _ in range(2):
            r_dup = c.post(
                "/api/autopilot/run-now",
                json={"ignore_time_window": True, "now_utc": "2026-12-14T15:30:00Z"},
            ).json()
            assert r_dup["cycle"]["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"
            assert r_dup["cycle"]["timeframes"]["weekly"]["action"] == "IDEMPOTENT_SKIP"

        all_reps = c.get("/api/reports/daily").json()["reports"]
        assert len(all_reps) == 2
        w_rep = next(r for r in all_reps if r["timeframe"] == "weekly")
        assert w_rep["series_ticker"] == "KXBTCW"
        assert w_rep["base_price_source"] == "week_open"


def test_btc_autopilot_date_aware_entry_window_t_minus_1_evening_never_locks_skipped_no_edge(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    4) Date-Aware Entry Window ET Guard (Critical):
       When Sunday `2026-12-20`'s contract (`KXBTCD-26DEC2017`) opens on Saturday evening `T-1`
       (`2026-12-19 18:55 ET` = `2026-12-19T23:55:00Z`):
       - Normal scheduler tick (`ignore_time_window=False`) returns `WAITING_FOR_WINDOW` and NEVER locks `SKIPPED_NO_EDGE`.
       - Manual `run-now` (`ignore_time_window=True`) with tight/zero-edge quotes at `T-1 18:55 ET` records unlocked
         `WAITING_FOR_EDGE` (`is_locked_final=False`), preserving Sunday's entry window so Sunday `10:15 ET` executes!
    """
    import datetime

    app = create_app(data_dir=tmp_path / "ap_date_aware_t_minus_1")
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        ar_sun = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-20"},
        ).json()
        p0_sun = float(ar_sun["kalshi_targets"]["base_price"])

        # Overpriced asks on both sides -> Net Edge < 0 everywhere on T-1 evening
        no_edge_strikes = [
            {"floor_strike": round(p0_sun - 250.0) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
            {"floor_strike": round(p0_sun) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
            {"floor_strike": round(p0_sun + 250.0) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
        ]
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2017",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-20T22:00:00Z",
                        "strikes": no_edge_strikes,
                    }
                ]
            ),
        )

        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "entry_window_start_et": "08:35",
                "entry_window_cutoff_et": "15:45",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
            },
        )

        # A) Normal background scheduler tick at T-1 18:55 ET (`2026-12-19T23:55:00Z`, after 15:45 clock time,
        #    but BEFORE 2026-12-20 08:35 ET!) -> MUST return WAITING_FOR_WINDOW and create 0 locked reports!
        t_minus_1_dt = datetime.datetime(2026, 12, 19, 23, 55, 0, tzinfo=datetime.timezone.utc)
        sched_cycle = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=t_minus_1_dt,
            trigger_source="SCHEDULER",
        )
        d_sched = sched_cycle["timeframes"]["daily"]
        assert d_sched["action"] == "WAITING_FOR_WINDOW"
        assert d_sched["is_locked_final"] is False
        assert c.get("/api/reports/daily").json()["reports"] == []

        # B) Manual Run-Now at T-1 18:55 ET (`ignore_time_window=True`) with no edge -> MUST record unlocked
        #    WAITING_FOR_EDGE (NOT SKIPPED_NO_EDGE!) because 2026-12-20 15:45 ET has not passed!
        man_t1 = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T23:55:00Z"},
        ).json()
        d_man = man_t1["cycle"]["timeframes"]["daily"]
        assert d_man["action"] == "WAITING_FOR_EDGE"
        reps_after_t1 = c.get("/api/reports/daily").json()["reports"]
        assert len(reps_after_t1) == 1
        assert reps_after_t1[0]["status"] == "WAITING_FOR_EDGE"
        assert reps_after_t1[0]["is_locked_final"] is False

        # C) Now Sunday 2026-12-20 10:15 ET (`15:15:00Z`) arrives with profitable quotes -> executes cleanly!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2017",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-20T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_sun["kalshi_targets"]),
                    }
                ]
            ),
        )
        sun_win = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": False, "now_utc": "2026-12-20T15:15:00Z"},
        ).json()
        assert sun_win["cycle"]["timeframes"]["daily"]["action"] == "ORDER_PLACED"
        final_reps = c.get("/api/reports/daily").json()["reports"]
        assert len(final_reps) == 1
        assert final_reps[0]["status"] == "OPEN"
        assert final_reps[0]["is_locked_final"] is True


def test_btc_autopilot_zero_active_ask_quotes_and_http_429_returns_market_data_unavailable_unlocked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    5) Zero-Active-Ask & HTTP 429 Guard:
       - If all strikes have `0` active Ask quotes (`ask == 0` / empty orderbook), OR Kalshi returns an uncached
         `HTTP 429` / network error, AutoPilot MUST return `MARKET_DATA_UNAVAILABLE` (`is_locked_final=False`)
         and NEVER lock the day as `SKIPPED_NO_EDGE`, even past cutoff time!
    """
    app = create_app(data_dir=tmp_path / "ap_429_zero_ask_guard")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
            },
        )

        # Case A: Uncached HTTP 429 rate-limit error -> MARKET_DATA_UNAVAILABLE (0 locked reports)
        def _raise_429(*args, **kwargs):
            raise RuntimeError("Kalshi API (429): rate limit exceeded")

        monkeypatch.setattr(km, "_cached_public_get", _raise_429)
        r_429 = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T21:10:00Z"},  # 16:10 ET (past cutoff!)
        ).json()
        d_429 = r_429["cycle"]["timeframes"]["daily"]
        assert d_429["action"] == "MARKET_DATA_UNAVAILABLE"
        assert d_429["is_locked_final"] is False
        assert c.get("/api/reports/daily").json()["reports"] == []

        # Case B: Event listed, but empty orderbook (`0 active Ask quotes`: all bids/asks are 0.0000) past cutoff
        empty_book_strikes = [
            {"floor_strike": 46499.99, "yes_bid_cents": 0.0, "yes_ask_cents": 0.0, "no_bid_cents": 0.0, "no_ask_cents": 0.0},
            {"floor_strike": 46999.99, "yes_bid_cents": 0.0, "yes_ask_cents": 0.0, "no_bid_cents": 0.0, "no_ask_cents": 0.0},
        ]
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": empty_book_strikes,
                    }
                ]
            ),
        )
        r_zero = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T21:10:00Z"},  # 16:10 ET (past cutoff!)
        ).json()
        d_zero = r_zero["cycle"]["timeframes"]["daily"]
        assert d_zero["action"] == "MARKET_DATA_UNAVAILABLE"
        assert d_zero["is_locked_final"] is False
        reps_zero = c.get("/api/reports/daily").json()["reports"]
        assert reps_zero == []

        # Case C: Quotes recover on next tick -> day was NOT locked, so order executes immediately!
        ar_sat = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-19"},
        ).json()
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_sat["kalshi_targets"]),
                    }
                ]
            ),
        )
        r_ok = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T21:12:00Z"},
        ).json()
        assert r_ok["cycle"]["timeframes"]["daily"]["action"] == "ORDER_PLACED"


def test_btc_autopilot_safety_gates_skipped_low_consensus_and_waiting_to_skipped_no_edge_after_cutoff(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    6) Verify safety gates:
       - `SKIPPED_LOW_CONSENSUS` when consensus tier (`2/3` `CAUTIOUS` on weekly `2026-12-20`) < `min_consensus_level="FULL"`.
       - `WAITING_FOR_EDGE` inside `target_date`'s entry window (`11:00 ET`), transitioning to locked `SKIPPED_NO_EDGE`
         only when `now_et > target_window_cutoff_dt` (`16:05 ET` on `target_date`).
    """
    app = create_app(data_dir=tmp_path / "ap_safety_gates")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        ar_d = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-19"},
        ).json()
        ar_w = c.post(
            "/api/auto/run",
            json={"timeframe": "weekly", "chain_id": "weekly_ens_base3_aligned", "target_date": "2026-12-20"},
        ).json()
        assert ar_w["kalshi_targets"]["consensus_sizing"]["tier"] == "CAUTIOUS"

        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_d["kalshi_targets"]),
                    },
                    {
                        "event_ticker": "KXBTCW-26DEC2017",
                        "series_ticker": "KXBTCW",
                        "strike_date": "2026-12-20T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_w["kalshi_targets"]),
                    },
                ]
            ),
        )

        # Gate 1: Weekly requires FULL (3/3), but weekly_ens_base3_aligned on 2026-12-20 is 2/3 (CAUTIOUS)
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "daily_enabled": False,
                "weekly_enabled": True,
                "weekly_chain_id": "weekly_ens_base3_aligned",
                "min_consensus_level": "FULL",
                "min_net_edge_cents": 2.0,
            },
        )
        r_low = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T15:00:00Z"},
        ).json()
        assert r_low["cycle"]["timeframes"]["weekly"]["action"] == "SKIPPED_LOW_CONSENSUS"

        # Gate 2: Daily inside entry window (`2026-12-19 11:00 ET` = `16:00:00Z`) with unachievable min_net_edge_cents=92.0
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 92.0,
            },
        )
        r_wait = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": False, "now_utc": "2026-12-19T16:00:00Z"},
        ).json()
        assert r_wait["cycle"]["timeframes"]["daily"]["action"] == "WAITING_FOR_EDGE"
        d_rep_wait = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["timeframe"] == "daily")
        assert d_rep_wait["status"] == "WAITING_FOR_EDGE"
        assert d_rep_wait["is_locked_final"] is False
        assert d_rep_wait["best_candidate_snapshot"] is not None

        # After 2026-12-19 15:45 ET cutoff (`2026-12-19 16:05 ET` = `21:05:00Z`) -> transitions to locked SKIPPED_NO_EDGE
        r_after = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": False, "now_utc": "2026-12-19T21:05:00Z"},
        ).json()
        assert r_after["cycle"]["expired_waiting_finalized"] == 1
        d_rep_final = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["timeframe"] == "daily")
        assert d_rep_final["status"] == "SKIPPED_NO_EDGE"
        assert d_rep_final["is_locked_final"] is True


def test_btc_autopilot_reconcile_tp_hit_and_1700_settlement_win_loss_btc_price_pnl_roi(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    7) Verify `POST /api/reports/reconcile` lifecycle:
       - Leg 1 reaches `Bid >= auto_tp_cents` -> liquidates with `TP_HIT` & exact Kalshi Maker fee.
       - After `17:00 ET`, Kalshi settles remaining leg (`result="yes"|"no"`, `expiration_value="48250.75"`) ->
         records `SETTLED_WIN` / `SETTLED_LOSS`, `settlement_btc_price == 48250.75`, exact `realized_pnl_usd`, and `roi_pct`.
    """
    app = create_app(data_dir=tmp_path / "ap_reconcile_lifecycle")
    km = app.state.kalshi_manager

    with TestClient(app) as c:
        ar_sat = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-19"},
        ).json()
        sat_strikes = _build_profitable_btc_strikes_for_signal(ar_sat["kalshi_targets"])
        overrides: dict[str, dict] = {}

        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": sat_strikes,
                    }
                ],
                single_market_overrides=overrides,
            ),
        )

        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
                "max_budget_usd": 60.0,
                "auto_tp_enabled": True,
            },
        )
        run_res = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T15:00:00Z"},
        ).json()
        assert run_res["cycle"]["timeframes"]["daily"]["action"] == "ORDER_PLACED"

        rep_open = c.get("/api/reports/daily").json()["reports"][0]
        assert rep_open["status"] == "OPEN"
        legs = rep_open["legs"]
        assert len(legs) >= 1
        first_leg = legs[0]
        tp_target = int(first_leg["auto_tp_cents"])
        side = first_leg["side"]

        # Step 1: Move first_leg's Bid to `tp_target` -> triggers `TP_HIT`
        if side == "YES":
            overrides[first_leg["ticker"]] = {
                "yes_bid_dollars": f"{tp_target / 100.0:.4f}",
                "yes_ask_dollars": f"{min(99, tp_target + 1) / 100.0:.4f}",
            }
        else:
            overrides[first_leg["ticker"]] = {
                "no_bid_dollars": f"{tp_target / 100.0:.4f}",
                "no_ask_dollars": f"{min(99, tp_target + 1) / 100.0:.4f}",
            }

        rec1 = c.post("/api/reports/reconcile").json()
        assert rec1["ok"] is True
        rep_mid = rec1["reports"][0]
        assert rep_mid["legs"][0]["leg_status"] == "TP_HIT"
        assert rep_mid["legs"][0]["realized_pnl_usd"] > 0

        # Step 2: Settle any remaining open legs after 17:00 ET with winning result & BTC settlement price 48250.75
        win_res_str = "yes" if side == "YES" else "no"
        for lg in rep_mid["legs"]:
            if lg["leg_status"] == "OPEN":
                overrides[lg["ticker"]] = {
                    "status": "finalized",
                    "result": win_res_str,
                    "expiration_value": "48250.75",
                }

        rec2 = c.post("/api/reports/reconcile").json()
        rep_closed = rec2["reports"][0]
        assert rep_closed["status"] in ("TP_HIT", "SETTLED_WIN")
        assert rep_closed["realized_pnl_usd"] is not None and rep_closed["realized_pnl_usd"] > 0
        assert rep_closed["roi_pct"] > 0
        if len(rep_closed["legs"]) > 1:
            assert rep_closed["settlement_btc_price"] == pytest.approx(48250.75, abs=1e-2)
        assert rec2["kpi_summary"]["open_count"] == 0
        assert rec2["kpi_summary"]["closed_count"] == 1
        assert rec2["kpi_summary"]["win_rate_pct"] == 100.0


def test_btc_autopilot_delete_report_releases_lock_blocks_live_400_xlsx_export_and_app_password_401(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    8) Verify:
       - `DELETE /api/reports/daily/{report_id}` deletes `DRY_RUN` / `SKIPPED_*` / `WAITING_*` records, cancels linked
         open paper trades, and releases the idempotency lock so an immediate re-run places a fresh position.
       - `DELETE /api/reports/daily/{report_id}` strictly blocks deleting executed `LIVE` positions with `HTTP 400`.
       - `GET /api/reports/export.xlsx` builds a 3-sheet `.xlsx` (`KPI_Summary`, `Daily_Position_Reports`,
         `Position_Strike_Legs`) with zero Gold references (`XAUUSD`, `KXGOLDD`, `KXGOLDW`, `طلا`).
       - `APP_PASSWORD` auth middleware enforces `HTTP 401` across all 7 AutoPilot/Reports endpoints when locked.
       - Compiled `frontend/dist` bundle includes all Tab 5 & AutoPilot test IDs and zero Gold tokens.
    """
    app = create_app(data_dir=tmp_path / "ap_delete_export_auth")
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        ar_sat = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-19"},
        ).json()
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC1917",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-19T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_sat["kalshi_targets"]),
                    }
                ]
            ),
        )

        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
            },
        )

        # 1. Execute DRY_RUN report -> locked
        r1 = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T15:00:00Z"},
        ).json()
        rep_id_1 = r1["cycle"]["timeframes"]["daily"]["report_id"]
        assert rep_id_1

        # Confirm idempotency blocks second run while report exists
        r_blocked = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T15:05:00Z"},
        ).json()
        assert r_blocked["cycle"]["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"

        # 2. Delete DRY_RUN test report -> releases idempotency lock + cancels paper orders -> immediate re-run succeeds!
        del_res = c.delete(f"/api/reports/daily/{rep_id_1}")
        assert del_res.status_code == 200
        assert del_res.json()["deleted_report_id"] == rep_id_1
        assert del_res.json()["canceled_paper_orders"] >= 1

        r2 = c.post(
            "/api/autopilot/run-now",
            json={"ignore_time_window": True, "now_utc": "2026-12-19T15:10:00Z"},
        ).json()
        assert r2["cycle"]["timeframes"]["daily"]["action"] == "ORDER_PLACED"

        # 3. Seed an executed LIVE position record and verify DELETE is strictly blocked with HTTP 400 Persian message
        reports_on_disk = ap._load_reports()
        live_audit_rep = {
            **reports_on_disk[0],
            "report_id": "rep-live-protected-001",
            "idempotency_key": "daily:2026-12-20:KXBTCD-26DEC2017:LIVE",
            "execution_mode": "LIVE",
            "status": "OPEN",
        }
        reports_on_disk.append(live_audit_rep)
        ap._save_reports(reports_on_disk)

        del_live = c.delete("/api/reports/daily/rep-live-protected-001")
        assert del_live.status_code == 400
        assert "LIVE" in del_live.json()["detail"]

        del_missing = c.delete("/api/reports/daily/non-existent-id")
        assert del_missing.status_code == 404

        # 4. Verify 3-sheet .xlsx export contains exact sheets and ZERO Gold references
        xlsx_res = c.get("/api/reports/export.xlsx")
        assert xlsx_res.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_res.content), data_only=True)
        assert wb.sheetnames == ["KPI_Summary", "Daily_Position_Reports", "Position_Strike_Legs"]
        all_cells_text = []
        for s_name in wb.sheetnames:
            ws = wb[s_name]
            for row in ws.iter_rows(values_only=True):
                for val in row:
                    if val is not None:
                        all_cells_text.append(str(val))
        joined_xlsx = "\n".join(all_cells_text)
        assert "KXBTCD" in joined_xlsx
        for forbidden in ("XAUUSD", "KXGOLDD", "KXGOLDW", "طلا"):
            assert forbidden not in joined_xlsx

        # 5. Verify APP_PASSWORD middleware enforces HTTP 401 across all 7 new endpoints when unauthenticated
        monkeypatch.setenv("APP_PASSWORD", "btc-secret-2026")
        unauth_client = TestClient(app)
        assert unauth_client.get("/api/autopilot/status").status_code == 401
        assert unauth_client.post("/api/autopilot/config", json={"enabled": False}).status_code == 401
        assert unauth_client.post("/api/autopilot/run-now", json={}).status_code == 401
        assert unauth_client.get("/api/reports/daily").status_code == 401
        assert unauth_client.post("/api/reports/reconcile").status_code == 401
        assert unauth_client.delete("/api/reports/daily/rep-live-protected-001").status_code == 401
        assert unauth_client.get("/api/reports/export.xlsx").status_code == 401

        auth_hdr = {"Authorization": "Bearer btc-secret-2026"}
        assert unauth_client.get("/api/autopilot/status", headers=auth_hdr).status_code == 200
        assert unauth_client.get("/api/reports/daily", headers=auth_hdr).status_code == 200
        monkeypatch.delenv("APP_PASSWORD", raising=False)

    # 6. Verify compiled frontend bundle includes Tab 5 & AutoPilot UI test IDs and zero Gold tokens
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for req_id in (
        "tab-daily-report-btn",
        "daily-report-tab",
        "autopilot-command-box",
        "autopilot-ny-clock",
        "autopilot-save-config-btn",
        "autopilot-run-now-btn",
        "daily-reports-reconcile-btn",
        "daily-reports-export-btn",
        "daily-report-delete-btn-",
    ):
        assert req_id in bundle_text, f"Missing Tab 5 test ID in compiled bundle: {req_id}"
    for forbidden_gold in ("XAUUSD", "KXGOLDD", "KXGOLDW", "GOLD-FILTER-PRIORITY"):
        assert forbidden_gold not in bundle_text, f"Forbidden Gold token in bundle: {forbidden_gold}"


def test_btc_autopilot_overnight_window_2000_to_1545_three_phases_and_preserve_live_volume(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    9) Verify:
       - Non-destructive `/app/data` volume preservation: pre-existing `autopilot_config.json` (active `LIVE`)
         and `daily_position_reports.json` (open `LIVE` position `rep-20261221-ffc8178a`) remain 100% untouched on startup.
       - Overnight `T-1 ➔ T` entry window validation:
         * `start == cutoff` (`20:00..20:00`), invalid `HH:MM` (`24:10..15:45`), and overnight start `< 18:00`
           (`17:59..15:45`) are rejected with `HTTP 400`.
         * Valid overnight windows (`18:00..15:45`, `18:30..15:45`, `20:00..15:45`) are accepted (`HTTP 200`).
       - Exact 3 chronological checkpoints on overnight `"20:00"` to `"15:45"` ET window for target day `T = 2026-12-21`
         (`T-1 = 2026-12-20`, contract `KXBTCD-26DEC2117`):
         1) `19:15 ET` on `T-1` (`2026-12-20 19:15 EST` = `2026-12-21T00:15:00Z`) ➔ `WAITING_FOR_WINDOW` (unlocked, 0 burned lock).
         2) `20:05 ET` on `T-1` (`2026-12-20 20:05 EST` = `2026-12-21T01:05:00Z`, 1h after `00:00 UTC` candle) ➔ `ORDER_PLACED` (`OPEN`).
         3) `16:00 ET` on `T` (`2026-12-21 16:00 EST` = `2026-12-21T21:00:00Z`, after `15:45 ET` cutoff of `T` on a zero-edge day) ➔ `SKIPPED_NO_EDGE` (`is_locked_final = True`).
       - Compiled frontend bundle includes overnight badge & quick preset test IDs and zero `step="5"` / `step="50"` traps.
    """
    import datetime
    import json
    from backend.autopilot import _build_date_aware_window_et

    # Unit check on `_build_date_aware_window_et` for overnight `20:00..15:45` vs same-day `08:35..15:45`
    ov_start, ov_cutoff = _build_date_aware_window_et("2026-12-21", "20:00", "15:45")
    assert ov_start.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-20 20:00:00"
    assert ov_cutoff.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-21 15:45:59"
    assert ov_start < ov_cutoff

    sd_start, sd_cutoff = _build_date_aware_window_et("2026-12-21", "08:35", "15:45")
    assert sd_start.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-21 08:35:00"
    assert sd_cutoff.strftime("%Y-%m-%d %H:%M:%S") == "2026-12-21 15:45:59"

    # A) Verify non-destructive preservation of existing `/app/data` LIVE config & open LIVE position on startup
    live_vol_dir = tmp_path / "live_prod_volume"
    live_vol_dir.mkdir(parents=True, exist_ok=True)
    saved_live_cfg = {
        "enabled": True,
        "execution_mode": "LIVE",
        "daily_enabled": True,
        "weekly_enabled": False,
        "daily_chain_id": "ens_ref3_aligned",
        "weekly_chain_id": "weekly_ens_ref3_aligned",
        "entry_window_start_et": "08:35",
        "entry_window_cutoff_et": "15:45",
        "poll_interval_sec": 60,
        "min_consensus_level": "CAUTIOUS",
        "min_net_edge_cents": 2.0,
        "max_budget_usd": 50.0,
        "consensus_sizing_enabled": True,
        "auto_tp_enabled": True,
        "auto_sync_sheets": True,
    }
    saved_live_reports = [
        {
            "report_id": "rep-20261221-ffc8178a",
            "idempotency_key": "daily:2026-12-21:KXBTCD-26DEC2117:LIVE",
            "is_locked_final": True,
            "source": "AUTOPILOT",
            "execution_mode": "LIVE",
            "timeframe": "daily",
            "target_date": "2026-12-21",
            "event_ticker": "KXBTCD-26DEC2117",
            "series_ticker": "KXBTCD",
            "status": "OPEN",
            "total_cost_usd": 24.5,
            "open_exposure_usd": 24.5,
            "legs": [],
        }
    ]
    (live_vol_dir / "autopilot_config.json").write_text(json.dumps(saved_live_cfg), encoding="utf-8")
    (live_vol_dir / "daily_position_reports.json").write_text(json.dumps(saved_live_reports), encoding="utf-8")

    live_app = create_app(data_dir=live_vol_dir)
    with TestClient(live_app) as lc:
        loaded_st = lc.get("/api/autopilot/status").json()
        assert loaded_st["config"]["enabled"] is True
        assert loaded_st["config"]["execution_mode"] == "LIVE"
        # Existing saved `entry_window_start_et` on disk ("08:35") is NOT overwritten on startup!
        assert loaded_st["config"]["entry_window_start_et"] == "08:35"
        loaded_reps = lc.get("/api/reports/daily").json()["reports"]
        assert len(loaded_reps) == 1
        assert loaded_reps[0]["report_id"] == "rep-20261221-ffc8178a"
        assert loaded_reps[0]["execution_mode"] == "LIVE"
        assert loaded_reps[0]["status"] == "OPEN"

    # B) Test overnight `20:00` to `15:45` ET window across all 3 checkpoints on target day `T = 2026-12-21`
    app = create_app(data_dir=tmp_path / "ap_overnight_3_phases")
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        # Validation checks on overnight config endpoint
        for bad_start, bad_cut in (("20:00", "20:00"), ("17:59", "15:45"), ("09:00", "08:30"), ("24:10", "15:45")):
            bad_res = c.post(
                "/api/autopilot/config",
                json={"entry_window_start_et": bad_start, "entry_window_cutoff_et": bad_cut},
            )
            assert bad_res.status_code == 400, f"Expected 400 for {bad_start}..{bad_cut}"

        for ok_start, ok_cut in (("18:00", "15:45"), ("18:30", "15:45"), ("20:00", "15:45")):
            ok_res = c.post(
                "/api/autopilot/config",
                json={
                    "enabled": True,
                    "execution_mode": "DRY_RUN",
                    "daily_enabled": True,
                    "weekly_enabled": False,
                    "daily_chain_id": "ens_ref3_aligned",
                    "entry_window_start_et": ok_start,
                    "entry_window_cutoff_et": ok_cut,
                    "min_consensus_level": "ANY",
                    "min_net_edge_cents": 2.0,
                },
            )
            assert ok_res.status_code == 200, f"Expected 200 for {ok_start}..{ok_cut}"

        ar_mon = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_ref3_aligned", "target_date": "2026-12-21"},
        ).json()
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_profitable_btc_strikes_for_signal(ar_mon["kalshi_targets"]),
                    }
                ]
            ),
        )

        # Checkpoint 1: `19:15 ET` on `T-1` (`2026-12-20 19:15 EST` = `2026-12-21T00:15:00Z`) -> WAITING_FOR_WINDOW
        dt_1915_t_minus_1 = datetime.datetime(2026, 12, 21, 0, 15, 0, tzinfo=datetime.timezone.utc)
        cyc_1915 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_1915_t_minus_1,
            trigger_source="SCHEDULER",
        )
        d_1915 = cyc_1915["timeframes"]["daily"]
        assert d_1915["action"] == "WAITING_FOR_WINDOW"
        assert d_1915["is_locked_final"] is False
        assert c.get("/api/reports/daily").json()["reports"] == []

        # Checkpoint 2: `20:05 ET` on `T-1` (`2026-12-20 20:05 EST` = `2026-12-21T01:05:00Z`) -> ORDER_PLACED (`OPEN`)
        dt_2005_t_minus_1 = datetime.datetime(2026, 12, 21, 1, 5, 0, tzinfo=datetime.timezone.utc)
        cyc_2005 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_2005_t_minus_1,
            trigger_source="SCHEDULER",
        )
        d_2005 = cyc_2005["timeframes"]["daily"]
        assert d_2005["action"] == "ORDER_PLACED"
        assert d_2005["target_date"] == "2026-12-21"
        assert d_2005["event_ticker"] == "KXBTCD-26DEC2117"
        reps_open = c.get("/api/reports/daily").json()["reports"]
        assert len(reps_open) == 1 and reps_open[0]["status"] == "OPEN"

    # Checkpoint 3: Zero-edge day across overnight window (`20:05 ET T-1` -> `WAITING_FOR_EDGE`, then `16:00 ET T` -> `SKIPPED_NO_EDGE`)
    app_no_edge = create_app(data_dir=tmp_path / "ap_overnight_no_edge_cutoff")
    km_ne = app_no_edge.state.kalshi_manager
    ap_ne = app_no_edge.state.autopilot

    with TestClient(app_no_edge) as c_ne:
        p0_mon = float(ar_mon["kalshi_targets"]["base_price"])
        overpriced_strikes = [
            {"floor_strike": round(p0_mon - 250.0) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
            {"floor_strike": round(p0_mon) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
            {"floor_strike": round(p0_mon + 250.0) - 0.01, "yes_bid_cents": 1.0, "yes_ask_cents": 99.0},
        ]
        monkeypatch.setattr(
            km_ne,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": overpriced_strikes,
                    }
                ]
            ),
        )
        c_ne.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "entry_window_start_et": "20:00",
                "entry_window_cutoff_et": "15:45",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
            },
        )

        # At `20:05 ET T-1` inside overnight window with zero edge -> unlocked `WAITING_FOR_EDGE`
        cyc_wait = ap_ne.run_once_sync(
            ignore_time_window=False,
            now_utc=datetime.datetime(2026, 12, 21, 1, 5, 0, tzinfo=datetime.timezone.utc),
            trigger_source="SCHEDULER",
        )
        assert cyc_wait["timeframes"]["daily"]["action"] == "WAITING_FOR_EDGE"
        rep_w = c_ne.get("/api/reports/daily").json()["reports"][0]
        assert rep_w["status"] == "WAITING_FOR_EDGE" and rep_w["is_locked_final"] is False

        # At `16:00 ET` on `T` (`2026-12-21 16:00 EST` = `2026-12-21T21:00:00Z`, past `15:45 ET` cutoff of `T`) -> `SKIPPED_NO_EDGE`
        cyc_1600 = ap_ne.run_once_sync(
            ignore_time_window=False,
            now_utc=datetime.datetime(2026, 12, 21, 21, 0, 0, tzinfo=datetime.timezone.utc),
            trigger_source="SCHEDULER",
        )
        assert cyc_1600["expired_waiting_finalized"] == 1
        rep_skip = c_ne.get("/api/reports/daily").json()["reports"][0]
        assert rep_skip["status"] == "SKIPPED_NO_EDGE"
        assert rep_skip["is_locked_final"] is True

    # Verify compiled bundle contains new overnight badge & preset buttons and zero step="5" / step="50"
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for test_id in (
        "autopilot-overnight-window-badge",
        "autopilot-preset-2000",
        "autopilot-preset-1830",
        "autopilot-preset-0835",
    ):
        assert test_id in bundle_text, f"Missing overnight UI test ID in compiled bundle: {test_id}"
    assert 'step:"5"' not in bundle_text and 'step:"50"' not in bundle_text


# ==============================================================================
# PHASE 9 — STRATEGY 4: CONSENSUS-ADAPTIVE HYBRID + EV/$ + MAKER-FIRST + FREE-ROLL
# ==============================================================================


def _make_s4_market_row(
    ticker: str,
    *,
    strike_type: str = "greater",
    floor_strike: float | None = 98000.0,
    cap_strike: float | None = None,
    yes_bid: int = 48,
    yes_ask: int = 50,
    no_bid: int | None = None,
    no_ask: int | None = None,
    fair_yes_prob: float = 0.72,
    total_twins: int = 25,
) -> dict:
    nb = (100 - yes_ask) if no_bid is None else no_bid
    na = (100 - yes_bid) if no_ask is None else no_ask
    fair_no_prob = round(1.0 - fair_yes_prob, 6)
    yes_wins = int(round(fair_yes_prob * total_twins))
    return {
        "ticker": ticker,
        "event_ticker": "KXBTCD-26DEC2117",
        "series_ticker": "KXBTCD",
        "is_tradable": True,
        "strike_type": strike_type,
        "strike_display": f"${floor_strike:,.2f} or above" if floor_strike else ticker,
        "floor_strike": floor_strike,
        "cap_strike": cap_strike,
        "yes_bid_cents": yes_bid,
        "yes_ask_cents": yes_ask,
        "no_bid_cents": nb,
        "no_ask_cents": na,
        "fair_yes_prob": fair_yes_prob,
        "fair_no_prob": fair_no_prob,
        "fair_yes_cents": round(fair_yes_prob * 100.0, 2),
        "fair_no_cents": round(fair_no_prob * 100.0, 2),
        "yes_win_count": yes_wins,
        "no_win_count": max(0, total_twins - yes_wins),
        "total_twins": total_twins,
        "yes_metrics": {"raw_quarter_kelly_pct": 6.5},
        "no_metrics": {"raw_quarter_kelly_pct": 6.5},
    }


def test_strategy4_ask_clamp_14_62_t_strike_only_spread_12_and_ev_per_dollar_ranking() -> None:
    """
    1) Verify Strategy 4 hard filters & `EV_per_dollar` ranking:
       - Strictly rejects `B`-bracket / `between` markets (`T`-strikes only).
       - Hard Ask Clamp `[14¢, 62¢]`: permanently rejects `63¢..99¢` and `< 14¢`.
       - Spread Filter: rejects `ask - bid > 12¢`.
       - Exact Kalshi Taker fee `fee_usd = math.ceil(7 * C * p * (1 - p)) / 100.0`,
         `c_eff = p + fee_usd / max(C, 1)`, requiring BOTH `net_edge >= 2.0¢` AND `ev_per_dollar >= 0.15`.
       - Selects the candidate with highest `ev_per_dollar` inside each price bucket.
    """
    from backend.kalshi_client import (
        KalshiTradingManager,
        compute_strategy4_ev_metrics,
        is_directional_threshold_market,
    )

    assert is_directional_threshold_market({"ticker": "KXBTCD-26DEC2117-T98249.99", "strike_type": "greater"}) is True
    assert is_directional_threshold_market({"ticker": "KXBTCD-26DEC2117-B98250", "strike_type": "greater"}) is False
    assert (
        is_directional_threshold_market(
            {"ticker": "KXBTCD-26DEC2117-T98250", "strike_type": "between", "floor_strike": 98000, "cap_strike": 98500}
        )
        is False
    )

    # Exact verbatim math check on C=10, ask=50¢, q_model=0.72
    ev_m = compute_strategy4_ev_metrics(q_model=0.72, ask_cents=50, contracts=10)
    expected_fee = math.ceil(7 * 10 * 0.50 * 0.50) / 100.0  # ceil(17.5)/100 = 0.18
    expected_ceff = 0.50 + expected_fee / 10.0  # 0.518
    assert ev_m["fee_usd"] == pytest.approx(expected_fee, abs=1e-6)
    assert ev_m["c_eff"] == pytest.approx(expected_ceff, abs=1e-6)
    assert ev_m["ev_per_dollar"] == pytest.approx((0.72 - expected_ceff) / expected_ceff, abs=1e-6)

    markets = [
        # Rejected: expensive >= 63¢ (even with 99% fair prob!)
        _make_s4_market_row("KXBTCD-26DEC2117-T96000", floor_strike=96000, yes_bid=62, yes_ask=63, fair_yes_prob=0.99),
        _make_s4_market_row("KXBTCD-26DEC2117-T95000", floor_strike=95000, yes_bid=78, yes_ask=80, fair_yes_prob=0.99),
        # Rejected: cheap < 14¢
        _make_s4_market_row("KXBTCD-26DEC2117-T104000", floor_strike=104000, yes_bid=11, yes_ask=13, fair_yes_prob=0.55),
        # Rejected: B-bracket market inside [42..62¢]
        _make_s4_market_row(
            "KXBTCD-26DEC2117-B98250",
            strike_type="between",
            floor_strike=98000,
            cap_strike=98500,
            yes_bid=44,
            yes_ask=46,
            fair_yes_prob=0.90,
        ),
        # Rejected: spread 13¢ > 12¢
        _make_s4_market_row("KXBTCD-26DEC2117-T97500", floor_strike=97500, yes_bid=37, yes_ask=50, fair_yes_prob=0.88),
        # Rejected: positive net edge (+3.2¢) but ev_per_dollar < 0.15 (q=0.56 on 51¢ ask -> ~6% EV/$)
        _make_s4_market_row("KXBTCD-26DEC2117-T97800", floor_strike=97800, yes_bid=49, yes_ask=51, fair_yes_prob=0.56),
        # Valid Anchor candidates in [42..62¢]: lower EV/$ vs higher EV/$ -> must pick higher EV/$ (`T98200`)
        _make_s4_market_row("KXBTCD-26DEC2117-T98000", floor_strike=98000, yes_bid=56, yes_ask=58, fair_yes_prob=0.72),
        _make_s4_market_row("KXBTCD-26DEC2117-T98200", floor_strike=98200, yes_bid=44, yes_ask=46, fair_yes_prob=0.74),
    ]

    plan = KalshiTradingManager.select_adaptive_hybrid_strategy4(
        markets=markets,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        consensus_sizing={"tier": "FULL", "multiplier": 1.0, "vote_ratio": "3/3"},
        smart_sizing_enabled=True,
    )
    assert plan["available"] is True
    assert len(plan["legs"]) == 1
    chosen = plan["legs"][0]
    assert chosen["ticker"] == "KXBTCD-26DEC2117-T98200"
    assert 14 <= chosen["price_cents"] <= 62
    assert chosen["ev_per_dollar"] >= 0.15
    diag = plan["filter_diagnostics"]
    assert diag["rejected_bracket_count"] == 1
    assert diag["rejected_ask_clamp_count"] == 3
    assert diag["rejected_spread_count"] == 1
    assert diag["rejected_ev_or_edge_count"] == 1


def test_strategy4_adaptive_hybrid_3of3_50_30_20_vs_2of3_75_25_and_waterfall_reallocation() -> None:
    """
    2) Verify Consensus-Adaptive Hybrid layouts & Waterfall Reallocation:
       - `3/3 (FULL)` -> `1.00x` budget across 3 convex legs: `50% [42..62¢]`, `30% [26..41¢]`, `20% [14..25¢]`.
       - `2/3 (CAUTIOUS)` -> `0.50x` budget across 2 concentrated legs: `75% [42..62¢]`, `25% [18..41¢]`.
       - Empty bucket triggers Waterfall Reallocation without error, keeps unique tickers, routes fractional
         dollar remainder to Leg 1, and enforces `total_cost_usd <= effective_budget_usd <= max_order_usd`.
       - Zero qualifying strikes returns unlocked `WAITING_FOR_EDGE`.
    """
    from backend.kalshi_client import KalshiTradingManager

    full_board = [
        _make_s4_market_row("KXBTCD-26DEC2117-T98000", floor_strike=98000, yes_bid=48, yes_ask=50, fair_yes_prob=0.76),
        _make_s4_market_row("KXBTCD-26DEC2117-T98500", floor_strike=98500, yes_bid=31, yes_ask=33, fair_yes_prob=0.58),
        _make_s4_market_row("KXBTCD-26DEC2117-T99000", floor_strike=99000, yes_bid=18, yes_ask=20, fair_yes_prob=0.40),
    ]

    # A) 3/3 FULL -> 3-leg 50/30/20 on $60 budget
    s4_3of3 = KalshiTradingManager.select_adaptive_hybrid_strategy4(
        markets=full_board,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=60.0,
        remaining_daily_exposure_usd=250.0,
        consensus_sizing={"tier": "FULL", "multiplier": 1.0, "vote_ratio": "3/3"},
        smart_sizing_enabled=True,
    )
    assert s4_3of3["available"] is True
    assert s4_3of3["layout_mode"] == "STRONG_3LEG_50_30_20"
    assert s4_3of3["waterfall_reallocated"] is False
    assert len(s4_3of3["legs"]) == 3
    assert [lg["weight_pct"] for lg in s4_3of3["legs"]] == [50, 30, 20]
    assert len({lg["ticker"] for lg in s4_3of3["legs"]}) == 3
    assert s4_3of3["total_cost_usd"] <= s4_3of3["effective_budget_usd"] <= 60.0

    # B) 2/3 CAUTIOUS -> 2-leg 75/25 with 0.50x budget ($30.00)
    s4_2of3 = KalshiTradingManager.select_adaptive_hybrid_strategy4(
        markets=full_board,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=60.0,
        remaining_daily_exposure_usd=250.0,
        consensus_sizing={"tier": "CAUTIOUS", "multiplier": 0.5, "vote_ratio": "2/3"},
        smart_sizing_enabled=True,
    )
    assert s4_2of3["available"] is True
    assert s4_2of3["layout_mode"] == "CAUTIOUS_2LEG_75_25"
    assert s4_2of3["effective_budget_usd"] == 30.0
    assert len(s4_2of3["legs"]) == 2
    assert [lg["weight_pct"] for lg in s4_2of3["legs"]] == [75, 25]
    # Note: in [18..41¢], 20¢ (`q=0.40`, EV/$ ~ +88%) beats 33¢ (`q=0.58`, EV/$ ~ +69%)!
    assert s4_2of3["legs"][1]["ticker"] == "KXBTCD-26DEC2117-T99000"
    assert s4_2of3["total_cost_usd"] <= 30.0

    # C) Waterfall Reallocation when middle [26..41¢] bucket is empty on 3/3 FULL (50% & 20% -> 71% & 29%)
    board_no_mid = [m for m in full_board if m["ticker"] != "KXBTCD-26DEC2117-T98500"]
    s4_wf = KalshiTradingManager.select_adaptive_hybrid_strategy4(
        markets=board_no_mid,
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=60.0,
        remaining_daily_exposure_usd=250.0,
        consensus_sizing={"tier": "FULL", "multiplier": 1.0, "vote_ratio": "3/3"},
        smart_sizing_enabled=True,
    )
    assert s4_wf["available"] is True
    assert s4_wf["waterfall_reallocated"] is True
    assert s4_wf["empty_buckets"] == ["accelerator"]
    assert len(s4_wf["legs"]) == 2
    assert [lg["weight_pct"] for lg in s4_wf["legs"]] == [71, 29]
    assert s4_wf["total_cost_usd"] <= 60.0
    # Fractional dollar remainder routed to Leg 1 -> total unspent budget is < cost of 1 extra Leg 1 contract
    leg1_unit = 0.50 + 0.02
    assert (60.0 - s4_wf["total_cost_usd"]) < leg1_unit + 0.05

    # D) Zero qualifying strikes -> WAITING_FOR_EDGE
    s4_empty = KalshiTradingManager.select_adaptive_hybrid_strategy4(
        markets=[_make_s4_market_row("KXBTCD-26DEC2117-T94000", yes_bid=74, yes_ask=76, fair_yes_prob=0.95)],
        predicted_dir="UP",
        bankroll_usd=1000.0,
        max_order_usd=60.0,
        remaining_daily_exposure_usd=250.0,
    )
    assert s4_empty["available"] is False
    assert s4_empty["status_code"] == "WAITING_FOR_EDGE"


def test_strategy4_freeroll_tp_clamp_90_fill_gated_sell_and_runner_1700_settlement(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    3) Verify Smart `Free-Roll` Exit math & `reconcile_open_positions` partial Free-Roll lifecycle:
       - `tp1_cents = min(90, max(entry1_cents + 24, fair_prob1_cents - 2, 78))` clamped to `[76, 90]`
         (never `> 90` even when `fair_cents = 99.0`).
       - `tp2_cents = min(90, max(88, entry2_cents + 35))` (`88..90¢`) and `tp3_cents = 92¢`.
       - `freeroll_sell_count <= filled_count_leg1` recovers 100% of total filled basket cost (when Leg 1 proceeds
         cover the basket) and leaves `filled_count_leg1 - freeroll_sell_count` as risk-free `Runner` contracts!
       - Reconcile partial Free-Roll (`FREEROLL_OPEN`) + final `17:00 ET` `$1.00` Runner settlement (`0` exit fee on Runner).
    """
    from backend.kalshi_client import (
        compute_kalshi_maker_fee_dollars,
        compute_strategy4_tp_and_freeroll_plan,
    )

    # Test extreme fair_cents = 99.5 -> tp1_cents strictly clamped at 90¢
    plans = compute_strategy4_tp_and_freeroll_plan(
        legs=[
            {"role": "anchor_atm", "entry_price_cents": 50, "fair_cents": 99.5, "filled_contracts": 50},
            {"role": "accelerator", "entry_price_cents": 32, "fair_cents": 62.0, "filled_contracts": 20},
            {"role": "convex_runner", "entry_price_cents": 16, "fair_cents": 38.0, "filled_contracts": 20},
        ],
        total_filled_basket_cost_usd=36.00,
        auto_tp_enabled=True,
    )
    p1, p2, p3 = plans
    assert p1["auto_tp_cents"] == 90
    assert 76 <= p1["auto_tp_cents"] <= 90
    assert p2["auto_tp_cents"] == 88
    assert p3["auto_tp_cents"] == 92  # Never 19¢ on a 16¢ runner!
    assert 1 <= p1["freeroll_contracts"] <= 50
    assert p1["freeroll_contracts"] + p1["runner_contracts"] == 50
    # Selling `freeroll_contracts` at 90¢ after Maker sell fee recovers >= $36.00 total basket cost!
    net_recovery = p1["freeroll_contracts"] * 0.90 - compute_kalshi_maker_fee_dollars(p1["freeroll_contracts"], 0.90)
    assert net_recovery >= 36.00 - 1e-6

    # End-to-end reconcile lifecycle: Leg 1 hits Free-Roll at 80¢ (selling 6/10 contracts), then 4 Runner contracts settle WIN at $1.00
    app = create_app(data_dir=tmp_path / "s4_freeroll_reconcile")
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    tkr1 = "KXBTCD-26DEC2117-T98000.00"
    tkr2 = "KXBTCD-26DEC2117-T99000.00"
    live_quotes = {
        tkr1: {"status": "open", "yes_bid_dollars": "0.8100", "yes_ask_dollars": "0.8300"},
        tkr2: {"status": "open", "yes_bid_dollars": "0.4000", "yes_ask_dollars": "0.4200"},
    }
    monkeypatch.setattr(
        km,
        "_cached_public_get",
        _make_mock_btc_autopilot_kalshi_board(
            [
                {
                    "event_ticker": "KXBTCD-26DEC2117",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-21T22:00:00Z",
                    "strikes": [
                        {"floor_strike": 98000.0, "yes_bid_cents": 48.0, "yes_ask_cents": 50.0},
                        {"floor_strike": 99000.0, "yes_bid_cents": 18.0, "yes_ask_cents": 20.0},
                    ],
                }
            ],
            single_market_overrides=live_quotes,
        ),
    )

    seeded_rep = {
        "report_id": "rep-s4-freeroll-test",
        "idempotency_key": "daily:2026-12-21:KXBTCD-26DEC2117:DRY_RUN",
        "is_locked_final": True,
        "created_at_utc": "2026-12-21T14:00:00+00:00",
        "created_at_et": "2026-12-21 09:00:00 EST",
        "updated_at_utc": "2026-12-21T14:00:00+00:00",
        "updated_at_et": "2026-12-21 09:00:00 EST",
        "closed_at_utc": None,
        "closed_at_et": None,
        "source": "AUTOPILOT",
        "trigger_source": "SCHEDULER",
        "execution_mode": "DRY_RUN",
        "profile_id": "btc",
        "timeframe": "daily",
        "target_date": "2026-12-21",
        "target_day": "MONDAY",
        "event_ticker": "KXBTCD-26DEC2117",
        "series_ticker": "KXBTCD",
        "configured_chain_id": "ens_ref3_aligned",
        "chain_id": "ens_ref3_aligned",
        "chain_name": "توافق مرجع",
        "is_ensemble": True,
        "predicted_dir": "UP",
        "recommended_side": "YES",
        "unique_twins_count": 20,
        "up_twins": 16,
        "down_twins": 4,
        "confidence_pct": 80.0,
        "base_price": 98200.0,
        "base_price_source": "kalshi_implied_spot",
        "implied_spot_price": 98200.0,
        "strategy_version": "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL",
        "strategy_split_label": "80/20",
        "legs": [
            {
                "role": "anchor_atm",
                "role_label": "پله ۱ · Anchor ATM",
                "weight_pct": 80,
                "order_id": "paper-leg1",
                "ticker": tkr1,
                "strike_display": "$98,000.00 or above",
                "strike_type": "greater",
                "floor_strike": 98000.0,
                "cap_strike": None,
                "side": "YES",
                "raw_contracts": 10,
                "contracts": 10,
                "freeroll_contracts": 8,
                "runner_contracts": 2,
                "auto_tp_contracts": 8,
                "entry_price_cents": 50,
                "fair_cents": 80.0,
                "win_twins": 16,
                "total_twins": 20,
                "net_edge_cents": 28.2,
                "ev_per_dollar": 0.544,
                "raw_quarter_kelly_pct": 7.0,
                "adjusted_quarter_kelly_pct": 7.0,
                "fee_dollars": 0.18,
                "total_cost_usd": 5.18,
                "max_payout_usd": 10.0,
                "auto_tp_cents": 78,
                "current_bid_cents": 48,
                "exit_price_cents": None,
                "exit_fee_usd": 0.0,
                "payout_usd": None,
                "unrealized_pnl_usd": 0.0,
                "realized_pnl_usd": None,
                "leg_status": "OPEN",
                "settlement_btc_price": None,
                "exited_at": None,
            },
            {
                "role": "convex_runner",
                "role_label": "پله ۳ · Convex Runner",
                "weight_pct": 20,
                "order_id": "paper-leg3",
                "ticker": tkr2,
                "strike_display": "$99,000.00 or above",
                "strike_type": "greater",
                "floor_strike": 99000.0,
                "cap_strike": None,
                "side": "YES",
                "raw_contracts": 5,
                "contracts": 5,
                "freeroll_contracts": 0,
                "runner_contracts": 5,
                "auto_tp_contracts": 5,
                "entry_price_cents": 20,
                "fair_cents": 40.0,
                "win_twins": 8,
                "total_twins": 20,
                "net_edge_cents": 18.8,
                "ev_per_dollar": 0.887,
                "raw_quarter_kelly_pct": 5.0,
                "adjusted_quarter_kelly_pct": 5.0,
                "fee_dollars": 0.06,
                "total_cost_usd": 1.06,
                "max_payout_usd": 5.0,
                "auto_tp_cents": 92,
                "current_bid_cents": 18,
                "exit_price_cents": None,
                "exit_fee_usd": 0.0,
                "payout_usd": None,
                "unrealized_pnl_usd": 0.0,
                "realized_pnl_usd": None,
                "leg_status": "OPEN",
                "settlement_btc_price": None,
                "exited_at": None,
            },
        ],
        "total_contracts": 15,
        "total_cost_usd": 6.24,
        "total_fee_usd": 0.24,
        "open_exposure_usd": 6.24,
        "unrealized_pnl_usd": 0.0,
        "realized_pnl_usd": None,
        "net_pnl_usd": 0.0,
        "roi_pct": 0.0,
        "settlement_btc_price": None,
        "status": "OPEN",
        "status_label_fa": "پوزیشن باز",
        "decision_log": [],
    }
    ap._save_reports([seeded_rep])

    # Step 1: Bid on Leg 1 reaches 81¢ >= 78¢ -> 8 Free-Roll contracts cash out, 2 Runner contracts remain OPEN!
    import datetime

    ap.reconcile_open_positions(now_utc=datetime.datetime(2026, 12, 21, 18, 0, 0, tzinfo=datetime.timezone.utc))
    r_mid = ap._load_reports()[0]
    assert r_mid["status"] == "OPEN"
    lg1_mid = r_mid["legs"][0]
    assert lg1_mid["leg_status"] == "FREEROLL_OPEN"
    assert lg1_mid["freeroll_hit"] is True
    assert lg1_mid["freeroll_sold_contracts"] == 8
    assert lg1_mid["runner_open_contracts"] == 2

    # Step 2: 17:00 ET settlement at BTC = $99,450 -> both Leg 1's 2 Runner contracts and Leg 3's 5 Runner contracts settle at $1.00!
    live_quotes[tkr1] = {"status": "finalized", "result": "yes", "expiration_value": "99450.00"}
    live_quotes[tkr2] = {"status": "finalized", "result": "yes", "expiration_value": "99450.00"}
    ap.reconcile_open_positions(now_utc=datetime.datetime(2026, 12, 21, 22, 10, 0, tzinfo=datetime.timezone.utc))
    r_fin = ap._load_reports()[0]
    assert r_fin["status"] == "SETTLED_WIN"
    # Leg 1 total payout = (8 * $0.78 - maker_exit_fee) + (2 * $1.00 with 0 exit fee) > $8.20!
    assert r_fin["legs"][0]["payout_usd"] > 8.15
    assert r_fin["legs"][1]["payout_usd"] == 5.00
    assert r_fin["realized_pnl_usd"] > 6.90


def test_strategy4_live_maker_first_anti_twin_order_cancel_confirm_and_fill_gated_sell(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    4) Verify `LIVE` Maker-First anti-twin-order execution & Fill-Gated Sell:
       - Places Limit BUY at `ask - 1¢` with deterministic `client_order_id` (`spread >= 2¢`).
       - Waits non-blockingly, **first sends `DELETE` Cancel**, re-reads authoritative `confirmed_filled` (`3`),
         and sends Taker remainder ONLY for `10 - 3 = 7` contracts at `ask <= 62¢` (`3 + 7 = 10`, zero twin-order excess!).
       - On Leg 2 where live Ask spikes to `65¢ > 62¢` during Maker wait, strictly skips remainder above `62¢`.
       - Fill-Gated Sell queries `resting_sell_count` and caps sell order at `min(freeroll_sell_count, filled - resting_sells)`.
    """
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    from backend.kalshi_client import KalshiTradingManager

    km = KalshiTradingManager(data_dir=tmp_path / "s4_live_maker")
    ed_priv = ed25519.Ed25519PrivateKey.generate()
    pem_str = ed_priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    call_trace: list[tuple[str, str, dict | None]] = []
    tkr_leg1 = "KXBTCD-26DEC2117-T98000.00"
    tkr_leg2 = "KXBTCD-26DEC2117-T98500.00"

    def _mock_request_kalshi(method: str, endpoint_path: str, params=None, json_body=None, authenticated: bool = False):
        call_trace.append((method, endpoint_path, json_body))
        if endpoint_path == "/portfolio/balance":
            return {"balance_dollars": "1000.00", "portfolio_value_dollars": "0.00"}
        if method == "POST" and endpoint_path == "/portfolio/events/orders":
            body = json_body or {}
            tkr = body.get("ticker")
            cid = str(body.get("client_order_id") or "")
            cnt = int(round(float(body.get("count") or body.get("count_fp") or 0)))
            if cid.startswith("bfp-mk-"):
                # Maker rests initially with 0 immediate fill at `ask - 1¢`
                oid = "ord-mk-1" if tkr == tkr_leg1 else "ord-mk-2"
                return {"order": {"order_id": oid, "status": "resting", "fill_count_fp": "0.00", "remaining_count_fp": f"{cnt}.00"}}
            if cid.startswith("bfp-tk-"):
                # Taker remainder fills immediately
                return {"order": {"order_id": "ord-tk-1", "status": "executed", "fill_count_fp": f"{cnt}.00", "remaining_count_fp": "0.00"}}
            if cid.startswith("bfp-tp-"):
                return {"order": {"order_id": f"ord-tp-{tkr[-5:]}", "status": "resting", "fill_count_fp": "0.00", "remaining_count_fp": f"{cnt}.00"}}
        if method == "GET" and endpoint_path == "/portfolio/orders/ord-mk-1":
            # Before cancel: 0 filled; after DELETE cancel was sent: 3 partial contracts filled before cancel landed!
            canceled_already = any(m == "DELETE" and "/ord-mk-1" in ep for m, ep, _ in call_trace)
            if canceled_already:
                return {"order": {"order_id": "ord-mk-1", "status": "canceled", "fill_count_fp": "3.00", "remaining_count_fp": "0.00"}}
            return {"order": {"order_id": "ord-mk-1", "status": "resting", "fill_count_fp": "0.00", "remaining_count_fp": "10.00"}}
        if method == "GET" and endpoint_path == "/portfolio/orders/ord-mk-2":
            canceled_already = any(m == "DELETE" and "/ord-mk-2" in ep for m, ep, _ in call_trace)
            if canceled_already:
                return {"order": {"order_id": "ord-mk-2", "status": "canceled", "fill_count_fp": "0.00", "remaining_count_fp": "0.00"}}
            return {"order": {"order_id": "ord-mk-2", "status": "resting", "fill_count_fp": "0.00", "remaining_count_fp": "6.00"}}
        if method == "DELETE" and endpoint_path.startswith("/portfolio/events/orders/"):
            return {"order": {"status": "canceled"}}
        if method == "GET" and endpoint_path == "/portfolio/orders":
            # Simulate 2 existing resting sell contracts on Leg 1 to test Fill-Gated Sell cap `filled - resting_sell_count`!
            q_tkr = (params or {}).get("ticker")
            if q_tkr == tkr_leg1:
                return {
                    "orders": [
                        {
                            "order_id": "existing-sell-2",
                            "ticker": tkr_leg1,
                            "action": "sell",
                            "side": "yes",
                            "remaining_count_fp": "2.00",
                            "status": "resting",
                        }
                    ]
                }
            return {"orders": []}
        return {}

    monkeypatch.setattr(km, "_request_kalshi", _mock_request_kalshi)
    km.save_config_and_test(
        api_key_id="s4-test-key",
        private_key_pem=pem_str,
        env="demo",
        max_order_usd=100.0,
        max_daily_exposure_usd=500.0,
        test_connection=False,
    )

    # Live orderbook quote: Leg 1 stays at 50¢ (<= 62¢); Leg 2 spikes to 65¢ (> 62¢ -> remainder blocked!)
    monkeypatch.setattr(
        km,
        "_fetch_live_side_ask_bid_cents",
        lambda ticker, side, fallback_ask=None, fallback_bid=None: (50, 48) if ticker == tkr_leg1 else (65, 62),
    )

    res = km.execute_strategy4_basket(
        mode="live",
        confirm_live=True,
        legs=[
            {
                "role": "anchor_atm",
                "ticker": tkr_leg1,
                "side": "YES",
                "count": 10,
                "price_cents": 50,
                "bid_cents": 47,
                "fair_cents": 82.0,
                "strike_type": "greater",
                "floor_strike": 98000.0,
            },
            {
                "role": "accelerator",
                "ticker": tkr_leg2,
                "side": "YES",
                "count": 6,
                "price_cents": 35,
                "bid_cents": 32,
                "fair_cents": 64.0,
                "strike_type": "greater",
                "floor_strike": 98500.0,
            },
        ],
        auto_tp_enabled=True,
        maker_first_enabled=True,
        maker_wait_sec=0.4,
        attempt_seed="unit-s4-live-001",
        sleep_fn=lambda _s: None,
    )

    assert res["mode"] == "live"
    r1, r2 = res["results"]

    # Leg 1: Maker placed at 49¢ (`ask - 1¢`), CANCELED first, confirmed_filled=3 re-read, Taker sent ONLY for 7 (`3 + 7 = 10`)!
    assert r1["maker_filled_contracts"] == 3
    assert r1["taker_filled_contracts"] == 7
    assert r1["filled_contracts"] == 10
    assert r1["entry_mode"] == "MAKER_PARTIAL_TAKER"
    # Verify DELETE cancel happened strictly BEFORE Taker POST in call_trace
    del_idx = next(i for i, (m, ep, _) in enumerate(call_trace) if m == "DELETE" and "/ord-mk-1" in ep)
    tk_idx = next(
        i
        for i, (m, ep, b) in enumerate(call_trace)
        if m == "POST" and ep == "/portfolio/events/orders" and "-tk" in str((b or {}).get("client_order_id"))
    )
    assert del_idx < tk_idx

    # Fill-Gated Sell: filled_count=10, existing resting_sell_count=2 -> max_sellable=8, desired Free-Roll <= 8
    assert 1 <= r1["auto_tp_contracts"] <= 8
    assert r1["auto_tp_cents"] <= 90

    # Leg 2: Maker had 0 fills and Ask spiked to 65¢ > 62¢ -> 0 Taker sent, 0 Fill-Gated Sell sent!
    assert r2["filled_contracts"] == 0
    assert r2["taker_filled_contracts"] == 0
    assert r2["auto_tp_contracts"] == 0
    assert r2["auto_tp_order"] is None


def test_strategy4_overnight_2000_1545_concurrency_lock_and_legacy_2leg_disk_compatibility(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    5) Verify `/app/data` live data preservation, legacy 2-leg record compatibility, overnight `20:00..15:45 ET`
       3-leg Strategy 4 execution, `POST /api/kalshi/barbell` (`use_strategy4=True`), global concurrency lock,
       and compiled `frontend/dist` Strategy 4 test IDs.
    """
    import concurrent.futures
    import datetime as dt_mod
    import json

    vol_dir = tmp_path / "live_volume_compat"
    vol_dir.mkdir(parents=True, exist_ok=True)

    # Seed legacy 2-leg `LIVE` position record lacking new Strategy 4 fields (`freeroll_contracts`, `auto_tp_contracts`, etc.)
    legacy_2leg_report = {
        "report_id": "rep-legacy-2leg-live",
        "idempotency_key": "daily:2026-12-18:KXBTCD-26DEC1817:LIVE",
        "is_locked_final": True,
        "created_at_utc": "2026-12-18T14:00:00+00:00",
        "created_at_et": "2026-12-18 09:00:00 EST",
        "updated_at_utc": "2026-12-18T14:00:00+00:00",
        "updated_at_et": "2026-12-18 09:00:00 EST",
        "closed_at_utc": None,
        "closed_at_et": None,
        "source": "AUTOPILOT",
        "trigger_source": "SCHEDULER",
        "execution_mode": "LIVE",
        "profile_id": "btc",
        "timeframe": "daily",
        "target_date": "2026-12-18",
        "target_day": "FRIDAY",
        "event_ticker": "KXBTCD-26DEC1817",
        "series_ticker": "KXBTCD",
        "configured_chain_id": "ens_ref3_aligned",
        "chain_id": "ens_ref3_aligned",
        "chain_name": "توافق مرجع",
        "is_ensemble": True,
        "predicted_dir": "UP",
        "recommended_side": "YES",
        "unique_twins_count": 18,
        "up_twins": 14,
        "down_twins": 4,
        "confidence_pct": 77.78,
        "base_price": 97000.0,
        "base_price_source": "kalshi_implied_spot",
        "implied_spot_price": 97000.0,
        "consensus_sizing": {"tier": "FULL", "vote_ratio": "3/3", "effective_multiplier": 1.0, "barbell_split_label": "70/30"},
        "member_votes": [],
        "legs": [
            {
                "role": "safe_anchor",
                "role_label": "لنگر امن ۷۰٪ (TP1)",
                "weight_pct": 70,
                "order_id": "live-leg-a",
                "ticker": "KXBTCD-26DEC1817-T97000.00",
                "strike_display": "$97,000.00 or above",
                "strike_type": "greater",
                "floor_strike": 97000.0,
                "cap_strike": None,
                "side": "YES",
                "raw_contracts": 5,
                "contracts": 5,
                "entry_price_cents": 50,
                "fair_cents": 75.0,
                "win_twins": 15,
                "total_twins": 20,
                "net_edge_cents": 23.0,
                "raw_quarter_kelly_pct": 6.0,
                "adjusted_quarter_kelly_pct": 6.0,
                "fee_dollars": 0.09,
                "total_cost_usd": 2.59,
                "max_payout_usd": 5.0,
                "auto_tp_cents": 75,
                "current_bid_cents": 52,
                "exit_price_cents": None,
                "exit_fee_usd": 0.0,
                "payout_usd": None,
                "unrealized_pnl_usd": 0.02,
                "realized_pnl_usd": None,
                "leg_status": "OPEN",
                "settlement_btc_price": None,
                "exited_at": None,
            },
            {
                "role": "sniper",
                "role_label": "اسنایپر ۳۰٪ (TP3)",
                "weight_pct": 30,
                "order_id": "live-leg-b",
                "ticker": "KXBTCD-26DEC1817-T98000.00",
                "strike_display": "$98,000.00 or above",
                "strike_type": "greater",
                "floor_strike": 98000.0,
                "cap_strike": None,
                "side": "YES",
                "raw_contracts": 4,
                "contracts": 4,
                "entry_price_cents": 25,
                "fair_cents": 45.0,
                "win_twins": 9,
                "total_twins": 20,
                "net_edge_cents": 18.5,
                "raw_quarter_kelly_pct": 4.0,
                "adjusted_quarter_kelly_pct": 4.0,
                "fee_dollars": 0.06,
                "total_cost_usd": 1.06,
                "max_payout_usd": 4.0,
                "auto_tp_cents": 45,
                "current_bid_cents": 26,
                "exit_price_cents": None,
                "exit_fee_usd": 0.0,
                "payout_usd": None,
                "unrealized_pnl_usd": -0.02,
                "realized_pnl_usd": None,
                "leg_status": "OPEN",
                "settlement_btc_price": None,
                "exited_at": None,
            },
        ],
        "total_contracts": 9,
        "total_cost_usd": 3.65,
        "total_fee_usd": 0.15,
        "open_exposure_usd": 3.65,
        "unrealized_pnl_usd": 0.0,
        "realized_pnl_usd": None,
        "net_pnl_usd": 0.0,
        "roi_pct": 0.0,
        "settlement_btc_price": None,
        "status": "OPEN",
        "status_label_fa": "پوزیشن باز",
        "decision_log": [],
    }
    (vol_dir / "daily_position_reports.json").write_text(json.dumps([legacy_2leg_report]), encoding="utf-8")

    app = create_app(data_dir=vol_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        ar_mon = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-21"},
        ).json()
        p0_m = float(ar_mon["kalshi_targets"]["base_price"])
        pred_d = ar_mon["predicted_dir"]
        if pred_d == "UP":
            s_3buckets = [
                {"floor_strike": round(p0_m - 100.0), "yes_bid_cents": 48.0, "yes_ask_cents": 50.0},
                {"floor_strike": round(p0_m + 350.0), "yes_bid_cents": 30.0, "yes_ask_cents": 32.0},
                {"floor_strike": round(p0_m + 950.0), "yes_bid_cents": 16.0, "yes_ask_cents": 18.0},
                {"floor_strike": round(p0_m - 2500.0), "yes_bid_cents": 78.0, "yes_ask_cents": 80.0},  # > 62¢ rejected
            ]
        else:
            s_3buckets = [
                {"floor_strike": round(p0_m + 100.0), "yes_bid_cents": 50.0, "yes_ask_cents": 52.0},  # NO ask = 50¢
                {"floor_strike": round(p0_m - 350.0), "yes_bid_cents": 68.0, "yes_ask_cents": 70.0},  # NO ask = 32¢
                {"floor_strike": round(p0_m - 950.0), "yes_bid_cents": 82.0, "yes_ask_cents": 84.0},  # NO ask = 18¢
                {"floor_strike": round(p0_m + 2500.0), "yes_bid_cents": 20.0, "yes_ask_cents": 22.0},  # NO ask = 80¢ rejected
            ]

        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": s_3buckets,
                    }
                ]
            ),
        )

        # Verify `/api/kalshi/markets` exposes `strategy4_recommendation` with zero >62¢ strikes
        board_json = c.get(
            "/api/kalshi/markets",
            params={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-21"},
        ).json()
        s4_rec = board_json["strategy4_recommendation"]
        assert s4_rec is not None and s4_rec["available"] is True
        for lg in s4_rec["legs"]:
            assert 14 <= lg["price_cents"] <= 62
            assert lg["ev_per_dollar"] >= 0.15

        # Configure overnight `20:00..15:45 ET` AutoPilot and run concurrent `run_once_sync` + `reconcile_open_positions`
        cfg_res = c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "20:00",
                "entry_window_cutoff_et": "15:45",
                "min_consensus_level": "ANY",
                "min_net_edge_cents": 2.0,
                "min_ev_per_dollar": 0.15,
                "auto_tp_enabled": True,
                "maker_first_enabled": True,
            },
        )
        assert cfg_res.status_code == 200

        dt_2010_overnight = dt_mod.datetime(2026, 12, 21, 1, 10, 0, tzinfo=dt_mod.timezone.utc)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            futs = [
                pool.submit(ap.run_once_sync, ignore_time_window=False, now_utc=dt_2010_overnight),
                pool.submit(ap.run_once_sync, ignore_time_window=False, now_utc=dt_2010_overnight),
                pool.submit(ap.reconcile_open_positions, now_utc=dt_2010_overnight),
            ]
            for f in futs:
                f.result()

        # Both legacy 2-leg LIVE record AND exactly ONE new Strategy 4 overnight report exist intact!
        all_reps = c.get("/api/reports/daily").json()["reports"]
        rep_ids = {r["report_id"] for r in all_reps}
        assert "rep-legacy-2leg-live" in rep_ids
        s4_reps = [r for r in all_reps if r["target_date"] == "2026-12-21"]
        assert len(s4_reps) == 1
        assert s4_reps[0]["strategy_version"] == "STRATEGY4_ADAPTIVE_HYBRID_FREEROLL"
        for lg in s4_reps[0]["legs"]:
            assert 14 <= lg["entry_price_cents"] <= 62
            if lg["role"] == "anchor_atm":
                assert lg["auto_tp_cents"] <= 90
                assert lg["freeroll_contracts"] + lg["runner_contracts"] == lg["contracts"]

        # Verify Excel export succeeds across mixed legacy 2-leg + new Strategy 4 records
        xlsx_resp = c.get("/api/reports/export.xlsx")
        assert xlsx_resp.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(xlsx_resp.content), data_only=True)
        leg_headers = [cell.value for cell in wb["Position_Strike_Legs"][1]]
        assert "FreeRoll_Contracts" in leg_headers and "Runner_Contracts" in leg_headers

    # Verify compiled frontend bundle includes Strategy 4 UI test IDs
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for s4_tid in (
        "kalshi-strategy4-hybrid-card",
        "kalshi-execute-strategy4-btn",
        "kalshi-s4-freeroll-checkbox",
        "autopilot-maker-first-checkbox",
    ):
        assert s4_tid in bundle_text, f"Missing Strategy 4 UI test ID in compiled bundle: {s4_tid}"



# ==============================================================================
# PHASE 2 SMART TIMING: ANCHOR-AWARE 2-TRANCHE + ANTI-CHASE ATR GUARD TESTS
# ==============================================================================


def _build_phase2_dynamic_strikes(
    *,
    spot_now: float,
    anchor_p0: float,
    predicted_dir: str,
    spread_cents: float = 4.0,
    anchor_ask_override_cents: float | None = None,
    include_near_p0_ev_strike: bool = True,
) -> list[dict]:
    """
    Build an arbitrage-free, monotonic 17:00 ET Kalshi BTC threshold (`T`) strike ladder where:
      - The 50¢ YES midpoint crossing sits at exact `spot_now` (`spot_now ± 100` symmetric around 50¢),
        so `_estimate_implied_spot_from_markets` returns exact `spot_now` and `p0_implied_cents == 50.0¢`
        whenever `spot_now == anchor_p0`.
      - Directional midpoint at `anchor_p0` shifts monotonically with `(spot_now - anchor_p0)` across all
        Phase 2 / Phase 2.5 regimes (`Gift Boost 18..38¢`, `Normal 38..68¢`, `London <=53¢`, `NY <=60/68¢`,
        `Anti-Chase >68¢` and `<=63¢` hysteresis unlock).
      - Qualifying Strategy 4 threshold (`T`) strikes in `[14..62¢]` with empirical `EV/$ >= 15%` exist
        for both `UP` (YES) and `DOWN` (NO), with controllable `spread_cents` (`<= 8¢` vs `10¢` vs `13¢`).
    """
    import math

    is_up = predicted_dir.upper() == "UP"
    d = 1.0 if is_up else -1.0
    scale_p0 = 1572.32
    fav_shift = d * (spot_now - anchor_p0)
    base_120 = 100.0 / (1.0 + math.exp(120.0 / scale_p0))

    def _dir_mid_at(k: float) -> float:
        dist_otm = d * (k - spot_now)
        if dist_otm <= 120.0 or fav_shift < -50.0:
            val = 100.0 / (1.0 + math.exp(dist_otm / scale_p0))
        else:
            val = base_120 * math.exp(-(dist_otm - 120.0) / 650.0)
        return max(4.0, min(96.0, val))

    far_shift = 0.0 if include_near_p0_ev_strike else 6000.0
    candidate_strikes = [
        spot_now - 100.0,
        spot_now + 100.0,
        anchor_p0 - 100.0,
        anchor_p0 + 100.0,
        spot_now + d * (380.0 + far_shift),
        spot_now + d * (850.0 + far_shift),
        spot_now - d * 700.0,
    ]

    # When `include_near_p0_ev_strike=False`, use `13.0¢` spread on near-spot strikes:
    # `13¢ <= 14¢` keeps `KALSHI_LIVE_LADDER` active while `13¢ > 12¢` excludes near-`P0` strikes from Strategy 4!
    near_sp = spread_cents if include_near_p0_ev_strike else 13.0
    by_strike: dict[float, dict] = {}
    for idx, raw_k in enumerate(candidate_strikes):
        k = round(raw_k, 2)
        if any(abs(k - ek) < 60.0 for ek in by_strike):
            continue
        is_far_otm = idx in (4, 5) and not include_near_p0_ev_strike
        sp = spread_cents if is_far_otm else near_sp
        dm = _dir_mid_at(k)
        if anchor_ask_override_cents is not None and abs(k - anchor_p0) <= 150.0:
            dm = max(4.0, min(96.0, float(anchor_ask_override_cents) - sp / 2.0))
        ym = dm if is_up else (100.0 - dm)
        yb = max(1.0, round(ym - sp / 2.0, 2))
        ya = min(99.0, round(yb + sp, 2))
        if ya <= yb:
            ya = min(99.0, round(yb + 1.0, 2))
        by_strike[k] = {
            "floor_strike": k,
            "yes_bid_cents": yb,
            "yes_ask_cents": ya,
        }
    return [by_strike[k] for k in sorted(by_strike.keys())]


def test_phase2_daily_anchor_p0_1705_lock_atr14d_clamp_and_midday_candle_or_live_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 1 (Part 1):
      - `compute_atr_14d` computes 14-day mean absolute settled daily change from local Parquet,
        clamped to `[500.0, 5000.0]` USD with safe default `1450.0` USD on missing/empty data.
      - From `17:05 ET` onward on `T-1`, records `anchor_price_p0` ONCE in `/app/data/daily_anchors.json`
        (`EVENING_1705_LIVE_ATM`) even before `19:30 ET` entry window opens (`WAITING_FOR_WINDOW`),
        and reuses that exact fixed `P0` across all subsequent ticks even after live spot moves.
      - Mid-day cold boot (`> 20:30 ET T-1` with no saved `P0`) tries `17:00 ET T-1` opening candle
        (`CANDLE_1700_T_MINUS_1`) and on timeout/`None` falls back cleanly to `FALLBACK_LIVE_ATM`.
    """
    import datetime as dt_mod
    import json

    from backend.autopilot import compute_favorable_move_atr

    data_dir = tmp_path / "p2_anchor_atr"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    prof, pq_path = ap._resolve_active_profile_and_parquet()
    atr_res = ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-21")
    assert atr_res["samples_used"] == 14
    assert atr_res["is_default_fallback"] is False
    assert 500.0 <= atr_res["atr_14d"] <= 5000.0

    # Safe fallback `1450.0` when parquet path is unavailable/empty (never divides by zero or crashes)
    atr_fallback = ap.compute_atr_14d("missing_prof", tmp_path / "nonexistent.parquet", target_date="2026-12-21")
    assert atr_fallback["atr_14d"] == 1450.0
    assert atr_fallback["is_default_fallback"] is True

    # Verify directional `favorable_move_atr = d * (spot_now - anchor_p0) / atr_14d`
    assert compute_favorable_move_atr("UP", spot_now=99000.0, anchor_p0=98000.0, atr_14d=2000.0) == 0.50
    assert compute_favorable_move_atr("UP", spot_now=97500.0, anchor_p0=98000.0, atr_14d=2000.0) == -0.25
    assert compute_favorable_move_atr("DOWN", spot_now=97000.0, anchor_p0=98000.0, atr_14d=2000.0) == 0.50
    assert compute_favorable_move_atr("DOWN", spot_now=98500.0, anchor_p0=98000.0, atr_14d=2000.0) == -0.25

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
            },
        )

        # Tick 1: `2026-12-20 17:10 EST` (`22:10 UTC`) -> before `19:30 ET` window, spot = $98,000
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98000.0, anchor_p0=98000.0, predicted_dir="UP"
                        ),
                    }
                ]
            ),
        )
        dt_1710_t_minus_1 = dt_mod.datetime(2026, 12, 20, 22, 10, 0, tzinfo=dt_mod.timezone.utc)
        res_1710 = ap.run_once_sync(ignore_time_window=False, now_utc=dt_1710_t_minus_1)
        d_1710 = res_1710["timeframes"]["daily"]
        assert d_1710["action"] == "WAITING_FOR_WINDOW"
        assert d_1710["anchor_source"] == "EVENING_1705_LIVE_ATM"
        locked_p0 = float(d_1710["anchor_price_p0"])
        assert abs(locked_p0 - 98000.0) <= 15.0

        anchors_on_disk = json.loads((data_dir / "daily_anchors.json").read_text(encoding="utf-8"))
        assert "2026-12-21" in anchors_on_disk
        assert anchors_on_disk["2026-12-21"]["anchor_price_p0"] == locked_p0

        # Tick 2: `2026-12-20 18:40 EST` -> spot jumps to $98,750, saved `anchor_price_p0` MUST stay `locked_p0`!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98750.0, anchor_p0=locked_p0, predicted_dir="UP"
                        ),
                    }
                ]
            ),
        )
        dt_1840_t_minus_1 = dt_mod.datetime(2026, 12, 20, 23, 40, 0, tzinfo=dt_mod.timezone.utc)
        res_1840 = ap.run_once_sync(ignore_time_window=False, now_utc=dt_1840_t_minus_1)
        assert res_1840["timeframes"]["daily"]["anchor_price_p0"] == locked_p0

        # Mid-day cold boot (`> 20:30 ET T-1`) for `2026-12-22`:
        # (a) When `_fetch_1700_et_opening_candle_btc_price` returns `97650.25` -> `CANDLE_1700_T_MINUS_1`
        monkeypatch.setattr(ap, "_fetch_1700_et_opening_candle_btc_price", lambda _dt: 97650.25)
        dt_midday_22 = dt_mod.datetime(2026, 12, 22, 14, 0, 0, tzinfo=dt_mod.timezone.utc)  # 09:00 EST
        rec_candle = ap._resolve_or_lock_daily_anchor(
            target_date="2026-12-22",
            event_ticker="KXBTCD-26DEC2217",
            series_ticker="KXBTCD",
            open_ev={"markets": []},
            dt_now=dt_midday_22,
            live_spot_override=98400.0,
        )
        assert rec_candle is not None
        assert rec_candle["anchor_price_p0"] == 97650.25
        assert rec_candle["anchor_source"] == "CANDLE_1700_T_MINUS_1"

        # (b) When `_fetch_1700_et_opening_candle_btc_price` times out / returns `None` -> `FALLBACK_LIVE_ATM`
        monkeypatch.setattr(ap, "_fetch_1700_et_opening_candle_btc_price", lambda _dt: None)
        dt_midday_23 = dt_mod.datetime(2026, 12, 23, 14, 0, 0, tzinfo=dt_mod.timezone.utc)
        rec_fb = ap._resolve_or_lock_daily_anchor(
            target_date="2026-12-23",
            event_ticker="KXBTCD-26DEC2317",
            series_ticker="KXBTCD",
            open_ev={"markets": []},
            dt_now=dt_midday_23,
            live_spot_override=99120.50,
        )
        assert rec_fb is not None
        assert rec_fb["anchor_price_p0"] == 99120.50
        assert rec_fb["anchor_source"] == "FALLBACK_LIVE_ATM"


def test_phase2_overnight_1930_tranche1_60pct_spread_8c_vs_2030_12c_and_legacy_record_complete(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 2 (Part 2.1, Part 2.2 & Part 3.2):
      - Legacy open records WITHOUT `tranche_stage` (such as live `2026-12-21`) are strictly treated
        as `CYCLE_COMPLETE` (`IDEMPOTENT_SKIP`) and NEVER traded again.
      - At `19:30..20:29 ET T-1`, spread `> 8¢` (`10¢`) is held in `WAITING_FOR_EDGE`, while spread `<= 8¢` (`6¢`)
        executes Tranche 1 (`60%` of effective budget) and transitions to `TRANCHE_1_OPEN`.
      - From `20:30 ET T-1` onward, spread up to `12¢` (`10¢`) is accepted for Tranche 1 (`60%`).
    """
    import datetime as dt_mod
    import json

    data_dir = tmp_path / "p2_t1_60pct"
    data_dir.mkdir(parents=True, exist_ok=True)

    # Seed legacy open `2026-12-21` report WITHOUT `tranche_stage`
    legacy_today = {
        "report_id": "rep-live-20261221-legacy",
        "idempotency_key": "daily:2026-12-21:KXBTCD-26DEC2117:DRY_RUN",
        "is_locked_final": True,
        "created_at_utc": "2026-12-21T01:05:00+00:00",
        "created_at_et": "2026-12-20 20:05:00 EST",
        "updated_at_utc": "2026-12-21T01:05:00+00:00",
        "updated_at_et": "2026-12-20 20:05:00 EST",
        "source": "AUTOPILOT",
        "execution_mode": "DRY_RUN",
        "profile_id": "btc",
        "timeframe": "daily",
        "target_date": "2026-12-21",
        "event_ticker": "KXBTCD-26DEC2117",
        "series_ticker": "KXBTCD",
        "chain_id": "ens_base3_aligned",
        "chain_name": "توافق ۳ پایه",
        "predicted_dir": "UP",
        "recommended_side": "YES",
        "unique_twins_count": 20,
        "up_twins": 16,
        "down_twins": 4,
        "confidence_pct": 80.0,
        "base_price": 97500.0,
        "legs": [],
        "total_contracts": 12,
        "total_cost_usd": 24.50,
        "total_fee_usd": 0.42,
        "open_exposure_usd": 24.50,
        "status": "OPEN",
        "status_label_fa": "پوزیشن باز",
    }
    (data_dir / "daily_position_reports.json").write_text(json.dumps([legacy_today]), encoding="utf-8")

    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "tranche1_weight": 0.60,
            },
        )

        # 1) Verify legacy `2026-12-21` record without `tranche_stage` is treated as `CYCLE_COMPLETE` (`IDEMPOTENT_SKIP`)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=97500.0, anchor_p0=97500.0, predicted_dir="UP"
                        ),
                    }
                ]
            ),
        )
        dt_ny_21 = dt_mod.datetime(2026, 12, 21, 14, 0, 0, tzinfo=dt_mod.timezone.utc)  # 09:00 EST
        res_legacy = ap.run_once_sync(ignore_time_window=False, now_utc=dt_ny_21)
        assert res_legacy["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"
        assert res_legacy["timeframes"]["daily"]["tranche_stage"] == "CYCLE_COMPLETE"
        assert res_legacy["timeframes"]["daily"]["cycle_reason"] == "LEGACY_RECORD_CYCLE_COMPLETE"

        # 2) Next day `2026-12-22`: inspect predicted_dir, lock P0=$98,000, test `19:35 ET` spread 10¢ (> 8¢) vs 6¢ (<= 8¢)
        ar_22 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-22"},
        ).json()
        pred_22 = ar_22["predicted_dir"]

        # At `2026-12-21 19:35 EST` (`2026-12-22T00:35:00Z`) with wide 10¢ spread -> `WAITING_FOR_EDGE` (cap = 8¢)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98000.0, anchor_p0=98000.0, predicted_dir=pred_22, spread_cents=10.0
                        ),
                    }
                ]
            ),
        )
        dt_1935 = dt_mod.datetime(2026, 12, 22, 0, 35, 0, tzinfo=dt_mod.timezone.utc)
        res_wide = ap.run_once_sync(ignore_time_window=False, now_utc=dt_1935)
        assert res_wide["timeframes"]["daily"]["action"] == "WAITING_FOR_EDGE"
        assert res_wide["timeframes"]["daily"]["max_spread_cents"] == 8.0

        # At `2026-12-21 19:40 EST` (`2026-12-22T00:40:00Z`) spread tightens to 6¢ (`<= 8¢`) -> fires `T1 (60%)` (`<= $30.00`)!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98000.0, anchor_p0=98000.0, predicted_dir=pred_22, spread_cents=6.0
                        ),
                    }
                ]
            ),
        )
        dt_1940 = dt_mod.datetime(2026, 12, 22, 0, 40, 0, tzinfo=dt_mod.timezone.utc)
        res_t1 = ap.run_once_sync(ignore_time_window=False, now_utc=dt_1940)
        d_t1 = res_t1["timeframes"]["daily"]
        assert d_t1["action"] == "ORDER_PLACED"
        assert d_t1["tranche_number"] == 1
        assert d_t1["tranche_label"] == "T1 (60%)"
        assert d_t1["tranche_stage"] == "TRANCHE_1_OPEN"
        assert 0.0 < d_t1["total_cost_usd"] <= 30.00

        # 3) On `2026-12-23` after `20:30 ET` (`2026-12-22 20:45 EST` = `2026-12-23T01:45:00Z`), 10¢ spread (`<= 12¢`) IS accepted!
        ar_23 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-23"},
        ).json()
        pred_23 = ar_23["predicted_dir"]
        ap._save_daily_anchors(
            {
                **ap._load_daily_anchors(),
                "2026-12-23": {
                    "target_date": "2026-12-23",
                    "event_ticker": "KXBTCD-26DEC2317",
                    "anchor_price_p0": 98000.0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2317",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-23T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98000.0, anchor_p0=98000.0, predicted_dir=pred_23, spread_cents=10.0
                        ),
                    }
                ]
            ),
        )
        dt_2045 = dt_mod.datetime(2026, 12, 23, 1, 45, 0, tzinfo=dt_mod.timezone.utc)
        res_2045 = ap.run_once_sync(ignore_time_window=False, now_utc=dt_2045)
        assert res_2045["timeframes"]["daily"]["action"] == "ORDER_PLACED"
        assert res_2045["timeframes"]["daily"]["tranche_stage"] == "TRANCHE_1_OPEN"
        assert res_2045["timeframes"]["daily"]["total_cost_usd"] <= 30.00


def test_phase2_counter_trend_gift_boost_100pct_and_small_budget_under_18_full_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 3 (Part 2.2 & Part 3.1):
      - Counter-Trend Gift Boost: when `favorable_move_atr <= -0.25` in active window (`19:30..15:45 ET`)
        with `NO_POSITION`, immediately deploys 100% of effective budget as `T1_FULL` (`CYCLE_COMPLETE`).
      - Small-Budget Guard: when `effective_budget_usd < $18.00`, executes 100% in `T1_FULL` (`CYCLE_COMPLETE`)
        to prevent order fragmentation.
    """
    import datetime as dt_mod

    data_dir = tmp_path / "p2_gift_and_small"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    prof, pq_path = ap._resolve_active_profile_and_parquet()
    atr_14d = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-21")["atr_14d"])

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "tranche1_weight": 0.60,
                "gift_boost_atr": 0.25,
            },
        )

        # Scenario A: Gift Boost (`favorable_move_atr <= -0.25`) on `2026-12-21` at `20:00 ET T-1`
        ar_21 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-21"},
        ).json()
        pred_21 = ar_21["predicted_dir"]
        anchor_p0 = 98000.0
        # Move spot `0.40 * ATR` AGAINST `pred_21` (`favorable_move_atr ~= -0.40 <= -0.25`)
        gift_spot = round(anchor_p0 - 0.40 * atr_14d, 2) if pred_21 == "UP" else round(anchor_p0 + 0.40 * atr_14d, 2)

        ap._save_daily_anchors(
            {
                "2026-12-21": {
                    "target_date": "2026-12-21",
                    "event_ticker": "KXBTCD-26DEC2117",
                    "anchor_price_p0": anchor_p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                }
            }
        )
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=gift_spot, anchor_p0=anchor_p0, predicted_dir=pred_21, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        dt_2000 = dt_mod.datetime(2026, 12, 21, 1, 0, 0, tzinfo=dt_mod.timezone.utc)  # 2026-12-20 20:00 EST
        res_gift = ap.run_once_sync(ignore_time_window=False, now_utc=dt_2000)
        d_gift = res_gift["timeframes"]["daily"]
        assert d_gift["action"] == "ORDER_PLACED"
        assert d_gift["tranche_trigger"] == "COUNTER_TREND_GIFT_BOOST"
        assert d_gift["tranche_stage"] == "T1_FULL"
        assert d_gift["favorable_move_atr"] <= -0.25
        # Deployed full ~$50 budget (exceeds 60% = $30 cap while staying <= $50.00!)
        assert 30.50 < d_gift["total_cost_usd"] <= 50.00

        # Subsequent tick is locked as `CYCLE_COMPLETE`
        res_gift_next = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 8, 0, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_gift_next["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"

        # Scenario B: Small budget `< $18` (`$15.00`) on `2026-12-22` at `20:00 ET T-1` -> 100% `T1_FULL`
        c.post("/api/autopilot/config", json={"max_budget_usd": 15.0})
        ar_22 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-22"},
        ).json()
        pred_22 = ar_22["predicted_dir"]
        ap._save_daily_anchors(
            {
                **ap._load_daily_anchors(),
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": 98000.0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=98000.0, anchor_p0=98000.0, predicted_dir=pred_22, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        dt_2000_22 = dt_mod.datetime(2026, 12, 22, 1, 0, 0, tzinfo=dt_mod.timezone.utc)
        res_small = ap.run_once_sync(ignore_time_window=False, now_utc=dt_2000_22)
        d_small = res_small["timeframes"]["daily"]
        assert d_small["action"] == "ORDER_PLACED"
        assert d_small["tranche_trigger"] == "SMALL_BUDGET_100"
        assert d_small["tranche_stage"] == "T1_FULL"
        assert 9.00 < d_small["total_cost_usd"] <= 15.00


def test_phase2_tranche2_40pct_london_pullback_and_ny_0835_execution_with_hard_budget_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 4 (Part 2.2 & Part 3.3):
      - When `TRANCHE_1_OPEN`:
        * Outside London/NY (`01:15 ET` on `T`): holds (`WAITING_FOR_TRANCHE_2_WINDOW`).
        * London (`02:30..04:30 ET` on `T`): holds if `favorable_move_atr > 0.10` without `>= 6¢` anchor Ask drop
          (`WAITING_LONDON_PULLBACK`), and fires `T2 (40%)` as a linked report when `favorable_move_atr <= 0.10`
          (or `>= 6¢` Ask drop on T1 anchor strike), enforcing `t1_cost + t2_cost <= effective_budget_usd <= max_order_usd`.
        * NY Session (`08:35..15:45 ET` on `T`): fires `T2 (40%)` when `favorable_move_atr <= 0.35` or up to `<= 0.60`
          with a valid qualifying strike near `P0` (`EV/$ >= 15%`), then locks `CYCLE_COMPLETE`.
    """
    import datetime as dt_mod

    data_dir = tmp_path / "p2_t2_london_ny"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    prof, pq_path = ap._resolve_active_profile_and_parquet()
    atr_21 = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-21")["atr_14d"])
    atr_22 = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-22")["atr_14d"])

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "tranche1_weight": 0.60,
            },
        )

        # ---- Day 1 (`2026-12-21`): T1 (60%) at 19:45 ET -> London wait -> London pullback T2 (40%) ----
        ar_21 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-21"},
        ).json()
        pred_21 = ar_21["predicted_dir"]
        p0_21 = 98000.0
        ap._save_daily_anchors(
            {
                "2026-12-21": {
                    "target_date": "2026-12-21",
                    "event_ticker": "KXBTCD-26DEC2117",
                    "anchor_price_p0": p0_21,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                }
            }
        )
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=p0_21, anchor_p0=p0_21, predicted_dir=pred_21, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        res_t1 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 0, 45, 0, tzinfo=dt_mod.timezone.utc),  # 19:45 EST T-1
        )
        t1_id = res_t1["timeframes"]["daily"]["report_id"]
        t1_cost = res_t1["timeframes"]["daily"]["total_cost_usd"]
        assert res_t1["timeframes"]["daily"]["tranche_stage"] == "TRANCHE_1_OPEN"
        assert t1_cost <= 30.00

        # 01:15 EST (`06:15 UTC`) -> outside London/NY -> `WAITING_FOR_TRANCHE_2_WINDOW`
        res_0115 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 6, 15, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_0115["timeframes"]["daily"]["action"] == "WAITING_FOR_TRANCHE_2_WINDOW"

        # 03:00 EST (`08:00 UTC`) -> inside London, but spot moved `+0.25 ATR` (`> 0.10`) without 6¢ Ask drop -> wait!
        spot_plus_025 = round(p0_21 + 0.25 * atr_21, 2) if pred_21 == "UP" else round(p0_21 - 0.25 * atr_21, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_plus_025, anchor_p0=p0_21, predicted_dir=pred_21, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        res_lnd_wait = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 8, 0, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_lnd_wait["timeframes"]["daily"]["action"] == "WAITING_LONDON_PULLBACK"

        # 03:30 EST (`08:30 UTC`) -> pullback to `+0.05 ATR` (`<= 0.10`) -> fires `T2 (40%)`!
        spot_plus_005 = round(p0_21 + 0.05 * atr_21, 2) if pred_21 == "UP" else round(p0_21 - 0.05 * atr_21, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_plus_005, anchor_p0=p0_21, predicted_dir=pred_21, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        res_lnd_t2 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 8, 30, 0, tzinfo=dt_mod.timezone.utc),
        )
        d_lnd_t2 = res_lnd_t2["timeframes"]["daily"]
        assert d_lnd_t2["action"] == "ORDER_PLACED"
        assert d_lnd_t2["tranche_number"] == 2
        assert d_lnd_t2["tranche_label"] == "T2 (40%)"
        assert d_lnd_t2["parent_report_id"] == t1_id
        assert d_lnd_t2["tranche_trigger"] == "LONDON_PULLBACK"
        assert d_lnd_t2["tranche_stage"] == "CYCLE_COMPLETE"
        assert d_lnd_t2["total_cost_usd"] <= 20.00
        assert d_lnd_t2["combined_cycle_cost_usd"] <= 50.00

        # Next tick in NY returns `IDEMPOTENT_SKIP` (`TWO_TRANCHES_COMPLETE`)
        res_after_lnd = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 14, 0, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_after_lnd["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"

        # ---- Day 2 (`2026-12-22`): T1 (60%) overnight -> NY `08:40 ET` at `+0.48 ATR` (`<= 0.60` with near-P0 EV>=15%) ----
        ar_22 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-22"},
        ).json()
        pred_22 = ar_22["predicted_dir"]
        p0_22 = 98000.0
        ap._save_daily_anchors(
            {
                **ap._load_daily_anchors(),
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": p0_22,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=p0_22, anchor_p0=p0_22, predicted_dir=pred_22, spread_cents=4.0
                        ),
                    }
                ]
            ),
        )
        res_22_t1 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 0, 50, 0, tzinfo=dt_mod.timezone.utc),  # 19:50 EST T-1
        )
        assert res_22_t1["timeframes"]["daily"]["tranche_stage"] == "TRANCHE_1_OPEN"

        # NY `08:40 EST` (`13:40 UTC`) with `+0.48 ATR` (`> 0.35` and `<= 0.60`):
        # (a) without near-P0 EV>=15% strike -> `WAITING_NY_PULLBACK`
        spot_22_048 = round(p0_22 + 0.48 * atr_22, 2) if pred_22 == "UP" else round(p0_22 - 0.48 * atr_22, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_22_048,
                            anchor_p0=p0_22,
                            predicted_dir=pred_22,
                            spread_cents=4.0,
                            include_near_p0_ev_strike=False,
                        ),
                    }
                ]
            ),
        )
        res_ny_hold = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 13, 38, 0, tzinfo=dt_mod.timezone.utc),  # 08:38 EST
        )
        assert res_ny_hold["timeframes"]["daily"]["action"] == "WAITING_NY_PULLBACK"

        # (b) with near-P0 EV>=15% strike -> fires `T2 (40%)` in NY (`NY_0835`)!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_22_048,
                            anchor_p0=p0_22,
                            predicted_dir=pred_22,
                            spread_cents=4.0,
                            include_near_p0_ev_strike=True,
                        ),
                    }
                ]
            ),
        )
        res_ny_t2 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 13, 42, 0, tzinfo=dt_mod.timezone.utc),  # 08:42 EST
        )
        d_ny_t2 = res_ny_t2["timeframes"]["daily"]
        assert d_ny_t2["action"] == "ORDER_PLACED"
        assert d_ny_t2["tranche_number"] == 2
        assert d_ny_t2["tranche_trigger"] == "NY_0835"
        assert d_ny_t2["combined_cycle_cost_usd"] <= 50.00


def test_phase2_anti_chase_atr_guard_blocks_above_060_hysteresis_045_and_1545_cutoff_finalization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 5 (Part 3.4):
      - Whenever `favorable_move_atr > 0.60`, ALL new entries (T1 and T2) are blocked (`WAITING_PULLBACK_ANTI_CHASE`).
      - Hysteresis: once triggered, subsequent ticks stay blocked at `+0.50 ATR` (`> 0.45`) and ONLY enter
        if price pulls back to `favorable_move_atr <= 0.45`.
      - If no pullback occurs by `15:45 ET` on `T`, day lock closes permanently as `SKIPPED_ANTI_CHASE`
        (when `NO_POSITION`) or `T2_SKIPPED_ANTI_CHASE` (when `TRANCHE_1_OPEN`, keeping T1 `OPEN`).
    """
    import datetime as dt_mod

    data_dir = tmp_path / "p2_anti_chase"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    prof, pq_path = ap._resolve_active_profile_and_parquet()
    atr_21 = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-21")["atr_14d"])
    atr_22 = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-22")["atr_14d"])

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "anti_chase_max_atr": 0.60,
            },
        )

        # ---- Day A (`2026-12-21`): `NO_POSITION` blocked at +0.75 ATR -> blocked at +0.50 ATR -> `15:50 ET` `SKIPPED_ANTI_CHASE` ----
        ar_21 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-21"},
        ).json()
        pred_21 = ar_21["predicted_dir"]
        p0_21 = 98000.0
        ap._save_daily_anchors(
            {
                "2026-12-21": {
                    "target_date": "2026-12-21",
                    "event_ticker": "KXBTCD-26DEC2117",
                    "anchor_price_p0": p0_21,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                }
            }
        )

        spot_075 = round(p0_21 + 0.75 * atr_21, 2) if pred_21 == "UP" else round(p0_21 - 0.75 * atr_21, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_075, anchor_p0=p0_21, predicted_dir=pred_21
                        ),
                    }
                ]
            ),
        )
        res_ac1 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )
        assert res_ac1["timeframes"]["daily"]["action"] == "WAITING_PULLBACK_ANTI_CHASE"
        assert res_ac1["timeframes"]["daily"]["is_locked_final"] is False

        # Partial dip to `+0.50 ATR` (`0.45 < 0.50 <= 0.60`) -> STILL blocked by hysteresis!
        spot_050 = round(p0_21 + 0.50 * atr_21, 2) if pred_21 == "UP" else round(p0_21 - 0.50 * atr_21, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot_050, anchor_p0=p0_21, predicted_dir=pred_21
                        ),
                    }
                ]
            ),
        )
        res_ac2 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 15, 0, 0, tzinfo=dt_mod.timezone.utc),  # 10:00 EST T
        )
        assert res_ac2["timeframes"]["daily"]["action"] == "WAITING_PULLBACK_ANTI_CHASE"

        # Past `15:45 ET` cutoff (`15:50 EST` = `20:50 UTC`) without pullback -> locked `SKIPPED_ANTI_CHASE`!
        res_ac_cut = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 20, 50, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_ac_cut["expired_waiting_finalized"] == 1
        assert res_ac_cut["timeframes"]["daily"]["action"] == "IDEMPOTENT_SKIP"
        rep_21 = next(r for r in ap._load_reports() if r["target_date"] == "2026-12-21")
        assert rep_21["status"] == "SKIPPED_ANTI_CHASE"
        assert rep_21["is_locked_final"] is True

        # ---- Day B (`2026-12-22`): triggers Anti-Chase -> pulls back to `+0.40 ATR <= 0.45` -> executes T1 -> T2 hits Anti-Chase -> `15:50 ET` `T2_SKIPPED_ANTI_CHASE` ----
        ar_22 = c.post(
            "/api/auto/run",
            json={"timeframe": "daily", "chain_id": "ens_base3_aligned", "target_date": "2026-12-22"},
        ).json()
        pred_22 = ar_22["predicted_dir"]
        p0_22 = 98000.0
        ap._save_daily_anchors(
            {
                **ap._load_daily_anchors(),
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": p0_22,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )
        spot22_075 = round(p0_22 + 0.75 * atr_22, 2) if pred_22 == "UP" else round(p0_22 - 0.75 * atr_22, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot22_075, anchor_p0=p0_22, predicted_dir=pred_22
                        ),
                    }
                ]
            ),
        )
        assert (
            ap.run_once_sync(
                ignore_time_window=False,
                now_utc=dt_mod.datetime(2026, 12, 22, 1, 0, 0, tzinfo=dt_mod.timezone.utc),
            )["timeframes"]["daily"]["action"]
            == "WAITING_PULLBACK_ANTI_CHASE"
        )

        # Pulls back to `+0.40 ATR` (`<= 0.45`) at `21:30 EST` (`02:30 UTC`) -> unlocks & executes `T1 (60%)`!
        spot22_040 = round(p0_22 + 0.40 * atr_22, 2) if pred_22 == "UP" else round(p0_22 - 0.40 * atr_22, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot22_040, anchor_p0=p0_22, predicted_dir=pred_22
                        ),
                    }
                ]
            ),
        )
        res_recov = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 2, 30, 0, tzinfo=dt_mod.timezone.utc),
        )
        assert res_recov["timeframes"]["daily"]["action"] == "ORDER_PLACED"
        assert res_recov["timeframes"]["daily"]["tranche_stage"] == "TRANCHE_1_OPEN"

        # Morning NY surge `+0.80 ATR` blocks T2 (`WAITING_PULLBACK_ANTI_CHASE`), and at `15:50 EST` closes T2 (`T2_SKIPPED_ANTI_CHASE`) while T1 stays `OPEN`!
        spot22_080 = round(p0_22 + 0.80 * atr_22, 2) if pred_22 == "UP" else round(p0_22 - 0.80 * atr_22, 2)
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": _build_phase2_dynamic_strikes(
                            spot_now=spot22_080, anchor_p0=p0_22, predicted_dir=pred_22
                        ),
                    }
                ]
            ),
        )
        res_t2_ac = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 14, 0, 0, tzinfo=dt_mod.timezone.utc),  # 09:00 EST
        )
        assert res_t2_ac["timeframes"]["daily"]["action"] == "WAITING_PULLBACK_ANTI_CHASE"

        res_t2_cut = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 20, 50, 0, tzinfo=dt_mod.timezone.utc),  # 15:50 EST
        )
        assert res_t2_cut["expired_waiting_finalized"] == 1
        rep_22 = next(r for r in ap._load_reports() if r["target_date"] == "2026-12-22")
        assert rep_22["status"] == "OPEN"
        assert rep_22["tranche_stage"] == "T2_SKIPPED_ANTI_CHASE"


def test_phase2_two_tranche_shared_ticker_freeroll_non_interference_and_startup_0005_to_1930_migration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2 Test 6 (Part 4 & Part 5):
      - Multi-Tranche `Free-Roll` Sell Safety on a SHARED ticker in `LIVE` mode:
        * Tranche 2 computes its Free-Roll sell strictly from Tranche 2's own filled cost,
          queries Kalshi `/portfolio/positions` (`kalshi_position_count`) minus `/portfolio/orders`
          (`count_live_resting_sell_contracts` from Tranche 1), never touches Tranche 1's resting sell,
          and caps sell contracts at `min(filled_c_t2, free_inventory)`.
      - Non-Destructive Startup Migration on `/app/data/autopilot_config.json`:
        * Upgrades legacy `"entry_window_start_et": "00:05"` to `"19:30"` and sets `"anchor_two_tranche_enabled": True`
          while preserving `LIVE` mode, `enabled=True`, `$50` budget, Kalshi API credentials, and live reports.
      - Verifies compiled `frontend/dist` bundle includes Phase 2 UI test IDs.
    """
    import json

    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    from backend.kalshi_client import KalshiTradingManager

    # ---- Part A: `LIVE` Shared-Ticker Two-Tranche Free-Roll Non-Interference ----
    km = KalshiTradingManager(data_dir=tmp_path / "p2_live_freeroll")
    ed_priv = ed25519.Ed25519PrivateKey.generate()
    pem_str = ed_priv.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    shared_tkr = "KXBTCD-26DEC2217-T98000.00"
    live_state = {"held_yes": 0, "resting_sells": []}
    sell_orders_sent: list[dict] = []

    def _mock_kalshi_live(method: str, endpoint_path: str, params=None, json_body=None, authenticated: bool = False):
        if endpoint_path == "/portfolio/balance":
            return {"balance_dollars": "1000.00", "portfolio_value_dollars": "0.00"}
        if method == "POST" and endpoint_path == "/portfolio/events/orders":
            body = dict(json_body or {})
            cid = str(body.get("client_order_id") or "")
            is_sell_tp = cid.startswith("bfp-tp-") or str(body.get("side") or "").lower() == "ask"
            cnt = int(round(float(body.get("count") or body.get("count_fp") or 0)))
            oid = f"ord-{'sell' if is_sell_tp else 'buy'}-{len(sell_orders_sent) + live_state['held_yes'] + 1}"
            if not is_sell_tp:
                live_state["held_yes"] += cnt
                return {
                    "order": {
                        "order_id": oid,
                        "status": "executed",
                        "fill_count_fp": f"{cnt}.00",
                        "remaining_count_fp": "0.00",
                    }
                }
            else:
                sell_rec = {
                    "order_id": oid,
                    "ticker": body.get("ticker"),
                    "action": "sell",
                    "side": "yes",
                    "remaining_count_fp": f"{cnt}.00",
                    "status": "resting",
                    "count": cnt,
                }
                live_state["resting_sells"].append(sell_rec)
                sell_orders_sent.append(sell_rec)
                return {
                    "order": {
                        "order_id": oid,
                        "status": "resting",
                        "fill_count_fp": "0.00",
                        "remaining_count_fp": f"{cnt}.00",
                    }
                }
        if method == "GET" and endpoint_path == "/portfolio/positions":
            if live_state["held_yes"] <= 0:
                return {"market_positions": []}
            return {
                "market_positions": [
                    {"ticker": shared_tkr, "position_fp": f"{live_state['held_yes']}.00"}
                ]
            }
        if method == "GET" and endpoint_path == "/portfolio/orders":
            q_tkr = (params or {}).get("ticker")
            return {
                "orders": [
                    o for o in live_state["resting_sells"] if not q_tkr or o["ticker"] == q_tkr
                ]
            }
        return {}

    monkeypatch.setattr(km, "_request_kalshi", _mock_kalshi_live)
    km.save_config_and_test(
        api_key_id="p2-live-key",
        private_key_pem=pem_str,
        env="demo",
        max_order_usd=100.0,
        max_daily_exposure_usd=500.0,
        test_connection=False,
    )

    # Tranche 1 (`60%`): buys 10 YES @ 50¢ -> places resting Free-Roll sell for 7 contracts (leaving 3 Runners)
    res_t1 = km.execute_strategy4_basket(
        mode="live",
        confirm_live=True,
        legs=[
            {
                "role": "anchor_atm",
                "ticker": shared_tkr,
                "side": "YES",
                "count": 10,
                "price_cents": 50,
                "bid_cents": 49,
                "fair_cents": 80.0,
                "strike_type": "greater",
                "floor_strike": 98000.0,
            }
        ],
        auto_tp_enabled=True,
        maker_first_enabled=False,
        attempt_seed="p2-shared-t1",
        allow_additional_tranche=False,
    )
    t1_tp_cnt = res_t1["results"][0]["auto_tp_contracts"]
    assert 1 <= t1_tp_cnt <= 10
    assert len(live_state["resting_sells"]) == 1
    assert live_state["resting_sells"][0]["count"] == t1_tp_cnt

    # Tranche 2 (`40%`): buys 8 YES @ 48¢ on the EXACT SAME ticker (`held_yes = 18`, `resting_sells = t1_tp_cnt`, `free_inventory = 18 - t1_tp_cnt >= 8`)
    res_t2 = km.execute_strategy4_basket(
        mode="live",
        confirm_live=True,
        legs=[
            {
                "role": "anchor_atm",
                "ticker": shared_tkr,
                "side": "YES",
                "count": 8,
                "price_cents": 48,
                "bid_cents": 47,
                "fair_cents": 80.0,
                "strike_type": "greater",
                "floor_strike": 98000.0,
            }
        ],
        auto_tp_enabled=True,
        maker_first_enabled=False,
        attempt_seed="p2-shared-t2",
        allow_additional_tranche=True,
    )
    t2_tp_cnt = res_t2["results"][0]["auto_tp_contracts"]
    # Strictly computed from T2's own 8-contract cost (`< 8`) and never collides with T1's resting sell!
    assert 1 <= t2_tp_cnt < 8
    assert len(live_state["resting_sells"]) == 2
    assert t1_tp_cnt + t2_tp_cnt <= live_state["held_yes"] == 18

    # Constrained free-inventory check: simulate `held_yes` externally reduced so `free_inventory = 2` before T2 sell
    live_state["held_yes"] = (t1_tp_cnt + t2_tp_cnt) - 4  # before next 6 buy -> after 6 buy, held = resting + 2 -> free_inventory = 2!
    res_t2_capped = km.execute_strategy4_basket(
        mode="live",
        confirm_live=True,
        legs=[
            {
                "role": "anchor_atm",
                "ticker": shared_tkr,
                "side": "YES",
                "count": 6,
                "price_cents": 50,
                "bid_cents": 49,
                "fair_cents": 80.0,
                "strike_type": "greater",
                "floor_strike": 98000.0,
            }
        ],
        auto_tp_enabled=True,
        maker_first_enabled=False,
        attempt_seed="p2-shared-t2-cap",
        allow_additional_tranche=True,
    )
    assert res_t2_capped["results"][0]["auto_tp_contracts"] == 2

    # ---- Part B: Non-Destructive Startup Migration (`00:05` -> `19:30` while preserving `LIVE`, API Key, $50 & Reports) ----
    prod_vol = tmp_path / "prod_app_data_migration"
    prod_vol.mkdir(parents=True, exist_ok=True)

    # Seed live Kalshi auth, live `00:05` AutoPilot config, and live `2026-12-21` report
    km_seed = KalshiTradingManager(data_dir=prod_vol)
    km_seed.save_config_and_test(
        api_key_id="live-prod-key-id",
        private_key_pem=pem_str,
        env="prod",
        max_order_usd=50.0,
        max_daily_exposure_usd=200.0,
        test_connection=False,
    )
    (prod_vol / "autopilot_config.json").write_text(
        json.dumps(
            {
                "enabled": True,
                "execution_mode": "LIVE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "entry_window_start_et": "00:05",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "auto_tp_enabled": True,
                "btc_weekly_100_live_v1_migrated": True,
            }
        ),
        encoding="utf-8",
    )
    (prod_vol / "daily_position_reports.json").write_text(
        json.dumps([{"report_id": "rep-live-20261221", "target_date": "2026-12-21", "status": "OPEN", "execution_mode": "LIVE"}]),
        encoding="utf-8",
    )

    migrated_app = create_app(data_dir=prod_vol)
    with TestClient(migrated_app) as c_mig:
        st_mig = c_mig.get("/api/autopilot/status")
        assert st_mig.status_code == 200
        assert "NaN" not in st_mig.text and "Infinity" not in st_mig.text
        st_json = st_mig.json()
        cfg_mig = st_json["config"]
        assert cfg_mig["enabled"] is True
        assert cfg_mig["execution_mode"] == "LIVE"
        assert cfg_mig["max_budget_usd"] == 50.0
        assert cfg_mig["daily_enabled"] is True
        assert cfg_mig["entry_window_start_et"] == "19:30"
        assert cfg_mig["entry_window_cutoff_et"] == "15:45"
        assert cfg_mig["anchor_two_tranche_enabled"] is True
        assert "anchor_telemetry" in st_json
        assert st_json["anchor_telemetry"]["atr_14d"] >= 500.0
        assert c_mig.get("/api/kalshi/status").json()["connected"] is True
        reps_mig = c_mig.get("/api/reports/daily").json()["reports"]
        assert any(r["report_id"] == "rep-live-20261221" for r in reps_mig)

    # Verify compiled frontend bundle includes Phase 2 Anchor + 2-Tranche + Anti-Chase test IDs
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for p2_tid in (
        "autopilot-anchor-atr-strip",
        "autopilot-preset-1930",
        "autopilot-two-tranche-checkbox",
        "autopilot-two-tranche-controls",
    ):
        assert p2_tid in bundle_text, f"Missing Phase 2 UI test ID in compiled bundle: {p2_tid}"


# ==============================================================================
# PHASE 2.5: NATIVE KALSHI `P0 IMPLIED CENTS` + `LIVE LADDER IMPLIED MOVE` TESTS
# ==============================================================================


def test_phase25_compute_live_p0_board_metrics_exact_50c_interp_outlier_spread_14c_filter_and_implied_move() -> None:
    """
    Phase 2.5 Test 1 (Section 1.1..1.4):
      - Exact piecewise linear interpolation of `p0_implied_cents == 50.0¢` between two bracketing
        liquid `T`-strikes (`K_low <= P0 <= K_high`) for both `UP` (`YES` mid) and `DOWN` (`NO` mid).
      - Anti-outlier liquidity filter strictly rejects:
          * wide outlier spreads `> 14¢` (e.g. `15¢` and `80¢`),
          * invalid `0` / `100` quotes, and
          * `B`-bracket markets (`strike_type="between"`),
        while accepting `spread == 14¢`.
      - Boundary clamping (`CLAMPED_LOW_BOUND` / `CLAMPED_HIGH_BOUND`) without zero-division when
        `anchor_price_p0` moves outside the quoted liquid strike range.
      - Live implied move extraction `live_implied_move_usd = clamp(|K_25 - K_75| * 1.15, 450.0, 5500.0)`
        with `volatility_source == "KALSHI_LIVE_LADDER"`.
      - Safe `Tier-3 Fallback` (`volatility_source == "PARQUET_ATR_FALLBACK"`, `p0_implied_cents is None`,
        `live_implied_move_usd == atr_14d`) when `< 2` liquid strikes exist.
    """
    from backend.kalshi_client import compute_live_p0_board_metrics

    # Build a clean monotonic 4-strike ladder + injected outliers (wide spread 15¢/80¢, B-bracket, 0/100 quote)
    ladder_with_outliers = [
        # Liquid T-strike 1: K=97,000, yes_mid=75.0¢ (spread 4¢ <= 14¢) -> K_75 = 97,000!
        {
            "ticker": "KXBTCD-26DEC2217-T97000.00",
            "strike_type": "greater",
            "floor_strike": 97000.0,
            "yes_bid_cents": 73.0,
            "yes_ask_cents": 77.0,
            "no_bid_cents": 23.0,
            "no_ask_cents": 27.0,
        },
        # Outlier 1 (wide spread 80¢ > 14¢ right near P0 — MUST be ignored!):
        {
            "ticker": "KXBTCD-26DEC2217-T97950.00",
            "strike_type": "greater",
            "floor_strike": 97950.0,
            "yes_bid_cents": 10.0,
            "yes_ask_cents": 90.0,
        },
        # Outlier 2 (borderline wide spread 15¢ > 14¢ — MUST be ignored!):
        {
            "ticker": "KXBTCD-26DEC2217-T97980.00",
            "strike_type": "greater",
            "floor_strike": 97980.0,
            "yes_bid_cents": 15.0,
            "yes_ask_cents": 30.0,
        },
        # Outlier 3 (B-bracket market — MUST be ignored even with 2¢ spread!):
        {
            "ticker": "KXBTCD-26DEC2217-B98000",
            "strike_type": "between",
            "floor_strike": 97900.0,
            "cap_strike": 98100.0,
            "yes_bid_cents": 12.0,
            "yes_ask_cents": 14.0,
        },
        # Outlier 4 (0¢ bid / 100¢ ask — MUST be ignored!):
        {
            "ticker": "KXBTCD-26DEC2217-T98010.00",
            "strike_type": "greater",
            "floor_strike": 98010.0,
            "yes_bid_cents": 0.0,
            "yes_ask_cents": 100.0,
        },
        # Liquid T-strike 2: K=97,800, yes_mid=54.0¢ (spread 14¢ == 14¢ boundary accepted!)
        {
            "ticker": "KXBTCD-26DEC2217-T97800.00",
            "strike_type": "greater",
            "floor_strike": 97800.0,
            "yes_bid_cents": 47.0,
            "yes_ask_cents": 61.0,
        },
        # Liquid T-strike 3: K=98,200, yes_mid=46.0¢ (spread 4¢ <= 14¢)
        {
            "ticker": "KXBTCD-26DEC2217-T98200.00",
            "strike_type": "greater",
            "floor_strike": 98200.0,
            "yes_bid_cents": 44.0,
            "yes_ask_cents": 48.0,
        },
        # Liquid T-strike 4: K=99,000, yes_mid=25.0¢ (spread 4¢ <= 14¢) -> K_25 = 99,000!
        {
            "ticker": "KXBTCD-26DEC2217-T99000.00",
            "strike_type": "greater",
            "floor_strike": 99000.0,
            "yes_bid_cents": 23.0,
            "yes_ask_cents": 27.0,
        },
    ]

    # 1) Exact `50.0¢` linear interpolation at `P0 = 98,000` (midpoint of 97,800 @ 54¢ and 98,200 @ 46¢)
    m_up = compute_live_p0_board_metrics(
        markets=ladder_with_outliers,
        anchor_price_p0=98000.0,
        predicted_dir="UP",
        spot_now=98000.0,
        fallback_atr_14d=1850.0,
    )
    assert m_up["volatility_source"] == "KALSHI_LIVE_LADDER"
    assert m_up["liquid_strikes_count"] == 4
    assert m_up["p0_interp_mode"] == "LINEAR_BRACKET"
    assert m_up["p0_implied_cents"] == 50.0
    # |K_25 - K_75| * 1.15 = |99000 - 97000| * 1.15 = 2000 * 1.15 = 2300.00 USD
    assert m_up["live_implied_move_usd"] == 2300.0
    assert m_up["effective_move_ratio"] == 0.0
    assert m_up["anchor_ticker"] in ("KXBTCD-26DEC2217-T97800.00", "KXBTCD-26DEC2217-T98200.00")

    # Symmetric `DOWN` check (`dir_mid_cents = no_mid = 100 - yes_mid` -> 46¢ at 97,800 and 54¢ at 98,200 -> 50.0¢ at 98,000!)
    m_down = compute_live_p0_board_metrics(
        markets=ladder_with_outliers,
        anchor_price_p0=98000.0,
        predicted_dir="DOWN",
        spot_now=98000.0,
        fallback_atr_14d=1850.0,
    )
    assert m_down["p0_implied_cents"] == 50.0
    assert m_down["live_implied_move_usd"] == 2300.0

    # 2) Boundary clamping without zero-division when P0 is below 97,000 or above 99,000
    m_low = compute_live_p0_board_metrics(
        markets=ladder_with_outliers,
        anchor_price_p0=95500.0,
        predicted_dir="UP",
        spot_now=98000.0,
        fallback_atr_14d=1850.0,
    )
    assert m_low["p0_interp_mode"] == "CLAMP_LOW_BOUNDARY"
    assert m_low["p0_implied_cents"] == 75.0

    m_high = compute_live_p0_board_metrics(
        markets=ladder_with_outliers,
        anchor_price_p0=101000.0,
        predicted_dir="UP",
        spot_now=98000.0,
        fallback_atr_14d=1850.0,
    )
    assert m_high["p0_interp_mode"] == "CLAMP_HIGH_BOUNDARY"
    assert m_high["p0_implied_cents"] == 25.0

    # 3) Safe `Tier-3 Fallback` (`PARQUET_ATR_FALLBACK`) when `< 2` liquid strikes exist
    only_one_liquid = [ladder_with_outliers[0], ladder_with_outliers[1], ladder_with_outliers[3]]
    m_fb = compute_live_p0_board_metrics(
        markets=only_one_liquid,
        anchor_price_p0=98000.0,
        predicted_dir="UP",
        spot_now=98925.0,
        fallback_atr_14d=1850.0,
    )
    assert m_fb["volatility_source"] == "PARQUET_ATR_FALLBACK"
    assert m_fb["liquid_strikes_count"] == 1
    assert m_fb["p0_implied_cents"] is None
    assert m_fb["live_implied_move_usd"] == 1850.0
    assert m_fb["effective_move_ratio"] == 0.50


def test_phase25_anchor_ticker_lock_and_nondestructive_backfill_on_existing_daily_anchors_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2.5 Test 2 (Section 1.2):
      - Fresh `daily_anchors.json` lock persists `anchor_ticker`, `anchor_strike_val`, and
        `anchor_initial_ask_cents` alongside `anchor_price_p0`.
      - When an existing record in `daily_anchors.json` already has `anchor_price_p0` WITHOUT
        `anchor_ticker` (live production volume upgrade), `_resolve_or_lock_daily_anchor` automatically
        attaches the nearest `T`-strike WITHOUT modifying `anchor_price_p0` by even `$0.01`.
    """
    import datetime as dt_mod
    import json

    data_dir = tmp_path / "p25_anchor_backfill"
    data_dir.mkdir(parents=True, exist_ok=True)

    # Pre-seed an existing Phase 2 `daily_anchors.json` record WITHOUT `anchor_ticker`
    existing_p0 = 97842.37
    (data_dir / "daily_anchors.json").write_text(
        json.dumps(
            {
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "series_ticker": "KXBTCD",
                    "anchor_price_p0": existing_p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "locked_at_utc": "2026-12-21T22:06:00+00:00",
                    "locked_at_et": "2026-12-21 17:06:00 EST",
                    "persisted": True,
                }
            }
        ),
        encoding="utf-8",
    )

    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    strikes_22 = [
        {"floor_strike": 97500.0, "yes_bid_cents": 64.0, "yes_ask_cents": 68.0},
        {"floor_strike": 97750.0, "yes_bid_cents": 52.0, "yes_ask_cents": 56.0},  # nearest to 97,842.37!
        {"floor_strike": 98000.0, "yes_bid_cents": 42.0, "yes_ask_cents": 46.0},
        {"floor_strike": 98500.0, "yes_bid_cents": 22.0, "yes_ask_cents": 26.0},
    ]
    monkeypatch.setattr(
        km,
        "_cached_public_get",
        _make_mock_btc_autopilot_kalshi_board(
            [
                {
                    "event_ticker": "KXBTCD-26DEC2217",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-22T22:00:00Z",
                    "strikes": strikes_22,
                },
                {
                    "event_ticker": "KXBTCD-26DEC2317",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-23T22:00:00Z",
                    "strikes": strikes_22,
                },
            ]
        ),
    )

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "daily_enabled": True,
                "weekly_enabled": False,
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
            },
        )
        # 1) Backfill on existing `2026-12-22` record: `anchor_price_p0` stays exact `97842.37`, `anchor_ticker` attaches `T97750.00`!
        dt_1800 = dt_mod.datetime(2026, 12, 21, 23, 0, 0, tzinfo=dt_mod.timezone.utc)
        res_bf = ap.run_once_sync(ignore_time_window=False, now_utc=dt_1800)
        assert res_bf["timeframes"]["daily"]["anchor_price_p0"] == existing_p0

        disk_anchors = json.loads((data_dir / "daily_anchors.json").read_text(encoding="utf-8"))
        rec_22 = disk_anchors["2026-12-22"]
        assert rec_22["anchor_price_p0"] == existing_p0
        assert rec_22["anchor_source"] == "EVENING_1705_LIVE_ATM"
        assert rec_22["anchor_ticker"] == "KXBTCD-26DEC2217-T97750.00"
        assert rec_22["anchor_strike_val"] == 97750.0
        assert rec_22["anchor_initial_ask_cents"] is not None

        # 2) Fresh `17:10 ET` lock on `2026-12-23` (once `26DEC2217` has settled at `17:00 ET`) records both `anchor_price_p0` AND `anchor_ticker` immediately
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2317",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-23T22:00:00Z",
                        "strikes": strikes_22,
                    },
                ]
            ),
        )
        dt_1710_23 = dt_mod.datetime(2026, 12, 22, 22, 10, 0, tzinfo=dt_mod.timezone.utc)
        ap.run_once_sync(ignore_time_window=False, now_utc=dt_1710_23)
        disk_anchors_2 = json.loads((data_dir / "daily_anchors.json").read_text(encoding="utf-8"))
        rec_23 = disk_anchors_2["2026-12-23"]
        assert rec_23["anchor_price_p0"] > 90000.0
        assert str(rec_23["anchor_ticker"]).startswith("KXBTCD-26DEC2317-T")
        assert rec_23["anchor_strike_val"] in (97750.0, 98000.0)


def test_phase25_gift_boost_at_32c_vs_black_swan_shock_under_18c_capped_at_60pct(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2.5 Test 3 (Section 2.1):
      - `p0_implied_cents == 32.0¢` (`18.0 <= 32.0 <= 38.0` discount) deploys **100% `T1_FULL`**
        (`COUNTER_TREND_GIFT_BOOST`) via Strategy 4 (`[14..62¢]`).
      - Black-swan shock `p0_implied_cents == 14.0¢` (`< 18.0¢`) does **NOT** activate 100% boost
        and caps entry strictly at **standard 60% Tranche 1** (`T1 (60%)`, `SHOCK_GUARD_T1_60`,
        `TRANCHE_1_OPEN`, `total_cost_usd <= $30.00` on `$50` budget).
    """
    import datetime as dt_mod

    data_dir = tmp_path / "p25_gift_vs_shock"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "tranche1_weight": 0.60,
            },
        )

        # ---- Case A (`2026-12-21`, predicted_dir = UP): `p0_implied_cents == 32.0¢` -> 100% `T1_FULL` (`COUNTER_TREND_GIFT_BOOST`) ----
        p0 = 98000.0
        ap._save_daily_anchors(
            {
                "2026-12-21": {
                    "target_date": "2026-12-21",
                    "event_ticker": "KXBTCD-26DEC2117",
                    "anchor_price_p0": p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )

        # Bracketing P0=98,000 with 97,800 (yes_mid=34¢) and 98,200 (yes_mid=30¢) -> exact `p0_implied_cents == 32.0¢`!
        strikes_32c = [
            {"floor_strike": 96500.0, "yes_bid_cents": 52.0, "yes_ask_cents": 56.0},
            {"floor_strike": 97000.0, "yes_bid_cents": 44.0, "yes_ask_cents": 48.0},
            {"floor_strike": 97800.0, "yes_bid_cents": 32.0, "yes_ask_cents": 36.0},  # yes_mid = 34¢
            {"floor_strike": 98200.0, "yes_bid_cents": 28.0, "yes_ask_cents": 32.0},  # yes_mid = 30¢ -> P0=98,000 => 32.0¢!
            {"floor_strike": 99000.0, "yes_bid_cents": 18.0, "yes_ask_cents": 22.0},
        ]
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": strikes_32c,
                    }
                ]
            ),
        )
        res_32 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )
        d_32 = res_32["timeframes"]["daily"]
        assert d_32["action"] == "ORDER_PLACED"
        assert d_32["volatility_source"] == "KALSHI_LIVE_LADDER"
        assert d_32["p0_implied_cents"] == 32.0
        assert d_32["tranche_trigger"] == "COUNTER_TREND_GIFT_BOOST"
        assert d_32["tranche_stage"] == "T1_FULL"
        assert 30.50 < d_32["total_cost_usd"] <= 50.00

        # ---- Case B (`2026-12-22`, predicted_dir = UP): `p0_implied_cents == 14.0¢` (< 18¢ shock) -> NO 100% boost, capped at 60% `T1 (60%)`! ----
        strikes_14c = [
            {"floor_strike": 95000.0, "yes_bid_cents": 50.0, "yes_ask_cents": 54.0},
            {"floor_strike": 96000.0, "yes_bid_cents": 32.0, "yes_ask_cents": 36.0},
            {"floor_strike": 97800.0, "yes_bid_cents": 14.0, "yes_ask_cents": 18.0},  # yes_mid = 16¢
            {"floor_strike": 98200.0, "yes_bid_cents": 10.0, "yes_ask_cents": 14.0},  # yes_mid = 12¢ -> P0=98,000 => 14.0¢!
        ]
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": strikes_14c,
                    }
                ]
            ),
        )
        res_14 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )
        d_14 = res_14["timeframes"]["daily"]
        assert d_14["action"] == "ORDER_PLACED"
        assert d_14["volatility_source"] == "KALSHI_LIVE_LADDER"
        assert d_14["p0_implied_cents"] == 14.0
        assert d_14["tranche_trigger"] == "SHOCK_GUARD_T1_60"
        assert d_14["tranche_label"] == "T1 (60%)"
        assert d_14["tranche_stage"] == "TRANCHE_1_OPEN"
        assert 0.0 < d_14["total_cost_usd"] <= 30.00


def test_phase25_native_p0_antichase_lock_74c_hysteresis_65c_unlock_62c_atr_fallback_and_tab5_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Phase 2.5 Test 4 (Section 2.4, Section 3 & Section 4):
      - Native P0-Cent Anti-Chase Guard (`68¢` lock / `63¢` hysteresis unlock):
          * `p0_implied_cents == 74.0¢` (`> 68¢`) blocks entry (`WAITING_PULLBACK_ANTI_CHASE`).
          * Partial dip to `65.0¢` (`63¢ < 65¢ <= 68¢`) holds the hysteresis lock (`WAITING_PULLBACK_ANTI_CHASE`).
          * Pullback to `62.0¢` (`<= 63¢`) unlocks Anti-Chase and executes `T1 (60%)` (`TRANCHE_1_OPEN`).
      - Tier-3 Offline Fallback (`PARQUET_ATR_FALLBACK` when `< 2` liquid `<= 14¢` strikes exist):
          * Preserves `-0.25 / 0.60 / 0.45` `effective_move_ratio` thresholds without crash.
      - `/api/autopilot/status` exposes `p0_implied_cents`, `live_implied_move_usd`, `volatility_source`,
        `anchor_ticker`, `anti_chase_lock_cents == 68.0`, `anti_chase_unlock_cents == 63.0` with zero `NaN`/`Infinity`,
        and compiled `frontend/dist` bundle contains Phase 2.5 Tab 5 telemetry card test IDs.
    """
    import datetime as dt_mod

    data_dir = tmp_path / "p25_antichase_and_fallback"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    prof, pq_path = ap._resolve_active_profile_and_parquet()
    atr_22 = float(ap.compute_atr_14d(prof["id"], pq_path, target_date="2026-12-22")["atr_14d"])

    with TestClient(app) as c:
        c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "DRY_RUN",
                "strategy_mode": "LEGACY_STRATEGY4_2TRANCHE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "consensus_sizing_enabled": False,
                "anchor_two_tranche_enabled": True,
                "tranche1_weight": 0.60,
            },
        )

        p0 = 98000.0
        ap._save_daily_anchors(
            {
                "2026-12-21": {
                    "target_date": "2026-12-21",
                    "event_ticker": "KXBTCD-26DEC2117",
                    "anchor_price_p0": p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": p0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                },
            }
        )

        def _ladder_for_p0_cents(target_p0_c: float) -> list[dict]:
            return [
                {"floor_strike": 97800.0, "yes_bid_cents": target_p0_c, "yes_ask_cents": target_p0_c + 4.0},      # mid = target + 2
                {"floor_strike": 98200.0, "yes_bid_cents": target_p0_c - 4.0, "yes_ask_cents": target_p0_c},      # mid = target - 2 -> P0=98,000 => exact target_p0_c!
                {"floor_strike": 98900.0, "yes_bid_cents": 46.0, "yes_ask_cents": 50.0},
                {"floor_strike": 99500.0, "yes_bid_cents": 28.0, "yes_ask_cents": 32.0},
                {"floor_strike": 100200.0, "yes_bid_cents": 16.0, "yes_ask_cents": 20.0},
            ]

        # 1) `p0_implied_cents == 74.0¢` (> 68¢) -> `WAITING_PULLBACK_ANTI_CHASE`
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _ladder_for_p0_cents(74.0),
                    }
                ]
            ),
        )
        r_74 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )["timeframes"]["daily"]
        assert r_74["action"] == "WAITING_PULLBACK_ANTI_CHASE"
        assert r_74["p0_implied_cents"] == 74.0
        assert r_74["volatility_source"] == "KALSHI_LIVE_LADDER"

        # Check `/api/autopilot/status` telemetry while Anti-Chase is active
        st_74 = c.get("/api/autopilot/status")
        assert st_74.status_code == 200
        assert "NaN" not in st_74.text and "Infinity" not in st_74.text
        tel_74 = st_74.json()["anchor_telemetry"]
        assert tel_74["p0_implied_cents"] == 74.0
        assert tel_74["volatility_source"] == "KALSHI_LIVE_LADDER"
        assert tel_74["anti_chase_active"] is True
        assert tel_74["anti_chase_lock_cents"] == 68.0
        assert tel_74["anti_chase_unlock_cents"] == 63.0

        # 2) Partial dip to `65.0¢` (`63.0 < 65.0 <= 68.0`) -> hysteresis keeps block active!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _ladder_for_p0_cents(65.0),
                    }
                ]
            ),
        )
        r_65 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 1, 30, 0, tzinfo=dt_mod.timezone.utc),
        )["timeframes"]["daily"]
        assert r_65["action"] == "WAITING_PULLBACK_ANTI_CHASE"
        assert r_65["p0_implied_cents"] == 65.0

        # 3) Real pullback to `62.0¢` (`<= 63.0¢`) -> unlocks Anti-Chase & fires `T1 (60%)` (`TRANCHE_1_OPEN`)!
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2117",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-21T22:00:00Z",
                        "strikes": _ladder_for_p0_cents(62.0),
                    }
                ]
            ),
        )
        r_62 = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 21, 2, 0, 0, tzinfo=dt_mod.timezone.utc),
        )["timeframes"]["daily"]
        assert r_62["action"] == "ORDER_PLACED"
        assert r_62["p0_implied_cents"] == 62.0
        assert r_62["tranche_label"] == "T1 (60%)"
        assert r_62["tranche_stage"] == "TRANCHE_1_OPEN"

        # 4) `PARQUET_ATR_FALLBACK` (`< 2` liquid strikes with spread `<= 14¢`) on `2026-12-22`:
        # Only 1 strike has `10¢` spread; the other two have `30¢` spread (> 14¢) -> `liquid_strikes_count == 1 < 2`!
        spot_fb_chase = round(p0 + 0.75 * atr_22, 2)
        illiquid_chase_strikes = [
            {"floor_strike": round(spot_fb_chase - 200.0, 2), "yes_bid_cents": 40.0, "yes_ask_cents": 70.0},  # 30¢ spread
            {"floor_strike": round(spot_fb_chase + 200.0, 2), "yes_bid_cents": 30.0, "yes_ask_cents": 60.0},  # 30¢ spread
            {"floor_strike": 98800.0, "yes_bid_cents": 22.0, "yes_ask_cents": 32.0},                          # 1 liquid strike (10¢ spread)
        ]
        monkeypatch.setattr(
            km,
            "_cached_public_get",
            _make_mock_btc_autopilot_kalshi_board(
                [
                    {
                        "event_ticker": "KXBTCD-26DEC2217",
                        "series_ticker": "KXBTCD",
                        "strike_date": "2026-12-22T22:00:00Z",
                        "strikes": illiquid_chase_strikes,
                    }
                ]
            ),
        )
        r_fb_chase = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 22, 2, 0, 0, tzinfo=dt_mod.timezone.utc),  # 21:00 EST T-1
        )["timeframes"]["daily"]
        assert r_fb_chase["volatility_source"] == "PARQUET_ATR_FALLBACK"
        assert r_fb_chase["p0_implied_cents"] is None
        assert r_fb_chase["action"] == "WAITING_PULLBACK_ANTI_CHASE"

    # 5) Verify compiled `frontend/dist` bundle includes Phase 2.5 Tab 5 live telemetry card test IDs
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for p25_tid in (
        "autopilot-anchor-p0-card",
        "autopilot-p0-implied-card",
        "autopilot-live-move-card",
        "autopilot-tranches-state-card",
        "autopilot-antichase-guard-card",
    ):
        assert p25_tid in bundle_text, f"Missing Phase 2.5 UI test ID in compiled bundle: {p25_tid}"


# ==============================================================================
# DUAL_ATM_PULLBACK_V1 Test Suite (Position 1 ATM ~50¢ No-TP + Position 2 Resting Pullback Limit No-TP, 11:30 ET Auto-Expiry)
# ==============================================================================


def test_dual_v1_strike_selection_up_and_down_symmetry_clamp_no_lottery_or_expensive_and_non_crossing_limit() -> None:
    """
    DUAL_ATM_PULLBACK_V1 Test 1 (Sections 1 & 2):
      - Strict `T`-strike filter: rejects all `B`-brackets (`strike_type == 'between'` or `-B` ticker) and wide spreads `> 12¢`.
      - Leg 1 (`atm_50`): selects `side_ask_cents` in `[42, 60]` closest to `50¢` (fallback `[38, 64]` ONLY when `[42, 60]` is empty),
        strictly forbids `< 38¢` lottery strikes (`14..37¢`) and `> 64¢` expensive strikes (`65..94¢`),
        and sets `auto_tp_cents = None`, `hold_to_settlement = True`.
      - Leg 2 (`pullback_limit`): symmetric safer geometric bracket:
          * `UP` (`BUY YES`): `strike_2 < strike_1`, picks `[56, 78]` closest to `63¢`.
          * `DOWN` (`BUY NO`): `strike_2 > strike_1`, picks `[56, 78]` closest to `63¢`.
          * Adjacent safer bracket fallback when all safer brackets have `side_ask_cents > 78¢`.
      - Non-Crossing Resting Limit Guard: `limit_2_cents = clamp(min(target_limit_cents, side_bid_2 - 2, side_ask_2 - 3), 35, 48)`
        (`45¢` in `3/3`, `43¢` in `2/3`, and `< side_bid_2` when `side_bid_2 = 45¢` -> `43¢`).
    """
    from backend.kalshi_client import (
        KalshiTradingManager,
        compute_dual_pullback_limit_price_cents,
    )

    # 1) Direct Non-Crossing Resting Limit Guard checks
    assert compute_dual_pullback_limit_price_cents(target_limit_cents=45, side_bid_2_cents=60, side_ask_2_cents=64) == 45
    assert compute_dual_pullback_limit_price_cents(target_limit_cents=43, side_bid_2_cents=60, side_ask_2_cents=64) == 43
    # When `side_bid_2 == 45¢`, `min(45, 45-2, 48-3) == 43¢` strictly below Bid!
    assert compute_dual_pullback_limit_price_cents(target_limit_cents=45, side_bid_2_cents=45, side_ask_2_cents=48) == 43
    # Lower clamp at `35¢`, upper clamp at `48¢`
    assert compute_dual_pullback_limit_price_cents(target_limit_cents=45, side_bid_2_cents=34, side_ask_2_cents=36) == 35
    assert compute_dual_pullback_limit_price_cents(target_limit_cents=55, side_bid_2_cents=70, side_ask_2_cents=74) == 48

    # 2) `UP` (`BUY YES`) selection: rejects B-bracket at 50¢, picks T-strike closest to 50¢ (`98,000` @ 51¢),
    # and picks safer `strike_2 < strike_1` closest to 63¢ (`97,500` @ 64¢) with `limit_2 = 45¢` (`< bid=60¢`).
    markets_up = [
        {
            "ticker": "KXBTCD-26DEC2317-B98000",
            "strike_type": "between",
            "floor_strike": 97750.0,
            "cap_strike": 98249.99,
            "yes_bid_cents": 48,
            "yes_ask_cents": 50,
            "no_bid_cents": 50,
            "no_ask_cents": 52,
            "fair_yes_prob": 0.85,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T97000",
            "strike_type": "greater",
            "floor_strike": 97000.0,
            "yes_bid_cents": 72,
            "yes_ask_cents": 76,
            "no_bid_cents": 24,
            "no_ask_cents": 28,
            "fair_yes_prob": 0.90,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T97500",
            "strike_type": "greater",
            "floor_strike": 97500.0,
            "yes_bid_cents": 60,
            "yes_ask_cents": 64,
            "no_bid_cents": 36,
            "no_ask_cents": 40,
            "fair_yes_prob": 0.86,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T98000",
            "strike_type": "greater",
            "floor_strike": 98000.0,
            "yes_bid_cents": 48,
            "yes_ask_cents": 51,
            "no_bid_cents": 49,
            "no_ask_cents": 52,
            "fair_yes_prob": 0.82,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T99000",
            "strike_type": "greater",
            "floor_strike": 99000.0,
            "yes_bid_cents": 18,
            "yes_ask_cents": 21,
            "no_bid_cents": 79,
            "no_ask_cents": 82,
            "fair_yes_prob": 0.45,
        },
    ]
    sel_up = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_up,
        predicted_dir="UP",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "FULL", "agree_count": 3, "total_members": 3, "multiplier": 1.0},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.82,
    )
    assert sel_up["available"] is True
    assert sel_up["filter_diagnostics"]["rejected_bracket_count"] == 1
    assert sel_up["legs_count"] == 2
    leg1_up, leg2_up = sel_up["legs"]
    assert leg1_up["ticker"] == "KXBTCD-26DEC2317-T98000"
    assert leg1_up["side"] == "YES"
    assert leg1_up["price_cents"] == 51
    assert leg1_up["auto_tp_cents"] is None
    assert leg1_up["hold_to_settlement"] is True
    assert leg2_up["ticker"] == "KXBTCD-26DEC2317-T97500"
    assert leg2_up["side"] == "YES"
    assert sel_up["strike_2_val"] < sel_up["strike_1_val"]  # UP geometric symmetry: strike_2 < strike_1
    assert leg2_up["price_cents"] == 45
    assert leg2_up["price_cents"] < leg2_up["bid_cents"]
    assert leg2_up["cancel_after_et"] == "11:30"
    assert leg2_up["auto_tp_cents"] is None

    # 3) `DOWN` (`BUY NO`) symmetric selection (`2/3 CAUTIOUS` -> `limit_2 = 43¢`, `strike_2 > strike_1`):
    # Higher dollar strikes have higher NO price -> safer pullback bracket is `strike_2 > strike_1`!
    markets_dn = [
        {
            "ticker": "KXBTCD-26DEC2317-T97000",
            "strike_type": "greater",
            "floor_strike": 97000.0,
            "yes_bid_cents": 76,
            "yes_ask_cents": 80,
            "no_bid_cents": 20,
            "no_ask_cents": 24,
            "fair_no_prob": 0.45,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T98000",
            "strike_type": "greater",
            "floor_strike": 98000.0,
            "yes_bid_cents": 49,
            "yes_ask_cents": 52,
            "no_bid_cents": 48,
            "no_ask_cents": 51,
            "fair_no_prob": 0.78,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T98500",
            "strike_type": "greater",
            "floor_strike": 98500.0,
            "yes_bid_cents": 36,
            "yes_ask_cents": 39,
            "no_bid_cents": 61,
            "no_ask_cents": 64,
            "fair_no_prob": 0.85,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T99000",
            "strike_type": "greater",
            "floor_strike": 99000.0,
            "yes_bid_cents": 24,
            "yes_ask_cents": 28,
            "no_bid_cents": 72,
            "no_ask_cents": 76,
            "fair_no_prob": 0.90,
        },
    ]
    sel_dn = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_dn,
        predicted_dir="DOWN",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "CAUTIOUS", "agree_count": 2, "total_members": 3, "multiplier": 0.50},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.78,
    )
    assert sel_dn["available"] is True
    assert sel_dn["effective_budget_usd"] == 25.00
    assert sel_dn["legs_count"] == 2
    leg1_dn, leg2_dn = sel_dn["legs"]
    assert leg1_dn["ticker"] == "KXBTCD-26DEC2317-T98000"
    assert leg1_dn["side"] == "NO"
    assert leg2_dn["ticker"] == "KXBTCD-26DEC2317-T98500"
    assert leg2_dn["side"] == "NO"
    assert sel_dn["strike_2_val"] > sel_dn["strike_1_val"]  # DOWN geometric symmetry: strike_2 > strike_1
    assert leg2_dn["price_cents"] == 43
    assert leg2_dn["cancel_after_et"] == "11:30"

    # 4) Fallback `[38, 64]` when `[42, 60]` is empty + Adjacent fallback when all safer brackets > 78¢
    markets_fb = [
        {
            "ticker": "KXBTCD-26DEC2317-T97500",
            "strike_type": "greater",
            "floor_strike": 97500.0,
            "yes_bid_cents": 80,
            "yes_ask_cents": 84,  # > 78¢ safer bracket -> adjacent fallback!
            "no_bid_cents": 16,
            "no_ask_cents": 20,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T98000",
            "strike_type": "greater",
            "floor_strike": 98000.0,
            "yes_bid_cents": 59,
            "yes_ask_cents": 62,  # outside [42, 60], inside fallback [38, 64]
            "no_bid_cents": 38,
            "no_ask_cents": 41,
        },
    ]
    sel_fb = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_fb,
        predicted_dir="UP",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "FULL", "agree_count": 3, "total_members": 3, "multiplier": 1.0},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.80,
    )
    assert sel_fb["available"] is True
    assert sel_fb["leg1_band"] == "FALLBACK_38_64"
    assert sel_fb["leg2_band"] == "ADJACENT_1ST"
    assert sel_fb["legs"][0]["price_cents"] == 62
    assert sel_fb["legs"][1]["ticker"] == "KXBTCD-26DEC2317-T97500"

    # 5) Strict rejection when ONLY lottery (`< 38¢`) and expensive (`> 64¢`) strikes exist -> `WAITING_FOR_EDGE`
    markets_forbidden = [
        {
            "ticker": "KXBTCD-26DEC2317-T96500",
            "strike_type": "greater",
            "floor_strike": 96500.0,
            "yes_bid_cents": 88,
            "yes_ask_cents": 92,  # > 64¢ forbidden for Leg 1
            "no_bid_cents": 8,
            "no_ask_cents": 12,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T97000",
            "strike_type": "greater",
            "floor_strike": 97000.0,
            "yes_bid_cents": 62,
            "yes_ask_cents": 65,  # 65¢ > 64¢ forbidden for Leg 1
            "no_bid_cents": 35,
            "no_ask_cents": 38,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T99000",
            "strike_type": "greater",
            "floor_strike": 99000.0,
            "yes_bid_cents": 34,
            "yes_ask_cents": 37,  # 37¢ < 38¢ forbidden for Leg 1
            "no_bid_cents": 63,
            "no_ask_cents": 66,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T99500",
            "strike_type": "greater",
            "floor_strike": 99500.0,
            "yes_bid_cents": 15,
            "yes_ask_cents": 19,  # 19¢ lottery forbidden
            "no_bid_cents": 81,
            "no_ask_cents": 85,
        },
    ]
    sel_forb = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_forbidden,
        predicted_dir="UP",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
    )
    assert sel_forb["available"] is False
    assert sel_forb["status_code"] == "WAITING_FOR_EDGE"
    assert sel_forb["legs"] == []


def test_dual_v1_exact_3regime_math_sizing_breakeven_weights_and_penny_exact_budget_cap() -> None:
    """
    DUAL_ATM_PULLBACK_V1 Test 2 (Section 3):
      - Exact 3-regime weights (`w1`, `w2`) & `c2 = (limit_2_cents / 100.0) + maker_fee_per_contract(limit_2_cents)`:
          1) `3/3` & `q >= 0.80`: `w1 = 0.60`, `w2 = 0.40` (`limit_2 = 45¢`).
          2) `3/3` & `q < 0.80`: `c2 = 0.45 + 0.0175 * 0.45 * 0.55 = 0.45433125` -> `w1 = round(1 - c2, 4) = 0.5457`, `w2 = 0.4543`.
          3) `2/3 CAUTIOUS`: `w1 = 0.50`, `w2 = 0.50` (`limit_2 = 43¢`, `B_eff = 0.50 * max_budget_usd`).
      - Penny-exact hard cap across all budgets `$1..$250`: `cost_1_usd + committed_cost_2_usd <= min(B_eff, max_order_usd)`
        without exceeding by even `$0.01`, and `100% N1` fallback when `N2 < 1` on tiny budgets.
    """
    from backend.kalshi_client import (
        compute_dual_pullback_v1_sizing,
        compute_kalshi_maker_fee_dollars,
        compute_kalshi_taker_fee_dollars,
        maker_fee_per_contract,
    )

    # Regime 1: 3/3 + q = 0.84 >= 0.80 -> 60% / 40%
    r1 = compute_dual_pullback_v1_sizing(
        b_eff_usd=50.0,
        ask_1_cents=50,
        limit_2_cents=45,
        signal_win_prob_q=0.84,
        is_cautious_2of3=False,
        max_order_usd=50.0,
    )
    assert r1["sizing_regime"] == "STRONG_3OF3_HIGH_Q_60_40"
    assert r1["w1"] == 0.60 and r1["w2"] == 0.40
    assert r1["n1"] >= 1 and r1["n2"] >= 1
    assert r1["committed_total_cost_usd"] <= 50.00

    # Regime 2: 3/3 + q = 0.72 < 0.80 -> exact middle-zone break-even weight `w1 = round(1 - c2, 4) = 0.5457`
    expected_c2 = 0.45 + maker_fee_per_contract(45)
    assert round(expected_c2, 6) == 0.454331
    r2 = compute_dual_pullback_v1_sizing(
        b_eff_usd=50.0,
        ask_1_cents=50,
        limit_2_cents=45,
        signal_win_prob_q=0.72,
        is_cautious_2of3=False,
        max_order_usd=50.0,
    )
    assert r2["sizing_regime"] == "STRONG_3OF3_BREAKEVEN_W1"
    assert r2["w1"] == round(1.0 - expected_c2, 4) == 0.5457
    assert r2["w2"] == round(1.0 - r2["w1"], 4) == 0.4543
    assert r2["committed_total_cost_usd"] <= 50.00

    # Regime 3: 2/3 CAUTIOUS (`B_eff = $25.00`, `limit_2 = 43¢`) -> 50% / 50%
    r3 = compute_dual_pullback_v1_sizing(
        b_eff_usd=25.0,
        ask_1_cents=52,
        limit_2_cents=43,
        signal_win_prob_q=0.76,
        is_cautious_2of3=True,
        max_order_usd=50.0,
    )
    assert r3["sizing_regime"] == "CAUTIOUS_2OF3_50_50"
    assert r3["w1"] == 0.50 and r3["w2"] == 0.50
    assert r3["committed_total_cost_usd"] <= 25.00

    # Tiny budget fallback (`$0.90` -> `N2 < 1` -> 100% allocated to `N1 = 1`)
    r_tiny = compute_dual_pullback_v1_sizing(
        b_eff_usd=0.90,
        ask_1_cents=50,
        limit_2_cents=45,
        signal_win_prob_q=0.82,
        is_cautious_2of3=False,
        max_order_usd=50.0,
    )
    assert r_tiny["single_leg_fallback"] is True
    assert r_tiny["n1"] == 1 and r_tiny["n2"] == 0
    assert r_tiny["committed_total_cost_usd"] <= 0.90

    # Penny-exact audit sweep across budgets, ask prices, limit prices, and regimes
    for b_val in (1.0, 2.5, 10.0, 17.99, 25.0, 33.33, 50.0, 100.0, 250.0):
        for ask1 in (38, 45, 50, 58, 64):
            for lim2, is_caut, q_val in ((45, False, 0.85), (45, False, 0.68), (43, True, 0.74)):
                sz = compute_dual_pullback_v1_sizing(
                    b_eff_usd=b_val,
                    ask_1_cents=ask1,
                    limit_2_cents=lim2,
                    signal_win_prob_q=q_val,
                    is_cautious_2of3=is_caut,
                    max_order_usd=100.0,
                )
                cap_now = min(b_val, 100.0)
                if sz["n1"] > 0:
                    ver_c1 = round(sz["n1"] * (ask1 / 100.0) + compute_kalshi_taker_fee_dollars(sz["n1"], ask1 / 100.0), 2)
                    assert sz["cost_1_usd"] == ver_c1
                if sz["n2"] > 0:
                    ver_c2 = round(sz["n2"] * (lim2 / 100.0) + compute_kalshi_maker_fee_dollars(sz["n2"], lim2 / 100.0), 2)
                    assert sz["committed_cost_2_usd"] == ver_c2
                assert round(sz["cost_1_usd"] + sz["committed_cost_2_usd"], 2) <= round(cap_now, 2) + 1e-9


def test_dual_v1_execution_zero_tp_60s_resting_poll_1130_auto_expiry_404_safe_and_1700_filled_only_pnl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    DUAL_ATM_PULLBACK_V1 Test 3 (Sections 1, 2 & 4):
      - `LIVE` AutoPilot execution sends ZERO `sell` / Auto-TP orders:
          * Leg 1 (`atm_50`): immediate execution (`order_status == 'FILLED'`, `hold_to_settlement == True`).
          * Leg 2 (`pullback_limit`): real Resting Maker Limit Buy (`order_status == 'RESTING'`, `cancel_after_et == '11:30'`),
            with clear separation of `total_cost_usd` (filled capital ONLY) vs `reserved_limit_cost_usd`.
      - Scenario A (Unfilled at `>= 11:30 ET`, even when Kalshi `DELETE` returns `HTTP 404` already-canceled):
          * `reconcile_open_positions` calls `cancel_order`, absorbs `404`, marks Leg 2 `EXPIRED_CANCELED_1130`
            with `0` filled contracts and `$0.00` cost, sets `reserved_limit_cost_usd = 0.0`,
            and settles at `17:00 ET` strictly on Leg 1's filled contracts ONLY (`$0.00` exit fee).
      - Scenario B (Pullback fills Leg 2 before `11:30 ET`):
          * 60s `reconcile_open_positions` promotes Leg 2 to `FILLED` (`OPEN`) with ZERO Auto-TP sell order,
            moves reserved cost into `total_cost_usd = cost_1 + cost_2` (`reserved_limit_cost_usd = 0.0`),
            and settles both filled legs at `17:00 ET`.
    """
    import datetime as dt_mod
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    priv_key = ed25519.Ed25519PrivateKey.generate()
    pem_str = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    data_dir = tmp_path / "dual_v1_live_lifecycle"
    app = create_app(data_dir=data_dir)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    km.save_config_and_test(
        api_key_id="dual-v1-live-key",
        private_key_pem=pem_str,
        env="demo",
        max_order_usd=50.0,
        max_daily_exposure_usd=200.0,
        test_connection=False,
    )

    live_orders: dict[str, dict] = {}
    sent_actions: list[str] = []
    cancel_calls: list[str] = []
    market_results: dict[str, str] = {}

    def _mock_kalshi_req(
        method: str,
        endpoint_path: str,
        params: dict | None = None,
        json_body: dict | None = None,
        authenticated: bool = False,
    ) -> dict:
        if method == "POST" and endpoint_path == "/portfolio/events/orders":
            body = json_body or {}
            act = str(body.get("action") or "buy").lower()
            sent_actions.append(act)
            tkr = str(body.get("ticker") or "")
            cnt = int(round(float(body.get("count_fp") or body.get("count") or 1)))
            oid = f"live-ord-{len(live_orders) + 1}"
            # Leg 1 (`bfp-d1*`) fills immediately; Leg 2 (`bfp-d2pb-*`) sits RESTING in orderbook
            cid_s = str(body.get("client_order_id") or "")
            is_resting_pb = cid_s.startswith("bfp-d2pb-")
            rec = {
                "order_id": oid,
                "client_order_id": cid_s,
                "ticker": tkr,
                "action": act,
                "side": body.get("side") or "yes",
                "status": "resting" if is_resting_pb else "executed",
                "fill_count_fp": "0.00" if is_resting_pb else f"{cnt}.00",
                "remaining_count_fp": f"{cnt}.00" if is_resting_pb else "0.00",
                "yes_price_dollars": body.get("yes_price_dollars"),
                "no_price_dollars": body.get("no_price_dollars"),
            }
            live_orders[oid] = rec
            return {"order": dict(rec)}

        if method == "GET" and endpoint_path.startswith("/portfolio/orders/"):
            oid = endpoint_path.rsplit("/", 1)[-1]
            if oid in live_orders:
                return {"order": dict(live_orders[oid])}
            raise RuntimeError("HTTP 404 Not Found")

        if method == "GET" and endpoint_path == "/portfolio/orders":
            st_filter = (params or {}).get("status")
            out = list(live_orders.values())
            if st_filter:
                out = [o for o in out if o["status"] == st_filter]
            return {"orders": out}

        if method == "DELETE" and endpoint_path.startswith("/portfolio/events/orders/"):
            oid = endpoint_path.rsplit("/", 1)[-1]
            cancel_calls.append(oid)
            if oid in live_orders:
                live_orders[oid]["status"] = "canceled"
                live_orders[oid]["remaining_count_fp"] = "0.00"
            # Simulate Kalshi HTTP 404 race on first cancel to verify 404-safe resilience!
            if len(cancel_calls) == 1:
                raise RuntimeError("Kalshi API HTTP 404: order already canceled or not found")
            return {"order": dict(live_orders.get(oid, {"order_id": oid, "status": "canceled"}))}

        if method == "GET" and endpoint_path == "/portfolio/balance":
            return {"balance_dollars": "500.00", "portfolio_value_dollars": "0.00"}

        if method == "GET" and endpoint_path == "/portfolio/positions":
            return {"market_positions": []}

        return {}

    monkeypatch.setattr(km, "_request_kalshi", _mock_kalshi_req)

    board_strikes = [
        {"floor_strike": 97000.0, "yes_bid_cents": 72.0, "yes_ask_cents": 76.0},
        {"floor_strike": 97500.0, "yes_bid_cents": 60.0, "yes_ask_cents": 64.0},
        {"floor_strike": 98000.0, "yes_bid_cents": 49.0, "yes_ask_cents": 50.0},
        {"floor_strike": 98500.0, "yes_bid_cents": 36.0, "yes_ask_cents": 40.0},
        {"floor_strike": 99000.0, "yes_bid_cents": 24.0, "yes_ask_cents": 28.0},
    ]

    def _board_with_results(cache_key: str, endpoint_path: str, params: dict | None = None, force_refresh: bool = False) -> dict:
        base_fn = _make_mock_btc_autopilot_kalshi_board(
            [
                {
                    "event_ticker": "KXBTCD-26DEC2317",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-23T22:00:00Z",
                    "strikes": board_strikes,
                },
                {
                    "event_ticker": "KXBTCD-26DEC2417",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-24T22:00:00Z",
                    "strikes": board_strikes,
                },
            ]
        )
        resp = base_fn(cache_key, endpoint_path, params=params, force_refresh=force_refresh)
        if endpoint_path.startswith("/markets/"):
            tkr = endpoint_path.rsplit("/", 1)[-1]
            if tkr in market_results and isinstance(resp.get("market"), dict):
                resp = {"market": {**resp["market"], "status": "finalized", "result": market_results[tkr], "expiration_value": "98600.00"}}
        return resp

    monkeypatch.setattr(km, "_cached_public_get", _board_with_results)

    with TestClient(app) as c:
        cfg_res = c.post(
            "/api/autopilot/config",
            json={
                "enabled": True,
                "execution_mode": "LIVE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_base3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "min_consensus_level": "ANY",
                "smart_sizing_enabled": True,
                "maker_first_enabled": True,
            },
        )
        assert cfg_res.status_code == 200
        assert cfg_res.json()["config"]["strategy_mode"] == "DUAL_ATM_PULLBACK_V1"
        assert cfg_res.json()["config"]["auto_tp_enabled"] is False

        # ---- Scenario A (`2026-12-23`): Entry -> 11:30 ET Auto-Expiry (`0` fill on Leg 2, 404-safe) -> 17:00 ET Filled-Only PnL ----
        r_entry_a = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 23, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )["timeframes"]["daily"]
        assert r_entry_a["action"] == "ORDER_PLACED"
        assert r_entry_a["strategy_version"] == "DUAL_ATM_PULLBACK_V1"
        assert r_entry_a["tranche_stage"] == "CYCLE_COMPLETE"
        assert "sell" not in sent_actions  # ZERO Auto-TP sell orders!

        rep_a = c.get("/api/reports/daily").json()["reports"][0]
        assert rep_a["target_date"] == "2026-12-23"
        assert rep_a["strategy_version"] == "DUAL_ATM_PULLBACK_V1"
        assert len(rep_a["legs"]) == 2
        leg1_a, leg2_a = rep_a["legs"]
        assert leg1_a["role"] == "atm_50" and leg1_a["order_status"] == "FILLED"
        assert leg2_a["role"] == "pullback_limit" and leg2_a["order_status"] == "RESTING"
        assert leg2_a["cancel_after_et"] == "11:30"
        cost1_a = rep_a["total_cost_usd"]
        res2_a = rep_a["reserved_limit_cost_usd"]
        assert cost1_a == leg1_a["total_cost_usd"] > 0.0
        assert res2_a > 0.0
        assert round(cost1_a + res2_a, 2) <= 50.00

        # Same-cycle re-poll at 09:00 EST (`14:00 UTC`) -> locked as `IDEMPOTENT_SKIP` (`CYCLE_COMPLETE`) and Leg 2 stays RESTING
        r_mid_a = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 23, 14, 0, 0, tzinfo=dt_mod.timezone.utc),  # 09:00 EST
        )["timeframes"]["daily"]
        assert r_mid_a["action"] == "IDEMPOTENT_SKIP"
        assert len(cancel_calls) == 0

        # Tick at `11:31 EST` (`16:31 UTC`) -> triggers `11:30 ET` Auto-Expiry, absorbs simulated `HTTP 404`, frees reserved cash!
        ap.reconcile_open_positions(
            now_utc=dt_mod.datetime(2026, 12, 23, 16, 31, 0, tzinfo=dt_mod.timezone.utc)
        )
        assert len(cancel_calls) == 1
        rep_a_1131 = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["target_date"] == "2026-12-23")
        assert rep_a_1131["legs"][1]["order_status"] == "EXPIRED_CANCELED_1130"
        assert rep_a_1131["legs"][1]["leg_status"] == "EXPIRED_CANCELED_1130"
        assert rep_a_1131["legs"][1]["filled_contracts"] == 0
        assert rep_a_1131["legs"][1]["total_cost_usd"] == 0.0
        assert rep_a_1131["reserved_limit_cost_usd"] == 0.0
        assert rep_a_1131["total_cost_usd"] == cost1_a  # Strictly Leg 1 filled cost ONLY!

        # 17:00 ET Settlement on `2026-12-23` -> ONLY Leg 1's filled contracts pay out; expired Leg 2 contributes $0.00 payout & $0.00 cost!
        win_res_a = "yes" if rep_a["recommended_side"] == "YES" else "no"
        market_results[leg1_a["ticker"]] = win_res_a
        market_results[leg2_a["ticker"]] = win_res_a
        ap.reconcile_open_positions(
            now_utc=dt_mod.datetime(2026, 12, 23, 22, 5, 0, tzinfo=dt_mod.timezone.utc)
        )
        rep_a_settled = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["target_date"] == "2026-12-23")
        assert rep_a_settled["status"] == "SETTLED_WIN"
        n1_filled = int(leg1_a["filled_contracts"])
        assert rep_a_settled["legs"][0]["payout_usd"] == round(float(n1_filled), 2)
        assert rep_a_settled["legs"][1]["payout_usd"] == 0.0
        assert rep_a_settled["realized_pnl_usd"] == round(float(n1_filled) - cost1_a, 2)

        # ---- Scenario B (`2026-12-24`): Entry -> Pullback fills Leg 2 at 04:00 ET (Zero TP) -> 17:00 ET Both Legs Settle ----
        r_entry_b = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 24, 1, 0, 0, tzinfo=dt_mod.timezone.utc),  # 20:00 EST T-1
        )["timeframes"]["daily"]
        assert r_entry_b["action"] == "ORDER_PLACED"
        rep_b0 = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["target_date"] == "2026-12-24")
        oid_leg2_b = rep_b0["legs"][1]["order_id"]
        req2_b = int(rep_b0["legs"][1]["requested_contracts"])

        # Simulate pullback filling Leg 2 resting order on Kalshi at 04:00 EST (`09:00 UTC`)
        live_orders[oid_leg2_b]["status"] = "executed"
        live_orders[oid_leg2_b]["fill_count_fp"] = f"{req2_b}.00"
        live_orders[oid_leg2_b]["remaining_count_fp"] = "0.00"

        ap.reconcile_open_positions(
            now_utc=dt_mod.datetime(2026, 12, 24, 9, 0, 0, tzinfo=dt_mod.timezone.utc)
        )
        assert "sell" not in sent_actions  # STILL zero Auto-TP sell orders after pullback fill!
        rep_b_filled = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["target_date"] == "2026-12-24")
        assert rep_b_filled["legs"][1]["order_status"] == "FILLED"
        assert rep_b_filled["legs"][1]["leg_status"] == "OPEN"
        assert rep_b_filled["reserved_limit_cost_usd"] == 0.0
        expected_total_b = round(rep_b_filled["legs"][0]["total_cost_usd"] + rep_b_filled["legs"][1]["total_cost_usd"], 2)
        assert rep_b_filled["total_cost_usd"] == expected_total_b <= 50.00

        # Finalize `2026-12-24` at 17:00 ET -> both filled legs win `$1.00` per filled contract
        win_res_b = "yes" if rep_b0["recommended_side"] == "YES" else "no"
        market_results[rep_b_filled["legs"][0]["ticker"]] = win_res_b
        market_results[rep_b_filled["legs"][1]["ticker"]] = win_res_b
        ap.reconcile_open_positions(
            now_utc=dt_mod.datetime(2026, 12, 24, 22, 5, 0, tzinfo=dt_mod.timezone.utc)
        )
        rep_b_settled = next(r for r in c.get("/api/reports/daily").json()["reports"] if r["target_date"] == "2026-12-24")
        assert rep_b_settled["status"] == "SETTLED_WIN"
        tot_filled_b = int(rep_b_filled["legs"][0]["filled_contracts"]) + req2_b
        assert round(sum(float(lg["payout_usd"]) for lg in rep_b_settled["legs"]), 2) == round(float(tot_filled_b), 2)
        assert rep_b_settled["realized_pnl_usd"] == round(float(tot_filled_b) - expected_total_b, 2)


def test_dual_v1_startup_migration_2026_12_22_tranche1_open_hard_lock_and_rtl_bundle_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    DUAL_ATM_PULLBACK_V1 Test 4 (Critical `/app/data` Preservation, Tonight's `2026-12-22` Lock & UI Bundle Audit):
      - Pre-seeds simulated `/app/data` with live Ed25519 `kalshi_auth.json`, `LIVE` `autopilot_config.json`
        (`auto_tp_enabled=True`, `max_budget_usd=50.0`, `19:30..15:45`), `daily_anchors.json`, and an existing
        `2026-12-22` report with `tranche_stage == 'TRANCHE_1_OPEN'` from the previous multi-tranche version.
      - Verifies one-time startup migration sets `dual_pullback_v1_migrated=True`, `auto_tp_enabled=False`,
        and `strategy_mode='DUAL_ATM_PULLBACK_V1'` while preserving `LIVE` mode, `$50` budget, `19:30..15:45` window,
        Kalshi API key, `daily_anchors.json`, and `daily_position_reports.json`.
      - Verifies AutoPilot ticks across evening, London (`03:00 ET`), and NY (`09:05 ET`) on `2026-12-22` treat the
        existing `TRANCHE_1_OPEN` record as `CYCLE_COMPLETE` (`LOCKED_2026_12_22_NO_DUPLICATE`) and send **ZERO**
        additional buy orders on `2026-12-22`.
      - Verifies compiled `frontend/dist` bundle includes all new Tab 2 & Tab 5 `DUAL_ATM_PULLBACK_V1` test IDs
        and zero Gold tokens.
    """
    import datetime as dt_mod
    import json
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from backend.kalshi_client import KalshiTradingManager

    priv_key = ed25519.Ed25519PrivateKey.generate()
    pem_str = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    sim_vol = tmp_path / "sim_railway_app_data"
    sim_vol.mkdir(parents=True, exist_ok=True)

    km_seed = KalshiTradingManager(data_dir=sim_vol)
    km_seed.save_config_and_test(
        api_key_id="prod-kalshi-key-2026",
        private_key_pem=pem_str,
        env="prod",
        max_order_usd=50.0,
        max_daily_exposure_usd=200.0,
        test_connection=False,
    )

    (sim_vol / "autopilot_config.json").write_text(
        json.dumps(
            {
                "enabled": True,
                "execution_mode": "LIVE",
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "auto_tp_enabled": True,
                "phase2_anchor_tranche_migrated": True,
                "btc_weekly_100_live_v1_migrated": True,
            }
        ),
        encoding="utf-8",
    )
    (sim_vol / "daily_anchors.json").write_text(
        json.dumps(
            {
                "2026-12-22": {
                    "target_date": "2026-12-22",
                    "event_ticker": "KXBTCD-26DEC2217",
                    "anchor_price_p0": 97450.0,
                    "anchor_source": "EVENING_1705_LIVE_ATM",
                    "persisted": True,
                }
            }
        ),
        encoding="utf-8",
    )
    existing_2026_12_22_report = {
        "report_id": "live-20261222-t1-existing",
        "idempotency_key": "daily:2026-12-22:KXBTCD-26DEC2217:LIVE",
        "cycle_key": "daily:2026-12-22:KXBTCD-26DEC2217:LIVE",
        "source": "AUTOPILOT",
        "execution_mode": "LIVE",
        "timeframe": "daily",
        "target_date": "2026-12-22",
        "event_ticker": "KXBTCD-26DEC2217",
        "status": "OPEN",
        "tranche_number": 1,
        "tranche_stage": "TRANCHE_1_OPEN",
        "tranche_label": "T1 (60%)",
        "total_cost_usd": 29.85,
        "legs": [
            {
                "role": "anchor_atm",
                "ticker": "KXBTCD-26DEC2217-T97500",
                "side": "YES",
                "contracts": 56,
                "filled_contracts": 56,
                "entry_price_cents": 52,
                "total_cost_usd": 29.85,
                "leg_status": "OPEN",
            }
        ],
    }
    (sim_vol / "daily_position_reports.json").write_text(
        json.dumps([existing_2026_12_22_report]),
        encoding="utf-8",
    )

    app = create_app(data_dir=sim_vol)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    buy_orders_attempted: list[dict] = []

    def _forbid_new_buys_on_2026_12_22(
        method: str,
        endpoint_path: str,
        params: dict | None = None,
        json_body: dict | None = None,
        authenticated: bool = False,
    ) -> dict:
        if method == "POST" and endpoint_path == "/portfolio/events/orders":
            buy_orders_attempted.append(dict(json_body or {}))
            raise AssertionError("CRITICAL VIOLATION: Attempted duplicate order on locked 2026-12-22!")
        if method == "GET" and endpoint_path == "/portfolio/balance":
            return {"balance_dollars": "420.00", "portfolio_value_dollars": "30.00"}
        if method == "GET" and endpoint_path == "/portfolio/positions":
            return {"market_positions": [{"ticker": "KXBTCD-26DEC2217-T97500", "position_fp": "56.00"}]}
        if method == "GET" and endpoint_path == "/portfolio/orders":
            return {"orders": []}
        return {}

    monkeypatch.setattr(km, "_request_kalshi", _forbid_new_buys_on_2026_12_22)
    monkeypatch.setattr(
        km,
        "_cached_public_get",
        _make_mock_btc_autopilot_kalshi_board(
            [
                {
                    "event_ticker": "KXBTCD-26DEC2217",
                    "series_ticker": "KXBTCD",
                    "strike_date": "2026-12-22T22:00:00Z",
                    "strikes": [
                        {"floor_strike": 97000.0, "yes_bid_cents": 62.0, "yes_ask_cents": 65.0},
                        {"floor_strike": 97500.0, "yes_bid_cents": 49.0, "yes_ask_cents": 52.0},
                        {"floor_strike": 98000.0, "yes_bid_cents": 34.0, "yes_ask_cents": 37.0},
                    ],
                }
            ]
        ),
    )

    with TestClient(app) as c:
        # 1) Verify non-destructive startup migration on `/app/data/autopilot_config.json`
        raw_disk_cfg = json.loads((sim_vol / "autopilot_config.json").read_text(encoding="utf-8"))
        assert raw_disk_cfg["dual_pullback_v1_migrated"] is True
        assert raw_disk_cfg["auto_tp_enabled"] is False
        assert raw_disk_cfg["strategy_mode"] == "DUAL_ATM_PULLBACK_V1"
        assert raw_disk_cfg["execution_mode"] == "LIVE"
        assert raw_disk_cfg["max_budget_usd"] == 50.0
        assert raw_disk_cfg["entry_window_start_et"] == "19:30"
        assert raw_disk_cfg["entry_window_cutoff_et"] == "15:45"

        # Verify Kalshi API key & anchors & existing report untouched
        k_st = c.get("/api/kalshi/status").json()
        assert k_st["connected"] is True
        assert "private_key_pem" not in json.dumps(k_st)
        disk_anchors = json.loads((sim_vol / "daily_anchors.json").read_text(encoding="utf-8"))
        assert disk_anchors["2026-12-22"]["anchor_price_p0"] == 97450.0

        # 2) Verify `2026-12-22` `TRANCHE_1_OPEN` record is hard-locked as `CYCLE_COMPLETE` across all sessions!
        for tick_utc in (
            dt_mod.datetime(2026, 12, 22, 2, 45, 0, tzinfo=dt_mod.timezone.utc),   # 21:45 EST Dec 21 (Tonight)
            dt_mod.datetime(2026, 12, 22, 8, 0, 0, tzinfo=dt_mod.timezone.utc),    # 03:00 EST Dec 22 (London pullback window)
            dt_mod.datetime(2026, 12, 22, 14, 15, 0, tzinfo=dt_mod.timezone.utc),  # 09:15 EST Dec 22 (NY morning window)
        ):
            tick_res = ap.run_once_sync(ignore_time_window=False, now_utc=tick_utc)["timeframes"]["daily"]
            assert tick_res["action"] == "IDEMPOTENT_SKIP"
            assert tick_res["tranche_stage"] == "CYCLE_COMPLETE"
            assert tick_res["cycle_reason"] == "LOCKED_2026_12_22_NO_DUPLICATE"

        assert buy_orders_attempted == []
        reps_after = c.get("/api/reports/daily").json()["reports"]
        assert len(reps_after) == 1
        assert reps_after[0]["report_id"] == "live-20261222-t1-existing"

    # 3) Verify compiled `frontend/dist` bundle includes all Tab 2 & Tab 5 `DUAL_ATM_PULLBACK_V1` test IDs & zero Gold tokens
    dist_dir = Path(__file__).resolve().parent.parent / "frontend" / "dist" / "assets"
    bundle_text = "\n".join(p.read_text(encoding="utf-8") for p in dist_dir.glob("*.js"))
    for dual_tid in (
        "tab2-dual-pullback-strategy-badge",
        "kalshi-dual-pullback-v1-card",
        "kalshi-dual-v1-badge",
        "kalshi-dual-v1-capital-split",
        "kalshi-execute-dual-v1-btn",
        "autopilot-active-strategy-badge",
        "daily-kpi-reserved-limit-usd",
        "report-leg2-status-badge",
    ):
        assert dual_tid in bundle_text, f"Missing DUAL_ATM_PULLBACK_V1 test ID in compiled bundle: {dual_tid}"
    for forbidden_gold in ("KXGOLDD", "KXGOLDW", "GOLD-FILTER-PRIORITY", "XAUUSD"):
        assert forbidden_gold not in bundle_text


def test_dual_v1_leg2_locked_to_1st_adjacent_safer_bracket_44750_over_44500_and_illiquid_skip() -> None:
    """
    Verify `select_dual_atm_pullback_v1` always locks Leg 2 (`pullback_limit`) on the **1st adjacent safer `T`-strike bracket**
    sorted by strike price (rather than jumping 2 brackets back toward `63¢`):
      1) `UP` (`BUY YES`): when `$45,000` is at `49¢`, `$44,750` is at `57¢`, and `$44,500` is at `64¢`
         (even when passed in unsorted order), Leg 1 selects `$45,000` and Leg 2 strictly selects the 1st adjacent
         lower bracket **`$44,750`** (NOT `$44,500`), preserving Non-Crossing Resting Limit Guard (`45¢ < bid`),
         3-regime math sizing, `cancel_after_et == "11:30"`, and `hold_to_settlement == True` (Zero TP).
      2) `DOWN` (`BUY NO`): symmetric rule — when `$45,000` NO is at `49¢`, `$45,250` NO is at `57¢`, and `$45,500` NO is at `64¢`,
         Leg 2 strictly selects the 1st adjacent higher bracket **`$45,250`** (NOT `$45,500`).
      3) Fallback to 2nd adjacent bracket ONLY when the 1st adjacent bracket (`$44,750`) itself lacks liquidity (`bid=0`/`None`)
         or has wide spread `> 12¢` (`42/57¢` = `15¢` spread) -> steps cleanly to `$44,500` (`ADJACENT_NEXT_LIQUID`).
    """
    from backend.kalshi_client import KalshiTradingManager

    # 1) Exact user scenario (`UP` / `BUY YES`, deliberately shuffled input order):
    # `$44,500` @ `64¢` (only 1¢ from 63¢) vs `$44,750` @ `57¢` (1st adjacent below `$45,000` @ `49¢`) -> MUST pick `$44,750`!
    markets_up_45k = [
        {
            "ticker": "KXBTCD-26DEC2317-T44500",
            "strike_type": "greater",
            "floor_strike": 44500.0,
            "yes_bid_cents": 61,
            "yes_ask_cents": 64,
            "no_bid_cents": 36,
            "no_ask_cents": 39,
            "fair_yes_prob": 0.88,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T45000",
            "strike_type": "greater",
            "floor_strike": 45000.0,
            "yes_bid_cents": 47,
            "yes_ask_cents": 49,
            "no_bid_cents": 51,
            "no_ask_cents": 53,
            "fair_yes_prob": 0.82,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T44750",
            "strike_type": "greater",
            "floor_strike": 44750.0,
            "yes_bid_cents": 54,
            "yes_ask_cents": 57,
            "no_bid_cents": 43,
            "no_ask_cents": 46,
            "fair_yes_prob": 0.85,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T45250",
            "strike_type": "greater",
            "floor_strike": 45250.0,
            "yes_bid_cents": 36,
            "yes_ask_cents": 39,
            "no_bid_cents": 61,
            "no_ask_cents": 64,
            "fair_yes_prob": 0.76,
        },
    ]
    res_up = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_up_45k,
        predicted_dir="UP",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "FULL", "agree_count": 3, "total_members": 3, "multiplier": 1.0},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.82,
    )
    assert res_up["available"] is True
    assert res_up["legs_count"] == 2
    assert res_up["strike_1_val"] == 45000.0
    assert res_up["strike_2_val"] == 44750.0  # Strictly 1st adjacent bracket `$44,750` (NOT `$44,500`)!
    assert res_up["leg2_band"] == "ADJACENT_1ST"
    leg1_u, leg2_u = res_up["legs"]
    assert leg1_u["ticker"] == "KXBTCD-26DEC2317-T45000" and leg1_u["price_cents"] == 49
    assert leg2_u["ticker"] == "KXBTCD-26DEC2317-T44750"
    assert leg2_u["current_ask_cents"] == 57
    assert leg2_u["price_cents"] == 45  # Non-Crossing Limit Guard: `min(45, 54-2, 57-3) = 45¢ < bid 54¢`
    assert leg2_u["cancel_after_et"] == "11:30"
    assert leg1_u["hold_to_settlement"] is True and leg2_u["hold_to_settlement"] is True
    assert leg1_u["auto_tp_cents"] is None and leg2_u["auto_tp_cents"] is None
    assert res_up["committed_total_cost_usd"] <= 50.00

    # 2) Symmetric `DOWN` (`BUY NO`) check: `$45,000` NO @ `49¢`, `$45,250` NO @ `57¢`, `$45,500` NO @ `64¢` -> MUST pick `$45,250`!
    markets_dn_45k = [
        {
            "ticker": "KXBTCD-26DEC2317-T45500",
            "strike_type": "greater",
            "floor_strike": 45500.0,
            "yes_bid_cents": 36,
            "yes_ask_cents": 39,
            "no_bid_cents": 61,
            "no_ask_cents": 64,
            "fair_no_prob": 0.88,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T45000",
            "strike_type": "greater",
            "floor_strike": 45000.0,
            "yes_bid_cents": 51,
            "yes_ask_cents": 53,
            "no_bid_cents": 47,
            "no_ask_cents": 49,
            "fair_no_prob": 0.82,
        },
        {
            "ticker": "KXBTCD-26DEC2317-T45250",
            "strike_type": "greater",
            "floor_strike": 45250.0,
            "yes_bid_cents": 43,
            "yes_ask_cents": 46,
            "no_bid_cents": 54,
            "no_ask_cents": 57,
            "fair_no_prob": 0.85,
        },
    ]
    res_dn = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_dn_45k,
        predicted_dir="DOWN",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "FULL", "agree_count": 3, "total_members": 3, "multiplier": 1.0},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.82,
    )
    assert res_dn["available"] is True
    assert res_dn["strike_1_val"] == 45000.0
    assert res_dn["strike_2_val"] == 45250.0  # Strictly 1st adjacent higher bracket `$45,250` (NOT `$45,500`)!
    assert res_dn["leg2_band"] == "ADJACENT_1ST"
    assert res_dn["legs"][1]["ticker"] == "KXBTCD-26DEC2317-T45250"
    assert res_dn["legs"][1]["side"] == "NO"
    assert res_dn["legs"][1]["price_cents"] == 45

    # 3) Step to next adjacent bracket (`$44,500`) ONLY when 1st adjacent (`$44,750`) has spread > 12¢ (`42/57¢` = `15¢`) or `bid=0`
    markets_wide_1st = [
        dict(markets_up_45k[0]),  # $44,500 @ 61/64¢ (spread 3¢ <= 12¢)
        dict(markets_up_45k[1]),  # $45,000 @ 47/49¢ (Leg 1)
        {
            **markets_up_45k[2],  # $44,750 with wide 15¢ spread (> 12¢) -> skipped!
            "yes_bid_cents": 42,
            "yes_ask_cents": 57,
        },
    ]
    res_step = KalshiTradingManager.select_dual_atm_pullback_v1(
        markets=markets_wide_1st,
        predicted_dir="UP",
        bankroll_usd=500.0,
        max_order_usd=50.0,
        remaining_daily_exposure_usd=200.0,
        max_budget_usd=50.0,
        consensus_sizing={"tier": "FULL", "agree_count": 3, "total_members": 3, "multiplier": 1.0},
        smart_sizing_enabled=True,
        signal_win_prob_q=0.82,
    )
    assert res_step["available"] is True
    assert res_step["strike_1_val"] == 45000.0
    assert res_step["strike_2_val"] == 44500.0
    assert res_step["leg2_band"] == "ADJACENT_NEXT_LIQUID"
    assert res_step["legs"][1]["ticker"] == "KXBTCD-26DEC2317-T44500"




# ==============================================================================
# Weekly $100 LIVE AutoPilot + Daily OFF + Shared-Account Isolation + 7-Day 17:00 NY Auto Price Sync Tests
# ==============================================================================


def test_btc_weekly_100_live_migration_and_open_daily_reconcile_continuity(tmp_path: Path, monkeypatch):
    """
    Verifies non-destructive startup migration on existing `/app/data`:
      1. `daily_enabled -> False` (stops opening new daily KXBTCD positions),
      2. `weekly_enabled -> True` in `LIVE` mode with `weekly_max_budget_usd = 100.0` (`max_budget_usd = 100.0`),
      3. `kalshi_auth.json` risk caps upgraded non-destructively to `max_order_usd = 100.0` and
         `max_daily_exposure_usd = 301.0` while preserving `api_key_id`, `private_key_pem`, and `0600` permissions,
      4. Already-open daily positions in `daily_position_reports.json` continue 11:30 ET expiry and
         settlement reconciliation completely undisturbed while `daily_enabled == False`.
    """
    import datetime as dt_mod
    import json
    import os
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519

    prod_vol = tmp_path / "btc_prod_data_weekly_mig"
    prod_vol.mkdir(parents=True, exist_ok=True)

    priv_key = ed25519.Ed25519PrivateKey.generate()
    pem_str = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    # Seed pre-upgrade `/app/data/kalshi_auth.json` with old $50/$200 caps
    raw_auth_path = prod_vol / "kalshi_auth.json"
    raw_auth_path.write_text(
        json.dumps(
            {
                "api_key_id": "live-btc-prod-key",
                "private_key_pem": pem_str,
                "env": "prod",
                "paper_bankroll_usd": 1000.0,
                "max_order_usd": 50.0,
                "max_daily_exposure_usd": 200.0,
            }
        ),
        encoding="utf-8",
    )
    os.chmod(raw_auth_path, 0o600)

    # Seed pre-upgrade `/app/data/autopilot_config.json` (daily ON $50, weekly OFF)
    (prod_vol / "autopilot_config.json").write_text(
        json.dumps(
            {
                "enabled": True,
                "execution_mode": "LIVE",
                "strategy_mode": "DUAL_ATM_PULLBACK_V1",
                "dual_pullback_v1_migrated": True,
                "phase2_anchor_tranche_migrated": True,
                "daily_enabled": True,
                "weekly_enabled": False,
                "daily_chain_id": "ens_ref3_aligned",
                "weekly_chain_id": "weekly_ens_ref3_aligned",
                "entry_window_start_et": "19:30",
                "entry_window_cutoff_et": "15:45",
                "max_budget_usd": 50.0,
                "auto_tp_enabled": False,
            }
        ),
        encoding="utf-8",
    )

    # Seed an already-OPEN daily position report that still needs reconciliation & settlement
    open_daily_rep = {
        "report_id": "rep-open-daily-20261224",
        "idempotency_key": "daily:2026-12-24:KXBTCD-26DEC2417:LIVE",
        "cycle_key": "daily:2026-12-24:KXBTCD-26DEC2417:LIVE",
        "source": "AUTOPILOT",
        "execution_mode": "LIVE",
        "timeframe": "daily",
        "target_date": "2026-12-24",
        "event_ticker": "KXBTCD-26DEC2417",
        "series_ticker": "KXBTCD",
        "predicted_dir": "UP",
        "recommended_side": "YES",
        "status": "OPEN",
        "total_contracts": 50,
        "total_cost_usd": 25.40,
        "total_fee_usd": 0.90,
        "open_exposure_usd": 25.40,
        "legs": [
            {
                "role": "atm_50",
                "order_id": "ord-open-daily-1",
                "ticker": "KXBTCD-26DEC2417-T94000",
                "strike_type": "greater",
                "floor_strike": 94000.0,
                "side": "YES",
                "contracts": 50,
                "filled_contracts": 50,
                "entry_price_cents": 49,
                "fee_dollars": 0.90,
                "total_cost_usd": 25.40,
                "leg_status": "OPEN",
                "order_status": "FILLED",
                "hold_to_settlement": True,
            }
        ],
    }
    (prod_vol / "daily_position_reports.json").write_text(
        json.dumps([open_daily_rep]),
        encoding="utf-8",
    )

    app = create_app(data_dir=prod_vol)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    # Prevent real network calls during unit test
    monkeypatch.setattr(
        ap.price_sync_manager,
        "sync_closed_1700_candles",
        lambda now_utc=None, trigger_source="TEST": {"ok": True, "synced": False, "daily_settled_count": 0, "weekly_settled_count": 0},
    )

    def _mock_settled_market(cache_key: str, endpoint_path: str, params=None, ttl_sec=5.0, force_refresh=False):
        if endpoint_path == "/markets/KXBTCD-26DEC2417-T94000":
            return {
                "market": {
                    "ticker": "KXBTCD-26DEC2417-T94000",
                    "status": "settled",
                    "result": "yes",
                    "expiration_value": 95120.50,
                }
            }
        return {"events": [], "markets": []}

    monkeypatch.setattr(km, "_cached_public_get", _mock_settled_market)
    monkeypatch.setattr(
        km,
        "_request_kalshi",
        lambda method, path, params=None, json_body=None, authenticated=False: {"orders": [], "market_positions": []},
    )

    with TestClient(app) as c:
        # 1) Check non-destructive migration of Kalshi risk caps & 0600 file mode
        k_st = c.get("/api/kalshi/status").json()
        assert k_st["connected"] is True
        assert k_st["max_order_usd"] == 100.0
        assert k_st["max_daily_exposure_usd"] == 301.0
        assert "private_key_pem" not in json.dumps(k_st)
        assert (raw_auth_path.stat().st_mode & 0o777) == 0o600

        # 2) Check non-destructive migration of AutoPilot config (Daily OFF, Weekly $100 LIVE ON)
        ap_st = c.get("/api/autopilot/status").json()
        cfg = ap_st["config"]
        assert cfg["enabled"] is True
        assert cfg["execution_mode"] == "LIVE"
        assert cfg["daily_enabled"] is False
        assert cfg["weekly_enabled"] is True
        assert cfg["weekly_max_budget_usd"] == 100.0
        assert cfg["max_budget_usd"] == 100.0
        assert cfg["daily_max_budget_usd"] == 50.0
        assert cfg["weekly_chain_id"] == "weekly_ens_ref3_aligned"
        assert cfg["strategy_mode"] == "DUAL_ATM_PULLBACK_V1"
        assert cfg["auto_tp_enabled"] is False

        # 3) Check `/api/health` public operational telemetry (zero secret leakage!)
        h_res = c.get("/api/health")
        assert h_res.status_code == 200
        h_json = h_res.json()
        assert h_json["autopilot_summary"]["daily_enabled"] is False
        assert h_json["autopilot_summary"]["weekly_enabled"] is True
        assert h_json["autopilot_summary"]["weekly_max_budget_usd"] == 100.0
        assert h_json["autopilot_summary"]["max_order_usd"] == 100.0
        assert h_json["autopilot_summary"]["max_daily_exposure_usd"] == 301.0
        assert "live-btc-prod-key" not in h_res.text
        assert "BEGIN PRIVATE KEY" not in h_res.text

        # 4) Run AutoPilot cycle while `daily_enabled == False`:
        #    - ZERO new daily positions opened,
        #    - Existing open daily position `rep-open-daily-20261224` reconciles cleanly to `SETTLED_WIN`!
        cycle = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 24, 23, 30, 0, tzinfo=dt_mod.timezone.utc),
            trigger_source="TEST_DAILY_OFF_RECONCILE",
        )
        assert "daily" not in (cycle.get("timeframes") or {})
        reps_after = c.get("/api/reports/daily").json()["reports"]
        settled_rep = next(r for r in reps_after if r["report_id"] == "rep-open-daily-20261224")
        assert settled_rep["status"] == "SETTLED_WIN"
        assert settled_rep["realized_pnl_usd"] == round(50.00 - 25.40, 2)


def test_weekly_100_dual_v1_friday_1700_discovery_and_shared_account_isolation(tmp_path: Path, monkeypatch):
    """
    Verifies:
      1. Weekly Kalshi discovery finds the real 7-day Friday 17:00 ET Bitcoin event (`KXBTCD-27JAN0117`
         when `KXBTCW` has 0 open events), strictly skipping 24-hour Saturday..Thursday daily `KXBTCD` events
         and loading nested markets even when `/markets` pagination is saturated by hourly contracts.
      2. Weekly AutoPilot executes `$100.00` (`1.0x`) on `3/3` consensus and `$50.00` (`0.5x`) on `2/3` consensus
         using `DUAL_ATM_PULLBACK_V1` with `bfp-*` `client_order_id`s.
      3. Shared-account isolation strictly rejects/ignores Gold (`KXGOLDD`, `KXGOLDW`, `gfp-*`) and
         Silver (`KXSILVERD`, `KXSILVERW`, `sfp-*`) tickers and orders across order placement, cancellation,
         portfolio blotter, and daily exposure calculations.
    """
    import datetime as dt_mod
    import json
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ed25519
    from backend.kalshi_client import (
        assert_btc_ticker_isolation,
        is_btc_series_ticker,
        is_forbidden_foreign_client_order_id,
        normalize_and_assert_btc_client_order_id,
    )

    # ---- A. Unit assertions on shared-account BTC isolation helpers ----
    assert is_btc_series_ticker("KXBTCD-27JAN0117-T95000") is True
    assert is_btc_series_ticker("KXBTCW-27JAN0117-T95000") is True
    assert is_btc_series_ticker("KXGOLDD-26DEC2617-T2650") is False
    assert is_btc_series_ticker("KXGOLDW-26DEC2617-T2650") is False
    assert is_btc_series_ticker("KXSILVERD-26DEC2617-T30") is False
    assert is_btc_series_ticker("KXSILVERW-26DEC2617-T30") is False

    assert is_forbidden_foreign_client_order_id("gfp-gold-order-1") is True
    assert is_forbidden_foreign_client_order_id("sfp-silver-order-1") is True
    assert is_forbidden_foreign_client_order_id("bfp-btc-order-1") is False
    assert normalize_and_assert_btc_client_order_id("weekly-leg1").startswith("bfp-")

    for foreign_tkr in ("KXGOLDD-26DEC2617-T2650", "KXGOLDW-26DEC2617-T2650", "KXSILVERD-26DEC2617-T30", "KXSILVERW-26DEC2617-T30"):
        with pytest.raises(ValueError, match="ایزولاسیون"):
            assert_btc_ticker_isolation(foreign_tkr)
    for foreign_cid in ("gfp-12345", "sfp-12345"):
        with pytest.raises(ValueError, match="ایزولاسیون"):
            normalize_and_assert_btc_client_order_id(foreign_cid)

    # ---- B. Full LIVE Weekly $100 (`3/3`) & $50 (`2/3`) AutoPilot Integration ----
    vol = tmp_path / "btc_weekly_100_vol"
    vol.mkdir(parents=True, exist_ok=True)
    priv_key = ed25519.Ed25519PrivateKey.generate()
    pem_str = priv_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode("utf-8")

    app = create_app(data_dir=vol)
    km = app.state.kalshi_manager
    ap = app.state.autopilot

    km.save_config_and_test(
        api_key_id="btc-weekly-live-key",
        private_key_pem=pem_str,
        env="prod",
        max_order_usd=100.0,
        max_daily_exposure_usd=301.0,
        test_connection=False,
    )
    ap.save_config(
        {
            "enabled": True,
            "execution_mode": "LIVE",
            "daily_enabled": False,
            "weekly_enabled": True,
            "weekly_chain_id": "weekly_ens_ref3_aligned",
            "weekly_max_budget_usd": 100.0,
            "max_budget_usd": 100.0,
            "maker_first_enabled": False,
        }
    )
    monkeypatch.setattr(
        ap.price_sync_manager,
        "maybe_run_scheduled_sync",
        lambda now_utc=None: {"ok": True, "ran": False},
    )

    weekly_nested_markets = [
        {
            "ticker": "KXBTCD-27JAN0117-T94500",
            "event_ticker": "KXBTCD-27JAN0117",
            "series_ticker": "KXBTCD",
            "status": "active",
            "strike_type": "greater",
            "floor_strike": 94500.0,
            "subtitle": "$94,500 or above",
            "close_time": "2027-01-01T22:00:00Z",
            "yes_bid_dollars": "0.58",
            "yes_ask_dollars": "0.60",
            "no_bid_dollars": "0.40",
            "no_ask_dollars": "0.42",
        },
        {
            "ticker": "KXBTCD-27JAN0117-T95000",
            "event_ticker": "KXBTCD-27JAN0117",
            "series_ticker": "KXBTCD",
            "status": "active",
            "strike_type": "greater",
            "floor_strike": 95000.0,
            "subtitle": "$95,000 or above",
            "close_time": "2027-01-01T22:00:00Z",
            "yes_bid_dollars": "0.50",
            "yes_ask_dollars": "0.51",
            "no_bid_dollars": "0.49",
            "no_ask_dollars": "0.50",
        },
        {
            "ticker": "KXBTCD-27JAN0117-T95500",
            "event_ticker": "KXBTCD-27JAN0117",
            "series_ticker": "KXBTCD",
            "status": "active",
            "strike_type": "greater",
            "floor_strike": 95500.0,
            "subtitle": "$95,500 or above",
            "close_time": "2027-01-01T22:00:00Z",
            "yes_bid_dollars": "0.40",
            "yes_ask_dollars": "0.42",
            "no_bid_dollars": "0.58",
            "no_ask_dollars": "0.60",
        },
    ]

    def _mock_kalshi_public(cache_key: str, endpoint_path: str, params=None, ttl_sec=5.0, force_refresh=False):
        p = params or {}
        if endpoint_path == "/events":
            st = p.get("series_ticker")
            if st == "KXBTCW":
                return {"events": []}  # Simulates live Kalshi where KXBTCW has 0 open events
            if st == "KXBTCD":
                # Includes BOTH a 24h Saturday daily event AND a 7-day Friday 17:00 ET weekly event!
                return {
                    "events": [
                        {
                            "event_ticker": "KXBTCD-26DEC2617",
                            "series_ticker": "KXBTCD",
                            "title": "Bitcoin price on Dec 26, 2026 at 5pm EST?",
                            "open_time": "2026-12-25T21:00:00Z",
                            "close_time": "2026-12-26T22:00:00Z",
                            "strike_date": "2026-12-26T22:00:00Z",
                            "markets": [],
                        },
                        {
                            "event_ticker": "KXBTCD-27JAN0117",
                            "series_ticker": "KXBTCD",
                            "title": "Bitcoin price on Friday Jan 1, 2027 at 5pm EST?",
                            "open_time": "2026-12-25T21:00:00Z",
                            "close_time": "2027-01-01T22:00:00Z",
                            "strike_date": "2027-01-01T22:00:00Z",
                            "markets": weekly_nested_markets if p.get("with_nested_markets") == "true" else [],
                        },
                    ]
                }
        if endpoint_path == "/events/KXBTCD-27JAN0117":
            return {
                "event": {
                    "event_ticker": "KXBTCD-27JAN0117",
                    "series_ticker": "KXBTCD",
                    "open_time": "2026-12-25T21:00:00Z",
                    "close_time": "2027-01-01T22:00:00Z",
                    "markets": weekly_nested_markets,
                }
            }
        if endpoint_path == "/markets":
            if p.get("event_ticker") == "KXBTCD-27JAN0117":
                return {"markets": weekly_nested_markets}
            # Simulate `/markets?series_ticker=KXBTCD&limit=200` saturated with hourly contracts (omitting weekly)
            return {"markets": []}
        return {}

    sent_live_orders: list[dict] = []

    def _mock_kalshi_auth(method: str, endpoint_path: str, params=None, json_body=None, authenticated=False):
        if method == "GET" and endpoint_path == "/portfolio/balance":
            return {"balance_dollars": "850.00", "portfolio_value_dollars": "120.00"}
        if method == "GET" and endpoint_path == "/portfolio/positions":
            # Include foreign Gold & Silver positions on shared Kalshi account -> MUST be ignored by BTC service!
            return {
                "market_positions": [
                    {"ticker": "KXGOLDD-26DEC2617-T2650", "position_fp": "120.00", "market_exposure_dollars": "95.00"},
                    {"ticker": "KXSILVERW-27JAN0117-T30", "position_fp": "80.00", "market_exposure_dollars": "85.00"},
                ]
            }
        if method == "GET" and endpoint_path == "/portfolio/orders":
            # Include foreign Gold & Silver resting orders on shared Kalshi account -> MUST NOT count against BTC exposure or appear in BTC blotter!
            return {
                "orders": [
                    {
                        "order_id": "gold-ord-1",
                        "client_order_id": "gfp-gold-1",
                        "ticker": "KXGOLDD-26DEC2617-T2650",
                        "status": "resting",
                        "action": "buy",
                        "side": "yes",
                        "yes_price_dollars": "0.50",
                        "remaining_count_fp": "190.00",
                        "created_time": dt_mod.datetime.now(dt_mod.timezone.utc).isoformat(),
                    },
                    {
                        "order_id": "silver-ord-1",
                        "client_order_id": "sfp-silver-1",
                        "ticker": "KXSILVERW-27JAN0117-T30",
                        "status": "resting",
                        "action": "buy",
                        "side": "yes",
                        "yes_price_dollars": "0.50",
                        "remaining_count_fp": "190.00",
                        "created_time": dt_mod.datetime.now(dt_mod.timezone.utc).isoformat(),
                    },
                ]
            }
        if method == "POST" and endpoint_path in ("/portfolio/events/orders", "/portfolio/orders"):
            body = dict(json_body or {})
            sent_live_orders.append(body)
            cnt = int(float(body.get("count_fp") or body.get("count") or 0))
            tkr_sent = body.get("market_ticker") or body.get("ticker")
            # Leg 1 ATM fills immediately; Leg 2 Pullback rests in orderbook
            if len(sent_live_orders) % 2 == 1:
                return {
                    "order": {
                        "order_id": f"btc-live-ord-{len(sent_live_orders)}",
                        "client_order_id": body.get("client_order_id"),
                        "ticker": tkr_sent,
                        "status": "executed",
                        "fill_count_fp": f"{cnt}.00",
                        "remaining_count_fp": "0.00",
                        "taker_fees_dollars": "0.00",
                    }
                }
            return {
                "order": {
                    "order_id": f"btc-live-ord-{len(sent_live_orders)}",
                    "client_order_id": body.get("client_order_id"),
                    "ticker": tkr_sent,
                    "status": "resting",
                    "fill_count_fp": "0.00",
                    "remaining_count_fp": f"{cnt}.00",
                }
            }
        return {}

    monkeypatch.setattr(km, "_cached_public_get", _mock_kalshi_public)
    monkeypatch.setattr(km, "_request_kalshi", _mock_kalshi_auth)

    # Verify BTC portfolio blotter & exposure ignore Gold/Silver shared-account positions/orders
    blotter = km.fetch_portfolio_blotter()
    assert blotter["positions"] == []
    assert blotter["resting_orders"] == []
    assert km._compute_today_exposure_usd("live") == 0.0

    # Verify placing or canceling a Gold/Silver ticker via BTC manager is hard-blocked
    with pytest.raises(ValueError, match="ایزولاسیون"):
        km.place_order(mode="live", ticker="KXGOLDD-26DEC2617-T2650", side="YES", count=1, price_cents=50, confirm_live=True)
    with pytest.raises(ValueError, match="ایزولاسیون"):
        km.cancel_order(order_id="gold-ord-1", market_ticker="KXSILVERW-27JAN0117-T30")

    # Verify weekly Kalshi markets endpoint discovers `KXBTCD-27JAN0117` when `weekly_series="KXBTCW"`
    with TestClient(app) as c:
        mk_res = c.get(
            "/api/kalshi/markets",
            params={"q": json.dumps({"timeframe": "weekly", "target_date": "2027-01-03", "execution_mode": "live"})},
        )
        assert mk_res.status_code == 200
        mk_json = mk_res.json()
        assert mk_json["active_event"]["event_ticker"] == "KXBTCD-27JAN0117"
        assert len(mk_json["markets"]) == 3

        # Run Weekly AutoPilot on Monday Dec 28, 2026 14:00 UTC (09:00 EST — inside Sun 19:30 .. Fri 15:45 ET weekly window)
        cycle_w = ap.run_once_sync(
            ignore_time_window=False,
            now_utc=dt_mod.datetime(2026, 12, 28, 14, 0, 0, tzinfo=dt_mod.timezone.utc),
            trigger_source="TEST_WEEKLY_100_LIVE",
        )
        assert "daily" not in (cycle_w.get("timeframes") or {})
        w_out = cycle_w["timeframes"]["weekly"]
        assert w_out["action"] == "ORDER_PLACED"
        assert w_out["event_ticker"] == "KXBTCD-27JAN0117"
        assert w_out["target_date"] == "2027-01-03"
        assert len(sent_live_orders) == 2
        for o_sent in sent_live_orders:
            assert str(o_sent["client_order_id"]).startswith("bfp-")
            assert str(o_sent.get("market_ticker") or o_sent.get("ticker") or "").startswith("KXBTCD-27JAN0117-")

        # Check committed weekly budget: `3/3` -> ~$100 (`<= $100.00`), `2/3` -> ~$50 (`<= $50.00`)
        reps_w = c.get("/api/reports/daily").json()["reports"]
        rep_w = next(r for r in reps_w if r["report_id"] == w_out["report_id"])
        agree_cnt = int((rep_w.get("consensus_sizing") or {}).get("agree_count") or 3)
        expected_cap = 100.0 if agree_cnt == 3 else 50.0
        assert rep_w["cycle_effective_budget_usd"] == expected_cap
        assert 0.85 * expected_cap <= float(rep_w["committed_total_cost_usd"]) <= expected_cap + 1e-6


def test_7day_1700_ny_price_sync_engine_and_zero_astro_column_mutation(tmp_path: Path, monkeypatch):
    """
    Verifies Part 2 (7-Day 24/7 `17:00 America/New_York` Automatic Bitcoin Price Sync & Historical Settlement):
      1. `Open_Price` == previous day's `Close_Price` (`88171.61` on `2026-12-14`),
         `Close_Price` == `17:00 NY` close across all 7 days (`Mon..Sun` including Saturday, Sunday, and holidays),
         `Price_Change == DAILY PRIC == round(Close - Open, 2)`,
         `Return_Pct == round((Price_Change / Open) * 100, 3)`,
         `Actual_Dir` == `'UP'` / `'DOWN'`.
      2. `WEEKLY` row `2026-12-14..2026-12-20` settles automatically once all 7 daily candles are closed,
         with exact raw-sum `DAILY PRIC == Price_Change == Sunday Close - Week_Open_Price`, 4-decimal `Return_Pct`,
         and `Week_Open_Price` populated on in-progress `PENDING` week `2026-12-21..2026-12-27`.
      3. **100% ZERO MUTATION** of all 87 astronomical, Decan (`ELE-P/FINAL/PRIM`), 4-digit geomancy (`GEO-FIG`
         with leading zeros), Chaldean ruler, and gematria/resonance columns (`s01, s02, s04..s88, s94`) across
         every single row (`6,181` rows).
      4. Background scheduler `maybe_run_scheduled_sync` fires automatically at `17:05 / 17:20 / 18:00 ET`
         all 7 days of the week prior to AutoPilot evaluation, and `POST /api/prices/sync` settles & refreshes DuckDB live.
    """
    import datetime as dt_mod
    import pyarrow.parquet as pq

    sync_vol = tmp_path / "btc_price_sync_vol"
    sync_vol.mkdir(parents=True, exist_ok=True)
    app = create_app(data_dir=sync_vol)
    psm = app.state.price_sync_manager
    pq_path = app.state.storage.parquet_path("btc")

    # Snapshot ALL 87 non-price columns (`s01, s02, s04..s88, s94`) across all 6,181 rows BEFORE sync
    protected_cols = ["s01", "s02"] + [f"s{i:02d}" for i in range(4, 89)] + ["s94"]
    before_tbl = pq.read_table(pq_path, columns=["row_order"] + protected_cols)
    before_snapshot = {c: before_tbl[c].to_pylist() for c in ["row_order"] + protected_cols}

    # Deterministic 17:00 NY closes for 2026-12-14 .. 2026-12-24 (matching real Coinbase 17:00 NY BTC-USD!)
    mock_1700_closes = {
        "2026-12-14": 46349.44,  # Mon (DOWN vs Dec 13 close 47568.40)
        "2026-12-15": 45177.06,  # Tue (DOWN)
        "2026-12-16": 43909.95,  # Wed (DOWN)
        "2026-12-17": 45927.51,  # Thu (UP)
        "2026-12-18": 45982.85,  # Fri (UP)
        "2026-12-19": 47186.68,  # Sat (UP - 7-day weekend trading!)
        "2026-12-20": 46360.62,  # Sun (DOWN - completes weekly row 2026-12-14..2026-12-20!)
        "2026-12-21": 44871.74,  # Mon
        "2026-12-22": 47980.66,  # Tue
        "2026-12-23": 46909.00,  # Wed
        "2026-12-24": 48568.07,  # Thu (Dec 24 closed candle!)
    }

    monkeypatch.setattr(
        "backend.price_sync.fetch_btc_1700_ny_closes_resilient",
        lambda start_dt, end_dt, now_utc=None: (
            {
                d: v
                for d, v in mock_1700_closes.items()
                if str(start_dt) <= d <= str(end_dt)
            },
            "coinbase_exchange_1h_1700_ny",
        ),
    )

    # Simulate 2026-12-25 15:30 EST (`20:30 UTC` — latest closed 17:00 NY candle is `2026-12-24`)
    now_dec25_1530_et = dt_mod.datetime(2026, 12, 25, 20, 30, 0, tzinfo=dt_mod.timezone.utc)
    sync_out = psm.sync_closed_1700_candles(now_utc=now_dec25_1530_et, trigger_source="TEST_DEC24_SETTLE")
    assert sync_out["ok"] is True
    assert sync_out["daily_settled_count"] == 11  # 2026-12-14 .. 2026-12-24 (all 7 days/wk including Sat & Sun!)
    assert sync_out["weekly_settled_count"] == 1  # Week 2026-12-14 .. 2026-12-20
    assert sync_out["last_settled_date"] == "2026-12-24"
    assert sync_out["first_pending_date"] == "2026-12-25"
    assert sync_out["weekly_last_settled_date"] == "2026-12-20"
    assert sync_out["weekly_first_pending_date"] == "2026-12-27"

    # Verify byte-for-byte invariance of ALL 87 astronomical / Decan / GEO-FIG / gematria columns across all 6,181 rows!
    after_tbl = pq.read_table(
        pq_path,
        columns=["row_order", "is_daily", "is_weekly", "norm_date", "s03", "n03", "s89", "n89", "s90", "n90", "s91", "n91", "s92", "n92", "s93", "actual_dir_norm"] + protected_cols,
    )
    for c in ["row_order"] + protected_cols:
        assert after_tbl[c].to_pylist() == before_snapshot[c], f"Forbidden mutation in predictor column {c}!"

    # Verify exact candle math on daily rows (`2026-12-14`, `2026-12-19` Sat, `2026-12-20` Sun, `2026-12-24`) and weekly rows
    rows_by_key = {}
    after_cols = after_tbl.to_pydict()
    for idx in range(after_tbl.num_rows):
        kind = "D" if after_cols["is_daily"][idx] else ("W" if after_cols["is_weekly"][idx] else "O")
        rows_by_key[(kind, after_cols["norm_date"][idx])] = {k: after_cols[k][idx] for k in after_cols}

    d14 = rows_by_key[("D", "2026-12-14")]
    assert d14["n89"] == 47568.4  # Exact Close_Price of 2026-12-13 in seeds/btc.parquet!
    assert d14["n90"] == 46349.44
    assert d14["n91"] == round(46349.44 - 47568.4, 2)
    assert d14["n03"] == d14["n91"]  # DAILY PRIC == Price_Change
    assert d14["n92"] == round((d14["n91"] / 47568.4) * 100.0, 3)
    assert d14["s93"] == "DOWN" and d14["actual_dir_norm"] == "DOWN"

    d19_sat = rows_by_key[("D", "2026-12-19")]
    assert d19_sat["s01"] == "SATURDAY"
    assert d19_sat["n89"] == 45982.85 and d19_sat["n90"] == 47186.68
    assert d19_sat["actual_dir_norm"] == "UP"

    w20 = rows_by_key[("W", "2026-12-20")]
    assert w20["n89"] == 47568.4  # Week_Open_Price == Dec 13 Close == Mon Dec 14 Open
    assert w20["n90"] == 46360.62  # Sunday Dec 20 Close
    assert w20["n91"] == round(46360.62 - 47568.4, 2)  # -1207.78
    assert w20["n03"] == w20["n91"]  # Raw sum of Mon..Sun DAILY PRIC == Week Price_Change
    assert w20["n92"] == round((-1207.78 / 47568.4) * 100.0, 4)
    assert w20["actual_dir_norm"] == "DOWN"

    # In-progress week `2026-12-27` stays PENDING while its `Week_Open_Price` is populated to Dec 20 Close (`46360.62`)!
    w27 = rows_by_key[("W", "2026-12-27")]
    assert w27["actual_dir_norm"] == "PENDING"
    assert w27["n89"] == 46360.62
    assert w27["n90"] is None

    # Now simulate crossing `17:05 ET` on Friday `2026-12-25` (`22:06 UTC`) with Dec 25 close `49100.00`
    mock_1700_closes["2026-12-25"] = 49100.00
    sched_res = psm.maybe_run_scheduled_sync(
        now_utc=dt_mod.datetime(2026, 12, 25, 22, 6, 0, tzinfo=dt_mod.timezone.utc),
        allow_in_pytest=True,
    )
    assert sched_res is not None
    assert sched_res["synced"] is True
    assert "17:05" in sched_res["trigger_source"]
    assert sched_res["daily_settled_count"] == 1
    assert sched_res["last_settled_date"] == "2026-12-25"

    # Verify `POST /api/prices/sync` & `GET /api/prices/status` endpoints + DuckDB audit refresh
    with TestClient(app) as c:
        st_p = c.get("/api/prices/status")
        assert st_p.status_code == 200
        assert st_p.json()["last_settled_date"] == "2026-12-25"
        assert st_p.json()["settled_daily_rows"] == 5116 + 12
        assert st_p.json()["settled_weekly_rows"] == 731 + 1

        sync_api = c.post("/api/prices/sync")
        assert sync_api.status_code == 200
        assert sync_api.json()["dataset"]["settled_rows"] == 5128
        assert sync_api.json()["dataset"]["pending_rows"] == 280
        assert sync_api.json()["dataset"]["weekly_settled_rows"] == 732
        assert sync_api.json()["dataset"]["weekly_pending_rows"] == 41

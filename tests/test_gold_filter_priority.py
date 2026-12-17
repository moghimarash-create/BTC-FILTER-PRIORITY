"""Comprehensive Pytest suite for GOLD-FILTER-PRIORITY (94-Col 100% Database-Driven Engine)."""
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


def test_health_and_exact_gold_row_counts(client: TestClient) -> None:
    res = client.get("/api/health")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    ds = body["dataset"]
    assert ds["columns_count"] == 94
    assert ds["total_rows"] == 4704
    assert ds["daily_rows"] == 3914
    assert ds["weekly_monthly_rows"] == 790
    assert ds["settled_rows"] == 3862
    assert ds["up_rows"] == 2004
    assert ds["down_rows"] == 1858
    assert ds["pending_rows"] == 52
    assert ds["min_date"] == "2012-01-09"
    assert ds["max_date"] == "2027-02-26"
    assert ds["last_settled_date"] == "2026-12-16"
    assert ds["first_pending_date"] == "2026-12-17"


def test_formatted_string_preservation_in_columns(client: TestClient) -> None:
    res = client.get("/api/workbench/columns?target_date=2012-01-10&daily_only=true")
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
        json={"filters": filters, "target_date": "2026-12-16", "walk_forward": False, "daily_only": True},
    ).json()
    assert r_full["ok"] is True
    assert r_full["baseline"]["settled_count"] == 3862
    assert len(r_full["funnel"]) == 3
    # Funnel strictly narrows monotonically
    n0 = r_full["baseline"]["settled_count"]
    n1 = r_full["funnel"][0]["stats"]["settled_count"]
    n2 = r_full["funnel"][1]["stats"]["settled_count"]
    n3 = r_full["funnel"][2]["stats"]["settled_count"]
    assert n0 >= n1 >= n2 >= n3
    assert n3 == 27
    assert r_full["kpis"]["full_history"]["up_count"] == 25
    assert r_full["kpis"]["full_history"]["down_count"] == 2
    assert r_full["kpis"]["full_history"]["win_rate_pct"] == 92.59
    assert r_full["kpis"]["full_history"]["dominant_dir"] == "UP"

    # Toggle step 3 OFF temporarily: final KPI should match step 2!
    filters_s3_off = [filters[0], filters[1], {**filters[2], "enabled": False}]
    r_off = client.post(
        "/api/workbench/query",
        json={"filters": filters_s3_off, "target_date": "2026-12-16", "walk_forward": False, "daily_only": True},
    ).json()
    assert r_off["kpis"]["full_history"]["settled_count"] == n2

    # Walk-Forward strictly excludes rows >= 2020-01-01
    r_wf = client.post(
        "/api/workbench/query",
        json={"filters": [], "target_date": "2020-01-01", "walk_forward": True, "daily_only": True},
    ).json()
    assert r_wf["baseline"]["settled_count"] < 3862
    for row in r_wf["grid"]["rows"]:
        if row["actual_dir"] != "PENDING":
            assert row["norm_date"] <= "2020-01-01"


def test_scanner_matches_workbench_exact_sql(client: TestClient) -> None:
    scan_res = client.post(
        "/api/scanner/scan",
        json={
            "target_date": "2026-12-16",
            "min_win_rate": 80.0,
            "min_samples": 15,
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
            "target_date": "2026-12-16",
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
    assert res["radar_summary"]["total_pending_days"] == 52
    assert res["radar_summary"]["date_from"] == "2026-12-17"
    assert res["radar_summary"]["date_to"] == "2027-02-26"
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
            "target_date": "2026-12-16",
            "walk_forward": False,
            "daily_only": True,
        },
    )
    assert exp_res.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(exp_res.content), data_only=True)
    assert wb.sheetnames == ["Summary_And_Funnel", "Filtered_Rows_94Cols", "Pending_52Days_Radar"]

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
            "target_date": "2026-12-16",
            "day_filter": "TARGET_DAY",
            "include_today": False,
            "filters": [
                {"col_key": "ELE-PRIM-1", "mode": "range", "values": [], "tolerance": 1.0, "enabled": True}
            ],
            "extra_dropdown_cols": ["Spread_C_vs_B"],
        },
    ).json()
    assert res["ok"] is True
    assert res["resolved_day_name"] == "WEDNESDAY"
    assert len(res["dropdowns"]) == 10  # 9 core 3x3 + 1 extra col
    assert res["applied_filters"][0]["col_key"] == "ELE-PRIM-1"
    lo, hi = res["applied_filters"][0]["clamped_range"]
    # Clamped within actual Excel [0, 8] bounds for ELE-PRIM-1
    assert lo >= 0.0 and hi <= 8.0
    # Strict Walk-Forward (< 2026-12-16) excludes target date from rows
    for r in res["rows"]:
        assert r["date"] < "2026-12-16"
        assert r["day"] == "WEDNESDAY"


def test_auto_smart_narrowing_fallback_never_drops_day(client: TestClient) -> None:
    # Even with an ultra-strict 7-step chain, Smart Narrowing skips steps below min_samples=5
    for test_date in ("2026-12-16", "2026-12-17", "2027-02-26"):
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
    assert s["overall_win_rate_pct"] >= 80.0
    assert s["pending_days"] == 52
    assert s["pending_up"] + s["pending_down"] == 52

    opt_res = client.post(
        "/api/optimizer/optimize",
        json={"min_samples": 5, "max_steps": 5, "require_day_first": False, "target_window": "1m_3m"},
    ).json()
    assert opt_res["ok"] is True
    assert len(opt_res["chains"]) >= 1
    top = opt_res["chains"][0]
    assert top["coverage_pct"] == 100.0
    assert top["win_rate_1m"] >= 80.0
    # Verify optimizer never leaked outcome columns (CJ..CP or DAILY PRIC)
    forbidden = {"DAILY PRIC", "Match_Score_Pct", "Open_Price", "Close_Price", "Price_Change", "Return_Pct", "Actual_Dir", "Twin_Result"}
    for step in top["steps"]:
        assert step["col_key"] not in forbidden
    assert top["weeks_80_plus_1m"] >= 3


def test_94col_excel_autofilter_facets_up_down_counts_and_multiselect(client: TestClient) -> None:
    # 1. Test /api/autofilter/facet on GEO-FIG (categorical), BCD_Phase, and Spread_C_vs_B (continuous numeric)
    f_geo = client.post(
        "/api/autofilter/facet",
        json={
            "col_key": "GEO-FIG",
            "target_date": "2026-12-16",
            "day_filter": "ALL",
            "include_today": True,
            "filters": [],
            "search": "01",
        },
    ).json()
    assert f_geo["ok"] is True
    assert f_geo["context_pool_rows"] == 3862
    facet = f_geo["facet"]
    assert facet["excel_letter"] == "S"
    assert len(facet["options"]) >= 2
    for opt in facet["options"]:
        assert "01" in opt["value"]
        assert opt["up_count"] + opt["down_count"] == opt["count"]
        assert 0.0 <= opt["win_rate_pct"] <= 100.0

    # 2. Test numeric bounds facet on Spread_C_vs_B (col AY)
    f_num = client.get(
        '/api/autofilter/facet?q={"col_key":"Spread_C_vs_B","target_date":"2026-12-16","day_filter":"TARGET_DAY","include_today":false,"filters":[]}'
    ).json()
    assert f_num["ok"] is True
    assert f_num["facet"]["excel_letter"] == "AY"
    assert f_num["facet"]["has_numeric"] is True
    assert f_num["facet"]["excel_min"] < f_num["facet"]["excel_max"]

    # 3. Test multi-select OR inside column + AND across columns + lock_target in /api/manual/query
    mq = client.post(
        "/api/manual/query",
        json={
            "target_date": "2026-12-16",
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
            "/api/priority-chains",
            '/api/manual/query?q={"target_date":"2026-12-16","day_filter":"TARGET_DAY","include_today":false,"filters":[]}',
            '/api/auto/run?q={"target_date":"2026-12-16","include_today":false}',
            '/api/weekly/schedule?q={"window":"1m","include_pending_52":true}',
            '/api/autofilter/facet?q={"col_key":"GEO-FIG","target_date":"2026-12-16","day_filter":"ALL","include_today":true,"filters":[]}',
            "/api/audit",
        ] * 3

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            responses = list(pool.map(c.get, urls))

        for r in responses:
            assert r.status_code == 200, r.text
            assert r.json()["ok"] is True



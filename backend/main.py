"""FastAPI Application for GOLD-FILTER-PRIORITY (100% Database-Driven 94-Column DuckDB/Parquet Engine)."""
from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .engine import DuckDBEngine
from .ingestion import (
    fetch_google_sheet_readonly,
    parse_csv_text,
    parse_xlsx_bytes,
    rows_to_parquet,
)
from .safe_json import SafeJSONResponse
from .schema import COLUMNS_94, CORE_3X3_COLUMNS, DRAWER_TITLES, GROUP_TITLES, KEY_GRID_COLUMNS
from .smart_narrowing import SmartNarrowingEngine
from .storage import StorageManager

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIST = PROJECT_ROOT / "frontend" / "dist"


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


class AutoFilterFacetRequest(BaseModel):
    profile_id: Optional[str] = None
    col_key: str
    target_date: Optional[str] = None
    day_filter: str = "TARGET_DAY"
    include_today: bool = True
    filters: List[FilterStepModel] = Field(default_factory=list)
    search: str = ""
    limit: int = 250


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
    strike_step: float = 10.0
    custom_strike: Optional[float] = None


class AutoRunRequest(BaseModel):
    profile_id: Optional[str] = None
    target_date: Optional[str] = None
    include_today: bool = False
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    method_badge: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    custom_base_price: Optional[float] = None
    scaling_mode: str = "pct"
    strike_step: float = 10.0
    custom_strike: Optional[float] = None


class WeeklyScheduleRequest(BaseModel):
    profile_id: Optional[str] = None
    window: str = "1m"
    min_samples: Optional[int] = None
    max_cap: Optional[int] = None
    order_mode: Optional[str] = None
    include_pending_52: bool = True
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    steps: Optional[List[ChainStepModel]] = None
    scaling_mode: str = "pct"


class OptimizerRequest(BaseModel):
    profile_id: Optional[str] = None
    min_samples: int = 5
    max_steps: int = 6
    require_day_first: bool = False
    target_window: str = "1m_3m"


class WorkbenchQueryRequest(BaseModel):
    profile_id: Optional[str] = None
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
    strike_step: float = 10.0
    custom_strike: Optional[float] = None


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


def create_app(data_dir: Optional[Path] = None) -> FastAPI:
    storage = StorageManager(data_dir=data_dir)
    engine = DuckDBEngine()
    smart_engine = SmartNarrowingEngine()

    app = FastAPI(
        title="GOLD-FILTER-PRIORITY",
        version=__version__,
        description="100% Database-Driven 94-Column DuckDB/Parquet Smart Narrowing & Priority Engine (Zero External Coupling)",
        default_response_class=SafeJSONResponse,
    )
    app.state.storage = storage
    app.state.engine = engine
    app.state.smart_engine = smart_engine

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

    # ---- Health & Schema ----
    @app.get("/api/health")
    def api_health() -> Dict[str, Any]:
        state = storage.load_profiles_state()
        active_id = state["active_profile_id"]
        pq_path = storage.parquet_path(active_id)
        audit: Optional[Dict[str, Any]] = None
        if pq_path.exists():
            full_audit = engine.get_dataset_audit(active_id, pq_path)
            audit = {k: v for k, v in full_audit.items() if k != "dates"}
        return {
            "ok": True,
            "service": "GOLD-FILTER-PRIORITY",
            "version": __version__,
            "architecture": "100% Database-Driven · Zero Coupling",
            "duckdb_version": duckdb.__version__,
            "data_dir": str(storage.data_dir),
            "active_profile_id": active_id,
            "has_service_account_env": bool(os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()),
            "dataset": audit,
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
            raw_rows, auth_mode = fetch_google_sheet_readonly(
                spreadsheet_url_or_id=prof["spreadsheet_url"],
                sheet_tab=prof["sheet_tab"],
                gid=prof.get("gid"),
            )
            pq_path = storage.parquet_path(prof["id"])
            summary = rows_to_parquet(raw_rows, pq_path, source_label=f"gsheet:{auth_mode}")
            storage.update_profile_sync_meta(prof["id"], f"gsheet:{auth_mode}")
            engine.invalidate(prof["id"])
            smart_engine.invalidate(prof["id"])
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
        manual_kalshi = smart_engine.query_manual_day(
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
        ).get("kalshi_targets")

        xlsx_bytes = engine.export_filtered_xlsx(
            profile=prof,
            parquet_path=pq_path,
            filters=dumped_filters,
            formulas=formulas,
            target_date=payload.target_date,
            walk_forward=payload.walk_forward,
            daily_only=payload.daily_only,
            kalshi_targets=manual_kalshi,
        )
        t_str = (payload.target_date or "latest").replace("-", "")
        filename = f"GOLD_FILTER_PRIORITY_{prof['id'].upper()}_{t_str}.xlsx"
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
    @app.get("/api/priority-chains")
    def api_get_priority_chains() -> Dict[str, Any]:
        return {"ok": True, "core_3x3_columns": CORE_3X3_COLUMNS, **storage.load_chains_state()}

    @app.post("/api/priority-chains")
    def api_save_priority_chain(payload: ChainSaveRequest) -> Dict[str, Any]:
        steps_dumped = [s.model_dump() for s in payload.steps] if payload.steps is not None else None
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
        )
        return {"ok": True, **state}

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
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/manual/query")
    def api_manual_day_query_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = ManualDayQueryRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid manual query payload: {exc}")
        return api_manual_day_query(parsed)

    @app.post("/api/auto/run")
    def api_auto_run(payload: AutoRunRequest) -> Dict[str, Any]:
        prof, pq_path = _resolve_active_parquet(payload.profile_id)
        active_chain = storage.load_chains_state()["active_chain"]
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else active_chain["steps"]
        min_s = payload.min_samples if payload.min_samples is not None else active_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else active_chain.get("max_cap")
        ord_m = payload.order_mode or active_chain.get("order_mode", "priority")
        badge = payload.method_badge or active_chain.get("method_badge", "GOLD-WEEKLY-90+")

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
        active_chain = storage.load_chains_state()["active_chain"]
        steps = [s.model_dump() for s in payload.steps] if payload.steps is not None else active_chain["steps"]
        min_s = payload.min_samples if payload.min_samples is not None else active_chain.get("min_samples", 5)
        max_c = payload.max_cap if payload.max_cap is not None else active_chain.get("max_cap")
        ord_m = payload.order_mode or active_chain.get("order_mode", "priority")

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
        )
        return {"ok": True, "profile_id": prof["id"], "chain_name": active_chain["name"], **res}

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
        )
        return {"ok": True, "profile_id": prof["id"], **res}

    @app.get("/api/optimizer/optimize")
    def api_optimizer_optimize_get(q: str = Query(default="{}")) -> Dict[str, Any]:
        try:
            parsed = OptimizerRequest(**json.loads(q))
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Invalid optimizer payload: {exc}")
        return api_optimizer_optimize(parsed)

    # ---- Serve Compiled React SPA in Single-Container Production Mode ----
    if FRONTEND_DIST.exists():
        assets_dir = FRONTEND_DIST / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="Not Found")
            candidate = (FRONTEND_DIST / full_path).resolve()
            if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
                return FileResponse(str(candidate))
            index_html = FRONTEND_DIST / "index.html"
            if index_html.exists():
                return FileResponse(str(index_html))
            return SafeJSONResponse({"ok": True, "service": "GOLD-FILTER-PRIORITY API"})

    return app


app = create_app()

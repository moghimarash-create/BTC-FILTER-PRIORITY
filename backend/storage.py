"""Persistent profile, dataset Parquet path, and Priority Formula Bank storage manager."""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SEEDS_DIR = PROJECT_ROOT / "seeds"


def resolve_data_dir() -> Path:
    """
    Use DATA_DIR env var if set, else /app/data when running in container (/app writable),
    else <PROJECT_ROOT>/data for local dev/pytest.
    """
    env_dir = os.environ.get("DATA_DIR", "").strip()
    if env_dir:
        p = Path(env_dir)
        p.mkdir(parents=True, exist_ok=True)
        return p
    app_dir = Path("/app")
    if app_dir.exists() and os.access(app_dir, os.W_OK):
        p = app_dir / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p
    p = PROJECT_ROOT / "data"
    p.mkdir(parents=True, exist_ok=True)
    return p


DEFAULT_BTC_PROFILE: Dict[str, Any] = {
    "id": "btc",
    "name": "BTC (BTCUSD · 94 Cols · 7D)",
    "symbol": "BTCUSD",
    "spreadsheet_url": "",
    "spreadsheet_id": "",
    "sheet_tab": "Merged_SideBySide_2012_2027",
    "gid": None,
    "kalshi_daily_series": "KXBTCD",
    "kalshi_weekly_series": "KXBTCD",
    "is_default": True,
    "created_at": "2026-12-19T00:00:00+00:00",
    "last_synced_at": "2026-12-19T04:08:00+00:00",
    "last_sync_source": "seed_parquet",
}
# Authentic 88% - 94.12% Bitcoin formulas discovered directly from Merged_SideBySide_2012_2027 (5,116 settled 7D rows)
DEFAULT_SAVED_FORMULAS: List[Dict[str, Any]] = [
    {
        "id": "btc-prio-1",
        "priority": 1,
        "name": "اولویت ۱ بیت‌کوین · صعودی ۹۴.۱٪ آب اولیه ۸ و تعادل ۶/۴",
        "description": "ELE-PRIM-3 = 8 WATER + Neutral_Count = 6 + Opposite_Count = 4 (94.12% UP · 16/17)",
        "enabled": True,
        "expected_dir": "UP",
        "filters": [
            {"col_key": "ELE-PRIM-3", "mode": "categorical", "values": ["8 WATER"], "negate": False, "enabled": True},
            {"col_key": "Neutral_Count", "mode": "categorical", "values": ["6"], "negate": False, "enabled": True},
            {"col_key": "Opposite_Count", "mode": "categorical", "values": ["4"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-2",
        "priority": 2,
        "name": "اولویت ۲ بیت‌کوین · نزولی ۹۴.۱٪ حاکم عطارد و فاز +++ با آتش ۱۵",
        "description": "Hour17_Ruler = Mercury + BCD_Phase = +++ + Fire_Count = 15 (94.12% DOWN · 16/17)",
        "enabled": True,
        "expected_dir": "DOWN",
        "filters": [
            {"col_key": "Hour17_Ruler", "mode": "categorical", "values": ["Mercury"], "negate": False, "enabled": True},
            {"col_key": "BCD_Phase", "mode": "categorical", "values": ["+++"], "negate": False, "enabled": True},
            {"col_key": "Fire_Count", "mode": "categorical", "values": ["15"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-3",
        "priority": 3,
        "name": "اولویت ۳ بیت‌کوین · صعودی ۹۳.۸٪ فاز -+- و شکل رمل ۱۱۰۱ خاکی",
        "description": "BCD_Phase = -+- + GEO-FIG = 1101 + Dom_Elem_1 = Earth (93.75% UP · 15/16)",
        "enabled": True,
        "expected_dir": "UP",
        "filters": [
            {"col_key": "BCD_Phase", "mode": "categorical", "values": ["-+-"], "negate": False, "enabled": True},
            {"col_key": "GEO-FIG", "mode": "categorical", "values": ["1101"], "negate": False, "enabled": True},
            {"col_key": "Dom_Elem_1", "mode": "categorical", "values": ["Earth"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-4",
        "priority": 4,
        "name": "اولویت ۴ بیت‌کوین · صعودی ۹۳.۸٪ آب نهایی ۶ با خنثی ۶ و آتش ۱۳",
        "description": "ELE-FINAL-3 = 6 WATER + Neutral_Count = 6 + Fire_Count = 13 (93.75% UP · 15/16)",
        "enabled": True,
        "expected_dir": "UP",
        "filters": [
            {"col_key": "ELE-FINAL-3", "mode": "categorical", "values": ["6 WATER"], "negate": False, "enabled": True},
            {"col_key": "Neutral_Count", "mode": "categorical", "values": ["6"], "negate": False, "enabled": True},
            {"col_key": "Fire_Count", "mode": "categorical", "values": ["13"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-5",
        "priority": 5,
        "name": "اولویت ۵ بیت‌کوین · صعودی ۹۳.۳٪ شنبه‌های خاک اولیه ۵ و تضاد ۴",
        "description": "DAY = SATURDAY + ELE-PRIM-4 = 5 EARTH + Opposite_Count = 4 (93.33% UP · 14/15)",
        "enabled": True,
        "expected_dir": "UP",
        "filters": [
            {"col_key": "DAY", "mode": "categorical", "values": ["SATURDAY"], "negate": False, "enabled": True},
            {"col_key": "ELE-PRIM-4", "mode": "categorical", "values": ["5 EARTH"], "negate": False, "enabled": True},
            {"col_key": "Opposite_Count", "mode": "categorical", "values": ["4"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-6",
        "priority": 6,
        "name": "اولویت ۶ بیت‌کوین · نزولی ۸۹.۵٪ رمل ۱۰۱۱ و آب اولیه ۷ با حاکم قمر",
        "description": "GEO-FIG = 1011 + ELE-PRIM-3 = 7 WATER + Hour17_Ruler = Moon (89.47% DOWN · 17/19)",
        "enabled": True,
        "expected_dir": "DOWN",
        "filters": [
            {"col_key": "GEO-FIG", "mode": "categorical", "values": ["1011"], "negate": False, "enabled": True},
            {"col_key": "ELE-PRIM-3", "mode": "categorical", "values": ["7 WATER"], "negate": False, "enabled": True},
            {"col_key": "Hour17_Ruler", "mode": "categorical", "values": ["Moon"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-7",
        "priority": 7,
        "name": "اولویت ۷ بیت‌کوین · نزولی ۸۹.۵٪ آب اولیه ۷ با هم‌عنصر ۳ و زهره مثبت",
        "description": "ELE-PRIM-3 = 7 WATER + Same_Count = 3 + Venus_Pol = + (89.47% DOWN · 17/19)",
        "enabled": True,
        "expected_dir": "DOWN",
        "filters": [
            {"col_key": "ELE-PRIM-3", "mode": "categorical", "values": ["7 WATER"], "negate": False, "enabled": True},
            {"col_key": "Same_Count", "mode": "categorical", "values": ["3"], "negate": False, "enabled": True},
            {"col_key": "Venus_Pol", "mode": "categorical", "values": ["+"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
    {
        "id": "btc-prio-8",
        "priority": 8,
        "name": "اولویت ۸ بیت‌کوین · نزولی ۸۸.۲٪ خاک ۱۰ و هم‌عنصر ۳ با عنصر دوم آب",
        "description": "Earth_Count = 10 + Same_Count = 3 + Dom_Elem_2 = Water (88.24% DOWN · 15/17)",
        "enabled": True,
        "expected_dir": "DOWN",
        "filters": [
            {"col_key": "Earth_Count", "mode": "categorical", "values": ["10"], "negate": False, "enabled": True},
            {"col_key": "Same_Count", "mode": "categorical", "values": ["3"], "negate": False, "enabled": True},
            {"col_key": "Dom_Elem_2", "mode": "categorical", "values": ["Water"], "negate": False, "enabled": True},
        ],
        "created_at": "2026-12-19T06:00:00+00:00",
    },
]


class StorageManager:
    """Manages persistent JSON configs and Parquet dataset files under DATA_DIR (/app/data)."""

    def __init__(self, data_dir: Optional[Path] = None) -> None:
        self.data_dir = data_dir or resolve_data_dir()
        self.datasets_dir = self.data_dir / "datasets"
        self.profiles_file = self.data_dir / "profiles.json"
        self.formulas_file = self.data_dir / "saved_formulas.json"
        self.chains_file = self.data_dir / "priority_chains.json"
        self._virtual_active_chain_ids: Dict[str, Optional[str]] = {"daily": None, "weekly": None}
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        self.datasets_dir.mkdir(parents=True, exist_ok=True)

        # Seed or schema-upgrade btc.parquet (and any custom profile Parquet) with raw-sum WEEKLY columns
        btc_parquet = self.parquet_path("btc")
        seed_parquet = SEEDS_DIR / "btc.parquet"
        required_pq_cols = {"n05", "n15", "n28", "is_weekly", "week_start_date", "week_end_date", "trading_days_count"}

        last_btc_source = "seed_parquet"
        if self.profiles_file.exists():
            try:
                with open(self.profiles_file, "r", encoding="utf-8") as pf:
                    p_state = json.load(pf)
                for p_item in p_state.get("profiles") or []:
                    if p_item.get("id") == "btc":
                        last_btc_source = str(p_item.get("last_sync_source") or "seed_parquet")
                        break
            except Exception:
                last_btc_source = "seed_parquet"

        if seed_parquet.exists():
            if not btc_parquet.exists():
                shutil.copy2(seed_parquet, btc_parquet)
            else:
                try:
                    import pyarrow.parquet as pq
                    existing_cols = set(pq.read_schema(btc_parquet).names)
                    missing_cols = required_pq_cols - existing_cols
                except Exception:
                    missing_cols = required_pq_cols
                if missing_cols:
                    if last_btc_source == "seed_parquet":
                        shutil.copy2(seed_parquet, btc_parquet)
                    else:
                        try:
                            from .weekly_aggregator import upgrade_parquet_weekly_in_place
                            upgrade_parquet_weekly_in_place(btc_parquet, source_label=last_btc_source)
                        except Exception:
                            shutil.copy2(seed_parquet, btc_parquet)

        # Auto-upgrade any other custom profile Parquet files in datasets_dir missing WEEKLY columns
        for pq_file in self.datasets_dir.glob("*.parquet"):
            if pq_file.name == "btc.parquet":
                continue
            try:
                import pyarrow.parquet as pq
                cols_set = set(pq.read_schema(pq_file).names)
                if required_pq_cols - cols_set:
                    from .weekly_aggregator import upgrade_parquet_weekly_in_place
                    upgrade_parquet_weekly_in_place(pq_file, source_label="weekly_upgrade")
            except Exception:
                continue

        # Seed profiles.json
        if not self.profiles_file.exists():
            self._write_json_atomic(
                self.profiles_file,
                {
                    "active_profile_id": "btc",
                    "profiles": [DEFAULT_BTC_PROFILE],
                },
            )

        # Seed or auto-migrate saved_formulas.json away from legacy gold-prio-* entries
        if not self.formulas_file.exists():
            self._write_json_atomic(self.formulas_file, DEFAULT_SAVED_FORMULAS)
        else:
            try:
                with open(self.formulas_file, "r", encoding="utf-8") as ff:
                    existing_formulas = json.load(ff)
                if isinstance(existing_formulas, list) and any(
                    str(item.get("id") or "").startswith("gold-prio-") for item in existing_formulas
                ):
                    user_custom_formulas = [
                        item for item in existing_formulas if not str(item.get("id") or "").startswith("gold-prio-")
                    ]
                    merged_formulas = list(DEFAULT_SAVED_FORMULAS) + user_custom_formulas
                    for idx_f, item_f in enumerate(merged_formulas, start=1):
                        item_f["priority"] = idx_f
                    self._write_json_atomic(self.formulas_file, merged_formulas)
            except Exception:
                self._write_json_atomic(self.formulas_file, DEFAULT_SAVED_FORMULAS)

        # Seed or auto-upgrade priority_chains.json (preserving 100% of discovery slots & user custom-* chains!)
        from .smart_narrowing import (
            ALL_DISCOVERY_SLOT_IDS,
            DEFAULT_PRIORITY_CHAINS,
            DEFAULT_WEEKLY_PRIORITY_CHAINS,
            LEGACY_GOLD_BUILTIN_CHAIN_IDS,
            PRIORITY_CHAINS_SCHEMA_VERSION,
        )

        if not self.chains_file.exists():
            seeded = self._normalize_and_order_chains([])
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_chain_id": DEFAULT_PRIORITY_CHAINS[0]["id"],
                    "active_weekly_chain_id": DEFAULT_WEEKLY_PRIORITY_CHAINS[0]["id"],
                    "chains": seeded,
                },
            )
        else:
            try:
                with open(self.chains_file, "r", encoding="utf-8") as f:
                    c_state = json.load(f)
                cur_ver = int(c_state.get("schema_version", 1))
                raw_chains = c_state.get("chains") or []
                existing_ids = {str(c.get("id") or "") for c in raw_chains}
                missing_disc = set(ALL_DISCOVERY_SLOT_IDS.keys()) - existing_ids
                has_legacy_gold = bool(existing_ids & LEGACY_GOLD_BUILTIN_CHAIN_IDS)
                if cur_ver < PRIORITY_CHAINS_SCHEMA_VERSION or missing_disc or has_legacy_gold:
                    merged = self._normalize_and_order_chains(raw_chains)
                    prev_daily_active = str(c_state.get("active_chain_id") or "")
                    if not any(c["id"] == prev_daily_active and c.get("timeframe") == "daily" for c in merged):
                        prev_daily_active = DEFAULT_PRIORITY_CHAINS[0]["id"]
                    prev_weekly_active = str(c_state.get("active_weekly_chain_id") or "")
                    if not any(c["id"] == prev_weekly_active and c.get("timeframe") == "weekly" for c in merged):
                        prev_weekly_active = DEFAULT_WEEKLY_PRIORITY_CHAINS[0]["id"]

                    self._write_json_atomic(
                        self.chains_file,
                        {
                            "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                            "active_chain_id": prev_daily_active,
                            "active_weekly_chain_id": prev_weekly_active,
                            "chains": merged,
                        },
                    )
            except Exception:
                seeded = self._normalize_and_order_chains([])
                self._write_json_atomic(
                    self.chains_file,
                    {
                        "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                        "active_chain_id": DEFAULT_PRIORITY_CHAINS[0]["id"],
                        "active_weekly_chain_id": DEFAULT_WEEKLY_PRIORITY_CHAINS[0]["id"],
                        "chains": seeded,
                    },
                )

    @staticmethod
    def _write_json_atomic(target: Path, data: Any) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, target)

    def parquet_path(self, profile_id: str) -> Path:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", profile_id.strip().lower())
        return self.datasets_dir / f"{safe_id}.parquet"

    # ---- Profiles ----
    def load_profiles_state(self) -> Dict[str, Any]:
        self.ensure_initialized()
        with open(self.profiles_file, "r", encoding="utf-8") as f:
            state = json.load(f)
        profiles = state.get("profiles") or [DEFAULT_BTC_PROFILE]
        active_id = state.get("active_profile_id") or profiles[0]["id"]
        if not any(p["id"] == active_id for p in profiles):
            active_id = profiles[0]["id"]
        changed_profiles = False
        # Auto-replace any legacy default 'gold' profile entry from pre-Phase-2 bootstrap with DEFAULT_BTC_PROFILE
        if not any(p.get("id") == "btc" for p in profiles):
            profiles = [
                dict(DEFAULT_BTC_PROFILE) if (p.get("id") == "gold" and p.get("is_default")) else p
                for p in profiles
            ]
            if not any(p.get("id") == "btc" for p in profiles):
                profiles.insert(0, dict(DEFAULT_BTC_PROFILE))
            if active_id == "gold" or not any(p["id"] == active_id for p in profiles):
                active_id = "btc"
            changed_profiles = True

        for p in profiles:
            p["has_parquet"] = self.parquet_path(p["id"]).exists()
            if "kalshi_daily_series" not in p or p["kalshi_daily_series"] is None:
                p["kalshi_daily_series"] = "KXBTCD"
                changed_profiles = True
            if "kalshi_weekly_series" not in p or p["kalshi_weekly_series"] is None:
                p["kalshi_weekly_series"] = "KXBTCD"
                changed_profiles = True
            elif p.get("id") == "btc" and p.get("is_default") and p.get("kalshi_weekly_series") == "KXBTC":
                p["kalshi_weekly_series"] = "KXBTCD"
                changed_profiles = True
        if changed_profiles:
            self._write_json_atomic(self.profiles_file, {"active_profile_id": active_id, "profiles": profiles})
        return {"active_profile_id": active_id, "profiles": profiles}

    def get_profile(self, profile_id: Optional[str] = None) -> Dict[str, Any]:
        state = self.load_profiles_state()
        pid = profile_id or state["active_profile_id"]
        for p in state["profiles"]:
            if p["id"] == pid:
                return p
        raise KeyError(f"پروفایل داده '{pid}' یافت نشد.")

    def set_active_profile(self, profile_id: str) -> Dict[str, Any]:
        state = self.load_profiles_state()
        if not any(p["id"] == profile_id for p in state["profiles"]):
            raise KeyError(f"پروفایل داده '{profile_id}' وجود ندارد.")
        state["active_profile_id"] = profile_id
        self._write_json_atomic(self.profiles_file, state)
        return self.load_profiles_state()

    def upsert_profile(
        self,
        name: str,
        spreadsheet_url: str,
        sheet_tab: str,
        profile_id: Optional[str] = None,
        symbol: Optional[str] = None,
        gid: Optional[str] = None,
        kalshi_daily_series: Optional[str] = None,
        kalshi_weekly_series: Optional[str] = None,
    ) -> Dict[str, Any]:
        from .ingestion import parse_spreadsheet_id_and_gid

        spreadsheet_id, resolved_gid = parse_spreadsheet_id_and_gid(spreadsheet_url, gid) if spreadsheet_url.strip() else ("", gid)
        state = self.load_profiles_state()
        profiles = state["profiles"]

        if profile_id:
            slug = re.sub(r"[^a-zA-Z0-9_-]", "_", profile_id.strip().lower())
        else:
            base = re.sub(r"[^a-zA-Z0-9]+", "_", (symbol or name).strip().lower()).strip("_") or "dataset"
            slug = base
            counter = 2
            while any(p["id"] == slug for p in profiles):
                slug = f"{base}_{counter}"
                counter += 1

        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        existing = next((p for p in profiles if p["id"] == slug), None)
        sym_clean = (symbol or (existing.get("symbol") if existing else None) or slug.upper()).strip()
        default_daily = "KXBTCD"
        default_weekly = "KXBTCD"

        if existing:
            existing["name"] = name.strip()
            existing["symbol"] = sym_clean
            existing["spreadsheet_url"] = spreadsheet_url.strip()
            existing["spreadsheet_id"] = spreadsheet_id
            existing["sheet_tab"] = sheet_tab.strip()
            existing["gid"] = resolved_gid
            if kalshi_daily_series is not None:
                existing["kalshi_daily_series"] = kalshi_daily_series.strip().upper() or default_daily
            if kalshi_weekly_series is not None:
                existing["kalshi_weekly_series"] = kalshi_weekly_series.strip().upper() or default_weekly
        else:
            existing = {
                "id": slug,
                "name": name.strip(),
                "symbol": sym_clean,
                "spreadsheet_url": spreadsheet_url.strip(),
                "spreadsheet_id": spreadsheet_id,
                "sheet_tab": sheet_tab.strip(),
                "gid": resolved_gid,
                "kalshi_daily_series": (kalshi_daily_series or default_daily).strip().upper(),
                "kalshi_weekly_series": (kalshi_weekly_series or default_weekly).strip().upper(),
                "is_default": False,
                "created_at": now_iso,
                "last_synced_at": None,
                "last_sync_source": None,
            }
            profiles.append(existing)

        state["active_profile_id"] = slug
        self._write_json_atomic(self.profiles_file, state)
        existing["has_parquet"] = self.parquet_path(slug).exists()
        return existing

    def update_profile_sync_meta(self, profile_id: str, source: str) -> None:
        state = self.load_profiles_state()
        now_iso = datetime.datetime.now(datetime.timezone.utc).isoformat()
        for p in state["profiles"]:
            if p["id"] == profile_id:
                p["last_synced_at"] = now_iso
                p["last_sync_source"] = source
                break
        self._write_json_atomic(self.profiles_file, state)

    def delete_profile(self, profile_id: str) -> Dict[str, Any]:
        if profile_id == "btc":
            raise ValueError("پروفایل پیش‌فرض BTC قابل حذف نیست.")
        state = self.load_profiles_state()
        state["profiles"] = [p for p in state["profiles"] if p["id"] != profile_id]
        if state["active_profile_id"] == profile_id:
            state["active_profile_id"] = "btc"
        self._write_json_atomic(self.profiles_file, state)
        pq_path = self.parquet_path(profile_id)
        if pq_path.exists():
            pq_path.unlink()
        return self.load_profiles_state()

    # ---- Priority Formula Bank ----
    def load_formulas(self) -> List[Dict[str, Any]]:
        self.ensure_initialized()
        with open(self.formulas_file, "r", encoding="utf-8") as f:
            items = json.load(f)
        items.sort(key=lambda x: int(x.get("priority", 999)))
        for idx, item in enumerate(items, start=1):
            item["priority"] = idx
        return items

    def save_formulas(self, formulas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        for idx, item in enumerate(formulas, start=1):
            item["priority"] = idx
        self._write_json_atomic(self.formulas_file, formulas)
        return formulas

    def add_formula(
        self,
        name: str,
        filters: List[Dict[str, Any]],
        description: str = "",
        expected_dir: Optional[str] = None,
    ) -> Dict[str, Any]:
        formulas = self.load_formulas()
        new_item = {
            "id": f"formula-{uuid.uuid4().hex[:8]}",
            "priority": len(formulas) + 1,
            "name": name.strip() or f"فرمول اولویت {len(formulas) + 1}",
            "description": description.strip(),
            "enabled": True,
            "expected_dir": expected_dir,
            "filters": filters,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        formulas.append(new_item)
        self.save_formulas(formulas)
        return new_item

    def update_formula(self, formula_id: str, patch: Dict[str, Any]) -> Dict[str, Any]:
        formulas = self.load_formulas()
        target = next((f for f in formulas if f["id"] == formula_id), None)
        if not target:
            raise KeyError(f"فرمول '{formula_id}' یافت نشد.")
        for k in ("name", "description", "enabled", "expected_dir", "filters"):
            if k in patch and patch[k] is not None:
                target[k] = patch[k]
        self.save_formulas(formulas)
        return target

    def delete_formula(self, formula_id: str) -> List[Dict[str, Any]]:
        formulas = [f for f in self.load_formulas() if f["id"] != formula_id]
        return self.save_formulas(formulas)

    def reorder_formulas(self, ordered_ids: List[str]) -> List[Dict[str, Any]]:
        formulas = self.load_formulas()
        by_id = {f["id"]: f for f in formulas}
        reordered: List[Dict[str, Any]] = []
        for fid in ordered_ids:
            if fid in by_id:
                reordered.append(by_id.pop(fid))
        for remaining in formulas:
            if remaining["id"] in by_id:
                reordered.append(remaining)
        return self.save_formulas(reordered)

    def reset_default_formulas(self) -> List[Dict[str, Any]]:
        import copy
        return self.save_formulas(copy.deepcopy(DEFAULT_SAVED_FORMULAS))

    # ---- Smart Priority Chains (Isolated by timeframe: 'daily' | 'weekly', with Locked Built-ins & Discovery Slots 1 & 2) ----
    @staticmethod
    def _normalize_and_order_chains(raw_chains: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        import copy
        from .smart_narrowing import (
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_PRIORITY_CHAINS,
            DEFAULT_WEEKLY_PRIORITY_CHAINS,
            DISCOVERY_SLOT_SPECS,
            LEGACY_GOLD_BUILTIN_CHAIN_IDS,
            build_discovery_slot_title,
            build_empty_discovery_slot,
        )

        disc_by_id: Dict[str, Dict[str, Any]] = {}
        custom_daily: List[Dict[str, Any]] = []
        custom_weekly: List[Dict[str, Any]] = []
        seen_custom: set[str] = set()

        for ch in raw_chains or []:
            c_copy = copy.deepcopy(ch)
            cid = str(c_copy.get("id") or "").strip()
            if (
                not cid
                or cid in ALL_BUILTIN_CHAIN_IDS
                or cid in ALL_ENSEMBLE_CHAIN_IDS
                or cid in LEGACY_GOLD_BUILTIN_CHAIN_IDS
                or bool(c_copy.get("locked_builtin"))
                or bool(c_copy.get("is_ensemble"))
                or c_copy.get("slot_type") in ("builtin", "ensemble")
            ):
                # Built-ins and virtual ensembles are never stored as user chains on disk
                continue
            if cid in ALL_DISCOVERY_SLOT_IDS:
                tf_key, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[cid]
                steps_list = list(c_copy.get("steps") or [])
                is_emp = bool(c_copy.get("is_empty", False)) or len(steps_list) == 0
                if is_emp:
                    disc_by_id[cid] = build_empty_discovery_slot(cid)
                else:
                    disc_by_id[cid] = {
                        "id": cid,
                        "timeframe": tf_key,
                        "locked_builtin": False,
                        "is_discovery_slot": True,
                        "discovery_slot": slot_num,
                        "is_empty": False,
                        "slot_type": f"discovery_{slot_num}",
                        "name": build_discovery_slot_title(cid, steps_list, c_copy.get("name")),
                        "method_badge": str(c_copy.get("method_badge") or badge_code),
                        "order_mode": str(c_copy.get("order_mode") or "priority"),
                        "min_samples": int(c_copy.get("min_samples") or (4 if tf_key == "weekly" else 5)),
                        "max_cap": c_copy.get("max_cap"),
                        "steps": steps_list,
                    }
                continue

            if cid in seen_custom:
                continue
            seen_custom.add(cid)
            ch_tf = "weekly" if str(c_copy.get("timeframe") or "daily").strip().lower() == "weekly" else "daily"
            c_copy["timeframe"] = ch_tf
            c_copy["locked_builtin"] = False
            c_copy["is_discovery_slot"] = False
            c_copy["is_empty"] = False
            c_copy["slot_type"] = "custom"
            c_copy["order_mode"] = str(c_copy.get("order_mode") or "priority")
            if ch_tf == "weekly":
                custom_weekly.append(c_copy)
            else:
                custom_daily.append(c_copy)

        daily_out: List[Dict[str, Any]] = copy.deepcopy(DEFAULT_PRIORITY_CHAINS)
        for slot_id, _, _, _ in DISCOVERY_SLOT_SPECS["daily"]:
            daily_out.append(disc_by_id.get(slot_id) or build_empty_discovery_slot(slot_id))
        daily_out.extend(custom_daily)

        weekly_out: List[Dict[str, Any]] = copy.deepcopy(DEFAULT_WEEKLY_PRIORITY_CHAINS)
        for slot_id, _, _, _ in DISCOVERY_SLOT_SPECS["weekly"]:
            weekly_out.append(disc_by_id.get(slot_id) or build_empty_discovery_slot(slot_id))
        weekly_out.extend(custom_weekly)

        return daily_out + weekly_out

    def load_chains_state(self, timeframe: str = "daily") -> Dict[str, Any]:
        from .smart_narrowing import build_virtual_ensemble_chains

        self.ensure_initialized()
        tf = "weekly" if str(timeframe or "daily").strip().lower() == "weekly" else "daily"
        with open(self.chains_file, "r", encoding="utf-8") as f:
            state = json.load(f)

        persisted_chains = self._normalize_and_order_chains(state.get("chains") or [])
        daily_persisted = [c for c in persisted_chains if c["timeframe"] == "daily"]
        weekly_persisted = [c for c in persisted_chains if c["timeframe"] == "weekly"]

        daily_virtual = build_virtual_ensemble_chains(daily_persisted, timeframe="daily")
        weekly_virtual = build_virtual_ensemble_chains(weekly_persisted, timeframe="weekly")

        daily_chains = daily_persisted + daily_virtual
        weekly_chains = weekly_persisted + weekly_virtual
        all_chains = daily_chains + weekly_chains

        virt_daily = self._virtual_active_chain_ids.get("daily")
        daily_active_id = (
            virt_daily
            if (virt_daily and any(c["id"] == virt_daily for c in daily_chains))
            else str(state.get("active_chain_id") or daily_chains[0]["id"])
        )
        daily_active = next((c for c in daily_chains if c["id"] == daily_active_id), daily_chains[0])

        virt_weekly = self._virtual_active_chain_ids.get("weekly")
        weekly_active_id = (
            virt_weekly
            if (virt_weekly and any(c["id"] == virt_weekly for c in weekly_chains))
            else str(state.get("active_weekly_chain_id") or weekly_chains[0]["id"])
        )
        weekly_active = next((c for c in weekly_chains if c["id"] == weekly_active_id), weekly_chains[0])

        tf_chains = weekly_chains if tf == "weekly" else daily_chains
        tf_active = weekly_active if tf == "weekly" else daily_active

        return {
            "timeframe": tf,
            "active_chain_id": tf_active["id"],
            "active_daily_chain_id": daily_active["id"],
            "active_weekly_chain_id": weekly_active["id"],
            "active_chain": tf_active,
            "chains": tf_chains,
            "all_chains": all_chains,
        }

    def save_chain_or_activate(
        self,
        chain_id: Optional[str] = None,
        name: Optional[str] = None,
        method_badge: Optional[str] = None,
        order_mode: Optional[str] = None,
        min_samples: Optional[int] = None,
        max_cap: Optional[int] = None,
        steps: Optional[List[Dict[str, Any]]] = None,
        reset_defaults: bool = False,
        delete_chain_id: Optional[str] = None,
        timeframe: str = "daily",
    ) -> Dict[str, Any]:
        from .smart_narrowing import (
            ALL_BUILTIN_CHAIN_IDS,
            ALL_DISCOVERY_SLOT_IDS,
            ALL_ENSEMBLE_CHAIN_IDS,
            DEFAULT_PRIORITY_CHAINS,
            DEFAULT_WEEKLY_PRIORITY_CHAINS,
            ENSEMBLE_SPEC_BY_ID,
            PRIORITY_CHAINS_SCHEMA_VERSION,
            build_discovery_slot_title,
            build_empty_discovery_slot,
        )

        tf = "weekly" if str(timeframe or "daily").strip().lower() == "weekly" else "daily"
        clean_cid = str(chain_id).strip() if chain_id else None

        if delete_chain_id:
            del_id = str(delete_chain_id).strip()
            if del_id in ALL_ENSEMBLE_CHAIN_IDS:
                raise ValueError("فرمول‌های توافقی مجازی قفل هستند و قابل حذف نمی‌باشند.")
            if del_id in ALL_BUILTIN_CHAIN_IDS:
                raise ValueError("فرمول‌های پایه پیش‌فرض قفل هستند و قابل حذف نمی‌باشند.")

        has_mutation = any(
            v is not None for v in (steps, name, method_badge, min_samples, order_mode, max_cap)
        )

        if clean_cid and clean_cid in ALL_ENSEMBLE_CHAIN_IDS:
            if has_mutation:
                raise ValueError(
                    "فرمول‌های توافقی چندپایه مجازی قفل (Read-Only) هستند و قابل ویرایش یا بازنویسی نمی‌باشند."
                )
            # Pure in-memory activation of virtual ensemble: ZERO writes/mutations to priority_chains.json!
            ens_spec = ENSEMBLE_SPEC_BY_ID[clean_cid]
            eff_tf = "weekly" if ens_spec["timeframe"] == "weekly" else "daily"
            self._virtual_active_chain_ids[eff_tf] = clean_cid
            return self.load_chains_state(timeframe=eff_tf)

        if clean_cid and clean_cid in ALL_BUILTIN_CHAIN_IDS and has_mutation:
            raise ValueError(
                "فرمول‌های پایه پیش‌فرض قفل هستند و قابل بازنویسی نمی‌باشند؛ تغییرات را در «فرمول کشف ۱»، «فرمول کشف ۲» یا «فرمول جدید» ذخیره کنید."
            )

        self.ensure_initialized()
        with open(self.chains_file, "r", encoding="utf-8") as f:
            disk_state = json.load(f)

        persisted_chains = self._normalize_and_order_chains(disk_state.get("chains") or [])
        daily_persisted = [c for c in persisted_chains if c["timeframe"] == "daily"]
        weekly_persisted = [c for c in persisted_chains if c["timeframe"] == "weekly"]
        daily_active_id = str(disk_state.get("active_chain_id") or daily_persisted[0]["id"])
        weekly_active_id = str(disk_state.get("active_weekly_chain_id") or weekly_persisted[0]["id"])
        all_chains: List[Dict[str, Any]] = list(persisted_chains)

        if reset_defaults:
            self._virtual_active_chain_ids[tf] = None
            other_tf_chains = [c for c in all_chains if c.get("timeframe") != tf]
            normalized = self._normalize_and_order_chains(other_tf_chains)
            if tf == "weekly":
                weekly_active_id = DEFAULT_WEEKLY_PRIORITY_CHAINS[0]["id"]
            else:
                daily_active_id = DEFAULT_PRIORITY_CHAINS[0]["id"]
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_chain_id": daily_active_id,
                    "active_weekly_chain_id": weekly_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=tf)

        if delete_chain_id:
            del_id = str(delete_chain_id).strip()
            if del_id in ALL_DISCOVERY_SLOT_IDS:
                slot_tf, _, _, _ = ALL_DISCOVERY_SLOT_IDS[del_id]
                all_chains = [
                    build_empty_discovery_slot(del_id) if c["id"] == del_id else c
                    for c in all_chains
                ]
                if slot_tf == "weekly" and weekly_active_id == del_id:
                    weekly_active_id = DEFAULT_WEEKLY_PRIORITY_CHAINS[0]["id"]
                elif slot_tf == "daily" and daily_active_id == del_id:
                    daily_active_id = DEFAULT_PRIORITY_CHAINS[0]["id"]
                eff_tf = slot_tf
            else:
                target_del = next((c for c in all_chains if c["id"] == del_id), None)
                if target_del and target_del.get("locked_builtin"):
                    raise ValueError("فرمول پایه قفل است و قابل حذف نمی‌باشد.")
                eff_tf = str(target_del.get("timeframe") if target_del else tf).lower()
                all_chains = [c for c in all_chains if c["id"] != del_id]

            normalized = self._normalize_and_order_chains(all_chains)
            rem_daily = [c for c in normalized if c.get("timeframe") == "daily"]
            rem_weekly = [c for c in normalized if c.get("timeframe") == "weekly"]
            if not any(c["id"] == daily_active_id for c in rem_daily) and rem_daily:
                daily_active_id = rem_daily[0]["id"]
            if not any(c["id"] == weekly_active_id for c in rem_weekly) and rem_weekly:
                weekly_active_id = rem_weekly[0]["id"]

            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_chain_id": daily_active_id,
                    "active_weekly_chain_id": weekly_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=eff_tf if eff_tf in ("daily", "weekly") else tf)

        # Pure activation request for a persisted chain (no mutation fields passed)
        if clean_cid and not has_mutation:
            target_ch = next((c for c in all_chains if c["id"] == clean_cid), None)
            if target_ch is None:
                raise KeyError(f"فرمول اولویت '{clean_cid}' یافت نشد.")
            eff_tf = "weekly" if str(target_ch.get("timeframe") or tf).lower() == "weekly" else "daily"
            self._virtual_active_chain_ids[eff_tf] = None
            if eff_tf == "weekly":
                weekly_active_id = clean_cid
            else:
                daily_active_id = clean_cid
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_chain_id": daily_active_id,
                    "active_weekly_chain_id": weekly_active_id,
                    "chains": self._normalize_and_order_chains(all_chains),
                },
            )
            return self.load_chains_state(timeframe=eff_tf)

        # Saving into permanent Discovery Slot 1 or Discovery Slot 2
        if clean_cid and clean_cid in ALL_DISCOVERY_SLOT_IDS:
            slot_tf, slot_num, _, badge_code = ALL_DISCOVERY_SLOT_IDS[clean_cid]
            self._virtual_active_chain_ids[slot_tf] = None
            existing_slot = next((c for c in all_chains if c["id"] == clean_cid), None) or build_empty_discovery_slot(clean_cid)
            eff_steps = steps if steps is not None else list(existing_slot.get("steps") or [])
            is_emp = len(eff_steps) == 0
            if is_emp:
                updated_slot = build_empty_discovery_slot(clean_cid)
            else:
                updated_slot = {
                    "id": clean_cid,
                    "timeframe": slot_tf,
                    "locked_builtin": False,
                    "is_discovery_slot": True,
                    "discovery_slot": slot_num,
                    "is_empty": False,
                    "slot_type": f"discovery_{slot_num}",
                    "name": build_discovery_slot_title(clean_cid, eff_steps, name),
                    "method_badge": method_badge or existing_slot.get("method_badge") or badge_code,
                    "order_mode": order_mode or existing_slot.get("order_mode") or "priority",
                    "min_samples": int(
                        min_samples
                        if min_samples is not None
                        else (existing_slot.get("min_samples") or (4 if slot_tf == "weekly" else 5))
                    ),
                    "max_cap": (
                        (int(max_cap) if int(max_cap) > 0 else None)
                        if max_cap is not None
                        else existing_slot.get("max_cap")
                    ),
                    "steps": eff_steps,
                }
            all_chains = [updated_slot if c["id"] == clean_cid else c for c in all_chains]
            if slot_tf == "weekly":
                weekly_active_id = clean_cid
            else:
                daily_active_id = clean_cid
            normalized = self._normalize_and_order_chains(all_chains)
            self._write_json_atomic(
                self.chains_file,
                {
                    "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                    "active_chain_id": daily_active_id,
                    "active_weekly_chain_id": weekly_active_id,
                    "chains": normalized,
                },
            )
            return self.load_chains_state(timeframe=slot_tf)

        # Updating an existing custom chain or appending a brand-new custom chain (+ فرمول جدید)
        prefix = "custom-w" if tf == "weekly" else "custom"
        cid = clean_cid or f"{prefix}-{uuid.uuid4().hex[:6]}"
        existing = next((c for c in all_chains if c["id"] == cid), None)
        if existing:
            if existing.get("locked_builtin"):
                raise ValueError("فرمول پایه قفل است و قابل بازنویسی نمی‌باشد.")
            eff_tf = "weekly" if str(existing.get("timeframe") or tf).lower() == "weekly" else "daily"
            if name is not None:
                existing["name"] = name
            if method_badge is not None:
                existing["method_badge"] = method_badge
            if order_mode is not None:
                existing["order_mode"] = order_mode
            if min_samples is not None:
                existing["min_samples"] = int(min_samples)
            if max_cap is not None:
                existing["max_cap"] = int(max_cap) if int(max_cap) > 0 else None
            if steps is not None:
                existing["steps"] = steps
            tf = eff_tf
        else:
            same_tf_custom_count = sum(
                1
                for c in all_chains
                if c.get("timeframe") == tf
                and not c.get("locked_builtin")
                and not c.get("is_discovery_slot")
            )
            next_disc_num = 3 + same_tf_custom_count
            eff_steps = steps or []
            preview_cols = [
                str(s.get("col_key") or "").replace("ELE-", "")
                for s in eff_steps
                if s.get("col_key")
            ][:4]
            preview_str = (" · " + " ← ".join(preview_cols)) if preview_cols else ""
            default_name = f"➕ فرمول کشف {next_disc_num}{preview_str}"
            default_badge = f"W-DISC-{next_disc_num}" if tf == "weekly" else f"DISC-{next_disc_num}"
            all_chains.append(
                {
                    "id": cid,
                    "timeframe": tf,
                    "locked_builtin": False,
                    "is_discovery_slot": False,
                    "is_empty": False,
                    "slot_type": "custom",
                    "name": name or default_name,
                    "method_badge": method_badge or default_badge,
                    "order_mode": order_mode or "priority",
                    "min_samples": int(min_samples or (4 if tf == "weekly" else 5)),
                    "max_cap": int(max_cap) if max_cap else None,
                    "steps": eff_steps,
                }
            )

        self._virtual_active_chain_ids[tf] = None
        if tf == "weekly":
            weekly_active_id = cid
        else:
            daily_active_id = cid

        normalized = self._normalize_and_order_chains(all_chains)
        self._write_json_atomic(
            self.chains_file,
            {
                "schema_version": PRIORITY_CHAINS_SCHEMA_VERSION,
                "active_chain_id": daily_active_id,
                "active_weekly_chain_id": weekly_active_id,
                "chains": normalized,
            },
        )
        return self.load_chains_state(timeframe=tf)



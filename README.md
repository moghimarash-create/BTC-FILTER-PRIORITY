# GOLD-FILTER-PRIORITY

**100% Database-Driven 94-Column Filter Workbench, Step-by-Step Priority Narrowing Funnel, Anti-Overfitting KPI Engine, Auto-Rule Scanner (80%+), and 52-Day Forward Radar.**

- **Backend:** Python 3.11+ · FastAPI · DuckDB · PyArrow / ZSTD Parquet · OpenPyXL (`SafeJSONResponse` protected)
- **Frontend:** React 18 · TypeScript · Vite · Tailwind CSS (Persian RTL with isolated LTR monospace numeric/code tokens)
- **Zero External Coupling:** Completely standalone — zero connection or code dependency on `ASTRO-FORMULA-UNIFIED` or any astronomical calculation library. All statistics, counts, Win Rates, directions (`UP` / `DOWN` / `PENDING`), and price averages are computed 100% directly via DuckDB SQL over the 94-column dataset (`A` through `CP`).

---

## Core Capabilities

1. **Read-Only Google Sheets Sync + Persistent Local Parquet Cache + Direct `.xlsx` Upload**
   - Default profile: `GOLD (XAUUSD · 94 Cols)` reading tab `GOLD_TAB3_MERGED_2012_2027` (`4,704` data rows, `3,914` daily rows, `3,862` settled rows, `52` upcoming `PENDING` rows up to `2027-02-26`).
   - Strictly `spreadsheets.readonly` via `GOOGLE_SERVICE_ACCOUNT_JSON` (raw JSON or Base64) with `valueRenderOption="FORMATTED_STRING"` so 4-digit binary geomancy codes (`0100` in `GEO-FIG`), phase signs (`+-+`, `---` in `BCD_Phase`), and elemental counts (`8 AIR`, `3 FIRE`) remain 100% intact.
   - Multi-profile Dataset Switcher (`GOLD`, `SILVER`, `BTC`, etc.) persisted under `/app/data/datasets/{profile_id}.parquet`.
2. **Live Step-by-Step Priority Narrowing Funnel**
   - Chain filters in priority order (`Step 1 → Step 2 → ...`), inspect remaining sample count `N` and `UP% / DOWN%` at every step, toggle individual steps `ON/OFF` without deleting them, reorder priority `◀ / ▶`, and save directly to the Priority Formula Bank.
3. **4 Anti-Overfitting KPI Windows + Real Target Date Outcome**
   - Full History (`2012–2026` or strictly `< Target Date` in `🛡️ Walk-Forward` mode), Trailing `365d`, `90d`, and `45d / 30d`, plus `WIN ✅` / `LOSS ❌` / `PENDING ⏳` status on Target Date.
4. **6 Modular Collapsible Drawers for All 94 Columns (`A..CP`)**
   - Displays Excel column letter, exact column name, real Target Date value badge, one-click `[= روز هدف]` lock button, `NOT` exclusion mode, multi-select checkboxes (`OR` inside column, `AND` across columns), and `Min / Max` numeric range filters.
5. **Auto-Rule Scanner (80%+) & 52-Day Forward Radar (`2026-12-17` – `2027-02-26`)**
   - Exhaustively discovers non-collinear 2-column and 3-column rules matching Target Date in DuckDB, and evaluates the saved Priority Formula Bank (`/app/data/saved_formulas.json`) across all 52 upcoming `PENDING` trading days.
6. **3-Sheet `.xlsx` Export**
   - Downloads `Summary_And_Funnel`, `Filtered_Rows_94Cols` (preserving exact formatted text cells), and `Pending_52Days_Radar`.

---

## Running Locally

```bash
pip install -r requirements.txt
pytest -v

cd frontend
npm install
npm run build
cd ..

PORT=8080 uvicorn backend.main:app --host 0.0.0.0 --port 8080
```

## Railway Deployment

Deployed as a single multi-stage `Dockerfile` listening on `0.0.0.0:$PORT` with `/api/health` healthcheck and `/app/data` persistent storage. Optional `GOOGLE_SERVICE_ACCOUNT_JSON` (raw JSON or Base64) enables live Read-Only syncing from private Google Sheets.

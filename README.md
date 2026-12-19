# BTC-FILTER-PRIORITY

**100% Database-Driven 94-Column Bitcoin (`BTCUSD`) Filter Workbench, Step-by-Step Priority Narrowing Funnel, 7-Day & Raw-Sum Weekly Aggregator, and Kalshi `KXBTCD` `17:00 ET` Barbell Target & Strike Engine.**

- **Backend:** Python 3.12 · FastAPI · DuckDB · PyArrow / ZSTD Parquet · In-Memory Bitmask/Prefix-XOR Engine · `httpx` + `cryptography` (`Ed25519` & `RSA-PSS`) · `SafeJSONResponse`
- **Frontend:** React 18 · TypeScript · Vite · Tailwind CSS (Persian RTL with isolated LTR monospace `tabular-nums` numeric/price formatting)
- **Zero External Coupling:** 100% standalone — zero dependency on `GOLD-FILTER-PRIORITY`, `ASTRO-FORMULA-UNIFIED`, `PR-BTCUSD-FUSION-SIGNAL`, or `KALSHI-SIGNAL-HUB`. All signals, empirical quantiles (`TP1=P25`, `TP2=P50`, `TP3=P75`, `Adverse_Bound`), and Kalshi strike fair probabilities are computed directly by counting leak-free (`Date < T`) surviving 94-column rows (`A..CP`).

---

## Core Capabilities

1. **94-Column 7-Day Bitcoin Dataset + Raw-Sum Weekly (`MONDAY..SUNDAY`) Slice**
   - Default profile: `BTC (BTCUSD · 94 Cols)` seeded at `seeds/btc.parquet` (`6,181` rows × `94` columns `A..CP`: `5,408` `DAILY` 7-day rows = `5,116` settled + `292` `PENDING`; `773` `WEEKLY` Raw-Sum rows = `731` settled + `42` `PENDING`).
   - Supports Read-Only Google Sheets sync (`spreadsheets.readonly`, `FORMATTED_STRING`) and direct `.xlsx` / `.csv` upload.
2. **Smart Narrowing Priority Engine (`100% Coverage` · `pct` Default Scaling)**
   - Progressive step-by-step narrowing with automatic `SKIPPED` guard when sample size would fall below `min_samples`, deterministic database tie-breaking, and percentage-locked empirical scaling (`P0 * (1 + Return_Pct_i / 100)`) with `$250` daily / `$500` weekly strike steps.
3. **4-Window Anti-Overfit Walk-Forward Optimizer**
   - Evaluates 7-day daily horizons (`30D / 91D / 182D / 365D`) and weekly horizons (`13W / 26W / 52W / 104W`) strictly Walk-Forward (`Date < Target`).
4. **Kalshi Trade API v2 (`KXBTCD` `17:00 ET` Settlement Guard)**
   - Strictly locks onto `17:00 ET` (`5:00 PM ET`, hour suffix `17`) settlement events in `KXBTCD`, filtering out intraday hourly expirations, with `Dry-Run` default safety, 70/30 Barbell recommender, official fee & Quarter-Kelly sizing, and `Auto-TP` resting exit support.
5. **4-Sheet `.xlsx` Export**
   - Downloads `Summary_And_Funnel`, `Filtered_Rows_94Cols`, `Pending_52Days_Radar`, and `Kalshi_Targets_Strikes` (`#,##0.00` 5-digit BTC formatting).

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

Deployed as a single multi-stage `Dockerfile` listening on `0.0.0.0:$PORT` with `/api/health` healthcheck and `/app/data` persistent volume (`seeds/btc.parquet`, `priority_chains.json`, `kalshi_auth.json` at `0600`, `kalshi_paper_trades.json`).


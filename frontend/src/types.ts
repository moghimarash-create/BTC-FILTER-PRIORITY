export interface FilterStep {
  id: string;
  col_key: string;
  mode: 'categorical' | 'range';
  values: string[];
  min?: number | string | null;
  max?: number | string | null;
  negate: boolean;
  enabled: boolean;
}

export interface ColumnOption {
  value: string;
  count: number;
}

export interface ColumnMeta {
  index: number;
  excel_letter: string;
  col_key: string;
  name: string;
  persian_label: string;
  group_id: number;
  group_title: string;
  drawer_id: number;
  drawer_title: string;
  kind: 'categorical' | 'numeric' | 'discrete_numeric' | 'date' | 'blank';
  has_numeric: boolean;
  is_outcome: boolean;
  scanner_eligible: boolean;
  str_col: string;
  num_col: string | null;
  min_val: number | null;
  max_val: number | null;
  options: ColumnOption[];
  unique_count: number;
  target_value: string;
}

export interface DatasetProfile {
  id: string;
  name: string;
  symbol: string;
  spreadsheet_url: string;
  spreadsheet_id: string;
  sheet_tab: string;
  gid?: string | null;
  is_default: boolean;
  has_parquet?: boolean;
  last_synced_at?: string | null;
  last_sync_source?: string | null;
}

export interface DateEntry {
  date: string;
  actual_dir: string;
  weekday: string;
}

export interface DatasetAudit {
  profile_id: string;
  columns_count: number;
  total_rows: number;
  daily_rows: number;
  weekly_monthly_rows: number;
  settled_rows: number;
  up_rows: number;
  down_rows: number;
  pending_rows: number;
  min_date: string;
  max_date: string;
  last_settled_date: string;
  first_pending_date: string;
  dates: DateEntry[];
  parquet_size_kb: number;
  query_ms: number;
}

export interface StatsBlock {
  total_rows: number;
  settled_count: number;
  up_count: number;
  down_count: number;
  pending_count: number;
  up_pct: number;
  down_pct: number;
  win_rate_pct: number;
  dominant_dir: 'UP' | 'DOWN' | 'NEUTRAL';
  avg_price_change: number;
  sum_price_change: number;
  avg_return_pct: number;
  sum_return_pct: number;
  directional_avg_usd: number;
  directional_sum_usd: number;
  upcoming_pending_matches?: number;
  n_365d?: number;
  win_rate_365d?: number | null;
  n_90d?: number;
  win_rate_90d?: number | null;
}

export interface KpiCardData extends StatsBlock {
  title: string;
  window_label: string;
  sub_30d?: StatsBlock;
}

export interface FunnelStepResult {
  step_index: number;
  id: string;
  col_key: string;
  excel_letter: string;
  name: string;
  persian_label: string;
  enabled: boolean;
  negate: boolean;
  values: string[];
  min?: number | string | null;
  max?: number | string | null;
  label: string;
  retention_pct: number;
  stats: StatsBlock;
}

export interface TargetAudit {
  target_date: string;
  exists: boolean;
  matches_active_filter: boolean;
  actual_dir: string;
  predicted_dir: string;
  verdict: 'WIN' | 'LOSS' | 'PENDING' | 'NEUTRAL' | 'UNKNOWN';
  open_price: number | null;
  close_price: number | null;
  price_change: number | null;
  return_pct: number | null;
  summary_badges: Record<string, string>;
}

export interface GridRow {
  row_order: number;
  norm_date: string;
  actual_dir: string;
  cells: Record<string, string>;
}

export interface WorkbenchQueryResponse {
  ok: boolean;
  profile_id: string;
  filter_sql_ms: number;
  query_ms: number;
  walk_forward: boolean;
  daily_only: boolean;
  anchor_date: string;
  baseline: StatsBlock;
  funnel: FunnelStepResult[];
  kpis: {
    full_history: KpiCardData;
    last_365d: KpiCardData;
    last_90d: KpiCardData;
    last_45d: KpiCardData;
  };
  target_audit: TargetAudit;
  upcoming_pending_matches: Array<{
    date: string;
    weekday: string;
    geo_fig: string;
    bcd_phase: string;
    elem_pair: string;
    polarity_lock: string;
    astro_power_tier: string;
  }>;
  grid: {
    page: number;
    page_size: number;
    total_rows: number;
    total_pages: number;
    rows: GridRow[];
  };
}

export interface ScannerRule {
  rank: number;
  combo_size: number;
  dominant_dir: 'UP' | 'DOWN';
  win_rate_pct: number;
  settled_count: number;
  up_count: number;
  down_count: number;
  avg_price_change: number;
  directional_avg_usd: number;
  n_365d: number;
  win_rate_365d: number | null;
  n_90d: number;
  win_rate_90d: number | null;
  pending_hits: number;
  title: string;
  filters: Array<{
    col_key: string;
    excel_letter: string;
    name: string;
    persian_label: string;
    mode: 'categorical' | 'range';
    values: string[];
    negate: boolean;
    enabled: boolean;
  }>;
}

export interface SavedFormula {
  id: string;
  priority: number;
  name: string;
  description: string;
  enabled: boolean;
  expected_dir?: string | null;
  filters: FilterStep[];
  filter_labels?: string[];
  stats?: StatsBlock;
  pending_dates?: string[];
}

export interface TriggeredFormula {
  formula_id: string;
  priority: number;
  name: string;
  predicted_dir: string;
  win_rate_pct: number;
  settled_count: number;
  avg_price_change: number;
  filters: FilterStep[];
}

export interface RadarDay {
  row_order: number;
  date: string;
  day: string;
  weekday: string;
  geo_fig: string;
  bcd_phase: string;
  elem_pair: string;
  polarity_lock: string;
  astro_power_tier: string;
  ruler_sync: string;
  triggered_formulas: TriggeredFormula[];
  primary_signal: TriggeredFormula | null;
  consensus_dir: string;
}

export interface FormulasAndRadarResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  formulas: SavedFormula[];
  radar_summary: {
    total_pending_days: number;
    active_signal_days: number;
    up_signal_days: number;
    down_signal_days: number;
    unmatched_days: number;
    date_from: string;
    date_to: string;
  };
  radar_days: RadarDay[];
}

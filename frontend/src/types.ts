export type ActiveTab = 'manual' | 'auto' | 'weekly' | 'optimizer';

export interface ColumnSchemaItem {
  index: number;
  excel_letter: string;
  col_key: string;
  name: string;
  persian_label: string;
  group_id: number;
  group_title: string;
  kind: 'categorical' | 'numeric' | 'discrete_numeric' | 'date' | 'blank';
  has_numeric: boolean;
  is_outcome: boolean;
  scanner_eligible: boolean;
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

export interface ManualFilterInput {
  col_key: string;
  mode: 'categorical' | 'range';
  values: string[];
  tolerance?: number | null;
  min?: number | string | null;
  max?: number | string | null;
  lock_target?: boolean;
  negate?: boolean;
  enabled: boolean;
}

export interface DropdownOption {
  value: string;
  count: number;
  up_count: number;
  down_count: number;
  win_rate_pct: number;
  dominant_dir: 'UP' | 'DOWN' | 'TIE';
  is_target: boolean;
}

export interface DropdownMeta {
  col_key: string;
  index?: number;
  excel_letter: string;
  name: string;
  short_label: string;
  persian_label: string;
  group_id?: number;
  group_title?: string;
  kind: string;
  has_numeric: boolean;
  is_outcome?: boolean;
  excel_min: number | null;
  excel_max: number | null;
  target_value: string;
  target_num: number | null;
  target_count: number;
  target_up_count?: number;
  target_down_count?: number;
  total_distinct?: number;
  matching_distinct?: number;
  options: DropdownOption[];
}

export interface AutoFilterFacetResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  target_date: string;
  context_pool_rows: number;
  facet: DropdownMeta;
}

export interface NextRecommendation {
  col_key: string;
  excel_letter: string;
  name: string;
  short_label: string;
  persian_label: string;
  value: string;
  count: number;
  up_count: number;
  down_count: number;
  win_rate_pct: number;
}

export interface AppliedManualFilter {
  col_key: string;
  name: string;
  persian_label?: string;
  excel_letter: string;
  clamped_range?: [number, number] | null;
  values: string[];
  tolerance?: number | string | null;
  min?: number | string | null;
  max?: number | string | null;
  lock_target?: boolean;
  negate?: boolean;
  after_count?: number;
  after_up?: number;
  after_down?: number;
}

export interface RowSummary {
  row_order: number;
  display_rank?: number;
  date: string;
  date_raw: string;
  day: string;
  weekday: string;
  price: number | null;
  open_price: number | null;
  close_price: number | null;
  price_change: number | null;
  return_pct: number | null;
  actual_dir: string;
  prim: string[];
  final: string[];
  ele_p: string[];
  geo_fig: string;
  cells: Record<string, string>;
}

export interface ManualDayResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  target_date: string;
  target_day: string;
  target_day_persian: string;
  day_filter: string;
  resolved_day_name: string;
  include_today: boolean;
  base_pool_rows: number;
  target_row: RowSummary;
  next_recommendation?: NextRecommendation | null;
  stats: {
    total_rows: number;
    up_count: number;
    down_count: number;
    avg_up: number;
    avg_down: number;
    sum_price_change: number;
    avg_price_change: number;
    win_rate_pct: number;
    dominant_dir: string;
  };
  dropdowns: DropdownMeta[];
  applied_filters: AppliedManualFilter[];
  pagination: {
    page: number;
    page_size: number;
    total_rows: number;
    total_pages: number;
    from_row: number;
    to_row: number;
  };
  rows: RowSummary[];
}

export interface ChainStep {
  col_key: string;
  mode: 'exact' | 'range';
  tolerance: number;
  enabled: boolean;
  label?: string;
}

export interface PriorityChain {
  id: string;
  name: string;
  method_badge: string;
  order_mode?: 'priority' | 'largest_freq';
  min_samples: number;
  max_cap?: number | null;
  steps: ChainStep[];
}

export interface AutoStepTrace {
  step: number;
  col_key: string;
  excel_letter: string;
  name: string;
  persian_label: string;
  mode: string;
  tolerance: number;
  applied_value: string;
  clamped_bounds?: [number, number] | null;
  before_count: number;
  after_count: number;
  raw_candidate_count: number;
  status: 'APPLIED' | 'SKIPPED';
  status_label: string;
}

export interface AutoRunResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  target_date: string;
  include_today: boolean;
  min_samples: number;
  max_cap?: number | null;
  order_mode?: string;
  method_badge: string;
  target_row: RowSummary;
  predicted_dir: 'UP' | 'DOWN';
  tie_broken_by?: string | null;
  actual_dir: string;
  outcome: 'WIN' | 'LOSS' | 'PENDING' | 'UNKNOWN';
  up_count: number;
  down_count: number;
  final_count: number;
  win_rate_pct: number;
  avg_up: number;
  avg_down: number;
  avg_price_change: number;
  steps: AutoStepTrace[];
  final_rows: RowSummary[];
}

export interface WeeklyDayItem {
  date: string;
  date_raw: string;
  day: string;
  day_persian?: string;
  weekday: string;
  price: number | null;
  price_change: number | null;
  actual_dir: string;
  predicted_dir: 'UP' | 'DOWN';
  tie_broken_by?: string | null;
  outcome: 'WIN' | 'LOSS' | 'PENDING';
  pnl_usd: number | null;
  final_count: number;
  up_count: number;
  down_count: number;
  confidence_pct: number;
  applied_steps: number;
  skipped_steps: number;
  applied_preview: string;
  geo_fig: string;
  bcd_phase: string;
}

export interface WeekBlock {
  week_number: number;
  week_monday: string;
  week_friday: string;
  total_days: number;
  settled_days: number;
  pending_days: number;
  dropped_days?: number;
  wins: number;
  losses: number;
  win_rate_pct: number | null;
  pnl_usd: number;
  days: WeeklyDayItem[];
}

export interface MonthlyBreakdownItem {
  month: string;
  days: number;
  wins: number;
  losses: number;
  net_wins: number;
  win_rate_pct: number;
  pnl_usd: number;
}

export interface WeeklyScheduleResponse {
  ok: boolean;
  profile_id: string;
  chain_name: string;
  query_ms: number;
  window: string;
  order_mode?: string;
  min_samples: number;
  coverage_pct: number;
  dropped_days?: number;
  start_date?: string;
  last_settled_date?: string;
  summary: {
    settled_days: number;
    settled_wins: number;
    settled_losses: number;
    net_wins?: number;
    dropped_days?: number;
    coverage_pct?: number;
    overall_win_rate_pct: number;
    up_signals?: {
      wins: number;
      losses: number;
      total: number;
      win_rate_pct: number;
    };
    down_signals?: {
      wins: number;
      losses: number;
      total: number;
      win_rate_pct: number;
    };
    total_pnl_usd: number;
    settled_weeks_count: number;
    weeks_80_plus: number;
    weeks_90_plus?: number;
    pending_days: number;
    pending_up: number;
    pending_down: number;
  };
  monthly_breakdown?: MonthlyBreakdownItem[];
  weeks: WeekBlock[];
}

export interface OptimizedChainCandidate {
  rank: number;
  steps_count: number;
  win_rate_1m: number;
  wins_1m: number;
  days_1m: number;
  weeks_80_plus_1m?: number;
  weeks_90_plus_1m?: number;
  total_weeks_1m?: number;
  pnl_1m_usd?: number;
  win_rate_3m: number;
  wins_3m: number;
  days_3m: number;
  pnl_3m_usd?: number;
  coverage_pct: number;
  chain_title: string;
  steps: ChainStep[];
}

export interface OptimizerResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  evaluated_candidates: number;
  min_samples: number;
  max_steps: number;
  require_day_first: boolean;
  chains: OptimizedChainCandidate[];
}

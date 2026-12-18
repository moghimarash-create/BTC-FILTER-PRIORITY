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

export type KalshiScalingMode = 'pct' | 'dollar';
export type KalshiBasePriceSource = 'actual_open' | 'latest_settled_close' | 'user_override';
export type KalshiEdgeSide = 'YES' | 'NO';

export interface KalshiTargetLevel {
  price: number;
  delta: number;
  pct: number;
  ref_date: string;
  ref_return_pct: number;
  ref_price_change: number;
  ref_open_price: number;
  ref_close_price: number;
  hit: boolean | null;
}

export interface KalshiAdverseBound extends KalshiTargetLevel {
  adverse_count: number;
  is_pure_fallback: boolean;
  label: string;
}

export interface KalshiStrikeRow {
  strike: number;
  bracket_upper: number;
  offset_from_p0: number;
  offset_pct: number;
  total_count: number;
  above_count: number;
  below_count: number;
  bracket_count: number;
  prob_above: number;
  prob_below: number;
  prob_bracket: number;
  fair_yes_cents: number;
  fair_no_cents: number;
  fair_bracket_cents: number;
  is_center: boolean;
  tags: string[];
  actual_settled_above: boolean | null;
  actual_in_bracket: boolean | null;
}

export interface KalshiModePayload {
  scaling_mode: KalshiScalingMode;
  k_center: number;
  tp1: KalshiTargetLevel | null;
  tp2: KalshiTargetLevel | null;
  tp3: KalshiTargetLevel | null;
  min_twin: KalshiTargetLevel | null;
  best_twin: KalshiTargetLevel | null;
  adverse_bound: KalshiAdverseBound | null;
  strike_ladder: KalshiStrikeRow[];
  custom_strike_eval: KalshiStrikeRow | null;
}

export interface KalshiTwinPoint {
  date: string;
  actual_dir: 'UP' | 'DOWN';
  open_price: number;
  close_price: number;
  price_change: number;
  return_pct: number;
  projected_close_pct: number;
  projected_close_dollar: number;
}

export interface KalshiTargetsPayload {
  target_date: string;
  strict_walk_forward: boolean;
  max_twin_date: string | null;
  predicted_dir: 'UP' | 'DOWN';
  actual_dir: string;
  actual_open_price: number | null;
  actual_close_price: number | null;
  latest_settled_date: string | null;
  latest_settled_close: number | null;
  default_base_price: number;
  default_base_price_source: 'actual_open' | 'latest_settled_close';
  base_price: number;
  base_price_source: KalshiBasePriceSource;
  scaling_mode: KalshiScalingMode;
  strike_step: number;
  total_twins: number;
  up_twins: number;
  down_twins: number;
  aligned_count: number;
  adverse_count: number;
  k_center: number;
  tp1: KalshiTargetLevel | null;
  tp2: KalshiTargetLevel | null;
  tp3: KalshiTargetLevel | null;
  min_twin: KalshiTargetLevel | null;
  best_twin: KalshiTargetLevel | null;
  adverse_bound: KalshiAdverseBound | null;
  strike_ladder: KalshiStrikeRow[];
  custom_strike_eval: KalshiStrikeRow | null;
  modes: {
    pct?: KalshiModePayload;
    dollar?: KalshiModePayload;
  };
  twins: KalshiTwinPoint[];
}

export interface TargetHitRatesSummary {
  settled_days: number;
  win_days: number;
  tp1_hits: number;
  tp2_hits: number;
  tp3_hits: number;
  overall_tp1_hit_pct: number;
  overall_tp2_hit_pct: number;
  overall_tp3_hit_pct: number;
  win_day_tp1_hits: number;
  win_day_tp2_hits: number;
  win_day_tp3_hits: number;
  win_day_tp1_hit_pct: number;
  win_day_tp2_hit_pct: number;
  win_day_tp3_hit_pct: number;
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
  projected_close_pct?: number | null;
  projected_close_dollar?: number | null;
  projected_close?: number | null;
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
  kalshi_targets?: KalshiTargetsPayload;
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
  kalshi_targets?: KalshiTargetsPayload;
}

export interface WeeklyDayItem {
  date: string;
  date_raw: string;
  day: string;
  day_persian?: string;
  weekday: string;
  price: number | null;
  open_price?: number | null;
  close_price?: number | null;
  base_price?: number | null;
  base_price_source?: KalshiBasePriceSource;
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
  tp1_price?: number | null;
  tp1_pct?: number | null;
  tp1_delta?: number | null;
  tp1_hit?: boolean | null;
  tp2_price?: number | null;
  tp2_pct?: number | null;
  tp2_delta?: number | null;
  tp2_hit?: boolean | null;
  tp3_price?: number | null;
  tp3_pct?: number | null;
  tp3_delta?: number | null;
  tp3_hit?: boolean | null;
  adverse_price?: number | null;
  adverse_pct?: number | null;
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
  tp1_hits?: number;
  tp2_hits?: number;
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
  tp1_hits?: number;
  tp2_hits?: number;
  tp1_hit_pct?: number;
  tp2_hit_pct?: number;
}

export interface WeeklyScheduleResponse {
  ok: boolean;
  profile_id: string;
  chain_name: string;
  query_ms: number;
  window: string;
  order_mode?: string;
  scaling_mode?: KalshiScalingMode;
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
    tp1_hits?: number;
    tp2_hits?: number;
    tp3_hits?: number;
    overall_tp1_hit_pct?: number;
    overall_tp2_hit_pct?: number;
    overall_tp3_hit_pct?: number;
    win_day_tp1_hits?: number;
    win_day_tp2_hits?: number;
    win_day_tp3_hits?: number;
    win_day_tp1_hit_pct?: number;
    win_day_tp2_hit_pct?: number;
    win_day_tp3_hit_pct?: number;
    target_hit_rates?: TargetHitRatesSummary;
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

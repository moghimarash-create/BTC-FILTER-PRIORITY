export type ActiveTab = 'manual' | 'auto' | 'weekly' | 'optimizer' | 'daily_report';
export type TimeframeMode = 'daily' | 'weekly';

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
  kalshi_daily_series?: string;
  kalshi_weekly_series?: string;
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

export interface WeeklyDateEntry {
  date: string;
  week_start_date: string;
  week_end_date: string;
  trading_days_count: number;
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
  weekly_rows?: number;
  weekly_settled_rows?: number;
  weekly_up_rows?: number;
  weekly_down_rows?: number;
  weekly_pending_rows?: number;
  weekly_min_date?: string;
  weekly_max_date?: string;
  weekly_last_settled_date?: string;
  weekly_first_pending_date?: string;
  weekly_dates?: WeeklyDateEntry[];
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
export type KalshiBasePriceSource =
  | 'actual_open'
  | 'week_open'
  | 'latest_settled_close'
  | 'kalshi_implied_spot'
  | 'user_override';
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
  fair_value_cents?: number;
  simulator_side?: 'YES' | 'NO';
  simulator_market_cents?: number;
  net_edge_cents?: number;
  raw_quarter_kelly_pct?: number;
  adjusted_quarter_kelly_pct?: number;
  raw_recommended_contracts?: number;
  recommended_contracts?: number;
  consensus_multiplier?: number;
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
  weight?: number;
  overlap_count?: number;
  overlap_denominator?: number;
  all_members_overlap_count?: number;
  total_members?: number;
  matched_formulas?: string[];
  formula_slots?: string[];
  winning_slots?: string[];
}

export interface KalshiConsensusFormulaStat {
  slot_type: string;
  short_label: string;
  predicted_dir: 'UP' | 'DOWN';
  aligned_with_consensus: boolean;
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  weight_share_pct: number;
}

export interface KalshiConsensusMeta {
  k_active: number;
  agree_count: number;
  total_evaluated: number;
  up_votes: number;
  down_votes: number;
  consensus_dir: 'UP' | 'DOWN';
  consensus_prob_pct: number;
  equal_weight_up_prob_pct: number;
  equal_weight_down_prob_pct: number;
  is_unanimous: boolean;
  is_full_3of3: boolean;
  vote_rule: string;
  badge_text: string;
  pool_mode?: string;
  ensemble_id?: string;
  winning_slots: string[];
  per_formula: KalshiConsensusFormulaStat[];
}

export type KalshiConsensusSizingTier = 'FULL' | 'STRONG' | 'CAUTIOUS' | 'CONTRARIAN';

export interface KalshiConsensusSizing {
  enabled: boolean;
  is_ensemble: boolean;
  tier: KalshiConsensusSizingTier | string;
  agree_count: number;
  total_members: number;
  vote_ratio: string;
  predicted_dir: 'UP' | 'DOWN';
  ref_consensus_dir?: 'UP' | 'DOWN';
  ref_agree_count?: number;
  ref_total_members?: number;
  aligned_with_ref_majority?: boolean;
  multiplier: number;
  effective_multiplier: number;
  raw_anchor_weight_pct: number;
  raw_sniper_weight_pct: number;
  anchor_weight_pct: number;
  sniper_weight_pct: number;
  barbell_split_label: string;
  raw_barbell_split_label: string;
  badge_text: string;
  strict_walk_forward?: boolean;
  dropped?: number;
  target_date?: string;
  timeframe?: TimeframeMode;
  ensemble_id?: string | null;
  reference_votes?: Array<{
    short_label: string;
    chain_id: string;
    predicted_dir: 'UP' | 'DOWN';
    is_aligned: boolean;
    is_fallback_for_empty_slot?: boolean;
  }>;
}

export interface KalshiTargetsPayload {
  timeframe?: TimeframeMode;
  target_date: string;
  strict_walk_forward: boolean;
  max_twin_date: string | null;
  predicted_dir: 'UP' | 'DOWN';
  actual_dir: string;
  actual_open_price: number | null;
  actual_close_price: number | null;
  latest_settled_date: string | null;
  latest_settled_close: number | null;
  stale_trading_days?: number;
  default_base_price: number;
  default_base_price_source: KalshiBasePriceSource;
  base_price: number;
  base_price_source: KalshiBasePriceSource;
  scaling_mode: KalshiScalingMode;
  strike_step: number;
  total_twins: number;
  up_twins: number;
  down_twins: number;
  aligned_count: number;
  adverse_count: number;
  equal_weight_consensus?: boolean;
  k_active_formulas?: number;
  consensus_meta?: KalshiConsensusMeta | null;
  consensus_sizing_enabled?: boolean;
  consensus_sizing?: KalshiConsensusSizing | null;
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
  week_start_date?: string;
  week_end_date?: string;
  trading_days_count?: number;
  days_badge?: string;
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
  overlap_count?: number;
  overlap_denominator?: number;
  all_members_overlap_count?: number;
  total_members?: number;
  matched_formulas?: string[];
}

export interface ManualDayResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: TimeframeMode;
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

export interface ColumnDefaultTolerance {
  col_key: string;
  eligible: boolean;
  mode: 'exact' | 'range';
  tolerance: number;
  has_numeric_bounds: boolean;
  excel_min: number | null;
  excel_max: number | null;
  family_key: string;
  family_label: string;
}

export interface PriorityChain {
  id: string;
  timeframe?: TimeframeMode;
  locked_builtin?: boolean;
  is_ensemble?: boolean;
  ensemble_group?: 'base3' | 'ref3' | 'base5' | string;
  pool_mode?: 'union' | 'aligned' | string;
  member_count?: number;
  member_ids?: string[];
  member_slot_ids?: string[];
  is_discovery_slot?: boolean;
  discovery_slot?: number;
  is_empty?: boolean;
  slot_type?: 'builtin' | 'ensemble' | 'discovery_1' | 'discovery_2' | 'custom' | string;
  name: string;
  method_badge: string;
  order_mode?: 'priority' | 'largest_freq';
  min_samples: number;
  max_cap?: number | null;
  steps: ChainStep[];
}

export interface EnsembleMemberTrace {
  member_index: number;
  chain_id: string;
  slot_id: string;
  slot_type: string;
  short_label: string;
  name: string;
  method_badge: string;
  is_fallback_for_empty_slot?: boolean;
  predicted_dir: 'UP' | 'DOWN';
  is_aligned: boolean;
  status: 'INCLUDED' | 'EXCLUDED_MINORITY';
  pool_status: 'INCLUDED' | 'EXCLUDED_MINORITY';
  status_label: string;
  up_count: number;
  down_count: number;
  final_count: number;
  confidence_pct: number;
  win_rate_pct: number;
  applied_steps: number;
  skipped_steps: number;
  applied_summary: string[];
  applied_preview?: string;
  tie_broken_by?: string | null;
  max_twin_date?: string | null;
}

export interface EnsembleMetaPayload {
  ensemble_id: string;
  name: string;
  method_badge: string;
  timeframe: TimeframeMode;
  ensemble_group: 'base3' | 'ref3' | 'base5' | string;
  pool_mode: 'union' | 'aligned' | string;
  predicted_dir: 'UP' | 'DOWN';
  up_votes: number;
  down_votes: number;
  agree_count: number;
  total_members: number;
  included_members_count: number;
  excluded_members_count: number;
  is_unanimous: boolean;
  badge_text: string;
  unique_twins_count: number;
  up_twins: number;
  down_twins: number;
  pool_win_rate_pct: number;
  raw_member_twins_sum: number;
  raw_all_members_twins_sum: number;
  duplicates_removed_count: number;
  members: EnsembleMemberTrace[];
}

export interface FormulaConsensusItem {
  chain_id: string;
  slot_type: 'builtin_1' | 'discovery_1' | 'discovery_2' | string;
  short_label: string;
  name: string;
  predicted_dir: 'UP' | 'DOWN';
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  max_twin_date?: string | null;
}

export interface ConsensusTierStats {
  k?: number;
  label?: string;
  days: number;
  wins: number;
  losses: number;
  win_rate_pct: number;
  share_pct?: number;
  pending_days?: number;
  pnl_usd: number;
}

export interface ConsensusWindowScorecard {
  window: string;
  window_code: string;
  window_label: string;
  timeframe: TimeframeMode;
  k_active: number;
  strict_walk_forward: boolean;
  start_date: string | null;
  end_date: string | null;
  settled_days: number;
  settled_wins: number;
  settled_losses: number;
  dropped_days: number;
  coverage_pct: number;
  overall_win_rate_pct: number;
  total_pnl_usd: number;
  full_3of3: ConsensusTierStats;
  majority_2of3: ConsensusTierStats;
  unanimous_kofk: ConsensusTierStats;
  split_majority: ConsensusTierStats;
}

export interface ConsensusBreakdownSummary {
  k_active: number;
  use_consensus: boolean;
  is_ensemble?: boolean;
  ensemble_id?: string | null;
  pool_mode?: string | null;
  full_3of3: ConsensusTierStats;
  majority_2of3: ConsensusTierStats;
  unanimous_kofk: ConsensusTierStats;
  split_majority: ConsensusTierStats;
}

export interface FormulaConsensusPayload {
  ok?: boolean;
  profile_id?: string;
  query_ms: number;
  timeframe: TimeframeMode;
  target_date: string;
  strict_walk_forward: boolean;
  consensus_dir: 'UP' | 'DOWN';
  consensus_prob_pct?: number;
  agree_count: number;
  total_evaluated: number;
  up_votes: number;
  down_votes: number;
  is_unanimous: boolean;
  is_full_3of3?: boolean;
  vote_rule?: string;
  has_discovery: boolean;
  badge_text: string;
  formulas: FormulaConsensusItem[];
  window?: string;
  scorecard?: ConsensusWindowScorecard | null;
  windows_scorecards?: Record<string, ConsensusWindowScorecard>;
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
  timeframe?: TimeframeMode;
  query_ms: number;
  target_date: string;
  include_today: boolean;
  min_samples: number;
  max_cap?: number | null;
  order_mode?: string;
  method_badge: string;
  is_ensemble?: boolean;
  ensemble_id?: string | null;
  pool_mode?: 'union' | 'aligned' | string | null;
  ensemble_meta?: EnsembleMetaPayload | null;
  member_trace?: EnsembleMemberTrace[] | null;
  use_consensus?: boolean;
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
  formula_consensus?: FormulaConsensusPayload | null;
}

export interface WeeklyDayItem {
  date: string;
  date_raw: string;
  week_start_date?: string;
  week_end_date?: string;
  trading_days_count?: number;
  days_badge?: string;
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
  consensus_agree_count?: number;
  consensus_total_evaluated?: number;
  consensus_is_unanimous?: boolean;
  consensus_badge?: string;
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
  timeframe?: TimeframeMode;
  chain_name: string;
  query_ms: number;
  window: string;
  order_mode?: string;
  is_ensemble?: boolean;
  ensemble_id?: string | null;
  pool_mode?: 'union' | 'aligned' | string | null;
  use_consensus?: boolean;
  scaling_mode?: KalshiScalingMode;
  min_samples: number;
  coverage_pct: number;
  dropped_days?: number;
  start_date?: string;
  last_settled_date?: string;
  summary: {
    is_ensemble?: boolean;
    ensemble_id?: string | null;
    pool_mode?: 'union' | 'aligned' | string | null;
    use_consensus?: boolean;
    k_active_formulas?: number;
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
    consensus_breakdown?: ConsensusBreakdownSummary;
  };
  monthly_breakdown?: MonthlyBreakdownItem[];
  weeks: WeekBlock[];
}

export interface OptimizedChainCandidate {
  rank: number;
  timeframe?: TimeframeMode;
  steps_count: number;
  lead_col_key?: string;
  lead_col_name?: string;
  lead_excel_letter?: string;
  lead_family_key?: string;
  lead_family_label?: string;
  w1_key?: string;
  w2_key?: string;
  w3_key?: string;
  w4_key?: string;
  w1_label?: string;
  w2_label?: string;
  w3_label?: string;
  w4_label?: string;
  w1_win_rate?: number;
  w1_wins?: number;
  w1_days?: number;
  w1_pnl_usd?: number;
  w2_win_rate?: number;
  w2_wins?: number;
  w2_days?: number;
  w2_pnl_usd?: number;
  w3_win_rate?: number;
  w3_wins?: number;
  w3_days?: number;
  w3_pnl_usd?: number;
  w4_win_rate?: number;
  w4_wins?: number;
  w4_days?: number;
  w4_pnl_usd?: number;
  win_rate_3m_13w?: number;
  wins_3m_13w?: number;
  days_3m_13w?: number;
  win_rate_6m?: number;
  wins_6m?: number;
  days_6m?: number;
  pnl_6m_usd?: number;
  win_rate_1y?: number;
  wins_1y?: number;
  days_1y?: number;
  pnl_1y_usd?: number;
  win_rate_2y?: number | null;
  wins_2y?: number | null;
  days_2y?: number | null;
  pnl_2y_usd?: number | null;
  tp1_hit_pct?: number;
  tp1_hits?: number;
  tp1_hit_pct_6m?: number;
  win_day_tp1_hit_pct?: number;
  avg_confidence_pct?: number;
  avg_confidence_6m_pct?: number;
  short_window_label?: string;
  long_window_label?: string;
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
  timeframe?: TimeframeMode;
  target_window?: string;
  window_keys?: string[];
  window_labels?: string[];
  query_ms: number;
  evaluated_candidates: number;
  min_samples: number;
  max_steps: number;
  require_day_first: boolean;
  short_window_label?: string;
  long_window_label?: string;
  chains: OptimizedChainCandidate[];
}

export interface EnsembleLeaderboardWindowStats {
  slot: string;
  key: string;
  code: string;
  label: string;
  wins: number;
  losses: number;
  days: number;
  dropped: number;
  coverage_pct: number;
  win_rate_pct: number;
  pnl_usd: number;
  tp1_hits: number;
  tp1_hit_pct: number;
  tp2_hits: number;
  tp2_hit_pct: number;
  avg_confidence_pct: number;
  avg_unique_twins: number;
  unanimous_days: number;
  unanimous_wins: number;
  unanimous_win_rate_pct: number;
}

export interface EnsembleTargetPreview {
  target_date: string;
  include_self: boolean;
  predicted_dir: 'UP' | 'DOWN';
  up_votes: number;
  down_votes: number;
  agree_count: number;
  total_members: number;
  is_unanimous: boolean;
  badge_text: string;
  pool_mode: 'union' | 'aligned' | string;
  unique_twins: number;
  up_twins: number;
  down_twins: number;
  win_rate_pct: number;
  raw_member_twins_sum: number;
  duplicates_removed: number;
  base_price: number;
  tp1_price: number | null;
  tp2_price: number | null;
  tp3_price: number | null;
  adverse_price: number | null;
}

export interface EnsembleLeaderboardItem {
  rank: number;
  id: string;
  ensemble_id: string;
  name: string;
  method_badge: string;
  timeframe: TimeframeMode;
  locked_builtin: boolean;
  is_ensemble: boolean;
  is_active: boolean;
  ensemble_group: 'base3' | 'ref3' | 'base5' | string;
  pool_mode: 'union' | 'aligned' | string;
  member_count: number;
  members: Array<{
    member_index: number;
    chain_id: string;
    slot_id: string;
    short_label: string;
    method_badge: string;
    is_fallback_for_empty_slot: boolean;
  }>;
  dropped: number;
  dropped_days: number;
  coverage_pct: number;
  composite_score: number;
  tp1_hit_pct: number;
  tp2_hit_pct: number;
  avg_confidence_pct: number;
  avg_unique_twins: number;
  pnl_1y_usd: number;
  w1_key: string;
  w2_key: string;
  w3_key: string;
  w4_key: string;
  w1_code: string;
  w2_code: string;
  w3_code: string;
  w4_code: string;
  w1_label: string;
  w2_label: string;
  w3_label: string;
  w4_label: string;
  w1_win_rate: number;
  w1_wins: number;
  w1_days: number;
  w1_dropped: number;
  w1_pnl_usd: number;
  w2_win_rate: number;
  w2_wins: number;
  w2_days: number;
  w2_dropped: number;
  w2_pnl_usd: number;
  w3_win_rate: number;
  w3_wins: number;
  w3_days: number;
  w3_dropped: number;
  w3_pnl_usd: number;
  w4_win_rate: number;
  w4_wins: number;
  w4_days: number;
  w4_dropped: number;
  w4_pnl_usd: number;
  windows: Record<string, EnsembleLeaderboardWindowStats>;
  target_preview: EnsembleTargetPreview;
}

export interface EnsembleLeaderboardResponse {
  ok: boolean;
  profile_id: string;
  query_ms: number;
  timeframe: TimeframeMode;
  target_date: string;
  include_self: boolean;
  strict_walk_forward: boolean;
  active_chain_id?: string | null;
  cached_members_count: number;
  window_keys: string[];
  window_codes: string[];
  window_labels: string[];
  ensembles: EnsembleLeaderboardItem[];
}

// ---- Level 2: Official Kalshi Trade API v2 Live Board, Account, Portfolio & Execution Types ----
export type KalshiExecutionMode = 'dry_run' | 'live';
export type KalshiBoardTab = 'live_board' | 'simulator';

export interface KalshiStatusResponse {
  ok?: boolean;
  connected: boolean;
  public_board_enabled: boolean;
  env: 'prod' | 'demo';
  base_url: string;
  fallback_base_url: string | null;
  key_type: 'Ed25519' | 'RSA-PSS' | 'none' | 'invalid' | string;
  masked_key_id: string | null;
  credential_source: 'volume_file' | 'env' | 'none' | string;
  key_error: string | null;
  dry_run: boolean;
  paper_bankroll_usd: number;
  paper_available_usd: number;
  max_order_usd: number;
  max_daily_exposure_usd: number;
}

export interface KalshiBalanceSummary {
  balance_dollars: number;
  portfolio_value_dollars: number;
  total_equity_dollars: number;
  updated_ts?: number | string | null;
}

export interface KalshiConfigSaveResponse {
  ok: boolean;
  status: KalshiStatusResponse;
  connection_verified: boolean;
  balance: KalshiBalanceSummary | null;
  message: string;
}

export interface KalshiLivePosition {
  ticker: string;
  side: 'YES' | 'NO';
  contracts: number;
  position_fp: number;
  market_exposure_dollars: number;
  realized_pnl_dollars: number;
  fees_paid_dollars: number;
  is_gold: boolean;
  last_updated_ts?: string | null;
}

export interface KalshiRestingOrder {
  order_id: string;
  client_order_id: string;
  ticker: string;
  side: 'YES' | 'NO' | string;
  action: 'buy' | 'sell' | string;
  book_side: string;
  price_cents: number | null;
  yes_price_cents: number | null;
  no_price_cents: number | null;
  remaining_count: number;
  fill_count: number;
  initial_count: number;
  status: string;
  created_time?: string | null;
}

export interface KalshiPaperSummary {
  starting_bankroll_usd: number;
  available_cash_usd: number;
  open_exposure_usd: number;
  realized_pnl_usd: number;
  total_equity_usd: number;
  open_trades_count: number;
  settled_trades_count: number;
}

export interface KalshiPaperTrade {
  order_id: string;
  client_order_id: string;
  mode: 'dry_run';
  ticker: string;
  event_ticker?: string;
  side: 'YES' | 'NO';
  action: 'buy' | 'sell';
  count: number;
  requested_price_cents: number;
  price_cents: number;
  fee_dollars: number;
  total_cost_usd: number;
  max_payout_usd: number;
  auto_tp_cents: number | null;
  hold_to_settlement?: boolean;
  time_in_force: string;
  status: 'open' | 'resting' | 'settled' | 'canceled' | string;
  outcome: 'WIN' | 'LOSS' | 'PENDING' | string;
  payout_usd: number | null;
  pnl_usd: number | null;
  settled_source?: string | null;
  target_date?: string | null;
  predicted_dir?: string | null;
  strike_type?: string | null;
  floor_strike?: number | null;
  cap_strike?: number | null;
  fair_cents?: number | null;
  net_edge_cents?: number | null;
  total_twins?: number | null;
  win_twins?: number | null;
  barbell_leg?: string | null;
  created_at: string;
}

export interface KalshiPortfolioResponse {
  ok: boolean;
  connected: boolean;
  env: 'prod' | 'demo';
  live_error: string | null;
  balance: KalshiBalanceSummary | null;
  positions: KalshiLivePosition[];
  gold_positions_count: number;
  resting_orders: KalshiRestingOrder[];
  paper_summary: KalshiPaperSummary;
  paper_trades: KalshiPaperTrade[];
}

export interface KalshiFeeEdgeMetrics {
  valid_price: boolean;
  price_cents: number | null;
  price_dollars: number | null;
  fee_dollars: number;
  maker_fee_dollars: number;
  active_fee_dollars?: number;
  fee_per_contract_cents: number;
  effective_cost: number | null;
  gross_edge_cents: number | null;
  net_edge_cents: number | null;
  full_kelly: number;
  quarter_kelly: number;
  quarter_kelly_pct: number;
  raw_quarter_kelly?: number;
  raw_quarter_kelly_pct?: number;
  adjusted_quarter_kelly?: number;
  adjusted_quarter_kelly_pct?: number;
  is_positive_net_edge: boolean;
  raw_recommended_contracts?: number;
  raw_recommended_cost_usd?: number;
  recommended_contracts: number;
  recommended_cost_usd: number;
  consensus_multiplier?: number;
  effective_max_order_usd?: number;
  unit_fee_dollars?: number;
  unit_net_edge_cents?: number | null;
}

export interface KalshiLiveMarketRow {
  ticker: string;
  event_ticker: string;
  series_ticker: string;
  title: string;
  subtitle: string;
  yes_sub_title: string;
  no_sub_title: string;
  status: string;
  is_tradable: boolean;
  result: string;
  expiration_value: string;
  strike_type: string;
  floor_strike: number | null;
  cap_strike: number | null;
  sort_strike: number;
  nominal_strike?: number;
  strike_display: string;
  settlement_date: string | null;
  settlement_time_et: string | null;
  close_time: string | null;
  yes_bid_cents: number | null;
  yes_ask_cents: number | null;
  yes_mid_cents: number | null;
  no_bid_cents: number | null;
  no_ask_cents: number | null;
  last_price_cents: number | null;
  volume: number;
  volume_24h: number;
  open_interest: number;
  kalshi_url: string;
  total_twins: number;
  yes_win_count: number;
  no_win_count: number;
  fair_yes_prob: number;
  fair_no_prob: number;
  fair_yes_cents: number;
  fair_no_cents: number;
  fair_value_cents?: number;
  net_edge_cents?: number | null;
  raw_quarter_kelly_pct?: number;
  adjusted_quarter_kelly_pct?: number;
  raw_recommended_contracts?: number;
  recommended_contracts?: number;
  yes_metrics: KalshiFeeEdgeMetrics;
  no_metrics: KalshiFeeEdgeMetrics;
  signal_side: 'YES' | 'NO';
  signal_metrics: KalshiFeeEdgeMetrics;
  is_directional_t_strike?: boolean;
  yes_ev_per_dollar?: number | null;
  no_ev_per_dollar?: number | null;
  signal_ev_per_dollar?: number | null;
  signal_spread_cents?: number | null;
  tags: string[];
}

export interface KalshiEventSummary {
  event_ticker: string;
  series_ticker: string;
  title: string;
  sub_title?: string;
  settlement_date: string | null;
  settlement_time_et: string | null;
  is_open?: boolean;
  status?: string;
  matched_target_date?: boolean;
  markets_count?: number;
  kalshi_url?: string;
  requires_weekly_mode?: boolean;
  hours_to_settlement?: number | null;
}

export interface KalshiDuplicateEventItem {
  source: string;
  order_id: string;
  ticker: string;
  event_ticker: string;
  side: 'YES' | 'NO' | string;
  count: number;
  price_cents?: number | null;
  status: string;
}

export interface KalshiDuplicateEventGuard {
  has_existing_position: boolean;
  event_ticker: string;
  mode: KalshiExecutionMode;
  existing_count: number;
  existing_items: KalshiDuplicateEventItem[];
  warning_message: string | null;
}

export interface KalshiAtmRecommendation {
  available: boolean;
  strategy: string;
  strategy_label: string;
  reason: string | null;
  side: 'YES' | 'NO';
  predicted_dir: 'UP' | 'DOWN';
  base_price: number;
  max_buy_price_cents: number;
  ticker?: string;
  event_ticker?: string;
  strike_type?: string;
  strike_display?: string;
  floor_strike?: number | null;
  cap_strike?: number | null;
  nominal_strike?: number;
  distance_from_p0?: number;
  offset_from_p0?: number;
  price_cents?: number;
  fair_cents?: number;
  fair_prob?: number;
  gross_edge_cents?: number;
  net_edge_cents?: number;
  quarter_kelly_pct?: number;
  spread_cents?: number;
  auto_tp_cents: number | null;
  auto_tp_enabled: boolean;
  hold_to_settlement: boolean;
  sizing_tier: 'full_100pct' | 'majority_50pct' | string;
  sizing_tier_label: string;
  budget_multiplier: number;
  tier_budget_usd: number;
  contracts?: number;
  fee_dollars?: number;
  total_cost_usd?: number;
  max_payout_usd?: number;
  max_profit_usd?: number;
  contracts_100pct?: number;
  cost_100pct_usd?: number;
  fee_100pct_usd?: number;
  contracts_50pct?: number;
  cost_50pct_usd?: number;
  fee_50pct_usd?: number;
  win_twins?: number;
  total_twins?: number;
  source_mode: string;
  consensus_agree_count: number;
  consensus_total_evaluated: number;
  is_unanimous: boolean;
  is_full_3of3: boolean;
  lock_3of3_default: boolean;
  locked_by_3of3: boolean;
  lock_3of3_reason: string | null;
  duplicate_event_guard?: KalshiDuplicateEventGuard | null;
}

export interface KalshiBarbellLeg {
  role: 'safe_anchor' | 'sniper' | string;
  role_label: string;
  weight_pct: number;
  ticker: string;
  event_ticker: string;
  strike_type?: string;
  strike_display: string;
  floor_strike: number | null;
  cap_strike: number | null;
  side: 'YES' | 'NO';
  price_cents: number;
  fair_cents: number;
  auto_tp_cents: number | null;
  suggested_auto_tp_cents?: number | null;
  auto_tp_enabled?: boolean;
  contracts: number;
  raw_contracts?: number;
  fee_dollars: number;
  total_cost_usd: number;
  max_payout_usd: number;
  max_profit_usd: number;
  net_edge_cents: number | null;
  quarter_kelly_pct: number;
  raw_quarter_kelly_pct?: number;
  adjusted_quarter_kelly_pct?: number;
  win_twins: number;
  total_twins: number;
}

export interface KalshiBarbellRecommendation {
  available: boolean;
  side: 'YES' | 'NO';
  reason: string | null;
  consensus_sizing_enabled?: boolean;
  consensus_tier?: KalshiConsensusSizingTier | string;
  consensus_multiplier?: number;
  effective_multiplier?: number;
  consensus_badge_text?: string;
  vote_ratio?: string;
  anchor_weight_pct?: number;
  sniper_weight_pct?: number;
  raw_anchor_weight_pct?: number;
  raw_sniper_weight_pct?: number;
  split_label?: string;
  effective_max_budget_usd?: number;
  safe_anchor: KalshiBarbellLeg | null;
  sniper_leg: KalshiBarbellLeg | null;
  anchor_contracts?: number;
  sniper_contracts?: number;
  total_budget_usd?: number;
  total_cost_usd: number;
  total_fee_usd: number;
  total_max_payout_usd: number;
  total_max_profit_usd?: number;
}

export interface KalshiStrategy4Leg {
  bucket_index: number;
  role: 'anchor_atm' | 'accelerator' | 'convex_runner' | string;
  role_label: string;
  bucket_range_cents: [number, number];
  base_weight_pct: number;
  weight_pct: number;
  ticker: string;
  event_ticker: string;
  strike_type: string;
  strike_display: string;
  floor_strike: number | null;
  cap_strike: number | null;
  side: 'YES' | 'NO';
  price_cents: number;
  entry_price_cents: number;
  bid_cents: number;
  spread_cents: number;
  fair_cents: number;
  fair_prob: number;
  contracts: number;
  filled_contracts: number;
  raw_contracts: number;
  fee_dollars: number;
  total_cost_usd: number;
  max_payout_usd: number;
  max_profit_usd: number;
  net_edge_cents: number;
  ev_per_dollar: number;
  ev_per_dollar_pct: number;
  raw_quarter_kelly_pct: number;
  adjusted_quarter_kelly_pct: number;
  quarter_kelly_pct: number;
  win_twins: number;
  total_twins: number;
  exit_strategy: string;
  suggested_auto_tp_cents: number;
  auto_tp_cents: number | null;
  auto_tp_enabled: boolean;
  auto_tp_contracts: number;
  freeroll_contracts: number;
  planned_freeroll_contracts?: number;
  runner_contracts: number;
  planned_runner_contracts?: number;
  net_proceeds_per_contract?: number;
}

export interface KalshiStrategy4Recommendation {
  available: boolean;
  status_code?: string;
  strategy: string;
  strategy_label: string;
  layout_mode: 'STRONG_3LEG_50_30_20' | 'CAUTIOUS_2LEG_75_25' | string;
  layout_label_fa: string;
  template_split_label: string;
  active_split_label: string;
  waterfall_reallocated: boolean;
  empty_buckets: string[];
  predicted_dir: 'UP' | 'DOWN';
  side: 'YES' | 'NO';
  consensus_tier: string;
  vote_ratio?: string;
  consensus_badge_text?: string;
  smart_sizing_enabled: boolean;
  consensus_multiplier: number;
  effective_multiplier: number;
  ask_clamp_range_cents: [number, number];
  max_spread_cents: number;
  min_net_edge_cents: number;
  min_ev_per_dollar: number;
  effective_budget_usd: number;
  max_order_usd: number;
  filter_diagnostics?: {
    rejected_bracket_count: number;
    rejected_ask_clamp_count: number;
    rejected_spread_count: number;
    rejected_ev_or_edge_count: number;
    in_clamp_tight_spread_count: number;
  };
  legs: KalshiStrategy4Leg[];
  safe_anchor: KalshiStrategy4Leg | null;
  sniper_leg: KalshiStrategy4Leg | null;
  runner_leg: KalshiStrategy4Leg | null;
  total_contracts: number;
  total_cost_usd: number;
  total_fee_usd: number;
  total_max_payout_usd: number;
  total_max_profit_usd: number;
  reason: string | null;
}

export interface KalshiDualPullbackLeg {
  bucket_index: number;
  role: 'atm_50' | 'pullback_limit' | string;
  role_label: string;
  order_execution_type: 'IMMEDIATE_MAKER_FIRST' | 'RESTING_MAKER_LIMIT' | string;
  weight_pct: number;
  weight_fraction: number;
  ticker: string;
  event_ticker: string;
  strike_type: string;
  strike_display: string;
  nominal_strike: number;
  floor_strike: number | null;
  cap_strike: number | null;
  side: 'YES' | 'NO';
  price_cents: number;
  entry_price_cents: number;
  limit_price_cents?: number;
  target_limit_cents?: number;
  current_ask_cents: number;
  bid_cents: number;
  spread_cents: number;
  fair_cents: number;
  fair_prob: number;
  contracts: number;
  requested_contracts: number;
  filled_contracts: number;
  remaining_contracts: number;
  raw_contracts: number;
  fee_dollars: number;
  planned_maker_fee_usd?: number;
  total_cost_usd: number;
  reserved_limit_cost_usd: number;
  committed_cost_usd: number;
  max_payout_usd: number;
  max_profit_usd: number;
  net_edge_cents: number;
  ev_per_dollar: number;
  raw_quarter_kelly_pct: number;
  adjusted_quarter_kelly_pct: number;
  win_twins: number;
  total_twins: number;
  auto_tp_cents: null;
  auto_tp_enabled: boolean;
  auto_tp_contracts: number;
  freeroll_contracts: number;
  runner_contracts: number;
  hold_to_settlement: boolean;
  exit_strategy: string;
  order_status: 'FILLED' | 'RESTING' | 'EXPIRED_CANCELED_1130' | 'CANCELED' | string;
  cancel_after_et: string | null;
}

export interface KalshiDualPullbackRecommendation {
  available: boolean;
  status_code?: string;
  strategy: string;
  strategy_label: string;
  predicted_dir: 'UP' | 'DOWN';
  side: 'YES' | 'NO';
  consensus_tier: string;
  is_cautious_2of3?: boolean;
  vote_ratio?: string;
  consensus_badge_text?: string;
  smart_sizing_enabled: boolean;
  consensus_multiplier: number;
  effective_multiplier: number;
  signal_win_prob_q: number;
  max_spread_cents: number;
  atm_primary_range_cents: [number, number];
  atm_fallback_range_cents: [number, number];
  pullback_ideal_range_cents: [number, number];
  cancel_after_et: string;
  hold_to_settlement: boolean;
  auto_tp_enabled: boolean;
  b_eff_usd: number;
  effective_budget_usd: number;
  max_order_usd: number;
  regime?: string;
  regime_label_fa?: string;
  sizing_regime_label_fa?: string;
  w1?: number;
  w2?: number;
  c2_unit_cost?: number | null;
  n1?: number;
  n2?: number;
  fee_1_usd?: number;
  cost_1_usd?: number;
  b_rem_usd?: number;
  fee_2_maker_usd?: number;
  committed_cost_2_usd?: number;
  leg1_band?: string | null;
  leg2_band?: string | null;
  active_split_label: string;
  legs: KalshiDualPullbackLeg[];
  legs_count: number;
  atm_leg: KalshiDualPullbackLeg | null;
  pullback_leg: KalshiDualPullbackLeg | null;
  strike_1_val?: number | null;
  strike_2_val?: number | null;
  target_limit_2_cents?: number | null;
  limit_2_cents?: number | null;
  total_contracts: number;
  filled_contracts: number;
  reserved_limit_contracts: number;
  filled_cost_usd: number;
  reserved_limit_cost_usd: number;
  committed_total_cost_usd: number;
  total_cost_usd: number;
  total_fee_usd: number;
  planned_maker_fee_2_usd?: number;
  total_max_payout_usd: number;
  total_max_profit_usd: number;
  filter_diagnostics?: {
    rejected_bracket_count: number;
    rejected_quote_or_spread_count: number;
    rejected_lottery_under_38_count: number;
    rejected_expensive_over_64_count: number;
    valid_t_strikes_count: number;
  };
  reason: string | null;
}

export interface KalshiLiveMarketsResponse {
  ok: boolean;
  profile_id: string;
  timeframe?: TimeframeMode;
  source_mode?: string;
  target_date: string;
  daily_series: string;
  weekly_series: string;
  settlement_hour_filter?: string;
  filtered_intraday_events_count?: number;
  weekly_anchor_note?: string | null;
  market_board_status:
    | 'open_matched'
    | 'open_selected'
    | 'settled_matched'
    | 'settled_selected'
    | 'unlisted_pending'
    | 'horizon_mismatch_use_weekly'
    | 'intraday_hourly_filtered'
    | 'offline'
    | string;
  market_board_message: string;
  suggest_switch_timeframe?: TimeframeMode | null;
  blocked_weekly_event?: KalshiEventSummary | null;
  board_error: string | null;
  active_event: KalshiEventSummary | null;
  open_events: KalshiEventSummary[];
  implied_spot_price: number | null;
  implied_spot_event: string | null;
  reanchored_to_implied_spot?: boolean;
  predicted_dir: 'UP' | 'DOWN';
  recommended_side: 'YES' | 'NO';
  scaling_mode: KalshiScalingMode;
  base_price: number;
  base_price_source?: KalshiBasePriceSource;
  signal_win_prob_q?: number;
  consensus_meta?: KalshiConsensusMeta | null;
  consensus_sizing_enabled?: boolean;
  consensus_sizing?: KalshiConsensusSizing | null;
  duplicate_event_guard?: KalshiDuplicateEventGuard | null;
  updated_kalshi_targets?: KalshiTargetsPayload | null;
  total_twins: number;
  up_twins: number;
  down_twins: number;
  sizing_context: {
    mode: KalshiExecutionMode;
    bankroll_usd: number;
    max_order_usd: number;
    effective_max_order_usd?: number;
    consensus_sizing_enabled?: boolean;
    consensus_multiplier?: number;
    max_daily_exposure_usd: number;
    today_exposure_usd: number;
    remaining_daily_exposure_usd: number;
  };
  markets: KalshiLiveMarketRow[];
  atm_recommendation?: KalshiAtmRecommendation | null;
  barbell_recommendation: KalshiBarbellRecommendation;
  strategy4_recommendation?: KalshiStrategy4Recommendation | null;
  dual_pullback_recommendation?: KalshiDualPullbackRecommendation | null;
  fetched_at: string;
}

export interface KalshiOrderbookLevel {
  price_cents: number;
  count: number;
}

export interface KalshiOrderbookResponse {
  ok: boolean;
  ticker: string;
  best_yes_bid_cents: number | null;
  best_yes_ask_cents: number | null;
  best_no_bid_cents: number | null;
  best_no_ask_cents: number | null;
  yes_bids: KalshiOrderbookLevel[];
  yes_asks: KalshiOrderbookLevel[];
  no_bids: KalshiOrderbookLevel[];
  no_asks: KalshiOrderbookLevel[];
  total_yes_bid_depth: number;
  total_no_bid_depth: number;
}

// ---- Autonomous 24/7 Bitcoin AutoPilot & Tab 5 Daily Position Reports Types ----
export type AutoPilotExecutionMode = 'DRY_RUN' | 'LIVE';
export type AutoPilotMinConsensus = 'ANY' | 'CAUTIOUS' | 'STRONG' | 'FULL';

export interface AutoPilotConfig {
  enabled: boolean;
  execution_mode: AutoPilotExecutionMode;
  strategy_mode?: 'DUAL_ATM_PULLBACK_V1' | 'LEGACY_STRATEGY4_2TRANCHE' | string;
  dual_pullback_v1_migrated?: boolean;
  btc_weekly_100_live_v1_migrated?: boolean;
  daily_enabled: boolean;
  weekly_enabled: boolean;
  daily_chain_id: string;
  weekly_chain_id: string;
  entry_window_start_et: string;
  entry_window_cutoff_et: string;
  poll_interval_sec: number;
  min_consensus_level: AutoPilotMinConsensus;
  min_net_edge_cents: number;
  min_ev_per_dollar?: number;
  max_budget_usd: number;
  daily_max_budget_usd?: number;
  weekly_max_budget_usd?: number;
  consensus_sizing_enabled: boolean;
  smart_sizing_enabled?: boolean;
  anchor_two_tranche_enabled?: boolean;
  tranche1_weight?: number;
  anti_chase_max_atr?: number;
  gift_boost_atr?: number;
  auto_tp_enabled: boolean;
  maker_first_enabled?: boolean;
  maker_wait_sec?: number;
  auto_sync_sheets: boolean;
}

export interface PriceSyncStatus {
  auto_daily_sync_enabled: boolean;
  calendar_mode: string;
  session_close_et: string;
  schedule_et: string[];
  active_profile_id: string;
  latest_closed_1700_et_date: string;
  last_settled_date: string | null;
  first_pending_date: string | null;
  settled_daily_rows: number;
  pending_daily_rows: number;
  weekly_last_settled_date: string | null;
  weekly_first_pending_date: string | null;
  settled_weekly_rows: number;
  pending_weekly_rows: number;
  is_up_to_date: boolean;
  now_utc: string;
  now_et: string;
  last_synced_at_utc: string | null;
  last_synced_at_et: string | null;
  last_trigger_source: string | null;
  last_feed_source: string | null;
  last_settled_Through_date?: string | null;
  last_daily_settled_count: number;
  last_weekly_settled_count: number;
  last_error: string | null;
}

export interface PriceSyncResponse {
  ok: boolean;
  synced: boolean;
  up_to_date?: boolean;
  active_profile_id?: string;
  feed_source?: string | null;
  target_closed_date?: string;
  daily_settled_count: number;
  daily_settled_dates?: string[];
  weekly_settled_count: number;
  weekly_settled_dates?: string[];
  last_settled_date: string | null;
  first_pending_date: string | null;
  weekly_last_settled_date: string | null;
  weekly_first_pending_date: string | null;
  settled_daily_rows?: number;
  pending_daily_rows?: number;
  settled_weekly_rows?: number;
  pending_weekly_rows?: number;
  error?: string | null;
  price_sync?: PriceSyncStatus;
  dataset?: DatasetAudit | null;
}

export interface AutoPilotAnchorTelemetry {
  enabled: boolean;
  strategy_mode?: string;
  strategy_badge_fa?: string;
  target_date: string | null;
  event_ticker: string | null;
  predicted_dir: 'UP' | 'DOWN' | string | null;
  anchor_price_p0: number | null;
  anchor_source: string | null;
  anchor_ticker?: string | null;
  anchor_strike_val?: number | null;
  anchor_initial_ask_cents?: number | null;
  anchor_current_ask_cents?: number | null;
  spot_now: number | null;
  p0_implied_cents?: number | null;
  live_implied_move_usd?: number | null;
  volatility_source?: 'KALSHI_LIVE_LADDER' | 'PARQUET_ATR_FALLBACK' | string | null;
  liquid_strikes_count?: number;
  effective_move_ratio?: number | null;
  atr_14d: number;
  atr_samples: number;
  favorable_move_atr: number | null;
  anti_chase_lock_cents?: number;
  anti_chase_unlock_cents?: number;
  gift_boost_min_cents?: number;
  gift_boost_max_cents?: number;
  anti_chase_max_atr: number;
  anti_chase_recovery_atr: number;
  gift_boost_atr: number;
  anti_chase_active: boolean;
  gift_boost_active: boolean;
  shock_guard_active?: boolean;
  tranche1_weight_pct: number;
  tranche2_weight_pct: number;
  cycle_stage: string;
  cycle_stage_label_fa: string;
  tranche1_status: string;
  tranche1_label_fa: string;
  tranche1_report_id: string | null;
  tranche1_cost_usd: number | null;
  tranche2_status: string;
  tranche2_label_fa: string;
  tranche2_report_id: string | null;
  tranche2_cost_usd: number | null;
}

export interface AutoPilotEventLogItem {
  timestamp_utc: string;
  timestamp_et: string;
  level: 'INFO' | 'WARN' | 'ERROR' | 'SUCCESS' | string;
  timeframe?: string | null;
  target_date?: string | null;
  event_ticker?: string | null;
  message: string;
}

export interface AutoPilotStatusResponse {
  ok: boolean;
  config: AutoPilotConfig;
  strategy_mode?: string;
  strategy_badge_fa?: string;
  scheduler_running: boolean;
  kalshi_connected: boolean;
  kalshi_env?: string;
  kalshi_risk_caps?: {
    max_order_usd: number;
    max_daily_exposure_usd: number;
  };
  price_sync?: PriceSyncStatus | null;
  now_utc: string;
  now_et: string;
  now_et_hm: string;
  today_et_date: string;
  in_entry_window: boolean;
  last_check_utc: string | null;
  last_check_et: string | null;
  today_cycle_code: string;
  today_cycle_label_fa: string;
  open_positions_count: number;
  total_reports_count: number;
  anchor_telemetry?: AutoPilotAnchorTelemetry | null;
  last_cycle_summary?: Record<string, unknown> | null;
  recent_events: AutoPilotEventLogItem[];
}

export interface DailyReportCompactLevel {
  price: number;
  delta: number;
  pct: number;
  ref_date?: string | null;
  adverse_count?: number;
  is_pure_fallback?: boolean;
}

export interface DailyReportMemberVote {
  chain_id: string;
  short_label: string;
  name: string;
  predicted_dir: 'UP' | 'DOWN';
  confidence_pct: number;
  up_count: number;
  down_count: number;
  final_count: number;
  is_aligned: boolean;
  pool_status: string;
}

export interface DailyReportPositionLeg {
  bucket_index?: number;
  role: string;
  role_label: string;
  weight_pct: number;
  entry_mode?: string;
  exit_strategy?: string;
  hold_to_settlement?: boolean;
  is_resting_limit_buy?: boolean;
  order_status?: 'FILLED' | 'RESTING' | 'PARTIAL_CANCELED_1130' | 'EXPIRED_CANCELED_1130' | 'CANCELED' | string;
  cancel_after_et?: string | null;
  canceled_at_et?: string | null;
  filled_in_pullback_at_et?: string | null;
  order_id: string;
  auto_tp_order_id?: string | null;
  ticker: string;
  strike_display: string;
  strike_type: string;
  nominal_strike?: number | null;
  floor_strike: number | null;
  cap_strike: number | null;
  side: 'YES' | 'NO';
  raw_contracts: number;
  requested_contracts?: number;
  contracts: number;
  filled_contracts?: number;
  remaining_contracts?: number;
  freeroll_contracts?: number;
  runner_contracts?: number;
  auto_tp_contracts?: number;
  entry_price_cents: number;
  current_ask_cents?: number | null;
  fair_cents: number;
  win_twins: number;
  total_twins: number;
  net_edge_cents: number;
  ev_per_dollar?: number;
  spread_cents?: number | null;
  raw_quarter_kelly_pct: number;
  adjusted_quarter_kelly_pct: number;
  fee_dollars: number;
  planned_maker_fee_usd?: number;
  total_cost_usd: number;
  reserved_limit_cost_usd?: number;
  committed_cost_usd?: number;
  max_payout_usd: number;
  auto_tp_cents: number | null;
  current_bid_cents: number | null;
  exit_price_cents: number | null;
  exit_fee_usd: number;
  payout_usd: number | null;
  freeroll_hit?: boolean;
  freeroll_sold_contracts?: number;
  runner_open_contracts?: number;
  freeroll_payout_usd?: number | null;
  unrealized_pnl_usd: number;
  realized_pnl_usd: number | null;
  leg_status: string;
  settlement_btc_price: number | null;
  exited_at: string | null;
}

export interface DailyPositionReport {
  report_id: string;
  idempotency_key: string;
  cycle_key?: string;
  parent_report_id?: string | null;
  linked_tranche2_report_id?: string | null;
  tranche_number?: number;
  tranche_label?: string;
  tranche_stage?: string;
  tranche_trigger?: string;
  cycle_effective_budget_usd?: number;
  anchor_price_p0?: number | null;
  anchor_source?: string | null;
  anchor_ticker?: string | null;
  anchor_strike_val?: number | null;
  p0_implied_cents?: number | null;
  live_implied_move_usd?: number | null;
  volatility_source?: 'KALSHI_LIVE_LADDER' | 'PARQUET_ATR_FALLBACK' | string | null;
  effective_move_ratio?: number | null;
  atr_14d?: number | null;
  favorable_move_atr?: number | null;
  is_locked_final: boolean;
  created_at_utc: string;
  created_at_et: string;
  updated_at_utc: string;
  updated_at_et: string;
  closed_at_utc: string | null;
  closed_at_et: string | null;
  source: 'AUTOPILOT' | 'MANUAL' | string;
  trigger_source: string;
  execution_mode: AutoPilotExecutionMode;
  profile_id: string;
  timeframe: TimeframeMode;
  target_date: string;
  target_day?: string;
  event_settlement_date?: string;
  window_anchor_date?: string;
  event_ticker: string;
  series_ticker: string;
  configured_chain_id: string;
  auto_top1_meta?: {
    selected_chain_id: string;
    selected_name?: string;
    composite_score?: number;
    w3_win_rate?: number;
    w4_win_rate?: number;
    tp1_hit_pct?: number;
  } | null;
  chain_id: string;
  chain_name: string;
  is_ensemble: boolean;
  predicted_dir: 'UP' | 'DOWN';
  recommended_side: 'YES' | 'NO';
  unique_twins_count: number;
  up_twins: number;
  down_twins: number;
  confidence_pct: number;
  signal_win_prob_q?: number;
  base_price: number;
  base_price_source: string;
  implied_spot_price: number | null;
  tp1: DailyReportCompactLevel | null;
  tp2: DailyReportCompactLevel | null;
  tp3: DailyReportCompactLevel | null;
  adverse_bound: DailyReportCompactLevel | null;
  consensus_sizing?: KalshiConsensusSizing | null;
  strategy_version?: string;
  strategy_layout_mode?: string;
  strategy_split_label?: string;
  waterfall_reallocated?: boolean;
  cancel_after_et?: string | null;
  hold_to_settlement?: boolean;
  member_votes: DailyReportMemberVote[];
  best_candidate_snapshot?: {
    ticker: string;
    strike_display: string;
    side: 'YES' | 'NO';
    ask_cents: number | null;
    fair_cents: number;
    net_edge_cents: number;
    ev_per_dollar?: number;
    win_twins: number;
    total_twins: number;
  } | null;
  legs: DailyReportPositionLeg[];
  total_contracts: number;
  reserved_limit_contracts?: number;
  total_cost_usd: number;
  filled_cost_usd?: number;
  reserved_limit_cost_usd?: number;
  committed_total_cost_usd?: number;
  total_fee_usd: number;
  open_exposure_usd: number;
  unrealized_pnl_usd: number;
  realized_pnl_usd: number | null;
  net_pnl_usd: number;
  roi_pct: number;
  settlement_btc_price: number | null;
  status:
    | 'OPEN'
    | 'TP_HIT'
    | 'SETTLED_WIN'
    | 'SETTLED_LOSS'
    | 'WAITING_FOR_WINDOW'
    | 'WAITING_FOR_EDGE'
    | 'WAITING_PULLBACK_ANTI_CHASE'
    | 'MARKET_DATA_UNAVAILABLE'
    | 'SKIPPED_LOW_CONSENSUS'
    | 'SKIPPED_NO_EDGE'
    | 'SKIPPED_ANTI_CHASE'
    | string;
  status_label_fa: string;
  exit_reason_fa?: string;
  decision_log: string[];
}

export interface DailyReportsKpiSummary {
  total_reports: number;
  executed_positions_count: number;
  open_count: number;
  waiting_count: number;
  tp_hit_count: number;
  settled_count: number;
  settled_win_count: number;
  settled_loss_count: number;
  skipped_count: number;
  closed_count: number;
  win_count: number;
  loss_count: number;
  win_rate_pct: number;
  total_fees_usd: number;
  total_invested_usd: number;
  open_exposure_usd: number;
  reserved_limit_exposure_usd?: number;
  committed_open_exposure_usd?: number;
  unrealized_pnl_usd: number;
  realized_pnl_usd: number;
  net_total_pnl_usd: number;
}

export interface DailyReportsResponse {
  ok: boolean;
  kpi_summary: DailyReportsKpiSummary;
  global_kpi_summary: DailyReportsKpiSummary;
  total_matching: number;
  reports: DailyPositionReport[];
}



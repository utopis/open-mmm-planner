export interface IntegrationStatus {
  id: string;
  name: string;
  category: string;
  configured: boolean;
  status: string;
  detail: string;
  docs_hint: string;
}

export interface HealthResponse {
  status: string;
  mode: 'demo' | 'live';
  is_demo_data: boolean;
  brand_name: string;
  version: string;
  port: number;
  weeks_loaded: number;
  active_run_id: string | null;
  default_contribution_margin: number;
  integrations: IntegrationStatus[];
}

export interface ResponseCurvePoint {
  spend: number;
  revenue: number;
  revenue_low: number;
  revenue_high: number;
  mroi: number;
}

export interface ChannelResult {
  channel: string;
  label: string;
  total_spend: number;
  avg_weekly_spend: number;
  current_weekly_spend: number;
  contribution_revenue: number;
  contribution_pct: number;
  roi_mean: number;
  roi_ci_low: number;
  roi_ci_high: number;
  mroi_current: number;
  mroi_ci_low: number;
  mroi_ci_high: number;
  adstock_decay: number;
  hill_alpha: number;
  hill_gamma: number;
  beta: number;
  saturation_point: number;
  saturation_pct: number;
  response_curve: ResponseCurvePoint[];
  lift_calibrated: boolean;
}

export interface WeeklyDecompRow {
  week_start: string;
  actual: number;
  predicted: number;
  predicted_holdout_model: number;
  residual: number;
  is_holdout: boolean;
  baseline: number;
  seasonality: number;
  promo_holiday: number;
  price_effect: number;
  paid_total: number;
  [key: string]: string | number | boolean;
}

export interface ModelRun {
  id: string;
  created_at: string;
  engine: string;
  status: string;
  target_metric: string;
  weeks_total: number;
  weeks_train: number;
  weeks_holdout: number;
  r2_train: number;
  r2_holdout: number;
  mape: number;
  nrmse: number;
  rssd: number;
  durbin_watson: number;
  baseline_share: number;
  paid_share: number;
  total_revenue: number;
  total_spend: number;
  blended_roas: number;
  incremental_roas: number;
  lift_tests_used: number;
  config: Record<string, unknown>;
  weekly_decomposition: WeeklyDecompRow[];
  channels: ChannelResult[];
  notes: string;
}

export interface ModelRunHistoryItem {
  id: string;
  created_at: string;
  engine: string;
  status: string;
  target_metric: string;
  weeks_total: number;
  r2_train: number;
  r2_holdout: number;
  mape: number;
  nrmse: number;
  rssd: number;
  incremental_roas: number;
  blended_roas: number;
  lift_tests_used: number;
  notes: string;
}

export interface ModelResultsResponse {
  is_demo_data: boolean;
  run: ModelRun;
  history: ModelRunHistoryItem[];
}

export interface CurveChannel {
  channel: string;
  label: string;
  category: string;
  color: string;
  current_weekly_spend: number;
  current_expected_revenue: number;
  roi_mean: number;
  mroi_current: number;
  mroi_ci_low: number;
  mroi_ci_high: number;
  adstock_decay: number;
  hill_alpha: number;
  hill_gamma: number;
  saturation_point: number;
  saturation_pct: number;
  headroom_dollars: number;
  lift_calibrated: boolean;
  points: ResponseCurvePoint[];
}

export interface CurvesResponse {
  run_id: string;
  engine: string;
  curves: CurveChannel[];
}

export interface PlanAllocation {
  channel: string;
  label: string;
  current_spend: number;
  proportional_spend: number;
  recommended_spend: number;
  delta_vs_current: number;
  delta_vs_proportional: number;
  delta_pct: number;
  min_spend: number;
  max_spend: number;
  expected_revenue: number;
  expected_revenue_p10: number;
  expected_revenue_p90: number;
  expected_roi: number;
  expected_mroi: number;
  expected_profit: number;
  saturation_pct: number;
}

export interface BudgetPlan {
  id: string;
  name: string;
  created_at: string;
  run_id: string;
  period_weeks: number;
  total_budget: number;
  allocated_budget?: number;
  unallocated_savings?: number;
  objective: 'revenue' | 'profit';
  contribution_margin: number;
  expected_revenue_p10: number;
  expected_revenue_p50: number;
  expected_revenue_p90: number;
  current_revenue_p50: number;
  baseline_current_spend_revenue?: number;
  expected_lift_revenue: number;
  expected_lift_pct: number;
  expected_profit_p50: number;
  current_profit_p50?: number;
  expected_roas?: number;
  allocations: PlanAllocation[];
  constraints: Record<string, { min: number; max: number }>;
}

export interface LiftTest {
  id: string;
  created_at: string;
  channel: string;
  test_name: string;
  test_type: 'geo_holdout' | 'conversion_lift' | 'switchback';
  start_date: string;
  end_date: string;
  spend_delta: number;
  incremental_revenue: number;
  measured_roi: number;
  roi_std_error: number;
  confidence_level: number;
  active: boolean;
  notes: string;
}

export interface GroundTruthRow {
  channel: string;
  label: string;
  true_roi: number;
  fitted_roi: number;
  roi_ci_low: number;
  roi_ci_high: number;
  roi_error_pct: number;
  true_in_90_ci: boolean;
  true_adstock: number;
  fitted_adstock: number;
  true_mroi: number;
  fitted_mroi: number;
  true_contribution: number;
  fitted_contribution: number;
}

export interface DiagnosticCheck {
  metric: string;
  value: number;
  threshold: string;
  status: 'pass' | 'warn' | 'fail';
  note: string;
}

export interface DiagnosticsResponse {
  is_demo_data: boolean;
  run_id: string;
  engine: string;
  created_at: string;
  weeks_total: number;
  weeks_train: number;
  weeks_holdout: number;
  metrics: {
    r2_train: number;
    r2_holdout: number;
    r2_full: number;
    mape: number;
    holdout_mape: number;
    nrmse: number;
    holdout_nrmse: number;
    rssd: number;
    durbin_watson: number;
    lift_tests_used: number;
  };
  checks: DiagnosticCheck[];
  series: Array<{
    week_start: string;
    actual: number;
    predicted: number;
    predicted_holdout_model: number;
    residual: number;
    is_holdout: boolean;
  }>;
  ground_truth_compare: GroundTruthRow[];
  control_coefs: Record<string, number>;
  history: ModelRunHistoryItem[];
}

export interface WeeklyDataRow {
  week_start: string;
  revenue: number;
  new_customer_revenue: number;
  orders: number;
  spend_meta_prospecting: number;
  spend_meta_retargeting: number;
  spend_tiktok: number;
  spend_google_brand: number;
  spend_google_nonbrand_pmax: number;
  spend_youtube: number;
  spend_email_sms: number;
  email_sms_sends: number;
  promo_flag: number;
  promo_name: string;
  holiday_bfcm: number;
  holiday_valentines: number;
  holiday_mothers_day: number;
  holiday_gifting: number;
  price_index: number;
  is_demo: number;
}

export interface DatasetResponse {
  is_demo_data: boolean;
  weeks_count: number;
  date_range: { start: string | null; end: string | null };
  summary: {
    total_revenue: number;
    avg_weekly_revenue: number;
    annualized_revenue: number;
    total_spend: number;
    blended_roas: number;
  };
  rows: WeeklyDataRow[];
}

export interface SettingItem {
  key: string;
  group: string;
  label: string;
  secret: boolean;
  placeholder: string;
  help: string;
  configured: boolean;
  masked_value: string;
}

export interface SettingsResponse {
  settings: SettingItem[];
  integrations: IntegrationStatus[];
  pipeline_readiness: {
    ready: boolean;
    sources: Record<string, boolean>;
  };
}

export interface EvidenceFile {
  path: string;
  name: string;
  content: string;
}

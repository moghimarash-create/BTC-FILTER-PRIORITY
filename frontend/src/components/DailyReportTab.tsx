import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Download,
  ExternalLink,
  FileSpreadsheet,
  Play,
  RefreshCw,
  Save,
  ShieldAlert,
  ShieldCheck,
  Target,
  TrendingDown,
  TrendingUp,
  Unlock,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import {
  AutoPilotConfig,
  AutoPilotExecutionMode,
  AutoPilotMinConsensus,
  AutoPilotStatusResponse,
  DailyPositionReport,
  DailyReportsKpiSummary,
  DatasetAudit,
  PriceSyncStatus,
  PriorityChain,
  TimeframeMode,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { formatPrice } from './TableBadges';

interface Props {
  dailyChains: PriorityChain[];
  weeklyChains: PriorityChain[];
  onAutoPilotStateChange?: (summary: {
    enabled: boolean;
    executionMode: AutoPilotExecutionMode;
    openPositionsCount: number;
  }) => void;
  onPriceSyncComplete?: (dataset: DatasetAudit | null | undefined, priceSync?: PriceSyncStatus | null) => void;
  onJumpToTargetDate?: (timeframe: TimeframeMode, targetDate: string) => void;
  onNotify?: (msg: string, isError?: boolean) => void;
}

const DEFAULT_KPI: DailyReportsKpiSummary = {
  total_reports: 0,
  executed_positions_count: 0,
  open_count: 0,
  waiting_count: 0,
  tp_hit_count: 0,
  settled_count: 0,
  settled_win_count: 0,
  settled_loss_count: 0,
  skipped_count: 0,
  closed_count: 0,
  win_count: 0,
  loss_count: 0,
  win_rate_pct: 0,
  total_fees_usd: 0,
  total_invested_usd: 0,
  open_exposure_usd: 0,
  reserved_limit_exposure_usd: 0,
  committed_open_exposure_usd: 0,
  unrealized_pnl_usd: 0,
  realized_pnl_usd: 0,
  net_total_pnl_usd: 0,
};

function toPersianDigits(val: string | number): string {
  return String(val).replace(/\d/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

function formatSignedUsd(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  const sign = val > 0 ? '+' : val < 0 ? '-' : '';
  return `${sign}$${Math.abs(val).toFixed(2)}`;
}

function formatSignedPct(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  const sign = val > 0 ? '+' : '';
  return `${sign}${val.toFixed(2)}%`;
}

function formatLiveNyClock(offsetMs: number): string {
  const dt = new Date(Date.now() + offsetMs);
  try {
    const fmt = new Intl.DateTimeFormat('en-CA', {
      timeZone: 'America/New_York',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false,
      timeZoneName: 'short',
    });
    return fmt.format(dt).replace(',', '');
  } catch {
    return dt.toISOString();
  }
}

function statusBadgeStyle(status: string): string {
  switch (status) {
    case 'OPEN':
      return 'bg-sky-100 text-sky-950 border-sky-300';
    case 'TP_HIT':
      return 'bg-emerald-100 text-emerald-950 border-emerald-400';
    case 'SETTLED_WIN':
      return 'bg-emerald-600 text-white border-emerald-700';
    case 'SETTLED_LOSS':
      return 'bg-rose-100 text-rose-900 border-rose-300';
    case 'WAITING_PULLBACK_ANTI_CHASE':
      return 'bg-rose-100 text-rose-950 border-rose-400';
    case 'WAITING_FOR_WINDOW':
    case 'WAITING_FOR_EDGE':
    case 'MARKET_DATA_UNAVAILABLE':
      return 'bg-amber-100 text-amber-950 border-amber-300';
    case 'SKIPPED_LOW_CONSENSUS':
    case 'SKIPPED_NO_EDGE':
    case 'SKIPPED_ANTI_CHASE':
      return 'bg-slate-100 text-slate-700 border-slate-300';
    default:
      return 'bg-slate-100 text-slate-700 border-slate-300';
  }
}

function isDeletableOrUnlockableReport(rep: DailyPositionReport): boolean {
  const st = (rep.status || '').toUpperCase();
  const mode = (rep.execution_mode || '').toUpperCase();
  if (mode === 'DRY_RUN') return true;
  if (
    st.startsWith('SKIPPED_') ||
    st.startsWith('WAITING_') ||
    st === 'MARKET_DATA_UNAVAILABLE'
  ) {
    return true;
  }
  return false;
}

function parseHhmmToMinutes(val: string): number | null {
  const m = /^([01]\d|2[0-3]):([0-5]\d)$/.exec((val || '').trim());
  if (!m) return null;
  return Number(m[1]) * 60 + Number(m[2]);
}

export const DailyReportTab: React.FC<Props> = ({
  dailyChains,
  weeklyChains,
  onAutoPilotStateChange,
  onPriceSyncComplete,
  onJumpToTargetDate,
  onNotify,
}) => {
  const [statusData, setStatusData] = useState<AutoPilotStatusResponse | null>(null);
  const [configDraft, setConfigDraft] = useState<AutoPilotConfig>({
    enabled: false,
    execution_mode: 'DRY_RUN',
    strategy_mode: 'DUAL_ATM_PULLBACK_V1',
    daily_enabled: false,
    weekly_enabled: true,
    daily_chain_id: 'ens_ref3_aligned',
    weekly_chain_id: 'weekly_ens_ref3_aligned',
    entry_window_start_et: '19:30',
    entry_window_cutoff_et: '15:45',
    poll_interval_sec: 60,
    min_consensus_level: 'CAUTIOUS',
    min_net_edge_cents: 2.0,
    min_ev_per_dollar: 0.15,
    max_budget_usd: 100.0,
    daily_max_budget_usd: 50.0,
    weekly_max_budget_usd: 100.0,
    consensus_sizing_enabled: true,
    smart_sizing_enabled: true,
    anchor_two_tranche_enabled: true,
    tranche1_weight: 0.60,
    anti_chase_max_atr: 0.60,
    gift_boost_atr: 0.25,
    auto_tp_enabled: false,
    maker_first_enabled: true,
    maker_wait_sec: 5.0,
    auto_sync_sheets: true,
  });
  const draftLoadedRef = useRef<boolean>(false);

  // Live NY clock offset vs browser clock
  const [serverClockOffsetMs, setServerClockOffsetMs] = useState<number>(0);
  const [liveNyClock, setLiveNyClock] = useState<string>(() => formatLiveNyClock(0));

  // Reports & Filters
  const [filterTimeframe, setFilterTimeframe] = useState<string>('all');
  const [filterMode, setFilterMode] = useState<string>('all');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [filterSource, setFilterSource] = useState<string>('all');

  const [reports, setReports] = useState<DailyPositionReport[]>([]);
  const [kpi, setKpi] = useState<DailyReportsKpiSummary>(DEFAULT_KPI);
  const [expandedReportId, setExpandedReportId] = useState<string | null>(null);
  const [deletingReportId, setDeletingReportId] = useState<string | null>(null);

  const [isSavingConfig, setIsSavingConfig] = useState<boolean>(false);
  const [isRunningNow, setIsRunningNow] = useState<boolean>(false);
  const [isReconciling, setIsReconciling] = useState<boolean>(false);
  const [isSyncingPrices, setIsSyncingPrices] = useState<boolean>(false);
  const [isExporting, setIsExporting] = useState<boolean>(false);
  const [isLoadingReports, setIsLoadingReports] = useState<boolean>(false);

  const notify = useCallback(
    (msg: string, isError = false) => {
      if (onNotify) onNotify(msg, isError);
    },
    [onNotify]
  );

  const syncParentBadge = useCallback(
    (st: AutoPilotStatusResponse) => {
      if (onAutoPilotStateChange) {
        onAutoPilotStateChange({
          enabled: st.config.enabled,
          executionMode: st.config.execution_mode,
          openPositionsCount: st.open_positions_count,
        });
      }
    },
    [onAutoPilotStateChange]
  );

  const fetchStatus = useCallback(
    async (overwriteForm = false) => {
      try {
        const st = await api.getAutoPilotStatus();
        setStatusData(st);
        syncParentBadge(st);
        if (st.now_utc) {
          const srvMs = Date.parse(st.now_utc);
          if (Number.isFinite(srvMs)) {
            setServerClockOffsetMs(srvMs - Date.now());
          }
        }
        if (!draftLoadedRef.current || overwriteForm) {
          setConfigDraft(st.config);
          draftLoadedRef.current = true;
        }
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در دریافت وضعیت اتوپایلوت ۲۴/۷ بیت‌کوین', true);
      }
    },
    [notify, syncParentBadge]
  );

  const fetchReports = useCallback(async () => {
    setIsLoadingReports(true);
    try {
      const res = await api.getDailyReports({
        timeframe: filterTimeframe,
        mode: filterMode,
        status: filterStatus,
        source: filterSource,
        limit: 250,
      });
      setReports(res.reports);
      setKpi(res.kpi_summary);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دریافت لیست گزارش روزانه بیت‌کوین', true);
    } finally {
      setIsLoadingReports(false);
    }
  }, [filterTimeframe, filterMode, filterStatus, filterSource, notify]);

  useEffect(() => {
    fetchStatus(true);
  }, [fetchStatus]);

  useEffect(() => {
    fetchReports();
  }, [fetchReports]);

  // 1-second live NY ET clock + 20-second background status/reports refresh
  useEffect(() => {
    const clockTimer = window.setInterval(() => {
      setLiveNyClock(formatLiveNyClock(serverClockOffsetMs));
    }, 1000);
    const pollTimer = window.setInterval(() => {
      fetchStatus(false);
      fetchReports();
    }, 20000);
    return () => {
      window.clearInterval(clockTimer);
      window.clearInterval(pollTimer);
    };
  }, [serverClockOffsetMs, fetchStatus, fetchReports]);

  const handleSaveConfig = async (overridePatch?: Partial<AutoPilotConfig>) => {
    const nextCfg: AutoPilotConfig = { ...configDraft, ...(overridePatch || {}) };
    setIsSavingConfig(true);
    try {
      const res = await api.saveAutoPilotConfig(nextCfg);
      setConfigDraft(res.config);
      setStatusData(res.status);
      syncParentBadge(res.status);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ذخیره تنظیمات اتوپایلوت', true);
    } finally {
      setIsSavingConfig(false);
    }
  };

  const handleSyncPrices = async () => {
    setIsSyncingPrices(true);
    try {
      const res = await api.syncBitcoinPrices();
      await fetchStatus(false);
      if (onPriceSyncComplete) {
        onPriceSyncComplete(res.dataset, res.price_sync || null);
      }
      if (!res.ok && res.error) {
        notify(`خطا در دریافت کندل ۱۷:۰۰ بیت‌کوین: ${res.error}`, true);
      } else if (res.daily_settled_count > 0 || res.weekly_settled_count > 0) {
        notify(
          `تسویه کندل‌های ۱۷:۰۰ بیت‌کوین انجام شد: ${res.daily_settled_count} روز و ${res.weekly_settled_count} هفته (تا ${res.last_settled_date}).`
        );
      } else {
        notify(
          `دیتاست ۷روزه بیت‌کوین کاملاً به‌روز است (آخرین کندل ۱۷:۰۰ تسویه‌شده: ${res.last_settled_date || '—'}).`
        );
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در همگام‌سازی کندل‌های ۱۷:۰۰ بیت‌کوین', true);
    } finally {
      setIsSyncingPrices(false);
    }
  };

  const handleRunNow = async () => {
    setIsRunningNow(true);
    try {
      const res = await api.runAutoPilotNow({
        ignore_time_window: true,
        reset_day_lock: false,
      });
      setStatusData(res.status);
      syncParentBadge(res.status);
      await fetchReports();

      const tfOutcomes = (res.cycle?.timeframes || {}) as Record<
        string,
        { action?: string; message?: string; report_id?: string }
      >;
      const firstOutcome =
        (configDraft.weekly_enabled && !configDraft.daily_enabled
          ? tfOutcomes.weekly
          : tfOutcomes.daily) ||
        tfOutcomes.weekly ||
        tfOutcomes.daily;
      if (firstOutcome?.report_id) {
        setExpandedReportId(firstOutcome.report_id);
      }
      notify(
        firstOutcome?.message ||
          (res.cycle?.reason as string) ||
          'چرخه بررسی فوری اتوپایلوت ۲۴/۷ بیت‌کوین با موفقیت اجرا شد.'
      );
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای فوری اتوپایلوت', true);
    } finally {
      setIsRunningNow(false);
    }
  };

  const handleReconcile = async () => {
    setIsReconciling(true);
    try {
      const res = await api.reconcileDailyReports();
      await fetchReports();
      await fetchStatus(false);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در همگام‌سازی پوزیشن‌ها', true);
    } finally {
      setIsReconciling(false);
    }
  };

  const handleDeleteReport = async (rep: DailyPositionReport, e?: React.MouseEvent) => {
    if (e) e.stopPropagation();
    setDeletingReportId(rep.report_id);
    try {
      const res = await api.deleteDailyReport(rep.report_id);
      if (expandedReportId === rep.report_id) {
        setExpandedReportId(null);
      }
      await fetchReports();
      await fetchStatus(false);
      notify(res.message);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ریست قفل / حذف گزارش', true);
    } finally {
      setDeletingReportId(null);
    }
  };

  const handleDownloadXlsx = async () => {
    setIsExporting(true);
    try {
      await api.downloadDailyReportsXlsx({
        timeframe: filterTimeframe,
        mode: filterMode,
        status: filterStatus,
        source: filterSource,
      });
      notify('فایل اکسل گزارش روزانه پوزیشن‌های بیت‌کوین دانلود شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دانلود اکسل گزارش روزانه', true);
    } finally {
      setIsExporting(false);
    }
  };

  const renderChainOptions = useCallback((chainsList: PriorityChain[], isWeekly: boolean) => {
    const ensembles = chainsList.filter((c) => c.is_ensemble);
    const nonEnsembles = chainsList.filter((c) => !c.is_ensemble && !c.is_empty);
    return (
      <>
        <option value="auto_top1_ensemble">
          ★ برترین فرمول توافقی {isWeekly ? 'هفته' : 'روز ۷روزه'} از تب ۴ (رتبه #1 خودکار)
        </option>
        {ensembles.length > 0 && (
          <optgroup label="🤝 فرمول‌های توافقی چندپایه قفل‌شده (۶ فرمول)">
            {ensembles.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </optgroup>
        )}
        {nonEnsembles.length > 0 && (
          <optgroup label="📌 فرمول‌های پایه و اسلات‌های کشف">
            {nonEnsembles.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </optgroup>
        )}
      </>
    );
  }, []);

  const botActiveState = useMemo(() => {
    const cfg = statusData?.config || configDraft;
    if (!cfg.enabled) {
      return {
        label: 'خاموش (غیرفعال)',
        cls: 'bg-slate-200 text-slate-800 border-slate-300',
        dotCls: 'bg-slate-500',
      };
    }
    if (cfg.execution_mode === 'LIVE') {
      return {
        label: 'فعال LIVE ۲۴/۷ (ارسال واقعی به کالشی)',
        cls: 'bg-rose-100 text-rose-950 border-rose-400',
        dotCls: 'bg-rose-600 animate-pulse',
      };
    }
    return {
      label: 'فعال DRY-RUN ۲۴/۷ (معامله کاغذی خودکار)',
      cls: 'bg-emerald-100 text-emerald-950 border-emerald-400',
      dotCls: 'bg-emerald-600 animate-pulse',
    };
  }, [statusData?.config, configDraft]);

  const cycleBadgeCls = useMemo(() => {
    const st = statusData?.today_cycle_code || '';
    if (st === 'OPEN' || st === 'POSITION_ENTERED' || st === 'TRANCHE_1_OPEN' || st === 'TP_HIT' || st === 'SETTLED_WIN') {
      return 'bg-emerald-100 text-emerald-950 border-emerald-400';
    }
    if (st === 'WAITING_PULLBACK_ANTI_CHASE') {
      return 'bg-rose-100 text-rose-950 border-rose-400';
    }
    if (
      st === 'WAITING_FOR_EDGE' ||
      st === 'WAITING_FOR_WINDOW' ||
      st === 'MARKET_DATA_UNAVAILABLE' ||
      st === 'SCANNING_WINDOW'
    ) {
      return 'bg-amber-100 text-amber-950 border-amber-400';
    }
    if (st.startsWith('SKIPPED_')) {
      return 'bg-rose-100 text-rose-900 border-rose-300';
    }
    return 'bg-slate-100 text-slate-800 border-slate-300';
  }, [statusData?.today_cycle_code]);

  const anchorTel = statusData?.anchor_telemetry;

  return (
    <div data-testid="daily-report-tab" className="space-y-3.5">
      {/* =====================================================================
          BOX 1: 24/7 BITCOIN AUTOPILOT COMMAND & SCHEDULER CENTER
         ===================================================================== */}
      <CollapsibleBox
        storageKey="btc_autopilot_command"
        testId="autopilot-command-box"
        defaultExpanded={true}
        className="rounded-xl border-2 border-sky-300 bg-white shadow-xs overflow-hidden"
        headerClassName="px-3.5 py-2.5 bg-gradient-to-l from-sky-50/90 via-slate-50 to-emerald-50/50 hover:bg-sky-100/50 transition-colors"
        bodyClassName="p-3.5 border-t border-sky-200 space-y-3.5"
        icon={<Bot className="h-4 w-4 text-sky-700" />}
        title="🤖 مرکز فرماندهی و زمان‌بندی ربات اتوپایلوت ۲۴/۷ بیت‌کوین (بدون کلیک)"
        summaryPills={
          <>
            <span
              data-testid="autopilot-status-pill"
              className={`inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[11px] font-extrabold ${botActiveState.cls}`}
            >
              <span className={`h-2 w-2 rounded-full ${botActiveState.dotCls}`} />
              <span>{botActiveState.label}</span>
            </span>
            <span className="inline-flex items-center gap-1 rounded-md bg-slate-900 text-amber-300 px-2 py-0.5 font-mono text-[11px] font-bold ltr-num">
              <Clock className="h-3 w-3" />
              <span>NY: {statusData?.now_et || liveNyClock}</span>
            </span>
            {statusData?.today_cycle_label_fa && (
              <span
                className={`rounded-md border px-2 py-0.5 text-[10px] font-extrabold ${cycleBadgeCls}`}
              >
                {statusData.today_cycle_label_fa}
              </span>
            )}
          </>
        }
        headerRight={
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={handleRunNow}
              disabled={isRunningNow}
              data-testid="autopilot-run-now-header-btn"
              className="h-7 px-2.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-amber-300 text-[11px] font-extrabold inline-flex items-center gap-1 shadow-2xs disabled:opacity-50"
            >
              <Zap className={`h-3.5 w-3.5 ${isRunningNow ? 'animate-pulse' : ''}`} />
              <span>{isRunningNow ? 'در حال بررسی...' : '⚡ اجرای فوری بررسی الان'}</span>
            </button>
          </div>
        }
      >
        {/* Active Strategy Banner: DUAL_ATM_PULLBACK_V1 + Daily OFF / Weekly $100 Status */}
        <div
          data-testid="autopilot-active-strategy-badge"
          className="rounded-xl border-2 border-emerald-400 bg-gradient-to-l from-emerald-50 via-white to-amber-50/70 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs shadow-2xs"
        >
          <div className="flex flex-wrap items-center gap-2 font-extrabold text-emerald-950">
            <span>
              {statusData?.strategy_badge_fa ||
                anchorTel?.strategy_badge_fa ||
                '🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)'}
            </span>
            <span
              data-testid="autopilot-daily-off-badge"
              className={`rounded px-2 py-0.5 text-[10px] font-extrabold border ${
                configDraft.daily_enabled
                  ? 'bg-sky-100 text-sky-950 border-sky-300'
                  : 'bg-slate-200 text-slate-800 border-slate-400'
              }`}
            >
              {configDraft.daily_enabled
                ? `📅 روزانه روشن ($${(configDraft.daily_max_budget_usd ?? 50).toFixed(0)})`
                : '⏸️ پوزیشن‌گیری روزانه متوقف (پایش پوزیشن‌های باز ادامه دارد)'}
            </span>
            <span
              data-testid="autopilot-weekly-100-badge"
              className={`rounded px-2 py-0.5 text-[10px] font-extrabold border ${
                configDraft.weekly_enabled
                  ? 'bg-indigo-600 text-white border-indigo-700'
                  : 'bg-slate-100 text-slate-600 border-slate-300'
              }`}
            >
              {configDraft.weekly_enabled
                ? `📆 هفتگی فعال: $${(configDraft.weekly_max_budget_usd ?? configDraft.max_budget_usd ?? 100).toFixed(2)} (۳/۳=$${(configDraft.weekly_max_budget_usd ?? configDraft.max_budget_usd ?? 100).toFixed(0)} · ۲/۳=$${((configDraft.weekly_max_budget_usd ?? configDraft.max_budget_usd ?? 100) * 0.5).toFixed(0)} · جمعه ۱۷:۰۰ NY)`
                : '📆 هفتگی غیرفعال'}
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-bold">
            <span className="rounded bg-emerald-800 text-amber-200 px-2 py-0.5 font-mono ltr-num">
              3/3 (1.0x): $100 | 2/3 (0.5x): $50 | bfp-* BTC Isolated
            </span>
            <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5">
              ⏰ لغو خودکار ۱۱:۳۰ ET در صورت عدم پولبک ($0.00)
            </span>
          </div>
        </div>

        {/* 7-Day 17:00 America/New_York Automatic Bitcoin Price Sync & Historical Settlement Bar */}
        <div
          data-testid="price-sync-status-bar"
          className="rounded-xl border border-emerald-300 bg-gradient-to-l from-emerald-50/90 via-white to-sky-50/80 px-3.5 py-2.5 flex flex-wrap items-center justify-between gap-2.5 text-xs shadow-2xs"
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-md bg-emerald-700 text-white px-2 py-0.5 text-[11px] font-extrabold">
              <span>🔄 آپدیت خودکار قیمت بیت‌کوین (۷ روز هفته · ۱۷:۰۰ NY)</span>
            </span>
            <span className="text-[11px] font-extrabold text-slate-900">
              آخرین روز تسویه‌شده:{' '}
              <span
                dir="ltr"
                data-testid="price-sync-last-settled-date"
                className="font-mono text-emerald-900 ltr-num"
              >
                {statusData?.price_sync?.last_settled_date || '—'}
              </span>{' '}
              (هفتگی:{' '}
              <span dir="ltr" className="font-mono text-indigo-900 ltr-num">
                {statusData?.price_sync?.weekly_last_settled_date || '—'}
              </span>
              )
            </span>
            <span
              className={`rounded px-2 py-0.5 text-[10px] font-extrabold border ${
                statusData?.price_sync?.is_up_to_date
                  ? 'bg-emerald-100 text-emerald-950 border-emerald-300'
                  : 'bg-amber-100 text-amber-950 border-amber-300'
              }`}
            >
              {statusData?.price_sync?.is_up_to_date
                ? '✓ کاملاً به‌روز تا آخرین کندل ۱۷:۰۰ NY'
                : `در انتظار تسویه تا ${statusData?.price_sync?.latest_closed_1700_et_date || '۱۷:۰۰ NY'}`}
            </span>
            <span className="text-[10px] font-bold text-slate-600">
              زمان‌بند خودکار:{' '}
              <span dir="ltr" className="font-mono font-extrabold text-slate-800 ltr-num">
                17:05 / 17:20 / 18:00 ET
              </span>
              {statusData?.price_sync?.last_synced_at_et && (
                <>
                  {' '}· آخرین آپدیت:{' '}
                  <span dir="ltr" className="font-mono font-bold text-sky-900 ltr-num">
                    {statusData.price_sync.last_synced_at_et}
                  </span>
                </>
              )}
            </span>
          </div>

          <button
            type="button"
            onClick={handleSyncPrices}
            disabled={isSyncingPrices}
            data-testid="btn-sync-btc-prices"
            className="h-7 px-3 rounded-lg bg-emerald-700 hover:bg-emerald-800 text-white text-[11px] font-extrabold inline-flex items-center gap-1.5 shadow-2xs disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isSyncingPrices ? 'animate-spin' : ''}`} />
            <span>
              {isSyncingPrices ? 'در حال تسویه کندل‌ها...' : 'تسویه فوری کندل‌های ۱۷:۰۰ بیت‌کوین'}
            </span>
          </button>
        </div>

        {/* Top Live Telemetry Strip */}
        <div
          data-testid="autopilot-telemetry-strip"
          className="rounded-xl border border-slate-200 bg-slate-900 text-slate-100 p-3 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5 text-xs"
        >
          <div className="rounded-lg bg-slate-800/90 border border-slate-700 px-3 py-2 flex flex-col gap-1">
            <span className="text-[10px] text-slate-400 font-bold">
              ساعت زنده سرور به وقت نیویورک (ET · ۷ روز هفته)
            </span>
            <div
              dir="ltr"
              data-testid="autopilot-ny-clock"
              className="font-mono text-sm font-extrabold text-amber-300 ltr-num"
            >
              {liveNyClock}
            </div>
          </div>

          <div className="rounded-lg bg-slate-800/90 border border-slate-700 px-3 py-2 flex flex-col gap-1">
            <span className="text-[10px] text-slate-400 font-bold">وضعیت فعلی ربات ۲۴/۷ پس‌زمینه</span>
            <div className="flex items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-extrabold border ${botActiveState.cls}`}
              >
                <span className={`h-2 w-2 rounded-full ${botActiveState.dotCls}`} />
                <span>{botActiveState.label}</span>
              </span>
            </div>
          </div>

          <div className="rounded-lg bg-slate-800/90 border border-slate-700 px-3 py-2 flex flex-col gap-1">
            <span className="text-[10px] text-slate-400 font-bold">زمان آخرین تیک زمان‌بند</span>
            <div dir="ltr" className="font-mono text-xs font-bold text-sky-300 ltr-num">
              {statusData?.last_check_et || 'هنوز تیکی ثبت نشده'}
            </div>
          </div>

          <div className="rounded-lg bg-slate-800/90 border border-slate-700 px-3 py-2 flex flex-col gap-1">
            <span className="text-[10px] text-slate-400 font-bold">وضعیت چرخه روز هدف</span>
            <div className="text-xs font-extrabold text-emerald-300">
              {statusData?.today_cycle_label_fa || 'آماده بررسی'}
            </div>
          </div>
        </div>

        {/* Phase 2.5 Live Anchor P0 + anchor_ticker · P0 Implied ¢ · Live Implied Move $ · Dual-Position & Anti-Chase Telemetry Strip */}
        <div
          data-testid="autopilot-anchor-atr-strip"
          className="rounded-xl border border-indigo-200 bg-gradient-to-l from-indigo-50/80 via-slate-50 to-sky-50/70 p-3 grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-5 gap-2.5 text-xs"
        >
          {/* 1. Daily Anchor P0 + Locked Anchor Ticker */}
          <div
            data-testid="autopilot-anchor-p0-card"
            className="rounded-lg bg-white border border-indigo-200 px-3 py-2 flex flex-col justify-between gap-1"
          >
            <div className="flex items-center justify-between gap-1">
              <span className="text-[10px] font-extrabold text-indigo-950">
                ⚓ لنگر روزانه P₀ ({anchorTel?.target_date || 'چرخه جاری'})
              </span>
              {anchorTel?.anchor_source && (
                <span className="rounded bg-indigo-100 text-indigo-900 px-1.5 py-0.2 font-mono text-[9px] font-bold ltr-num">
                  {anchorTel.anchor_source === 'EVENING_1705_LIVE_ATM'
                    ? '17:05 ATM'
                    : anchorTel.anchor_source === 'CANDLE_1700_T_MINUS_1'
                    ? '17:00 Candle'
                    : 'LIVE ATM'}
                </span>
              )}
            </div>
            <div dir="ltr" className="font-mono text-sm font-extrabold text-slate-950 ltr-num">
              {anchorTel?.anchor_price_p0 ? `$${formatPrice(anchorTel.anchor_price_p0)}` : 'در انتظار تیک ۱۷:۰۵ ET'}
            </div>
            <div className="text-[10px] text-slate-600 font-semibold flex items-center justify-between gap-1">
              <span
                dir="ltr"
                title={anchorTel?.anchor_ticker || anchorTel?.event_ticker || ''}
                className="truncate rounded bg-slate-100 border border-slate-200 px-1.5 py-0.2 font-mono text-[9px] font-bold text-indigo-900 ltr-num max-w-[140px]"
              >
                {anchorTel?.anchor_ticker || anchorTel?.event_ticker || 'بدون تیکر لنگر'}
              </span>
              <span dir="ltr" className="font-mono font-bold text-slate-800 ltr-num shrink-0">
                {anchorTel?.spot_now ? `Spot $${formatPrice(anchorTel.spot_now)}` : 'Spot —'}
              </span>
            </div>
          </div>

          {/* 2. Live Anchor Implied Probability (P0 Implied ¢) */}
          {(() => {
            const p0Cents =
              typeof anchorTel?.p0_implied_cents === 'number' ? anchorTel.p0_implied_cents : null;
            const isGiftBand = p0Cents !== null && p0Cents >= 18.0 && p0Cents <= 38.0;
            const isNormalBand = p0Cents !== null && p0Cents > 38.0 && p0Cents <= 68.0;
            const isChaseBand = p0Cents !== null && p0Cents > 68.0;
            const isShockBand = p0Cents !== null && p0Cents < 18.0;

            const cardCls = isChaseBand
              ? 'bg-amber-50/95 border-amber-400'
              : isGiftBand
              ? 'bg-emerald-50/95 border-emerald-300'
              : isNormalBand
              ? 'bg-sky-50/90 border-sky-300'
              : 'bg-white border-slate-200';

            const valCls = isChaseBand
              ? 'text-amber-900'
              : isGiftBand
              ? 'text-emerald-800'
              : isNormalBand
              ? 'text-sky-900'
              : 'text-slate-900';

            return (
              <div
                data-testid="autopilot-p0-implied-card"
                className={`rounded-lg border px-3 py-2 flex flex-col justify-between gap-1 ${cardCls}`}
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[10px] font-extrabold text-slate-900">
                    🎯 احتمال زنده لنگر (P₀ Implied ¢)
                  </span>
                  {anchorTel?.predicted_dir && (
                    <span
                      className={`rounded px-1.5 py-0.2 font-mono text-[9px] font-extrabold ${
                        anchorTel.predicted_dir === 'UP'
                          ? 'bg-emerald-100 text-emerald-900'
                          : 'bg-rose-100 text-rose-900'
                      }`}
                    >
                      {anchorTel.predicted_dir}
                    </span>
                  )}
                </div>
                <div dir="ltr" className={`font-mono text-sm font-extrabold ltr-num ${valCls}`}>
                  {p0Cents !== null ? `${p0Cents.toFixed(1)}¢` : 'در انتظار تابلوی زنده'}
                </div>
                <div className="text-[10px] font-bold">
                  {isChaseBand ? (
                    <span className="text-amber-900">⚠️ پیش‌خور بالای ۶۸¢ (قفل Anti-Chase)</span>
                  ) : isGiftBand ? (
                    <span className="text-emerald-800">🎁 تخفیف نسبت به لنگر (۱۸..۳۸¢)</span>
                  ) : isShockBand ? (
                    <span className="text-slate-700">🛡️ ناحیه زیر ۱۸¢ لنگر</span>
                  ) : isNormalBand ? (
                    <span className="text-sky-900">✓ ناحیه نرمال ورود (۳۸..۶۸¢)</span>
                  ) : (
                    <span className="text-slate-600">
                      نسبت حرکت:{' '}
                      <span dir="ltr" className="font-mono ltr-num">
                        {typeof anchorTel?.favorable_move_atr === 'number'
                          ? `${anchorTel.favorable_move_atr >= 0 ? '+' : ''}${anchorTel.favorable_move_atr.toFixed(2)}x`
                          : '0.00x'}
                      </span>
                    </span>
                  )}
                </div>
              </div>
            );
          })()}

          {/* 3. Live Ladder Implied Move ($) + Source Badge */}
          {(() => {
            const isKalshiLive = anchorTel?.volatility_source === 'KALSHI_LIVE_LADDER';
            const liveMoveUsd = anchorTel?.live_implied_move_usd ?? anchorTel?.atr_14d ?? 1450;
            const moveRatio = anchorTel?.effective_move_ratio ?? anchorTel?.favorable_move_atr;
            return (
              <div
                data-testid="autopilot-live-move-card"
                className="rounded-lg bg-white border border-sky-200 px-3 py-2 flex flex-col justify-between gap-1"
              >
                <div className="flex items-center justify-between gap-1">
                  <span className="text-[10px] font-extrabold text-sky-950">
                    📏 دامنه نوسان ضمنی تابلو (Implied Move)
                  </span>
                  <span
                    className={`rounded px-1.5 py-0.2 font-mono text-[9px] font-extrabold ltr-num shrink-0 ${
                      isKalshiLive
                        ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                        : 'bg-amber-100 text-amber-900 border border-amber-300'
                    }`}
                  >
                    {isKalshiLive ? 'KALSHI LIVE' : 'ATR Fallback'}
                  </span>
                </div>
                <div dir="ltr" className="font-mono text-sm font-extrabold text-sky-900 ltr-num">
                  ${formatPrice(liveMoveUsd)}
                </div>
                <div className="text-[10px] text-slate-600 font-semibold flex items-center justify-between">
                  <span>
                    ATR 14D:{' '}
                    <span dir="ltr" className="font-mono font-bold ltr-num">
                      ${formatPrice(anchorTel?.atr_14d ?? 1450)}
                    </span>
                  </span>
                  <span dir="ltr" className="font-mono font-bold text-slate-800 ltr-num">
                    {typeof moveRatio === 'number'
                      ? `${moveRatio >= 0 ? '+' : ''}${moveRatio.toFixed(2)} Move`
                      : '0.00 Move'}
                  </span>
                </div>
              </div>
            );
          })()}

          {/* 4. Position 1 (ATM ~50¢) & Position 2 (Resting Pullback Limit 11:30 ET) Live State */}
          <div
            data-testid="autopilot-tranches-state-card"
            className="rounded-lg bg-white border border-amber-300 px-3 py-2 flex flex-col justify-between gap-1"
          >
            <span className="text-[10px] font-extrabold text-amber-950">
              ⚖️ وضعیت پله ۱ ATM ({anchorTel?.tranche1_weight_pct ?? 60}٪) و پله ۲ لیمیت ({anchorTel?.tranche2_weight_pct ?? 40}٪)
            </span>
            <div className="text-[10px] font-extrabold text-slate-900 truncate" title={anchorTel?.tranche1_label_fa}>
              ۱) {anchorTel?.tranche1_label_fa || 'آماده پله ۱ ATM (~50¢ · بدون TP)'}
            </div>
            <div className="text-[10px] font-bold text-indigo-900 truncate" title={anchorTel?.tranche2_label_fa}>
              ۲) {anchorTel?.tranche2_label_fa || 'آماده لیمیت پولبک صرافی (@45¢/43¢ تا 11:30 ET)'}
            </div>
          </div>

          {/* 5. Native P0-Cent Anti-Chase Guard Status */}
          <div
            data-testid="autopilot-antichase-guard-card"
            className={`rounded-lg border px-3 py-2 flex flex-col justify-between gap-1 ${
              anchorTel?.anti_chase_active
                ? 'bg-amber-100/90 border-amber-400 text-amber-950'
                : 'bg-emerald-50/70 border-emerald-300 text-emerald-950'
            }`}
          >
            <span className="text-[10px] font-extrabold">
              🛡️ وضعیت گارد ضدتعقیب (Anti-Chase)
            </span>
            <div className="text-xs font-extrabold">
              {anchorTel?.anti_chase_active
                ? '⚠️ قفل فعال (انتظار پولبک ≤ ۶۳¢)'
                : '✓ باز و ایمن (P₀ ≤ ۶۸¢)'}
            </div>
            <div dir="ltr" className="font-mono text-[10px] font-bold opacity-90 ltr-num">
              Lock &gt; {anchorTel?.anti_chase_lock_cents ?? 68}¢ | Unlock ≤ {anchorTel?.anti_chase_unlock_cents ?? 63}¢
            </div>
          </div>
        </div>

        {/* Settings Form Grid */}
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3 text-xs">
          {/* Col 1: Master Switch + Mode + 7-Day BTC Horizons */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2.5">
            <div className="flex items-center justify-between">
              <span className="font-extrabold text-slate-900">۱. روشن / خاموش و حالت اجرا</span>
              <button
                type="button"
                role="switch"
                aria-checked={configDraft.enabled}
                data-testid="autopilot-enabled-toggle"
                onClick={() =>
                  setConfigDraft((prev) => ({ ...prev, enabled: !prev.enabled }))
                }
                className={`relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors ${
                  configDraft.enabled ? 'bg-emerald-600' : 'bg-slate-300'
                }`}
              >
                <span
                  className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition-transform ${
                    configDraft.enabled ? '-translate-x-5' : '-translate-x-0.5'
                  }`}
                />
              </button>
            </div>

            <div className="grid grid-cols-2 gap-1.5">
              <button
                type="button"
                data-testid="autopilot-mode-dryrun"
                onClick={() =>
                  setConfigDraft((prev) => ({ ...prev, execution_mode: 'DRY_RUN' }))
                }
                className={`px-2 py-1.5 rounded-lg border text-[11px] font-extrabold inline-flex items-center justify-center gap-1 transition ${
                  configDraft.execution_mode === 'DRY_RUN'
                    ? 'bg-emerald-600 text-white border-emerald-700 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                }`}
              >
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>DRY-RUN (کاغذی امن)</span>
              </button>

              <button
                type="button"
                data-testid="autopilot-mode-live"
                onClick={() =>
                  setConfigDraft((prev) => ({ ...prev, execution_mode: 'LIVE' }))
                }
                className={`px-2 py-1.5 rounded-lg border text-[11px] font-extrabold inline-flex items-center justify-center gap-1 transition ${
                  configDraft.execution_mode === 'LIVE'
                    ? 'bg-rose-600 text-white border-rose-700 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                }`}
              >
                <Zap className="h-3.5 w-3.5" />
                <span>LIVE (واقعی)</span>
              </button>
            </div>

            {configDraft.execution_mode === 'LIVE' && !statusData?.kalshi_connected && (
              <div className="rounded-md bg-rose-50 border border-rose-300 px-2 py-1 text-[10px] font-bold text-rose-800">
                ⚠️ کلید Kalshi API هنوز متصل نیست؛ ابتدا کلید حساب را در پنل کالشی ثبت کنید.
              </div>
            )}

            <div className="pt-1 border-t border-slate-200 flex flex-col gap-1.5">
              <span className="text-[11px] font-bold text-slate-700">
                افق‌های فعال بیت‌کوین (ایزولاسیون کامل <span dir="ltr" className="font-mono">bfp-*</span>):
              </span>
              <div className="flex flex-wrap items-center gap-3">
                <label className="inline-flex items-center gap-1.5 font-bold text-slate-800 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={configDraft.daily_enabled}
                    onChange={(e) =>
                      setConfigDraft((prev) => ({ ...prev, daily_enabled: e.target.checked }))
                    }
                    data-testid="autopilot-daily-checkbox"
                    className="accent-sky-700 h-3.5 w-3.5"
                  />
                  <span>
                    روزانه ۷روزه (KXBTCD){' '}
                    {!configDraft.daily_enabled && (
                      <span className="text-[10px] font-extrabold text-slate-500">· غیرفعال</span>
                    )}
                  </span>
                </label>

                <label className="inline-flex items-center gap-1.5 font-bold text-indigo-950 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={configDraft.weekly_enabled}
                    onChange={(e) =>
                      setConfigDraft((prev) => ({ ...prev, weekly_enabled: e.target.checked }))
                    }
                    data-testid="autopilot-weekly-checkbox"
                    className="accent-indigo-700 h-3.5 w-3.5"
                  />
                  <span>
                    هفتگی جمعه ۱۷:۰۰ NY (KXBTCW / KXBTCD){' '}
                    {configDraft.weekly_enabled && (
                      <span className="text-[10px] font-extrabold text-emerald-700">· فعال ★</span>
                    )}
                  </span>
                </label>
              </div>
              {!configDraft.daily_enabled && configDraft.weekly_enabled && (
                <div className="rounded-md bg-indigo-50 border border-indigo-200 px-2 py-1 text-[10px] font-bold text-indigo-950 leading-relaxed">
                  ✓ ورود روزانه جدید خاموش است (تسویه پوزیشن‌های باز قبلی بدون اختلال ادامه دارد) و اتوپایلوت هفتگی با بودجه پایه{' '}
                  <span dir="ltr" className="font-mono font-extrabold ltr-num">
                    ${(configDraft.weekly_max_budget_usd ?? configDraft.max_budget_usd ?? 100).toFixed(2)}
                  </span>{' '}
                  فعال است.
                </div>
              )}
            </div>
          </div>

          {/* Col 2: Reference Formula Selectors */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2.5">
            <div className="font-extrabold text-slate-900">۲. فرمول مرجع تصمیم‌گیری (بدون نشت داده)</div>

            <div className="space-y-1">
              <label className="block text-[11px] font-bold text-slate-700">
                فرمول افق روزانه ۷روزه (DAILY 7D ↔ KXBTCD):
              </label>
              <select
                value={configDraft.daily_chain_id}
                onChange={(e) =>
                  setConfigDraft((prev) => ({ ...prev, daily_chain_id: e.target.value }))
                }
                data-testid="autopilot-daily-chain-select"
                className="h-8 w-full rounded-lg border border-slate-300 bg-white px-2 text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
              >
                {renderChainOptions(dailyChains, false)}
              </select>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-bold text-indigo-950">
                فرمول افق هفتگی فعال (WEEKLY ↔ KXBTCW / KXBTCD Fri 17:00):
              </label>
              <select
                value={configDraft.weekly_chain_id}
                onChange={(e) =>
                  setConfigDraft((prev) => ({ ...prev, weekly_chain_id: e.target.value }))
                }
                data-testid="autopilot-weekly-chain-select"
                className="h-8 w-full rounded-lg border border-indigo-300 bg-white px-2 text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-indigo-600"
              >
                {renderChainOptions(weeklyChains, true)}
              </select>
            </div>
          </div>

          {/* Col 3: Date-Aware Entry Window (ET) & Minimum Consensus */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2">
            <div className="font-extrabold text-slate-900">
              ۳. پنجره زمانی آگاه به تاریخ (ET) و گیت توافق
            </div>

            <div className="grid grid-cols-3 gap-1.5">
              <div>
                <label className="block text-[10px] font-bold text-slate-600 mb-0.5">
                  شروع (ET)
                </label>
                <input
                  dir="ltr"
                  type="text"
                  value={configDraft.entry_window_start_et}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      entry_window_start_et: e.target.value,
                    }))
                  }
                  placeholder="20:00"
                  data-testid="autopilot-window-start-input"
                  className="h-8 w-full rounded-lg border border-slate-300 bg-white px-2 font-mono text-xs font-extrabold text-center ltr-num"
                />
              </div>

              <div>
                <label className="block text-[10px] font-bold text-slate-600 mb-0.5">
                  پایان (ET)
                </label>
                <input
                  dir="ltr"
                  type="text"
                  value={configDraft.entry_window_cutoff_et}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      entry_window_cutoff_et: e.target.value,
                    }))
                  }
                  placeholder="15:45"
                  data-testid="autopilot-window-cutoff-input"
                  className="h-8 w-full rounded-lg border border-slate-300 bg-white px-2 font-mono text-xs font-extrabold text-center ltr-num"
                />
              </div>

              <div>
                <label className="block text-[10px] font-bold text-slate-600 mb-0.5">
                  تیک (ثانیه)
                </label>
                <input
                  dir="ltr"
                  type="number"
                  min="5"
                  max="3600"
                  step="1"
                  value={configDraft.poll_interval_sec}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      poll_interval_sec: Math.max(5, Number(e.target.value) || 60),
                    }))
                  }
                  className="h-8 w-full rounded-lg border border-slate-300 bg-white px-2 font-mono text-xs font-extrabold text-center ltr-num"
                />
              </div>
            </div>

            {(() => {
              const sM = parseHhmmToMinutes(configDraft.entry_window_start_et);
              const cM = parseHhmmToMinutes(configDraft.entry_window_cutoff_et);
              const isOvernight = sM !== null && cM !== null && sM > cM;
              return isOvernight ? (
                <div
                  data-testid="autopilot-overnight-window-badge"
                  className="rounded-lg border border-indigo-300 bg-indigo-50/90 px-2.5 py-1.5 text-[10px] font-extrabold text-indigo-950 leading-relaxed"
                >
                  🌙 پنجره شبانه دو روزه فعال: از ساعت{' '}
                  <span dir="ltr" className="font-mono ltr-num">
                    {configDraft.entry_window_start_et.trim()}
                  </span>{' '}
                  عصر روز قبل (T-1) تا ساعت{' '}
                  <span dir="ltr" className="font-mono ltr-num">
                    {configDraft.entry_window_cutoff_et.trim()}
                  </span>{' '}
                  روز تسویه (T)
                </div>
              ) : null;
            })()}

            {/* 4 Quick Entry Window Presets */}
            <div className="flex flex-wrap items-center gap-1">
              <button
                type="button"
                data-testid="autopilot-preset-1930"
                onClick={() =>
                  setConfigDraft((prev) => ({
                    ...prev,
                    entry_window_start_et: '19:30',
                    entry_window_cutoff_et: '15:45',
                    anchor_two_tranche_enabled: true,
                  }))
                }
                className={`px-2 py-1 rounded-md border text-[10px] font-extrabold transition ${
                  configDraft.entry_window_start_et.trim() === '19:30' &&
                  configDraft.entry_window_cutoff_et.trim() === '15:45'
                    ? 'bg-emerald-700 text-white border-emerald-800 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-emerald-50'
                }`}
              >
                🎯 19:30 دو پوزیشنی ★
              </button>

              <button
                type="button"
                data-testid="autopilot-preset-2000"
                onClick={() =>
                  setConfigDraft((prev) => ({
                    ...prev,
                    entry_window_start_et: '20:00',
                    entry_window_cutoff_et: '15:45',
                  }))
                }
                className={`px-2 py-1 rounded-md border text-[10px] font-extrabold transition ${
                  configDraft.entry_window_start_et.trim() === '20:00' &&
                  configDraft.entry_window_cutoff_et.trim() === '15:45'
                    ? 'bg-indigo-700 text-white border-indigo-800 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-indigo-50'
                }`}
              >
                🌙 20:00 شب قبل (UTC+1h)
              </button>

              <button
                type="button"
                data-testid="autopilot-preset-1830"
                onClick={() =>
                  setConfigDraft((prev) => ({
                    ...prev,
                    entry_window_start_et: '18:30',
                    entry_window_cutoff_et: '15:45',
                  }))
                }
                className={`px-2 py-1 rounded-md border text-[10px] font-extrabold transition ${
                  configDraft.entry_window_start_et.trim() === '18:30' &&
                  configDraft.entry_window_cutoff_et.trim() === '15:45'
                    ? 'bg-indigo-700 text-white border-indigo-800 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-indigo-50'
                }`}
              >
                🕕 18:30 شب قبل
              </button>

              <button
                type="button"
                data-testid="autopilot-preset-0835"
                onClick={() =>
                  setConfigDraft((prev) => ({
                    ...prev,
                    entry_window_start_et: '08:35',
                    entry_window_cutoff_et: '15:45',
                  }))
                }
                className={`px-2 py-1 rounded-md border text-[10px] font-extrabold transition ${
                  configDraft.entry_window_start_et.trim() === '08:35' &&
                  configDraft.entry_window_cutoff_et.trim() === '15:45'
                    ? 'bg-sky-700 text-white border-sky-800 shadow-2xs'
                    : 'bg-white text-slate-700 border-slate-300 hover:bg-sky-50'
                }`}
              >
                ☀️ 08:35 صبح سشن نیویورک
              </button>
            </div>

            <div className="space-y-1">
              <label className="block text-[11px] font-bold text-slate-700">
                حداقل قدرت توافق مجاز برای شلیک سفارش:
              </label>
              <select
                value={configDraft.min_consensus_level}
                onChange={(e) =>
                  setConfigDraft((prev) => ({
                    ...prev,
                    min_consensus_level: e.target.value as AutoPilotMinConsensus,
                  }))
                }
                data-testid="autopilot-min-consensus-select"
                className="h-8 w-full rounded-lg border border-slate-300 bg-white px-2 text-[11px] font-bold text-slate-900"
              >
                <option value="CAUTIOUS">حداقل ۲ از ۳ یا ۳ از ۵ (CAUTIOUS · پیشنهادی)</option>
                <option value="STRONG">حداقل ۴ از ۵ یا توافق کامل ۳ از ۳ (STRONG)</option>
                <option value="FULL">فقط توافق کامل ۳ از ۳ یا ۵ از ۵ (FULL)</option>
                <option value="ANY">بدون محدودیت توافق (ANY · با ضریب دفاعی)</option>
              </select>
            </div>
          </div>

          {/* Col 4: Max Budget, Dual-Position ATM + Resting Pullback Limit (11:30 ET) & Safety Switches */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/80 p-3 space-y-2">
            <div className="font-extrabold text-slate-900">
              ۴. بودجه پایه هفتگی ($100) / روزانه و دو پوزیشنی بدون TP
            </div>

            <div className="grid grid-cols-3 gap-1.5">
              <div>
                <label className="block text-[10px] font-extrabold text-indigo-950 mb-0.5">
                  بودجه هفتگی ($) ★
                </label>
                <input
                  dir="ltr"
                  type="number"
                  min="1"
                  step="1"
                  value={configDraft.weekly_max_budget_usd ?? configDraft.max_budget_usd ?? 100}
                  onChange={(e) => {
                    const nextVal = Math.max(1, Number(e.target.value) || 100);
                    setConfigDraft((prev) => ({
                      ...prev,
                      weekly_max_budget_usd: nextVal,
                      max_budget_usd: nextVal,
                    }));
                  }}
                  data-testid="autopilot-weekly-budget-input"
                  className="h-8 w-full rounded-lg border-2 border-indigo-400 bg-white px-1.5 font-mono text-xs font-extrabold text-center text-indigo-950 ltr-num"
                />
              </div>

              <div>
                <label className="block text-[10px] font-bold text-slate-600 mb-0.5">
                  بودجه روزانه ($)
                </label>
                <input
                  dir="ltr"
                  type="number"
                  min="1"
                  step="1"
                  value={configDraft.daily_max_budget_usd ?? 50}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      daily_max_budget_usd: Math.max(1, Number(e.target.value) || 50),
                    }))
                  }
                  data-testid="autopilot-max-budget-input"
                  className="h-8 w-full rounded-lg border border-slate-300 bg-white px-1.5 font-mono text-xs font-extrabold text-center ltr-num"
                />
              </div>

              <div>
                <label className="block text-[10px] font-bold text-slate-600 mb-0.5">
                  Min Edge (¢)
                </label>
                <input
                  dir="ltr"
                  type="number"
                  min="0"
                  max="95"
                  step="0.5"
                  value={configDraft.min_net_edge_cents}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      min_net_edge_cents: Math.max(0, Number(e.target.value) || 0),
                    }))
                  }
                  data-testid="autopilot-min-edge-input"
                  className="h-8 w-full rounded-lg border border-slate-300 bg-white px-1.5 font-mono text-xs font-extrabold text-center ltr-num"
                />
              </div>
            </div>

            <div
              data-testid="autopilot-kalshi-risk-caps-badge"
              className="rounded-lg border border-indigo-200 bg-indigo-50/85 px-2.5 py-1 text-[10px] font-bold text-indigo-950 flex flex-wrap items-center justify-between gap-1"
            >
              <span>
                ضریب توافق هفتگی:{' '}
                <span dir="ltr" className="font-mono font-extrabold ltr-num">
                  3/3=${(configDraft.weekly_max_budget_usd ?? 100).toFixed(0)} · 2/3=$
                  {((configDraft.weekly_max_budget_usd ?? 100) * 0.5).toFixed(0)}
                </span>
              </span>
              <span dir="ltr" className="font-mono text-[9px] font-extrabold text-slate-700 ltr-num">
                Risk Caps: ${statusData?.kalshi_risk_caps?.max_order_usd ?? 100} / $
                {statusData?.kalshi_risk_caps?.max_daily_exposure_usd ?? 301}
              </span>
            </div>

            <div className="rounded-lg border border-emerald-300 bg-emerald-50/85 px-2.5 py-1 text-[10px] font-extrabold text-emerald-950">
              🎯 پله ۱ ATM <span className="font-mono ltr-num">[42¢..60¢]</span> + پله ۲ لیمیت پولبک{' '}
              <span className="font-mono ltr-num">@45¢/43¢</span> (انقضا{' '}
              <span className="font-mono ltr-num">11:30 ET</span> · بدون TP)
            </div>

            {/* Anchor / Anti-Chase Guard Controls */}
            <div
              data-testid="autopilot-two-tranche-controls"
              className="rounded-lg border border-emerald-200 bg-emerald-50/60 p-2 space-y-1.5"
            >
              <label className="flex items-center gap-1.5 font-extrabold text-emerald-950 text-[11px] cursor-pointer">
                <input
                  type="checkbox"
                  data-testid="autopilot-two-tranche-checkbox"
                  checked={configDraft.anchor_two_tranche_enabled !== false}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      anchor_two_tranche_enabled: e.target.checked,
                    }))
                  }
                  className="accent-emerald-700 h-3.5 w-3.5"
                />
                <span>گارد لنگر P₀ و ضدتعقیب (Anti-Chase &gt; ۶۸¢) فعال</span>
              </label>

              {configDraft.anchor_two_tranche_enabled !== false && (
                <div className="grid grid-cols-3 gap-1.5 pt-0.5">
                  <div>
                    <label className="block text-[9px] font-bold text-slate-600 mb-0.5">
                      سهم پایه ۱
                    </label>
                    <input
                      dir="ltr"
                      type="number"
                      min="0.10"
                      max="0.90"
                      step="0.05"
                      value={configDraft.tranche1_weight ?? 0.6}
                      onChange={(e) =>
                        setConfigDraft((prev) => ({
                          ...prev,
                          tranche1_weight: Math.min(0.9, Math.max(0.1, Number(e.target.value) || 0.6)),
                        }))
                      }
                      data-testid="autopilot-tranche1-weight-input"
                      className="h-7 w-full rounded border border-slate-300 bg-white px-1 font-mono text-[11px] font-extrabold text-center ltr-num"
                    />
                  </div>
                  <div>
                    <label className="block text-[9px] font-bold text-slate-600 mb-0.5">
                      Anti-Chase (ATR)
                    </label>
                    <input
                      dir="ltr"
                      type="number"
                      min="0.10"
                      max="5.00"
                      step="0.05"
                      value={configDraft.anti_chase_max_atr ?? 0.6}
                      onChange={(e) =>
                        setConfigDraft((prev) => ({
                          ...prev,
                          anti_chase_max_atr: Math.max(0.1, Number(e.target.value) || 0.6),
                        }))
                      }
                      data-testid="autopilot-antichase-atr-input"
                      className="h-7 w-full rounded border border-slate-300 bg-white px-1 font-mono text-[11px] font-extrabold text-center ltr-num"
                    />
                  </div>
                  <div>
                    <label className="block text-[9px] font-bold text-slate-600 mb-0.5">
                      Gift Boost (ATR)
                    </label>
                    <input
                      dir="ltr"
                      type="number"
                      min="0.05"
                      max="5.00"
                      step="0.05"
                      value={configDraft.gift_boost_atr ?? 0.25}
                      onChange={(e) =>
                        setConfigDraft((prev) => ({
                          ...prev,
                          gift_boost_atr: Math.max(0.05, Number(e.target.value) || 0.25),
                        }))
                      }
                      data-testid="autopilot-gift-atr-input"
                      className="h-7 w-full rounded border border-slate-300 bg-white px-1 font-mono text-[11px] font-extrabold text-center ltr-num"
                    />
                  </div>
                </div>
              )}
            </div>

            <div className="space-y-1 pt-0.5 text-[11px]">
              <label className="flex items-center gap-1.5 font-bold text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  checked={configDraft.consensus_sizing_enabled}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      consensus_sizing_enabled: e.target.checked,
                      smart_sizing_enabled: e.target.checked,
                    }))
                  }
                  className="accent-emerald-600 h-3.5 w-3.5"
                />
                <span>سایزینگ ریاضی توافق (3/3: ۱۰۰٪ بودجه · 2/3: ۵۰٪ احتیاطی)</span>
              </label>

              <label className="flex items-center gap-1.5 font-bold text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  data-testid="autopilot-autotp-checkbox"
                  checked={configDraft.auto_tp_enabled}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      auto_tp_enabled: e.target.checked,
                    }))
                  }
                  className="accent-amber-600 h-3.5 w-3.5"
                />
                <span>Auto-TP (پیش‌فرض خاموش · نگهداری تا تسویه ۱۷:۰۰ بدون TP)</span>
              </label>

              <label className="flex items-center gap-1.5 font-bold text-slate-800 cursor-pointer">
                <input
                  type="checkbox"
                  data-testid="autopilot-maker-first-checkbox"
                  checked={configDraft.maker_first_enabled !== false}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      maker_first_enabled: e.target.checked,
                    }))
                  }
                  className="accent-indigo-600 h-3.5 w-3.5"
                />
                <span>ورود امن Maker-First پله ۱ در LIVE (ask - 1¢ · ۵ ثانیه)</span>
              </label>

              <label className="flex items-center gap-1.5 font-bold text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={configDraft.auto_sync_sheets}
                  onChange={(e) =>
                    setConfigDraft((prev) => ({
                      ...prev,
                      auto_sync_sheets: e.target.checked,
                    }))
                  }
                  className="accent-sky-600 h-3.5 w-3.5"
                />
                <span>همگام‌سازی خودکار روزانه Google Sheet</span>
              </label>
            </div>
          </div>
        </div>

        {/* Save & Run Now Action Bar + Recent Scheduler Events */}
        <div className="flex flex-wrap items-center justify-between gap-2.5 pt-2 border-t border-slate-200">
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => handleSaveConfig()}
              disabled={isSavingConfig}
              data-testid="autopilot-save-config-btn"
              className="h-9 px-4 rounded-lg bg-sky-700 hover:bg-sky-800 text-white text-xs font-extrabold inline-flex items-center gap-1.5 shadow-xs disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              <span>{isSavingConfig ? 'در حال ذخیره...' : '💾 ذخیره تنظیمات اتوپایلوت'}</span>
            </button>

            <button
              type="button"
              onClick={handleRunNow}
              disabled={isRunningNow}
              data-testid="autopilot-run-now-btn"
              className="h-9 px-4 rounded-lg bg-slate-900 hover:bg-slate-800 text-amber-300 text-xs font-extrabold inline-flex items-center gap-1.5 shadow-xs disabled:opacity-50"
            >
              <Play className="h-4 w-4" />
              <span>{isRunningNow ? 'در حال اجرای بررسی...' : '⚡ اجرای فوری بررسی الان'}</span>
            </button>
          </div>

          <div className="text-[11px] text-slate-600 font-semibold">
            پنجره آگاه به تاریخ (ET) + انقضای خودکار ۱۱:۳۰ ET لیمیت پولبک + قفل ضدتکرار قطعی در هر ۷ روز هفته فعال است.
          </div>
        </div>

        {statusData?.recent_events && statusData.recent_events.length > 0 && (
          <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 space-y-1 max-h-28 overflow-y-auto text-[11px]">
            <div className="font-extrabold text-slate-700">آخرین رویدادهای زمان‌بند اتوپایلوت ۲۴/۷ بیت‌کوین:</div>
            {statusData.recent_events.slice(0, 5).map((ev, idx) => (
              <div key={`${ev.timestamp_utc}-${idx}`} className="flex items-start gap-2 text-slate-700">
                <span dir="ltr" className="font-mono text-[10px] text-slate-500 shrink-0 ltr-num">
                  [{ev.timestamp_et}]
                </span>
                <span
                  className={
                    ev.level === 'ERROR'
                      ? 'text-rose-700 font-bold'
                      : ev.level === 'SUCCESS'
                      ? 'text-emerald-800 font-bold'
                      : ev.level === 'WARN'
                      ? 'text-amber-800 font-semibold'
                      : 'text-slate-700'
                  }
                >
                  {ev.message}
                </span>
              </div>
            ))}
          </div>
        )}
      </CollapsibleBox>

      {/* =====================================================================
          BOX 2: 4 DAILY REPORT PERFORMANCE KPI CARDS
         ===================================================================== */}
      <CollapsibleBox
        storageKey="btc_daily_report_kpis"
        testId="daily-report-kpi-box"
        defaultExpanded={true}
        className="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden"
        headerClassName="px-3.5 py-2.5 bg-slate-50 hover:bg-slate-100/80 transition-colors"
        bodyClassName="p-3.5 border-t border-slate-200"
        icon={<Activity className="h-4 w-4 text-sky-700" />}
        title="📊 کارت‌های خلاصه عملکرد گزارش روزانه پوزیشن‌ها"
        summaryPills={
          <>
            <span className="rounded bg-sky-100 text-sky-900 border border-sky-300 px-2 py-0.5 text-[10px] font-extrabold">
              باز: <span className="font-mono ltr-num">{kpi.open_count}</span>
            </span>
            {(kpi.reserved_limit_exposure_usd ?? 0) > 0 && (
              <span className="rounded bg-amber-100 text-amber-950 border border-amber-300 px-2 py-0.5 text-[10px] font-extrabold">
                رزرو لیمیت: <span className="font-mono ltr-num">${(kpi.reserved_limit_exposure_usd ?? 0).toFixed(2)}</span>
              </span>
            )}
            <span className="rounded bg-emerald-100 text-emerald-900 border border-emerald-300 px-2 py-0.5 text-[10px] font-extrabold">
              Win Rate: <span className="font-mono ltr-num">{kpi.win_rate_pct.toFixed(1)}%</span>
            </span>
            <span
              className={`rounded border px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num ${
                kpi.realized_pnl_usd >= 0
                  ? 'bg-emerald-50 text-emerald-900 border-emerald-300'
                  : 'bg-rose-50 text-rose-900 border-rose-300'
              }`}
            >
              Realized: {formatSignedUsd(kpi.realized_pnl_usd)}
            </span>
          </>
        }
      >
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-3 text-xs">
          {/* KPI 1: Position Lifecycle Counts */}
          <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3 flex flex-col justify-between gap-2">
            <div className="text-[11px] font-extrabold text-slate-700">
              ۱. وضعیت پوزیشن‌ها و چرخه‌ها
            </div>
            <div className="flex items-baseline justify-between">
              <span className="text-2xl font-extrabold font-mono text-slate-950 ltr-num">
                {kpi.total_reports}
              </span>
              <span className="text-[11px] font-bold text-sky-800">
                باز فعلی: <b className="font-mono ltr-num">{kpi.open_count}</b>
              </span>
            </div>
            <div className="pt-1.5 border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-1 text-[10px] font-bold text-slate-600">
              <span className="text-emerald-800">Auto-TP: {kpi.tp_hit_count}</span>
              <span>|</span>
              <span className="text-slate-800">تسویه ۱۷:۰۰: {kpi.settled_count}</span>
              <span>|</span>
              <span className="text-amber-800">ردشده: {kpi.skipped_count}</span>
            </div>
          </div>

          {/* KPI 2: Realized Win Rate */}
          <div className="rounded-xl border border-emerald-200 bg-emerald-50/40 p-3 flex flex-col justify-between gap-2">
            <div className="text-[11px] font-extrabold text-emerald-950">
              ۲. درصد برد واقعی پوزیشن‌های بسته‌شده
            </div>
            <div dir="ltr" className="flex items-baseline justify-between">
              <span className="text-2xl font-extrabold font-mono text-emerald-900 ltr-num">
                {kpi.win_rate_pct.toFixed(1)}%
              </span>
              <span className="font-mono text-xs font-extrabold text-slate-800 ltr-num">
                {kpi.win_count}W / {kpi.loss_count}L
              </span>
            </div>
            <div className="pt-1.5 border-t border-emerald-200/70 flex items-center justify-between text-[10px] text-emerald-900 font-semibold">
              <span>کل بسته‌شده: {kpi.closed_count} پوزیشن</span>
              <span>اجراشده کل: {kpi.executed_positions_count}</span>
            </div>
          </div>

          {/* KPI 3: Filled Open Exposure vs Reserved Limit Capital & Unrealized PnL */}
          <div
            data-testid="daily-kpi-exposure-card"
            className="rounded-xl border border-sky-200 bg-sky-50/45 p-3 flex flex-col justify-between gap-2"
          >
            <div className="text-[11px] font-extrabold text-sky-950">
              ۳. سرمایه پرشده درگیر vs رزرو لیمیت و PnL شناور
            </div>
            <div dir="ltr" className="flex items-baseline justify-between">
              <span className="text-xl font-extrabold font-mono text-slate-950 ltr-num">
                ${kpi.open_exposure_usd.toFixed(2)}
              </span>
              <span
                className={`font-mono text-sm font-extrabold ltr-num ${
                  kpi.unrealized_pnl_usd >= 0 ? 'text-emerald-700' : 'text-rose-700'
                }`}
              >
                {formatSignedUsd(kpi.unrealized_pnl_usd)}
              </span>
            </div>
            <div className="pt-1.5 border-t border-sky-200/70 flex flex-wrap items-center justify-between gap-1 text-[10px] font-semibold">
              <span className="text-amber-900 font-extrabold">
                رزرو لیمیت:{' '}
                <span
                  dir="ltr"
                  data-testid="daily-kpi-reserved-limit-usd"
                  className="font-mono ltr-num"
                >
                  ${(kpi.reserved_limit_exposure_usd ?? 0).toFixed(2)}
                </span>
              </span>
              <span className="text-sky-900">
                کل پرشده:{' '}
                <span dir="ltr" className="font-mono font-bold ltr-num">
                  ${kpi.total_invested_usd.toFixed(2)}
                </span>
              </span>
            </div>
          </div>

          {/* KPI 4: Net Realized PnL & Total Kalshi Fees */}
          <div
            className={`rounded-xl border p-3 flex flex-col justify-between gap-2 ${
              kpi.realized_pnl_usd >= 0
                ? 'border-amber-300 bg-amber-50/50'
                : 'border-rose-200 bg-rose-50/50'
            }`}
          >
            <div className="text-[11px] font-extrabold text-slate-900">
              ۴. سود/زیان خالص تحقق‌یافته (Realized PnL)
            </div>
            <div dir="ltr" className="flex items-baseline justify-between">
              <span
                className={`text-2xl font-extrabold font-mono ltr-num ${
                  kpi.realized_pnl_usd >= 0 ? 'text-emerald-800' : 'text-rose-700'
                }`}
              >
                {formatSignedUsd(kpi.realized_pnl_usd)}
              </span>
              <span className="font-mono text-xs font-bold text-slate-700 ltr-num">
                Net: {formatSignedUsd(kpi.net_total_pnl_usd)}
              </span>
            </div>
            <div className="pt-1.5 border-t border-slate-200/80 flex items-center justify-between text-[10px] text-slate-700 font-semibold">
              <span>کل کارمزدهای کالشی:</span>
              <span dir="ltr" className="font-mono font-bold ltr-num">
                ${kpi.total_fees_usd.toFixed(2)}
              </span>
            </div>
          </div>
        </div>
      </CollapsibleBox>

      {/* =====================================================================
          BOX 3: FULL DAILY POSITION REPORT JOURNAL & INLINE ANATOMY DRAWER
         ===================================================================== */}
      <CollapsibleBox
        storageKey="btc_daily_report_table"
        testId="daily-report-table-box"
        defaultExpanded={true}
        className="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden"
        headerClassName="px-3.5 py-2.5 bg-slate-50 hover:bg-slate-100/80 transition-colors"
        bodyClassName="p-0 border-t border-slate-200"
        icon={<FileSpreadsheet className="h-4 w-4 text-sky-700" />}
        title="📋 دفتر گزارش کامل روزانه پوزیشن‌ها و اسنپ‌شات سیگنال‌ها"
        summaryPills={
          <span className="rounded bg-slate-200 text-slate-900 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
            {reports.length} گزارش
          </span>
        }
        headerRight={
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              onClick={handleReconcile}
              disabled={isReconciling}
              data-testid="daily-reports-reconcile-btn"
              className="h-7 px-2.5 rounded-lg border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-950 text-[11px] font-extrabold inline-flex items-center gap-1 disabled:opacity-50"
            >
              <RefreshCw className={`h-3 w-3 ${isReconciling ? 'animate-spin' : ''}`} />
              <span>↻ همگام‌سازی تسویه و قیمت لحظه‌ای</span>
            </button>

            <button
              type="button"
              onClick={handleDownloadXlsx}
              disabled={isExporting}
              data-testid="daily-reports-export-btn"
              className="h-7 px-2.5 rounded-lg border border-emerald-400 bg-emerald-600 hover:bg-emerald-700 text-white text-[11px] font-extrabold inline-flex items-center gap-1 shadow-2xs disabled:opacity-50"
            >
              <Download className="h-3 w-3" />
              <span>📥 دانلود اکسل گزارش روزانه (.xlsx)</span>
            </button>
          </div>
        }
      >
        {/* Filter Bar */}
        <div className="p-3 bg-slate-50/90 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-2">
            {/* Timeframe Filter */}
            <select
              value={filterTimeframe}
              onChange={(e) => setFilterTimeframe(e.target.value)}
              data-testid="daily-report-filter-timeframe"
              className="h-7 rounded-md border border-slate-300 bg-white px-2 font-bold text-slate-800"
            >
              <option value="all">افق: همه (روزانه ۷روزه + هفتگی)</option>
              <option value="daily">فقط روزانه ۷روزه (KXBTCD)</option>
              <option value="weekly">فقط هفتگی (KXBTCW)</option>
            </select>

            {/* Mode Filter */}
            <select
              value={filterMode}
              onChange={(e) => setFilterMode(e.target.value)}
              data-testid="daily-report-filter-mode"
              className="h-7 rounded-md border border-slate-300 bg-white px-2 font-bold text-slate-800"
            >
              <option value="all">حالت: همه (DRY-RUN + LIVE)</option>
              <option value="DRY_RUN">فقط DRY-RUN (کاغذی)</option>
              <option value="LIVE">فقط LIVE (واقعی)</option>
            </select>

            {/* Status Filter */}
            <select
              value={filterStatus}
              onChange={(e) => setFilterStatus(e.target.value)}
              data-testid="daily-report-filter-status"
              className="h-7 rounded-md border border-slate-300 bg-white px-2 font-bold text-slate-800"
            >
              <option value="all">وضعیت: همه رکوردها</option>
              <option value="OPEN">فقط پوزیشن‌های باز (OPEN)</option>
              <option value="CLOSED">فقط بسته‌شده (Auto-TP / تسویه ۱۷:۰۰)</option>
              <option value="TP_HIT">فقط نقدشده با حد سود (TP_HIT)</option>
              <option value="SETTLED">فقط تسویه نهایی ۱۷:۰۰ (SETTLED)</option>
              <option value="SKIPPED">فقط ردشده توسط گیت ایمنی (SKIPPED)</option>
            </select>

            {/* Source Filter */}
            <select
              value={filterSource}
              onChange={(e) => setFilterSource(e.target.value)}
              data-testid="daily-report-filter-source"
              className="h-7 rounded-md border border-slate-300 bg-white px-2 font-bold text-slate-800"
            >
              <option value="all">منبع: همه (اتوپایلوت + دستی)</option>
              <option value="AUTOPILOT">🤖 فقط ربات اتوپایلوت ۲۴/۷</option>
              <option value="MANUAL">👆 فقط ثبت دستی کاربر</option>
            </select>
          </div>

          <div className="text-slate-500 font-semibold">
            برای مشاهده کالبدشکافی کامل اعضا، سطوح TP1..TP3 و ریز پایه‌های سفارش روی هر ردیف کلیک کنید.
          </div>
        </div>

        {/* Main Position Reports Table */}
        {reports.length === 0 ? (
          <div className="p-8 text-center text-xs text-slate-500 space-y-2">
            <div className="font-extrabold text-slate-700">
              {isLoadingReports
                ? 'در حال بارگذاری گزارش‌های روزانه بیت‌کوین...'
                : 'هنوز هیچ گزارشی با فیلتر فعلی ثبت نشده است.'}
            </div>
            <div>
              می‌توانید از باکس بالا روی دکمه <b>«⚡ اجرای فوری بررسی الان»</b> کلیک کنید یا از پنل کالشی یک سفارش Dry-Run ثبت نمایید.
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-right border-collapse" dir="rtl">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[11px] font-extrabold">
                <tr>
                  <th className="px-2.5 py-2">تاریخ هدف و افق</th>
                  <th className="px-2 py-2">ساعت ثبت (ET) و منبع</th>
                  <th className="px-2.5 py-2">فرمول و توافق اعضا</th>
                  <th className="px-2.5 py-2 text-center">سیگنال و تارگت میانه TP2 (روی P₀ ورود)</th>
                  <th className="px-2 py-2 text-center">ضریب سایز و چینش</th>
                  <th className="px-2.5 py-2">استرایک‌ها و وضعیت پله‌ها</th>
                  <th className="px-2 py-2 text-center">سرمایه پرشده / رزرو لیمیت</th>
                  <th className="px-2.5 py-2 text-center">وضعیت / نحوه خروج</th>
                  <th className="px-2.5 py-2 text-center">سود و زیان / عملیات قفل</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {reports.map((rep) => {
                  const isExp = expandedReportId === rep.report_id;
                  const isUp = rep.predicted_dir === 'UP';
                  const cs = rep.consensus_sizing;
                  const rawSplitStr =
                    rep.strategy_split_label || cs?.barbell_split_label || '60/40';
                  const splitFa = toPersianDigits(rawSplitStr);
                  const isDualV1Record = rep.strategy_version === 'DUAL_ATM_PULLBACK_V1';
                  const isS4Record =
                    !isDualV1Record &&
                    Boolean(
                      rep.strategy_version || rep.strategy_split_label || rep.legs.length >= 3
                    );
                  const effMult = cs?.effective_multiplier ?? 1.0;
                  const reservedLimitUsd = Number(rep.reserved_limit_cost_usd ?? 0);
                  const isClosed =
                    rep.status === 'TP_HIT' ||
                    rep.status === 'SETTLED_WIN' ||
                    rep.status === 'SETTLED_LOSS';
                  const isNonExecuted =
                    rep.status === 'SKIPPED_LOW_CONSENSUS' ||
                    rep.status === 'SKIPPED_NO_EDGE' ||
                    rep.status === 'SKIPPED_ANTI_CHASE' ||
                    rep.status === 'WAITING_FOR_WINDOW' ||
                    rep.status === 'WAITING_FOR_EDGE' ||
                    rep.status === 'WAITING_PULLBACK_ANTI_CHASE' ||
                    rep.status === 'MARKET_DATA_UNAVAILABLE';
                  const displayPnl = isClosed ? rep.realized_pnl_usd : rep.net_pnl_usd;
                  const canDeleteOrReset = isDeletableOrUnlockableReport(rep);
                  const isDeletingThis = deletingReportId === rep.report_id;

                  const renderLegPullbackBadge = (lg: (typeof rep.legs)[number]) => {
                    const ordSt = String(lg.order_status || '').toUpperCase();
                    const legSt = String(lg.leg_status || '').toUpperCase();
                    const isLeg2Pullback =
                      lg.role === 'pullback_limit' || Boolean(lg.is_resting_limit_buy);
                    if (!isLeg2Pullback && ordSt !== 'RESTING' && ordSt !== 'EXPIRED_CANCELED_1130') {
                      return null;
                    }
                    if (ordSt === 'RESTING' || legSt === 'RESTING') {
                      return (
                        <span
                          data-testid="report-leg2-status-badge"
                          className="rounded bg-amber-100 border border-amber-400 text-amber-950 px-1.5 py-0.2 font-sans text-[9px] font-extrabold"
                        >
                          RESTING @ {lg.entry_price_cents}¢ تا {lg.cancel_after_et || '11:30'} ET
                        </span>
                      );
                    }
                    if (
                      ordSt === 'EXPIRED_CANCELED_1130' ||
                      legSt === 'EXPIRED_CANCELED_1130' ||
                      ((ordSt === 'CANCELED' || legSt === 'CANCELED') &&
                        (lg.filled_contracts ?? 0) === 0)
                    ) {
                      return (
                        <span
                          data-testid="report-leg2-status-badge"
                          className="rounded bg-slate-200 border border-slate-300 text-slate-700 px-1.5 py-0.2 font-sans text-[9px] font-extrabold"
                        >
                          CANCELED 11:30 ($0.00)
                        </span>
                      );
                    }
                    if (ordSt === 'PARTIAL_CANCELED_1130') {
                      return (
                        <span
                          data-testid="report-leg2-status-badge"
                          className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-1.5 py-0.2 font-sans text-[9px] font-extrabold"
                        >
                          FILLED در پولبک ({lg.filled_contracts ?? lg.contracts}×) · CANCELED 11:30
                        </span>
                      );
                    }
                    if ((lg.filled_contracts ?? lg.contracts) > 0) {
                      return (
                        <span
                          data-testid="report-leg2-status-badge"
                          className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-1.5 py-0.2 font-sans text-[9px] font-extrabold"
                        >
                          FILLED در پولبک ({lg.filled_contracts ?? lg.contracts}×)
                        </span>
                      );
                    }
                    return null;
                  };

                  return (
                    <React.Fragment key={rep.report_id}>
                      <tr
                        data-testid={`daily-report-row-${rep.report_id}`}
                        onClick={() =>
                          setExpandedReportId((prev) =>
                            prev === rep.report_id ? null : rep.report_id
                          )
                        }
                        className={`cursor-pointer transition-colors ${
                          isExp
                            ? 'bg-sky-50/75'
                            : 'bg-white hover:bg-slate-50/90'
                        }`}
                      >
                        {/* 1. Target Date & Timeframe */}
                        <td className="px-2.5 py-2.5 whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            {isExp ? (
                              <ChevronUp className="h-3.5 w-3.5 text-sky-700 shrink-0" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5 text-slate-400 shrink-0" />
                            )}
                            <div>
                              <div className="flex items-center gap-1.5">
                                <span className="font-mono font-extrabold text-slate-950 ltr-num">
                                  {rep.target_date}
                                </span>
                                <span
                                  className={`rounded px-1.5 py-0.2 text-[10px] font-extrabold ${
                                    rep.timeframe === 'weekly'
                                      ? 'bg-indigo-100 text-indigo-900'
                                      : 'bg-sky-100 text-sky-950'
                                  }`}
                                >
                                  {rep.timeframe === 'weekly' ? 'هفتگی' : 'روزانه ۷D'}
                                </span>
                              </div>
                              <div className="font-mono text-[10px] text-sky-800 font-bold ltr-num">
                                {rep.event_ticker}
                              </div>
                            </div>
                          </div>
                        </td>

                        {/* 2. Created ET & Source / Mode / Tranche */}
                        <td className="px-2 py-2.5 whitespace-nowrap">
                          <div dir="ltr" className="font-mono text-[11px] font-bold text-slate-800 ltr-num">
                            {rep.created_at_et}
                          </div>
                          <div className="flex flex-wrap items-center gap-1 mt-0.5">
                            <span className="rounded bg-slate-100 border border-slate-300 px-1.5 py-0.2 text-[10px] font-bold text-slate-800">
                              {rep.source === 'AUTOPILOT' ? '🤖 اتوپایلوت' : '👆 دستی'}
                            </span>
                            <span
                              className={`rounded px-1.5 py-0.2 font-mono text-[10px] font-extrabold ${
                                rep.execution_mode === 'LIVE'
                                  ? 'bg-rose-600 text-white'
                                  : 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                              }`}
                            >
                              {rep.execution_mode}
                            </span>
                            {rep.tranche_label && (
                              <span
                                data-testid={`report-tranche-pill-${rep.report_id}`}
                                className={`rounded px-1.5 py-0.2 font-mono text-[10px] font-extrabold ltr-num ${
                                  rep.tranche_number === 2
                                    ? 'bg-indigo-100 text-indigo-900 border border-indigo-300'
                                    : 'bg-sky-100 text-sky-950 border border-sky-300'
                                }`}
                              >
                                {rep.tranche_label}
                              </span>
                            )}
                          </div>
                        </td>

                        {/* 3. Formula & Member Consensus */}
                        <td className="px-2.5 py-2.5 max-w-[230px]">
                          <div className="font-extrabold text-slate-900 truncate" title={rep.chain_name}>
                            {rep.chain_name}
                          </div>
                          <div className="flex items-center gap-1.5 text-[10px] text-slate-600 mt-0.5">
                            <span className="rounded bg-slate-100 border border-slate-300 px-1.5 py-0.2 font-bold">
                              توافق: <span className="font-mono ltr-num">{cs?.vote_ratio || '—'}</span> ({cs?.tier || 'FULL'})
                            </span>
                            <span className="font-mono ltr-num">N={rep.unique_twins_count}</span>
                          </div>
                        </td>

                        {/* 4. Signal & TP2 Median on Entry P0 + Favorable Move ATR */}
                        <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                          <div className="inline-flex items-center gap-1.5">
                            <span
                              className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 font-mono text-[10px] font-extrabold ${
                                isUp
                                  ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                                  : 'bg-rose-100 text-rose-900 border border-rose-300'
                              }`}
                            >
                              {isUp ? (
                                <TrendingUp className="h-3 w-3" />
                              ) : (
                                <TrendingDown className="h-3 w-3" />
                              )}
                              <span>{rep.predicted_dir}</span>
                            </span>
                            <span dir="ltr" className="font-mono text-[11px] font-bold text-slate-700 ltr-num">
                              P₀:${formatPrice(rep.anchor_price_p0 ?? rep.base_price)}
                            </span>
                            {typeof rep.p0_implied_cents === 'number' ? (
                              <span
                                dir="ltr"
                                className={`rounded px-1 py-0.2 font-mono text-[10px] font-bold ltr-num ${
                                  rep.p0_implied_cents > 68.0
                                    ? 'bg-amber-100 text-amber-900 border border-amber-300'
                                    : rep.p0_implied_cents >= 18.0 && rep.p0_implied_cents <= 38.0
                                    ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                                    : 'bg-sky-100 text-sky-900 border border-sky-300'
                                }`}
                              >
                                {rep.p0_implied_cents.toFixed(1)}¢
                              </span>
                            ) : typeof rep.favorable_move_atr === 'number' ? (
                              <span
                                dir="ltr"
                                className={`rounded px-1 py-0.2 font-mono text-[10px] font-bold ltr-num ${
                                  rep.favorable_move_atr > 0.6
                                    ? 'bg-rose-100 text-rose-900 border border-rose-300'
                                    : rep.favorable_move_atr <= -0.25
                                    ? 'bg-emerald-100 text-emerald-900 border border-emerald-300'
                                    : 'bg-slate-100 text-slate-700 border border-slate-300'
                                }`}
                              >
                                {rep.favorable_move_atr >= 0 ? '+' : ''}
                                {rep.favorable_move_atr.toFixed(2)}ATR
                              </span>
                            ) : null}
                          </div>
                          {rep.tp2 && (
                            <div dir="ltr" className="font-mono text-[11px] font-extrabold text-slate-950 ltr-num mt-0.5">
                              TP2 ★ ${formatPrice(rep.tp2.price)} ({formatSignedPct(rep.tp2.pct)})
                            </div>
                          )}
                        </td>

                        {/* 5. Consensus Multiplier & Dual-Position / Strategy 4 / Barbell Split */}
                        <td className="px-2 py-2.5 text-center whitespace-nowrap">
                          <div className="font-mono text-xs font-extrabold text-slate-900 ltr-num">
                            {effMult.toFixed(2)}x
                          </div>
                          <div
                            className={`text-[10px] font-bold ${
                              isDualV1Record ? 'text-emerald-800' : 'text-amber-900'
                            }`}
                          >
                            {isDualV1Record
                              ? `🎯 دو پوزیشنی ${splitFa}`
                              : isS4Record
                              ? `هیبرید ${splitFa}`
                              : `باربل ${splitFa}`}
                          </div>
                          {rep.waterfall_reallocated && (
                            <div className="text-[9px] font-extrabold text-indigo-700">
                              🌊 آبشاری
                            </div>
                          )}
                        </td>

                        {/* 6. Strikes & Contracts + Leg 2 Pullback Status (`RESTING @ 45¢ تا 11:30 ET` / `FILLED در پولبک` / `CANCELED 11:30`) */}
                        <td className="px-2.5 py-2.5 whitespace-nowrap">
                          {rep.legs.length > 0 ? (
                            <div className="space-y-0.5">
                              {rep.legs.map((lg, legIdx) => {
                                const frCnt = lg.freeroll_contracts ?? 0;
                                const rnCnt = lg.runner_contracts ?? 0;
                                const dispCnt =
                                  lg.requested_contracts && lg.order_status === 'RESTING'
                                    ? lg.requested_contracts
                                    : lg.contracts;
                                return (
                                  <div
                                    key={`${rep.report_id}-${lg.ticker}-${lg.role}-${legIdx}`}
                                    dir="ltr"
                                    className="font-mono text-[11px] text-slate-900 ltr-num flex items-center gap-1 flex-wrap"
                                  >
                                    <span className="font-extrabold">{dispCnt}×</span>
                                    <span
                                      className={`px-1 rounded text-[9px] font-extrabold ${
                                        lg.side === 'YES'
                                          ? 'bg-emerald-100 text-emerald-900'
                                          : 'bg-rose-100 text-rose-900'
                                      }`}
                                    >
                                      {lg.side}
                                    </span>
                                    <span className="font-semibold">{lg.strike_display}</span>
                                    <span className="text-slate-500">@{lg.entry_price_cents}¢</span>
                                    {renderLegPullbackBadge(lg)}
                                    {frCnt > 0 && (
                                      <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-1 text-[9px] font-extrabold">
                                        FR:{frCnt}× | Run:{rnCnt}×
                                      </span>
                                    )}
                                  </div>
                                );
                              })}
                            </div>
                          ) : rep.best_candidate_snapshot ? (
                            <div className="text-[10px] text-slate-500">
                              بهترین کاندیدا:{' '}
                              <span dir="ltr" className="font-mono ltr-num">
                                {rep.best_candidate_snapshot.strike_display} (
                                {rep.best_candidate_snapshot.net_edge_cents >= 0 ? '+' : ''}
                                {rep.best_candidate_snapshot.net_edge_cents.toFixed(1)}¢)
                              </span>
                            </div>
                          ) : (
                            <span className="text-[11px] text-slate-400">بدون سفارش</span>
                          )}
                        </td>

                        {/* 7. Filled Capital vs Reserved Limit Capital & Exit Rule */}
                        <td className="px-2 py-2.5 text-center whitespace-nowrap font-mono ltr-num">
                          {rep.legs.length > 0 ? (
                            <>
                              <div
                                data-testid={`report-filled-cost-${rep.report_id}`}
                                className="font-extrabold text-slate-950"
                              >
                                <span className="font-sans text-[9px] text-slate-500 font-bold">
                                  پرشده:{' '}
                                </span>
                                ${rep.total_cost_usd.toFixed(2)}
                              </div>
                              {(isDualV1Record || reservedLimitUsd > 0) && (
                                <div
                                  data-testid={`report-reserved-cost-${rep.report_id}`}
                                  className="text-[10px] text-amber-900 font-extrabold"
                                >
                                  <span className="font-sans">رزرو لیمیت: </span>$
                                  {reservedLimitUsd.toFixed(2)}
                                </div>
                              )}
                              <div className="text-[10px] text-emerald-800 font-bold font-sans">
                                {isDualV1Record || rep.legs.every((l) => !l.auto_tp_cents)
                                  ? 'بدون TP · تسویه ۱۷:۰۰'
                                  : `TP: ${rep.legs
                                      .map((l) => (l.auto_tp_cents ? `${l.auto_tp_cents}¢` : '—'))
                                      .join(' / ')}`}
                              </div>
                            </>
                          ) : (
                            <span className="text-slate-400">$0.00</span>
                          )}
                        </td>

                        {/* 8. Status / Exit Mode */}
                        <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                          <span
                            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 text-[10px] font-extrabold ${statusBadgeStyle(
                              rep.status
                            )}`}
                          >
                            <span>{rep.status_label_fa || rep.status}</span>
                          </span>
                        </td>

                        {/* 9. Net PnL & ROI % + Lock Reset / Delete Test Button */}
                        <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                          <div className="flex flex-col items-center gap-1">
                            {isNonExecuted ? (
                              <span className="font-mono text-[11px] text-slate-400 ltr-num">—</span>
                            ) : (
                              <div className="font-mono ltr-num">
                                <div
                                  className={`font-extrabold text-xs ${
                                    (displayPnl || 0) > 0
                                      ? 'text-emerald-700'
                                      : (displayPnl || 0) < 0
                                      ? 'text-rose-700'
                                      : 'text-slate-700'
                                  }`}
                                >
                                  {formatSignedUsd(displayPnl)}
                                </div>
                                <div className="text-[10px] text-slate-500">
                                  {isClosed ? 'قطعی' : 'شناور'} · {formatSignedPct(rep.roi_pct)}
                                </div>
                              </div>
                            )}

                            {canDeleteOrReset && (
                              <button
                                type="button"
                                disabled={isDeletingThis}
                                data-testid={`daily-report-delete-btn-${rep.report_id}`}
                                onClick={(e) => handleDeleteReport(rep, e)}
                                title="حذف رکورد آزمایشی/ردشده و آزادسازی قفل ضدتکرار برای تست مجدد"
                                className="px-2 py-0.5 rounded border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-950 text-[10px] font-extrabold inline-flex items-center gap-1 transition disabled:opacity-50"
                              >
                                <Unlock className="h-3 w-3 shrink-0" />
                                <span>
                                  {isDeletingThis ? '...' : '🔓 ریست قفل / حذف تست'}
                                </span>
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>

                      {/* INLINE EXPANDABLE FULL POSITION REPORT CARD */}
                      {isExp && (
                        <tr
                          data-testid={`daily-report-inline-detail-${rep.report_id}`}
                          className="bg-sky-50/35"
                        >
                          <td colSpan={9} className="p-4 border-t border-b border-sky-300">
                            <div className="space-y-3.5 text-xs">
                              {/* Detail Header */}
                              <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-sky-200">
                                <div className="flex flex-wrap items-center gap-2">
                                  <Target className="h-4 w-4 text-sky-700" />
                                  <span className="font-extrabold text-slate-950 text-sm">
                                    کالبدشکافی کامل گزارش پوزیشن بیت‌کوین {rep.target_date} ({rep.event_ticker})
                                  </span>
                                  <span className="rounded bg-white border border-slate-300 px-2 py-0.5 font-mono text-[10px] text-slate-600 ltr-num">
                                    ID: {rep.report_id}
                                  </span>
                                  {rep.settlement_btc_price !== null && (
                                    <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono text-[11px] font-extrabold ltr-num">
                                      تسویه بیت‌کوین ۱۷:۰۰: ${formatPrice(rep.settlement_btc_price)}
                                    </span>
                                  )}
                                </div>

                                <div className="flex flex-wrap items-center gap-1.5">
                                  {canDeleteOrReset && (
                                    <button
                                      type="button"
                                      disabled={isDeletingThis}
                                      onClick={(e) => handleDeleteReport(rep, e)}
                                      className="px-2.5 py-1 rounded-lg border border-amber-300 bg-amber-50 hover:bg-amber-100 text-amber-950 text-[11px] font-extrabold inline-flex items-center gap-1 disabled:opacity-50"
                                    >
                                      <Unlock className="h-3 w-3" />
                                      <span>🔓 ریست قفل / حذف تست</span>
                                    </button>
                                  )}

                                  {onJumpToTargetDate && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        onJumpToTargetDate(rep.timeframe, rep.target_date)
                                      }
                                      className="px-2.5 py-1 rounded-lg border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-900 text-[11px] font-extrabold inline-flex items-center gap-1"
                                    >
                                      <span>بازکردن این تاریخ در تب اجرای خودکار</span>
                                      <ExternalLink className="h-3 w-3" />
                                    </button>
                                  )}
                                </div>
                              </div>

                              {/* Section A: 4 Empirical Target Levels Snapshot at Entry P0 */}
                              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
                                <div className="rounded-lg border border-teal-200 bg-white p-2.5">
                                  <div className="text-[10px] font-extrabold text-teal-900">
                                    TP1 · لنگر امن (P25) روی P₀=${formatPrice(rep.base_price)}
                                  </div>
                                  <div dir="ltr" className="font-mono text-sm font-extrabold text-teal-950 ltr-num mt-0.5">
                                    {rep.tp1
                                      ? `$${formatPrice(rep.tp1.price)} (${formatSignedPct(rep.tp1.pct)})`
                                      : '—'}
                                  </div>
                                </div>

                                <div className="rounded-lg border-2 border-amber-400 bg-white p-2.5">
                                  <div className="text-[10px] font-extrabold text-amber-950">
                                    ★ TP2 · تارگت میانه ۱۷:۰۰ (Median)
                                  </div>
                                  <div dir="ltr" className="font-mono text-sm font-extrabold text-slate-950 ltr-num mt-0.5">
                                    {rep.tp2
                                      ? `$${formatPrice(rep.tp2.price)} (${formatSignedPct(rep.tp2.pct)})`
                                      : '—'}
                                  </div>
                                </div>

                                <div className="rounded-lg border border-indigo-200 bg-white p-2.5">
                                  <div className="text-[10px] font-extrabold text-indigo-900">
                                    TP3 · اسنایپر باربل (P75)
                                  </div>
                                  <div dir="ltr" className="font-mono text-sm font-extrabold text-indigo-950 ltr-num mt-0.5">
                                    {rep.tp3
                                      ? `$${formatPrice(rep.tp3.price)} (${formatSignedPct(rep.tp3.pct)})`
                                      : '—'}
                                  </div>
                                </div>

                                <div className="rounded-lg border border-rose-200 bg-white p-2.5">
                                  <div className="text-[10px] font-extrabold text-rose-900">
                                    مرز خلاف‌جهت (Adverse) · همزاد یکتا N={rep.unique_twins_count}
                                  </div>
                                  <div dir="ltr" className="font-mono text-sm font-extrabold text-rose-950 ltr-num mt-0.5">
                                    {rep.adverse_bound
                                      ? `$${formatPrice(rep.adverse_bound.price)} (${formatSignedPct(
                                          rep.adverse_bound.pct
                                        )})`
                                      : '—'}
                                  </div>
                                </div>
                              </div>

                              {/* Section B: Member Formula Votes Anatomy at Entry */}
                              {rep.member_votes && rep.member_votes.length > 0 && (
                                <div className="rounded-lg border border-slate-200 bg-white p-2.5 space-y-2">
                                  <div className="flex flex-wrap items-center justify-between gap-2">
                                    <span className="font-extrabold text-slate-900">
                                      کالبدشکافی آرای اعضای فرمول در لحظه ورود ({cs?.badge_text || '—'}):
                                    </span>
                                    <span dir="ltr" className="font-mono text-[11px] text-slate-600 ltr-num">
                                      Twins: {rep.up_twins} UP / {rep.down_twins} DOWN ({rep.confidence_pct.toFixed(1)}%)
                                    </span>
                                  </div>
                                  <div className="flex flex-wrap items-center gap-2">
                                    {rep.member_votes.map((mv, mIdx) => (
                                      <div
                                        key={`${mv.chain_id}-${mIdx}`}
                                        className={`rounded-lg border px-2.5 py-1.5 text-[11px] flex items-center gap-1.5 ${
                                          mv.is_aligned
                                            ? 'bg-emerald-50/80 border-emerald-300 text-emerald-950'
                                            : 'bg-rose-50/70 border-rose-300 text-rose-950'
                                        }`}
                                      >
                                        <span className="font-extrabold">
                                          {mv.short_label || mv.name}:
                                        </span>
                                        <span className="font-mono font-extrabold ltr-num">
                                          {mv.predicted_dir} {mv.confidence_pct.toFixed(0)}%
                                        </span>
                                        <span className="font-mono text-[10px] text-slate-500 ltr-num">
                                          ({mv.up_count}U/{mv.down_count}D)
                                        </span>
                                        <span className="text-[10px] font-extrabold">
                                          {mv.is_aligned ? '✓ هم‌سو' : '✕ اقلیت'}
                                        </span>
                                      </div>
                                    ))}
                                  </div>
                                </div>
                              )}

                              {/* Section C: Strike Order Legs Breakdown Table (DUAL_ATM_PULLBACK_V1 + Strategy 4 + Legacy 2-Leg Compatible) */}
                              {rep.legs && rep.legs.length > 0 && (
                                <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
                                  <div className="px-3 py-2 bg-slate-100 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 font-extrabold text-slate-800">
                                    <span>
                                      جدول ریز پله‌های سفارش و استرایک‌های کالشی بیت‌کوین ({rep.legs.length} پله)
                                    </span>
                                    <div className="flex flex-wrap items-center gap-1.5">
                                      <span className="rounded bg-white border border-slate-300 px-2 py-0.5 font-mono text-[10px] ltr-num">
                                        پرشده: ${rep.total_cost_usd.toFixed(2)} | رزرو لیمیت: $
                                        {reservedLimitUsd.toFixed(2)}
                                      </span>
                                      {isDualV1Record ? (
                                        <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 text-[10px] font-extrabold">
                                          🎯 دو پوزیشنی دقیق ({splitFa}) · انقضا ۱۱:۳۰ ET · بدون TP
                                        </span>
                                      ) : isS4Record ? (
                                        <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5 text-[10px] font-extrabold">
                                          استراتژی ۴ · چینش {splitFa}
                                          {rep.waterfall_reallocated ? ' (بازتوزیع آبشاری)' : ''} + خروج Free-Roll
                                        </span>
                                      ) : null}
                                    </div>
                                  </div>
                                  <div className="overflow-x-auto">
                                    <table className="w-full text-[11px] text-right" dir="rtl">
                                      <thead className="bg-slate-50 border-b border-slate-200 font-bold text-slate-700">
                                        <tr>
                                          <th className="px-2.5 py-1.5">نقش پله و تیکر رسمی کالشی</th>
                                          <th className="px-2 py-1.5 text-center">سمت</th>
                                          <th className="px-2 py-1.5 text-center">تعداد (پرشده / درخواستی)</th>
                                          <th className="px-2 py-1.5 text-center">خرید / لیمیت (¢)</th>
                                          <th className="px-2 py-1.5 text-center">Fair Value ¢ (x/N)</th>
                                          <th className="px-2 py-1.5 text-center">Net Edge / EV/$</th>
                                          <th className="px-2 py-1.5 text-center">سرمایه پرشده / رزرو ($)</th>
                                          <th className="px-2 py-1.5 text-center">نحوه خروج</th>
                                          <th className="px-2 py-1.5 text-center">Bid فعلی / خروج</th>
                                          <th className="px-2.5 py-1.5 text-center">وضعیت و PnL پله</th>
                                        </tr>
                                      </thead>
                                      <tbody className="divide-y divide-slate-100">
                                        {rep.legs.map((lg, lIdx) => {
                                          const legClosed =
                                            lg.leg_status === 'TP_HIT' ||
                                            lg.leg_status === 'SETTLED_WIN' ||
                                            lg.leg_status === 'SETTLED_LOSS' ||
                                            lg.leg_status === 'EXPIRED_CANCELED_1130' ||
                                            lg.leg_status === 'CANCELED';
                                          const legPnl = legClosed
                                            ? lg.realized_pnl_usd
                                            : lg.unrealized_pnl_usd;
                                          const frCnt = lg.freeroll_contracts ?? 0;
                                          const rnCnt = lg.runner_contracts ?? 0;
                                          const legResUsd = Number(lg.reserved_limit_cost_usd ?? 0);
                                          const evPct =
                                            lg.ev_per_dollar !== undefined && lg.ev_per_dollar !== null
                                              ? lg.ev_per_dollar * 100
                                              : null;
                                          return (
                                            <tr key={`${lg.ticker}-${lIdx}`}>
                                              <td className="px-2.5 py-1.5">
                                                <div className="flex items-center gap-1.5 flex-wrap">
                                                  <span className="font-extrabold text-slate-900">
                                                    {lg.role_label}
                                                  </span>
                                                  {lg.entry_mode && lg.entry_mode !== 'DRY_RUN' && (
                                                    <span className="rounded bg-slate-200 text-slate-800 px-1.5 py-0.2 font-mono text-[9px] font-bold">
                                                      {lg.entry_mode}
                                                    </span>
                                                  )}
                                                  {renderLegPullbackBadge(lg)}
                                                </div>
                                                <div dir="ltr" className="font-mono text-[10px] text-sky-800 ltr-num">
                                                  {lg.ticker} ({lg.strike_display})
                                                </div>
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono font-extrabold">
                                                <span
                                                  className={`px-1.5 py-0.5 rounded ${
                                                    lg.side === 'YES'
                                                      ? 'bg-emerald-100 text-emerald-900'
                                                      : 'bg-rose-100 text-rose-900'
                                                  }`}
                                                >
                                                  {lg.side}
                                                </span>
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono ltr-num">
                                                <div>
                                                  {lg.requested_contracts !== undefined &&
                                                  lg.filled_contracts !== undefined &&
                                                  lg.requested_contracts !== lg.filled_contracts ? (
                                                    <span>
                                                      <b>{lg.filled_contracts}×</b> /{' '}
                                                      <span className="text-slate-500">
                                                        {lg.requested_contracts}×
                                                      </span>
                                                    </span>
                                                  ) : lg.raw_contracts !== lg.contracts ? (
                                                    <span>
                                                      <span className="text-slate-400">
                                                        {lg.raw_contracts}×
                                                      </span>{' '}
                                                      ➔ <b>{lg.contracts}×</b>
                                                    </span>
                                                  ) : (
                                                    <b>{lg.contracts}×</b>
                                                  )}
                                                </div>
                                                {frCnt > 0 && (
                                                  <div className="flex items-center justify-center gap-1 mt-0.5 text-[9px] font-extrabold">
                                                    <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-1">
                                                      Free-Roll: {frCnt}×
                                                    </span>
                                                    {rnCnt > 0 && (
                                                      <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-1">
                                                        Runner: {rnCnt}×
                                                      </span>
                                                    )}
                                                  </div>
                                                )}
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono font-bold ltr-num">
                                                {lg.entry_price_cents}¢
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono ltr-num">
                                                <b>{lg.fair_cents.toFixed(1)}¢</b>{' '}
                                                <span className="text-slate-500">
                                                  ({lg.win_twins}/{lg.total_twins})
                                                </span>
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono font-bold text-emerald-800 ltr-num">
                                                <div>
                                                  {lg.net_edge_cents >= 0 ? '+' : ''}
                                                  {lg.net_edge_cents.toFixed(1)}¢
                                                </div>
                                                {evPct !== null && (
                                                  <div className="text-[9px] text-indigo-800">
                                                    EV/$: {evPct >= 0 ? '+' : ''}
                                                    {evPct.toFixed(1)}%
                                                  </div>
                                                )}
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono ltr-num">
                                                <div>
                                                  ${lg.fee_dollars.toFixed(2)} /{' '}
                                                  <b>${lg.total_cost_usd.toFixed(2)}</b>
                                                </div>
                                                {legResUsd > 0 && (
                                                  <div className="text-[9px] font-extrabold text-amber-900">
                                                    رزرو: ${legResUsd.toFixed(2)}
                                                  </div>
                                                )}
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono font-bold text-emerald-800 ltr-num">
                                                {lg.auto_tp_cents ? (
                                                  frCnt > 0 ? (
                                                    <span className="text-amber-800">
                                                      {frCnt}× @ {lg.auto_tp_cents}¢
                                                    </span>
                                                  ) : (
                                                    <span className="text-amber-800">
                                                      {lg.auto_tp_cents}¢
                                                    </span>
                                                  )
                                                ) : (
                                                  'بدون TP · تسویه $1.00'
                                                )}
                                              </td>
                                              <td className="px-2 py-1.5 text-center font-mono ltr-num">
                                                {lg.exit_price_cents !== null
                                                  ? `خروج: ${lg.exit_price_cents}¢`
                                                  : lg.current_bid_cents !== null
                                                  ? `Bid: ${lg.current_bid_cents}¢`
                                                  : '—'}
                                              </td>
                                              <td className="px-2.5 py-1.5 text-center font-mono ltr-num">
                                                <span
                                                  className={`font-bold ${
                                                    lg.leg_status === 'FREEROLL_OPEN'
                                                      ? 'text-emerald-800'
                                                      : lg.leg_status === 'RESTING'
                                                      ? 'text-amber-800'
                                                      : lg.leg_status === 'EXPIRED_CANCELED_1130'
                                                      ? 'text-slate-500'
                                                      : ''
                                                  }`}
                                                >
                                                  {lg.leg_status === 'FREEROLL_OPEN'
                                                    ? 'FREE-ROLL ✓ (Runner باز)'
                                                    : lg.leg_status === 'EXPIRED_CANCELED_1130'
                                                    ? 'CANCELED 11:30'
                                                    : lg.leg_status}
                                                </span>
                                                {' · '}
                                                <b
                                                  className={
                                                    (legPnl || 0) >= 0
                                                      ? 'text-emerald-700'
                                                      : 'text-rose-700'
                                                  }
                                                >
                                                  {formatSignedUsd(legPnl)}
                                                </b>
                                              </td>
                                            </tr>
                                          );
                                        })}
                                      </tbody>
                                    </table>
                                  </div>
                                </div>
                              )}

                              {/* Section D: Timestamped Bot Decision Audit Log */}
                              <div className="rounded-lg border border-slate-200 bg-white p-2.5 space-y-1">
                                <div className="font-extrabold text-slate-800 flex items-center gap-1.5">
                                  {rep.status.startsWith('SKIPPED') ||
                                  rep.status.startsWith('WAITING') ||
                                  rep.status === 'MARKET_DATA_UNAVAILABLE' ? (
                                    <ShieldAlert className="h-3.5 w-3.5 text-amber-600" />
                                  ) : (
                                    <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                                  )}
                                  <span>لاگ تصمیم‌گیری و چرخه عمر پوزیشن:</span>
                                </div>
                                {(rep.decision_log || []).map((line, idx) => (
                                  <div key={idx} className="text-[11px] text-slate-700 leading-relaxed">
                                    • {line}
                                  </div>
                                ))}
                              </div>
                            </div>
                          </td>
                        </tr>
                      )}
                    </React.Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CollapsibleBox>
    </div>
  );
};

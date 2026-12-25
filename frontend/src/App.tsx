import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { X } from 'lucide-react';
import { api } from './api';
import { AutoRunTab } from './components/AutoRunTab';
import { CollapsibleProvider } from './components/CollapsibleBox';
import { DailyReportTab } from './components/DailyReportTab';
import { HeaderBar } from './components/HeaderBar';
import { ManualDayTab } from './components/ManualDayTab';
import { PriorityFormulaPanel } from './components/PriorityFormulaPanel';
import { PriorityOptimizerTab } from './components/PriorityOptimizerTab';
import { ProfileSettingsModal } from './components/ProfileSettingsModal';
import { StickyTargetNavBar } from './components/StickyTargetNavBar';
import { WeeklyScheduleTab } from './components/WeeklyScheduleTab';
import {
  ActiveTab,
  AutoPilotExecutionMode,
  AutoRunResponse,
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  DatasetAudit,
  DatasetProfile,
  KalshiScalingMode,
  ManualDayResponse,
  ManualFilterInput,
  PriorityChain,
  TimeframeMode,
  WeeklyScheduleResponse,
} from './types';

interface WorkingChainDraft {
  chainId: string;
  steps: ChainStep[];
  order_mode: 'priority' | 'largest_freq';
}

export const App: React.FC = () => {
  const [timeframe, setTimeframe] = useState<TimeframeMode>(() => {
    try {
      const qTf = new URLSearchParams(window.location.search).get('tf');
      if (qTf === 'weekly' || qTf === 'daily') return qTf;
    } catch {
      // ignore
    }
    return 'daily';
  });
  const [activeTab, setActiveTabState] = useState<ActiveTab>(() => {
    try {
      const qTab = new URLSearchParams(window.location.search).get('tab');
      if (
        qTab === 'manual' ||
        qTab === 'auto' ||
        qTab === 'weekly' ||
        qTab === 'optimizer' ||
        qTab === 'daily_report'
      ) {
        return qTab;
      }
      const saved = window.localStorage.getItem('btc_filter_priority_active_tab');
      if (
        saved === 'manual' ||
        saved === 'auto' ||
        saved === 'weekly' ||
        saved === 'optimizer' ||
        saved === 'daily_report'
      ) {
        return saved;
      }
    } catch {
      // ignore
    }
    return 'manual';
  });
  const setActiveTab = useCallback((nextTab: ActiveTab) => {
    setActiveTabState(nextTab);
    try {
      window.localStorage.setItem('btc_filter_priority_active_tab', nextTab);
    } catch {
      // ignore
    }
  }, []);
  const [allColumns, setAllColumns] = useState<ColumnSchemaItem[]>([]);

  const [profiles, setProfiles] = useState<DatasetProfile[]>([]);
  const [activeProfileId, setActiveProfileId] = useState<string>('btc');
  const [audit, setAudit] = useState<DatasetAudit | null>(null);
  const [hasServiceAccountEnv, setHasServiceAccountEnv] = useState<boolean>(false);

  // Header switch: شمول تاریخ خودِ روز / هفته (controls Manual grid pool; Auto, Weekly & Kalshi Targets are always leak-safe Date < Target)
  const [includeToday, setIncludeToday] = useState<boolean>(false);
  const [targetDate, setTargetDate] = useState<string>('2026-12-13');

  // Shared Kalshi 17:00 ET Barbell Target & Strike Ladder controls (instant 0ms sync across Sticky Bar, Auto, Manual & Export)
  const [customBasePrice, setCustomBasePrice] = useState<number | null>(null);
  const [kalshiScalingMode, setKalshiScalingMode] = useState<KalshiScalingMode>('pct');
  const [kalshiStrikeStep, setKalshiStrikeStep] = useState<number>(250);
  const [userLockedStrikeStep, setUserLockedStrikeStep] = useState<boolean>(false);

  const handleChangeStrikeStep = useCallback(
    (nextStep: number) => {
      const tfDefault = timeframe === 'weekly' ? 500 : 250;
      setKalshiStrikeStep(nextStep);
      setUserLockedStrikeStep(Math.abs(nextStep - tfDefault) > 1e-6);
    },
    [timeframe]
  );

  // Tab 1: فیلتر دستی و Excel AutoFilter states
  const [dayFilter, setDayFilter] = useState<string>('TARGET_DAY');
  const [dateSearch, setDateSearch] = useState<string>('');
  const [manualFilters, setManualFilters] = useState<ManualFilterInput[]>([]);
  const [extraCols, setExtraCols] = useState<string[]>([]);
  const [fullColumns, setFullColumns] = useState<boolean>(false);
  const [page, setPage] = useState<number>(1);
  const [manualData, setManualData] = useState<ManualDayResponse | null>(null);

  // Priority Chains, Empirical Column Defaults & Live Working Draft states
  const [chainsByTf, setChainsByTf] = useState<Record<TimeframeMode, PriorityChain[]>>({
    daily: [],
    weekly: [],
  });
  const [colDefaultsByTf, setColDefaultsByTf] = useState<
    Record<TimeframeMode, Record<string, ColumnDefaultTolerance>>
  >({
    daily: {},
    weekly: {},
  });
  const [activeChainIdByTf, setActiveChainIdByTf] = useState<Record<TimeframeMode, string>>({
    daily: 'btc-daily-multi-1y',
    weekly: 'btc-weekly-outer5-tp1',
  });
  const [chains, setChains] = useState<PriorityChain[]>([]);
  const [activeChainId, setActiveChainId] = useState<string>('btc-daily-multi-1y');
  const [workingDraft, setWorkingDraft] = useState<WorkingChainDraft | null>(null);
  const [minSamples, setMinSamples] = useState<number>(5);
  const [autoData, setAutoData] = useState<AutoRunResponse | null>(null);

  const [weeklyWindow, setWeeklyWindow] = useState<string>('1m');
  const [includePending52, setIncludePending52] = useState<boolean>(true);
  const [weeklyData, setWeeklyData] = useState<WeeklyScheduleResponse | null>(null);

  // Sync / Upload / Settings / AutoPilot Header Badge / 7D 17:00 NY Price Sync states
  const [isSyncing, setIsSyncing] = useState(false);
  const [isSyncingPrices, setIsSyncingPrices] = useState(false);
  const [priceSyncStatus, setPriceSyncStatus] = useState<import('./types').PriceSyncStatus | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [authEnabled, setAuthEnabled] = useState(false);
  const [autoPilotBadge, setAutoPilotBadge] = useState<{
    enabled: boolean;
    executionMode: AutoPilotExecutionMode;
    openPositionsCount: number;
  }>({
    enabled: false,
    executionMode: 'DRY_RUN',
    openPositionsCount: 0,
  });
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  const handleLogout = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // ignore network error and reload to lock screen
    }
    window.location.replace('/');
  }, []);

  const notify = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    setTimeout(() => {
      setToast((prev) => (prev?.msg === msg ? null : prev));
    }, 5000);
  }, []);

  const handleSelectTargetDate = useCallback((nextDate: string) => {
    setPage(1);
    setCustomBasePrice(null);
    setTargetDate(nextDate);
  }, []);

  const handleSwitchTimeframe = useCallback(
    async (nextTf: TimeframeMode, explicitTargetDate?: string) => {
      if (nextTf === timeframe) {
        if (explicitTargetDate) {
          handleSelectTargetDate(explicitTargetDate);
        }
        return;
      }
      if (nextTf === 'weekly' && audit && (audit.weekly_rows ?? 0) === 0) {
        notify('این دیتاست ردیف WEEKLY ندارد؛ ابتدا دیتاست کامل روزانه+هفتگی را انتخاب کنید.', true);
        return;
      }
      try {
        let tfChains = chainsByTf[nextTf];
        let tfActiveId = activeChainIdByTf[nextTf];
        if (!tfChains || tfChains.length === 0) {
          const chainRes = await api.getPriorityChains(nextTf);
          tfChains = chainRes.chains;
          tfActiveId = chainRes.active_chain_id;
          setChainsByTf((prev) => ({ ...prev, [nextTf]: tfChains }));
          setActiveChainIdByTf((prev) => ({ ...prev, [nextTf]: tfActiveId }));
          if (chainRes.column_defaults) {
            setColDefaultsByTf((prev) => ({
              ...prev,
              [nextTf]: chainRes.column_defaults || {},
            }));
          }
        }
        const tfActiveChain = tfChains.find((c) => c.id === tfActiveId) || tfChains[0] || null;
        const nextTarget =
          explicitTargetDate ||
          (nextTf === 'weekly'
            ? audit?.weekly_first_pending_date ||
              audit?.weekly_last_settled_date ||
              audit?.weekly_max_date ||
              '2026-12-20'
            : audit?.last_settled_date || audit?.max_date || '2026-12-13');

        setWorkingDraft(null);
        setTimeframe(nextTf);
        setChains(tfChains);
        setActiveChainId(tfActiveId);
        setMinSamples(tfActiveChain?.min_samples ?? (nextTf === 'weekly' ? 4 : 5));
        setCustomBasePrice(null);
        setManualFilters([]);
        setIncludeToday(false);
        setPage(1);
        setDayFilter(nextTf === 'weekly' ? 'ALL' : 'TARGET_DAY');
        if (!userLockedStrikeStep) {
          setKalshiStrikeStep(nextTf === 'weekly' ? 500 : 250);
        }
        setWeeklyWindow((prev) => {
          if (nextTf === 'weekly' && prev === '1m') return '3m';
          if (nextTf === 'daily' && prev === '2y') return '1m';
          return prev;
        });
        setTargetDate(nextTarget);
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در تغییر افق زمانی', true);
      }
    },
    [
      timeframe,
      audit,
      chainsByTf,
      activeChainIdByTf,
      userLockedStrikeStep,
      handleSelectTargetDate,
      notify,
    ]
  );

  const refreshAutoPilotHeaderBadge = useCallback(async () => {
    try {
      const st = await api.getAutoPilotStatus();
      setAutoPilotBadge({
        enabled: Boolean(st.config?.enabled),
        executionMode: st.config?.execution_mode || 'DRY_RUN',
        openPositionsCount: Number(st.open_positions_count || 0),
      });
    } catch {
      // ignore background badge refresh error
    }
  }, []);

  const loadInitial = useCallback(async () => {
    try {
      const [schemaRes, profRes, dailyChainRes, weeklyChainRes, authRes, apStatusRes] =
        await Promise.all([
          api.getSchema(),
          api.getProfiles(),
          api.getPriorityChains('daily'),
          api.getPriorityChains('weekly'),
          api.getAuthStatus().catch(() => ({ auth_enabled: false, authenticated: true })),
          api.getAutoPilotStatus().catch(() => null),
        ]);
      const urlParams = new URLSearchParams(window.location.search);
      const qTf: TimeframeMode = urlParams.get('tf') === 'weekly' ? 'weekly' : 'daily';
      const qDate = (urlParams.get('date') || '').trim();
      const qChain = (urlParams.get('chain') || '').trim();

      setAuthEnabled(Boolean(authRes.auth_enabled));
      if (apStatusRes) {
        setAutoPilotBadge({
          enabled: Boolean(apStatusRes.config?.enabled),
          executionMode: apStatusRes.config?.execution_mode || 'DRY_RUN',
          openPositionsCount: Number(apStatusRes.open_positions_count || 0),
        });
        if (apStatusRes.price_sync) {
          setPriceSyncStatus(apStatusRes.price_sync);
        }
      }
      setAllColumns(schemaRes.columns);
      setProfiles(profRes.profiles);
      setActiveProfileId(profRes.active_profile_id);
      setHasServiceAccountEnv(profRes.has_service_account_env);
      if (profRes.active_audit) {
        setAudit(profRes.active_audit);
      }

      const effDailyActiveId =
        qTf === 'daily' && qChain && dailyChainRes.chains.some((c) => c.id === qChain)
          ? qChain
          : dailyChainRes.active_chain_id;
      const effWeeklyActiveId =
        qTf === 'weekly' && qChain && weeklyChainRes.chains.some((c) => c.id === qChain)
          ? qChain
          : weeklyChainRes.active_chain_id;

      setChainsByTf({
        daily: dailyChainRes.chains,
        weekly: weeklyChainRes.chains,
      });
      setColDefaultsByTf({
        daily: dailyChainRes.column_defaults || {},
        weekly: weeklyChainRes.column_defaults || {},
      });
      setActiveChainIdByTf({
        daily: effDailyActiveId,
        weekly: effWeeklyActiveId,
      });

      if (qTf === 'weekly') {
        const chosenW =
          weeklyChainRes.chains.find((c) => c.id === effWeeklyActiveId) || weeklyChainRes.active_chain;
        setTimeframe('weekly');
        setChains(weeklyChainRes.chains);
        setActiveChainId(effWeeklyActiveId);
        setWorkingDraft(null);
        setMinSamples(chosenW?.min_samples ?? 4);
        setDayFilter('ALL');
        setKalshiStrikeStep(500);
        setWeeklyWindow('3m');
        setTargetDate(
          qDate ||
            profRes.active_audit?.weekly_first_pending_date ||
            profRes.active_audit?.weekly_last_settled_date ||
            '2026-12-20'
        );
      } else {
        const chosenD =
          dailyChainRes.chains.find((c) => c.id === effDailyActiveId) || dailyChainRes.active_chain;
        setTimeframe('daily');
        setChains(dailyChainRes.chains);
        setActiveChainId(effDailyActiveId);
        setWorkingDraft(null);
        setMinSamples(chosenD?.min_samples ?? 5);
        setTargetDate(
          qDate ||
            profRes.active_audit?.last_settled_date ||
            profRes.active_audit?.max_date ||
            '2026-12-13'
        );
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در راه‌اندازی اولیه', true);
    }
  }, [notify]);

  useEffect(() => {
    loadInitial();
  }, [loadInitial]);

  const activeChain = chains.find((c) => c.id === activeChainId) || chains[0] || null;

  // Fallback starter steps when user selects an empty discovery slot before saving into it
  const starterBuiltinSteps = useMemo(() => {
    const base = chains.find((c) => c.locked_builtin && !c.is_ensemble) || chains[0];
    return base?.steps || [];
  }, [chains]);

  const effectiveSteps = useMemo<ChainStep[]>(() => {
    if (!activeChain || activeChain.is_ensemble) return [];
    if (workingDraft && workingDraft.chainId === activeChain.id) {
      return workingDraft.steps;
    }
    if (activeChain.is_empty && (!activeChain.steps || activeChain.steps.length === 0)) {
      return starterBuiltinSteps;
    }
    return activeChain.steps || [];
  }, [activeChain, workingDraft, starterBuiltinSteps]);

  const effectiveOrderMode = useMemo<'priority' | 'largest_freq'>(() => {
    if (workingDraft && activeChain && workingDraft.chainId === activeChain.id) {
      return workingDraft.order_mode;
    }
    return activeChain?.order_mode || 'priority';
  }, [activeChain, workingDraft]);

  const effectiveActiveChain = useMemo<PriorityChain | null>(() => {
    if (!activeChain) return null;
    if (activeChain.is_ensemble) return activeChain;
    return {
      ...activeChain,
      steps: effectiveSteps,
      order_mode: effectiveOrderMode,
      min_samples: minSamples,
    };
  }, [activeChain, effectiveSteps, effectiveOrderMode, minSamples]);

  // Always keep Live Auto-Narrowing fresh for Sticky Target Bar, Ensemble Anatomy & Auto Tab (~1-2ms query)
  const refreshAuto = useCallback(async () => {
    if (!activeProfileId || chains.length === 0) return;
    try {
      const isEns = Boolean(activeChain?.is_ensemble);
      const hasDraft = Boolean(
        !isEns && workingDraft && activeChain && workingDraft.chainId === activeChain.id
      );
      const res = await api.runAutoNarrowing({
        profile_id: activeProfileId,
        chain_id: activeChain?.id,
        timeframe,
        target_date: targetDate,
        include_today: false,
        steps: hasDraft ? effectiveSteps : undefined,
        order_mode: hasDraft ? effectiveOrderMode : undefined,
        min_samples: hasDraft ? minSamples : undefined,
        use_consensus: false,
      });
      setAutoData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای خودکار هدف', true);
    }
  }, [
    activeProfileId,
    activeChain,
    workingDraft,
    effectiveSteps,
    effectiveOrderMode,
    minSamples,
    timeframe,
    targetDate,
    chains,
    notify,
  ]);

  useEffect(() => {
    refreshAuto();
  }, [refreshAuto]);

  // Always keep Live Win/Loss Scorecard & Weekly Schedule synced (~5-10ms query)
  const refreshWeekly = useCallback(async () => {
    if (!activeProfileId || chains.length === 0) return;
    try {
      const isEns = Boolean(activeChain?.is_ensemble);
      const hasDraft = Boolean(
        !isEns && workingDraft && activeChain && workingDraft.chainId === activeChain.id
      );
      const res = await api.getWeeklySchedule({
        profile_id: activeProfileId,
        chain_id: activeChain?.id,
        timeframe,
        window: weeklyWindow,
        include_pending_52: includePending52,
        steps: hasDraft ? effectiveSteps : undefined,
        order_mode: hasDraft ? effectiveOrderMode : undefined,
        min_samples: hasDraft ? minSamples : undefined,
        use_consensus: false,
        scaling_mode: kalshiScalingMode,
      });
      setWeeklyData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در محاسبه کارنامه توافق', true);
    }
  }, [
    activeProfileId,
    activeChain,
    workingDraft,
    effectiveSteps,
    effectiveOrderMode,
    minSamples,
    timeframe,
    weeklyWindow,
    chains,
    includePending52,
    kalshiScalingMode,
    notify,
  ]);

  useEffect(() => {
    refreshWeekly();
  }, [refreshWeekly]);

  // Refresh Manual Query whenever activeTab is manual (or filters/target/timeframe change)
  const refreshManual = useCallback(async () => {
    if (!activeProfileId) return;
    try {
      const res = await api.queryManualDay({
        profile_id: activeProfileId,
        timeframe,
        target_date: targetDate,
        day_filter: dayFilter,
        include_today: includeToday,
        filters: manualFilters,
        date_search: dateSearch,
        page,
        page_size: 20,
        full_columns: fullColumns,
        extra_dropdown_cols: extraCols,
      });
      setManualData(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای فیلتر دستی اکسل', true);
    }
  }, [
    activeProfileId,
    timeframe,
    targetDate,
    dayFilter,
    includeToday,
    manualFilters,
    dateSearch,
    page,
    fullColumns,
    extraCols,
    notify,
  ]);

  useEffect(() => {
    if (activeTab === 'manual') {
      refreshManual();
    }
  }, [activeTab, refreshManual]);

  // Copy applied steps of the active Priority Chain on Target Day/Week T directly into Manual Excel AutoFilters!
  const handleCopyChainToManualFilters = useCallback(() => {
    if (!autoData || activeChain?.is_ensemble || autoData.is_ensemble) return;
    const appliedSteps = autoData.steps.filter((s) => s.status === 'APPLIED');
    let nextDayFilter = 'ALL';
    const nextFilters: ManualFilterInput[] = [];
    const nextExtras = new Set<string>(extraCols);

    for (const st of appliedSteps) {
      if (st.col_key === 'DAY' && timeframe === 'daily') {
        nextDayFilter = 'TARGET_DAY';
        continue;
      }
      if (st.tolerance > 0) {
        nextFilters.push({
          col_key: st.col_key,
          mode: 'range',
          values: [],
          tolerance: st.tolerance,
          enabled: true,
        });
      } else {
        const rawTargetVal = autoData.target_row.cells[st.col_key] || st.applied_value;
        if (rawTargetVal) {
          nextFilters.push({
            col_key: st.col_key,
            mode: 'categorical',
            values: [rawTargetVal],
            lock_target: true,
            enabled: true,
          });
        }
      }
      nextExtras.add(st.col_key);
    }

    setDayFilter(nextDayFilter);
    setExtraCols(Array.from(nextExtras));
    setManualFilters(nextFilters);
    setIncludeToday(false);
    setPage(1);
    setActiveTab('manual');
    notify(
      `${appliedSteps.length} پله اعمال‌شده ${timeframe === 'weekly' ? 'هفته' : 'روز'} ${autoData.target_date} (${autoData.up_count}U/${autoData.down_count}D) به پنل فیلتر دستی AutoFilter منتقل شد.`
    );
  }, [autoData, activeChain?.is_ensemble, extraCols, timeframe, notify]);

  const handleSyncBitcoinPrices = async () => {
    setIsSyncingPrices(true);
    try {
      const res = await api.syncBitcoinPrices();
      if (res.price_sync) {
        setPriceSyncStatus(res.price_sync);
      }
      if (res.dataset) {
        setAudit(res.dataset);
      }
      refreshManual();
      refreshAuto();
      refreshWeekly();
      if (!res.ok && res.error) {
        notify(`خطا در همگام‌سازی کندل ۱۷:۰۰ بیت‌کوین: ${res.error}`, true);
      } else if (res.daily_settled_count > 0 || res.weekly_settled_count > 0) {
        notify(
          `تسویه کندل‌های ۱۷:۰۰ بیت‌کوین کامل شد: ${res.daily_settled_count} روز و ${res.weekly_settled_count} هفته (تا ${res.last_settled_date}).`
        );
      } else {
        notify(
          `کندل‌های ۱۷:۰۰ بیت‌کوین تا ${res.last_settled_date || '—'} کاملاً تسویه و به‌روز هستند.`
        );
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در تسویه کندل‌های ۱۷:۰۰ بیت‌کوین', true);
    } finally {
      setIsSyncingPrices(false);
    }
  };

  const handleSync = async () => {
    setIsSyncing(true);
    try {
      const res = await api.syncDataset(activeProfileId);
      setAudit(res.audit);
      notify(res.message);
      refreshManual();
      refreshAuto();
      refreshWeekly();
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در به‌روزرسانی از شیت‌ها', true);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setIsUploading(true);
    try {
      const res = await api.uploadDataset(activeProfileId, file);
      setAudit(res.audit);
      if (timeframe === 'weekly' && (res.audit.weekly_rows ?? 0) === 0) {
        await handleSwitchTimeframe('daily', res.audit.last_settled_date || res.audit.max_date);
      } else if (timeframe === 'weekly') {
        if (res.audit.weekly_first_pending_date || res.audit.weekly_last_settled_date) {
          handleSelectTargetDate(
            res.audit.weekly_first_pending_date || res.audit.weekly_last_settled_date || targetDate
          );
        }
      } else if (res.audit.last_settled_date) {
        handleSelectTargetDate(res.audit.last_settled_date);
      }
      notify(res.message);
      refreshManual();
      refreshAuto();
      refreshWeekly();
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در آپلود فایل اکسل', true);
    } finally {
      setIsUploading(false);
    }
  };

  const handleSaveChain = useCallback(
    async (payload: {
      chain_id?: string;
      name?: string;
      method_badge?: string;
      order_mode?: 'priority' | 'largest_freq';
      min_samples?: number;
      max_cap?: number | null;
      steps?: ChainStep[];
      reset_defaults?: boolean;
      delete_chain_id?: string;
    }) => {
      try {
        const res = await api.savePriorityChain({ ...payload, timeframe });
        setWorkingDraft(null);
        setChainsByTf((prev) => ({ ...prev, [timeframe]: res.chains }));
        setActiveChainIdByTf((prev) => ({ ...prev, [timeframe]: res.active_chain_id }));
        if (res.column_defaults) {
          setColDefaultsByTf((prev) => ({
            ...prev,
            [timeframe]: res.column_defaults || prev[timeframe],
          }));
        }
        setChains(res.chains);
        setActiveChainId(res.active_chain_id);
        setMinSamples(res.active_chain?.min_samples ?? (timeframe === 'weekly' ? 4 : 5));
      } catch (err: unknown) {
        notify(err instanceof Error ? err.message : 'خطا در ذخیره فرمول اولویت', true);
        throw err;
      }
    },
    [timeframe, notify]
  );

  const handleUpdateWorkingChain = useCallback(
    async (patch: {
      steps?: ChainStep[];
      min_samples?: number;
      order_mode?: 'priority' | 'largest_freq';
    }) => {
      if (!activeChain || activeChain.is_ensemble) return;
      const nextSteps = patch.steps ?? effectiveSteps;
      const nextOrderMode = patch.order_mode ?? effectiveOrderMode;
      const nextMinSamples = patch.min_samples ?? minSamples;

      if (patch.min_samples !== undefined) {
        setMinSamples(patch.min_samples);
      }

      // Locked built-in formulas (and empty discovery placeholders prior to explicit slot save)
      // update live in memory without mutating protected built-ins on disk
      if (activeChain.locked_builtin || activeChain.is_empty) {
        setWorkingDraft({
          chainId: activeChain.id,
          steps: nextSteps,
          order_mode: nextOrderMode,
        });
        return;
      }

      // Populated discovery slots & custom formulas persist directly to /app/data/priority_chains.json
      await handleSaveChain({
        chain_id: activeChain.id,
        name: activeChain.name,
        method_badge: activeChain.method_badge,
        order_mode: nextOrderMode,
        min_samples: nextMinSamples,
        max_cap: activeChain.max_cap ?? null,
        steps: nextSteps,
      });
    },
    [activeChain, effectiveSteps, effectiveOrderMode, minSamples, handleSaveChain]
  );

  const handleDownloadXlsx = async () => {
    setIsDownloading(true);
    try {
      await api.downloadXlsx({
        profile_id: activeProfileId,
        chain_id: activeChain?.is_ensemble ? activeChain.id : undefined,
        timeframe,
        filters: manualFilters,
        target_date: targetDate,
        walk_forward: !includeToday,
        daily_only: timeframe === 'daily',
        day_filter: dayFilter,
        custom_base_price: customBasePrice,
        scaling_mode: kalshiScalingMode,
        strike_step: kalshiStrikeStep,
      });
      notify('خروجی اکسل ۴شیته (.xlsx شامل شیت Kalshi_Targets_Strikes) با موفقیت دانلود شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دانلود اکسل', true);
    } finally {
      setIsDownloading(false);
    }
  };

  const activeProfile = profiles.find((p) => p.id === activeProfileId) || null;
  const isLockedDraftModified = Boolean(
    activeChain?.locked_builtin &&
      !activeChain?.is_ensemble &&
      workingDraft &&
      workingDraft.chainId === activeChain.id
  );

  return (
    <CollapsibleProvider>
      <div dir="rtl" className="min-h-[100dvh] flex flex-col bg-[#F8FAFC] text-slate-900">
        {toast && (
          <div
            className={`fixed bottom-4 left-4 z-50 max-w-md px-3.5 py-2.5 rounded-lg border shadow-lg text-xs font-bold flex items-center justify-between gap-3 ${
              toast.isError
                ? 'bg-rose-50 border-rose-300 text-rose-800'
                : 'bg-white border-sky-300 text-slate-800'
            }`}
          >
            <span>{toast.msg}</span>
            <button
              type="button"
              onClick={() => setToast(null)}
              className="text-slate-400 hover:text-slate-700"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <HeaderBar
          timeframe={timeframe}
          onChangeTimeframe={(tf) => handleSwitchTimeframe(tf)}
          activeTab={activeTab}
          onChangeTab={(nextTab) => {
            setActiveTab(nextTab);
            refreshAutoPilotHeaderBadge();
          }}
          includeToday={includeToday}
          onToggleIncludeToday={() => {
            setPage(1);
            setIncludeToday((v) => !v);
          }}
          onSync={handleSync}
          isSyncing={isSyncing}
          onUploadFile={handleUploadFile}
          isUploading={isUploading}
          onOpenSettings={() => setSettingsOpen(true)}
          activeProfile={activeProfile}
          audit={audit}
          activeChain={effectiveActiveChain}
          authEnabled={authEnabled}
          onLogout={handleLogout}
          autoPilotEnabled={autoPilotBadge.enabled}
          autoPilotMode={autoPilotBadge.executionMode}
          openReportsCount={autoPilotBadge.openPositionsCount}
          onSyncPrices={handleSyncBitcoinPrices}
          isSyncingPrices={isSyncingPrices}
          priceSyncStatus={priceSyncStatus}
        />

        <main className="flex-1 max-w-[1640px] mx-auto w-full px-4 py-3 flex flex-col gap-3">
          {/* 1. Win/Loss Scorecard + Ordered Priority Column Chain Panel */}
          <PriorityFormulaPanel
            timeframe={timeframe}
            allColumns={allColumns}
            columnDefaults={colDefaultsByTf[timeframe]}
            chains={chains}
            activeChain={activeChain}
            workingSteps={effectiveSteps}
            workingOrderMode={effectiveOrderMode}
            isLockedDraftModified={isLockedDraftModified}
            onRevertLockedDraft={() => {
              setWorkingDraft(null);
              setMinSamples(activeChain?.min_samples ?? (timeframe === 'weekly' ? 4 : 5));
            }}
            liveAuto={autoData}
            formulaConsensus={autoData?.formula_consensus}
            scorecardWindow={weeklyWindow}
            onChangeScorecardWindow={setWeeklyWindow}
            scorecardData={weeklyData}
            minSamples={minSamples}
            onChangeMinSamples={setMinSamples}
            onUpdateWorkingChain={handleUpdateWorkingChain}
            onSaveChain={handleSaveChain}
            onCopyChainToManualFilters={handleCopyChainToManualFilters}
            onOpenWeeklyTab={() => setActiveTab('weekly')}
            onNotify={notify}
          />

          {/* 2. Sticky Target Day & Week Navigation + Live Signal, Consensus & TP2 17:00 Strip */}
          <StickyTargetNavBar
            timeframe={timeframe}
            audit={audit}
            targetDate={targetDate}
            onChangeTargetDate={handleSelectTargetDate}
            liveAuto={autoData}
            activeChainId={activeChain?.id}
            onSelectChainId={(cid) => {
              handleSaveChain({ chain_id: cid }).catch(() => {});
            }}
            customBasePrice={customBasePrice}
            onChangeCustomBasePrice={setCustomBasePrice}
            scalingMode={kalshiScalingMode}
            strikeStep={kalshiStrikeStep}
          />

          {/* 3. Active Mode Content */}
          {activeTab === 'manual' && (
            <ManualDayTab
              profileId={activeProfileId}
              timeframe={timeframe}
              onSwitchTimeframe={handleSwitchTimeframe}
              allColumns={allColumns}
              targetDate={targetDate}
              onChangeTargetDate={handleSelectTargetDate}
              dayFilter={dayFilter}
              onChangeDayFilter={setDayFilter}
              includeToday={includeToday}
              dateSearch={dateSearch}
              onChangeDateSearch={setDateSearch}
              filters={manualFilters}
              onChangeFilters={setManualFilters}
              extraCols={extraCols}
              onChangeExtraCols={setExtraCols}
              fullColumns={fullColumns}
              onSetFullColumns={setFullColumns}
              page={page}
              onChangePage={setPage}
              data={manualData}
              onCopyPriorityChainToManual={handleCopyChainToManualFilters}
              onDownloadXlsx={handleDownloadXlsx}
              isDownloading={isDownloading}
              onNotify={(m) => notify(m)}
              customBasePrice={customBasePrice}
              onChangeCustomBasePrice={setCustomBasePrice}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={handleChangeStrikeStep}
            />
          )}

          {activeTab === 'auto' && (
            <AutoRunTab
              timeframe={timeframe}
              onSwitchTimeframe={handleSwitchTimeframe}
              activeChainId={activeChain?.id}
              targetDate={targetDate}
              onChangeTargetDate={handleSelectTargetDate}
              data={autoData}
              onCopyToManualFilters={handleCopyChainToManualFilters}
              customBasePrice={customBasePrice}
              onChangeCustomBasePrice={setCustomBasePrice}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={handleChangeStrikeStep}
            />
          )}

          {activeTab === 'weekly' && (
            <WeeklyScheduleTab
              profileId={activeProfileId}
              timeframe={timeframe}
              onSwitchTimeframe={handleSwitchTimeframe}
              windowRange={weeklyWindow}
              onChangeWindowRange={setWeeklyWindow}
              includePending52={includePending52}
              onTogglePending52={() => setIncludePending52((v) => !v)}
              minSamples={minSamples}
              activeChain={effectiveActiveChain}
              data={weeklyData}
              onJumpToManualWithDay={(d) => {
                handleSelectTargetDate(d);
                setActiveTab('manual');
              }}
              scalingMode={kalshiScalingMode}
              onChangeScalingMode={setKalshiScalingMode}
              strikeStep={kalshiStrikeStep}
              onChangeStrikeStep={handleChangeStrikeStep}
            />
          )}

          {activeTab === 'optimizer' && (
            <PriorityOptimizerTab
              profileId={activeProfileId}
              timeframe={timeframe}
              targetDate={targetDate}
              allColumns={allColumns}
              activeChain={activeChain}
              chains={chains}
              onSaveChain={handleSaveChain}
              onNotify={notify}
            />
          )}

          {activeTab === 'daily_report' && (
            <DailyReportTab
              dailyChains={chainsByTf.daily}
              weeklyChains={chainsByTf.weekly}
              onAutoPilotStateChange={setAutoPilotBadge}
              onPriceSyncComplete={(ds, pst) => {
                if (ds) setAudit(ds);
                if (pst) setPriceSyncStatus(pst);
                refreshManual();
                refreshAuto();
                refreshWeekly();
              }}
              onJumpToTargetDate={async (tf, d) => {
                await handleSwitchTimeframe(tf, d);
                setActiveTab('auto');
              }}
              onNotify={notify}
            />
          )}
        </main>

        <ProfileSettingsModal
          isOpen={settingsOpen}
          onClose={() => setSettingsOpen(false)}
          profiles={profiles}
          activeProfileId={activeProfileId}
          hasServiceAccountEnv={hasServiceAccountEnv}
          onSwitchProfile={async (id) => {
            const res = await api.activateProfile(id);
            setWorkingDraft(null);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setManualFilters([]);
            setCustomBasePrice(null);
            if (res.active_audit) {
              setAudit(res.active_audit);
              if (timeframe === 'weekly' && (res.active_audit.weekly_rows ?? 0) === 0) {
                await handleSwitchTimeframe(
                  'daily',
                  res.active_audit.last_settled_date || res.active_audit.max_date
                );
              } else if (timeframe === 'weekly') {
                setTargetDate(
                  res.active_audit.weekly_first_pending_date ||
                    res.active_audit.weekly_last_settled_date ||
                    res.active_audit.weekly_max_date ||
                    '2026-12-18'
                );
              } else {
                setTargetDate(res.active_audit.last_settled_date || res.active_audit.max_date);
              }
            }
          }}
          onCreateProfile={async (p) => {
            const res = await api.createProfile(p);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setCustomBasePrice(null);
            await loadInitial();
            if (res.sync_error) notify(res.sync_error, true);
            else notify(`پروفایل ${res.profile.name} اضافه شد.`);
          }}
          onDeleteProfile={async (id) => {
            const res = await api.deleteProfile(id);
            setProfiles(res.profiles);
            setActiveProfileId(res.active_profile_id);
            setCustomBasePrice(null);
            await loadInitial();
          }}
        />
      </div>
    </CollapsibleProvider>
  );
};

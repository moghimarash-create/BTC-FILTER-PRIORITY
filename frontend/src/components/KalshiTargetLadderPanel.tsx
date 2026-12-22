import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  BookOpen,
  Briefcase,
  Calculator,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Crosshair,
  ExternalLink,
  KeyRound,
  Radio,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
  TrendingDown,
  TrendingUp,
  XCircle,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import {
  KalshiBasePriceSource,
  KalshiBoardTab,
  KalshiConsensusSizing,
  KalshiEdgeSide,
  KalshiExecutionMode,
  KalshiLiveMarketRow,
  KalshiLiveMarketsResponse,
  KalshiOrderbookResponse,
  KalshiPortfolioResponse,
  KalshiScalingMode,
  KalshiStatusResponse,
  KalshiStrikeRow,
  KalshiTargetLevel,
  KalshiTargetsPayload,
  ManualFilterInput,
  TimeframeMode,
} from '../types';
import {
  computeConsensusScaledStrikeSizing,
  computeKalshiFeeAdjustedMetrics,
  recomputeKalshiEmpiricalView,
} from '../utils/kalshiEngine';
import { CollapsibleBox, useCollapsibleGlobal } from './CollapsibleBox';
import { KalshiAccountModal } from './KalshiAccountModal';
import {
  BarbellLegDraft,
  KalshiOrderConfirmModal,
  OrderModalDraft,
} from './KalshiOrderConfirmModal';
import { formatPrice } from './TableBadges';

interface Props {
  kalshi: KalshiTargetsPayload | null | undefined;
  profileId?: string;
  chainId?: string;
  timeframe?: TimeframeMode;
  onSwitchTimeframe?: (next: TimeframeMode, targetDate?: string) => void;
  sourceMode?: 'auto' | 'manual';
  manualFilters?: ManualFilterInput[];
  dayFilter?: string;
  customBasePrice?: number | null;
  onChangeCustomBasePrice?: (next: number | null) => void;
  scalingMode?: KalshiScalingMode;
  onChangeScalingMode?: (mode: KalshiScalingMode) => void;
  strikeStep?: number;
  onChangeStrikeStep?: (step: number) => void;
  collapsible?: boolean;
  defaultExpanded?: boolean;
  storageKeyPrefix?: string;
  titlePrefix?: string;
  onSelectRefDate?: (date: string) => void;
  onNotify?: (msg: string, isError?: boolean) => void;
}

const PRESET_STEPS = [100, 250, 500, 1000, 2500];

const PERSIAN_DIGITS = ['۰', '۱', '۲', '۳', '۴', '۵', '۶', '۷', '۸', '۹'];
function toPersianDigits(val: number | string): string {
  return String(val).replace(/\d/g, (d) => PERSIAN_DIGITS[Number(d)] ?? d);
}

function getConsensusSizingVisuals(tier: string | undefined, enabled: boolean): {
  barClass: string;
  badgeClass: string;
  checkboxAccentClass: string;
} {
  if (!enabled) {
    return {
      barClass: 'border-slate-300 bg-slate-100/90 text-slate-700',
      badgeClass: 'bg-slate-200 border-slate-300 text-slate-700',
      checkboxAccentClass: 'accent-slate-600',
    };
  }
  switch (tier) {
    case 'STRONG':
      return {
        barClass: 'border-sky-300 bg-sky-50/90 text-sky-950',
        badgeClass: 'bg-sky-600 border-sky-700 text-white shadow-2xs',
        checkboxAccentClass: 'accent-sky-600',
      };
    case 'CAUTIOUS':
      return {
        barClass: 'border-amber-300 bg-amber-50/90 text-amber-950',
        badgeClass: 'bg-amber-500 border-amber-600 text-slate-950 shadow-2xs',
        checkboxAccentClass: 'accent-amber-600',
      };
    case 'CONTRARIAN':
      return {
        barClass: 'border-rose-300 bg-rose-50/95 text-rose-950',
        badgeClass: 'bg-rose-600 border-rose-700 text-white shadow-2xs',
        checkboxAccentClass: 'accent-rose-600',
      };
    case 'FULL':
    default:
      return {
        barClass:
          'border-emerald-300 bg-gradient-to-l from-emerald-50 via-amber-50/70 to-emerald-50 text-emerald-950',
        badgeClass: 'bg-emerald-700 border-emerald-800 text-amber-200 shadow-2xs',
        checkboxAccentClass: 'accent-emerald-600',
      };
  }
}

const SOURCE_LABELS: Record<KalshiBasePriceSource, { text: string; badgeClass: string }> = {
  actual_open: {
    text: 'Open واقعی اکسل',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  },
  week_open: {
    text: 'Open ابتدای هفته (تسویه جمعه ۱۷:۰۰ قبل)',
    badgeClass: 'bg-indigo-50 text-indigo-900 border-indigo-300',
  },
  latest_settled_close: {
    text: 'آخرین Close تسویه‌شده اکسل',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-300',
  },
  kalshi_implied_spot: {
    text: 'قیمت ضمنی لحظه‌ای کالشی (شیت عقب‌تر)',
    badgeClass: 'bg-emerald-100 text-emerald-950 border-emerald-400',
  },
  user_override: {
    text: 'دستی کاربر',
    badgeClass: 'bg-amber-100 text-amber-950 border-amber-400',
  },
};

function formatSignedPct(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return '—';
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`;
}

function formatSignedUsd(delta: number | null | undefined): string {
  if (delta === null || delta === undefined || Number.isNaN(delta)) return '—';
  const sign = delta >= 0 ? '+' : '-';
  return `${sign}$${Math.abs(delta).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

function formatCentsQuote(val: number | null | undefined): string {
  if (val === null || val === undefined || Number.isNaN(val)) return '—';
  return `${Math.round(val)}¢`;
}

export const KalshiTargetLadderPanel: React.FC<Props> = ({
  kalshi,
  profileId = 'btc',
  chainId,
  timeframe = 'daily',
  onSwitchTimeframe,
  sourceMode = 'auto',
  manualFilters,
  dayFilter = 'TARGET_DAY',
  customBasePrice,
  onChangeCustomBasePrice,
  scalingMode: controlledScalingMode,
  onChangeScalingMode,
  strikeStep: controlledStrikeStep,
  onChangeStrikeStep,
  collapsible: _collapsible = true,
  defaultExpanded = true,
  storageKeyPrefix = 'kalshi',
  titlePrefix,
  onSelectRefDate,
  onNotify,
}) => {
  const isWeekly = timeframe === 'weekly';
  const outerStorageKey = `btc_filter_priority_collapsible_v1_${storageKeyPrefix}_panel`;
  const { signal: globalCollapseSignal } = useCollapsibleGlobal();
  const [expanded, setExpanded] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem(outerStorageKey);
      if (saved === '1') return true;
      if (saved === '0') return false;
    } catch {
      // ignore
    }
    return defaultExpanded;
  });

  useEffect(() => {
    if (!globalCollapseSignal) return;
    setExpanded(globalCollapseSignal.expanded);
    try {
      window.localStorage.setItem(outerStorageKey, globalCollapseSignal.expanded ? '1' : '0');
    } catch {
      // ignore
    }
  }, [globalCollapseSignal, outerStorageKey]);

  const toggleOuterPanel = () => {
    setExpanded((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(outerStorageKey, next ? '1' : '0');
      } catch {
        // ignore
      }
      return next;
    });
  };

  // Support both controlled (shared across App) and uncontrolled (inline per-day Weekly drilldown) modes
  const [localBaseOverride, setLocalBaseOverride] = useState<number | null>(null);
  const [localScalingMode, setLocalScalingMode] = useState<KalshiScalingMode>('pct');
  const [localStrikeStep, setLocalStrikeStep] = useState<number>(isWeekly ? 500 : 250);
  const [localStepLocked, setLocalStepLocked] = useState<boolean>(false);

  useEffect(() => {
    if (controlledStrikeStep === undefined && !localStepLocked) {
      setLocalStrikeStep(isWeekly ? 500 : 250);
    }
  }, [isWeekly, controlledStrikeStep, localStepLocked]);

  const effCustomBase = customBasePrice !== undefined ? customBasePrice : localBaseOverride;
  const setEffCustomBase = onChangeCustomBasePrice || setLocalBaseOverride;

  const effScalingMode = controlledScalingMode ?? localScalingMode;
  const setEffScalingMode = onChangeScalingMode || setLocalScalingMode;

  const effStrikeStep = controlledStrikeStep ?? localStrikeStep;
  const setEffStrikeStep = useCallback(
    (nextStep: number) => {
      if (onChangeStrikeStep) {
        onChangeStrikeStep(nextStep);
      } else {
        const tfDef = isWeekly ? 500 : 250;
        setLocalStrikeStep(nextStep);
        setLocalStepLocked(Math.abs(nextStep - tfDef) > 1e-6);
      }
    },
    [onChangeStrikeStep, isWeekly]
  );

  const [p0Draft, setP0Draft] = useState<string>('');
  const [customStepDraft, setCustomStepDraft] = useState<string>('');
  const [customStrikeInput, setCustomStrikeInput] = useState<string>('');
  const [customMarketCents, setCustomMarketCents] = useState<string>('');
  const [marketPricesByStrike, setMarketPricesByStrike] = useState<Record<string, string>>({});
  const [edgeSide, setEdgeSide] = useState<KalshiEdgeSide>(
    kalshi?.predicted_dir === 'DOWN' ? 'NO' : 'YES'
  );

  // ---- Level 2: Live Kalshi Trade API v2 States ----
  const [executionMode, setExecutionMode] = useState<KalshiExecutionMode>('dry_run');
  const [boardTab, setBoardTab] = useState<KalshiBoardTab>('live_board');
  const [userPickedTab, setUserPickedTab] = useState<boolean>(false);
  const [selectedEventTicker, setSelectedEventTicker] = useState<string | null>(null);
  const [autoRefresh15s, setAutoRefresh15s] = useState<boolean>(false);
  const [showAllLiveStrikes, setShowAllLiveStrikes] = useState<boolean>(false);

  const [kalshiStatus, setKalshiStatus] = useState<KalshiStatusResponse | null>(null);
  const [portfolio, setPortfolio] = useState<KalshiPortfolioResponse | null>(null);
  const [liveBoard, setLiveBoard] = useState<KalshiLiveMarketsResponse | null>(null);
  const [loadingBoard, setLoadingBoard] = useState<boolean>(false);
  const [panelFeedback, setPanelFeedback] = useState<{ msg: string; isError: boolean } | null>(
    null
  );

  const [accountModalOpen, setAccountModalOpen] = useState<boolean>(false);
  const [orderDraft, setOrderDraft] = useState<OrderModalDraft | null>(null);
  const [blotterExpandSeq, setBlotterExpandSeq] = useState<number>(0);
  const [inlineOrderbookTicker, setInlineOrderbookTicker] = useState<string | null>(null);
  const [inlineOrderbook, setInlineOrderbook] = useState<KalshiOrderbookResponse | null>(null);

  // Strategy 4: Consensus-Adaptive Hybrid (50/30/20 vs 75/25) + Maker-First + Smart Free-Roll Exit
  const [s4AutoTpFreeRoll, setS4AutoTpFreeRoll] = useState<boolean>(true);
  const [s4MakerFirst, setS4MakerFirst] = useState<boolean>(true);

  // Primary ATM Direct 17:00 (1-Strike, 1-Atomic-Order, Hold-to-Settlement) state
  const [lock3of3, setLock3of3] = useState<boolean>(true);
  const [atmCountOverride, setAtmCountOverride] = useState<number | null>(null);
  const [atmPriceOverride, setAtmPriceOverride] = useState<number | null>(null);

  // Secondary collapsed Barbell overrides (Auto-TP OFF by default) & Consensus-Scaled Quarter-Kelly Switch (ON by default)
  const [consensusSizingEnabled, setConsensusSizingEnabled] = useState<boolean>(() => {
    try {
      const saved = window.localStorage.getItem('btc_filter_priority_consensus_sizing_enabled');
      if (saved === '0') return false;
      if (saved === '1') return true;
    } catch {
      // ignore
    }
    return true;
  });
  const [anchorCountOverride, setAnchorCountOverride] = useState<number | null>(null);
  const [anchorPriceOverride, setAnchorPriceOverride] = useState<number | null>(null);
  const [anchorTpCentsOverride, setAnchorTpCentsOverride] = useState<number | null>(null);
  const [sniperCountOverride, setSniperCountOverride] = useState<number | null>(null);
  const [sniperPriceOverride, setSniperPriceOverride] = useState<number | null>(null);
  const [sniperTpCentsOverride, setSniperTpCentsOverride] = useState<number | null>(null);
  const [barbellAutoTp, setBarbellAutoTp] = useState<boolean>(false);

  const handleToggleConsensusSizing = useCallback((nextEnabled: boolean) => {
    setConsensusSizingEnabled(nextEnabled);
    setAnchorCountOverride(null);
    setSniperCountOverride(null);
    try {
      window.localStorage.setItem(
        'btc_filter_priority_consensus_sizing_enabled',
        nextEnabled ? '1' : '0'
      );
    } catch {
      // ignore
    }
  }, []);

  const emitFeedback = useCallback(
    (msg: string, isError = false) => {
      setPanelFeedback({ msg, isError });
      if (onNotify) onNotify(msg, isError);
      setTimeout(() => {
        setPanelFeedback((prev) => (prev?.msg === msg ? null : prev));
      }, 6000);
    },
    [onNotify]
  );

  // Reset selected event & overrides when target_date, chain, consensus, or timeframe changes
  useEffect(() => {
    if (!kalshi) return;
    setEdgeSide(kalshi.predicted_dir === 'DOWN' ? 'NO' : 'YES');
    setSelectedEventTicker(null);
    setUserPickedTab(false);
    setAtmCountOverride(null);
    setAtmPriceOverride(null);
    setAnchorCountOverride(null);
    setAnchorPriceOverride(null);
    setAnchorTpCentsOverride(null);
    setSniperCountOverride(null);
    setSniperPriceOverride(null);
    setSniperTpCentsOverride(null);
  }, [
    kalshi?.target_date,
    kalshi?.predicted_dir,
    kalshi?.consensus_meta?.agree_count,
    kalshi?.consensus_meta?.total_evaluated,
    kalshi?.consensus_sizing?.tier,
    kalshi?.consensus_sizing?.vote_ratio,
    chainId,
    timeframe,
  ]);

  const manualFiltersKey = useMemo(
    () => (sourceMode === 'manual' ? JSON.stringify(manualFilters || []) : ''),
    [sourceMode, manualFilters]
  );

  const consensusKey = useMemo(
    () =>
      sourceMode === 'auto'
        ? JSON.stringify({
            cid: chainId || null,
            ens: kalshi?.consensus_meta?.ensemble_id || null,
            pm: kalshi?.consensus_meta?.pool_mode || null,
            dir: kalshi?.predicted_dir,
            twins: kalshi?.total_twins,
            tp1: kalshi?.tp1?.price ?? null,
            ag: kalshi?.consensus_meta?.agree_count,
            tot: kalshi?.consensus_meta?.total_evaluated,
            csTier: kalshi?.consensus_sizing?.tier || null,
            csVote: kalshi?.consensus_sizing?.vote_ratio || null,
          })
        : JSON.stringify({
            csTier: kalshi?.consensus_sizing?.tier || null,
            csVote: kalshi?.consensus_sizing?.vote_ratio || null,
          }),
    [
      sourceMode,
      chainId,
      kalshi?.consensus_meta?.ensemble_id,
      kalshi?.consensus_meta?.pool_mode,
      kalshi?.predicted_dir,
      kalshi?.total_twins,
      kalshi?.tp1?.price,
      kalshi?.consensus_meta?.agree_count,
      kalshi?.consensus_meta?.total_evaluated,
      kalshi?.consensus_sizing?.tier,
      kalshi?.consensus_sizing?.vote_ratio,
    ]
  );

  const refreshStatusAndPortfolio = useCallback(async () => {
    try {
      const [st, pf] = await Promise.all([
        api.getKalshiStatus(),
        api.getKalshiPortfolio(profileId),
      ]);
      setKalshiStatus(st);
      setPortfolio(pf);
      if (!st.connected) {
        setExecutionMode('dry_run');
      }
    } catch {
      // Soft ignore on initial mount
    }
  }, [profileId]);

  const refreshLiveMarkets = useCallback(
    async (force = false) => {
      if (!kalshi?.target_date) return;
      setLoadingBoard(true);
      try {
        const activeChainParam =
          sourceMode === 'auto'
            ? chainId || kalshi?.consensus_meta?.ensemble_id || undefined
            : undefined;
        const res = await api.getKalshiMarkets({
          profile_id: profileId,
          chain_id: activeChainParam,
          timeframe,
          target_date: kalshi.target_date,
          event_ticker: selectedEventTicker,
          scaling_mode: effScalingMode,
          custom_base_price: effCustomBase,
          execution_mode: executionMode,
          source_mode: sourceMode,
          use_consensus: sourceMode === 'auto' && !activeChainParam ? true : false,
          consensus_sizing_enabled: consensusSizingEnabled,
          filters: sourceMode === 'manual' ? manualFilters : undefined,
          day_filter: sourceMode === 'manual' ? dayFilter : undefined,
          force_refresh: force,
        });
        setLiveBoard(res);
        // Auto-select tab when user hasn't manually switched tabs for this target_date
        if (!userPickedTab) {
          if (
            res.market_board_status === 'open_matched' ||
            res.market_board_status === 'open_selected' ||
            res.market_board_status === 'settled_matched' ||
            res.market_board_status === 'settled_selected' ||
            res.market_board_status === 'horizon_mismatch_use_weekly' ||
            res.market_board_status === 'intraday_hourly_filtered'
          ) {
            setBoardTab('live_board');
          } else {
            setBoardTab('simulator');
          }
        }
      } catch (err: unknown) {
        if (force) {
          emitFeedback(
            err instanceof Error ? err.message : 'خطا در بروزرسانی تابلوی زنده کالشی',
            true
          );
        }
      } finally {
        setLoadingBoard(false);
      }
    },
    [
      kalshi?.target_date,
      kalshi?.consensus_meta?.ensemble_id,
      chainId,
      profileId,
      timeframe,
      selectedEventTicker,
      effScalingMode,
      effCustomBase,
      executionMode,
      sourceMode,
      consensusSizingEnabled,
      manualFilters,
      dayFilter,
      userPickedTab,
      emitFeedback,
    ]
  );

  useEffect(() => {
    if (!expanded) return;
    refreshStatusAndPortfolio();
  }, [expanded, refreshStatusAndPortfolio]);

  useEffect(() => {
    if (!expanded || !kalshi?.target_date) return;
    refreshLiveMarkets(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    expanded,
    kalshi?.target_date,
    consensusKey,
    chainId,
    consensusSizingEnabled,
    profileId,
    timeframe,
    selectedEventTicker,
    effScalingMode,
    effCustomBase,
    executionMode,
    sourceMode,
    manualFiltersKey,
    dayFilter,
  ]);

  // Optional 15-second live auto-refresh timer
  useEffect(() => {
    if (!expanded || !autoRefresh15s) return;
    const timer = window.setInterval(() => {
      refreshLiveMarkets(true);
      refreshStatusAndPortfolio();
    }, 15000);
    return () => window.clearInterval(timer);
  }, [expanded, autoRefresh15s, refreshLiveMarkets, refreshStatusAndPortfolio]);

  const parsedCustomStrike = useMemo(() => {
    const n = Number(customStrikeInput);
    return Number.isFinite(n) && n > 0 ? n : null;
  }, [customStrikeInput]);

  // When daily mode auto-anchors a stale sheet (2+ trading days behind) to live Kalshi implied spot,
  // synchronize the empirical target cards & P0 source badge automatically (unless user manually overrode P0).
  const effectiveKalshi = useMemo(() => {
    if (
      !effCustomBase &&
      liveBoard?.updated_kalshi_targets &&
      liveBoard.updated_kalshi_targets.target_date === kalshi?.target_date
    ) {
      return liveBoard.updated_kalshi_targets;
    }
    return kalshi;
  }, [kalshi, effCustomBase, liveBoard?.updated_kalshi_targets]);

  const view = useMemo(
    () =>
      recomputeKalshiEmpiricalView(effectiveKalshi, {
        customBasePrice: effCustomBase,
        scalingMode: effScalingMode,
        strikeStep: effStrikeStep,
        customStrike: parsedCustomStrike,
      }),
    [effectiveKalshi, effCustomBase, effScalingMode, effStrikeStep, parsedCustomStrike]
  );

  useEffect(() => {
    if (view) {
      setP0Draft(String(view.base_price));
    }
  }, [view?.base_price, kalshi?.target_date, timeframe]);

  // Filter live Kalshi strikes to focused liquid/near-target band unless "show all" is toggled
  const visibleLiveMarkets = useMemo(() => {
    const mkts = liveBoard?.markets || [];
    if (showAllLiveStrikes || mkts.length <= 16) return mkts;
    const s4Tickers = new Set([
      ...(liveBoard?.strategy4_recommendation?.legs || []).map((l) => l.ticker),
      ...(liveBoard?.dual_pullback_recommendation?.legs || []).map((l) => l.ticker),
    ]);
    const p0 = view?.base_price || liveBoard?.implied_spot_price || 0;
    const tp3Price = view?.tp3?.price || p0;
    const minBand = p0 >= 10000 ? 1500 : 85;
    const bandRadius = Math.max(minBand, Math.abs(tp3Price - p0) * 1.45);
    const filtered = mkts.filter((m) => {
      if (m.tags.length > 0) return true;
      if (s4Tickers.has(m.ticker)) return true;
      if (m.ticker === liveBoard?.atm_recommendation?.ticker) return true;
      if (
        m.ticker === liveBoard?.barbell_recommendation?.safe_anchor?.ticker ||
        m.ticker === liveBoard?.barbell_recommendation?.sniper_leg?.ticker
      ) {
        return true;
      }
      if (p0 > 0 && Math.abs(m.sort_strike - p0) <= bandRadius) return true;
      if (
        m.yes_bid_cents !== null &&
        m.yes_ask_cents !== null &&
        m.yes_bid_cents >= 2 &&
        m.yes_ask_cents <= 98
      ) {
        return true;
      }
      return false;
    });
    return filtered.length >= 6 ? filtered : mkts;
  }, [liveBoard, showAllLiveStrikes, view]);

  // Real-time Duplicate Position Guard (`محافظ ضد بت تکراری`) combining server board check + local portfolio blotter
  const activeEventTickerUpper = (liveBoard?.active_event?.event_ticker || '').trim().toUpperCase();
  const duplicateEventSummary = useMemo(() => {
    const srvGuard = liveBoard?.duplicate_event_guard;
    if (srvGuard?.has_existing_position && srvGuard.event_ticker === activeEventTickerUpper) {
      return {
        hasDuplicate: true,
        warningMessage:
          srvGuard.warning_message ||
          `محافظ ضد بت تکراری: روی رویداد ${activeEventTickerUpper} از قبل سفارش یا پوزیشن باز وجود دارد.`,
      };
    }
    if (!activeEventTickerUpper || !portfolio) {
      return { hasDuplicate: false, warningMessage: null as string | null };
    }
    const prefix = `${activeEventTickerUpper}-`;
    if (executionMode === 'dry_run') {
      const hit = (portfolio.paper_trades || []).find((tr) => {
        const st = String(tr.status || '').toLowerCase();
        const act = String(tr.action || 'buy').toLowerCase();
        const tkr = String(tr.ticker || '').toUpperCase();
        const evT = String(tr.event_ticker || '').toUpperCase();
        return (
          (st === 'open' || st === 'resting') &&
          act === 'buy' &&
          (evT === activeEventTickerUpper || tkr === activeEventTickerUpper || tkr.startsWith(prefix))
        );
      });
      if (hit) {
        return {
          hasDuplicate: true,
          warningMessage: `محافظ ضد بت تکراری: روی رویداد ${activeEventTickerUpper} در حالت کاغذی (Dry-Run) سفارش فعال (${hit.count}× ${hit.side} روی ${hit.ticker}) وجود دارد.`,
        };
      }
    } else {
      const posHit = (portfolio.positions || []).find((p) => {
        const tkr = String(p.ticker || '').toUpperCase();
        return p.contracts > 0 && (tkr === activeEventTickerUpper || tkr.startsWith(prefix));
      });
      if (posHit) {
        return {
          hasDuplicate: true,
          warningMessage: `محافظ ضد بت تکراری: روی رویداد ${activeEventTickerUpper} در حساب زنده کالشی پوزیشن باز (${posHit.contracts}× ${posHit.side} روی ${posHit.ticker}) وجود دارد.`,
        };
      }
      const ordHit = (portfolio.resting_orders || []).find((ro) => {
        const tkr = String(ro.ticker || '').toUpperCase();
        const act = String(ro.action || 'buy').toLowerCase();
        return (
          act === 'buy' &&
          ro.remaining_count > 0 &&
          (tkr === activeEventTickerUpper || tkr.startsWith(prefix))
        );
      });
      if (ordHit) {
        return {
          hasDuplicate: true,
          warningMessage: `محافظ ضد بت تکراری: روی رویداد ${activeEventTickerUpper} سفارش خرید معلق (${ordHit.remaining_count}× ${ordHit.side} روی ${ordHit.ticker}) وجود دارد.`,
        };
      }
    }
    return { hasDuplicate: false, warningMessage: null as string | null };
  }, [liveBoard?.duplicate_event_guard, activeEventTickerUpper, portfolio, executionMode]);

  if (!kalshi || !view) return null;

  const isUp = kalshi.predicted_dir === 'UP';
  const isSettled =
    (kalshi.actual_dir === 'UP' || kalshi.actual_dir === 'DOWN') &&
    kalshi.actual_close_price !== null;
  const srcMeta = SOURCE_LABELS[view.base_price_source];
  const atmRec = liveBoard?.atm_recommendation || null;
  const s4Rec = liveBoard?.strategy4_recommendation || null;
  const dualRec = liveBoard?.dual_pullback_recommendation || null;

  const handleP0InputChange = (raw: string) => {
    setP0Draft(raw);
    const trimmed = raw.trim();
    if (!trimmed) {
      setEffCustomBase(null);
      return;
    }
    const parsed = Number(trimmed);
    if (Number.isFinite(parsed) && parsed > 0) {
      if (Math.abs(parsed - view.default_base_price) < 0.005) {
        setEffCustomBase(null);
      } else {
        setEffCustomBase(parsed);
      }
    }
  };

  const handleResetP0 = () => {
    setEffCustomBase(null);
    setP0Draft(String(view.default_base_price));
  };

  const handleSyncP0FromImpliedKalshi = () => {
    if (!liveBoard?.implied_spot_price) return;
    setEffCustomBase(liveBoard.implied_spot_price);
    setP0Draft(String(liveBoard.implied_spot_price));
    emitFeedback(
      `قیمت پایه P₀ از قیمت ضمنی تابلوی زنده کالشی ($${formatPrice(liveBoard.implied_spot_price)}) همگام‌سازی شد.`
    );
  };

  const handleCustomStepChange = (raw: string) => {
    setCustomStepDraft(raw);
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) {
      setEffStrikeStep(n);
    }
  };

  const handleToggleInlineOrderbook = async (ticker: string) => {
    if (inlineOrderbookTicker === ticker) {
      setInlineOrderbookTicker(null);
      setInlineOrderbook(null);
      return;
    }
    setInlineOrderbookTicker(ticker);
    setInlineOrderbook(null);
    try {
      const ob = await api.getKalshiOrderbook(ticker, true);
      setInlineOrderbook(ob);
    } catch (err: unknown) {
      emitFeedback(err instanceof Error ? err.message : 'خطا در دریافت اردربوک', true);
    }
  };

  const consensusAgreeVal =
    atmRec?.consensus_agree_count ?? effectiveKalshi?.consensus_meta?.agree_count ?? 1;
  const consensusTotalVal =
    atmRec?.consensus_total_evaluated ?? effectiveKalshi?.consensus_meta?.total_evaluated ?? 1;
  const isFull3of3Active =
    atmRec?.is_full_3of3 ??
    Boolean(effectiveKalshi?.consensus_meta?.is_full_3of3 ?? (consensusTotalVal === 3 && consensusAgreeVal === 3));
  const isAtmBlockedBy3of3Lock = sourceMode === 'auto' && lock3of3 && !isFull3of3Active;

  const handleExecuteDualPullbackClick = () => {
    if (!dualRec?.available || !dualRec.legs || dualRec.legs.length === 0) return;
    if (duplicateEventSummary.hasDuplicate) {
      emitFeedback(
        duplicateEventSummary.warningMessage ||
          'محافظ ضد بت تکراری: روی این رویداد از قبل سفارش/پوزیشن باز وجود دارد.',
        true
      );
      return;
    }
    const draftLegs: BarbellLegDraft[] = dualRec.legs
      .filter((lg) => lg.contracts > 0)
      .map((lg) => ({
        role: lg.role,
        roleLabel: lg.role_label,
        weightPct: lg.weight_pct,
        ticker: lg.ticker,
        strikeDisplay: lg.strike_display,
        side: lg.side,
        count: lg.contracts,
        priceCents: lg.price_cents,
        currentAskCents: lg.current_ask_cents,
        bidCents: lg.bid_cents,
        fairCents: lg.fair_cents,
        enableAutoTp: false,
        autoTpCents: 99,
        isRestingMakerLimit: lg.role === 'pullback_limit',
        cancelAfterEt: lg.cancel_after_et,
        freerollContracts: 0,
        runnerContracts: lg.contracts,
        evPerDollarPct: Number((lg.ev_per_dollar * 100).toFixed(1)),
        exitStrategy: 'HOLD_TO_SETTLEMENT_1700',
        strikeType: lg.strike_type,
        nominalStrike: lg.nominal_strike,
        floorStrike: lg.floor_strike,
        capStrike: lg.cap_strike,
        totalTwins: lg.total_twins,
        winTwins: lg.win_twins,
      }));
    if (draftLegs.length === 0) return;

    setOrderDraft({
      kind: 'barbell',
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
      timeframe,
      chainId:
        sourceMode === 'auto'
          ? chainId || kalshi?.consensus_meta?.ensemble_id || undefined
          : undefined,
      splitLabel: dualRec.active_split_label,
      consensusBadgeText: dualRec.consensus_badge_text || consensusBadgeText,
      effectiveMultiplier: dualRec.effective_multiplier,
      useDualPullbackV1: true,
      useStrategy4: false,
      autoTpEnabled: false,
      makerFirstEnabled: s4MakerFirst,
      legs: draftLegs,
    });
  };

  const handleExecuteStrategy4Click = () => {
    if (!s4Rec?.available || !s4Rec.legs || s4Rec.legs.length === 0) return;
    if (duplicateEventSummary.hasDuplicate) {
      emitFeedback(
        duplicateEventSummary.warningMessage ||
          'محافظ ضد بت تکراری: روی این رویداد از قبل سفارش/پوزیشن باز وجود دارد.',
        true
      );
      return;
    }
    const draftLegs: BarbellLegDraft[] = s4Rec.legs
      .filter((lg) => lg.contracts > 0)
      .map((lg) => ({
        role: lg.role,
        roleLabel: lg.role_label,
        weightPct: lg.weight_pct,
        ticker: lg.ticker,
        strikeDisplay: lg.strike_display,
        side: lg.side,
        count: lg.contracts,
        priceCents: lg.price_cents,
        bidCents: lg.bid_cents,
        fairCents: lg.fair_cents,
        enableAutoTp: s4AutoTpFreeRoll,
        autoTpCents: lg.suggested_auto_tp_cents,
        freerollContracts: s4AutoTpFreeRoll ? (lg.planned_freeroll_contracts ?? lg.freeroll_contracts) : 0,
        runnerContracts: s4AutoTpFreeRoll
          ? (lg.planned_runner_contracts ?? lg.runner_contracts)
          : lg.contracts,
        evPerDollarPct: lg.ev_per_dollar_pct,
        exitStrategy: s4AutoTpFreeRoll ? lg.exit_strategy : 'HOLD_TO_SETTLEMENT',
        strikeType: lg.strike_type,
        floorStrike: lg.floor_strike,
        capStrike: lg.cap_strike,
        totalTwins: lg.total_twins,
        winTwins: lg.win_twins,
      }));
    if (draftLegs.length === 0) return;

    setOrderDraft({
      kind: 'barbell',
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
      timeframe,
      chainId: sourceMode === 'auto' ? chainId || kalshi?.consensus_meta?.ensemble_id || undefined : undefined,
      splitLabel: s4Rec.active_split_label || s4Rec.template_split_label,
      consensusBadgeText: s4Rec.consensus_badge_text || consensusBadgeText,
      effectiveMultiplier: s4Rec.effective_multiplier,
      useStrategy4: true,
      autoTpEnabled: s4AutoTpFreeRoll,
      makerFirstEnabled: s4MakerFirst,
      legs: draftLegs,
    });
  };

  const handleExecuteAtmClick = () => {
    if (!atmRec?.available || !atmRec.ticker) return;
    if (duplicateEventSummary.hasDuplicate) {
      emitFeedback(
        duplicateEventSummary.warningMessage ||
          'محافظ ضد بت تکراری: روی این رویداد از قبل سفارش/پوزیشن باز وجود دارد.',
        true
      );
      return;
    }
    if (isAtmBlockedBy3of3Lock) {
      emitFeedback(
        atmRec.lock_3of3_reason ||
          'قفل «فقط توافق کامل ۳ از ۳ ★» روشن است؛ برای ورود در این وضعیت ابتدا تیک قفل ۳ از ۳ را بردارید.',
        true
      );
      return;
    }
    const effPrice = Math.min(99, Math.max(1, atmPriceOverride ?? atmRec.price_cents ?? 50));
    const effCount = Math.max(1, atmCountOverride ?? atmRec.contracts ?? 1);
    const fairC = atmRec.fair_cents ?? 50;
    const suggestedTp = Math.min(99, Math.max(effPrice + 1, Math.round(fairC)));

    setOrderDraft({
      kind: 'single',
      ticker: atmRec.ticker,
      strikeDisplay: atmRec.strike_display || atmRec.ticker,
      side: atmRec.side,
      action: 'buy',
      count: effCount,
      priceCents: effPrice,
      fairCents: fairC,
      enableAutoTp: false,
      autoTpCents: suggestedTp,
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
      strikeType: atmRec.strike_type,
      floorStrike: atmRec.floor_strike,
      capStrike: atmRec.cap_strike,
      totalTwins: atmRec.total_twins,
      winTwins: atmRec.win_twins,
      require3of3Lock: sourceMode === 'auto' ? lock3of3 : false,
      consensusAgreeCount: consensusAgreeVal,
      consensusTotalEvaluated: consensusTotalVal,
      duplicateWarning: duplicateEventSummary.warningMessage,
    });
  };

  const handleOpenSingleOrderModal = (
    mkt: KalshiLiveMarketRow,
    side: 'YES' | 'NO',
    action: 'buy' | 'sell' = 'buy'
  ) => {
    if (action === 'buy' && duplicateEventSummary.hasDuplicate) {
      emitFeedback(
        duplicateEventSummary.warningMessage ||
          'محافظ ضد بت تکراری: روی این رویداد از قبل سفارش/پوزیشن باز وجود دارد.',
        true
      );
      return;
    }
    const rawAsk = side === 'YES' ? mkt.yes_ask_cents : mkt.no_ask_cents;
    const priceCents =
      rawAsk !== null && rawAsk >= 1 && rawAsk <= 99 ? Math.round(rawAsk) : 50;
    const fairCents = side === 'YES' ? mkt.fair_yes_cents : mkt.fair_no_cents;
    const met = side === 'YES' ? mkt.yes_metrics : mkt.no_metrics;
    const recContracts = Math.max(1, met.recommended_contracts || 1);
    const suggestedTp = Math.min(99, Math.max(priceCents + 1, Math.round(fairCents)));

    setOrderDraft({
      kind: 'single',
      ticker: mkt.ticker,
      strikeDisplay: mkt.strike_display,
      side,
      action,
      count: recContracts,
      priceCents,
      fairCents,
      enableAutoTp: false,
      autoTpCents: suggestedTp,
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
      strikeType: mkt.strike_type,
      floorStrike: mkt.floor_strike,
      capStrike: mkt.cap_strike,
      totalTwins: mkt.total_twins,
      winTwins: side === 'YES' ? mkt.yes_win_count : mkt.no_win_count,
      require3of3Lock: action === 'buy' && sourceMode === 'auto' ? lock3of3 : false,
      consensusAgreeCount: consensusAgreeVal,
      consensusTotalEvaluated: consensusTotalVal,
      duplicateWarning: duplicateEventSummary.warningMessage,
    });
  };

  const handleOpenPositionTpModal = (
    ticker: string,
    side: 'YES' | 'NO',
    contracts: number
  ) => {
    const matchedMkt = liveBoard?.markets?.find((m) => m.ticker === ticker);
    const fairC = matchedMkt
      ? side === 'YES'
        ? matchedMkt.fair_yes_cents
        : matchedMkt.fair_no_cents
      : 70;
    const tpDefault = Math.min(99, Math.max(5, Math.round(fairC)));
    setOrderDraft({
      kind: 'single',
      ticker,
      strikeDisplay: matchedMkt?.strike_display || ticker,
      side,
      action: 'sell',
      count: Math.max(1, contracts),
      priceCents: tpDefault,
      fairCents: fairC,
      enableAutoTp: false,
      autoTpCents: tpDefault,
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
    });
  };

  const dailySeriesLabel = liveBoard?.daily_series || 'KXBTCD';
  const weeklySeriesLabel = liveBoard?.weekly_series || 'KXBTCD';
  const bbRec = liveBoard?.barbell_recommendation;
  const openPaperCount = portfolio?.paper_summary?.open_trades_count ?? 0;
  const openLivePositionsCount = portfolio?.positions?.length ?? 0;
  const restingLiveOrdersCount = portfolio?.resting_orders?.length ?? 0;

  const rawConsensusSizing: KalshiConsensusSizing | null =
    liveBoard?.consensus_sizing ?? kalshi?.consensus_sizing ?? null;
  const effConsensusMult = consensusSizingEnabled
    ? Number(rawConsensusSizing?.multiplier ?? 1.0)
    : 1.0;
  const effBarbellAnchorPct = consensusSizingEnabled
    ? Number(
        bbRec?.anchor_weight_pct ??
          rawConsensusSizing?.raw_anchor_weight_pct ??
          rawConsensusSizing?.anchor_weight_pct ??
          70
      )
    : 70;
  const effBarbellSniperPct = consensusSizingEnabled
    ? Number(
        bbRec?.sniper_weight_pct ??
          rawConsensusSizing?.raw_sniper_weight_pct ??
          rawConsensusSizing?.sniper_weight_pct ??
          30
      )
    : 30;
  const effBarbellSplitFa = `${toPersianDigits(effBarbellAnchorPct)}/${toPersianDigits(
    effBarbellSniperPct
  )}`;
  const consensusTier = rawConsensusSizing?.tier || 'FULL';
  const consensusBadgeText =
    rawConsensusSizing?.badge_text ||
    'توافق کامل ۳ از ۳ ★ · سایز ۱۰۰٪ (1.00x) · باربل ۷۰/۳۰';
  const consensusVisuals = getConsensusSizingVisuals(consensusTier, consensusSizingEnabled);

  const handleExecuteBarbellClick = () => {
    const bb = liveBoard?.barbell_recommendation;
    if (!bb?.available) return;
    if (duplicateEventSummary.hasDuplicate) {
      emitFeedback(
        duplicateEventSummary.warningMessage ||
          'محافظ ضد بت تکراری: روی این رویداد از قبل سفارش/پوزیشن باز وجود دارد.',
        true
      );
      return;
    }
    const legs: BarbellLegDraft[] = [];
    if (bb.safe_anchor) {
      const p = anchorPriceOverride ?? bb.safe_anchor.price_cents;
      const c = anchorCountOverride ?? bb.safe_anchor.contracts;
      if (c > 0) {
        const fallbackTp =
          bb.safe_anchor.suggested_auto_tp_cents ??
          bb.safe_anchor.auto_tp_cents ??
          Math.min(99, Math.max(p + 1, Math.round(bb.safe_anchor.fair_cents)));
        const tp = anchorTpCentsOverride ?? fallbackTp;
        legs.push({
          role: bb.safe_anchor.role,
          roleLabel: bb.safe_anchor.role_label,
          ticker: bb.safe_anchor.ticker,
          strikeDisplay: bb.safe_anchor.strike_display,
          side: bb.safe_anchor.side,
          count: Math.floor(c),
          priceCents: Math.min(99, Math.max(1, p)),
          fairCents: bb.safe_anchor.fair_cents,
          enableAutoTp: barbellAutoTp,
          autoTpCents: Math.min(99, Math.max(p + 1, tp)),
          strikeType: bb.safe_anchor.strike_type,
          floorStrike: bb.safe_anchor.floor_strike,
          capStrike: bb.safe_anchor.cap_strike,
          totalTwins: bb.safe_anchor.total_twins,
          winTwins: bb.safe_anchor.win_twins,
        });
      }
    }
    if (bb.sniper_leg) {
      const p = sniperPriceOverride ?? bb.sniper_leg.price_cents;
      const c = sniperCountOverride ?? bb.sniper_leg.contracts;
      if (c > 0) {
        const fallbackTp =
          bb.sniper_leg.suggested_auto_tp_cents ??
          bb.sniper_leg.auto_tp_cents ??
          Math.min(99, Math.max(p + 1, Math.round(bb.sniper_leg.fair_cents)));
        const tp = sniperTpCentsOverride ?? fallbackTp;
        legs.push({
          role: bb.sniper_leg.role,
          roleLabel: bb.sniper_leg.role_label,
          ticker: bb.sniper_leg.ticker,
          strikeDisplay: bb.sniper_leg.strike_display,
          side: bb.sniper_leg.side,
          count: Math.floor(c),
          priceCents: Math.min(99, Math.max(1, p)),
          fairCents: bb.sniper_leg.fair_cents,
          enableAutoTp: barbellAutoTp,
          autoTpCents: Math.min(99, Math.max(p + 1, tp)),
          strikeType: bb.sniper_leg.strike_type,
          floorStrike: bb.sniper_leg.floor_strike,
          capStrike: bb.sniper_leg.cap_strike,
          totalTwins: bb.sniper_leg.total_twins,
          winTwins: bb.sniper_leg.win_twins,
        });
      }
    }
    if (legs.length === 0) {
      emitFeedback('تعداد قراردادهای فعال سبد باربل باید بزرگ‌تر از صفر باشد.', true);
      return;
    }
    const maxOrderLimit =
      liveBoard?.sizing_context?.max_order_usd ?? kalshiStatus?.max_order_usd ?? 50;
    const totalBasketOutlay = legs.reduce((acc, lg) => {
      const m = computeKalshiFeeAdjustedMetrics({
        fairCents: lg.fairCents,
        priceCents: lg.priceCents,
        contracts: lg.count,
      });
      return acc + m.totalCostDollars;
    }, 0);
    if (totalBasketOutlay > maxOrderLimit + 1e-6) {
      emitFeedback(
        `جمع هزینه سبد باربل با کارمزد ($${totalBasketOutlay.toFixed(2)}) از سقف مجاز سفارش ($${maxOrderLimit.toFixed(2)}) بیشتر است؛ تعداد قراردادها را کاهش دهید.`,
        true
      );
      return;
    }
    setOrderDraft({
      kind: 'barbell',
      targetDate: kalshi.target_date,
      predictedDir: kalshi.predicted_dir,
      splitLabel: `${effBarbellAnchorPct}/${effBarbellSniperPct}`,
      consensusBadgeText: consensusSizingEnabled
        ? consensusBadgeText
        : 'ضریب سایز هوشمند غیرفعال (1.00x · باربل ۷۰/۳۰)',
      effectiveMultiplier: effConsensusMult,
      legs,
    });
  };

  const handleCancelOrder = async (orderId: string, marketTicker?: string) => {
    try {
      const res = await api.cancelKalshiOrder(orderId, marketTicker);
      emitFeedback(res.message);
      refreshStatusAndPortfolio();
      refreshLiveMarkets(false);
    } catch (err: unknown) {
      emitFeedback(err instanceof Error ? err.message : 'خطا در لغو سفارش', true);
    }
  };

  const renderHitBadge = (level: KalshiTargetLevel | null, isAdverseCard = false) => {
    if (!isSettled || !level || level.hit === null) return null;
    if (level.hit) {
      return (
        <span
          className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-extrabold border whitespace-nowrap shrink-0 ${
            isAdverseCard
              ? 'bg-rose-100 text-rose-800 border-rose-300'
              : 'bg-emerald-100 text-emerald-800 border-emerald-300'
          }`}
          title={`تسویه واقعی ۱۷:۰۰ اکسل: $${formatPrice(kalshi.actual_close_price)}`}
        >
          <CheckCircle2 className="h-3 w-3 shrink-0" />
          <span>✓ اصابت کرد</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-bold bg-slate-100 text-slate-600 border border-slate-300 whitespace-nowrap shrink-0"
        title={`تسویه واقعی ۱۷:۰۰ اکسل: $${formatPrice(kalshi.actual_close_price)}`}
      >
        <XCircle className="h-3 w-3 text-slate-400 shrink-0" />
        <span>✕ نرسید</span>
      </span>
    );
  };

  const renderSimulatorStrikeRow = (row: KalshiStrikeRow, isCustomRow = false) => {
    const key = isCustomRow ? 'custom' : String(row.strike);
    const rawMkt = isCustomRow ? customMarketCents : marketPricesByStrike[key] || '';
    const defaultSimMkt = row.simulator_market_cents ?? 45;
    const effSimMktInput = rawMkt !== '' ? rawMkt : String(defaultSimMkt);
    const fairForSelectedSide = edgeSide === 'YES' ? row.fair_yes_cents : row.fair_no_cents;
    const simSizing = computeConsensusScaledStrikeSizing({
      fairCents: fairForSelectedSide,
      marketCentsRaw: effSimMktInput,
      bankrollUsd:
        liveBoard?.sizing_context?.bankroll_usd ??
        portfolio?.paper_summary?.available_cash_usd ??
        kalshiStatus?.paper_available_usd ??
        1000,
      maxOrderUsd:
        liveBoard?.sizing_context?.max_order_usd ?? kalshiStatus?.max_order_usd ?? 50,
      remainingDailyExposureUsd:
        liveBoard?.sizing_context?.remaining_daily_exposure_usd ??
        kalshiStatus?.max_daily_exposure_usd ??
        200,
      consensusMultiplier: effConsensusMult,
    });

    const hasTp2 = row.tags.includes('TP2');
    const hasTp1 = row.tags.includes('TP1');
    const hasTp3 = row.tags.includes('TP3');
    const hasP0 = row.tags.includes('P0');
    const hasAdv = row.tags.includes('ADV');

    const rowBg = simSizing.isPositiveNetEdge
      ? 'bg-emerald-50/80 hover:bg-emerald-100/60'
      : isCustomRow
      ? 'bg-sky-50/70'
      : hasTp2
      ? 'bg-amber-50/80 hover:bg-amber-100/50'
      : hasP0
      ? 'bg-slate-50/90 hover:bg-slate-100/70'
      : 'bg-white hover:bg-slate-50/80';

    const sidePassCount = edgeSide === 'YES' ? row.above_count : row.below_count;

    return (
      <tr key={key} className={`transition-colors ${rowBg}`}>
        <td className="px-2.5 py-2 whitespace-nowrap">
          <div className="flex items-center gap-1.5 flex-wrap">
            {isCustomRow ? (
              <div className="inline-flex items-center gap-1">
                <span className="text-[10px] font-extrabold text-sky-800 bg-sky-100 border border-sky-300 rounded px-1.5 py-0.5">
                  تست دلخواه
                </span>
                <span dir="ltr" className="ltr-num font-extrabold text-slate-900 text-xs">
                  ${formatPrice(row.strike)}
                </span>
              </div>
            ) : (
              <span dir="ltr" className="ltr-num font-extrabold text-slate-900 text-xs">
                ${formatPrice(row.strike)}
              </span>
            )}

            <span
              dir="ltr"
              className={`ltr-num text-[10px] font-semibold ${
                row.offset_from_p0 > 0
                  ? 'text-emerald-700'
                  : row.offset_from_p0 < 0
                  ? 'text-rose-600'
                  : 'text-slate-500'
              }`}
            >
              ({row.offset_from_p0 >= 0 ? '+' : ''}
              {row.offset_from_p0.toFixed(1)}$ · {formatSignedPct(row.offset_pct)})
            </span>

            {hasP0 && (
              <span className="rounded bg-slate-800 text-slate-100 px-1.5 py-0.2 font-mono text-[9px] font-bold">
                P₀ Center
              </span>
            )}
            {hasTp1 && (
              <span className="rounded bg-teal-100 text-teal-900 border border-teal-300 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ≈ TP1
              </span>
            )}
            {hasTp2 && (
              <span className="rounded bg-amber-300 text-amber-950 border border-amber-400 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ★ TP2
              </span>
            )}
            {hasTp3 && (
              <span className="rounded bg-indigo-100 text-indigo-900 border border-indigo-300 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ≈ TP3
              </span>
            )}
            {hasAdv && (
              <span className="rounded bg-rose-100 text-rose-800 border border-rose-300 px-1.5 py-0.2 font-mono text-[9px] font-bold">
                Adverse
              </span>
            )}
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div dir="ltr" className="inline-flex items-center gap-1.5 font-mono text-xs">
            <span className="font-extrabold text-slate-900">
              {sidePassCount} / {row.total_count}
            </span>
            <span className="text-[10px] text-slate-500">
              (≥K:{row.above_count} · &lt;K:{row.below_count})
            </span>
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div
            dir="ltr"
            className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-xs ${
              edgeSide === 'YES'
                ? 'bg-emerald-50 border border-emerald-200 font-extrabold text-emerald-900'
                : 'text-emerald-800 font-semibold'
            }`}
          >
            <span>{row.fair_yes_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-emerald-700/80">({row.prob_above.toFixed(1)}%)</span>
            {isSettled && row.actual_settled_above === true && (
              <span
                className="text-[10px] text-emerald-700 font-extrabold"
                title="در تسویه واقعی ۱۷:۰۰ بالای K بسته شد"
              >
                ✓
              </span>
            )}
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div
            dir="ltr"
            className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-xs ${
              edgeSide === 'NO'
                ? 'bg-rose-50 border border-rose-200 font-extrabold text-rose-900'
                : 'text-rose-800 font-semibold'
            }`}
          >
            <span>{row.fair_no_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-rose-700/80">({row.prob_below.toFixed(1)}%)</span>
            {isSettled && row.actual_settled_above === false && (
              <span
                className="text-[10px] text-rose-700 font-extrabold"
                title="در تسویه واقعی ۱۷:۰۰ زیر K بسته شد"
              >
                ✓
              </span>
            )}
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div
            dir="ltr"
            className="font-mono text-[11px] text-slate-700 flex items-center justify-center gap-1"
          >
            <span className="text-[10px] text-slate-400">
              [{row.strike}, {row.bracket_upper})
            </span>
            <span className="font-bold text-slate-800">{row.fair_bracket_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-slate-500">
              ({row.bracket_count}/{row.total_count})
            </span>
            {isSettled && row.actual_in_bracket && (
              <span className="rounded bg-amber-200 text-amber-950 px-1 text-[9px] font-extrabold">
                ★ تسویه
              </span>
            )}
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div dir="ltr" className="inline-flex items-center gap-1">
            <input
              type="number"
              min={1}
              max={99}
              step="any"
              value={rawMkt}
              onChange={(e) => {
                const v = e.target.value;
                if (isCustomRow) setCustomMarketCents(v);
                else setMarketPricesByStrike((prev) => ({ ...prev, [key]: v }));
              }}
              placeholder={`${defaultSimMkt} (${edgeSide})`}
              aria-label={`Kalshi ${edgeSide} market cents for strike ${row.strike}`}
              className="h-7 w-22 rounded border border-slate-300 bg-white px-2 font-mono text-xs font-bold text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-sky-600 text-center"
            />
            <span className="font-mono text-[11px] text-slate-400">¢</span>
          </div>
        </td>

        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          {simSizing.valid && simSizing.netEdgeCents !== null ? (
            simSizing.isPositiveNetEdge ? (
              <div className="inline-flex flex-col items-center gap-0.5">
                <div
                  dir="ltr"
                  className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 text-white px-2.5 py-0.5 font-mono text-[11px] font-extrabold shadow-2xs"
                >
                  <span>+{simSizing.netEdgeCents.toFixed(1)}¢</span>
                  <span className="opacity-75">|</span>
                  <span>¼Kelly: {simSizing.adjustedQuarterKellyPct.toFixed(1)}%</span>
                  {simSizing.recommendedContracts > 0 && (
                    <span className="rounded bg-emerald-900/50 px-1.5 py-0.2 text-[10px]">
                      {simSizing.recommendedContracts}× قرارداد
                    </span>
                  )}
                </div>
                {effConsensusMult < 1.0 && (
                  <div
                    data-testid={`kalshi-sim-raw-kelly-sub-${key}`}
                    className="text-[10px] font-mono text-slate-400 font-normal ltr-num"
                  >
                    خام 1.00x: {simSizing.rawQuarterKellyPct.toFixed(1)}%
                    {simSizing.rawRecommendedContracts > 0
                      ? ` · ${simSizing.rawRecommendedContracts}× قرارداد`
                      : ''}
                  </div>
                )}
              </div>
            ) : (
              <div
                dir="ltr"
                className="inline-flex items-center gap-1.5 rounded-md bg-slate-100 border border-slate-300 text-slate-600 px-2 py-0.5 font-mono text-[11px] font-semibold"
              >
                <span>{simSizing.netEdgeCents.toFixed(1)}¢</span>
                <span className="text-slate-400">|</span>
                <span>0.0% (No Bet)</span>
              </div>
            )
          ) : (
            <span className="text-[11px] text-slate-400">قیمت ¢ وارد کنید</span>
          )}
        </td>
      </tr>
    );
  };

  return (
    <section
      data-testid="kalshi-target-ladder-panel"
      className="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden"
    >
      {/* Header / Collapsible Summary Bar */}
      <div
        role="button"
        tabIndex={0}
        aria-expanded={expanded}
        data-testid={`collapsible-toggle-${storageKeyPrefix}_panel`}
        onClick={toggleOuterPanel}
        onKeyDown={(e) => {
          if (e.key === 'Enter' || e.key === ' ') {
            e.preventDefault();
            toggleOuterPanel();
          }
        }}
        className="px-3.5 py-2.5 bg-gradient-to-l from-slate-50 via-amber-50/40 to-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 cursor-pointer hover:bg-amber-50/60 transition-colors select-none"
      >
        <div className="flex flex-wrap items-center gap-2">
          <span
            className="inline-flex items-center justify-center h-5 w-5 rounded border border-slate-300 bg-white text-slate-700 shrink-0"
            title={expanded ? 'بستن کشویی پنل کالشی (▲)' : 'باز کردن کشویی پنل کالشی (▼)'}
          >
            {expanded ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </span>
          <Target className="h-4 w-4 text-amber-600 shrink-0" />
          <h3 className="text-xs sm:text-sm font-extrabold text-slate-900">
            {titlePrefix ? `${titlePrefix} · ` : ''}
            تارگت پرایس ۳ پله‌ای باربل و تابلوی زنده استرایک ۱۷:۰۰ کالشی (Kalshi Trade API v2)
          </h3>

          <span
            dir="ltr"
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] font-extrabold ${
              isUp
                ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                : 'bg-rose-100 text-rose-800 border border-rose-300'
            }`}
          >
            {isUp ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
            <span>{kalshi.predicted_dir}</span>
          </span>

          <span className="inline-flex items-center gap-1 rounded bg-sky-50 border border-sky-200 px-2 py-0.5 text-[10px] font-bold text-sky-900">
            <ShieldCheck className="h-3 w-3 text-sky-600" />
            <span>
              <span className="ltr-num">N={kalshi.total_twins}</span> همزاد بدون نشت (
              <span className="ltr-num">Date &lt; {kalshi.target_date}</span>)
            </span>
          </span>

          {view.tp2 && (
            <div
              dir="ltr"
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 text-amber-300 px-2.5 py-0.5 font-mono text-[11px] font-extrabold"
            >
              <span>P₀: ${formatPrice(view.base_price)}</span>
              <span className="text-slate-500">➔</span>
              <span>
                TP2 ★ ${formatPrice(view.tp2.price)} ({formatSignedPct(view.tp2.pct)})
              </span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
          {isSettled && (
            <span className="rounded bg-slate-100 border border-slate-300 px-2 py-0.5 text-[11px] font-bold text-slate-800 inline-flex items-center gap-1">
              <span>تسویه واقعی ۱۷:۰۰:</span>
              <span className="ltr-num font-extrabold">
                ${formatPrice(kalshi.actual_close_price)}
              </span>
            </span>
          )}
          <button
            type="button"
            onClick={toggleOuterPanel}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-[11px] font-bold text-slate-700 inline-flex items-center gap-1"
          >
            <span>{expanded ? 'بستن پنل کالشی ▲' : 'بازکردن تارگت و استرایک کالشی ▼'}</span>
          </button>
        </div>
      </div>

      {expanded && (
        <div className="p-3.5 space-y-3.5">
          {/* 0. Kalshi Live Header Bar (Status, 15s Auto-Refresh, Account Modal, Wallet/Paper Balance & DRY-RUN / LIVE Safety Switch) */}
          <div
            data-testid="kalshi-live-header-bar"
            className="rounded-xl border border-slate-300 bg-gradient-to-l from-slate-900 via-slate-800 to-slate-900 text-white p-2.5 flex flex-wrap items-center justify-between gap-2.5 text-xs"
          >
            {/* Left/Right Group 1: Live Board Badge + Refresh + Account Modal Button */}
            <div className="flex flex-wrap items-center gap-2">
              <span
                className={`inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1 font-bold text-[11px] border ${
                  liveBoard?.market_board_status === 'offline'
                    ? 'bg-amber-950/80 border-amber-500/60 text-amber-200'
                    : 'bg-emerald-950/80 border-emerald-500/60 text-emerald-200'
                }`}
              >
                <span
                  className={`h-2 w-2 rounded-full ${
                    liveBoard?.market_board_status === 'offline'
                      ? 'bg-amber-400'
                      : 'bg-emerald-400 animate-pulse'
                  }`}
                />
                <span>
                  {liveBoard?.market_board_status === 'offline'
                    ? 'تابلوی کالشی آفلاین (شبیه‌ساز فعال)'
                    : `تابلوی زنده کالشی متصل (${dailySeriesLabel} / ${weeklySeriesLabel})`}
                </span>
              </span>

              <button
                type="button"
                onClick={() => {
                  refreshLiveMarkets(true);
                  refreshStatusAndPortfolio();
                }}
                disabled={loadingBoard}
                data-testid="kalshi-live-refresh-btn"
                className="h-7 px-2.5 rounded-lg bg-slate-700 hover:bg-slate-600 border border-slate-600 text-[11px] font-bold inline-flex items-center gap-1 disabled:opacity-50"
              >
                <RefreshCw className={`h-3 w-3 ${loadingBoard ? 'animate-spin' : ''}`} />
                <span>رفرش زنده</span>
              </button>

              <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-300 cursor-pointer select-none px-1.5">
                <input
                  type="checkbox"
                  checked={autoRefresh15s}
                  onChange={(e) => setAutoRefresh15s(e.target.checked)}
                  className="accent-emerald-500"
                />
                <span>۱۵ثانیه خودکار</span>
              </label>

              <button
                type="button"
                onClick={() => setAccountModalOpen(true)}
                data-testid="kalshi-open-account-modal-btn"
                className="h-7 px-2.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 text-[11px] font-extrabold inline-flex items-center gap-1 shadow-2xs"
              >
                <KeyRound className="h-3.5 w-3.5" />
                <span>
                  تنظیمات حساب Kalshi API
                  {kalshiStatus?.connected ? ` (${kalshiStatus.key_type})` : ''}
                </span>
              </button>
            </div>

            {/* Group 2: Live Balance / Paper Bankroll Telemetry */}
            <div className="flex flex-wrap items-center gap-2 text-[11px]">
              {kalshiStatus?.connected && portfolio?.balance ? (
                <div className="inline-flex flex-wrap items-center gap-2 rounded-lg bg-slate-800/90 border border-slate-600 px-2.5 py-1">
                  <span>
                    موجودی نقد:{' '}
                    <b className="font-mono text-emerald-300 ltr-num">
                      ${portfolio.balance.balance_dollars.toFixed(2)}
                    </b>
                  </span>
                  <span className="text-slate-600">|</span>
                  <span>
                    ارزش پورتفو:{' '}
                    <b className="font-mono text-amber-300 ltr-num">
                      ${portfolio.balance.portfolio_value_dollars.toFixed(2)}
                    </b>
                  </span>
                  <span className="text-slate-600">|</span>
                  <span>
                    پوزیشن باز بیت‌کوین:{' '}
                    <b className="font-mono text-sky-300 ltr-num">{portfolio.gold_positions_count}</b>
                  </span>
                </div>
              ) : (
                <div className="inline-flex flex-wrap items-center gap-2 rounded-lg bg-slate-800/90 border border-slate-600 px-2.5 py-1">
                  <span>
                    موجودی کاغذی Dry-Run:{' '}
                    <b className="font-mono text-emerald-300 ltr-num">
                      $
                      {(
                        portfolio?.paper_summary?.available_cash_usd ??
                        kalshiStatus?.paper_available_usd ??
                        1000
                      ).toFixed(2)}
                    </b>
                  </span>
                  {openPaperCount > 0 && (
                    <>
                      <span className="text-slate-600">|</span>
                      <span>
                        پوزیشن کاغذی باز:{' '}
                        <b className="font-mono text-amber-300 ltr-num">{openPaperCount}</b>
                      </span>
                    </>
                  )}
                </div>
              )}

              {/* Group 3: Execution Safety Mode Switch (DRY-RUN vs LIVE) */}
              <div
                data-testid="kalshi-execution-mode-switch"
                className="inline-flex rounded-lg bg-slate-950 border border-slate-700 p-0.5"
              >
                <button
                  type="button"
                  data-testid="kalshi-mode-dryrun-btn"
                  onClick={() => setExecutionMode('dry_run')}
                  className={`px-2.5 py-1 rounded-md text-[11px] font-extrabold inline-flex items-center gap-1 transition ${
                    executionMode === 'dry_run'
                      ? 'bg-emerald-600 text-white shadow-2xs'
                      : 'text-slate-400 hover:text-white'
                  }`}
                >
                  <ShieldCheck className="h-3.5 w-3.5" />
                  <span>DRY-RUN (کاغذی امن)</span>
                </button>
                <button
                  type="button"
                  data-testid="kalshi-mode-live-btn"
                  disabled={!kalshiStatus?.connected}
                  onClick={() => {
                    if (kalshiStatus?.connected) setExecutionMode('live');
                  }}
                  title={
                    kalshiStatus?.connected
                      ? 'ارسال سفارش واقعی به حساب متصل کالشی (با پنجره تایید)'
                      : 'برای فعال‌سازی حالت LIVE ابتدا کلید Kalshi API را در تنظیمات حساب متصل کنید'
                  }
                  className={`px-2.5 py-1 rounded-md text-[11px] font-extrabold inline-flex items-center gap-1 transition ${
                    executionMode === 'live'
                      ? 'bg-rose-600 text-white shadow-2xs'
                      : kalshiStatus?.connected
                      ? 'text-amber-300 hover:text-white'
                      : 'text-slate-600 cursor-not-allowed'
                  }`}
                >
                  <Zap className="h-3.5 w-3.5" />
                  <span>LIVE (واقعی)</span>
                </button>
              </div>
            </div>
          </div>

          {/* 0B. Top Consensus-Scaled Quarter-Kelly & Dynamic Barbell Split Status Strip */}
          <div
            data-testid="kalshi-consensus-sizing-bar"
            className={`rounded-xl border px-3 py-2 flex flex-wrap items-center justify-between gap-2.5 text-xs transition-colors ${consensusVisuals.barClass}`}
          >
            <div className="flex flex-wrap items-center gap-2">
              <span
                data-testid="kalshi-consensus-sizing-badge"
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-extrabold ${consensusVisuals.badgeClass}`}
              >
                <span>{consensusBadgeText}</span>
              </span>
              {!consensusSizingEnabled && (
                <span className="rounded bg-slate-800 text-amber-300 px-2 py-0.5 text-[10px] font-extrabold">
                  غیرفعال · بازگشت به سایز خام ۱۰۰٪ (1.00x) و باربل ۷۰/۳۰
                </span>
              )}
              <span className="text-[11px] opacity-85">
                ارزش منصفانه اکسل (<span className="font-mono">Fair Value ¢</span>) و{' '}
                <span className="font-mono">Net Edge ¢</span> ثابت؛ تعدیل صرفاً روی{' '}
                <span className="font-mono ltr-num">¼Kelly %</span> و بودجه باربل
              </span>
            </div>

            <label className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1 text-[11px] font-extrabold text-slate-900 cursor-pointer select-none shadow-2xs">
              <input
                type="checkbox"
                data-testid="kalshi-consensus-sizing-checkbox"
                checked={consensusSizingEnabled}
                onChange={(e) => handleToggleConsensusSizing(e.target.checked)}
                className={consensusVisuals.checkboxAccentClass}
              />
              <span>ضریب سایز هوشمند توافق</span>
            </label>
          </div>

          {panelFeedback && (
            <div
              className={`rounded-lg px-3 py-2 text-xs font-bold border flex items-center justify-between ${
                panelFeedback.isError
                  ? 'bg-rose-50 border-rose-300 text-rose-900'
                  : 'bg-emerald-50 border-emerald-300 text-emerald-900'
              }`}
            >
              <span>{panelFeedback.msg}</span>
              <button
                type="button"
                onClick={() => setPanelFeedback(null)}
                className="text-slate-400 hover:text-slate-700 px-1"
              >
                ×
              </button>
            </div>
          )}

          {/* 1. Top Control Bar: Base Price P0 + Sync from Implied Kalshi + Scaling Mode + Strike Step */}
          <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-slate-200 bg-slate-50/90 p-2.5 text-xs">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-extrabold text-slate-800">قیمت پایه ۱۷:۰۰ (P₀ $):</span>
              <input
                dir="ltr"
                type="number"
                step="0.1"
                min={0.01}
                value={p0Draft}
                onChange={(e) => handleP0InputChange(e.target.value)}
                data-testid="kalshi-p0-input"
                className="h-7 w-28 rounded-md border border-amber-400 bg-white px-2 font-mono text-xs font-extrabold text-slate-900 focus:outline-none focus:ring-1 focus:ring-amber-500"
              />

              <span className={`rounded border px-2 py-0.5 text-[10px] font-bold ${srcMeta.badgeClass}`}>
                {srcMeta.text}
                {view.base_price_source === 'latest_settled_close' && kalshi.latest_settled_date
                  ? ` (${kalshi.latest_settled_date})`
                  : ''}
              </span>

              {liveBoard?.implied_spot_price && (
                <button
                  type="button"
                  onClick={handleSyncP0FromImpliedKalshi}
                  data-testid="kalshi-sync-implied-p0-btn"
                  className="h-7 px-2 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-[11px] font-bold text-emerald-900 inline-flex items-center gap-1"
                  title={`پر کردن قیمت پایه P₀ از قیمت ضمنی تابلوی زنده کالشی (${liveBoard.implied_spot_event || ''})`}
                >
                  <Radio className="h-3 w-3 text-emerald-600" />
                  <span>
                    P₀ ضمنی کالشی:{' '}
                    <b className="font-mono ltr-num">${formatPrice(liveBoard.implied_spot_price)}</b>
                  </span>
                </button>
              )}

              {view.base_price_source === 'user_override' && (
                <button
                  type="button"
                  onClick={handleResetP0}
                  data-testid="kalshi-reset-p0-btn"
                  className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-[11px] font-bold text-slate-700 inline-flex items-center gap-1"
                  title={`بازگشت به مقدار پیش‌فرض اکسل ($${formatPrice(view.default_base_price)})`}
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>پیش‌فرض اکسل</span>
                </button>
              )}
            </div>

            <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-[11px]">
              <button
                type="button"
                data-testid="kalshi-mode-pct-btn"
                onClick={() => setEffScalingMode('pct')}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  effScalingMode === 'pct'
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                مقیاس درصدی (Return_Pct ★ پیشنهادی)
              </button>
              <button
                type="button"
                data-testid="kalshi-mode-dollar-btn"
                onClick={() => setEffScalingMode('dollar')}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  effScalingMode === 'dollar'
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                تغییر دلاری خام (Price_Change)
              </button>
            </div>

            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[11px] font-bold text-slate-600 ml-1">گام شبیه‌ساز:</span>
              {PRESET_STEPS.map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => {
                    setCustomStepDraft('');
                    setEffStrikeStep(st);
                  }}
                  className={`h-7 px-2 rounded border font-mono text-[11px] font-extrabold transition ${
                    Math.abs(effStrikeStep - st) < 1e-6 && !customStepDraft
                      ? 'bg-sky-700 text-white border-sky-700'
                      : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                  }`}
                >
                    ${st.toLocaleString('en-US')}
                </button>
              ))}
              <input
                dir="ltr"
                type="number"
                min={0.05}
                step="any"
                value={customStepDraft}
                onChange={(e) => handleCustomStepChange(e.target.value)}
                placeholder="دلخواه $"
                title="گام استرایک دلخواه (متناسب با قیمت ۵ رقمی BTCUSD)"
                className="h-7 w-18 rounded border border-slate-300 bg-white px-1.5 font-mono text-[11px] font-bold text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
              />
            </div>
          </div>

          {/* 2. Row of 4 Empirical Barbell Summary Cards */}
          {kalshi.total_twins === 0 || !view.tp1 || !view.tp2 || !view.tp3 ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900 font-semibold">
              برای ترکیب فیلتر فعلی هیچ ردیف تسویه‌شده‌ای با شرط{' '}
              <span dir="ltr" className="font-mono">
                Date &lt; {kalshi.target_date}
              </span>{' '}
              در دیتابیس یافت نشد.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
              {/* Card 1: TP1 · Conservative Anchor (P25) */}
              <div
                data-testid="kalshi-card-tp1"
                className="rounded-xl border border-teal-200 bg-teal-50/55 p-3 flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-teal-950">TP1 · لنگر امن (P25)</div>
                    <div className="text-[10px] text-teal-800/85 mt-0.5">
                      در ۷۵٪ روزهای هم‌جهت ({kalshi.aligned_count} ردیف) لمس شده
                    </div>
                  </div>
                  {renderHitBadge(view.tp1)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-lg sm:text-xl font-extrabold text-teal-950">
                    ${formatPrice(view.tp1.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp1.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp1.pct)} ({formatSignedUsd(view.tp1.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-teal-200/70 flex items-center justify-between text-[10px] text-teal-900/90">
                  <span>مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp1!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-bold ${
                      onSelectRefDate ? 'hover:underline text-sky-800 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp1.ref_date} ({formatSignedPct(view.tp1.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp1.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 2: TP2 · Primary 17:00 Median Settlement (P50) */}
              <div
                data-testid="kalshi-card-tp2"
                className={`rounded-xl border-2 p-3 flex flex-col justify-between gap-2 shadow-xs ${
                  isUp
                    ? 'border-emerald-500 bg-gradient-to-b from-emerald-50/90 to-amber-50/50'
                    : 'border-rose-500 bg-gradient-to-b from-rose-50/85 to-amber-50/50'
                }`}
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-slate-950 flex items-center gap-1">
                      <span className="rounded bg-amber-400 text-slate-950 px-1.5 py-0.2 font-mono text-[10px]">
                        ★ TP2
                      </span>
                      <span>تارگت میانه ۱۷:۰۰ (Median)</span>
                    </div>
                    <div className="text-[10px] text-slate-700 mt-0.5 font-medium">
                      محتمل‌ترین نقطه تسویه ۱۷:۰۰ (مقاوم به پرت خبری)
                    </div>
                  </div>
                  {renderHitBadge(view.tp2)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-xl sm:text-2xl font-extrabold text-slate-950">
                    ${formatPrice(view.tp2.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp2.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp2.pct)} ({formatSignedUsd(view.tp2.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-slate-300/70 flex items-center justify-between text-[10px] text-slate-800">
                  <span className="font-semibold">مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp2!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-extrabold ${
                      onSelectRefDate ? 'hover:underline text-sky-900 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp2.ref_date} ({formatSignedPct(view.tp2.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp2.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 3: TP3 · Sniper Stretch (P75) */}
              <div
                data-testid="kalshi-card-tp3"
                className="rounded-xl border border-indigo-200 bg-indigo-50/55 p-3 flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-indigo-950 flex items-center gap-1">
                      <Crosshair className="h-3.5 w-3.5 text-indigo-700" />
                      <span>TP3 · اسنایپر باربل (P75)</span>
                    </div>
                    <div className="text-[10px] text-indigo-900/80 mt-0.5">
                      <span>شکار استرایک‌های دور و ارزان کالشی</span>
                      {view.best_twin ? (
                        <>
                          <span> · سقف: </span>
                          <span dir="ltr" className="ltr-num font-bold">
                            ${formatPrice(view.best_twin.price)}
                          </span>
                        </>
                      ) : null}
                    </div>
                  </div>
                  {renderHitBadge(view.tp3)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-lg sm:text-xl font-extrabold text-indigo-950">
                    ${formatPrice(view.tp3.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp3.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp3.pct)} ({formatSignedUsd(view.tp3.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-indigo-200/70 flex items-center justify-between text-[10px] text-indigo-950/90">
                  <span>مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp3!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-bold ${
                      onSelectRefDate ? 'hover:underline text-sky-800 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp3.ref_date} ({formatSignedPct(view.tp3.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp3.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 4: Adverse Bound */}
              {view.adverse_bound && (
                <div
                  data-testid="kalshi-card-adverse"
                  className={`rounded-xl border p-3 flex flex-col justify-between gap-2 ${
                    view.adverse_bound.is_pure_fallback
                      ? 'border-emerald-200 bg-emerald-50/40'
                      : 'border-rose-200 bg-rose-50/55'
                  }`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <div>
                      <div className="text-xs font-extrabold text-slate-900 flex items-center gap-1">
                        <ShieldAlert
                          className={`h-3.5 w-3.5 ${
                            view.adverse_bound.is_pure_fallback
                              ? 'text-emerald-700'
                              : 'text-rose-600'
                          }`}
                        />
                        <span>مرز خلاف‌جهت (Adverse)</span>
                      </div>
                      <div className="text-[10px] text-slate-600 mt-0.5">
                        {view.adverse_bound.is_pure_fallback
                          ? 'زیرمجموعه ۱۰۰٪ خالص (۰ مخالف) · کف هم‌جهت'
                          : `میانه ${view.adverse_bound.adverse_count} ردیف مخالف در زیرمجموعه`}
                      </div>
                    </div>
                    {renderHitBadge(view.adverse_bound, !view.adverse_bound.is_pure_fallback)}
                  </div>

                  <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                    <span className="ltr-num text-lg sm:text-xl font-extrabold text-slate-900">
                      ${formatPrice(view.adverse_bound.price)}
                    </span>
                    <span
                      className={`ltr-num text-xs font-extrabold ${
                        view.adverse_bound.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                      }`}
                    >
                      {formatSignedPct(view.adverse_bound.pct)} (
                      {formatSignedUsd(view.adverse_bound.delta)})
                    </span>
                  </div>

                  <div className="pt-1.5 border-t border-slate-200/80 flex items-center justify-between text-[10px] text-slate-700">
                    <span>مرجع اکسل:</span>
                    <span dir="ltr" className="font-mono font-bold">
                      {view.adverse_bound.ref_date} (
                      {formatSignedPct(view.adverse_bound.ref_return_pct)} /{' '}
                      {formatSignedUsd(view.adverse_bound.ref_price_change)})
                    </span>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 3. Strike Source 2-Tab Switcher: Live Kalshi Board vs Excel Simulator Ladder */}
          {kalshi.total_twins > 0 && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-2">
                <div className="inline-flex rounded-xl border border-slate-300 bg-slate-100 p-0.5 text-xs">
                  <button
                    type="button"
                    data-testid="kalshi-tab-live-board"
                    onClick={() => {
                      setUserPickedTab(true);
                      setBoardTab('live_board');
                    }}
                    className={`px-3 py-1.5 rounded-lg font-extrabold inline-flex items-center gap-1.5 transition ${
                      boardTab === 'live_board'
                        ? 'bg-slate-900 text-amber-300 shadow-xs'
                        : 'text-slate-700 hover:text-slate-950'
                    }`}
                  >
                    <Radio className="h-3.5 w-3.5" />
                    <span>
                      {isWeekly
                        ? `تابلوی زنده هفتگی کالشی (${weeklySeriesLabel} · قفل تسویه ۱۷:۰۰ نیویورک)`
                        : dailySeriesLabel === weeklySeriesLabel
                        ? `تابلوی زنده کالشی (${dailySeriesLabel} · قفل تسویه ۱۷:۰۰ نیویورک)`
                        : `تابلوی زنده کالشی (${dailySeriesLabel} روزانه ۱۷:۰۰ | ${weeklySeriesLabel} هفتگی)`}
                    </span>
                    {liveBoard?.markets && liveBoard.markets.length > 0 && (
                      <span className="rounded bg-amber-400/20 text-amber-300 px-1.5 py-0.2 font-mono text-[10px] ltr-num">
                        {liveBoard.markets.length}
                      </span>
                    )}
                  </button>

                  <button
                    type="button"
                    data-testid="kalshi-tab-simulator"
                    onClick={() => {
                      setUserPickedTab(true);
                      setBoardTab('simulator');
                    }}
                    className={`px-3 py-1.5 rounded-lg font-extrabold inline-flex items-center gap-1.5 transition ${
                      boardTab === 'simulator'
                        ? 'bg-slate-900 text-amber-300 shadow-xs'
                        : 'text-slate-700 hover:text-slate-950'
                    }`}
                  >
                    <Calculator className="h-3.5 w-3.5" />
                    <span>نردبان شبیه‌ساز اکسل ($250/$500/$1,000)</span>
                  </button>
                </div>

                {/* Quick 1-Click Open Kalshi Event Switcher Pills (Strictly 17:00 ET Filtered) */}
                {liveBoard?.open_events && liveBoard.open_events.length > 0 && (
                  <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
                    <span className="text-slate-500 font-bold">
                      {isWeekly ? 'رویدادهای باز ۱۷:۰۰ هفتگی کالشی:' : 'رویدادهای باز ۱۷:۰۰ کالشی:'}
                    </span>
                    {liveBoard.open_events.map((ev) => {
                      const isCurrent =
                        liveBoard.active_event?.event_ticker === ev.event_ticker;
                      const needsWeekly = Boolean(ev.requires_weekly_mode && !isWeekly);
                      return (
                        <button
                          key={ev.event_ticker}
                          type="button"
                          data-testid={`kalshi-open-event-btn-${ev.event_ticker}`}
                          onClick={() => {
                            if (needsWeekly && onSwitchTimeframe) {
                              onSwitchTimeframe('weekly', ev.settlement_date || undefined);
                              return;
                            }
                            setSelectedEventTicker(ev.event_ticker);
                            setUserPickedTab(true);
                            setBoardTab('live_board');
                          }}
                          title={
                            needsWeekly
                              ? 'قرارداد چندروزه هفتگی — کلیک برای سوییچ مستقیم به حالت هفتگی WEEKLY'
                              : undefined
                          }
                          className={`px-2.5 py-1 rounded-lg border font-mono text-[11px] font-extrabold inline-flex items-center gap-1 transition ${
                            isCurrent
                              ? 'bg-emerald-600 text-white border-emerald-700 shadow-2xs'
                              : needsWeekly
                              ? 'bg-indigo-50 hover:bg-indigo-100 text-indigo-900 border-indigo-300'
                              : 'bg-emerald-50 hover:bg-emerald-100 text-emerald-900 border-emerald-300'
                          }`}
                        >
                          {needsWeekly && <span className="font-sans text-[10px]">📆 WEEKLY:</span>}
                          <span className="ltr-num">{ev.event_ticker}</span>
                          {ev.settlement_date && (
                            <span className="text-[10px] opacity-85 ltr-num">
                              ({ev.settlement_date})
                            </span>
                          )}
                        </button>
                      );
                    })}
                    {selectedEventTicker && (
                      <button
                        type="button"
                        onClick={() => setSelectedEventTicker(null)}
                        className="px-2 py-1 rounded border border-slate-300 bg-white text-[10px] font-bold text-slate-600 hover:bg-slate-50"
                      >
                        تطبیق خودکار هدف
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* TAB 1: LIVE KALSHI MARKET BOARD + BARBELL 70/30 EXECUTION CARD */}
              {boardTab === 'live_board' && (
                <div data-testid="kalshi-live-board-view" className="space-y-3">
                  {/* Event Status / 17:00 ET Lock / Horizon Protection Banner */}
                  {liveBoard?.market_board_message && (
                    <div
                      data-testid="kalshi-board-status-banner"
                      className={`rounded-xl border px-3 py-2.5 text-xs flex flex-wrap items-center justify-between gap-2 ${
                        liveBoard.market_board_status === 'horizon_mismatch_use_weekly'
                          ? 'bg-indigo-50/95 border-indigo-300 text-indigo-950'
                          : liveBoard.market_board_status === 'intraday_hourly_filtered'
                          ? 'bg-rose-50/90 border-rose-300 text-rose-950'
                          : liveBoard.active_event?.is_open
                          ? 'bg-emerald-50/70 border-emerald-200 text-emerald-950'
                          : 'bg-amber-50/80 border-amber-200 text-amber-950'
                      }`}
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-bold">{liveBoard.market_board_message}</span>
                        <span className="inline-flex items-center gap-1 rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                          <span>17:00 ET Lock</span>
                          {(liveBoard.filtered_intraday_events_count ?? 0) > 0 && (
                            <span className="text-emerald-300">
                              ({liveBoard.filtered_intraday_events_count} ساعتی فیلتر شد)
                            </span>
                          )}
                        </span>
                        {liveBoard.weekly_anchor_note && (
                          <span
                            data-testid="kalshi-weekly-anchor-badge"
                            className="inline-flex items-center gap-1 rounded bg-indigo-100 border border-indigo-300 px-2 py-0.5 text-[10px] font-extrabold text-indigo-900"
                          >
                            اتصال هوشمند هفتگی ۱۷:۰۰
                          </span>
                        )}
                        {liveBoard.active_event && (
                          <a
                            href={liveBoard.active_event.kalshi_url}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 rounded bg-white border border-slate-300 px-2 py-0.5 font-mono text-[11px] font-extrabold text-sky-800 hover:underline ltr-num"
                          >
                            <span>{liveBoard.active_event.event_ticker}</span>
                            <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </div>

                      {!liveBoard.active_event?.is_open && (
                        <div className="flex flex-wrap items-center gap-1.5">
                          {(liveBoard.market_board_status === 'horizon_mismatch_use_weekly' ||
                            liveBoard.suggest_switch_timeframe === 'weekly') &&
                            onSwitchTimeframe && (
                              <button
                                type="button"
                                data-testid="kalshi-switch-to-weekly-btn"
                                onClick={() =>
                                  onSwitchTimeframe(
                                    'weekly',
                                    liveBoard.blocked_weekly_event?.settlement_date || undefined
                                  )
                                }
                                className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white font-extrabold text-[11px] shadow-xs"
                              >
                                📆 سوییچ فوری به حالت هفتگی (WEEKLY · {weeklySeriesLabel})
                              </button>
                            )}
                          {liveBoard.open_events?.find((e) => !e.requires_weekly_mode) && (
                            <button
                              type="button"
                              onClick={() => {
                                const compat = liveBoard.open_events.find(
                                  (e) => !e.requires_weekly_mode
                                );
                                if (compat) setSelectedEventTicker(compat.event_ticker);
                              }}
                              className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-700 text-white font-bold text-[11px]"
                            >
                              سوییچ به تابلوی باز سازگار (
                              {
                                liveBoard.open_events.find((e) => !e.requires_weekly_mode)
                                  ?.event_ticker
                              }
                              )
                            </button>
                          )}
                          <button
                            type="button"
                            onClick={() => {
                              setUserPickedTab(true);
                              setBoardTab('simulator');
                            }}
                            className="px-2.5 py-1 rounded-lg bg-white border border-slate-300 text-slate-800 font-bold text-[11px]"
                          >
                            مشاهده نردبان شبیه‌ساز اکسل
                          </button>
                        </div>
                      )}
                    </div>
                  )}

                  {/* Duplicate Position Guard Warning Banner */}
                  {duplicateEventSummary.hasDuplicate && (
                    <div
                      data-testid="kalshi-duplicate-position-guard"
                      className="rounded-xl border-2 border-rose-400 bg-rose-50/95 px-3.5 py-2.5 text-xs text-rose-950 flex flex-wrap items-center justify-between gap-2 shadow-2xs"
                    >
                      <div className="flex items-center gap-2 font-extrabold">
                        <ShieldAlert className="h-4 w-4 text-rose-600 shrink-0" />
                        <span>
                          {duplicateEventSummary.warningMessage ||
                            'محافظ ضد بت تکراری فعال است: روی این رویداد از قبل سفارش باز یا پوزیشن فعال وجود دارد.'}
                        </span>
                      </div>
                      <span className="rounded bg-rose-600 text-white px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                        Duplicate Guard · 1-Order Lock
                      </span>
                    </div>
                  )}

                  {/* Primary Default Card: DUAL_ATM_PULLBACK_V1 (Leg 1 ATM ~50¢ No-TP + Leg 2 Resting Maker Pullback Limit Buy No-TP with 11:30 ET Auto-Expiry) */}
                  <CollapsibleBox
                    storageKey={`${storageKeyPrefix}_dual_atm_pullback_v1`}
                    testId="kalshi-dual-pullback-v1-card"
                    defaultExpanded={true}
                    className="rounded-xl border-2 border-emerald-600 bg-gradient-to-l from-emerald-50/95 via-white to-amber-50/60 shadow-xs overflow-hidden"
                    headerClassName="px-3 py-2.5 bg-emerald-50/90 hover:bg-emerald-100/60 transition-colors"
                    bodyClassName="p-3 border-t border-emerald-300/85 space-y-2.5"
                    icon={<Target className="h-4 w-4 text-emerald-700" />}
                    title={
                      <span data-testid="kalshi-dual-v1-badge">
                        🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)
                      </span>
                    }
                    summaryPills={
                      <>
                        {(dualRec?.regime_label_fa || dualRec?.sizing_regime_label_fa) && (
                          <span className="px-2 py-0.5 rounded bg-emerald-800 text-amber-200 border border-emerald-900 font-extrabold text-[10px]">
                            {dualRec?.regime_label_fa || dualRec?.sizing_regime_label_fa}
                          </span>
                        )}
                        <span className="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono font-extrabold text-[10px] ltr-num">
                          q={((dualRec?.signal_win_prob_q ?? ((kalshi?.aligned_count && kalshi?.total_twins) ? kalshi.aligned_count / kalshi.total_twins : 0.5)) * 100).toFixed(1)}% · T-Strike Only · Hold 17:00
                        </span>
                        <span
                          data-testid="kalshi-dual-v1-capital-split"
                          className="px-2 py-0.5 rounded bg-white text-slate-900 border border-emerald-300 font-mono font-extrabold text-[11px] ltr-num"
                        >
                          پرشده: ${(dualRec?.filled_cost_usd ?? 0).toFixed(2)} | رزرو لیمیت: $
                          {(dualRec?.reserved_limit_cost_usd ?? 0).toFixed(2)}
                        </span>
                      </>
                    }
                    headerRight={
                      <div className="flex flex-wrap items-center gap-2 text-[11px]">
                        {executionMode === 'live' && (
                          <label className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-300 bg-white px-2 py-1 font-extrabold text-emerald-950 cursor-pointer shadow-2xs">
                            <input
                              type="checkbox"
                              checked={s4MakerFirst}
                              onChange={(e) => setS4MakerFirst(e.target.checked)}
                              className="accent-emerald-600 h-3.5 w-3.5"
                            />
                            <span>Maker-First پله ۱ (ask-1¢)</span>
                          </label>
                        )}

                        <button
                          type="button"
                          onClick={handleExecuteDualPullbackClick}
                          disabled={!dualRec?.available || duplicateEventSummary.hasDuplicate}
                          data-testid="kalshi-execute-dual-v1-btn"
                          className={`px-3.5 py-1.5 rounded-lg font-extrabold inline-flex items-center gap-1.5 shadow-xs transition disabled:opacity-45 disabled:cursor-not-allowed ${
                            executionMode === 'live'
                              ? 'bg-rose-600 hover:bg-rose-700 text-white'
                              : 'bg-emerald-700 hover:bg-emerald-800 text-amber-200'
                          }`}
                        >
                          <Zap className="h-3.5 w-3.5" />
                          <span>
                            {duplicateEventSummary.hasDuplicate
                              ? 'مسدود (پوزیشن/سفارش باز)'
                              : !dualRec?.available
                              ? 'در انتظار ATM [38..64¢]'
                              : executionMode === 'live'
                              ? `اجرای ۲ پوزیشنی دقیق (${dualRec.legs.length} پله · LIVE)`
                              : `اجرای ۲ پوزیشنی دقیق (${dualRec.legs.length} پله · Dry-Run)`}
                          </span>
                        </button>
                      </div>
                    }
                  >
                    {dualRec?.available && dualRec.legs.length > 0 ? (
                      <div className="space-y-2.5 text-xs">
                        <div
                          className={`grid grid-cols-1 ${
                            dualRec.legs.length >= 2 ? 'lg:grid-cols-2' : 'lg:grid-cols-1'
                          } gap-2.5`}
                        >
                          {dualRec.legs.map((lg) => {
                            const isPullbackLeg = lg.role === 'pullback_limit';
                            return (
                              <div
                                key={lg.ticker}
                                data-testid={`kalshi-dual-v1-leg-${lg.role}`}
                                className={`rounded-xl border p-3 space-y-2 shadow-2xs ${
                                  isPullbackLeg
                                    ? 'border-amber-300 bg-amber-50/40'
                                    : 'border-emerald-300 bg-white'
                                }`}
                              >
                                <div className="flex items-center justify-between gap-1.5 flex-wrap">
                                  <span className="font-extrabold text-slate-900">
                                    {lg.role_label}
                                  </span>
                                  {isPullbackLeg ? (
                                    <span
                                      data-testid="kalshi-dual-v1-leg2-resting-badge"
                                      className="rounded bg-amber-200 border border-amber-400 text-amber-950 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num"
                                    >
                                      RESTING @ {lg.price_cents}¢ تا {lg.cancel_after_et || '11:30'} ET
                                    </span>
                                  ) : (
                                    <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                                      IMMEDIATE ATM · بدون TP
                                    </span>
                                  )}
                                </div>

                                <div className="flex items-center justify-between gap-2 flex-wrap">
                                  <div className="flex items-center gap-1.5">
                                    <span
                                      className={`px-2 py-0.5 rounded font-mono text-[10px] font-extrabold text-white ${
                                        lg.side === 'YES' ? 'bg-emerald-600' : 'bg-rose-600'
                                      }`}
                                    >
                                      {isPullbackLeg ? `LIMIT BUY ${lg.side}` : `BUY ${lg.side}`}
                                    </span>
                                    <span className="font-mono font-extrabold text-slate-950 text-xs ltr-num">
                                      {lg.strike_display}
                                    </span>
                                  </div>
                                  <span className="font-mono text-[10px] bg-white border border-slate-300 rounded px-1.5 py-0.5 text-slate-700 ltr-num">
                                    {lg.ticker}
                                  </span>
                                </div>

                                <div className="grid grid-cols-3 gap-1.5 text-[11px] font-mono ltr-num">
                                  <div className="rounded bg-white border border-slate-200 px-2 py-1">
                                    <div className="font-sans text-[9px] text-slate-500 font-bold">
                                      {isPullbackLeg ? 'لیمیت Maker (Bid/Ask فعلی)' : 'تعداد و قیمت ATM'}
                                    </div>
                                    <div className="font-extrabold text-slate-950">
                                      {lg.contracts}× @ {lg.price_cents}¢
                                      {isPullbackLeg && (
                                        <span className="text-[10px] text-slate-500 font-semibold">
                                          {' '}
                                          ({lg.bid_cents}/{lg.current_ask_cents}¢)
                                        </span>
                                      )}
                                    </div>
                                  </div>
                                  <div className="rounded bg-white border border-slate-200 px-2 py-1">
                                    <div className="font-sans text-[9px] text-slate-500 font-bold">
                                      Fair / Edge
                                    </div>
                                    <div className="font-extrabold text-emerald-700">
                                      {lg.fair_cents.toFixed(0)}¢ /{' '}
                                      {lg.net_edge_cents >= 0 ? '+' : ''}
                                      {lg.net_edge_cents.toFixed(1)}¢
                                    </div>
                                  </div>
                                  <div className="rounded bg-white border border-slate-200 px-2 py-1">
                                    <div className="font-sans text-[9px] text-slate-500 font-bold">
                                      {isPullbackLeg ? 'سرمایه رزرو لیمیت' : 'سرمایه پرشده فوری'}
                                    </div>
                                    <div
                                      className={`font-extrabold ${
                                        isPullbackLeg ? 'text-amber-900' : 'text-slate-950'
                                      }`}
                                    >
                                      $
                                      {(isPullbackLeg
                                        ? lg.reserved_limit_cost_usd
                                        : lg.total_cost_usd
                                      ).toFixed(2)}
                                    </div>
                                  </div>
                                </div>

                                <div className="pt-1 border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-1.5 text-[10px] font-bold">
                                  {isPullbackLeg ? (
                                    <>
                                      <span className="text-amber-950">
                                        🛡️ گارد زیر Bid ({lg.price_cents}¢ &lt; Bid {lg.bid_cents}¢) · ۷۵٪ تخفیف کارمزد Maker ($
                                        {(lg.planned_maker_fee_usd ?? 0).toFixed(2)})
                                      </span>
                                      <span className="text-slate-600">
                                        لغو خودکار ۱۱:۳۰ ET در صورت عدم پولبک ($0.00)
                                      </span>
                                    </>
                                  ) : (
                                    <>
                                      <span className="text-emerald-900">
                                        ✓ کلمپ ATM [42¢..60¢] · نگهداری ۱۰۰٪ تا تسویه ۱۷:۰۰ ($1.00 · کارمزد خروج صفر)
                                      </span>
                                      <span className="font-mono text-slate-600 ltr-num">
                                        Fee: ${lg.fee_dollars.toFixed(2)}
                                      </span>
                                    </>
                                  )}
                                </div>
                              </div>
                            );
                          })}
                        </div>

                        <div className="rounded-lg border border-emerald-200 bg-white/95 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                          <div className="flex flex-wrap items-center gap-2 font-bold text-slate-800">
                            <span>
                              سرمایه پرشده (پله ۱):{' '}
                              <b className="font-mono text-emerald-800 ltr-num">
                                ${(dualRec.filled_cost_usd ?? 0).toFixed(2)}
                              </b>
                            </span>
                            <span className="text-slate-300">|</span>
                            <span>
                              سرمایه رزرو لیمیت (پله ۲ تا ۱۱:۳۰ ET):{' '}
                              <b className="font-mono text-amber-900 ltr-num">
                                ${(dualRec.reserved_limit_cost_usd ?? 0).toFixed(2)}
                              </b>
                            </span>
                            <span className="text-slate-300">|</span>
                            <span>
                              جمع متعهدشده:{' '}
                              <b className="font-mono text-slate-950 ltr-num">
                                ${(dualRec.committed_total_cost_usd ?? 0).toFixed(2)}
                              </b>
                            </span>
                          </div>
                          <span className="font-mono text-[10px] text-slate-600 ltr-num">
                            B_eff: ${(dualRec.b_eff_usd ?? dualRec.effective_budget_usd ?? 0).toFixed(2)} (Max ${(dualRec.max_order_usd ?? 50).toFixed(2)}) · Payout Max: $
                            {(dualRec.total_max_payout_usd ?? dualRec.total_contracts ?? 0).toFixed(2)}
                          </span>
                        </div>
                      </div>
                    ) : (
                      <div
                        data-testid="kalshi-dual-v1-waiting-msg"
                        className="rounded-lg border border-amber-300 bg-amber-50/90 px-3 py-2.5 text-xs text-amber-950 font-bold flex flex-wrap items-center justify-between gap-2"
                      >
                        <span>
                          ⏳{' '}
                          {dualRec?.reason ||
                            'یک روز آینده (PENDING) یا رویداد باز ساعت ۱۷:۰۰ کالشی (KXBTCD) را انتخاب کنید تا پله ۱ ATM (~50¢) و پله ۲ لیمیت پولبک (انقضای ۱۱:۳۰ ET · بدون TP) محاسبه شوند.'}
                        </span>
                        {dualRec?.filter_diagnostics && (
                          <span className="font-mono text-[10px] bg-white border border-amber-300 rounded px-2 py-0.5 ltr-num">
                            رد &lt;38¢ لاتاری: {dualRec.filter_diagnostics.rejected_lottery_under_38_count ?? 0} · رد &gt;64¢ گران:{' '}
                            {dualRec.filter_diagnostics.rejected_expensive_over_64_count ?? 0} · رد B-bracket:{' '}
                            {dualRec.filter_diagnostics.rejected_bracket_count ?? 0}
                          </span>
                        )}
                      </div>
                    )}
                  </CollapsibleBox>

                  {/* Legacy Option (Collapsed): Strategy 4 Consensus-Adaptive Hybrid + EV/$ + Smart Free-Roll Exit */}
                  {s4Rec && (
                    <CollapsibleBox
                      storageKey={`${storageKeyPrefix}_strategy4_hybrid_freeroll_v1`}
                      testId="kalshi-strategy4-hybrid-card"
                      defaultExpanded={false}
                      className="rounded-xl border-2 border-indigo-500 bg-gradient-to-l from-indigo-50/95 via-white to-emerald-50/60 shadow-xs overflow-hidden"
                      headerClassName="px-3 py-2.5 bg-indigo-50/85 hover:bg-indigo-100/60 transition-colors"
                      bodyClassName="p-3 border-t border-indigo-300/80 space-y-2.5"
                      icon={<Sparkles className="h-4 w-4 text-indigo-700" />}
                      title={
                        <span>
                          ★ استراتژی ۴ · هیبرید تطبیقی با قدرت توافق + خروج هوشمند Free-Roll (۱۴¢ تا ۶۲¢)
                        </span>
                      }
                      summaryPills={
                        <>
                          <span className="px-2 py-0.5 rounded bg-indigo-700 text-amber-200 border border-indigo-800 font-extrabold text-[11px]">
                            {s4Rec.layout_label_fa}
                          </span>
                          <span className="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono font-extrabold text-[10px] ltr-num">
                            [14¢..62¢] · EV/$ ≥ +{Math.round((s4Rec.min_ev_per_dollar || 0.15) * 100)}%
                          </span>
                          {s4Rec.waterfall_reallocated && (
                            <span
                              data-testid="kalshi-s4-waterfall-badge"
                              className="px-2 py-0.5 rounded bg-amber-100 text-amber-950 border border-amber-300 font-extrabold text-[10px]"
                            >
                              🌊 بازتوزیع آبشاری ({toPersianDigits(s4Rec.active_split_label)})
                            </span>
                          )}
                          {s4Rec.available && (
                            <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-950 border border-emerald-300 font-mono font-extrabold text-[11px] ltr-num">
                              {s4Rec.legs.length} پله · ${s4Rec.total_cost_usd.toFixed(2)} / $
                              {s4Rec.effective_budget_usd.toFixed(2)}
                            </span>
                          )}
                        </>
                      }
                      headerRight={
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <label className="inline-flex items-center gap-1.5 rounded-lg border border-amber-300 bg-white px-2 py-1 font-extrabold text-amber-950 cursor-pointer shadow-2xs">
                            <input
                              type="checkbox"
                              data-testid="kalshi-s4-freeroll-checkbox"
                              checked={s4AutoTpFreeRoll}
                              onChange={(e) => setS4AutoTpFreeRoll(e.target.checked)}
                              className="accent-amber-600 h-3.5 w-3.5"
                            />
                            <span>خروج Free-Roll</span>
                          </label>

                          {executionMode === 'live' && (
                            <label className="inline-flex items-center gap-1.5 rounded-lg border border-indigo-300 bg-white px-2 py-1 font-extrabold text-indigo-950 cursor-pointer shadow-2xs">
                              <input
                                type="checkbox"
                                data-testid="kalshi-s4-maker-checkbox"
                                checked={s4MakerFirst}
                                onChange={(e) => setS4MakerFirst(e.target.checked)}
                                className="accent-indigo-600 h-3.5 w-3.5"
                              />
                              <span>Maker-First (ask-1¢)</span>
                            </label>
                          )}

                          <button
                            type="button"
                            onClick={handleExecuteStrategy4Click}
                            disabled={!s4Rec.available || duplicateEventSummary.hasDuplicate}
                            data-testid="kalshi-execute-strategy4-btn"
                            className={`px-3.5 py-1.5 rounded-lg font-extrabold inline-flex items-center gap-1.5 shadow-xs transition disabled:opacity-45 disabled:cursor-not-allowed ${
                              executionMode === 'live'
                                ? 'bg-rose-600 hover:bg-rose-700 text-white'
                                : 'bg-indigo-700 hover:bg-indigo-800 text-amber-200'
                            }`}
                          >
                            <Zap className="h-3.5 w-3.5" />
                            <span>
                              {duplicateEventSummary.hasDuplicate
                                ? 'مسدود (پوزیشن/سفارش باز)'
                                : !s4Rec.available
                                ? 'WAITING_FOR_EDGE'
                                : executionMode === 'live'
                                ? `اجرای سبد استراتژی ۴ (${s4Rec.legs.length} پله · LIVE)`
                                : `اجرای سبد استراتژی ۴ (${s4Rec.legs.length} پله · Dry-Run)`}
                            </span>
                          </button>
                        </div>
                      }
                    >
                      {s4Rec.available && s4Rec.legs.length > 0 ? (
                        <div className="space-y-2.5 text-xs">
                          <div
                            className={`grid grid-cols-1 ${
                              s4Rec.legs.length >= 3
                                ? 'lg:grid-cols-3'
                                : s4Rec.legs.length === 2
                                ? 'lg:grid-cols-2'
                                : 'lg:grid-cols-1'
                            } gap-2.5`}
                          >
                            {s4Rec.legs.map((lg) => {
                              const frCnt = s4AutoTpFreeRoll
                                ? lg.planned_freeroll_contracts ?? lg.freeroll_contracts
                                : 0;
                              const rnCnt = s4AutoTpFreeRoll
                                ? lg.planned_runner_contracts ?? lg.runner_contracts
                                : lg.contracts;
                              const cardBorder =
                                lg.role === 'anchor_atm'
                                  ? 'border-teal-300 bg-white'
                                  : lg.role === 'accelerator'
                                  ? 'border-indigo-300 bg-white'
                                  : 'border-amber-400 bg-white';
                              return (
                                <div
                                  key={lg.ticker}
                                  data-testid={`kalshi-s4-leg-${lg.role}`}
                                  className={`rounded-xl border p-3 space-y-2 shadow-2xs ${cardBorder}`}
                                >
                                  <div className="flex items-center justify-between gap-1.5 flex-wrap">
                                    <span className="font-extrabold text-slate-900">
                                      {lg.role_label}
                                    </span>
                                    <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                                      EV/$: +{lg.ev_per_dollar_pct.toFixed(1)}%
                                    </span>
                                  </div>

                                  <div className="flex items-center justify-between gap-2 flex-wrap">
                                    <div className="flex items-center gap-1.5">
                                      <span
                                        className={`px-2 py-0.5 rounded font-mono text-[10px] font-extrabold text-white ${
                                          lg.side === 'YES' ? 'bg-emerald-600' : 'bg-rose-600'
                                        }`}
                                      >
                                        BUY {lg.side}
                                      </span>
                                      <span className="font-mono font-extrabold text-slate-950 text-xs ltr-num">
                                        {lg.strike_display}
                                      </span>
                                    </div>
                                    <span className="font-mono text-[10px] bg-slate-100 border border-slate-300 rounded px-1.5 py-0.5 text-slate-700 ltr-num">
                                      {lg.ticker}
                                    </span>
                                  </div>

                                  <div className="grid grid-cols-3 gap-1.5 text-[11px] font-mono ltr-num">
                                    <div className="rounded bg-slate-50 border border-slate-200 px-2 py-1">
                                      <div className="font-sans text-[9px] text-slate-500 font-bold">
                                        تعداد و قیمت
                                      </div>
                                      <div className="font-extrabold text-slate-950">
                                        {lg.contracts}× @ {lg.price_cents}¢
                                      </div>
                                    </div>
                                    <div className="rounded bg-slate-50 border border-slate-200 px-2 py-1">
                                      <div className="font-sans text-[9px] text-slate-500 font-bold">
                                        Fair / Edge
                                      </div>
                                      <div className="font-extrabold text-emerald-700">
                                        {lg.fair_cents.toFixed(0)}¢ / +{lg.net_edge_cents.toFixed(1)}¢
                                      </div>
                                    </div>
                                    <div className="rounded bg-slate-50 border border-slate-200 px-2 py-1">
                                      <div className="font-sans text-[9px] text-slate-500 font-bold">
                                        هزینه کل
                                      </div>
                                      <div className="font-extrabold text-slate-950">
                                        ${lg.total_cost_usd.toFixed(2)}
                                      </div>
                                    </div>
                                  </div>

                                  {/* Smart Free-Roll vs Convex Runner Exit Breakdown */}
                                  <div className="pt-1 border-t border-slate-100 flex flex-wrap items-center gap-1.5 text-[10px] font-bold">
                                    {lg.role === 'anchor_atm' && s4AutoTpFreeRoll ? (
                                      <>
                                        <span
                                          data-testid="kalshi-s4-freeroll-pill"
                                          className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5"
                                        >
                                          🎯 Free-Roll اصل پول:{' '}
                                          <span className="font-mono ltr-num">
                                            {frCnt}× @ {lg.suggested_auto_tp_cents}¢
                                          </span>
                                        </span>
                                        <span
                                          data-testid="kalshi-s4-runner-pill"
                                          className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5"
                                        >
                                          🚀 Runner رایگان:{' '}
                                          <span className="font-mono ltr-num">
                                            {rnCnt}× ➔ $1.00
                                          </span>
                                        </span>
                                      </>
                                    ) : s4AutoTpFreeRoll ? (
                                      <span className="rounded bg-indigo-50 border border-indigo-200 text-indigo-950 px-2 py-0.5">
                                        {lg.role === 'convex_runner'
                                          ? `🚀 Convex Runner جهش ۳ تا ۶ برابری: ${lg.contracts}× @ ${lg.suggested_auto_tp_cents}¢ / تسویه $1.00`
                                          : `🚀 سقف سود محافظتی Accelerator: ${lg.contracts}× @ ${lg.suggested_auto_tp_cents}¢`}
                                      </span>
                                    ) : (
                                      <span className="rounded bg-emerald-50 border border-emerald-200 text-emerald-900 px-2 py-0.5">
                                        ✓ نگهداری ۱۰۰٪ تا تسویه ساعت ۱۷:۰۰ ($1.00)
                                      </span>
                                    )}
                                  </div>
                                </div>
                              );
                            })}
                          </div>

                          <div className="rounded-lg border border-indigo-200 bg-white/90 px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                            <span className="font-bold text-slate-700">
                              جمع کل سبد استراتژی ۴ ({s4Rec.total_contracts} قرارداد در {s4Rec.legs.length} پله یکتا):{' '}
                              <b className="font-mono text-slate-950 ltr-num">
                                ${s4Rec.total_cost_usd.toFixed(2)}
                              </b>{' '}
                              (کارمزد: <span className="font-mono ltr-num">${s4Rec.total_fee_usd.toFixed(2)}</span>)
                              {' · '}سقف تسویه ۱۷:۰۰:{' '}
                              <b className="font-mono text-emerald-700 ltr-num">
                                ${s4Rec.total_max_payout_usd.toFixed(2)} (+${s4Rec.total_max_profit_usd.toFixed(2)})
                              </b>
                            </span>
                            <span className="font-mono text-[10px] text-slate-500 ltr-num">
                              Cap: ${s4Rec.effective_budget_usd.toFixed(2)} (Max ${s4Rec.max_order_usd.toFixed(2)})
                            </span>
                          </div>
                        </div>
                      ) : (
                        <div
                          data-testid="kalshi-s4-waiting-msg"
                          className="rounded-lg border border-amber-300 bg-amber-50/90 px-3 py-2.5 text-xs text-amber-950 font-bold flex flex-wrap items-center justify-between gap-2"
                        >
                          <span>
                            ⏳ {s4Rec.reason || 'در انتظار استرایک واجد شرایط در بازه [۱۴¢ تا ۶۲¢] با EV/$ ≥ +15%'}
                          </span>
                          {s4Rec.filter_diagnostics && (
                            <span className="font-mono text-[10px] bg-white border border-amber-300 rounded px-2 py-0.5 ltr-num">
                              رد &gt;62¢/&lt;14¢: {s4Rec.filter_diagnostics.rejected_ask_clamp_count} · رد اسپرد:{' '}
                              {s4Rec.filter_diagnostics.rejected_spread_count} · رد EV/$:{' '}
                              {s4Rec.filter_diagnostics.rejected_ev_or_edge_count}
                            </span>
                          )}
                        </div>
                      )}
                    </CollapsibleBox>
                  )}

                  {/* Secondary Option: Simple 1-Order ATM Direct 17:00 (Hold to Settlement) */}
                  <CollapsibleBox
                    storageKey={`${storageKeyPrefix}_atm_direct_1700_v1`}
                    testId="kalshi-atm-direct-card"
                    defaultExpanded={false}
                    className="rounded-xl border-2 border-emerald-500 bg-gradient-to-l from-emerald-50/95 via-white to-teal-50/60 shadow-xs overflow-hidden"
                    headerClassName="px-3 py-2.5 bg-emerald-50/80 hover:bg-emerald-100/60 transition-colors"
                    bodyClassName="p-3 border-t border-emerald-300/80 space-y-2.5"
                    icon={<Target className="h-4 w-4 text-emerald-700" />}
                    title={
                      <span>
                        تک‌سفارش مستقیم هم‌تراز قیمت پایه (ATM Direct 17:00 · نگهداری تا تسویه نقدی ۱۷:۰۰)
                      </span>
                    }
                    summaryPills={
                      <>
                        {sourceMode === 'auto' ? (
                          <span
                            className={`px-2 py-0.5 rounded font-mono font-extrabold text-[11px] border ${
                              isFull3of3Active
                                ? 'bg-emerald-700 text-amber-200 border-emerald-800'
                                : 'bg-amber-100 text-amber-950 border-amber-300'
                            }`}
                          >
                            {isFull3of3Active
                              ? `توافق کامل ${consensusAgreeVal} از ${consensusTotalVal} ★`
                              : `توافق ${consensusAgreeVal} از ${consensusTotalVal}`}
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-950 border border-sky-300 font-bold text-[11px]">
                            تغذیه مستقیم فیلتر دستی
                          </span>
                        )}
                        {atmRec?.available && atmRec.ticker && (
                          <span className="px-2 py-0.5 rounded bg-slate-900 text-emerald-300 font-mono font-extrabold text-[11px] ltr-num">
                            1× {atmRec.side} · {atmRec.ticker} @ {atmPriceOverride ?? atmRec.price_cents}¢
                          </span>
                        )}
                        <span className="px-2 py-0.5 rounded bg-white text-emerald-900 border border-emerald-300 font-bold text-[10px]">
                          Auto-TP خاموش · Hold to 17:00 ET
                        </span>
                      </>
                    }
                    headerRight={
                      <div className="flex flex-wrap items-center gap-2.5 text-[11px]">
                        {sourceMode === 'auto' && (
                          <label
                            data-testid="kalshi-lock-3of3-label"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-400 bg-white px-2.5 py-1 font-extrabold text-emerald-950 cursor-pointer shadow-2xs"
                          >
                            <input
                              type="checkbox"
                              data-testid="kalshi-lock-3of3-checkbox"
                              checked={lock3of3}
                              onChange={(e) => setLock3of3(e.target.checked)}
                              className="accent-emerald-600 h-3.5 w-3.5"
                            />
                            <span>قفل ورود فقط در توافق کامل ۳ از ۳ ★</span>
                          </label>
                        )}

                        <button
                          type="button"
                          onClick={handleExecuteAtmClick}
                          disabled={
                            !atmRec?.available ||
                            duplicateEventSummary.hasDuplicate ||
                            isAtmBlockedBy3of3Lock
                          }
                          data-testid="kalshi-execute-atm-btn"
                          className={`px-3.5 py-1.5 rounded-lg font-extrabold inline-flex items-center gap-1.5 shadow-xs transition disabled:opacity-45 disabled:cursor-not-allowed ${
                            executionMode === 'live'
                              ? 'bg-rose-600 hover:bg-rose-700 text-white'
                              : 'bg-emerald-700 hover:bg-emerald-800 text-white'
                          }`}
                        >
                          <Zap className="h-3.5 w-3.5" />
                          <span>
                            {duplicateEventSummary.hasDuplicate
                              ? 'مسدود (پوزیشن/سفارش باز روی رویداد)'
                              : isAtmBlockedBy3of3Lock
                              ? 'قفل ۳ از ۳ فعال است'
                              : executionMode === 'live'
                              ? 'بررسی و ثبت تک‌سفارش ATM (LIVE)'
                              : 'ثبت تک‌سفارش ATM 17:00 (Dry-Run)'}
                          </span>
                        </button>
                      </div>
                    }
                  >
                    {atmRec?.available && atmRec.ticker ? (
                      (() => {
                        const effAtmCount = Math.max(
                          1,
                          atmCountOverride ?? atmRec.contracts ?? 1
                        );
                        const effAtmPrice = Math.min(
                          99,
                          Math.max(1, atmPriceOverride ?? atmRec.price_cents ?? 50)
                        );
                        const atmFair = atmRec.fair_cents ?? 50;
                        const atmLiveMet = computeKalshiFeeAdjustedMetrics({
                          fairCents: atmFair,
                          priceCents: effAtmPrice,
                          contracts: effAtmCount,
                        });
                        const maxPayoutUsd = effAtmCount * 1.0;
                        const maxProfitUsd = Math.max(
                          0,
                          maxPayoutUsd - atmLiveMet.totalCostDollars
                        );
                        return (
                          <div className="space-y-2.5 text-xs">
                            {isAtmBlockedBy3of3Lock && (
                              <div
                                data-testid="kalshi-lock-3of3-warning"
                                className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-[11px] font-bold text-amber-950 flex flex-wrap items-center justify-between gap-2"
                              >
                                <span>
                                  {atmRec.lock_3of3_reason ||
                                    `وضعیت فعلی توافق ${consensusAgreeVal} از ${consensusTotalVal} است و «قفل ورود فقط در توافق کامل ۳ از ۳ ★» روشن است. برای اجازه ورود (با سایز ۵۰٪ در اکثریت ۲/۳) می‌توانید تیک قفل بالا را بردارید.`}
                                </span>
                              </div>
                            )}

                            <div className="rounded-xl border border-emerald-300 bg-white p-3 space-y-2.5">
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span
                                    className={`px-2.5 py-0.5 rounded-md font-mono font-extrabold text-xs text-white ${
                                      atmRec.side === 'YES' ? 'bg-emerald-600' : 'bg-rose-600'
                                    }`}
                                  >
                                    BUY {atmRec.side}
                                  </span>
                                  <span className="font-mono font-extrabold text-sm text-slate-950 ltr-num">
                                    {atmRec.strike_display}
                                  </span>
                                  <span className="font-mono font-bold text-[11px] bg-slate-100 border border-slate-300 rounded px-2 py-0.5 text-slate-800 ltr-num">
                                    {atmRec.ticker}
                                  </span>
                                  <span className="text-[11px] text-slate-600 font-bold">
                                    {atmRec.predicted_dir === 'UP'
                                      ? `(توافق UP ➔ نزدیک‌ترین استرایک ≤ P₀ $${formatPrice(
                                          atmRec.base_price
                                        )} · سقف خرید ≤ ${atmRec.max_buy_price_cents}¢)`
                                      : `(توافق DOWN ➔ نزدیک‌ترین استرایک ≥ P₀ $${formatPrice(
                                          atmRec.base_price
                                        )} · سقف خرید ≤ ${atmRec.max_buy_price_cents}¢)`}
                                  </span>
                                </div>

                                <span className="rounded-lg bg-emerald-100 border border-emerald-300 px-2.5 py-0.5 text-[11px] font-extrabold text-emerald-950">
                                  {atmRec.sizing_tier_label}
                                </span>
                              </div>

                              <div className="grid grid-cols-2 sm:grid-cols-5 gap-2 text-[11px] font-mono ltr-num">
                                <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
                                  <div className="font-sans text-[10px] text-slate-500 font-bold">
                                    ارزش منصفانه (1/K)
                                  </div>
                                  <div className="font-extrabold text-slate-950 text-xs">
                                    {atmFair.toFixed(1)}¢{' '}
                                    <span className="text-[10px] text-slate-500">
                                      ({atmRec.win_twins}/{atmRec.total_twins})
                                    </span>
                                  </div>
                                </div>

                                <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
                                  <div className="font-sans text-[10px] text-slate-500 font-bold">
                                    لبه خالص پس از کارمزد
                                  </div>
                                  <div className="font-extrabold text-emerald-700 text-xs">
                                    {atmLiveMet.netEdgeCents >= 0 ? '+' : ''}
                                    {atmLiveMet.netEdgeCents.toFixed(1)}¢
                                  </div>
                                </div>

                                <div className="rounded-lg bg-slate-50 border border-slate-200 px-2.5 py-1.5">
                                  <div className="font-sans text-[10px] text-slate-500 font-bold">
                                    هزینه کل + کارمزد Taker
                                  </div>
                                  <div className="font-extrabold text-slate-950 text-xs">
                                    ${atmLiveMet.totalCostDollars.toFixed(2)}{' '}
                                    <span className="text-[10px] text-slate-500">
                                      (Fee ${atmLiveMet.activeFeeDollars.toFixed(2)})
                                    </span>
                                  </div>
                                </div>

                                <div className="rounded-lg bg-emerald-50/70 border border-emerald-200 px-2.5 py-1.5">
                                  <div className="font-sans text-[10px] text-emerald-800 font-bold">
                                    تسویه نقدی ۱۷:۰۰ (Payout)
                                  </div>
                                  <div className="font-extrabold text-emerald-900 text-xs">
                                    ${maxPayoutUsd.toFixed(2)}{' '}
                                    <span className="text-[10px] text-emerald-700">
                                      (+${maxProfitUsd.toFixed(2)})
                                    </span>
                                  </div>
                                </div>

                                <div className="rounded-lg bg-indigo-50/70 border border-indigo-200 px-2.5 py-1.5 col-span-2 sm:col-span-1">
                                  <div className="font-sans text-[10px] text-indigo-800 font-bold">
                                    سایزبندی ۲ پله‌ای ثابت
                                  </div>
                                  <div className="font-extrabold text-indigo-950 text-[11px]">
                                    100%: {atmRec.contracts_100pct}× · 50%: {atmRec.contracts_50pct}×
                                  </div>
                                </div>
                              </div>

                              <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-[11px]">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="text-slate-700 font-bold">تعداد قرارداد:</span>
                                  <input
                                    dir="ltr"
                                    type="number"
                                    min={1}
                                    data-testid="kalshi-atm-count-input"
                                    value={effAtmCount}
                                    onChange={(e) =>
                                      setAtmCountOverride(
                                        Math.max(1, Math.floor(Number(e.target.value) || 1))
                                      )
                                    }
                                    className="h-7 w-18 rounded-lg border border-slate-300 bg-white px-2 font-mono font-extrabold text-center text-slate-950"
                                  />
                                  <span className="text-slate-700 font-bold">قیمت خرید (¢):</span>
                                  <input
                                    dir="ltr"
                                    type="number"
                                    min={1}
                                    max={99}
                                    data-testid="kalshi-atm-price-input"
                                    value={effAtmPrice}
                                    onChange={(e) =>
                                      setAtmPriceOverride(
                                        Math.min(
                                          99,
                                          Math.max(1, Math.round(Number(e.target.value) || 1))
                                        )
                                      )
                                    }
                                    className="h-7 w-16 rounded-lg border border-slate-300 bg-white px-2 font-mono font-extrabold text-center text-slate-950"
                                  />
                                  {(atmCountOverride !== null || atmPriceOverride !== null) && (
                                    <button
                                      type="button"
                                      onClick={() => {
                                        setAtmCountOverride(null);
                                        setAtmPriceOverride(null);
                                      }}
                                      className="px-2 py-1 rounded border border-slate-300 bg-slate-50 hover:bg-slate-100 text-[10px] font-bold text-slate-600"
                                    >
                                      بازنشانی سایز خودکار
                                    </button>
                                  )}
                                </div>

                                <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-900 bg-emerald-50 border border-emerald-200 rounded-lg px-2.5 py-1">
                                  <ShieldCheck className="h-3.5 w-3.5 text-emerald-700" />
                                  <span>
                                    استراتژی اتمیک Hold-to-17:00: بدون سفارش فروش معلق و بدون ریسک نیمه‌پر
                                  </span>
                                </span>
                              </div>
                            </div>
                          </div>
                        );
                      })()
                    ) : (
                      <div
                        data-testid="kalshi-atm-unavailable-msg"
                        className="rounded-lg border border-slate-200 bg-white/90 px-3 py-2.5 text-xs text-slate-700 font-bold"
                      >
                        {atmRec?.reason ||
                          'هیچ استرایک هم‌تراز P₀ با Net Edge مثبت و قیمت خرید ≤ 75¢ در تابلوی فعلی یافت نشد.'}
                      </div>
                    )}
                  </CollapsibleBox>

                  {/* Live Kalshi Strikes Table */}
                  {liveBoard?.markets && liveBoard.markets.length > 0 && (
                    <CollapsibleBox
                      storageKey={`${storageKeyPrefix}_strikes_table`}
                      defaultExpanded={true}
                      bodyClassName="p-0 border-t border-slate-200"
                      icon={<Radio className="h-4 w-4 text-emerald-700" />}
                      title={
                        <span>
                          استرایک‌های واقعی کالشی · تطبیق مستقیم با{' '}
                          <span className="font-mono ltr-num">N={kalshi.total_twins}</span> همزاد اکسل
                        </span>
                      }
                      summaryPills={
                        <>
                          {liveBoard.active_event?.event_ticker && (
                            <span className="px-2 py-0.5 rounded bg-slate-900 text-amber-300 font-mono font-bold ltr-num">
                              {liveBoard.active_event.event_ticker}
                            </span>
                          )}
                          <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-900 border border-emerald-200 font-mono font-bold ltr-num">
                            {visibleLiveMarkets.length}/{liveBoard.markets.length} استرایک
                          </span>
                          <span className="px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-mono ltr-num">
                            {kalshi.up_twins}U + {kalshi.down_twins}D
                          </span>
                        </>
                      }
                      headerRight={
                        <div className="flex flex-wrap items-center gap-2">
                          <div className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white p-0.5 text-[11px]">
                            <span className="px-1.5 text-slate-600 font-bold">سمت نمایش Net Edge:</span>
                            <button
                              type="button"
                              onClick={() => setEdgeSide('YES')}
                              className={`px-2 py-0.5 rounded font-extrabold ${
                                edgeSide === 'YES'
                                  ? 'bg-emerald-600 text-white'
                                  : 'text-slate-600 hover:text-slate-900'
                              }`}
                            >
                              YES
                            </button>
                            <button
                              type="button"
                              onClick={() => setEdgeSide('NO')}
                              className={`px-2 py-0.5 rounded font-extrabold ${
                                edgeSide === 'NO'
                                  ? 'bg-rose-600 text-white'
                                  : 'text-slate-600 hover:text-slate-900'
                              }`}
                            >
                              NO
                            </button>
                          </div>

                          {liveBoard.markets.length > visibleLiveMarkets.length ||
                          showAllLiveStrikes ? (
                            <button
                              type="button"
                              onClick={() => setShowAllLiveStrikes((v) => !v)}
                              className="px-2.5 py-1 rounded-lg border border-slate-300 bg-white hover:bg-slate-100 text-[11px] font-bold text-slate-700"
                            >
                              {showAllLiveStrikes
                                ? 'فقط استرایک‌های نزدیک قیمت / نقدشونده'
                                : `نمایش همه استرایک‌ها (${liveBoard.markets.length})`}
                            </button>
                          ) : null}
                        </div>
                      }
                    >
                      <div className="overflow-x-auto">
                        <table className="w-full text-xs text-right border-collapse" dir="rtl">
                          <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[11px] font-extrabold">
                            <tr>
                              <th className="px-2.5 py-2 text-right">تیکر رسمی و استرایک کالشی</th>
                              <th className="px-2 py-2 text-center text-emerald-800">
                                YES Bid / Ask
                              </th>
                              <th className="px-2 py-2 text-center text-rose-800">NO Bid / Ask</th>
                              <th className="px-2 py-2 text-center">حجم</th>
                              <th className="px-2.5 py-2 text-center">
                                ارزش منصفانه اکسل ({edgeSide} · 1/K)
                              </th>
                              <th className="px-2.5 py-2 text-center">
                                کارمزد، Net Edge و EV/$ ({edgeSide})
                              </th>
                              <th className="px-2.5 py-2 text-center">
                                <span dir="ltr" className="ltr-num">
                                  ¼Kelly %
                                </span>{' '}
                                (قرارداد پیشنهادی)
                              </th>
                              <th className="px-2.5 py-2 text-center">ثبت سریع سفارش</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100">
                            {visibleLiveMarkets.map((mkt) => {
                              const sideMet =
                                edgeSide === 'YES' ? mkt.yes_metrics : mkt.no_metrics;
                              const fairSideCents =
                                edgeSide === 'YES' ? mkt.fair_yes_cents : mkt.fair_no_cents;
                              const winSideCnt =
                                edgeSide === 'YES' ? mkt.yes_win_count : mkt.no_win_count;
                              const sideEvPerDollar =
                                edgeSide === 'YES' ? mkt.yes_ev_per_dollar : mkt.no_ev_per_dollar;
                              const s4LegMatch = s4Rec?.legs?.find((l) => l.ticker === mkt.ticker);
                              const isAtm =
                                Boolean(atmRec?.available && atmRec?.ticker === mkt.ticker);
                              const isAnchor =
                                bbRec?.safe_anchor?.ticker === mkt.ticker;
                              const isSniper =
                                bbRec?.sniper_leg?.ticker === mkt.ticker;
                              const posNet = sideMet.is_positive_net_edge;

                              return (
                                <React.Fragment key={mkt.ticker}>
                                  <tr
                                    className={`transition-colors ${
                                      s4LegMatch
                                        ? 'bg-indigo-50/90 hover:bg-indigo-100/75'
                                        : isAtm
                                        ? 'bg-emerald-100/80 hover:bg-emerald-100'
                                        : isAnchor || isSniper
                                        ? 'bg-amber-50/80 hover:bg-amber-100/60'
                                        : posNet
                                        ? 'bg-emerald-50/60 hover:bg-emerald-100/50'
                                        : 'bg-white hover:bg-slate-50'
                                    }`}
                                  >
                                    {/* 1. Official Ticker & Strike + Link + Book Depth Button */}
                                    <td className="px-2.5 py-2 whitespace-nowrap">
                                      <div className="flex items-center gap-1.5 flex-wrap">
                                        <span className="font-mono font-extrabold text-slate-950 ltr-num">
                                          {mkt.strike_display}
                                        </span>
                                        <a
                                          href={mkt.kalshi_url}
                                          target="_blank"
                                          rel="noreferrer"
                                          title="مشاهده مستقیم در سایت Kalshi.com"
                                          className="inline-flex items-center gap-0.5 font-mono text-[10px] text-sky-700 hover:underline ltr-num"
                                        >
                                          <span>{mkt.ticker}</span>
                                          <ExternalLink className="h-2.5 w-2.5" />
                                        </a>
                                        <button
                                          type="button"
                                          onClick={() => handleToggleInlineOrderbook(mkt.ticker)}
                                          className="px-1.5 py-0.2 rounded border border-slate-300 bg-white hover:bg-slate-100 text-[10px] font-bold text-slate-600 inline-flex items-center gap-0.5"
                                          title="مشاهده عمق لحظه‌ای اردربوک"
                                        >
                                          <BookOpen className="h-2.5 w-2.5" />
                                          <span>بوک</span>
                                        </button>
                                        {s4LegMatch && (
                                          <span className="rounded bg-indigo-700 text-amber-200 px-1.5 py-0.2 text-[9px] font-extrabold">
                                            ★ S4 پله {toPersianDigits(s4LegMatch.bucket_index)} (
                                            {toPersianDigits(s4LegMatch.weight_pct)}٪)
                                          </span>
                                        )}
                                        {isAtm && (
                                          <span className="rounded bg-emerald-700 text-amber-200 px-1.5 py-0.2 text-[9px] font-extrabold">
                                            ★ ATM 17:00
                                          </span>
                                        )}
                                        {isAnchor && (
                                          <span className="rounded bg-teal-600 text-white px-1.5 py-0.2 text-[9px] font-extrabold">
                                            باربل {toPersianDigits(effBarbellAnchorPct)}٪
                                          </span>
                                        )}
                                        {isSniper && effBarbellSniperPct > 0 && (
                                          <span className="rounded bg-indigo-600 text-white px-1.5 py-0.2 text-[9px] font-extrabold">
                                            اسنایپر {toPersianDigits(effBarbellSniperPct)}٪
                                          </span>
                                        )}
                                        {mkt.tags.map((tg) => (
                                          <span
                                            key={tg}
                                            className="rounded bg-amber-200 text-amber-950 px-1 py-0.2 font-mono text-[9px] font-extrabold"
                                          >
                                            ≈{tg}
                                          </span>
                                        ))}
                                        {!mkt.is_tradable && mkt.result && (
                                          <span className="rounded bg-slate-200 text-slate-800 px-1.5 py-0.2 font-mono text-[9px] font-extrabold uppercase">
                                            Settled: {mkt.result}
                                          </span>
                                        )}
                                      </div>
                                    </td>

                                    {/* 2. YES Bid / Ask */}
                                    <td className="px-2 py-2 text-center whitespace-nowrap font-mono ltr-num">
                                      <span className="text-slate-500">
                                        {formatCentsQuote(mkt.yes_bid_cents)}
                                      </span>
                                      <span className="text-slate-300 mx-0.5">/</span>
                                      <span className="font-extrabold text-emerald-800">
                                        {formatCentsQuote(mkt.yes_ask_cents)}
                                      </span>
                                    </td>

                                    {/* 3. NO Bid / Ask */}
                                    <td className="px-2 py-2 text-center whitespace-nowrap font-mono ltr-num">
                                      <span className="text-slate-500">
                                        {formatCentsQuote(mkt.no_bid_cents)}
                                      </span>
                                      <span className="text-slate-300 mx-0.5">/</span>
                                      <span className="font-extrabold text-rose-800">
                                        {formatCentsQuote(mkt.no_ask_cents)}
                                      </span>
                                    </td>

                                    {/* 4. Volume */}
                                    <td className="px-2 py-2 text-center whitespace-nowrap font-mono text-[11px] text-slate-600 ltr-num">
                                      {Math.round(mkt.volume).toLocaleString()}
                                    </td>

                                    {/* 5. Excel Twins Fair Value */}
                                    <td className="px-2.5 py-2 text-center whitespace-nowrap font-mono ltr-num">
                                      <span className="font-extrabold text-slate-950">
                                        {fairSideCents.toFixed(1)}¢
                                      </span>{' '}
                                      <span className="text-[10px] text-slate-500">
                                        ({winSideCnt}/{mkt.total_twins})
                                      </span>
                                    </td>

                                    {/* 6. Kalshi Fee, Net Edge & EV/$ */}
                                    <td className="px-2.5 py-2 text-center whitespace-nowrap font-mono ltr-num">
                                      {sideMet.valid_price && sideMet.net_edge_cents !== null ? (
                                        <div className="inline-flex flex-col items-center gap-0.5">
                                          <span
                                            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 text-[11px] font-extrabold ${
                                              posNet
                                                ? 'bg-emerald-600 text-white'
                                                : 'bg-slate-100 text-slate-600 border border-slate-200'
                                            }`}
                                          >
                                            <span>
                                              {sideMet.net_edge_cents >= 0 ? '+' : ''}
                                              {sideMet.net_edge_cents.toFixed(1)}¢
                                            </span>
                                            <span className="text-[9px] opacity-80">
                                              (Fee:{sideMet.fee_per_contract_cents.toFixed(1)}¢)
                                            </span>
                                          </span>
                                          {sideEvPerDollar !== undefined &&
                                            sideEvPerDollar !== null && (
                                              <span
                                                className={`text-[9px] font-extrabold ${
                                                  sideEvPerDollar >= 0.15
                                                    ? 'text-indigo-800'
                                                    : 'text-slate-400'
                                                }`}
                                              >
                                                EV/$: {sideEvPerDollar >= 0 ? '+' : ''}
                                                {(sideEvPerDollar * 100).toFixed(1)}%
                                              </span>
                                            )}
                                        </div>
                                      ) : (
                                        <span className="text-[10px] text-slate-400">بدون Ask</span>
                                      )}
                                    </td>

                                    {/* 7. Quarter-Kelly & Recommended Contracts (Consensus-Scaled) */}
                                    <td className="px-2.5 py-2 text-center whitespace-nowrap font-mono ltr-num">
                                      {posNet ? (
                                        <div className="inline-flex flex-col items-center gap-0.5">
                                          <div className="inline-flex items-center gap-1 text-[11px] font-extrabold text-emerald-900">
                                            <span>
                                              {(
                                                sideMet.adjusted_quarter_kelly_pct ??
                                                sideMet.quarter_kelly_pct
                                              ).toFixed(1)}
                                              %
                                            </span>
                                            {sideMet.recommended_contracts > 0 && (
                                              <span className="rounded bg-emerald-100 border border-emerald-300 px-1.5 py-0.2 text-[10px] font-extrabold">
                                                {sideMet.recommended_contracts}× قرارداد
                                              </span>
                                            )}
                                          </div>
                                          {effConsensusMult < 0.9999 && (
                                            <span
                                              data-testid={`kalshi-raw-kelly-sub-${mkt.ticker}`}
                                              className="text-[9px] font-normal text-slate-400"
                                            >
                                              خام 1.00x:{' '}
                                              {(
                                                sideMet.raw_quarter_kelly_pct ??
                                                sideMet.quarter_kelly_pct
                                              ).toFixed(1)}
                                              %
                                              {(sideMet.raw_recommended_contracts ?? 0) > 0
                                                ? ` · ${sideMet.raw_recommended_contracts}× قرارداد`
                                                : ''}
                                            </span>
                                          )}
                                        </div>
                                      ) : (
                                        <span className="text-[10px] text-slate-400">0.0%</span>
                                      )}
                                    </td>

                                    {/* 8. Quick Buy YES / Buy NO Action Buttons */}
                                    <td className="px-2.5 py-2 text-center whitespace-nowrap">
                                      <div className="inline-flex items-center gap-1">
                                        <button
                                          type="button"
                                          disabled={!mkt.is_tradable || duplicateEventSummary.hasDuplicate}
                                          onClick={() => handleOpenSingleOrderModal(mkt, 'YES', 'buy')}
                                          data-testid={`kalshi-buy-yes-${mkt.ticker}`}
                                          className="px-2 py-1 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-[10px] font-extrabold disabled:opacity-40"
                                        >
                                          خرید YES
                                        </button>
                                        <button
                                          type="button"
                                          disabled={!mkt.is_tradable || duplicateEventSummary.hasDuplicate}
                                          onClick={() => handleOpenSingleOrderModal(mkt, 'NO', 'buy')}
                                          data-testid={`kalshi-buy-no-${mkt.ticker}`}
                                          className="px-2 py-1 rounded bg-rose-600 hover:bg-rose-700 text-white text-[10px] font-extrabold disabled:opacity-40"
                                        >
                                          خرید NO
                                        </button>
                                      </div>
                                    </td>
                                  </tr>

                                  {/* Inline Live Orderbook Depth Drawer */}
                                  {inlineOrderbookTicker === mkt.ticker && (
                                    <tr className="bg-slate-900 text-slate-100">
                                      <td colSpan={8} className="px-3 py-2.5">
                                        {inlineOrderbook ? (
                                          <div className="flex flex-wrap items-center justify-between gap-3 text-[11px] font-mono ltr-num">
                                            <span className="font-extrabold text-amber-300">
                                              Orderbook {inlineOrderbook.ticker}:
                                            </span>
                                            <span>
                                              YES Bids:{' '}
                                              {inlineOrderbook.yes_bids
                                                .slice(0, 4)
                                                .map((l) => `${l.price_cents}¢(${l.count})`)
                                                .join(' · ') || '—'}
                                            </span>
                                            <span>
                                              YES Asks:{' '}
                                              {inlineOrderbook.yes_asks
                                                .slice(0, 4)
                                                .map((l) => `${l.price_cents}¢(${l.count})`)
                                                .join(' · ') || '—'}
                                            </span>
                                            <span>
                                              NO Asks:{' '}
                                              {inlineOrderbook.no_asks
                                                .slice(0, 4)
                                                .map((l) => `${l.price_cents}¢(${l.count})`)
                                                .join(' · ') || '—'}
                                            </span>
                                          </div>
                                        ) : (
                                          <div className="text-[11px] text-slate-300">
                                            در حال دریافت عمق لحظه‌ای اردربوک از کالشی...
                                          </div>
                                        )}
                                      </td>
                                    </tr>
                                  )}
                                </React.Fragment>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    </CollapsibleBox>
                  )}

                  {/* Secondary Collapsed Optional Section: Dynamic Consensus-Scaled Barbell Two-Leg Basket */}
                  {bbRec?.available && (bbRec.safe_anchor || bbRec.sniper_leg) && (
                    <CollapsibleBox
                      storageKey={`${storageKeyPrefix}_barbell_70_30_secondary_v2`}
                      testId="kalshi-barbell-execution-card"
                      defaultExpanded={false}
                      className="rounded-xl border border-slate-300 bg-slate-50/80 shadow-2xs overflow-hidden"
                      headerClassName="px-3 py-2 bg-slate-100/80 hover:bg-slate-200/60 transition-colors"
                      bodyClassName="p-3 border-t border-slate-200 space-y-2.5 bg-white"
                      icon={<Sparkles className="h-4 w-4 text-slate-600" />}
                      title={
                        <span className="text-slate-700">
                          بخش فرعی (اختیاری): سبد باربل {effBarbellSplitFa} هم‌جهت با سیگنال{' '}
                          <span className="font-mono">{kalshi.predicted_dir}</span> (خرید{' '}
                          <span className="font-mono">{bbRec.side}</span>)
                        </span>
                      }
                      summaryPills={
                        <>
                          {bbRec.safe_anchor && (
                            <span className="px-2 py-0.5 rounded bg-teal-50 text-teal-900 border border-teal-200 font-mono font-bold ltr-num">
                              {toPersianDigits(effBarbellAnchorPct)}٪: {bbRec.safe_anchor.ticker} @{' '}
                              {bbRec.safe_anchor.price_cents}¢ ({bbRec.safe_anchor.contracts}×)
                            </span>
                          )}
                          {bbRec.sniper_leg && effBarbellSniperPct > 0 ? (
                            <span className="px-2 py-0.5 rounded bg-indigo-50 text-indigo-900 border border-indigo-200 font-mono font-bold ltr-num">
                              {toPersianDigits(effBarbellSniperPct)}٪: {bbRec.sniper_leg.ticker} @{' '}
                              {bbRec.sniper_leg.price_cents}¢ ({bbRec.sniper_leg.contracts}×)
                            </span>
                          ) : effBarbellSniperPct === 0 ? (
                            <span className="px-2 py-0.5 rounded bg-rose-50 text-rose-900 border border-rose-200 font-bold text-[10px]">
                              ۰٪ اسنایپر (۰ قرارداد · فقط لنگر امن)
                            </span>
                          ) : null}
                        </>
                      }
                      headerRight={
                        <div className="flex flex-wrap items-center gap-2 text-[11px]">
                          <label className="inline-flex items-center gap-1.5 font-bold text-slate-700 cursor-pointer">
                            <input
                              type="checkbox"
                              checked={barbellAutoTp}
                              onChange={(e) => setBarbellAutoTp(e.target.checked)}
                              className="accent-amber-600"
                            />
                            <span>سفارش فروش حد سود (Auto-TP)</span>
                          </label>

                          <button
                            type="button"
                            onClick={handleExecuteBarbellClick}
                            disabled={duplicateEventSummary.hasDuplicate}
                            data-testid="kalshi-execute-barbell-btn"
                            className={`px-2.5 py-1 rounded-lg font-extrabold text-white inline-flex items-center gap-1.5 shadow-xs disabled:opacity-45 disabled:cursor-not-allowed ${
                              executionMode === 'live'
                                ? 'bg-rose-600 hover:bg-rose-700'
                                : 'bg-slate-700 hover:bg-slate-800 text-amber-200'
                            }`}
                          >
                            <Zap className="h-3.5 w-3.5" />
                            <span>
                              {executionMode === 'live'
                                ? `اجرای باربل ${effBarbellSplitFa} (LIVE)`
                                : `اجرای باربل ${effBarbellSplitFa} (Dry-Run)`}
                            </span>
                          </button>
                        </div>
                      }
                    >
                      {/* Inline Consensus-Scaled Barbell Split Status Badge & Toggle */}
                      <div
                        className={`rounded-lg border px-2.5 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px] ${consensusVisuals.barClass}`}
                      >
                        <div className="flex flex-wrap items-center gap-2">
                          <span
                            data-testid="kalshi-barbell-consensus-badge"
                            className={`inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-extrabold ${consensusVisuals.badgeClass}`}
                          >
                            <span>{consensusBadgeText}</span>
                          </span>
                          {!consensusSizingEnabled && (
                            <span className="rounded bg-slate-800 text-amber-300 px-2 py-0.5 text-[10px] font-extrabold">
                              غیرفعال · بازگشت به 1.00x و باربل ۷۰/۳۰
                            </span>
                          )}
                          <span className="font-mono text-[11px] opacity-90 ltr-num">
                            Budget: $
                            {(bbRec.total_budget_usd ?? bbRec.total_cost_usd ?? 0).toFixed(2)} / Cap: $
                            {(
                              bbRec.effective_max_budget_usd ??
                              (liveBoard?.sizing_context?.max_order_usd ??
                                kalshiStatus?.max_order_usd ??
                                50) * effConsensusMult
                            ).toFixed(2)}
                          </span>
                        </div>

                        <label className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-2 py-0.5 font-extrabold text-slate-900 cursor-pointer select-none shadow-2xs">
                          <input
                            type="checkbox"
                            data-testid="kalshi-barbell-consensus-checkbox"
                            checked={consensusSizingEnabled}
                            onChange={(e) => handleToggleConsensusSizing(e.target.checked)}
                            className={consensusVisuals.checkboxAccentClass}
                          />
                          <span>ضریب سایز هوشمند توافق</span>
                        </label>
                      </div>

                      <div className="grid grid-cols-1 lg:grid-cols-2 gap-2.5 text-xs">
                        {[
                          {
                            leg: bbRec.safe_anchor,
                            cntOv: anchorCountOverride,
                            setCntOv: setAnchorCountOverride,
                            prcOv: anchorPriceOverride,
                            setPrcOv: setAnchorPriceOverride,
                            tpOv: anchorTpCentsOverride,
                            setTpOv: setAnchorTpCentsOverride,
                            borderCls: 'border-teal-300 bg-teal-50/50',
                          },
                          {
                            leg: bbRec.sniper_leg,
                            cntOv: sniperCountOverride,
                            setCntOv: setSniperCountOverride,
                            prcOv: sniperPriceOverride,
                            setPrcOv: setSniperPriceOverride,
                            tpOv: sniperTpCentsOverride,
                            setTpOv: setSniperTpCentsOverride,
                            borderCls: 'border-indigo-300 bg-indigo-50/50',
                          },
                        ]
                          .filter((item) => item.leg !== null)
                          .map((item) => {
                            const lg = item.leg!;
                            const minAllowed = lg.weight_pct === 0 ? 0 : 1;
                            const effCnt = item.cntOv ?? lg.contracts;
                            const effPrc = item.prcOv ?? lg.price_cents;
                            const effTp =
                              item.tpOv ??
                              lg.suggested_auto_tp_cents ??
                              lg.auto_tp_cents ??
                              Math.min(99, effPrc + 5);
                            const liveMet = computeKalshiFeeAdjustedMetrics({
                              fairCents: lg.fair_cents,
                              priceCents: effPrc,
                              contracts: effCnt,
                            });
                            return (
                              <div
                                key={`${lg.role}-${lg.ticker}`}
                                className={`rounded-xl border p-2.5 space-y-2 ${
                                  effCnt === 0 ? 'border-slate-300 bg-slate-100/70 opacity-80' : item.borderCls
                                }`}
                              >
                                <div className="flex items-center justify-between gap-2 flex-wrap">
                                  <div className="flex items-center gap-1.5 flex-wrap">
                                    <span className="font-extrabold text-slate-900">
                                      {lg.role_label}
                                    </span>
                                    {effCnt === 0 && (
                                      <span
                                        data-testid="kalshi-barbell-zero-sniper-badge"
                                        className="rounded bg-rose-100 border border-rose-300 text-rose-900 px-1.5 py-0.2 text-[10px] font-extrabold"
                                      >
                                        ۰ قرارداد · فقط لنگر امن ۱۰۰/۰
                                      </span>
                                    )}
                                  </div>
                                  <span className="font-mono font-bold text-[11px] bg-white border border-slate-300 rounded px-2 py-0.5 ltr-num">
                                    {lg.ticker} ({lg.strike_display})
                                  </span>
                                </div>

                                <div className="flex flex-wrap items-center justify-between gap-2 text-[11px]">
                                  <div className="flex flex-wrap items-center gap-1.5">
                                    <span className="text-slate-600">تعداد:</span>
                                    <input
                                      dir="ltr"
                                      type="number"
                                      min={minAllowed}
                                      value={effCnt}
                                      onChange={(e) => {
                                        const parsed = Number(e.target.value);
                                        const safeVal = Number.isFinite(parsed)
                                          ? Math.max(minAllowed, Math.floor(parsed))
                                          : minAllowed;
                                        item.setCntOv(safeVal);
                                      }}
                                      className="h-6 w-16 rounded border border-slate-300 bg-white px-1.5 font-mono font-extrabold text-center"
                                    />
                                    {effConsensusMult < 0.9999 && (lg.raw_contracts ?? 0) > 0 && (
                                      <span className="font-mono text-[10px] text-slate-400 ltr-num">
                                        (خام 1.00x: {lg.raw_contracts}×)
                                      </span>
                                    )}
                                    <span className="text-slate-600">قیمت ¢:</span>
                                    <input
                                      dir="ltr"
                                      type="number"
                                      min={1}
                                      max={99}
                                      value={effPrc}
                                      onChange={(e) =>
                                        item.setPrcOv(
                                          Math.min(99, Math.max(1, Math.round(Number(e.target.value) || 1)))
                                        )
                                      }
                                      className="h-6 w-14 rounded border border-slate-300 bg-white px-1 font-mono font-bold text-center"
                                    />
                                    {barbellAutoTp && effCnt > 0 && (
                                      <>
                                        <span className="text-amber-800 font-bold">TP ¢:</span>
                                        <input
                                          dir="ltr"
                                          type="number"
                                          min={effPrc + 1}
                                          max={99}
                                          value={effTp}
                                          onChange={(e) =>
                                            item.setTpOv(
                                              Math.min(
                                                99,
                                                Math.max(effPrc + 1, Math.round(Number(e.target.value) || effPrc + 1))
                                              )
                                            )
                                          }
                                          className="h-6 w-14 rounded border border-amber-400 bg-white px-1 font-mono font-bold text-center"
                                        />
                                      </>
                                    )}
                                  </div>

                                  <div className="font-mono ltr-num text-[11px] font-bold text-slate-800">
                                    Fair:{lg.fair_cents.toFixed(0)}¢ ({lg.win_twins}/{lg.total_twins}) ·
                                    Net:{liveMet.netEdgeCents >= 0 ? '+' : ''}
                                    {liveMet.netEdgeCents.toFixed(1)}¢ · Cost:$
                                    {liveMet.totalCostDollars.toFixed(2)} (Fee:$
                                    {liveMet.activeFeeDollars.toFixed(2)})
                                  </div>
                                </div>
                              </div>
                            );
                          })}
                      </div>
                    </CollapsibleBox>
                  )}
                </div>
              )}

              {/* TAB 2: EXCEL SIMULATOR STRIKE FAIR-VALUE LADDER */}
              {boardTab === 'simulator' && (
                <CollapsibleBox
                  storageKey={`${storageKeyPrefix}_strikes_table`}
                  testId="kalshi-simulator-view"
                  defaultExpanded={true}
                  bodyClassName="p-0 border-t border-slate-200"
                  icon={<Calculator className="h-4 w-4 text-sky-700" />}
                  title="جدول نردبان شبیه‌ساز استرایک ۱۷:۰۰ کالشی (17:00 ET Strike Fair-Value Ladder)"
                  summaryPills={
                    <>
                      <span
                        dir="ltr"
                        className="rounded bg-white border border-slate-300 px-2 py-0.5 font-mono text-[10px] font-bold text-slate-700 ltr-num"
                      >
                        N = {kalshi.total_twins} ({kalshi.up_twins} UP + {kalshi.down_twins} DOWN)
                      </span>
                      <span className="rounded bg-sky-50 border border-sky-200 px-2 py-0.5 font-mono text-[10px] font-bold text-sky-900 ltr-num">
                        گام ${view.strike_step.toLocaleString('en-US')}
                      </span>
                    </>
                  }
                  headerRight={
                    <div className="flex flex-wrap items-center gap-2">
                      <div className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white p-0.5 text-[11px]">
                        <span className="px-1.5 text-slate-600 font-bold">سمت محاسبه Edge:</span>
                        <button
                          type="button"
                          data-testid="kalshi-edge-side-yes"
                          onClick={() => setEdgeSide('YES')}
                          className={`px-2 py-0.5 rounded font-extrabold transition ${
                            edgeSide === 'YES'
                              ? 'bg-emerald-600 text-white'
                              : 'text-slate-600 hover:text-slate-900'
                          }`}
                        >
                          قرارداد YES (≥ K)
                        </button>
                        <button
                          type="button"
                          data-testid="kalshi-edge-side-no"
                          onClick={() => setEdgeSide('NO')}
                          className={`px-2 py-0.5 rounded font-extrabold transition ${
                            edgeSide === 'NO'
                              ? 'bg-rose-600 text-white'
                              : 'text-slate-600 hover:text-slate-900'
                          }`}
                        >
                          قرارداد NO (&lt; K)
                        </button>
                      </div>

                      <div className="inline-flex items-center gap-1 rounded-lg border border-sky-300 bg-sky-50/70 px-2 py-0.5">
                        <span className="text-[11px] font-bold text-sky-900">
                          تست استرایک دلخواه:
                        </span>
                        <input
                          dir="ltr"
                          type="number"
                          step="any"
                          min={0.01}
                          value={customStrikeInput}
                          onChange={(e) => setCustomStrikeInput(e.target.value)}
                          placeholder={`مثلاً ${view.k_center}`}
                          data-testid="kalshi-custom-strike-input"
                          className="h-6 w-24 rounded border border-sky-300 bg-white px-1.5 font-mono text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
                        />
                        {customStrikeInput && (
                          <button
                            type="button"
                            onClick={() => {
                              setCustomStrikeInput('');
                              setCustomMarketCents('');
                            }}
                            className="text-slate-400 hover:text-rose-600 font-bold px-1"
                            title="پاک‌کردن استرایک دلخواه"
                          >
                            ×
                          </button>
                        )}
                      </div>
                    </div>
                  }
                >
                  <div className="overflow-x-auto">
                    <table className="w-full text-xs text-right border-collapse" dir="rtl">
                      <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[11px] font-extrabold">
                        <tr>
                          <th className="px-2.5 py-2 text-right">سطح استرایک (K)</th>
                          <th className="px-2.5 py-2 text-center">
                            عبور همزادها ({edgeSide === 'YES' ? '≥ K' : '< K'} از N)
                          </th>
                          <th className="px-2.5 py-2 text-center text-emerald-800">
                            ارزش منصفانه YES بالای K (¢ / %)
                          </th>
                          <th className="px-2.5 py-2 text-center text-rose-800">
                            ارزش منصفانه NO زیر K (¢ / %)
                          </th>
                          <th className="px-2.5 py-2 text-center">
                            داخل براکت [K , K+{view.strike_step.toLocaleString('en-US')}) (¢ / %)
                          </th>
                          <th className="px-2.5 py-2 text-center">
                            قیمت بازار کالشی ({edgeSide} ¢)
                          </th>
                          <th className="px-2.5 py-2 text-center">
                            برتری Edge (¢) و ۱/۴ کلی (Quarter-Kelly %)
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {view.custom_strike_eval &&
                          renderSimulatorStrikeRow(view.custom_strike_eval, true)}
                        {view.strike_ladder.map((stRow) =>
                          renderSimulatorStrikeRow(stRow, false)
                        )}
                      </tbody>
                    </table>
                  </div>
                </CollapsibleBox>
              )}
            </div>
          )}

          {/* 4. Collapsible Bottom Live & Dry-Run Blotter (Open Positions, Resting Orders & Paper Trades) */}
          <CollapsibleBox
            storageKey={`${storageKeyPrefix}_blotter`}
            testId="kalshi-blotter-section"
            defaultExpanded={false}
            forceExpandSeq={blotterExpandSeq}
            alwaysShowSummary
            className="rounded-xl border border-slate-200 bg-slate-50/70 overflow-hidden"
            headerClassName="px-3.5 py-2.5 hover:bg-slate-100/80 transition-colors"
            bodyClassName="p-3 border-t border-slate-200 bg-white space-y-3 text-xs"
            icon={<Briefcase className="h-4 w-4 text-slate-700" />}
            title="سبد سفارش‌ها، پوزیشن‌های باز و دفتر معاملات کاغذی (Live & Dry-Run Blotter)"
            summaryPills={
              <>
                {kalshiStatus?.connected && (
                  <>
                    <span className="rounded bg-sky-100 text-sky-900 border border-sky-300 px-2 py-0.5 text-[10px] font-bold">
                      پوزیشن باز کالشی: <span className="ltr-num">{openLivePositionsCount}</span>
                    </span>
                    <span className="rounded bg-amber-100 text-amber-900 border border-amber-300 px-2 py-0.5 text-[10px] font-bold">
                      سفارش استراحت‌کننده: <span className="ltr-num">{restingLiveOrdersCount}</span>
                    </span>
                  </>
                )}
                <span className="rounded bg-emerald-100 text-emerald-900 border border-emerald-300 px-2 py-0.5 text-[10px] font-bold">
                  معاملات کاغذی Dry-Run:{' '}
                  <span className="ltr-num">{portfolio?.paper_trades?.length ?? 0}</span>
                </span>
              </>
            }
          >
            {/* 4A. Live Open Positions (When Connected) */}
            {kalshiStatus?.connected && (
              <div className="space-y-1.5">
                <div className="font-extrabold text-slate-800">
                  پوزیشن‌های باز حساب کالشی ({openLivePositionsCount}):
                </div>
                {openLivePositionsCount === 0 ? (
                  <div className="text-[11px] text-slate-400">
                    هیچ پوزیشن تسویه‌نشده‌ای در حساب کالشی یافت نشد.
                  </div>
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full text-[11px] text-right" dir="rtl">
                      <thead className="bg-slate-100 font-bold text-slate-700">
                        <tr>
                          <th className="px-2.5 py-1.5">تیکر</th>
                          <th className="px-2 py-1.5 text-center">سمت</th>
                          <th className="px-2 py-1.5 text-center">تعداد</th>
                          <th className="px-2 py-1.5 text-center">ریسک ($)</th>
                          <th className="px-2 py-1.5 text-center">سود تحقق‌یافته ($)</th>
                          <th className="px-2.5 py-1.5 text-center">عملیات حد سود</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {(portfolio?.positions || []).map((pos) => (
                          <tr key={pos.ticker}>
                            <td className="px-2.5 py-1.5 font-mono font-bold ltr-num">
                              {pos.ticker}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono font-extrabold">
                              {pos.side}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono ltr-num">
                              {pos.contracts}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono ltr-num">
                              ${pos.market_exposure_dollars.toFixed(2)}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono ltr-num">
                              ${pos.realized_pnl_dollars.toFixed(2)}
                            </td>
                            <td className="px-2.5 py-1.5 text-center">
                              <button
                                type="button"
                                onClick={() =>
                                  handleOpenPositionTpModal(
                                    pos.ticker,
                                    pos.side,
                                    pos.contracts
                                  )
                                }
                                className="px-2 py-0.5 rounded bg-amber-100 hover:bg-amber-200 text-amber-950 border border-amber-300 font-bold"
                              >
                                🎯 ثبت حد سود TP
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {/* 4B. Live Resting Orders (When Connected) */}
            {kalshiStatus?.connected && (
              <div className="space-y-1.5">
                <div className="font-extrabold text-slate-800">
                  سفارش‌های باز استراحت‌کننده در کالشی ({restingLiveOrdersCount}):
                </div>
                {restingLiveOrdersCount === 0 ? (
                  <div className="text-[11px] text-slate-400">
                    هیچ سفارش استراحت‌کننده‌ای (Resting) وجود ندارد.
                  </div>
                ) : (
                  <div className="overflow-x-auto rounded-lg border border-slate-200">
                    <table className="w-full text-[11px] text-right" dir="rtl">
                      <thead className="bg-slate-100 font-bold text-slate-700">
                        <tr>
                          <th className="px-2.5 py-1.5">تیکر</th>
                          <th className="px-2 py-1.5 text-center">عملیات / سمت</th>
                          <th className="px-2 py-1.5 text-center">قیمت</th>
                          <th className="px-2 py-1.5 text-center">باقی‌مانده</th>
                          <th className="px-2.5 py-1.5 text-center">لغو سفارش</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {(portfolio?.resting_orders || []).map((od) => (
                          <tr key={od.order_id}>
                            <td className="px-2.5 py-1.5 font-mono font-bold ltr-num">
                              {od.ticker}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono font-bold uppercase">
                              {od.action} {od.side}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono ltr-num">
                              {formatCentsQuote(od.price_cents)}
                            </td>
                            <td className="px-2 py-1.5 text-center font-mono ltr-num">
                              {od.remaining_count} / {od.initial_count}
                            </td>
                            <td className="px-2.5 py-1.5 text-center">
                              <button
                                type="button"
                                onClick={() => handleCancelOrder(od.order_id, od.ticker)}
                                className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-300 font-bold"
                              >
                                ✕ لغو سفارش
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            )}

            {/* 4C. Dry-Run Paper Trades Blotter */}
            <div className="space-y-1.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-extrabold text-slate-800">
                  دفتر معاملات کاغذی Dry-Run ({portfolio?.paper_trades?.length ?? 0}):
                </span>
                {portfolio?.paper_summary && (
                  <div className="font-mono text-[11px] text-slate-600 ltr-num">
                    Cash: ${portfolio.paper_summary.available_cash_usd.toFixed(2)} | Open
                    Exposure: ${portfolio.paper_summary.open_exposure_usd.toFixed(2)} |
                    Realized PnL:{' '}
                    <b
                      className={
                        portfolio.paper_summary.realized_pnl_usd >= 0
                          ? 'text-emerald-700'
                          : 'text-rose-600'
                      }
                    >
                      {portfolio.paper_summary.realized_pnl_usd >= 0 ? '+' : ''}$
                      {portfolio.paper_summary.realized_pnl_usd.toFixed(2)}
                    </b>
                  </div>
                )}
              </div>

              {!portfolio?.paper_trades || portfolio.paper_trades.length === 0 ? (
                <div className="text-[11px] text-slate-400">
                  هنوز معامله کاغذی ثبت نشده است. از تابلوی زنده بالا روی «خرید YES / NO» یا «اجرای یکجای باربل» در حالت DRY-RUN کلیک کنید.
                </div>
              ) : (
                <div className="overflow-x-auto rounded-lg border border-slate-200 max-h-60">
                  <table className="w-full text-[11px] text-right" dir="rtl">
                    <thead className="bg-slate-100 font-bold text-slate-700 sticky top-0">
                      <tr>
                        <th className="px-2.5 py-1.5">تیکر / تاریخ هدف</th>
                        <th className="px-2 py-1.5 text-center">سمت</th>
                        <th className="px-2 py-1.5 text-center">تعداد × قیمت</th>
                        <th className="px-2 py-1.5 text-center">کارمزد / کل ($)</th>
                        <th className="px-2 py-1.5 text-center">Auto-TP</th>
                        <th className="px-2 py-1.5 text-center">وضعیت / سود</th>
                        <th className="px-2.5 py-1.5 text-center">عملیات</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100">
                      {portfolio.paper_trades.map((tr) => (
                        <tr key={tr.order_id} className="hover:bg-slate-50">
                          <td className="px-2.5 py-1.5 font-mono ltr-num">
                            <div className="font-bold text-slate-900">{tr.ticker}</div>
                            <div className="text-[10px] text-slate-500">
                              {tr.target_date || '—'}
                              {tr.barbell_leg ? ` · ${tr.barbell_leg}` : ''}
                            </div>
                          </td>
                          <td className="px-2 py-1.5 text-center">
                            <span
                              className={`px-1.5 py-0.5 rounded font-mono font-extrabold text-[10px] ${
                                tr.side === 'YES'
                                  ? 'bg-emerald-100 text-emerald-900'
                                  : 'bg-rose-100 text-rose-900'
                              }`}
                            >
                              {tr.side}
                            </span>
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono ltr-num font-bold">
                            {tr.count}× @ {tr.price_cents}¢
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono ltr-num">
                            ${tr.fee_dollars.toFixed(2)} / <b>${tr.total_cost_usd.toFixed(2)}</b>
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono ltr-num">
                            {tr.auto_tp_cents ? `${tr.auto_tp_cents}¢` : '—'}
                          </td>
                          <td className="px-2 py-1.5 text-center font-mono ltr-num">
                            {tr.status === 'settled' ? (
                              <span
                                className={`font-extrabold ${
                                  (tr.pnl_usd || 0) >= 0 ? 'text-emerald-700' : 'text-rose-600'
                                }`}
                              >
                                {tr.outcome} ({(tr.pnl_usd || 0) >= 0 ? '+' : ''}$
                                {(tr.pnl_usd || 0).toFixed(2)})
                              </span>
                            ) : tr.status === 'canceled' ? (
                              <span className="text-slate-400">لغو شد</span>
                            ) : (
                              <span className="rounded bg-sky-100 text-sky-900 px-1.5 py-0.5 text-[10px] font-bold uppercase">
                                {tr.status}
                              </span>
                            )}
                          </td>
                          <td className="px-2.5 py-1.5 text-center">
                            {(tr.status === 'open' || tr.status === 'resting') && (
                              <button
                                type="button"
                                data-testid={`kalshi-cancel-paper-${tr.order_id}`}
                                onClick={() => handleCancelOrder(tr.order_id, tr.ticker)}
                                className="px-2 py-0.5 rounded bg-rose-50 hover:bg-rose-100 text-rose-800 border border-rose-300 font-bold text-[10px]"
                              >
                                ✕ لغو سفارش
                              </button>
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </CollapsibleBox>
        </div>
      )}

      {/* Modals */}
      <KalshiAccountModal
        isOpen={accountModalOpen}
        onClose={() => setAccountModalOpen(false)}
        status={kalshiStatus}
        onSaved={(nextStatus, msg) => {
          setKalshiStatus(nextStatus);
          if (!nextStatus.connected) setExecutionMode('dry_run');
          emitFeedback(msg);
          refreshStatusAndPortfolio();
          refreshLiveMarkets(true);
        }}
      />

      <KalshiOrderConfirmModal
        isOpen={orderDraft !== null}
        mode={executionMode}
        maxOrderUsd={kalshiStatus?.max_order_usd ?? 50}
        draft={orderDraft}
        onClose={() => setOrderDraft(null)}
        onExecuted={(msg) => {
          emitFeedback(msg);
          setBlotterExpandSeq((s) => s + 1);
          refreshStatusAndPortfolio();
          refreshLiveMarkets(false);
        }}
      />
    </section>
  );
};

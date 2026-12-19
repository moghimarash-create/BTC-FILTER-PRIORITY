import React, { useMemo, useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  BarChart3,
  CopyCheck,
  Layers,
  Lock,
  Plus,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
  Zap,
} from 'lucide-react';
import {
  ChainStep,
  ColumnDefaultTolerance,
  ColumnSchemaItem,
  FormulaConsensusPayload,
  PriorityChain,
  TimeframeMode,
  WeeklyScheduleResponse,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { FormulaConsensusBadge } from './FormulaConsensusBadge';

interface Props {
  timeframe?: TimeframeMode;
  allColumns: ColumnSchemaItem[];
  columnDefaults?: Record<string, ColumnDefaultTolerance>;
  chains: PriorityChain[];
  activeChain: PriorityChain | null;
  workingSteps: ChainStep[];
  workingOrderMode: 'priority' | 'largest_freq';
  isLockedDraftModified?: boolean;
  onRevertLockedDraft?: () => void;
  formulaConsensus?: FormulaConsensusPayload | null;
  scorecardWindow: string;
  onChangeScorecardWindow: (w: string) => void;
  scorecardData: WeeklyScheduleResponse | null;
  minSamples: number;
  onChangeMinSamples: (n: number) => void;
  onUpdateWorkingChain: (patch: {
    steps?: ChainStep[];
    min_samples?: number;
    order_mode?: 'priority' | 'largest_freq';
  }) => Promise<void>;
  onSaveChain: (payload: {
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    max_cap?: number | null;
    steps?: ChainStep[];
    reset_defaults?: boolean;
    delete_chain_id?: string;
  }) => Promise<void>;
  onCopyChainToManualFilters: () => void;
  onOpenWeeklyTab: () => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const PriorityFormulaPanel: React.FC<Props> = ({
  timeframe = 'daily',
  allColumns,
  columnDefaults = {},
  chains,
  activeChain,
  workingSteps,
  workingOrderMode,
  isLockedDraftModified = false,
  onRevertLockedDraft,
  formulaConsensus,
  scorecardWindow,
  onChangeScorecardWindow,
  scorecardData,
  minSamples,
  onChangeMinSamples,
  onUpdateWorkingChain,
  onSaveChain,
  onCopyChainToManualFilters,
  onOpenWeeklyTab,
  onNotify,
}) => {
  const [addColKey, setAddColKey] = useState<string>('');
  const [addTol, setAddTol] = useState<string>('0');
  const [saveNewName, setSaveNewName] = useState<string>('');
  const [showSaveModal, setShowSaveModal] = useState<boolean>(false);

  const isWeekly = timeframe === 'weekly';
  const steps = workingSteps;
  const matchedScorecardData =
    scorecardData && (!scorecardData.timeframe || scorecardData.timeframe === timeframe)
      ? scorecardData
      : null;
  const matchedConsensus =
    formulaConsensus && (!formulaConsensus.timeframe || formulaConsensus.timeframe === timeframe)
      ? formulaConsensus
      : null;
  const summary = matchedScorecardData?.summary;

  const colMap = useMemo(() => {
    const m: Record<string, ColumnSchemaItem> = {};
    for (const c of allColumns) m[c.col_key] = c;
    return m;
  }, [allColumns]);

  // Allowed predictive columns (A..CI, excluding outcome CJ..CP, blank separators, raw date/row IDs, and constant A:DAY in weekly)
  const predictiveCols = useMemo(
    () =>
      allColumns.filter((c) => {
        if (c.kind === 'blank' || c.kind === 'date' || c.is_outcome) return false;
        if (c.col_key === 'Row') return false;
        if (isWeekly && (c.col_key === 'DAY' || c.col_key === 'Weekday')) return false;
        if (!isWeekly && c.col_key === 'Is_Same_Weekday') return false;
        return true;
      }),
    [allColumns, isWeekly]
  );

  const resolveEmpiricalStepDefault = (colKey: string): { mode: 'exact' | 'range'; tolerance: number } => {
    const emp = columnDefaults[colKey];
    if (emp) {
      return {
        mode: emp.mode,
        tolerance: emp.mode === 'range' ? emp.tolerance : 0,
      };
    }
    const meta = colMap[colKey];
    if (meta?.has_numeric) {
      return { mode: 'range', tolerance: 1 };
    }
    return { mode: 'exact', tolerance: 0 };
  };

  const handleToggleStep = async (idx: number) => {
    const next = steps.map((s, i) => (i === idx ? { ...s, enabled: !s.enabled } : s));
    await onUpdateWorkingChain({ steps: next });
  };

  const handleMoveStep = async (idx: number, dir: -1 | 1) => {
    const target = idx + dir;
    if (target < 0 || target >= steps.length) return;
    const next = [...steps];
    const [picked] = next.splice(idx, 1);
    next.splice(target, 0, picked);
    await onUpdateWorkingChain({ steps: next });
  };

  const handleRemoveStep = async (idx: number) => {
    const next = steps.filter((_, i) => i !== idx);
    await onUpdateWorkingChain({ steps: next });
  };

  const handleChangeStepColumn = async (idx: number, nextColKey: string) => {
    if (!nextColKey) return;
    const def = resolveEmpiricalStepDefault(nextColKey);
    const next = steps.map((s, i) =>
      i === idx
        ? {
            ...s,
            col_key: nextColKey,
            mode: def.mode,
            tolerance: def.tolerance,
            label: undefined,
          }
        : s
    );
    await onUpdateWorkingChain({ steps: next });
  };

  const handleChangeStepTol = async (idx: number, nextTol: number) => {
    const next = steps.map((s, i) =>
      i === idx
        ? {
            ...s,
            tolerance: nextTol,
            mode: (nextTol > 0 ? 'range' : 'exact') as 'exact' | 'range',
          }
        : s
    );
    await onUpdateWorkingChain({ steps: next });
  };

  const handleSelectAddCol = (nextColKey: string) => {
    setAddColKey(nextColKey);
    if (!nextColKey) {
      setAddTol('0');
      return;
    }
    const def = resolveEmpiricalStepDefault(nextColKey);
    setAddTol(String(def.tolerance));
  };

  const handleAddStep = async () => {
    if (!addColKey) return;
    const meta = colMap[addColKey];
    const emp = columnDefaults[addColKey];
    const canNum = emp ? emp.has_numeric_bounds : Boolean(meta?.has_numeric);
    const t = canNum ? Math.max(0, Number(addTol) || 0) : 0;
    const next: ChainStep[] = [
      ...steps,
      {
        col_key: addColKey,
        mode: t > 0 ? 'range' : 'exact',
        tolerance: t,
        enabled: true,
      },
    ];
    await onUpdateWorkingChain({ steps: next });
    setAddColKey('');
    setAddTol('0');
  };

  const handleSaveIntoDiscoverySlot = async (slotNum: 1 | 2) => {
    if (!activeChain) return;
    const slotId = isWeekly ? `weekly_discovery_${slotNum}` : `daily_discovery_${slotNum}`;
    await onSaveChain({
      chain_id: slotId,
      method_badge: isWeekly ? `WEEKLY-DISC-${slotNum}` : `DAILY-DISC-${slotNum}`,
      order_mode: workingOrderMode,
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps,
    });
    onNotify(`فرمول فعلی با موفقیت در اسلات «🧪 فرمول کشف ${slotNum}» ذخیره و فعال شد.`);
  };

  const handleSaveAsNewFormula = async () => {
    if (!activeChain) return;
    const cleanName = saveNewName.trim();
    await onSaveChain({
      name: cleanName || undefined,
      method_badge: isWeekly ? 'WEEKLY-USER' : 'USER-PRIO',
      order_mode: workingOrderMode,
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps,
    });
    setSaveNewName('');
    setShowSaveModal(false);
    onNotify(
      isWeekly
        ? 'فرمول اولویت هفتگی جدید به لیست فرمول‌ها اضافه و فعال شد.'
        : 'فرمول اولویت جدید در بانک فرمول‌ها ذخیره و فعال شد.'
    );
  };

  const handleDeleteOrClearSlot = async () => {
    if (!activeChain || activeChain.locked_builtin) return;
    const wasDisc = Boolean(activeChain.is_discovery_slot);
    await onSaveChain({ delete_chain_id: activeChain.id });
    onNotify(
      wasDisc
        ? 'اسلات کشف پاک‌سازی شد و آماده ذخیره فرمول جدید است.'
        : 'فرمول سفارشی حذف شد.'
    );
  };

  const windowOptions: ReadonlyArray<readonly [string, string]> = isWeekly
    ? [
        ['3m', '۱۳ هفته (13W)'],
        ['6m', '۲۶ هفته (26W)'],
        ['1y', '۵۲ هفته (52W)'],
        ['2y', '۱۰۴ هفته (104W)'],
      ]
    : [
        ['1m', '۳۰ روز (30D)'],
        ['3m', '۹۱ روز (91D)'],
        ['6m', '۱۸۲ روز (182D)'],
        ['1y', '۳۶۵ روز (365D)'],
      ];

  const pendingCount = summary?.pending_days ?? (isWeekly ? 42 : 292);
  const consensusWinScorecard =
    matchedConsensus?.windows_scorecards?.[scorecardWindow] || matchedConsensus?.scorecard || null;
  const consensusBreakdown = summary?.consensus_breakdown || null;
  const kActiveFormulas =
    consensusWinScorecard?.k_active ??
    consensusBreakdown?.k_active ??
    matchedConsensus?.total_evaluated ??
    1;
  const tierFull3of3 = consensusWinScorecard?.full_3of3 ?? consensusBreakdown?.full_3of3 ?? null;
  const tierMaj2of3 = consensusWinScorecard?.majority_2of3 ?? consensusBreakdown?.majority_2of3 ?? null;
  const tierUnanimousK =
    consensusWinScorecard?.unanimous_kofk ?? consensusBreakdown?.unanimous_kofk ?? null;
  const tierSplitMaj =
    consensusWinScorecard?.split_majority ?? consensusBreakdown?.split_majority ?? null;
  const unitName = isWeekly ? 'هفته' : 'روز';

  const kpiCollapsedPills = summary ? (
    <>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
        K={kActiveFormulas} (1/{kActiveFormulas})
      </span>
      <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
        Win: {summary.overall_win_rate_pct.toFixed(1)}%
      </span>
      {kActiveFormulas === 3 && tierFull3of3 && (
        <span className="rounded bg-emerald-600 text-white px-2 py-0.5 font-mono font-extrabold ltr-num">
          3/3★: {tierFull3of3.win_rate_pct.toFixed(1)}% ({tierFull3of3.wins}/{tierFull3of3.days})
        </span>
      )}
      <span className="rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 font-mono font-bold ltr-num">
        {summary.settled_wins}W / {summary.settled_losses}L
      </span>
      <span
        dir="ltr"
        className={`rounded border px-2 py-0.5 font-mono font-bold tabular-nums ${
          summary.total_pnl_usd >= 0
            ? 'bg-teal-50 border-teal-300 text-teal-900'
            : 'bg-rose-50 border-rose-300 text-rose-800'
        }`}
      >
        {summary.total_pnl_usd >= 0 ? '+' : '-'}$
        {Math.abs(summary.total_pnl_usd).toLocaleString('en-US', {
          minimumFractionDigits: 1,
          maximumFractionDigits: 1,
        })}
      </span>
      {summary.overall_tp1_hit_pct !== undefined && (
        <span className="rounded bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5 font-mono font-bold ltr-num">
          TP1: {summary.overall_tp1_hit_pct.toFixed(1)}%
        </span>
      )}
    </>
  ) : null;

  const enabledStepsPreview = steps
    .filter((s) => s.enabled)
    .map((s) => s.col_key.replace('ELE-', ''))
    .slice(0, 5)
    .join(' → ');

  const chainCollapsedPills = activeChain ? (
    <>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-bold">
        {activeChain.method_badge}
      </span>
      <span dir="ltr" className="rounded bg-white border border-slate-300 text-slate-800 px-2 py-0.5 font-mono font-bold">
        {enabledStepsPreview || '—'}
      </span>
    </>
  ) : null;

  return (
    <section
      id="priority-winloss-scorecard"
      data-testid="priority-winloss-scorecard"
      className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs space-y-2.5"
    >
      {/* Top Bar: Title + Window Switcher + Walk-Forward Badge + Live Formula Consensus + Copy to Manual */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <Sparkles className="h-4 w-4 text-amber-500" />
            <h2 className="text-xs sm:text-sm font-extrabold text-slate-900">
              {isWeekly
                ? `کارنامه یکپارچه برآیند توافق هفتگی (${kActiveFormulas} فرمول مرجع فعال · جمع خام ↔ KXBTCD 17:00 ET)`
                : `کارنامه یکپارچه برآیند توافق روزانه (${kActiveFormulas} فرمول مرجع فعال · هم‌وزن 1/${kActiveFormulas} بدون سوییچ)`}
            </h2>
          </div>

          <div className="inline-flex rounded-lg border border-slate-300 bg-slate-100 p-0.5 text-[11px]">
            {windowOptions.map(([wk, lbl]) => (
              <button
                key={wk}
                id={`scorecard-window-${wk}`}
                type="button"
                onClick={() => onChangeScorecardWindow(wk)}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  scorecardWindow === wk
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-950'
                }`}
              >
                {lbl}
              </button>
            ))}
          </div>

          <span
            className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[11px] font-bold ${
              isWeekly
                ? 'bg-indigo-50 border-indigo-200 text-indigo-900'
                : 'bg-sky-50 border-sky-200 text-sky-800'
            }`}
          >
            <ShieldCheck className="h-3.5 w-3.5 text-sky-600" />
            <span>
              {isWeekly
                ? 'Walk-Forward (Week_End < T) · پوشش ۱۰۰٪ هفته‌ها'
                : 'Walk-Forward (Date < T) · پوشش ۱۰۰٪ روزها'}
            </span>
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {matchedConsensus && (
            <FormulaConsensusBadge
              consensus={matchedConsensus}
              activeChainId={activeChain?.id}
              onSelectChainId={(cid) => onSaveChain({ chain_id: cid })}
              variant="light"
            />
          )}

          <button
            id="copy-chain-to-manual-btn"
            type="button"
            onClick={onCopyChainToManualFilters}
            className="h-7 px-2.5 rounded-md border border-sky-300 bg-sky-50 hover:bg-sky-100 text-sky-900 text-[11px] font-bold flex items-center gap-1"
            title="کپی مقادیر هدف در ستون‌های زنجیره اولویت فعال به پنل فیلتر دستی اکسل"
          >
            <CopyCheck className="h-3.5 w-3.5 text-sky-700" />
            <span>
              {isWeekly ? 'کپی پله‌ها به فیلتر دستی هفته هدف' : 'کپی پله‌ها به فیلتر دستی روز هدف'}
            </span>
          </button>
        </div>
      </div>

      {/* Box 1: Collapsible 4 KPI Scorecard Cards + Explicit 3/3 vs 2/3 Walk-Forward Breakdown */}
      <CollapsibleBox
        storageKey="top_kpi_cards"
        title={
          isWeekly
            ? `کارنامه Walk-Forward برآیند توافق هفتگی (${consensusWinScorecard?.window_code || scorecardWindow.toUpperCase()} · تفکیک ۳ از ۳ ★ و ۲ از ۳)`
            : `کارنامه Walk-Forward برآیند توافق روزانه (${consensusWinScorecard?.window_code || scorecardWindow.toUpperCase()} · تفکیک ۳ از ۳ ★ و ۲ از ۳)`
        }
        icon={<BarChart3 className="h-3.5 w-3.5 text-emerald-700" />}
        summaryPills={kpiCollapsedPills}
        className="rounded-lg border border-slate-200 bg-white overflow-hidden"
        headerClassName="px-3 py-1.5 bg-slate-50/80 hover:bg-slate-100/70 transition-colors"
        bodyClassName="p-2.5 border-t border-slate-200/70 space-y-2.5"
      >
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
          <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 px-3.5 py-2 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-bold text-emerald-900">
                {isWeekly ? 'هفته‌های برد توافق (WIN)' : 'برد توافق (WIN)'}
              </div>
              <div className="text-[10px] text-emerald-800/80 font-mono mt-0.5" dir="ltr">
                UP: {summary?.up_signals?.wins ?? 0}W · DN: {summary?.down_signals?.wins ?? 0}W
              </div>
              {summary?.win_day_tp1_hit_pct !== undefined && (
                <div
                  className="text-[10px] text-emerald-900 font-bold mt-0.5"
                  title="نرخ اصابت شرطی تارگت‌ها در بردها (بدون نشت داده)"
                >
                  در بردها — TP1: <span className="ltr-num">{summary.win_day_tp1_hit_pct.toFixed(1)}%</span> | TP2:{' '}
                  <span className="ltr-num">{(summary.win_day_tp2_hit_pct ?? 0).toFixed(1)}%</span>
                </div>
              )}
            </div>
            <div
              data-testid="scorecard-kpi-wins"
              className="font-mono text-xl sm:text-2xl font-extrabold text-emerald-800 tabular-nums"
            >
              {(consensusWinScorecard?.settled_wins ?? summary?.settled_wins ?? 0).toLocaleString()}
            </div>
          </div>

          <div className="rounded-lg border border-rose-200 bg-rose-50/70 px-3.5 py-2 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-bold text-rose-900">
                {isWeekly ? 'هفته‌های باخت توافق (LOSS)' : 'باخت توافق (LOSS)'}
              </div>
              <div className="text-[10px] text-rose-800/80 font-mono mt-0.5" dir="ltr">
                UP: {summary?.up_signals?.losses ?? 0}L · DN: {summary?.down_signals?.losses ?? 0}L
              </div>
            </div>
            <div
              data-testid="scorecard-kpi-losses"
              className="font-mono text-xl sm:text-2xl font-extrabold text-rose-800 tabular-nums"
            >
              {(consensusWinScorecard?.settled_losses ?? summary?.settled_losses ?? 0).toLocaleString()}
            </div>
          </div>

          <div
            onClick={onOpenWeeklyTab}
            className="rounded-lg border border-amber-200 bg-amber-50/70 hover:bg-amber-100/60 px-3.5 py-2 flex items-center justify-between cursor-pointer transition-colors"
            title="کلیک برای مشاهده تفکیک کامل هفته‌به‌هفته و اصابت تارگت‌های ۱۷:۰۰"
          >
            <div>
              <div className="text-[11px] font-bold text-amber-950">
                درصد برد کل توافق ({consensusWinScorecard?.window_code || 'بازه'})
              </div>
              <div className="text-[10px] text-amber-900/90 mt-0.5 font-semibold">
                {consensusWinScorecard ? (
                  <>
                    مجموع تسویه‌شده بازه:{' '}
                    <b className="font-mono ltr-num">
                      {consensusWinScorecard.settled_days} {unitName}
                    </b>{' '}
                    (پوشش ۱۰۰٪)
                  </>
                ) : isWeekly ? (
                  <>
                    هفته‌های تسویه‌شده بازه:{' '}
                    <b className="font-mono">{summary?.settled_days ?? 0} هفته</b>
                  </>
                ) : (
                  <>
                    هفته‌های ≥۸۰٪:{' '}
                    <b className="font-mono">
                      {summary?.weeks_80_plus ?? 0}/{summary?.settled_weeks_count ?? 0}
                    </b>
                  </>
                )}
              </div>
              {summary?.overall_tp1_hit_pct !== undefined && (
                <div
                  data-testid="scorecard-kpi-tp-hitrate"
                  className="text-[10px] text-amber-950 font-extrabold mt-0.5"
                >
                  اصابت TP1: <span className="ltr-num">{summary.overall_tp1_hit_pct.toFixed(1)}%</span> | اصابت TP2:{' '}
                  <span className="ltr-num">{(summary.overall_tp2_hit_pct ?? 0).toFixed(1)}%</span>
                </div>
              )}
            </div>
            <div
              data-testid="scorecard-kpi-winrate"
              dir="ltr"
              className="font-mono text-xl sm:text-2xl font-extrabold text-amber-950 tabular-nums"
            >
              {consensusWinScorecard
                ? `${consensusWinScorecard.overall_win_rate_pct.toFixed(1)}%`
                : summary
                ? `${summary.overall_win_rate_pct.toFixed(1)}%`
                : '—'}
            </div>
          </div>

          <div className="rounded-lg border border-teal-200 bg-teal-50/70 px-3.5 py-2 flex items-center justify-between">
            <div>
              <div className="text-[11px] font-bold text-teal-950">
                {isWeekly
                  ? `برآیند دلاری و ${pendingCount} هفته پیش‌رو`
                  : `برآیند دلاری و ${pendingCount} روز پیش‌رو`}
              </div>
              <div className="text-[10px] text-teal-900/85 font-mono mt-0.5" dir="ltr">
                {pendingCount} PENDING: {summary?.pending_up ?? 0}U / {summary?.pending_down ?? 0}D · 0 Dropped
              </div>
              {summary?.overall_tp3_hit_pct !== undefined && (
                <div className="text-[10px] text-teal-900 font-bold mt-0.5">
                  اصابت اسنایپر TP3: <span className="ltr-num">{summary.overall_tp3_hit_pct.toFixed(1)}%</span>
                </div>
              )}
            </div>
            <div
              data-testid="scorecard-kpi-pnl"
              dir="ltr"
              className={`font-mono text-lg sm:text-xl font-extrabold tabular-nums ${
                (consensusWinScorecard?.total_pnl_usd ?? summary?.total_pnl_usd ?? 0) >= 0
                  ? 'text-teal-800'
                  : 'text-rose-700'
              }`}
            >
              {(consensusWinScorecard?.total_pnl_usd ?? summary?.total_pnl_usd ?? 0) >= 0 ? '+' : '-'}$
              {Math.abs(
                consensusWinScorecard?.total_pnl_usd ?? summary?.total_pnl_usd ?? 0
              ).toLocaleString('en-US', {
                minimumFractionDigits: 1,
                maximumFractionDigits: 1,
              })}
            </div>
          </div>
        </div>

        {/* Dedicated Walk-Forward 3/3 vs 2/3 Consensus Tier Breakdown Strip */}
        <div
          data-testid="consensus-walkforward-scorecard"
          className="rounded-xl border border-slate-200 bg-slate-50/90 px-3 py-2 grid grid-cols-1 md:grid-cols-2 gap-2 text-xs"
        >
          <div
            data-testid="consensus-tier-3of3-card"
            className="rounded-lg border border-emerald-300 bg-emerald-50/80 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
          >
            <div>
              <div className="font-extrabold text-emerald-950 flex items-center gap-1.5">
                <span className="rounded bg-emerald-600 text-white px-1.5 py-0.5 text-[10px] font-extrabold">
                  ★ توافق کامل ۳ از ۳ (سایز ۱۰۰٪)
                </span>
                {kActiveFormulas < 3 && (
                  <span className="rounded bg-slate-800 text-amber-300 px-1.5 py-0.5 text-[10px] font-mono ltr-num">
                    فعلاً {kActiveFormulas} از {kActiveFormulas} فعال
                  </span>
                )}
              </div>
              <div className="text-[11px] text-emerald-900/90 mt-1">
                {kActiveFormulas === 3 && tierFull3of3 ? (
                  <>
                    تعداد {unitName}های توافق کامل:{' '}
                    <b className="font-mono ltr-num">{tierFull3of3.days}</b> {unitName} (
                    <span className="font-mono ltr-num">{tierFull3of3.wins}W</span> /{' '}
                    <span className="font-mono ltr-num">{tierFull3of3.losses}L</span>
                    {tierFull3of3.share_pct !== undefined && (
                      <> · سهم <span className="font-mono ltr-num">{tierFull3of3.share_pct.toFixed(0)}%</span></>
                    )}
                    )
                  </>
                ) : tierUnanimousK ? (
                  <>
                    توافق یکپارچه فعلی ({tierUnanimousK.label}):{' '}
                    <b className="font-mono ltr-num">{tierUnanimousK.days}</b> {unitName} (
                    <span className="font-mono ltr-num">{tierUnanimousK.wins}W / {tierUnanimousK.losses}L</span>) — برای فعال‌سازی رأی‌گیری ۳ از ۳، اسلات‌های کشف ۱ و ۲ را از تب ۴ پر کنید
                  </>
                ) : (
                  '—'
                )}
              </div>
            </div>
            <div
              data-testid="consensus-3of3-winrate"
              dir="ltr"
              className="font-mono text-lg sm:text-xl font-extrabold text-emerald-800 tabular-nums"
            >
              {kActiveFormulas === 3 && tierFull3of3
                ? tierFull3of3.days > 0
                  ? `${tierFull3of3.win_rate_pct.toFixed(1)}%`
                  : '0.0%'
                : tierUnanimousK && tierUnanimousK.days > 0
                ? `${tierUnanimousK.win_rate_pct.toFixed(1)}%`
                : '—'}
            </div>
          </div>

          <div
            data-testid="consensus-tier-2of3-card"
            className="rounded-lg border border-amber-300 bg-amber-50/75 px-3 py-2 flex flex-wrap items-center justify-between gap-2"
          >
            <div>
              <div className="font-extrabold text-amber-950 flex items-center gap-1.5">
                <span className="rounded bg-amber-400 text-slate-950 px-1.5 py-0.5 text-[10px] font-extrabold">
                  ⚠️ اکثریت ۲ از ۳ (سایز ۵۰٪ · قفل پیش‌فرض)
                </span>
              </div>
              <div className="text-[11px] text-amber-900/90 mt-1">
                {kActiveFormulas === 3 && tierMaj2of3 ? (
                  <>
                    تعداد {unitName}های اکثریت ۲ از ۳:{' '}
                    <b className="font-mono ltr-num">{tierMaj2of3.days}</b> {unitName} (
                    <span className="font-mono ltr-num">{tierMaj2of3.wins}W</span> /{' '}
                    <span className="font-mono ltr-num">{tierMaj2of3.losses}L</span>
                    {tierMaj2of3.share_pct !== undefined && (
                      <> · سهم <span className="font-mono ltr-num">{tierMaj2of3.share_pct.toFixed(0)}%</span></>
                    )}
                    )
                  </>
                ) : kActiveFormulas === 2 && tierSplitMaj ? (
                  <>
                    تعداد {unitName}های اختلاف ۱ به ۱ (برنده درصد اطمینان بالاتر):{' '}
                    <b className="font-mono ltr-num">{tierSplitMaj.days}</b> {unitName} (
                    <span className="font-mono ltr-num">{tierSplitMaj.wins}W / {tierSplitMaj.losses}L</span>)
                  </>
                ) : (
                  <>در حالت تک‌فرمولی (۱ از ۱ = پایه ۱) روز اختلافی وجود ندارد (<b className="font-mono ltr-num">0</b> {unitName})</>
                )}
              </div>
            </div>
            <div
              data-testid="consensus-2of3-winrate"
              dir="ltr"
              className="font-mono text-lg sm:text-xl font-extrabold text-amber-900 tabular-nums"
            >
              {kActiveFormulas === 3 && tierMaj2of3
                ? tierMaj2of3.days > 0
                  ? `${tierMaj2of3.win_rate_pct.toFixed(1)}%`
                  : '0.0%'
                : kActiveFormulas === 2 && tierSplitMaj && tierSplitMaj.days > 0
                ? `${tierSplitMaj.win_rate_pct.toFixed(1)}%`
                : '—'}
            </div>
          </div>
        </div>
      </CollapsibleBox>

      {/* Box 2: Collapsible Interactive Priority Formula & Step Column Dropdown Boxes (#1..#N) */}
      {activeChain && (
        <CollapsibleBox
          storageKey="top_priority_chain"
          title="فرمول اولویت فعال، اسلات‌های کشف ۱ و ۲ و باکس‌های انتخاب ستون (#1..#N)"
          icon={<Layers className="h-3.5 w-3.5 text-sky-700" />}
          summaryPills={chainCollapsedPills}
          className="rounded-lg border border-slate-200 bg-slate-50/90 overflow-hidden"
          headerClassName="px-3 py-1.5 bg-slate-100/80 hover:bg-slate-200/50 transition-colors"
          bodyClassName="p-2.5 border-t border-slate-200 space-y-2.5"
        >
          {/* Preset & Discovery Slot Selector + Min Samples + Order Mode + Quick Save Into Discovery 1 / 2 / New */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-extrabold text-slate-800">فرمول اولویت فعال:</span>
              <select
                id="active-priority-chain-select"
                data-testid="active-priority-chain-select"
                value={activeChain.id}
                onChange={(e) => onSaveChain({ chain_id: e.target.value })}
                className="h-7 rounded-md border border-slate-300 bg-white px-2 text-xs font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600 max-w-md"
              >
                {chains.map((ch) => (
                  <option key={ch.id} value={ch.id}>
                    {ch.locked_builtin ? `🔒 ${ch.name}` : ch.name}
                  </option>
                ))}
              </select>

              {activeChain.locked_builtin && (
                <span
                  data-testid="locked-builtin-badge"
                  className="inline-flex items-center gap-1 rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-bold text-slate-700"
                  title="فرمول پایه قفل است و هرگز با ذخیره فرمول‌های جدید بازنویسی یا حذف نمی‌شود"
                >
                  <Lock className="h-3 w-3 text-amber-600" />
                  <span>پایه قفل‌شده</span>
                </span>
              )}

              {isLockedDraftModified && (
                <span className="inline-flex items-center gap-1.5 rounded border border-amber-300 bg-amber-50 px-2 py-0.5 text-[10px] font-bold text-amber-950">
                  <span>ویرایش موقت فعال (برای ماندگاری در کشف ۱ یا ۲ ذخیره کنید)</span>
                  {onRevertLockedDraft && (
                    <button
                      type="button"
                      onClick={onRevertLockedDraft}
                      className="underline text-sky-800 hover:text-sky-950"
                    >
                      بازگشت به پایه
                    </button>
                  )}
                </span>
              )}

              <div className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-7 text-[11px]">
                <span className="text-slate-600 font-medium">حداقل ردیف مشابه اکسل:</span>
                <select
                  id="priority-min-samples-select"
                  value={minSamples}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    onChangeMinSamples(n);
                    onUpdateWorkingChain({ min_samples: n });
                  }}
                  className="font-mono font-extrabold text-sky-800 bg-transparent focus:outline-none"
                >
                  {[1, 2, 3, 4, 5, 7, 10].map((n) => (
                    <option key={n} value={n}>
                      {n} ردیف
                    </option>
                  ))}
                </select>
              </div>

              <div className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-7 text-[11px]">
                <span className="text-slate-600 font-medium">ترتیب اعمال:</span>
                <select
                  id="priority-order-mode-select"
                  value={workingOrderMode}
                  onChange={(e) =>
                    onUpdateWorkingChain({
                      order_mode: e.target.value as 'priority' | 'largest_freq',
                    })
                  }
                  className="font-bold text-slate-800 bg-transparent focus:outline-none"
                >
                  <option value="priority">به ترتیب اولویت ۱ ← ۲ ← ۳</option>
                  <option value="largest_freq">گام‌به‌گام بیشترین تکرار همزادها</option>
                </select>
              </div>
            </div>

            {/* Quick Save Into Discovery 1 / Discovery 2 / + New Formula / Clear or Delete Slot */}
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                id="btn-panel-save-disc1"
                data-testid="btn-panel-save-disc1"
                type="button"
                onClick={() => handleSaveIntoDiscoverySlot(1)}
                className="h-7 px-2.5 rounded-md border border-indigo-300 bg-indigo-50 hover:bg-indigo-100 text-indigo-950 text-[11px] font-extrabold flex items-center gap-1"
                title="ذخیره مستقیم پله‌های فعلی در اسلات دائمی «🧪 فرمول کشف ۱» بدون دست‌خوردن به فرمول‌های پایه"
              >
                <Zap className="h-3 w-3 text-indigo-700" />
                <span>ذخیره تغییرات در کشف ۱</span>
              </button>

              <button
                id="btn-panel-save-disc2"
                data-testid="btn-panel-save-disc2"
                type="button"
                onClick={() => handleSaveIntoDiscoverySlot(2)}
                className="h-7 px-2.5 rounded-md border border-violet-300 bg-violet-50 hover:bg-violet-100 text-violet-950 text-[11px] font-extrabold flex items-center gap-1"
                title="ذخیره مستقیم پله‌های فعلی در اسلات دائمی «🧪 فرمول کشف ۲» بدون دست‌خوردن به فرمول‌های پایه یا کشف ۱"
              >
                <Zap className="h-3 w-3 text-violet-700" />
                <span>ذخیره در کشف ۲</span>
              </button>

              <button
                id="btn-panel-save-new"
                data-testid="btn-panel-save-new"
                type="button"
                onClick={() => setShowSaveModal((v) => !v)}
                className="h-7 px-2.5 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900 text-[11px] font-bold flex items-center gap-1"
              >
                <Plus className="h-3 w-3" />
                <span>+ فرمول جدید</span>
              </button>

              {!activeChain.locked_builtin &&
                (!activeChain.is_discovery_slot || !activeChain.is_empty) && (
                  <button
                    id="btn-panel-delete-or-clear"
                    data-testid="btn-panel-delete-or-clear"
                    type="button"
                    onClick={handleDeleteOrClearSlot}
                    className="h-7 px-2 rounded-md border border-rose-300 bg-white hover:bg-rose-50 text-rose-700 text-[11px] font-bold flex items-center gap-1"
                    title={
                      activeChain.is_discovery_slot
                        ? 'پاک‌سازی این اسلات کشف (برگشت به حالت خالی)'
                        : 'حذف این فرمول سفارشی'
                    }
                  >
                    <Trash2 className="h-3 w-3" />
                    <span>{activeChain.is_discovery_slot ? 'پاک‌سازی اسلات' : 'حذف'}</span>
                  </button>
                )}

              <button
                type="button"
                onClick={() => onSaveChain({ reset_defaults: true })}
                className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-slate-600 text-[11px] flex items-center gap-1"
                title="بازنشانی اسلات‌ها و برگشت به فرمول پایه پیش‌فرض بیت‌کوین"
              >
                <RotateCcw className="h-3 w-3" />
              </button>
            </div>
          </div>

          {showSaveModal && (
            <div className="flex flex-wrap items-center gap-2 rounded-md bg-white border border-emerald-300 p-2">
              <input
                type="text"
                value={saveNewName}
                onChange={(e) => setSaveNewName(e.target.value)}
                placeholder="نام دلخواه (خالی بگذارید تا خودکار «فرمول کشف ۳/۴...» نام‌گذاری شود)..."
                className="h-7 flex-1 min-w-[240px] rounded border border-slate-300 px-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-emerald-600"
              />
              <button
                type="button"
                onClick={handleSaveAsNewFormula}
                className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold"
              >
                ثبت فرمول جدید
              </button>
              <button
                type="button"
                onClick={() => setShowSaveModal(false)}
                className="h-7 px-2 rounded text-xs text-slate-500 hover:text-slate-800"
              >
                انصراف
              </button>
            </div>
          )}

          {/* Ordered Priority Step Boxes (#1 -> #2 -> #3 ...) with Direct In-Place Column Dropdowns */}
          <div className="flex flex-wrap items-center gap-1.5">
            {steps.map((st, idx) => {
              const meta = colMap[st.col_key];
              const emp = columnDefaults[st.col_key];
              const isNum = emp ? emp.has_numeric_bounds : Boolean(meta?.has_numeric);
              const inList = predictiveCols.some((c) => c.col_key === st.col_key);
              const selectCols = inList || !meta ? predictiveCols : [meta, ...predictiveCols];

              return (
                <div
                  key={`step-box-${idx}`}
                  data-testid={`priority-step-box-${idx}`}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] transition-all ${
                    st.enabled
                      ? 'bg-white border-sky-300 text-slate-900 shadow-2xs'
                      : 'bg-slate-100 border-slate-200 text-slate-400 opacity-75'
                  }`}
                >
                  <input
                    type="checkbox"
                    checked={st.enabled}
                    onChange={() => handleToggleStep(idx)}
                    className="h-3.5 w-3.5 accent-sky-700 cursor-pointer"
                    title="روشن/خاموش موقت این اولویت بدون حذف از فرمول"
                  />

                  <span className="px-1.5 py-0.2 rounded bg-slate-900 text-amber-300 font-mono text-[10px] font-extrabold">
                    #{idx + 1}
                  </span>

                  {/* Direct In-Place Column Selector Dropdown */}
                  <select
                    dir="ltr"
                    data-testid={`priority-step-col-select-${idx}`}
                    value={st.col_key}
                    onChange={(e) => handleChangeStepColumn(idx, e.target.value)}
                    title={
                      meta
                        ? `تغییر مستقیم ستون پله #${idx + 1}: ${meta.excel_letter}:${meta.name} (${meta.persian_label})`
                        : `تغییر مستقیم ستون پله #${idx + 1}`
                    }
                    className="h-5 rounded border border-slate-200 bg-slate-50/80 hover:bg-sky-50/70 px-1 font-mono text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600 max-w-[175px] cursor-pointer"
                  >
                    {selectCols.map((c) => (
                      <option key={c.col_key} value={c.col_key}>
                        {c.excel_letter}:{c.name.replace('ELE-', '')} — {c.persian_label}
                      </option>
                    ))}
                  </select>

                  {isNum ? (
                    <input
                      dir="ltr"
                      data-testid={`priority-step-tol-input-${idx}`}
                      type="number"
                      step="any"
                      min={0}
                      value={st.tolerance}
                      onChange={(e) =>
                        handleChangeStepTol(idx, Math.max(0, Number(e.target.value) || 0))
                      }
                      title="دامنه عددی اطراف مقدار هدف (±0 برای تطبیق دقیق)"
                      className="h-5 w-14 rounded border border-slate-300 bg-slate-50 px-1 font-mono text-[10px] font-bold text-sky-800"
                    />
                  ) : (
                    <span
                      data-testid={`priority-step-exact-badge-${idx}`}
                      className="rounded bg-slate-100 px-1 text-[10px] text-slate-600 font-bold"
                    >
                      دقیق
                    </span>
                  )}

                  <div className="inline-flex items-center border-r border-slate-200 pr-1 gap-0.5">
                    <button
                      type="button"
                      disabled={idx === 0}
                      onClick={() => handleMoveStep(idx, -1)}
                      className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-25"
                      title="افزایش اولویت"
                    >
                      <ArrowRight className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      disabled={idx === steps.length - 1}
                      onClick={() => handleMoveStep(idx, 1)}
                      className="p-0.5 hover:bg-slate-100 rounded disabled:opacity-25"
                      title="کاهش اولویت"
                    >
                      <ArrowLeft className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleRemoveStep(idx)}
                      className="p-0.5 hover:bg-rose-50 text-slate-400 hover:text-rose-600 rounded"
                      title="حذف از زنجیره اولویت"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              );
            })}

            {/* Inline + Add Any Predictive Column to Priority Chain */}
            <div className="inline-flex items-center gap-1 rounded-lg border border-dashed border-slate-300 bg-white px-2 py-1">
              <select
                id="priority-add-column-select"
                value={addColKey}
                onChange={(e) => handleSelectAddCol(e.target.value)}
                className="h-5 text-[11px] bg-transparent text-slate-700 focus:outline-none max-w-[180px]"
              >
                <option value="">+ افزودن ستون از ۹۴ ستون...</option>
                {predictiveCols.map((c) => (
                  <option key={c.col_key} value={c.col_key}>
                    {c.excel_letter}:{c.name} ({c.persian_label})
                  </option>
                ))}
              </select>
              {addColKey &&
                (columnDefaults[addColKey]
                  ? columnDefaults[addColKey].has_numeric_bounds
                  : colMap[addColKey]?.has_numeric) && (
                  <input
                    dir="ltr"
                    type="number"
                    step="any"
                    min={0}
                    value={addTol}
                    onChange={(e) => setAddTol(e.target.value)}
                    placeholder="±Tol"
                    className="h-5 w-14 rounded border border-slate-300 px-1 font-mono text-[10px]"
                  />
                )}
              <button
                type="button"
                disabled={!addColKey}
                onClick={handleAddStep}
                className="h-5 px-2 rounded bg-sky-700 hover:bg-sky-800 text-white text-[10px] font-bold flex items-center gap-0.5 disabled:opacity-35"
              >
                <Plus className="h-3 w-3" />
                <span>افزودن</span>
              </button>
            </div>
          </div>
        </CollapsibleBox>
      )}
    </section>
  );
};

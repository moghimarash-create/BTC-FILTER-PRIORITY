import React, { useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  ChevronDown,
  ChevronUp,
  CopyCheck,
  Layers,
  Plus,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import {
  ChainStep,
  ColumnSchemaItem,
  PriorityChain,
  TimeframeMode,
  WeeklyScheduleResponse,
} from '../types';

interface Props {
  timeframe?: TimeframeMode;
  allColumns: ColumnSchemaItem[];
  chains: PriorityChain[];
  activeChain: PriorityChain | null;
  scorecardWindow: string;
  onChangeScorecardWindow: (w: string) => void;
  scorecardData: WeeklyScheduleResponse | null;
  minSamples: number;
  onChangeMinSamples: (n: number) => void;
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
  chains,
  activeChain,
  scorecardWindow,
  onChangeScorecardWindow,
  scorecardData,
  minSamples,
  onChangeMinSamples,
  onSaveChain,
  onCopyChainToManualFilters,
  onOpenWeeklyTab,
  onNotify,
}) => {
  const [expandedChainEditor, setExpandedChainEditor] = useState<boolean>(true);
  const [addColKey, setAddColKey] = useState<string>('');
  const [addTol, setAddTol] = useState<string>('0');
  const [saveNewName, setSaveNewName] = useState<string>('');
  const [showSaveModal, setShowSaveModal] = useState<boolean>(false);

  const isWeekly = timeframe === 'weekly';
  const steps = activeChain?.steps || [];
  const summary = scorecardData?.summary;

  const colMap = React.useMemo(() => {
    const m: Record<string, ColumnSchemaItem> = {};
    for (const c of allColumns) m[c.col_key] = c;
    return m;
  }, [allColumns]);

  const predictiveCols = React.useMemo(
    () =>
      allColumns.filter(
        (c) =>
          c.kind !== 'blank' &&
          !c.is_outcome &&
          !(isWeekly && (c.col_key === 'DAY' || c.col_key === 'Weekday'))
      ),
    [allColumns, isWeekly]
  );

  const handleToggleStep = async (idx: number) => {
    if (!activeChain) return;
    const next = steps.map((s, i) => (i === idx ? { ...s, enabled: !s.enabled } : s));
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleMoveStep = async (idx: number, dir: -1 | 1) => {
    if (!activeChain) return;
    const target = idx + dir;
    if (target < 0 || target >= steps.length) return;
    const next = [...steps];
    const [picked] = next.splice(idx, 1);
    next.splice(target, 0, picked);
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleRemoveStep = async (idx: number) => {
    if (!activeChain) return;
    const next = steps.filter((_, i) => i !== idx);
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleChangeStepTol = async (idx: number, nextTol: number) => {
    if (!activeChain) return;
    const next = steps.map((s, i) =>
      i === idx
        ? {
            ...s,
            tolerance: nextTol,
            mode: (nextTol > 0 ? 'range' : 'exact') as 'exact' | 'range',
          }
        : s
    );
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleAddStep = async () => {
    if (!activeChain || !addColKey) return;
    const meta = colMap[addColKey];
    const t = meta?.has_numeric ? Math.max(0, Number(addTol) || 0) : 0;
    const next: ChainStep[] = [
      ...steps,
      {
        col_key: addColKey,
        mode: t > 0 ? 'range' : 'exact',
        tolerance: t,
        enabled: true,
      },
    ];
    await onSaveChain({ chain_id: activeChain.id, steps: next });
    setAddColKey('');
    setAddTol('0');
  };

  const handleSaveAsNewFormula = async () => {
    if (!activeChain || !saveNewName.trim()) return;
    await onSaveChain({
      name: saveNewName.trim(),
      method_badge: isWeekly ? 'WEEKLY-USER' : 'USER-PRIO',
      order_mode: activeChain.order_mode || 'priority',
      min_samples: minSamples,
      max_cap: activeChain.max_cap ?? null,
      steps: activeChain.steps,
    });
    setSaveNewName('');
    setShowSaveModal(false);
    onNotify(
      isWeekly
        ? 'فرمول اولویت هفتگی جدید ذخیره و فعال شد.'
        : 'فرمول اولویت جدید در بانک فرمول‌ها ذخیره و فعال شد.'
    );
  };

  const windowOptions: ReadonlyArray<readonly [string, string]> = isWeekly
    ? [
        ['3m', '۳ ماه اخیر (~۱۳ هفته)'],
        ['6m', '۶ ماه اخیر (~۲۶ هفته)'],
        ['1y', '۱ سال اخیر (~۵۲ هفته)'],
        ['2y', '۲ سال اخیر (~۱۰۴ هفته)'],
      ]
    : [
        ['1m', '۱ ماه اخیر (هفتگی)'],
        ['3m', '۳ ماه اخیر'],
        ['6m', '۶ ماه اخیر'],
        ['1y', '۱ سال اخیر'],
      ];

  const pendingCount = summary?.pending_days ?? (isWeekly ? 11 : 52);

  return (
    <section
      id="priority-winloss-scorecard"
      data-testid="priority-winloss-scorecard"
      className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-xs space-y-3"
    >
      {/* Row 1: Title + Scorecard Horizon Pills + Priority Chain Selector */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1.5">
            <Sparkles className="h-4 w-4 text-amber-500" />
            <h2 className="text-xs sm:text-sm font-extrabold text-slate-900">
              {isWeekly
                ? 'کارنامه برد و باخت هفتگی (جمع خام ۷۹۰ هفته ↔ KXGOLDW) و زنجیره اولویت هفتگی'
                : 'کارنامه برد و باخت بدون نشت داده و زنجیره اولویت ستون‌ها (100% Excel Bounds)'}
            </h2>
          </div>

          {/* Evaluation Window Switch */}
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
            title={
              isWeekly
                ? 'در ارزیابی هر هفته هدف T، فقط هفته‌های تسویه‌شده اکیداً قبل از همان هفته (Week_End_Date < T) بررسی می‌شوند و هیچ هفته‌ای حذف نمی‌شود'
                : 'در ارزیابی هر روز هدف T، فقط ردیف‌های تسویه‌شده اکیداً قبل از همان روز (Date < T) در دیتابیس بررسی می‌شوند و هیچ روزی حذف نمی‌شود'
            }
          >
            <ShieldCheck className="h-3.5 w-3.5 text-sky-600" />
            <span>
              {isWeekly
                ? 'Walk-Forward (Week_End < Target) · پوشش ۱۰۰٪ هفته‌ها'
                : 'Walk-Forward (< Target) · پوشش ۱۰۰٪ روزها'}
            </span>
          </span>
        </div>

        {/* Right: Collapse/Expand Priority Boxes */}
        <div className="flex items-center gap-1.5">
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

          <button
            type="button"
            onClick={() => setExpandedChainEditor((v) => !v)}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-slate-50 hover:bg-slate-100 text-slate-700 text-[11px] font-bold flex items-center gap-1"
          >
            <Layers className="h-3.5 w-3.5 text-slate-600" />
            <span>{expandedChainEditor ? 'جمع‌کردن باکس اولویت' : 'ویرایش اولویت ستون‌ها'}</span>
            {expandedChainEditor ? (
              <ChevronUp className="h-3.5 w-3.5" />
            ) : (
              <ChevronDown className="h-3.5 w-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Row 2: 4 Anti-Leakage KPI Cards (matching GOLD-FORMULA-PRIORITY Scorecard + TP1/TP2 Hit Rates) */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-2.5">
        <div className="rounded-lg border border-emerald-200 bg-emerald-50/70 px-3.5 py-2 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-bold text-emerald-900">
              {isWeekly ? 'هفته‌های برد (WIN)' : 'برد (WIN)'}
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
            {(summary?.settled_wins ?? 0).toLocaleString()}
          </div>
        </div>

        <div className="rounded-lg border border-rose-200 bg-rose-50/70 px-3.5 py-2 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-bold text-rose-900">
              {isWeekly ? 'هفته‌های باخت (LOSS)' : 'باخت (LOSS)'}
            </div>
            <div className="text-[10px] text-rose-800/80 font-mono mt-0.5" dir="ltr">
              UP: {summary?.up_signals?.losses ?? 0}L · DN: {summary?.down_signals?.losses ?? 0}L
            </div>
          </div>
          <div
            data-testid="scorecard-kpi-losses"
            className="font-mono text-xl sm:text-2xl font-extrabold text-rose-800 tabular-nums"
          >
            {(summary?.settled_losses ?? 0).toLocaleString()}
          </div>
        </div>

        <div
          onClick={onOpenWeeklyTab}
          className="rounded-lg border border-amber-200 bg-amber-50/70 hover:bg-amber-100/60 px-3.5 py-2 flex items-center justify-between cursor-pointer transition-colors"
          title="کلیک برای مشاهده تفکیک کامل هفته‌به‌هفته و اصابت تارگت‌های ۱۷:۰۰"
        >
          <div>
            <div className="text-[11px] font-bold text-amber-950">درصد برد (Win Rate %)</div>
            <div className="text-[10px] text-amber-900/90 mt-0.5 font-semibold">
              {isWeekly ? (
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
                  {summary?.weeks_90_plus !== undefined && (
                    <span>
                      {' '}
                      (≥۹۰٪: <b className="font-mono">{summary.weeks_90_plus}</b>)
                    </span>
                  )}
                </>
              )}
            </div>
            {summary?.overall_tp1_hit_pct !== undefined && (
              <div
                data-testid="scorecard-kpi-tp-hitrate"
                className="text-[10px] text-amber-950 font-extrabold mt-0.5"
                title="نرخ اصابت کل بازه (Walk-Forward بدون نشت داده)"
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
            {summary ? `${summary.overall_win_rate_pct.toFixed(1)}%` : '—'}
          </div>
        </div>

        <div className="rounded-lg border border-teal-200 bg-teal-50/70 px-3.5 py-2 flex items-center justify-between">
          <div>
            <div className="text-[11px] font-bold text-teal-950">
              {isWeekly
                ? `برآیند دلاری و ${pendingCount} هفته پیش‌رو`
                : 'برآیند دلاری و ۵۲ روز پیش‌رو'}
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
              (summary?.total_pnl_usd ?? 0) >= 0 ? 'text-teal-800' : 'text-rose-700'
            }`}
          >
            {(summary?.total_pnl_usd ?? 0) >= 0 ? '+' : ''}$
            {(summary?.total_pnl_usd ?? 0).toFixed(1)}
          </div>
        </div>
      </div>

      {/* Row 3: Interactive Priority Formula & Ordered Column Boxes (Priority 1 -> Priority 2 -> ...) */}
      {expandedChainEditor && activeChain && (
        <div className="rounded-lg border border-slate-200 bg-slate-50/90 p-2.5 space-y-2.5">
          {/* Preset Selector + Min Samples + Order Mode + Save New */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-extrabold text-slate-800">فرمول اولویت فعال:</span>
              <select
                id="active-priority-chain-select"
                value={activeChain.id}
                onChange={(e) => onSaveChain({ chain_id: e.target.value })}
                className="h-7 rounded-md border border-slate-300 bg-white px-2 text-xs font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600 max-w-md"
              >
                {chains.map((ch) => (
                  <option key={ch.id} value={ch.id}>
                    {ch.name}
                  </option>
                ))}
              </select>

              <div className="inline-flex items-center gap-1 rounded-md border border-slate-300 bg-white px-2 h-7 text-[11px]">
                <span className="text-slate-600 font-medium">حداقل ردیف مشابه اکسل:</span>
                <select
                  id="priority-min-samples-select"
                  value={minSamples}
                  onChange={(e) => {
                    const n = Number(e.target.value);
                    onChangeMinSamples(n);
                    onSaveChain({ chain_id: activeChain.id, min_samples: n });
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
                  value={activeChain.order_mode || 'priority'}
                  onChange={(e) =>
                    onSaveChain({
                      chain_id: activeChain.id,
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

            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => setShowSaveModal((v) => !v)}
                className="h-7 px-2.5 rounded-md border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-900 text-[11px] font-bold flex items-center gap-1"
              >
                <Save className="h-3 w-3" />
                <span>ذخیره فرمول جدید</span>
              </button>

              {activeChain.id.startsWith('custom-') && (
                <button
                  type="button"
                  onClick={() => onSaveChain({ delete_chain_id: activeChain.id })}
                  className="h-7 px-2 rounded-md border border-rose-300 bg-white hover:bg-rose-50 text-rose-700 text-[11px] font-bold flex items-center gap-1"
                  title="حذف این فرمول سفارشی"
                >
                  <Trash2 className="h-3 w-3" />
                </button>
              )}

              <button
                type="button"
                onClick={() => onSaveChain({ reset_defaults: true })}
                className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-slate-600 text-[11px] flex items-center gap-1"
                title="بازگردانی فرمول‌های پیش‌فرض طلا"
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
                placeholder="نام فرمول اولویت جدید (مثلاً فرمول هفتگی شخصی طلا)..."
                className="h-7 flex-1 min-w-[220px] rounded border border-slate-300 px-2.5 text-xs focus:outline-none focus:ring-1 focus:ring-emerald-600"
              />
              <button
                type="button"
                onClick={handleSaveAsNewFormula}
                className="h-7 px-3 rounded bg-emerald-600 hover:bg-emerald-700 text-white text-xs font-bold"
              >
                ثبت فرمول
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

          {/* Ordered Priority Step Boxes (#1 -> #2 -> #3 ...) */}
          <div className="flex flex-wrap items-center gap-1.5">
            {steps.map((st, idx) => {
              const meta = colMap[st.col_key];
              const isNum = Boolean(meta?.has_numeric);
              return (
                <div
                  key={`${st.col_key}-${idx}`}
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

                  <span dir="ltr" className="font-mono font-bold">
                    {meta ? `${meta.excel_letter}:` : ''}
                    {st.col_key.replace('ELE-', '')}
                  </span>

                  {isNum ? (
                    <input
                      dir="ltr"
                      type="number"
                      step="any"
                      min={0}
                      value={st.tolerance}
                      onChange={(e) => handleChangeStepTol(idx, Math.max(0, Number(e.target.value) || 0))}
                      title="دامنه عددی اطراف مقدار روز هدف (±0 برای تطبیق دقیق)"
                      className="h-5 w-14 rounded border border-slate-300 bg-slate-50 px-1 font-mono text-[10px] font-bold text-sky-800"
                    />
                  ) : (
                    <span className="rounded bg-slate-100 px-1 text-[10px] text-slate-600">دقیق</span>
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

            {/* Inline + Add Any of 94 Columns to Priority Chain */}
            <div className="inline-flex items-center gap-1 rounded-lg border border-dashed border-slate-300 bg-white px-2 py-1">
              <select
                id="priority-add-column-select"
                value={addColKey}
                onChange={(e) => setAddColKey(e.target.value)}
                className="h-5 text-[11px] bg-transparent text-slate-700 focus:outline-none max-w-[180px]"
              >
                <option value="">+ افزودن ستون از ۹۴ ستون...</option>
                {predictiveCols.map((c) => (
                  <option key={c.col_key} value={c.col_key}>
                    {c.excel_letter}:{c.name} ({c.persian_label})
                  </option>
                ))}
              </select>
              {addColKey && colMap[addColKey]?.has_numeric && (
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
        </div>
      )}
    </section>
  );
};

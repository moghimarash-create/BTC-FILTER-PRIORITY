import React, { useEffect, useMemo, useState } from 'react';
import { CheckCircle2, Layers, Plus, RotateCcw, SlidersHorizontal, Sparkles, Zap } from 'lucide-react';
import { api } from '../api';
import {
  ChainStep,
  ColumnSchemaItem,
  OptimizedChainCandidate,
  PriorityChain,
  TimeframeMode,
} from '../types';
import { CollapsibleBox } from './CollapsibleBox';

interface Props {
  profileId: string;
  timeframe?: TimeframeMode;
  allColumns: ColumnSchemaItem[];
  activeChain: PriorityChain | null;
  chains: PriorityChain[];
  onSaveChain: (payload: {
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    steps?: ChainStep[];
    reset_defaults?: boolean;
  }) => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
}

const FAMILY_BADGE_STYLES: Record<string, string> = {
  astro_power: 'bg-purple-100 text-purple-900 border-purple-300',
  bcd_channel: 'bg-sky-100 text-sky-900 border-sky-300',
  elements_prim_p: 'bg-amber-100 text-amber-950 border-amber-300',
  planets_fast_outer: 'bg-indigo-100 text-indigo-900 border-indigo-300',
  interaction: 'bg-teal-100 text-teal-900 border-teal-300',
  dom_elements: 'bg-emerald-100 text-emerald-900 border-emerald-300',
  geomancy: 'bg-fuchsia-100 text-fuchsia-900 border-fuchsia-300',
  polarity_5x5: 'bg-rose-100 text-rose-900 border-rose-300',
  calendar_ruler: 'bg-slate-200 text-slate-800 border-slate-300',
};

function stepsSignature(steps: ChainStep[] | undefined): string {
  if (!steps || steps.length === 0) return '';
  return steps
    .filter((s) => s.enabled !== false)
    .map((s) => `${s.col_key}:${s.mode}:${Number(s.tolerance || 0).toFixed(4)}`)
    .join('|');
}

export const PriorityOptimizerTab: React.FC<Props> = ({
  profileId,
  timeframe = 'daily',
  activeChain,
  chains,
  onSaveChain,
  onNotify,
}) => {
  const isWeekly = timeframe === 'weekly';
  const [minSamples, setMinSamples] = useState<number>(activeChain?.min_samples ?? 5);
  const [maxSteps, setMaxSteps] = useState<number>(isWeekly ? 5 : 6);
  const [requireDayFirst, setRequireDayFirst] = useState<boolean>(true);
  const [targetWindow, setTargetWindow] = useState<string>('composite');
  const [diversifyFamilies, setDiversifyFamilies] = useState<boolean>(true);
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [results, setResults] = useState<OptimizedChainCandidate[]>([]);
  const [metaInfo, setMetaInfo] = useState<{
    ms: number;
    candidates: number;
    windowLabels: string[];
  } | null>(null);

  useEffect(() => {
    setResults([]);
    setMetaInfo(null);
    setMinSamples(activeChain?.min_samples ?? (isWeekly ? 4 : 5));
    setMaxSteps(isWeekly ? 5 : 6);
    setTargetWindow('composite');
  }, [timeframe, activeChain?.min_samples, isWeekly]);

  const disc1Id = isWeekly ? 'weekly_discovery_1' : 'daily_discovery_1';
  const disc2Id = isWeekly ? 'weekly_discovery_2' : 'daily_discovery_2';

  const disc1Sig = useMemo(() => {
    const ch = chains.find((c) => c.id === disc1Id);
    if (!ch || ch.is_empty) return '';
    return stepsSignature(ch.steps);
  }, [chains, disc1Id]);

  const disc2Sig = useMemo(() => {
    const ch = chains.find((c) => c.id === disc2Id);
    if (!ch || ch.is_empty) return '';
    return stepsSignature(ch.steps);
  }, [chains, disc2Id]);

  const visibleResults = useMemo(() => {
    if (!diversifyFamilies) return results;
    const colCounts: Record<string, number> = {};
    const out: OptimizedChainCandidate[] = [];
    for (const c of results) {
      const leadKey = c.lead_col_key || c.steps[0]?.col_key || String(c.rank);
      const cur = colCounts[leadKey] || 0;
      if (cur < 2) {
        colCounts[leadKey] = cur + 1;
        out.push(c);
      }
    }
    return out;
  }, [results, diversifyFamilies]);

  const handleRunOptimizer = async () => {
    setIsRunning(true);
    try {
      const res = await api.runPriorityOptimizer({
        profile_id: profileId,
        timeframe,
        min_samples: minSamples,
        max_steps: maxSteps,
        require_day_first: isWeekly ? false : requireDayFirst,
        target_window: targetWindow,
      });
      setResults(res.chains);
      setMetaInfo({
        ms: res.query_ms,
        candidates: res.evaluated_candidates,
        windowLabels: res.window_labels || [],
      });
      onNotify(
        `بهینه‌سازی چندبازه Walk-Forward (${isWeekly ? 'هفتگی 13W/26W/52W/104W' : 'روزانه'}) روی ${res.evaluated_candidates} کاندید ۹۴ ستونی در ${res.query_ms} میلی‌ثانیه کامل شد.`
      );
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در اجرای بهینه‌ساز', true);
    } finally {
      setIsRunning(false);
    }
  };

  const handleSaveToDiscoverySlot = async (cand: OptimizedChainCandidate, slotNum: 1 | 2) => {
    const slotId = isWeekly ? `weekly_discovery_${slotNum}` : `daily_discovery_${slotNum}`;
    await onSaveChain({
      chain_id: slotId,
      method_badge: isWeekly ? `WEEKLY-DISC-${slotNum}` : `DAILY-DISC-${slotNum}`,
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify(`فرمول ردیف #${cand.rank} در اسلات «🧪 فرمول کشف ${slotNum}» نشست و فعال شد.`);
  };

  const handleAddAsNewCustomFormula = async (cand: OptimizedChainCandidate) => {
    await onSaveChain({
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify(`فرمول ردیف #${cand.rank} به عنوان فرمول جدید به انتهای لیست فرمول‌ها اضافه و فعال شد.`);
  };

  const hdrW1 = isWeekly ? 'برد ۳ ماه (۱۳ هفته)' : 'برد ۱ ماه (۳۰ روز)';
  const hdrW2 = isWeekly ? 'برد ۶ ماه (۲۶ هفته)' : 'برد ۳ ماه (۹۱ روز)';
  const hdrW3 = isWeekly ? 'برد ۱ سال (۵۲ هفته)' : 'برد ۶ ماه (۱۸۲ روز)';
  const hdrW4 = isWeekly ? 'برد ۲ سال (۱۰۴ هفته)' : 'برد ۱ سال (۳۶۵ روز)';

  const paramsSummaryPills = (
    <>
      <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-bold">
        MIN-{minSamples} · DEPTH-{maxSteps}
      </span>
      <span className="rounded bg-indigo-50 border border-indigo-200 text-indigo-900 px-2 py-0.5 font-bold">
        {isWeekly ? 'هفتگی 13W/26W/52W/104W' : 'روزانه ۷ روزه 30D/91D/182D/365D'}
      </span>
    </>
  );

  const resultsSummaryPills =
    visibleResults.length > 0 ? (
      <>
        <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5 font-mono font-extrabold ltr-num">
          Top #1: {visibleResults[0].w2_win_rate ?? visibleResults[0].win_rate_3m}% (
          {visibleResults[0].w2_wins ?? visibleResults[0].wins_3m}/
          {visibleResults[0].w2_days ?? visibleResults[0].days_3m})
        </span>
        <span className="rounded bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5 font-mono font-bold ltr-num">
          {visibleResults.length} فرمول · {metaInfo?.ms ?? 0} ms
        </span>
      </>
    ) : (
      <span className="text-slate-500">آماده اجرای جستجوی ۹۴ ستونی</span>
    );

  return (
    <div className="flex flex-col gap-3">
      {/* Box 1: Collapsible Optimizer Parameters & Settings */}
      <CollapsibleBox
        storageKey="tab4_optimizer_params"
        title={
          isWeekly
            ? '۱. پارامترها و تنظیمات موتور کشف چندبازه هفتگی روی ۷۷۳ هفته جمع خام (13W / 26W / 52W / 104W ↔ KXBTCD 17:00 ET)'
            : '۱. پارامترها و تنظیمات موتور کشف چندبازه روزانه روی تقویم ۷ روزه بیت‌کوین (30D / 91D / 182D / 365D ↔ KXBTCD 17:00 ET)'
        }
        icon={<SlidersHorizontal className="h-4 w-4 text-amber-600" />}
        summaryPills={paramsSummaryPills}
        headerRight={
          <button
            type="button"
            onClick={() => onSaveChain({ reset_defaults: true })}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-[11px] font-semibold text-slate-700 flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" />
            <span>
              {isWeekly ? 'بازنشانی اسلات‌های هفتگی' : 'بازنشانی اسلات‌های روزانه'}
            </span>
          </button>
        }
        bodyClassName="p-4 border-t border-slate-200/80 space-y-3"
      >
        <p className="text-xs text-slate-600 leading-relaxed">
          {isWeekly ? (
            <>
              این موتور بدون هیچ فرمول خطی یا حذف هفته، تمام ستون‌های پیش‌بین جمع خام هفتگی (
              <span className="font-mono">A..CI</span> بدون ستون ثابت <span className="font-mono">DAY</span>) را با شرط اکید{' '}
              <b className="font-mono">Week_End_Date &lt; Target</b> به‌طور هم‌زمان در ۴ افق واقعی{' '}
              <b>۱۳ هفته، ۲۶ هفته، ۵۲ هفته و ۱۰۴ هفته</b> آزمایش کرده و بر اساس پایداری چندبازه، نرخ اصابت{' '}
              <b className="font-mono">TP1</b>، برآیند دلاری ۱ ساله و خلوص همزادها رتبه‌بندی می‌کند.
            </>
          ) : (
            <>
              این موتور بدون هیچ فرمول خطی یا حذف روز، تمام ستون‌های پیش‌بین شیت ۹۴ ستونی ۷ روزه بیت‌کوین (
              <span className="font-mono">A..CI</span>) را با شرط سخت‌گیرانه{' '}
              <b className="font-mono">Date &lt; Target</b> در ۴ افق واقعی ۳۰ روز، ۹۱ روز، ۱۸۲ روز و ۳۶۵ روز آزمایش و رتبه‌بندی می‌کند.
            </>
          )}
        </p>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">
              {isWeekly ? 'حداقل هفته مشابه اکسل:' : 'حداقل ردیف مشابه اکسل:'}
            </span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-sky-800 focus:outline-none"
            >
              <option value={3}>3 {isWeekly ? 'هفته' : 'ردیف'}</option>
              <option value={4}>4 {isWeekly ? 'هفته' : 'ردیف'}</option>
              <option value={5}>5 {isWeekly ? 'هفته' : 'ردیف'}</option>
              <option value={7}>7 {isWeekly ? 'هفته' : 'ردیف'}</option>
              <option value={10}>10 {isWeekly ? 'هفته' : 'ردیف'}</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداکثر عمق اولویت:</span>
            <select
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-sky-800 focus:outline-none"
            >
              <option value={3}>3 ستون</option>
              <option value={4}>4 ستون</option>
              <option value={5}>5 ستون</option>
              <option value={6}>6 ستون</option>
              <option value={7}>7 ستون</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">معیار رتبه‌بندی:</span>
            <select
              id="optimizer-target-window-select"
              value={targetWindow}
              onChange={(e) => setTargetWindow(e.target.value)}
              className="bg-transparent font-bold text-slate-800 focus:outline-none"
            >
              {isWeekly ? (
                <>
                  <option value="composite">
                    ترکیبی ضد-Overfit (13W + 26W ➔ 52W ➔ 104W ➔ TP1%) ★ پیشنهادی
                  </option>
                  <option value="6m_1y">ترکیبی ۶ ماه (۲۶ هفته) + ۱ سال (۵۲ هفته)</option>
                  <option value="6m">حداکثر برد ۶ ماه (۲۶ هفته)</option>
                  <option value="1y">پایداری ۱ سال (۵۲ هفته)</option>
                  <option value="2y">پایداری ۲ سال (۱۰۴ هفته)</option>
                </>
              ) : (
                <>
                  <option value="composite">
                    ترکیبی چندبازه ضد-Overfit (30D + 91D + 182D + 365D + TP1%) ★ پیشنهادی
                  </option>
                  <option value="1m">حداکثر برد ۱ ماه اخیر (۳۰ روز)</option>
                  <option value="3m">پایداری ۳ ماه اخیر (۹۱ روز)</option>
                  <option value="6m">پایداری ۶ ماه اخیر (۱۸۲ روز)</option>
                  <option value="1y">پایداری ۱ سال اخیر (۳۶۵ روز)</option>
                </>
              )}
            </select>
          </div>

          {!isWeekly && (
            <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={requireDayFirst}
                onChange={(e) => setRequireDayFirst(e.target.checked)}
                className="accent-sky-700"
              />
              <span>شروع با ستون DAY (هم‌روز هفته)</span>
            </label>
          )}

          <button
            id="run-priority-optimizer-btn"
            type="button"
            onClick={handleRunOptimizer}
            disabled={isRunning}
            className={`h-8 px-4 rounded-md text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs transition disabled:opacity-50 mr-auto ${
              isWeekly ? 'bg-indigo-700 hover:bg-indigo-800' : 'bg-sky-700 hover:bg-sky-800'
            }`}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>
              {isRunning
                ? 'در حال جستجوی ۴ بازه Walk-Forward روی ۹۴ ستون...'
                : isWeekly
                ? 'اجرای کشف بهترین فرمول ۹۴ ستونی هفتگی'
                : 'اجرای کشف بهترین اولویت ۹۴ ستون'}
            </span>
          </button>
        </div>
      </CollapsibleBox>

      {/* Box 2: Collapsible Discovered Priority Chains Table */}
      <CollapsibleBox
        storageKey="tab4_optimizer_results"
        title={
          isWeekly
            ? '۲. جدول زنجیره‌های اولویت کشف‌شده هفتگی (۴ بازه واقعی ۱۳ / ۲۶ / ۵۲ / ۱۰۴ هفته + اصابت TP1 و نشاندن در کشف ۱ و ۲)'
            : '۲. جدول زنجیره‌های اولویت کشف‌شده روزانه (۴ بازه واقعی + اصابت TP1 و نشاندن در کشف ۱ و ۲)'
        }
        icon={<Layers className="h-4 w-4 text-indigo-700" />}
        summaryPills={resultsSummaryPills}
        bodyClassName="p-3.5 border-t border-slate-200/80 space-y-2.5"
      >
        {results.length === 0 ? (
          <div className="py-6 text-center text-xs text-slate-500 flex flex-col items-center gap-2">
            <Sparkles className="h-5 w-5 text-amber-500" />
            <span>
              روی دکمه «اجرای کشف بهترین فرمول ۹۴ ستونی» در باکس بالا کلیک کنید تا بهترین فرمول‌ها در ۴ بازه زمانی استخراج شوند و بتوانید دو خانواده مستقل را در <b>کشف ۱</b> و <b>کشف ۲</b> بنشانید.
            </span>
          </div>
        ) : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-3">
                <label
                  htmlFor="chk-optimizer-family-diversity"
                  className="inline-flex items-center gap-1.5 rounded-md border border-indigo-200 bg-indigo-50/70 px-2.5 py-1 font-bold text-indigo-950 cursor-pointer"
                >
                  <input
                    id="chk-optimizer-family-diversity"
                    data-testid="chk-optimizer-family-diversity"
                    type="checkbox"
                    checked={diversifyFamilies}
                    onChange={(e) => setDiversifyFamilies(e.target.checked)}
                    className="accent-indigo-700"
                  />
                  <span>تنوع خانواده ستون‌ها (حداکثر ۲ فرمول از هر ستون آغازین)</span>
                </label>

                <span className="text-slate-500">
                  پوشش ۱۰۰٪ ({isWeekly ? '۰ هفته حذف‌شده' : '۰ روز حذف‌شده'}) · فرمول‌های پایه ۱، ۲ و ۳ کاملاً قفل و محافظت‌شده هستند.
                </span>
              </div>

              {metaInfo && (
                <span dir="ltr" className="font-mono text-emerald-700 font-bold">
                  {metaInfo.candidates} candidates · {metaInfo.ms} ms
                </span>
              )}
            </div>

            <div className="rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-xs text-right" dir="rtl">
                <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 font-extrabold text-[11px]">
                  <tr>
                    <th className="px-2.5 py-2 w-10">#</th>
                    <th className="px-2.5 py-2">خانواده ستون آغازین و ترتیب اولویت ستون‌ها</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW1}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW2}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW3}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">{hdrW4}</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">اصابت TP1 (%)</th>
                    <th className="px-2 py-2 text-center whitespace-nowrap">
                      خلوص همزادها / برآیند ۱سال
                    </th>
                    <th className="px-2.5 py-2 text-center whitespace-nowrap">
                      عملیات ذخیره تک‌کلیکی (کشف ۱ / کشف ۲ / جدید)
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {visibleResults.map((cand) => {
                    const sig = stepsSignature(cand.steps);
                    const inDisc1 = Boolean(sig && disc1Sig === sig);
                    const inDisc2 = Boolean(sig && disc2Sig === sig);
                    const famCls =
                      FAMILY_BADGE_STYLES[cand.lead_family_key || ''] ||
                      'bg-slate-100 text-slate-800 border-slate-300';

                    const w1Wr = cand.w1_win_rate ?? cand.win_rate_1m;
                    const w1Wins = cand.w1_wins ?? cand.wins_1m;
                    const w1Days = cand.w1_days ?? cand.days_1m;

                    const w2Wr = cand.w2_win_rate ?? cand.win_rate_3m;
                    const w2Wins = cand.w2_wins ?? cand.wins_3m;
                    const w2Days = cand.w2_days ?? cand.days_3m;

                    const w3Wr = cand.w3_win_rate ?? 0;
                    const w3Wins = cand.w3_wins ?? 0;
                    const w3Days = cand.w3_days ?? 0;

                    const w4Wr = cand.w4_win_rate ?? 0;
                    const w4Wins = cand.w4_wins ?? 0;
                    const w4Days = cand.w4_days ?? 0;

                    const pnl1y = isWeekly
                      ? cand.pnl_1y_usd ?? cand.w3_pnl_usd ?? 0
                      : cand.w4_pnl_usd ?? cand.pnl_1y_usd ?? 0;

                    return (
                      <tr
                        key={cand.rank}
                        data-testid={`optimizer-row-${cand.rank}`}
                        className={
                          inDisc1 || inDisc2
                            ? 'bg-emerald-50/55 hover:bg-emerald-50'
                            : 'hover:bg-sky-50/40'
                        }
                      >
                        <td className="px-2.5 py-2.5 font-mono font-extrabold text-slate-500">
                          #{cand.rank}
                        </td>

                        <td className="px-2.5 py-2.5 space-y-1">
                          <div className="flex flex-wrap items-center gap-1.5">
                            {cand.lead_family_label && (
                              <span
                                data-testid={`optimizer-family-badge-${cand.rank}`}
                                className={`rounded border px-1.5 py-0.2 text-[10px] font-extrabold ${famCls}`}
                              >
                                {cand.lead_family_label}
                              </span>
                            )}
                            {inDisc1 && (
                              <span
                                data-testid="badge-active-disc1"
                                className="inline-flex items-center gap-0.5 rounded bg-emerald-600 text-white px-1.5 py-0.2 text-[10px] font-extrabold"
                              >
                                <CheckCircle2 className="h-3 w-3" />
                                <span>✓ فعال در کشف ۱</span>
                              </span>
                            )}
                            {inDisc2 && (
                              <span
                                data-testid="badge-active-disc2"
                                className="inline-flex items-center gap-0.5 rounded bg-teal-700 text-white px-1.5 py-0.2 text-[10px] font-extrabold"
                              >
                                <CheckCircle2 className="h-3 w-3" />
                                <span>✓ فعال در کشف ۲</span>
                              </span>
                            )}
                            <span className="text-[10px] font-mono text-emerald-700 font-bold">
                              100% (0 حذف)
                            </span>
                          </div>
                          <div className="font-mono text-[11px] font-bold text-slate-900">
                            {cand.chain_title}
                          </div>
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-extrabold text-emerald-700 whitespace-nowrap ltr-num">
                          {w1Wr}% ({w1Wins}/{w1Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-extrabold text-teal-800 whitespace-nowrap ltr-num">
                          {w2Wr}% ({w2Wins}/{w2Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-bold text-sky-800 whitespace-nowrap ltr-num">
                          {w3Wr}% ({w3Wins}/{w3Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono font-bold text-indigo-900 whitespace-nowrap ltr-num">
                          {w4Wr}% ({w4Wins}/{w4Days})
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono whitespace-nowrap ltr-num">
                          <div className="font-extrabold text-amber-950">
                            {(cand.tp1_hit_pct ?? 0).toFixed(1)}%
                          </div>
                          {cand.tp1_hit_pct_6m !== undefined && (
                            <div className="text-[10px] text-slate-500">
                              {isWeekly ? '26W' : '3M'}: {cand.tp1_hit_pct_6m.toFixed(1)}%
                            </div>
                          )}
                        </td>

                        <td className="px-2 py-2.5 text-center font-mono whitespace-nowrap ltr-num">
                          <div className="font-extrabold text-slate-900">
                            Conf: {(cand.avg_confidence_pct ?? 0).toFixed(1)}%
                          </div>
                          <div
                            className={`text-[10px] font-bold ${
                              pnl1y >= 0 ? 'text-emerald-700' : 'text-rose-600'
                            }`}
                          >
                            1Y: {pnl1y >= 0 ? '+' : ''}${pnl1y.toFixed(1)}
                          </div>
                        </td>

                        <td className="px-2.5 py-2.5 text-center whitespace-nowrap">
                          <div className="inline-flex flex-wrap items-center justify-center gap-1">
                            <button
                              type="button"
                              data-testid={`opt-save-disc1-${cand.rank}`}
                              onClick={() => handleSaveToDiscoverySlot(cand, 1)}
                              className={`px-2 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-0.5 transition ${
                                inDisc1
                                  ? 'bg-emerald-600 text-white'
                                  : 'bg-indigo-700 hover:bg-indigo-800 text-white'
                              }`}
                              title="ذخیره مستقیم در اسلات 🧪 فرمول کشف ۱ و فعال‌سازی فوری"
                            >
                              <span>⚡ نشاندن در کشف ۱</span>
                            </button>

                            <button
                              type="button"
                              data-testid={`opt-save-disc2-${cand.rank}`}
                              onClick={() => handleSaveToDiscoverySlot(cand, 2)}
                              className={`px-2 py-1 rounded text-[10px] font-extrabold inline-flex items-center gap-0.5 transition ${
                                inDisc2
                                  ? 'bg-teal-700 text-white'
                                  : 'bg-violet-700 hover:bg-violet-800 text-white'
                              }`}
                              title="ذخیره مستقیم در اسلات 🧪 فرمول کشف ۲ و فعال‌سازی فوری"
                            >
                              <span>⚡ نشاندن در کشف ۲</span>
                            </button>

                            <button
                              type="button"
                              data-testid={`opt-save-new-${cand.rank}`}
                              onClick={() => handleAddAsNewCustomFormula(cand)}
                              className="px-2 py-1 rounded border border-slate-300 bg-white hover:bg-slate-100 text-slate-800 text-[10px] font-extrabold inline-flex items-center gap-0.5 transition"
                              title="افزودن به انتهای لیست فرمول‌ها بدون تغییر در کشف ۱ و کشف ۲"
                            >
                              <Plus className="h-3 w-3" />
                              <span>فرمول جدید</span>
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </CollapsibleBox>
    </div>
  );
};

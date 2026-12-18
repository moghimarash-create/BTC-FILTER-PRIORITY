import React, { useEffect, useState } from 'react';
import { Check, RotateCcw, Sparkles, Zap } from 'lucide-react';
import { api } from '../api';
import {
  ChainStep,
  ColumnSchemaItem,
  OptimizedChainCandidate,
  PriorityChain,
  TimeframeMode,
} from '../types';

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

export const PriorityOptimizerTab: React.FC<Props> = ({
  profileId,
  timeframe = 'daily',
  activeChain,
  onSaveChain,
  onNotify,
}) => {
  const isWeekly = timeframe === 'weekly';
  const [minSamples, setMinSamples] = useState<number>(activeChain?.min_samples ?? 5);
  const [maxSteps, setMaxSteps] = useState<number>(isWeekly ? 5 : 6);
  const [requireDayFirst, setRequireDayFirst] = useState<boolean>(true);
  const [targetWindow, setTargetWindow] = useState<string>(isWeekly ? '3m_6m' : '1m_3m');
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [results, setResults] = useState<OptimizedChainCandidate[]>([]);
  const [metaInfo, setMetaInfo] = useState<{
    ms: number;
    candidates: number;
    shortLabel: string;
    longLabel: string;
  } | null>(null);

  useEffect(() => {
    setResults([]);
    setMetaInfo(null);
    setMinSamples(activeChain?.min_samples ?? (isWeekly ? 4 : 5));
    setMaxSteps(isWeekly ? 5 : 6);
    setTargetWindow(isWeekly ? '3m_6m' : '1m_3m');
  }, [timeframe, activeChain?.min_samples, isWeekly]);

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
        shortLabel: res.short_window_label || (isWeekly ? '6m' : '1m'),
        longLabel: res.long_window_label || (isWeekly ? '1y' : '3m'),
      });
      onNotify(
        `بهینه‌سازی Walk-Forward (${isWeekly ? 'هفتگی ۷۹۰ هفته' : 'روزانه'}) روی ${res.evaluated_candidates} کاندید ۹۴ ستونی در ${res.query_ms} میلی‌ثانیه کامل شد.`
      );
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در اجرای بهینه‌ساز', true);
    } finally {
      setIsRunning(false);
    }
  };

  const handleActivateCandidate = async (cand: OptimizedChainCandidate) => {
    const title = isWeekly
      ? `فرمول هفتگی کشف‌شده #${cand.rank} (۶ماه: ${cand.win_rate_1m}% · ۱سال: ${cand.win_rate_3m}%)`
      : `فرمول کشف‌شده #${cand.rank} (${cand.win_rate_1m}% ماه اخیر · ${cand.weeks_80_plus_1m ?? 0}/${cand.total_weeks_1m ?? 0} هفته ≥۸۰٪)`;
    await onSaveChain({
      name: title,
      method_badge: isWeekly ? `W-OPT-${cand.rank}` : `OPT-${cand.rank}`,
      order_mode: 'priority',
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify('فرمول اولویت کشف‌شده ذخیره و در کل برنامه فعال شد.');
  };

  return (
    <div className="flex flex-col gap-3">
      <section className="p-4 bg-white border border-slate-200 rounded-xl shadow-xs space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-amber-500" />
            <h2 className="text-sm font-extrabold text-slate-900">
              {isWeekly
                ? 'موتور کشف بهترین ستون‌های اولویت‌دار هفتگی روی ۷۹۰ هفته جمع خام (پوشش ۱۰۰٪ هفته‌ها ↔ KXGOLDW)'
                : 'موتور کشف بهترین ستون‌های اولویت‌دار از ۹۴ ستون شیت (Priority Column Finder · پوشش ۱۰۰٪ روزها)'}
            </h2>
          </div>

          <button
            type="button"
            onClick={() => onSaveChain({ reset_defaults: true })}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" />
            <span>
              {isWeekly ? 'بازگردانی فرمول‌های پیش‌فرض هفتگی' : 'بازگردانی فرمول‌های پیش‌فرض طلا'}
            </span>
          </button>
        </div>

        <p className="text-xs text-slate-600 leading-relaxed">
          {isWeekly ? (
            <>
              این موتور بدون هیچ فرمول خطی یا حذف هفته، تمام ستون‌های پیش‌بین جمع خام هفتگی (
              <span className="font-mono">A..CI</span> بدون ستون ثابت <span className="font-mono">DAY</span>) را با شرط اکید{' '}
              <b className="font-mono">Week_End_Date &lt; Target</b> روی ۷۹۰ هفته آزمایش می‌کند تا ترکیب اولویتی با بیشترین نرخ برد پایدار ۶ ماهه و ۱ ساله را کشف کند.
            </>
          ) : (
            <>
              این موتور بدون هیچ فرمول خطی یا حذف روز، تمام ستون‌های پیش‌بین شیت ۹۴ ستونی (
              <span className="font-mono">A..CI</span>) را با شرط سخت‌گیرانه{' '}
              <b className="font-mono">Date &lt; Target</b> در محدوده واقعی مقادیر اکسل آزمایش می‌کند تا ترکیب و ترتیب اولویتی را بیابد که در تک‌تک روزهای هفته بیشترین نرخ برد هفتگی (۸۰٪ تا ۱۰۰٪) و ماهانه را ایجاد می‌کند.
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
            <span className="text-slate-600">معیار بهینه‌سازی:</span>
            <select
              value={targetWindow}
              onChange={(e) => setTargetWindow(e.target.value)}
              className="bg-transparent font-bold text-slate-800 focus:outline-none"
            >
              {isWeekly ? (
                <>
                  <option value="3m_6m">ترکیبی ۶ ماه (~۲۶ هفته) + ۱ سال (~۵۲ هفته) ★ پیشنهادی</option>
                  <option value="6m">حداکثر برد ۶ ماه اخیر (~۲۶ هفته)</option>
                  <option value="1y">پایداری ۱ سال اخیر (~۵۲ هفته)</option>
                </>
              ) : (
                <>
                  <option value="1m_3m">ترکیبی هفتگی ۱ ماه + پایداری ۳ ماه (پیشنهادی)</option>
                  <option value="1m">حداکثر برد هفتگی ۱ ماه اخیر</option>
                  <option value="3m">پایداری ۳ ماه اخیر</option>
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
                ? 'در حال جستجوی Walk-Forward روی ۹۴ ستون...'
                : isWeekly
                ? 'اجرای کشف بهترین فرمول ۹۴ ستونی هفتگی'
                : 'اجرای کشف بهترین اولویت ۹۴ ستون'}
            </span>
          </button>
        </div>

        {results.length > 0 && (
          <div className="pt-2 space-y-2">
            <div className="text-xs text-slate-500 flex items-center justify-between">
              <span>
                {isWeekly
                  ? 'بهترین زنجیره‌های اولویت کشف‌شده با پوشش ۱۰۰٪ هفته‌ها (۰ هفته حذف‌شده):'
                  : 'بهترین زنجیره‌های اولویت کشف‌شده با پوشش ۱۰۰٪ روزهای هفته (۰ روز حذف‌شده):'}
              </span>
              {metaInfo && (
                <span dir="ltr" className="font-mono text-emerald-700 font-bold">
                  {metaInfo.candidates} candidates · {metaInfo.ms} ms
                </span>
              )}
            </div>
            <div className="rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-xs text-right" dir="rtl">
                <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-bold">
                  <tr>
                    <th className="px-3 py-2 w-10">#</th>
                    <th className="px-3 py-2">ترتیب اولویت ستون‌ها و دامنه در محدوده اکسل</th>
                    <th className="px-3 py-2 text-center">
                      {isWeekly ? 'برد ۶ ماه اخیر (~۲۶ هفته)' : 'برد ۱ ماه اخیر'}
                    </th>
                    <th className="px-3 py-2 text-center">
                      {isWeekly ? 'برآیند ۶ ماه / ۱ سال ($)' : 'هفته‌های ≥۸۰٪ / ≥۹۰٪'}
                    </th>
                    <th className="px-3 py-2 text-center">
                      {isWeekly ? 'برد ۱ سال اخیر (~۵۲ هفته)' : 'برد ۳ ماه اخیر'}
                    </th>
                    <th className="px-3 py-2 text-center">{isWeekly ? 'پوشش هفته‌ها' : 'پوشش روزها'}</th>
                    <th className="px-3 py-2 text-center">ذخیره و فعال‌سازی</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {results.map((cand) => (
                    <tr key={cand.rank} className="hover:bg-sky-50/40">
                      <td className="px-3 py-2.5 font-mono font-extrabold text-slate-500">
                        #{cand.rank}
                      </td>
                      <td className="px-3 py-2.5 font-mono text-[11px] font-bold text-slate-900">
                        {cand.chain_title}
                      </td>
                      <td className="px-3 py-2.5 text-center font-mono font-extrabold text-emerald-700">
                        {cand.win_rate_1m}% ({cand.wins_1m}/{cand.days_1m})
                      </td>
                      <td className="px-3 py-2.5 text-center font-mono font-bold text-amber-900" dir="ltr">
                        {isWeekly ? (
                          <span>
                            6m: {(cand.pnl_1m_usd ?? 0) >= 0 ? '+' : ''}$
                            {(cand.pnl_1m_usd ?? 0).toFixed(1)} · 1y:{' '}
                            {(cand.pnl_3m_usd ?? 0) >= 0 ? '+' : ''}$
                            {(cand.pnl_3m_usd ?? 0).toFixed(1)}
                          </span>
                        ) : (
                          <span>
                            ≥80%: {cand.weeks_80_plus_1m ?? 0}/{cand.total_weeks_1m ?? 0} · ≥90%:{' '}
                            {cand.weeks_90_plus_1m ?? 0}/{cand.total_weeks_1m ?? 0}
                          </span>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-center font-mono font-bold text-sky-800">
                        {cand.win_rate_3m}% ({cand.wins_3m}/{cand.days_3m})
                      </td>
                      <td className="px-3 py-2.5 text-center font-mono font-extrabold text-emerald-700">
                        100% (0 حذف)
                      </td>
                      <td className="px-3 py-2.5 text-center">
                        <button
                          type="button"
                          onClick={() => handleActivateCandidate(cand)}
                          className={`px-3 py-1 rounded-md text-white font-bold text-[11px] inline-flex items-center gap-1 ${
                            isWeekly
                              ? 'bg-indigo-700 hover:bg-indigo-800'
                              : 'bg-sky-700 hover:bg-sky-800'
                          }`}
                        >
                          <Check className="h-3 w-3" />
                          <span>ذخیره و فعال‌سازی</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>
    </div>
  );
};

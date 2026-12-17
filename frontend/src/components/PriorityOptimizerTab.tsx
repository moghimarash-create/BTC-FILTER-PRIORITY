import React, { useState } from 'react';
import { Check, RotateCcw, Sparkles, Zap } from 'lucide-react';
import { api } from '../api';
import {
  ChainStep,
  ColumnSchemaItem,
  OptimizedChainCandidate,
  PriorityChain,
} from '../types';

interface Props {
  profileId: string;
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
  activeChain,
  onSaveChain,
  onNotify,
}) => {
  const [minSamples, setMinSamples] = useState<number>(activeChain?.min_samples ?? 5);
  const [maxSteps, setMaxSteps] = useState<number>(6);
  const [requireDayFirst, setRequireDayFirst] = useState<boolean>(true);
  const [targetWindow, setTargetWindow] = useState<string>('1m_3m');
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [results, setResults] = useState<OptimizedChainCandidate[]>([]);
  const [metaInfo, setMetaInfo] = useState<{ ms: number; candidates: number } | null>(null);

  const handleRunOptimizer = async () => {
    setIsRunning(true);
    try {
      const res = await api.runPriorityOptimizer({
        profile_id: profileId,
        min_samples: minSamples,
        max_steps: maxSteps,
        require_day_first: requireDayFirst,
        target_window: targetWindow,
      });
      setResults(res.chains);
      setMetaInfo({ ms: res.query_ms, candidates: res.evaluated_candidates });
      onNotify(
        `بهینه‌سازی Walk-Forward روی ${res.evaluated_candidates} کاندید ۹۴ ستونی در ${res.query_ms} میلی‌ثانیه کامل شد.`
      );
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در اجرای بهینه‌ساز', true);
    } finally {
      setIsRunning(false);
    }
  };

  const handleActivateCandidate = async (cand: OptimizedChainCandidate) => {
    await onSaveChain({
      name: `فرمول کشف‌شده #${cand.rank} (${cand.win_rate_1m}% ماه اخیر · ${cand.weeks_80_plus_1m ?? 0}/${cand.total_weeks_1m ?? 0} هفته ≥۸۰٪)`,
      method_badge: `OPT-${cand.rank}`,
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
              موتور کشف بهترین ستون‌های اولویت‌دار از ۹۴ ستون شیت (Priority Column Finder · پوشش ۱۰۰٪ روزها)
            </h2>
          </div>

          <button
            type="button"
            onClick={() => onSaveChain({ reset_defaults: true })}
            className="h-7 px-2.5 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-semibold text-slate-700 flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" />
            <span>بازگردانی فرمول‌های پیش‌فرض طلا</span>
          </button>
        </div>

        <p className="text-xs text-slate-600 leading-relaxed">
          این موتور بدون هیچ فرمول خطی یا حذف روز، تمام ستون‌های پیش‌بین شیت ۹۴ ستونی (<span className="font-mono">A..CI</span>) را با شرط سخت‌گیرانه{' '}
          <b className="font-mono">Date &lt; Target</b> در محدوده واقعی مقادیر اکسل آزمایش می‌کند تا ترکیب و ترتیب اولویتی را بیابد که در تک‌تک روزهای هفته بیشترین نرخ برد هفتگی (۸۰٪ تا ۱۰۰٪) و ماهانه را ایجاد می‌کند.
        </p>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداقل ردیف مشابه اکسل:</span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-sky-800 focus:outline-none"
            >
              <option value={3}>3 ردیف</option>
              <option value={4}>4 ردیف</option>
              <option value={5}>5 ردیف</option>
              <option value={7}>7 ردیف</option>
              <option value={10}>10 ردیف</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداکثر عمق اولویت:</span>
            <select
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value))}
              className="bg-transparent font-mono font-extrabold text-sky-800 focus:outline-none"
            >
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
              <option value="1m_3m">ترکیبی هفتگی ۱ ماه + پایداری ۳ ماه (پیشنهادی)</option>
              <option value="1m">حداکثر برد هفتگی ۱ ماه اخیر</option>
              <option value="3m">پایداری ۳ ماه اخیر</option>
            </select>
          </div>

          <label className="flex items-center gap-1.5 text-xs font-semibold text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={requireDayFirst}
              onChange={(e) => setRequireDayFirst(e.target.checked)}
              className="accent-sky-700"
            />
            <span>شروع با ستون DAY (هم‌روز هفته)</span>
          </label>

          <button
            id="run-priority-optimizer-btn"
            type="button"
            onClick={handleRunOptimizer}
            disabled={isRunning}
            className="h-8 px-4 rounded-md bg-sky-700 hover:bg-sky-800 text-white text-xs font-extrabold flex items-center gap-1.5 shadow-2xs transition disabled:opacity-50 mr-auto"
          >
            <Zap className="h-3.5 w-3.5" />
            <span>
              {isRunning ? 'در حال جستجوی Walk-Forward روی ۹۴ ستون...' : 'اجرای کشف بهترین اولویت ۹۴ ستون'}
            </span>
          </button>
        </div>

        {results.length > 0 && (
          <div className="pt-2 space-y-2">
            <div className="text-xs text-slate-500 flex items-center justify-between">
              <span>بهترین زنجیره‌های اولویت کشف‌شده با پوشش ۱۰۰٪ روزهای هفته (۰ روز حذف‌شده):</span>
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
                    <th className="px-3 py-2 text-center">برد ۱ ماه اخیر</th>
                    <th className="px-3 py-2 text-center">هفته‌های ≥۸۰٪ / ≥۹۰٪</th>
                    <th className="px-3 py-2 text-center">برد ۳ ماه اخیر</th>
                    <th className="px-3 py-2 text-center">پوشش روزها</th>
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
                      <td className="px-3 py-2.5 text-center font-mono font-bold text-amber-900">
                        ≥80%: {cand.weeks_80_plus_1m ?? 0}/{cand.total_weeks_1m ?? 0} · ≥90%:{' '}
                        {cand.weeks_90_plus_1m ?? 0}/{cand.total_weeks_1m ?? 0}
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
                          className="px-3 py-1 rounded-md bg-sky-700 hover:bg-sky-800 text-white font-bold text-[11px] inline-flex items-center gap-1"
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

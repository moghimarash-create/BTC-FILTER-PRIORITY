import React, { useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Check,
  Plus,
  RotateCcw,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react';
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
    min_samples?: number;
    steps?: ChainStep[];
    reset_defaults?: boolean;
  }) => Promise<void>;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const PriorityOptimizerTab: React.FC<Props> = ({
  profileId,
  allColumns,
  activeChain,
  onSaveChain,
  onNotify,
}) => {
  const [minSamples, setMinSamples] = useState<number>(activeChain?.min_samples ?? 5);
  const [maxSteps, setMaxSteps] = useState<number>(6);
  const [requireDayFirst, setRequireDayFirst] = useState<boolean>(false);
  const [targetWindow, setTargetWindow] = useState<string>('1m_3m');
  const [isRunning, setIsRunning] = useState<boolean>(false);
  const [results, setResults] = useState<OptimizedChainCandidate[]>([]);
  const [metaMs, setMetaMs] = useState<number | null>(null);

  const [newColKey, setNewColKey] = useState<string>('');
  const [newColTol, setNewColTol] = useState<string>('0');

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
      setMetaMs(res.query_ms);
      onNotify(`بهینه‌سازی Walk-Forward روی ۹۴ ستون در ${res.query_ms} میلی‌ثانیه انجام شد.`);
    } catch (err: unknown) {
      onNotify(err instanceof Error ? err.message : 'خطا در اجرای بهینه‌ساز', true);
    } finally {
      setIsRunning(false);
    }
  };

  const handleActivateCandidate = async (cand: OptimizedChainCandidate) => {
    await onSaveChain({
      name: `زنجیره بهینه #${cand.rank} (${cand.win_rate_1m}% یک‌ماهه)`,
      method_badge: `OPT-${cand.rank}`,
      min_samples: minSamples,
      steps: cand.steps,
    });
    onNotify('زنجیره بهینه انتخاب‌شده به عنوان زنجیره اصلی اجرای خودکار و جدول هفتگی فعال شد.');
  };

  const currentSteps = activeChain?.steps || [];

  const handleMoveStep = async (idx: number, dir: -1 | 1) => {
    if (!activeChain) return;
    const target = idx + dir;
    if (target < 0 || target >= currentSteps.length) return;
    const next = [...currentSteps];
    const [item] = next.splice(idx, 1);
    next.splice(target, 0, item);
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleRemoveStep = async (idx: number) => {
    if (!activeChain) return;
    const next = currentSteps.filter((_, i) => i !== idx);
    await onSaveChain({ chain_id: activeChain.id, steps: next });
  };

  const handleAddCustomStep = async () => {
    if (!activeChain || !newColKey) return;
    const colMeta = allColumns.find((c) => c.col_key === newColKey);
    const tol = Number(newColTol) || 0;
    const next: ChainStep[] = [
      ...currentSteps,
      {
        col_key: newColKey,
        mode: colMeta?.has_numeric ? 'range' : 'exact',
        tolerance: colMeta?.has_numeric ? tol : 0,
        enabled: true,
      },
    ];
    await onSaveChain({ chain_id: activeChain.id, steps: next });
    setNewColKey('');
    setNewColTol('0');
  };

  const predictiveCols = allColumns.filter((c) => c.kind !== 'blank' && !c.is_outcome);

  return (
    <div className="flex flex-col gap-4 mt-1">
      {/* 1. Automatic Walk-Forward Priority Optimizer Card */}
      <div className="p-4 bg-white border border-[#E2E8F0] rounded-lg shadow-sm space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-blue-600" />
            <h2 className="text-sm font-bold text-slate-800">
              یافتن بهترین ستون‌ها و اولویت باریک‌شونده (تست Walk-Forward روزبه‌روز روی ۹۴ ستون · بدون حذف روز)
            </h2>
          </div>

          <button
            type="button"
            onClick={() => onSaveChain({ reset_defaults: true })}
            className="h-7 px-2.5 rounded border border-slate-300 bg-white hover:bg-slate-50 text-xs text-slate-600 flex items-center gap-1"
          >
            <RotateCcw className="h-3 w-3" />
            <span>بازنشانی زنجیره‌های پیش‌فرض</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3 pt-1">
          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداقل نمونه همسایه:</span>
            <select
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value))}
              className="bg-transparent font-bold text-blue-700 ltr-num focus:outline-none"
            >
              <option value={3}>3 ردیف</option>
              <option value={5}>5 ردیف</option>
              <option value={7}>7 ردیف</option>
              <option value={10}>10 ردیف</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">حداکثر مراحل زنجیره:</span>
            <select
              value={maxSteps}
              onChange={(e) => setMaxSteps(Number(e.target.value))}
              className="bg-transparent font-bold text-blue-700 ltr-num focus:outline-none"
            >
              <option value={4}>4 مرحله</option>
              <option value={5}>5 مرحله</option>
              <option value={6}>6 مرحله</option>
              <option value={7}>7 مرحله</option>
            </select>
          </div>

          <div className="flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-md px-2.5 h-8 text-xs">
            <span className="text-slate-600">هدف بهینه‌سازی:</span>
            <select
              value={targetWindow}
              onChange={(e) => setTargetWindow(e.target.value)}
              className="bg-transparent font-semibold text-slate-800 focus:outline-none"
            >
              <option value="1m_3m">ترکیبی ۱ ماه و ۳ ماه اخیر (ضد بیش‌برازش)</option>
              <option value="1m">حداکثر دقت ۱ ماه اخیر</option>
              <option value="3m">پایداری ۳ ماه اخیر</option>
            </select>
          </div>

          <label className="flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={requireDayFirst}
              onChange={(e) => setRequireDayFirst(e.target.checked)}
              className="accent-blue-600"
            />
            <span>شروع اجباری با ستون DAY (هم‌روز هفته)</span>
          </label>

          <button
            id="run-priority-optimizer-btn"
            type="button"
            onClick={handleRunOptimizer}
            disabled={isRunning}
            className="h-8 px-4 rounded-md bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1.5 shadow-sm transition disabled:opacity-50 mr-auto"
          >
            <Zap className="h-3.5 w-3.5" />
            <span>
              {isRunning ? 'در حال جستجوی Walk-Forward...' : 'اجرای بهینه‌ساز اولویت ۹۴ ستون'}
            </span>
          </button>
        </div>

        {/* Discovered Priority Chains Table */}
        {results.length > 0 && (
          <div className="pt-2 space-y-2">
            <div className="text-xs text-slate-500 flex items-center justify-between">
              <span>بهترین زنجیره‌های اولویت کشف‌شده با پوشش ۱۰۰٪ روزهای هفته:</span>
              {metaMs !== null && (
                <span className="ltr-num text-emerald-700 font-semibold">{metaMs} ms</span>
              )}
            </div>
            <div className="rounded-lg border border-slate-200 overflow-x-auto">
              <table className="w-full text-xs text-right" dir="rtl">
                <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-semibold">
                  <tr>
                    <th className="px-3 py-2 w-12">#</th>
                    <th className="px-3 py-2">زنجیره اولویت ستون‌ها و دامنه عددی در اکسل</th>
                    <th className="px-3 py-2 text-center">دقت ۱ ماه اخیر</th>
                    <th className="px-3 py-2 text-center">دقت ۳ ماه اخیر</th>
                    <th className="px-3 py-2 text-center">پوشش روزها</th>
                    <th className="px-3 py-2 text-center">عملیات</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {results.map((cand) => (
                    <tr key={cand.rank} className="hover:bg-slate-50">
                      <td className="px-3 py-2.5 ltr-num font-bold text-slate-500">{cand.rank}</td>
                      <td className="px-3 py-2.5 ltr-num text-[11px] font-semibold text-slate-800">
                        {cand.chain_title}
                      </td>
                      <td className="px-3 py-2.5 text-center ltr-num font-extrabold text-emerald-700">
                        {cand.win_rate_1m}% ({cand.wins_1m}/{cand.days_1m})
                      </td>
                      <td className="px-3 py-2.5 text-center ltr-num font-bold text-blue-700">
                        {cand.win_rate_3m}% ({cand.wins_3m}/{cand.days_3m})
                      </td>
                      <td className="px-3 py-2.5 text-center ltr-num text-slate-600 font-semibold">
                        100%
                      </td>
                      <td className="px-3 py-2.5 text-center">
                        <button
                          type="button"
                          onClick={() => handleActivateCandidate(cand)}
                          className="px-3 py-1 rounded bg-blue-600 hover:bg-blue-700 text-white font-semibold text-[11px] inline-flex items-center gap-1"
                        >
                          <Check className="h-3 w-3" />
                          <span>فعال‌سازی زنجیره</span>
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>

      {/* 2. Manual Priority Chain Editor */}
      {activeChain && (
        <div className="p-4 bg-white border border-[#E2E8F0] rounded-lg shadow-sm space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-xs font-bold text-slate-700">
              ویرایش دستی ترتیب اولویت زنجیره فعال: <span className="text-blue-700">{activeChain.name}</span>
            </h3>
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={newColKey}
                onChange={(e) => setNewColKey(e.target.value)}
                className="h-7 rounded border border-slate-300 bg-white px-2 text-xs text-slate-700 max-w-xs"
              >
                <option value="">+ انتخاب ستون برای افزودن به اولویت...</option>
                {predictiveCols.map((c) => (
                  <option key={c.col_key} value={c.col_key}>
                    {c.excel_letter}:{c.name} ({c.persian_label})
                  </option>
                ))}
              </select>
              <input
                type="number"
                step="any"
                min={0}
                value={newColTol}
                onChange={(e) => setNewColTol(e.target.value)}
                placeholder="± دامنه"
                className="h-7 w-20 rounded border border-slate-300 bg-white px-2 text-xs ltr-num"
                title="دامنه عددی اطراف مقدار روز هدف (۰ برای تطابق دقیق)"
              />
              <button
                type="button"
                disabled={!newColKey}
                onClick={handleAddCustomStep}
                className="h-7 px-2.5 rounded bg-slate-800 hover:bg-slate-900 text-white text-xs font-semibold flex items-center gap-1 disabled:opacity-40"
              >
                <Plus className="h-3.5 w-3.5" />
                <span>افزودن مرحله</span>
              </button>
            </div>
          </div>

          <div className="rounded border border-slate-200 overflow-hidden">
            <table className="w-full text-xs text-right" dir="rtl">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-500">
                <tr>
                  <th className="px-3 py-2 w-16">اولویت</th>
                  <th className="px-3 py-2">ستون</th>
                  <th className="px-3 py-2">نوع تطبیق در اکسل</th>
                  <th className="px-3 py-2 text-center w-36">جابه‌جایی / حذف</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {currentSteps.map((st, idx) => (
                  <tr key={`${st.col_key}-${idx}`} className="hover:bg-slate-50">
                    <td className="px-3 py-2 ltr-num font-bold text-blue-700">#{idx + 1}</td>
                    <td className="px-3 py-2 ltr-num font-semibold text-slate-800">{st.col_key}</td>
                    <td className="px-3 py-2 ltr-num text-slate-600">
                      {st.tolerance > 0
                        ? `بازه عددی اطراف روز هدف (±${st.tolerance})`
                        : 'تطبیق دقیق با مقدار روز هدف'}
                    </td>
                    <td className="px-3 py-2 text-center">
                      <div className="flex items-center justify-center gap-1">
                        <button
                          type="button"
                          disabled={idx === 0}
                          onClick={() => handleMoveStep(idx, -1)}
                          className="p-1 rounded hover:bg-slate-200 text-slate-600 disabled:opacity-30"
                        >
                          <ArrowUp className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          disabled={idx === currentSteps.length - 1}
                          onClick={() => handleMoveStep(idx, 1)}
                          className="p-1 rounded hover:bg-slate-200 text-slate-600 disabled:opacity-30"
                        >
                          <ArrowDown className="h-3.5 w-3.5" />
                        </button>
                        <button
                          type="button"
                          onClick={() => handleRemoveStep(idx)}
                          className="p-1 rounded hover:bg-red-50 text-slate-400 hover:text-red-600"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

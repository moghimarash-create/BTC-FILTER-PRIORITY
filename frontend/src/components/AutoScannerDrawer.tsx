import React, { useState } from 'react';
import {
  BookmarkPlus,
  ChevronDown,
  ChevronUp,
  Play,
  Sparkles,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import { FilterStep, ScannerRule } from '../types';

interface Props {
  profileId: string;
  targetDate: string;
  walkForward: boolean;
  dailyOnly: boolean;
  onApplyRuleToWorkbench: (filters: FilterStep[]) => void;
  onQuickSaveRule: (rule: ScannerRule) => void;
  onNotify: (msg: string, isError?: boolean) => void;
}

export const AutoScannerDrawer: React.FC<Props> = ({
  profileId,
  targetDate,
  walkForward,
  dailyOnly,
  onApplyRuleToWorkbench,
  onQuickSaveRule,
  onNotify,
}) => {
  const [isOpen, setIsOpen] = useState(true);
  const [minWinRate, setMinWinRate] = useState<number>(80);
  const [minSamples, setMinSamples] = useState<number>(15);
  const [maxComboSize, setMaxComboSize] = useState<number>(3);
  const [directionFilter, setDirectionFilter] = useState<string>('ALL');
  const [isScanning, setIsScanning] = useState(false);
  const [rules, setRules] = useState<ScannerRule[]>([]);
  const [scanMeta, setScanMeta] = useState<{
    query_ms: number;
    total_matching_rules: number;
    scanned_date: string;
  } | null>(null);

  const handleRunScan = async () => {
    if (!targetDate) return;
    setIsScanning(true);
    try {
      const res = await api.scanRules({
        profile_id: profileId,
        target_date: targetDate,
        min_win_rate: minWinRate,
        min_samples: minSamples,
        max_combo_size: maxComboSize,
        walk_forward: walkForward,
        daily_only: dailyOnly,
        direction_filter: directionFilter,
        limit: 60,
      });
      setRules(res.rules);
      setScanMeta({
        query_ms: res.query_ms,
        total_matching_rules: res.total_matching_rules,
        scanned_date: res.target_date,
      });
      setIsOpen(true);
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : 'خطا در اجرای اسکنر';
      onNotify(msg, true);
    } finally {
      setIsScanning(false);
    }
  };

  return (
    <section
      id="auto-rule-scanner-drawer"
      className="bg-obsidian-900 border border-slate-800/90 rounded-2xl overflow-hidden shadow-md"
    >
      <div className="px-4 py-3 bg-obsidian-850 flex flex-wrap items-center justify-between gap-2">
        <button
          type="button"
          onClick={() => setIsOpen((v) => !v)}
          className="flex items-center gap-2 text-right"
        >
          <Sparkles className="w-4 h-4 text-amber-400" />
          <h2 className="text-sm sm:text-base font-extrabold text-slate-100">
            کشوی کشف خودکار قوانین بالای ۸۰٪ روز هدف (Auto-Rule Scanner · DuckDB)
          </h2>
          <span className="px-2 py-0.5 rounded-md bg-amber-500/15 border border-amber-500/30 text-amber-300 text-[11px] font-bold ltr-code">
            Target: {targetDate || '—'}
          </span>
          {isOpen ? (
            <ChevronUp className="w-4 h-4 text-slate-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-slate-400" />
          )}
        </button>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1 bg-obsidian-950 border border-slate-800 rounded-xl px-2.5 py-1 text-xs">
            <span className="text-slate-400">حداقل برد %:</span>
            <input
              type="number"
              min={55}
              max={100}
              step={1}
              value={minWinRate}
              onChange={(e) => setMinWinRate(Number(e.target.value) || 80)}
              className="w-12 bg-transparent font-bold text-amber-300 ltr-code text-center focus:outline-none"
            />
          </div>

          <div className="flex items-center gap-1 bg-obsidian-950 border border-slate-800 rounded-xl px-2.5 py-1 text-xs">
            <span className="text-slate-400">حداقل نمونه N:</span>
            <input
              type="number"
              min={5}
              max={300}
              step={1}
              value={minSamples}
              onChange={(e) => setMinSamples(Number(e.target.value) || 15)}
              className="w-12 bg-transparent font-bold text-sky-300 ltr-code text-center focus:outline-none"
            />
          </div>

          <select
            value={maxComboSize}
            onChange={(e) => setMaxComboSize(Number(e.target.value))}
            className="bg-obsidian-950 border border-slate-800 rounded-xl px-2.5 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none"
          >
            <option value={2}>ترکیب‌های ۲ ستونی</option>
            <option value={3}>ترکیب‌های ۲ و ۳ ستونی</option>
          </select>

          <select
            value={directionFilter}
            onChange={(e) => setDirectionFilter(e.target.value)}
            className="bg-obsidian-950 border border-slate-800 rounded-xl px-2.5 py-1.5 text-xs font-semibold text-slate-200 focus:outline-none"
          >
            <option value="ALL">همه جهت‌ها (UP + DOWN)</option>
            <option value="UP">فقط صعودی (UP)</option>
            <option value="DOWN">فقط نزولی (DOWN)</option>
          </select>

          <button
            id="run-scanner-btn"
            type="button"
            onClick={handleRunScan}
            disabled={isScanning || !targetDate}
            className="px-3.5 py-1.5 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-extrabold text-xs flex items-center gap-1.5 transition shadow-sm disabled:opacity-50"
          >
            <Zap className="w-3.5 h-3.5" />
            <span>{isScanning ? 'در حال اسکن...' : '🔍 اسکن قوانین روز هدف'}</span>
          </button>
        </div>
      </div>

      {isOpen && (
        <div className="p-4 space-y-3 border-t border-slate-800/80">
          {!scanMeta ? (
            <div className="text-xs text-slate-400 bg-obsidian-950/70 border border-slate-800/80 rounded-xl p-4 flex flex-wrap items-center justify-between gap-2">
              <span>
                با کلیک روی <strong>«🔍 اسکن قوانین روز هدف»</strong>، موتور DuckDB تمام ترکیب‌های ۲ و ۳ ستونی منطبق با مقادیر واقعی روز هدف ({targetDate}) را در کل تاریخچه دیتابیس بررسی می‌کند.
              </span>
              <span className="text-amber-300/90 font-semibold">
                {walkForward ? 'حالت Walk-Forward فعال است (< Target Date)' : 'اسکن روی کل تاریخچه تسویه‌شده'}
              </span>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
                <span>
                  نتیجه اسکن برای تاریخ <strong className="text-amber-300 ltr-code">{scanMeta.scanned_date}</strong>:{' '}
                  <strong>{scanMeta.total_matching_rules.toLocaleString()}</strong> قانون بالای {minWinRate}% یافت شد (نمایش {rules.length} قانون برتر).
                </span>
                <span className="text-slate-400 ltr-code">
                  زمان محاسبه DuckDB: <strong className="text-emerald-400">{scanMeta.query_ms} ms</strong>
                </span>
              </div>

              {rules.length === 0 ? (
                <div className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-xl p-4">
                  هیچ ترکیب ۲ یا ۳ ستونی با حداقل نرخ برد {minWinRate}% و حداقل نمونه {minSamples} برای این روز یافت نشد. می‌توانید حداقل نمونه یا درصد برد را کمی کاهش دهید.
                </div>
              ) : (
                <div className="overflow-x-auto border border-slate-800 rounded-xl">
                  <table className="w-full text-xs text-right">
                    <thead className="bg-obsidian-950 text-slate-300 border-b border-slate-800">
                      <tr>
                        <th className="py-2.5 px-3">#</th>
                        <th className="py-2.5 px-3">ترکیب ویژگی‌های منطبق با روز هدف</th>
                        <th className="py-2.5 px-3 text-center">جهت غالب</th>
                        <th className="py-2.5 px-3 text-center">Win Rate %</th>
                        <th className="py-2.5 px-3 text-center">نمونه N (UP/DN)</th>
                        <th className="py-2.5 px-3 text-center">۳۶۵ روز</th>
                        <th className="py-2.5 px-3 text-center">۹۰ روز</th>
                        <th className="py-2.5 px-3 text-center">Avg Δ ($)</th>
                        <th className="py-2.5 px-3 text-center">PENDING آینده</th>
                        <th className="py-2.5 px-3 text-center">عملیات</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-800/80">
                      {rules.map((r) => {
                        const isUp = r.dominant_dir === 'UP';
                        return (
                          <tr key={r.rank} className="hover:bg-obsidian-850/70 transition">
                            <td className="py-2 px-3 font-bold text-slate-400 ltr-code">{r.rank}</td>
                            <td className="py-2 px-3">
                              <div className="flex flex-wrap items-center gap-1.5">
                                {r.filters.map((f) => (
                                  <span
                                    key={f.col_key}
                                    className="px-2 py-0.5 rounded-md bg-obsidian-950 border border-slate-700/90 text-slate-100 text-[11px] font-semibold ltr-code"
                                  >
                                    <span className="text-amber-400">{f.excel_letter}:</span>
                                    {f.name} = <span className="text-sky-300">{f.values[0]}</span>
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="py-2 px-3 text-center">
                              <span
                                className={`px-2 py-0.5 rounded font-extrabold ltr-code ${
                                  isUp
                                    ? 'bg-emerald-500/20 text-emerald-300'
                                    : 'bg-rose-500/20 text-rose-300'
                                }`}
                              >
                                {r.dominant_dir}
                              </span>
                            </td>
                            <td
                              className={`py-2 px-3 text-center font-extrabold text-sm ltr-code ${
                                isUp ? 'text-emerald-400' : 'text-rose-400'
                              }`}
                            >
                              {r.win_rate_pct.toFixed(2)}%
                            </td>
                            <td className="py-2 px-3 text-center ltr-code text-slate-200">
                              <strong>{r.settled_count}</strong>{' '}
                              <span className="text-slate-400 text-[11px]">
                                ({r.up_count}U/{r.down_count}D)
                              </span>
                            </td>
                            <td className="py-2 px-3 text-center ltr-code text-slate-300">
                              {r.win_rate_365d !== null ? `${r.win_rate_365d}% (${r.n_365d})` : '—'}
                            </td>
                            <td className="py-2 px-3 text-center ltr-code text-slate-300">
                              {r.win_rate_90d !== null ? `${r.win_rate_90d}% (${r.n_90d})` : '—'}
                            </td>
                            <td
                              className={`py-2 px-3 text-center font-bold ltr-code ${
                                r.avg_price_change >= 0 ? 'text-emerald-300' : 'text-rose-300'
                              }`}
                            >
                              {r.avg_price_change >= 0 ? '+' : ''}${r.avg_price_change.toFixed(2)}
                            </td>
                            <td className="py-2 px-3 text-center ltr-code">
                              {r.pending_hits > 0 ? (
                                <span className="px-2 py-0.5 rounded-full bg-sky-500/20 text-sky-300 font-bold">
                                  {r.pending_hits} روز
                                </span>
                              ) : (
                                <span className="text-slate-500">0</span>
                              )}
                            </td>
                            <td className="py-2 px-3 text-center">
                              <div className="flex items-center justify-center gap-1.5">
                                <button
                                  type="button"
                                  onClick={() =>
                                    onApplyRuleToWorkbench(
                                      r.filters.map((f, idx) => ({
                                        id: `scan-${r.rank}-${idx}`,
                                        col_key: f.col_key,
                                        mode: 'categorical',
                                        values: f.values,
                                        negate: false,
                                        enabled: true,
                                      }))
                                    )
                                  }
                                  className="px-2.5 py-1 rounded-lg bg-amber-500/20 hover:bg-amber-500 text-amber-300 hover:text-slate-950 font-bold text-[11px] flex items-center gap-1 transition"
                                >
                                  <Play className="w-3 h-3" />
                                  <span>اعمال در میز کار</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => onQuickSaveRule(r)}
                                  title="ذخیره مستقیم در بانک اولویت فرمول‌ها"
                                  className="p-1.5 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-amber-300"
                                >
                                  <BookmarkPlus className="w-3.5 h-3.5" />
                                </button>
                              </div>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </div>
      )}
    </section>
  );
};

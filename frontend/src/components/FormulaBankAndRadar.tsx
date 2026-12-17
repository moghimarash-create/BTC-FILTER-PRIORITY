import React, { useState } from 'react';
import {
  ArrowDown,
  ArrowUp,
  Award,
  CalendarClock,
  ChevronDown,
  ChevronUp,
  Play,
  Power,
  Radar,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { FilterStep, FormulasAndRadarResponse, RadarDay, SavedFormula } from '../types';

interface Props {
  data: FormulasAndRadarResponse | null;
  onLoadFormulaToWorkbench: (formula: SavedFormula, optionalTargetDate?: string) => void;
  onToggleFormula: (formula: SavedFormula) => void;
  onMoveFormulaPriority: (index: number, dir: -1 | 1) => void;
  onDeleteFormula: (id: string) => void;
  onResetDefaults: () => void;
  onInspectRadarDate: (day: RadarDay) => void;
}

export const FormulaBankAndRadar: React.FC<Props> = ({
  data,
  onLoadFormulaToWorkbench,
  onToggleFormula,
  onMoveFormulaPriority,
  onDeleteFormula,
  onResetDefaults,
  onInspectRadarDate,
}) => {
  const [isOpen, setIsOpen] = useState(true);
  const [activeTab, setActiveTab] = useState<'radar' | 'bank'>('radar');
  const [onlySignaledDays, setOnlySignaledDays] = useState(false);

  const formulas = data?.formulas || [];
  const radarDays = data?.radar_days || [];
  const summary = data?.radar_summary;

  const displayedRadarDays = onlySignaledDays
    ? radarDays.filter((d) => d.triggered_formulas.length > 0)
    : radarDays;

  return (
    <section
      id="formula-bank-and-52day-radar"
      className="bg-obsidian-900 border border-slate-800/90 rounded-2xl overflow-hidden shadow-md"
    >
      {/* Header Bar */}
      <div className="px-4 py-3 bg-obsidian-850 flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={() => setIsOpen((v) => !v)}
          className="flex items-center gap-2 text-right"
        >
          <Radar className="w-4 h-4 text-sky-400" />
          <h2 className="text-sm sm:text-base font-extrabold text-slate-100">
            بانک اولویت فرمول‌ها و رادار ۵۲ روز پیش‌رو (2026-12-17 تا 2027-02-26)
          </h2>
          {summary && (
            <span className="px-2 py-0.5 rounded-full bg-sky-500/20 border border-sky-500/40 text-sky-300 text-[11px] font-bold">
              {summary.active_signal_days} روز دارای سیگنال از {summary.total_pending_days} روز PENDING
            </span>
          )}
          {isOpen ? (
            <ChevronUp className="w-4 h-4 text-slate-400" />
          ) : (
            <ChevronDown className="w-4 h-4 text-slate-400" />
          )}
        </button>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-xl bg-obsidian-950 border border-slate-800 p-1 text-xs">
            <button
              id="tab-52day-radar-btn"
              type="button"
              onClick={() => {
                setActiveTab('radar');
                setIsOpen(true);
              }}
              className={`px-3 py-1 rounded-lg font-bold flex items-center gap-1.5 transition ${
                activeTab === 'radar'
                  ? 'bg-sky-500 text-slate-950'
                  : 'text-slate-300 hover:text-slate-100'
              }`}
            >
              <CalendarClock className="w-3.5 h-3.5" />
              <span>رادار ۵۲ روز پیش‌رو ({summary?.total_pending_days ?? 52})</span>
            </button>
            <button
              id="tab-formula-bank-btn"
              type="button"
              onClick={() => {
                setActiveTab('bank');
                setIsOpen(true);
              }}
              className={`px-3 py-1 rounded-lg font-bold flex items-center gap-1.5 transition ${
                activeTab === 'bank'
                  ? 'bg-amber-500 text-slate-950'
                  : 'text-slate-300 hover:text-slate-100'
              }`}
            >
              <Award className="w-3.5 h-3.5" />
              <span>بانک اولویت فرمول‌ها ({formulas.length})</span>
            </button>
          </div>
        </div>
      </div>

      {isOpen && (
        <div className="p-4 border-t border-slate-800/80 space-y-3">
          {activeTab === 'radar' ? (
            <>
              {/* Radar Summary Strip */}
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <span className="px-2.5 py-1 rounded-lg bg-obsidian-950 border border-slate-800 text-slate-300">
                    بازه پیش‌رو:{' '}
                    <strong className="text-sky-300 ltr-code">
                      {summary?.date_from || '2026-12-17'} → {summary?.date_to || '2027-02-26'}
                    </strong>
                  </span>
                  <span className="px-2.5 py-1 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300">
                    سیگنال صعودی (UP): <strong className="ltr-code">{summary?.up_signal_days ?? 0}</strong>
                  </span>
                  <span className="px-2.5 py-1 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300">
                    سیگنال نزولی (DOWN): <strong className="ltr-code">{summary?.down_signal_days ?? 0}</strong>
                  </span>
                </div>

                <button
                  type="button"
                  onClick={() => setOnlySignaledDays((v) => !v)}
                  className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition ${
                    onlySignaledDays
                      ? 'bg-sky-500/20 border-sky-400 text-sky-200'
                      : 'bg-obsidian-850 border-slate-700 text-slate-300 hover:text-slate-100'
                  }`}
                >
                  {onlySignaledDays
                    ? `نمایش فقط روزهای دارای سیگنال (${displayedRadarDays.length})`
                    : `فیلتر فقط روزهای دارای سیگنال (${summary?.active_signal_days ?? 0})`}
                </button>
              </div>

              <div className="max-h-[420px] overflow-auto border border-slate-800 rounded-xl">
                <table className="w-full text-xs text-right">
                  <thead className="bg-obsidian-950 text-slate-300 sticky top-0 z-10 border-b border-slate-800">
                    <tr>
                      <th className="py-2.5 px-3">تاریخ (Date)</th>
                      <th className="py-2.5 px-3">روز هفته</th>
                      <th className="py-2.5 px-3 text-center">GEO-FIG</th>
                      <th className="py-2.5 px-3 text-center">BCD_Phase</th>
                      <th className="py-2.5 px-3">Elem_Pair</th>
                      <th className="py-2.5 px-3">Polarity / Power</th>
                      <th className="py-2.5 px-3">بالاترین اولویت فعال‌شده</th>
                      <th className="py-2.5 px-3 text-center">جهت سیگنال</th>
                      <th className="py-2.5 px-3 text-center">آمار تاریخی فرمول</th>
                      <th className="py-2.5 px-3 text-center">بررسی در میز کار</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/70">
                    {displayedRadarDays.map((day) => {
                      const prim = day.primary_signal;
                      const isUp = prim?.predicted_dir === 'UP';
                      const isDown = prim?.predicted_dir === 'DOWN';
                      return (
                        <tr
                          key={`${day.date}-${day.row_order}`}
                          className={`transition ${
                            prim
                              ? isUp
                                ? 'bg-emerald-950/20 hover:bg-emerald-950/35'
                                : 'bg-rose-950/20 hover:bg-rose-950/35'
                              : 'hover:bg-obsidian-850/60'
                          }`}
                        >
                          <td className="py-2 px-3 whitespace-nowrap font-extrabold text-amber-300 ltr-code">
                            {day.date}
                          </td>
                          <td className="py-2 px-3 whitespace-nowrap ltr-code text-slate-300">{day.weekday}</td>
                          <td className="py-2 px-3 text-center">
                            <span className="px-2 py-0.5 rounded bg-obsidian-950 border border-slate-800 text-sky-300 font-bold ltr-code">
                              {day.geo_fig || '—'}
                            </span>
                          </td>
                          <td className="py-2 px-3 text-center">
                            <span className="px-2 py-0.5 rounded bg-obsidian-950 border border-slate-800 text-amber-200 font-bold ltr-code">
                              {day.bcd_phase || '—'}
                            </span>
                          </td>
                          <td className="py-2 px-3 ltr-code text-slate-200">{day.elem_pair}</td>
                          <td className="py-2 px-3 ltr-code text-[11px] text-slate-400">
                            {day.polarity_lock} · {day.astro_power_tier}
                          </td>
                          <td className="py-2 px-3">
                            {prim ? (
                              <div className="space-y-0.5">
                                <div className="font-bold text-slate-100">
                                  <span className="px-1.5 py-0.5 rounded bg-amber-500 text-slate-950 text-[10px] font-extrabold ltr-code ml-1.5">
                                    #{prim.priority}
                                  </span>
                                  {prim.name}
                                </div>
                                {day.triggered_formulas.length > 1 && (
                                  <div className="text-[10px] text-slate-400">
                                    + {day.triggered_formulas.length - 1} فرمول دیگر:{' '}
                                    {day.triggered_formulas
                                      .slice(1)
                                      .map((t) => `#${t.priority}(${t.predicted_dir})`)
                                      .join(' , ')}
                                  </div>
                                )}
                              </div>
                            ) : (
                              <span className="text-slate-500">— بدون تطابق در بانک فعلی</span>
                            )}
                          </td>
                          <td className="py-2 px-3 text-center">
                            {prim ? (
                              <span
                                className={`px-2.5 py-0.5 rounded-lg font-extrabold ltr-code ${
                                  isUp
                                    ? 'bg-emerald-500/25 text-emerald-300 border border-emerald-500/40'
                                    : isDown
                                    ? 'bg-rose-500/25 text-rose-300 border border-rose-500/40'
                                    : 'bg-slate-800 text-slate-300'
                                }`}
                              >
                                {prim.predicted_dir}
                              </span>
                            ) : (
                              <span className="text-slate-600 ltr-code">PENDING</span>
                            )}
                          </td>
                          <td className="py-2 px-3 text-center ltr-code">
                            {prim ? (
                              <span className="font-bold text-slate-100">
                                {prim.win_rate_pct}%{' '}
                                <span className="text-slate-400 font-normal">
                                  (N={prim.settled_count})
                                </span>
                              </span>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td className="py-2 px-3 text-center">
                            <button
                              type="button"
                              onClick={() => onInspectRadarDate(day)}
                              className="px-2.5 py-1 rounded-lg bg-obsidian-800 hover:bg-amber-500 text-slate-200 hover:text-slate-950 font-bold text-[11px] transition"
                            >
                              {prim ? 'اعمال فرمول + تاریخ' : 'انتخاب تاریخ'}
                            </button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          ) : (
            /* Tab 2: Priority Formula Bank Manager */
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-300">
                <span>
                  فرمول‌ها به ترتیب شماره اولویت (<strong>#1 بالاترین اولویت</strong>) در فایل پایدار{' '}
                  <code className="ltr-code text-amber-300">/app/data/saved_formulas.json</code> ذخیره و روی ۵۲ روز آینده ارزیابی می‌شوند.
                </span>
                <button
                  type="button"
                  onClick={onResetDefaults}
                  className="px-3 py-1.5 rounded-xl bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-slate-200 font-semibold flex items-center gap-1.5"
                >
                  <RotateCcw className="w-3.5 h-3.5 text-amber-400" />
                  <span>بازنشانی فرمول‌های پیش‌فرض بالای ۸۰٪ طلا</span>
                </button>
              </div>

              <div className="overflow-x-auto border border-slate-800 rounded-xl">
                <table className="w-full text-xs text-right">
                  <thead className="bg-obsidian-950 text-slate-300 border-b border-slate-800">
                    <tr>
                      <th className="py-2.5 px-3">اولویت</th>
                      <th className="py-2.5 px-3">نام فرمول و شرط‌های ستونی</th>
                      <th className="py-2.5 px-3 text-center">جهت</th>
                      <th className="py-2.5 px-3 text-center">Win Rate %</th>
                      <th className="py-2.5 px-3 text-center">N (UP/DN)</th>
                      <th className="py-2.5 px-3 text-center">Avg Δ ($)</th>
                      <th className="py-2.5 px-3 text-center">روزهای فعال در ۵۲ روز آینده</th>
                      <th className="py-2.5 px-3 text-center">مدیریت اولویت و اجرا</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-800/80">
                    {formulas.map((f, idx) => {
                      const st = f.stats;
                      const dom = st?.dominant_dir || f.expected_dir || 'NEUTRAL';
                      const isUp = dom === 'UP';
                      const isDown = dom === 'DOWN';
                      return (
                        <tr
                          key={f.id}
                          className={`hover:bg-obsidian-850/70 transition ${
                            !f.enabled ? 'opacity-55' : ''
                          }`}
                        >
                          <td className="py-2.5 px-3">
                            <span className="px-2 py-1 rounded-lg bg-amber-500/20 border border-amber-500/40 text-amber-300 font-extrabold ltr-code">
                              #{f.priority}
                            </span>
                          </td>
                          <td className="py-2.5 px-3 space-y-1">
                            <div className="font-bold text-slate-100">{f.name}</div>
                            <div className="flex flex-wrap gap-1">
                              {(f.filter_labels || []).map((lbl, i) => (
                                <span
                                  key={i}
                                  className="px-1.5 py-0.5 rounded bg-obsidian-950 border border-slate-800 text-[10px] text-sky-300 ltr-code"
                                >
                                  {lbl}
                                </span>
                              ))}
                            </div>
                          </td>
                          <td className="py-2.5 px-3 text-center">
                            <span
                              className={`px-2 py-0.5 rounded font-extrabold ltr-code ${
                                isUp
                                  ? 'bg-emerald-500/20 text-emerald-300'
                                  : isDown
                                  ? 'bg-rose-500/20 text-rose-300'
                                  : 'bg-slate-800 text-slate-400'
                              }`}
                            >
                              {dom}
                            </span>
                          </td>
                          <td
                            className={`py-2.5 px-3 text-center font-extrabold text-sm ltr-code ${
                              isUp ? 'text-emerald-400' : isDown ? 'text-rose-400' : 'text-slate-300'
                            }`}
                          >
                            {st ? `${st.win_rate_pct.toFixed(2)}%` : '—'}
                          </td>
                          <td className="py-2.5 px-3 text-center ltr-code text-slate-200">
                            {st ? (
                              <>
                                <strong>{st.settled_count}</strong>{' '}
                                <span className="text-slate-400 text-[11px]">
                                  ({st.up_count}U/{st.down_count}D)
                                </span>
                              </>
                            ) : (
                              '—'
                            )}
                          </td>
                          <td
                            className={`py-2.5 px-3 text-center font-bold ltr-code ${
                              (st?.avg_price_change || 0) >= 0 ? 'text-emerald-300' : 'text-rose-300'
                            }`}
                          >
                            {st
                              ? `${st.avg_price_change >= 0 ? '+' : ''}$${st.avg_price_change.toFixed(2)}`
                              : '—'}
                          </td>
                          <td className="py-2.5 px-3 text-center">
                            {f.pending_dates && f.pending_dates.length > 0 ? (
                              <div className="flex flex-wrap items-center justify-center gap-1">
                                {f.pending_dates.map((pd) => (
                                  <button
                                    key={pd}
                                    type="button"
                                    onClick={() => onLoadFormulaToWorkbench(f, pd)}
                                    className="px-1.5 py-0.5 rounded bg-sky-500/20 hover:bg-sky-400 text-sky-300 hover:text-slate-950 font-bold text-[10px] ltr-code transition"
                                    title="بارگذاری این فرمول و پرش به این تاریخ آینده"
                                  >
                                    {pd}
                                  </button>
                                ))}
                              </div>
                            ) : (
                              <span className="text-slate-500">0</span>
                            )}
                          </td>
                          <td className="py-2.5 px-3 text-center">
                            <div className="flex items-center justify-center gap-1">
                              <button
                                type="button"
                                onClick={() => onMoveFormulaPriority(idx, -1)}
                                disabled={idx === 0}
                                title="ارتقای اولویت"
                                className="p-1.5 rounded bg-obsidian-800 hover:bg-obsidian-700 text-slate-300 disabled:opacity-30"
                              >
                                <ArrowUp className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => onMoveFormulaPriority(idx, 1)}
                                disabled={idx === formulas.length - 1}
                                title="کاهش اولویت"
                                className="p-1.5 rounded bg-obsidian-800 hover:bg-obsidian-700 text-slate-300 disabled:opacity-30"
                              >
                                <ArrowDown className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => onToggleFormula(f)}
                                title={f.enabled ? 'غیرفعال کردن در رادار' : 'فعال کردن در رادار'}
                                className={`p-1.5 rounded ${
                                  f.enabled
                                    ? 'bg-emerald-500/20 text-emerald-300'
                                    : 'bg-slate-800 text-slate-400'
                                }`}
                              >
                                <Power className="w-3.5 h-3.5" />
                              </button>
                              <button
                                type="button"
                                onClick={() => onLoadFormulaToWorkbench(f)}
                                className="px-2.5 py-1 rounded-lg bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-[11px] flex items-center gap-1"
                              >
                                <Play className="w-3 h-3" />
                                <span>بارگذاری</span>
                              </button>
                              <button
                                type="button"
                                onClick={() => onDeleteFormula(f.id)}
                                title="حذف فرمول"
                                className="p-1.5 rounded hover:bg-rose-500/20 text-slate-400 hover:text-rose-300"
                              >
                                <Trash2 className="w-3.5 h-3.5" />
                              </button>
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
};

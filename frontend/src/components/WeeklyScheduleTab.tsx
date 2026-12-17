import React, { useState } from 'react';
import { CalendarDays, CheckCircle2, Clock, Eye, X, XCircle } from 'lucide-react';
import { api } from '../api';
import { AutoRunResponse, PriorityChain, WeeklyScheduleResponse } from '../types';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  profileId: string;
  windowRange: string;
  onChangeWindowRange: (w: string) => void;
  includePending52: boolean;
  onTogglePending52: () => void;
  minSamples: number;
  activeChain: PriorityChain | null;
  data: WeeklyScheduleResponse | null;
  onJumpToManualOrAuto: (date: string) => void;
}

export const WeeklyScheduleTab: React.FC<Props> = ({
  profileId,
  windowRange,
  onChangeWindowRange,
  includePending52,
  onTogglePending52,
  minSamples,
  activeChain,
  data,
  onJumpToManualOrAuto,
}) => {
  const [drilldown, setDrilldown] = useState<AutoRunResponse | null>(null);
  const [loadingDay, setLoadingDay] = useState<string | null>(null);

  const handleInspectDayRows = async (dateStr: string) => {
    setLoadingDay(dateStr);
    try {
      const res = await api.runAutoNarrowing({
        profile_id: profileId,
        target_date: dateStr,
        include_today: false,
        min_samples: minSamples,
        steps: activeChain?.steps,
        method_badge: activeChain?.method_badge,
      });
      setDrilldown(res);
    } finally {
      setLoadingDay(null);
    }
  };

  const summary = data?.summary;

  return (
    <div className="flex flex-col gap-4 mt-1">
      {/* Top Summary & Window Controls */}
      <div className="p-3.5 bg-white border border-[#E2E8F0] rounded-lg shadow-sm flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2.5 text-xs">
          <div className="flex items-center gap-1.5 font-bold text-slate-800">
            <CalendarDays className="h-4 w-4 text-blue-600" />
            <span>گزارش هفته‌به‌هفته Walk-Forward (Date &lt; Target)</span>
          </div>

          <span className="px-2 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 font-bold text-[11px]">
            پوشش روزها: ۱۰۰٪ (بدون حذف هیچ روزی)
          </span>

          {summary && (
            <>
              <span className="px-2.5 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-200 font-bold ltr-num">
                برد کل: {summary.settled_wins}/{summary.settled_days} ({summary.overall_win_rate_pct}%)
              </span>
              <span className="px-2.5 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200 font-semibold">
                هفته‌های بالای ۸۰٪:{' '}
                <strong className="ltr-num text-emerald-700">
                  {summary.weeks_80_plus} از {summary.settled_weeks_count}
                </strong>
              </span>
              <span
                className={`px-2.5 py-0.5 rounded font-bold ltr-num border ${
                  summary.total_pnl_usd >= 0
                    ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                    : 'bg-red-50 text-red-700 border-red-200'
                }`}
              >
                برآیند دلاری: {summary.total_pnl_usd >= 0 ? '+' : ''}${summary.total_pnl_usd.toFixed(1)}
              </span>
              {includePending52 && (
                <span className="px-2.5 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 font-semibold">
                  ۵۲ روز پیش‌رو:{' '}
                  <strong className="ltr-num">
                    {summary.pending_up} UP / {summary.pending_down} DOWN
                  </strong>
                </span>
              )}
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="flex rounded-md border border-slate-300 overflow-hidden text-xs">
            {[
              { id: '1m', label: '۱ ماه اخیر' },
              { id: '3m', label: '۳ ماه اخیر' },
              { id: '6m', label: '۶ ماه اخیر' },
              { id: '1y', label: '۱ سال اخیر' },
            ].map((w) => (
              <button
                key={w.id}
                type="button"
                onClick={() => onChangeWindowRange(w.id)}
                className={`px-2.5 py-1 font-medium transition ${
                  windowRange === w.id
                    ? 'bg-blue-600 text-white'
                    : 'bg-white text-slate-600 hover:bg-slate-50'
                }`}
              >
                {w.label}
              </button>
            ))}
          </div>

          <label className="flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer bg-slate-50 border border-slate-200 rounded-md px-2.5 py-1">
            <input
              type="checkbox"
              checked={includePending52}
              onChange={onTogglePending52}
              className="accent-blue-600"
            />
            <span>نمایش ۵۲ روز پیش‌رو (تا 2027-02-26)</span>
          </label>
        </div>
      </div>

      {/* Week-by-Week Cards */}
      <div className="space-y-3">
        {(data?.weeks || []).map((wk) => {
          const isPurePending = wk.settled_days === 0 && wk.pending_days > 0;
          const wr = wk.win_rate_pct;
          return (
            <div
              key={wk.week_monday}
              className="bg-white border border-[#E2E8F0] rounded-lg shadow-sm overflow-hidden"
            >
              {/* Week Header */}
              <div className="px-4 py-2.5 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex items-center gap-2.5">
                  <span className="px-2 py-0.5 rounded bg-blue-600 text-white font-bold text-[11px]">
                    هفته {wk.week_number}
                  </span>
                  <span className="ltr-num font-semibold text-slate-700">
                    {wk.week_monday} → {wk.week_friday}
                  </span>
                  <span className="text-slate-400 text-[11px]">
                    ({wk.total_days} روز معاملاتی کامل)
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {isPurePending ? (
                    <span className="px-2.5 py-0.5 rounded bg-amber-100 text-amber-800 font-bold text-[11px]">
                      هفته پیش‌رو ({wk.pending_days} روز PENDING)
                    </span>
                  ) : (
                    <>
                      <span
                        className={`px-2.5 py-0.5 rounded font-bold ltr-num ${
                          (wr || 0) >= 80
                            ? 'bg-emerald-100 text-emerald-800 ring-1 ring-emerald-300'
                            : (wr || 0) >= 60
                            ? 'bg-blue-50 text-blue-800 border border-blue-200'
                            : 'bg-amber-50 text-amber-800 border border-amber-200'
                        }`}
                      >
                        {wk.wins} از {wk.settled_days} برد ({wr}%)
                      </span>
                      <span
                        className={`ltr-num font-bold ${
                          wk.pnl_usd >= 0 ? 'text-emerald-700' : 'text-red-600'
                        }`}
                      >
                        {wk.pnl_usd >= 0 ? '+' : ''}${wk.pnl_usd.toFixed(1)}
                      </span>
                      {wk.pending_days > 0 && (
                        <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 text-[11px] font-semibold">
                          +{wk.pending_days} PENDING
                        </span>
                      )}
                    </>
                  )}
                </div>
              </div>

              {/* Daily Rows inside Week */}
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-right" dir="rtl">
                  <thead className="bg-slate-50/60 border-b border-slate-100 text-slate-500 text-[10px] font-semibold">
                    <tr>
                      <th className="px-3 py-2">تاریخ</th>
                      <th className="px-3 py-2">روز هفته</th>
                      <th className="px-3 py-2">قیمت</th>
                      <th className="px-3 py-2 text-center">سیگنال مدل</th>
                      <th className="px-3 py-2 text-center">تسویه واقعی</th>
                      <th className="px-3 py-2 text-center">نتیجه روز</th>
                      <th className="px-3 py-2 text-center">همسایه‌های اکسل (UP/DN)</th>
                      <th className="px-3 py-2">ستون‌های اعمال‌شده (Smart Narrowing)</th>
                      <th className="px-3 py-2 text-center">ردیف‌های اکسل</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {wk.days.map((d) => (
                      <tr key={d.date} className="hover:bg-slate-50/80">
                        <td className="px-3 py-2 ltr-num font-bold text-slate-800 whitespace-nowrap">
                          {d.date}
                        </td>
                        <td className="px-3 py-2 ltr-num text-[11px] text-slate-500 whitespace-nowrap">
                          {d.day}
                        </td>
                        <td className="px-3 py-2 ltr-num text-slate-700 whitespace-nowrap">
                          {formatPrice(d.price)}
                          {d.price_change !== null && (
                            <span
                              className={`text-[10px] ml-1.5 font-semibold ${
                                d.price_change >= 0 ? 'text-emerald-600' : 'text-red-600'
                              }`}
                            >
                              ({d.price_change >= 0 ? '+' : ''}
                              {d.price_change})
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-center">
                          <ResultBadge dir={d.predicted_dir} />
                        </td>
                        <td className="px-3 py-2 text-center">
                          <ResultBadge dir={d.actual_dir} />
                        </td>
                        <td className="px-3 py-2 text-center">
                          {d.outcome === 'WIN' && (
                            <span className="inline-flex items-center gap-1 text-emerald-700 font-bold text-[11px] ltr-num">
                              <CheckCircle2 className="h-3.5 w-3.5" /> WIN
                            </span>
                          )}
                          {d.outcome === 'LOSS' && (
                            <span className="inline-flex items-center gap-1 text-red-600 font-bold text-[11px] ltr-num">
                              <XCircle className="h-3.5 w-3.5" /> LOSS
                            </span>
                          )}
                          {d.outcome === 'PENDING' && (
                            <span className="inline-flex items-center gap-1 text-amber-700 font-semibold text-[11px] ltr-num">
                              <Clock className="h-3.5 w-3.5" /> PENDING
                            </span>
                          )}
                        </td>
                        <td className="px-3 py-2 text-center ltr-num whitespace-nowrap">
                          <strong className="text-slate-800">{d.final_count}</strong>{' '}
                          <span className="text-[11px] text-slate-500">
                            ({d.up_count}U / {d.down_count}D · {d.confidence_pct}%)
                          </span>
                        </td>
                        <td className="px-3 py-2 ltr-num text-[11px] text-slate-600 max-w-xs truncate">
                          {d.applied_preview || '—'}
                        </td>
                        <td className="px-3 py-2 text-center whitespace-nowrap">
                          <div className="flex items-center justify-center gap-1.5">
                            <button
                              type="button"
                              onClick={() => handleInspectDayRows(d.date)}
                              className="px-2 py-1 rounded border border-blue-200 bg-blue-50 hover:bg-blue-100 text-blue-700 text-[11px] font-semibold inline-flex items-center gap-1"
                            >
                              <Eye className="h-3 w-3" />
                              <span>{loadingDay === d.date ? '...' : `مشاهده (${d.final_count})`}</span>
                            </button>
                            <button
                              type="button"
                              onClick={() => onJumpToManualOrAuto(d.date)}
                              className="px-2 py-1 rounded border border-slate-200 bg-white hover:bg-slate-50 text-slate-600 text-[11px]"
                            >
                              اجرای خودکار
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
      </div>

      {/* Modal: Exact Filtered Excel Rows & Narrowing Steps for Inspected Day */}
      {drilldown && (
        <div
          dir="rtl"
          className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-center justify-center p-4"
        >
          <div className="w-full max-w-5xl bg-white border border-slate-200 rounded-xl shadow-2xl overflow-hidden max-h-[86vh] flex flex-col">
            <div className="px-5 py-3 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-bold text-slate-800">
                  جزئیات باریک‌سازی و ردیف‌های اکسل فیلترشده برای روز:
                </span>
                <span className="ltr-num font-extrabold text-blue-700">
                  {drilldown.target_date}
                </span>
                <ResultBadge dir={drilldown.predicted_dir} />
                <span className="ltr-num text-slate-600">
                  (UP {drilldown.up_count} / DOWN {drilldown.down_count} | {drilldown.final_count}{' '}
                  ردیف نهایی)
                </span>
              </div>
              <button
                type="button"
                onClick={() => setDrilldown(null)}
                className="p-1 rounded hover:bg-slate-200 text-slate-500"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-4 overflow-y-auto space-y-4">
              <div className="rounded border border-slate-200 overflow-hidden">
                <table className="w-full text-xs" dir="rtl">
                  <thead className="bg-slate-100 border-b border-slate-200 text-slate-500">
                    <tr>
                      <th className="px-2.5 py-1.5 text-right">مرحله</th>
                      <th className="px-2.5 py-1.5 text-right">ستون</th>
                      <th className="px-2.5 py-1.5 text-right">مقدار / بازه</th>
                      <th className="px-2.5 py-1.5 text-center">قبل</th>
                      <th className="px-2.5 py-1.5 text-center">بعد</th>
                      <th className="px-2.5 py-1.5 text-center">وضعیت</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {drilldown.steps.map((s) => (
                      <tr key={s.step}>
                        <td className="px-2.5 py-1.5 ltr-num">{s.step}</td>
                        <td className="px-2.5 py-1.5 ltr-num font-semibold">{s.name}</td>
                        <td className="px-2.5 py-1.5 ltr-num text-blue-700">{s.applied_value}</td>
                        <td className="px-2.5 py-1.5 text-center ltr-num">{s.before_count}</td>
                        <td className="px-2.5 py-1.5 text-center ltr-num font-bold">
                          {s.after_count}
                        </td>
                        <td className="px-2.5 py-1.5 text-center">
                          <span
                            className={
                              s.status === 'APPLIED' ? 'text-emerald-600 font-semibold' : 'text-amber-600'
                            }
                          >
                            {s.status_label}
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="rounded border border-slate-200 overflow-x-auto">
                <table className="w-full text-xs text-right" dir="rtl">
                  <thead className="bg-slate-100 border-b border-slate-200 text-slate-500 ltr-num text-[10px]">
                    <tr>
                      <th className="px-2 py-1.5 text-center">#</th>
                      <th className="px-2 py-1.5">DATE</th>
                      <th className="px-2 py-1.5">DAY</th>
                      <th className="px-2 py-1.5">PRICE</th>
                      <th className="px-2 py-1.5 text-center">RESULT</th>
                      <th className="px-2 py-1.5 text-center">PRIM-1..4</th>
                      <th className="px-2 py-1.5 text-center">FINAL-1..4</th>
                      <th className="px-2 py-1.5 text-center">GEO-FIG</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {drilldown.final_rows.map((r) => (
                      <tr key={r.row_order}>
                        <td className="px-2 py-1.5 text-center ltr-num text-slate-400">
                          {r.row_order}
                        </td>
                        <td className="px-2 py-1.5 ltr-num font-medium">{r.date}</td>
                        <td className="px-2 py-1.5 ltr-num text-slate-500">{r.day}</td>
                        <td className="px-2 py-1.5 ltr-num">{formatPrice(r.price)}</td>
                        <td className="px-2 py-1.5 text-center">
                          <ResultBadge dir={r.actual_dir} />
                        </td>
                        <td className="px-2 py-1.5 text-center space-x-2 space-x-reverse">
                          {r.prim.map((v, i) => (
                            <span key={i} className="inline-block mx-1">
                              <ElementCell value={v} />
                            </span>
                          ))}
                        </td>
                        <td className="px-2 py-1.5 text-center">
                          {r.final.map((v, i) => (
                            <span key={i} className="inline-block mx-1">
                              <ElementCell value={v} />
                            </span>
                          ))}
                        </td>
                        <td className="px-2 py-1.5 text-center ltr-num text-violet-700 font-semibold">
                          {r.geo_fig}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

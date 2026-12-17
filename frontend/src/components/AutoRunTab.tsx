import React from 'react';
import { ChevronLeft, ChevronRight, Zap } from 'lucide-react';
import { AutoRunResponse, DatasetAudit, PriorityChain } from '../types';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  audit: DatasetAudit | null;
  targetDate: string;
  onChangeTargetDate: (d: string) => void;
  chains: PriorityChain[];
  activeChainId: string;
  onSelectChain: (id: string) => void;
  minSamples: number;
  onChangeMinSamples: (n: number) => void;
  data: AutoRunResponse | null;
}

export const AutoRunTab: React.FC<Props> = ({
  audit,
  targetDate,
  onChangeTargetDate,
  chains,
  activeChainId,
  onSelectChain,
  minSamples,
  onChangeMinSamples,
  data,
}) => {
  const dates = audit?.dates || [];
  const currentIdx = dates.findIndex((d) => d.date === targetDate);

  return (
    <div className="flex flex-col gap-4 mt-1">
      {/* Summary & Chain Control Card (matching reference Tab 2 summary bar) */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3 bg-white border border-[#E2E8F0] rounded-lg shadow-sm text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <Zap className="h-4 w-4 text-blue-600 shrink-0" />
          <span className="text-slate-500">روش:</span>
          <span className="font-bold px-2 py-0.5 rounded text-[11px] bg-orange-100 text-orange-700 ltr-num">
            {data?.method_badge || 'SMART-GOLD'}
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-emerald-700 font-bold ltr-num">
            UP {data?.up_count ?? 0}
          </span>
          <span className="text-slate-400">/</span>
          <span className="text-red-600 font-bold ltr-num">
            DOWN {data?.down_count ?? 0}
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-700 font-semibold">
            <span className="ltr-num">{data?.final_count ?? 0}</span> ردیف نهایی
          </span>

          {data && (
            <>
              <span className="text-slate-300">|</span>
              <span className="text-slate-500">سیگنال روز:</span>
              <ResultBadge dir={data.predicted_dir} />
              <span className="text-slate-500 mr-1">نتیجه واقعی:</span>
              {data.outcome === 'WIN' && (
                <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 font-bold text-[11px] ltr-num">
                  ✓ WIN ({data.actual_dir})
                </span>
              )}
              {data.outcome === 'LOSS' && (
                <span className="px-2 py-0.5 rounded bg-red-100 text-red-700 font-bold text-[11px] ltr-num">
                  ✗ LOSS ({data.actual_dir})
                </span>
              )}
              {data.outcome === 'PENDING' && (
                <span className="px-2 py-0.5 rounded bg-amber-100 text-amber-800 font-bold text-[11px] ltr-num">
                  PENDING (پیش‌رو)
                </span>
              )}
            </>
          )}
        </div>

        {/* Right/End Controls: Target Date + Chain Preset + Min Samples */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex items-center gap-1">
            <button
              type="button"
              disabled={currentIdx <= 0}
              onClick={() => currentIdx > 0 && onChangeTargetDate(dates[currentIdx - 1].date)}
              className="h-7 w-7 rounded border border-slate-300 bg-white hover:bg-slate-50 flex items-center justify-center disabled:opacity-40"
            >
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
            <input
              type="date"
              min={audit?.min_date || '2012-01-09'}
              max={audit?.max_date || '2027-02-26'}
              value={targetDate}
              onChange={(e) => e.target.value && onChangeTargetDate(e.target.value)}
              className="h-7 rounded border border-slate-300 bg-white px-2 text-xs ltr-num font-semibold text-slate-800 focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            <button
              type="button"
              disabled={currentIdx === -1 || currentIdx >= dates.length - 1}
              onClick={() =>
                currentIdx >= 0 &&
                currentIdx < dates.length - 1 &&
                onChangeTargetDate(dates[currentIdx + 1].date)
              }
              className="h-7 w-7 rounded border border-slate-300 bg-white hover:bg-slate-50 flex items-center justify-center disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
            </button>
          </div>

          <select
            value={activeChainId}
            onChange={(e) => onSelectChain(e.target.value)}
            className="h-7 rounded border border-slate-300 bg-white px-2 text-xs text-slate-700 focus:outline-none focus:ring-1 focus:ring-blue-500 max-w-[260px]"
          >
            {chains.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </select>

          <div className="flex items-center gap-1 bg-slate-50 border border-slate-200 rounded px-2 h-7">
            <span className="text-[11px] text-slate-500">حداقل نمونه:</span>
            <select
              value={minSamples}
              onChange={(e) => onChangeMinSamples(Number(e.target.value))}
              className="bg-transparent text-xs font-bold text-blue-700 ltr-num focus:outline-none"
            >
              <option value={3}>3</option>
              <option value={5}>5</option>
              <option value={7}>7</option>
              <option value={10}>10</option>
            </select>
          </div>
        </div>
      </div>

      {/* Section 1: مراحل باریک‌سازی */}
      <div>
        <h3 className="text-xs font-bold text-slate-600 mb-2">
          مراحل باریک‌سازی (Smart Narrowing در محدوده دیتای اکسل بدون حذف روز)
        </h3>
        <div className="rounded-lg border border-[#E2E8F0] overflow-hidden bg-white shadow-sm">
          <table className="w-full text-xs" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-500 font-semibold">
              <tr>
                <th className="px-3 py-2 text-right w-16">مرحله</th>
                <th className="px-3 py-2 text-right">ستون</th>
                <th className="px-3 py-2 text-right">مقدار اعمال / بازه (مقید به اکسل)</th>
                <th className="px-3 py-2 text-center w-24">قبل</th>
                <th className="px-3 py-2 text-center w-24">بعد</th>
                <th className="px-3 py-2 text-center w-36">وضعیت</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.steps || []).map((st) => {
                const applied = st.status === 'APPLIED';
                return (
                  <tr
                    key={st.step}
                    className={applied ? 'bg-white hover:bg-slate-50' : 'bg-slate-50/60 text-slate-400'}
                  >
                    <td className="px-3 py-2 ltr-num text-slate-500 font-semibold">{st.step}</td>
                    <td className="px-3 py-2">
                      <span className="ltr-num font-bold text-slate-800">
                        <span className="text-blue-600 mr-1">{st.excel_letter}:</span>
                        {st.name}
                      </span>
                      <span className="text-[11px] text-slate-400 mr-2">({st.persian_label})</span>
                    </td>
                    <td className="px-3 py-2 ltr-num font-semibold text-blue-700">
                      {st.applied_value}
                    </td>
                    <td className="px-3 py-2 text-center ltr-num text-slate-600">
                      {st.before_count.toLocaleString()}
                    </td>
                    <td
                      className={`px-3 py-2 text-center ltr-num font-bold ${
                        applied ? 'text-emerald-700' : 'text-amber-600'
                      }`}
                    >
                      {applied
                        ? st.after_count.toLocaleString()
                        : `${st.after_count.toLocaleString()} (خام: ${st.raw_candidate_count})`}
                    </td>
                    <td className="px-3 py-2 text-center font-semibold">
                      {applied ? (
                        <span className="text-emerald-600">✓ اعمال شد</span>
                      ) : (
                        <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-700 border border-amber-200 text-[11px]">
                          {st.status_label}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Section 2: ردیف‌های نهایی (N) */}
      <div>
        <h3 className="text-xs font-bold text-slate-600 mb-2">
          ردیف‌های نهایی (<span className="ltr-num">{data?.final_count ?? 0}</span>) — همسایه‌های دقیق استخراج‌شده از دیتابیس اکسل
        </h3>
        <div className="rounded-lg border border-[#E2E8F0] overflow-x-auto bg-white shadow-sm">
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-500 ltr-num text-[10px] font-semibold uppercase">
              <tr>
                <th className="px-2.5 py-2 text-center w-12">#</th>
                <th className="px-2.5 py-2 text-right">DATE</th>
                <th className="px-2.5 py-2 text-right">DAY</th>
                <th className="px-2.5 py-2 text-right">PRICE</th>
                <th className="px-2.5 py-2 text-right">Δ USD</th>
                <th className="px-2.5 py-2 text-center">RESULT</th>
                <th className="px-2 py-2 text-center">PRIM-1</th>
                <th className="px-2 py-2 text-center">PRIM-2</th>
                <th className="px-2 py-2 text-center">PRIM-3</th>
                <th className="px-2 py-2 text-center">PRIM-4</th>
                <th className="px-2 py-2 text-center">FINAL-1</th>
                <th className="px-2 py-2 text-center">FINAL-2</th>
                <th className="px-2 py-2 text-center">FINAL-3</th>
                <th className="px-2 py-2 text-center">FINAL-4</th>
                <th className="px-2.5 py-2 text-center">GEO-FIG</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.final_rows || []).map((row) => (
                <tr key={row.row_order} className="hover:bg-slate-50">
                  <td className="px-2.5 py-2 text-center text-slate-400 ltr-num">{row.row_order}</td>
                  <td className="px-2.5 py-2 ltr-num font-medium text-slate-800 whitespace-nowrap">
                    <button
                      type="button"
                      onClick={() => onChangeTargetDate(row.date)}
                      className="hover:text-blue-600 hover:underline"
                    >
                      {row.date_raw || row.date}
                    </button>
                  </td>
                  <td className="px-2.5 py-2 ltr-num text-[11px] text-slate-500 whitespace-nowrap">
                    {row.day}
                  </td>
                  <td className="px-2.5 py-2 ltr-num text-slate-700 whitespace-nowrap">
                    {formatPrice(row.price)}
                  </td>
                  <td
                    className={`px-2.5 py-2 ltr-num font-semibold whitespace-nowrap ${
                      (row.price_change || 0) >= 0 ? 'text-emerald-700' : 'text-red-600'
                    }`}
                  >
                    {row.price_change !== null
                      ? `${row.price_change >= 0 ? '+' : ''}${row.price_change.toFixed(2)}`
                      : '—'}
                  </td>
                  <td className="px-2.5 py-2 text-center">
                    <ResultBadge dir={row.actual_dir} />
                  </td>
                  {row.prim.map((v, idx) => (
                    <td key={`ap-${idx}`} className="px-2 py-2 text-center">
                      <ElementCell value={v} />
                    </td>
                  ))}
                  {row.final.map((v, idx) => (
                    <td key={`af-${idx}`} className="px-2 py-2 text-center">
                      <ElementCell value={v} />
                    </td>
                  ))}
                  <td className="px-2.5 py-2 text-center ltr-num tracking-widest text-violet-700">
                    {row.geo_fig || '—'}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

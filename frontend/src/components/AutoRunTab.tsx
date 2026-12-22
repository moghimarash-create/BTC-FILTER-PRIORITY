import React, { useMemo } from 'react';
import { CopyCheck, Layers, ListFilter, Scale, ShieldCheck, Zap } from 'lucide-react';
import { AutoRunResponse, KalshiScalingMode, TimeframeMode } from '../types';
import { CollapsibleBox } from './CollapsibleBox';
import { KalshiTargetLadderPanel } from './KalshiTargetLadderPanel';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  timeframe?: TimeframeMode;
  onSwitchTimeframe?: (next: TimeframeMode, targetDate?: string) => void;
  activeChainId?: string;
  targetDate: string;
  onChangeTargetDate: (d: string) => void;
  data: AutoRunResponse | null;
  onCopyToManualFilters: () => void;
  customBasePrice?: number | null;
  onChangeCustomBasePrice?: (next: number | null) => void;
  scalingMode?: KalshiScalingMode;
  onChangeScalingMode?: (mode: KalshiScalingMode) => void;
  strikeStep?: number;
  onChangeStrikeStep?: (step: number) => void;
}

export const AutoRunTab: React.FC<Props> = ({
  timeframe = 'daily',
  onSwitchTimeframe,
  activeChainId,
  onChangeTargetDate,
  data,
  onCopyToManualFilters,
  customBasePrice = null,
  onChangeCustomBasePrice,
  scalingMode = 'pct',
  onChangeScalingMode,
  strikeStep,
  onChangeStrikeStep,
}) => {
  const isWeekly = timeframe === 'weekly';
  const resolvedStrikeStep = strikeStep ?? (isWeekly ? 500 : 250);
  const effectiveP0 = useMemo(() => {
    if (customBasePrice !== null && customBasePrice !== undefined && customBasePrice > 0) {
      return customBasePrice;
    }
    return data?.kalshi_targets?.base_price ?? 0;
  }, [customBasePrice, data?.kalshi_targets?.base_price]);

  const isEnsemble = Boolean(data?.is_ensemble);
  const ensembleMeta = data?.ensemble_meta ?? null;
  const ensembleMembers = useMemo(
    () => ensembleMeta?.members ?? data?.member_trace ?? [],
    [ensembleMeta?.members, data?.member_trace]
  );

  const appliedStepsCount = useMemo(
    () => (data?.steps || []).filter((s) => s.status === 'APPLIED').length,
    [data?.steps]
  );

  const stepsSummaryPills = data ? (
    isEnsemble && ensembleMeta ? (
      <>
        <span
          className={`rounded border px-2 py-0.5 font-extrabold ${
            ensembleMeta.is_unanimous
              ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
              : 'bg-amber-50 border-amber-300 text-amber-900'
          }`}
        >
          {ensembleMeta.badge_text}
        </span>
        <span
          className={`rounded border px-2 py-0.5 font-mono font-bold ${
            ensembleMeta.pool_mode === 'aligned'
              ? 'bg-indigo-50 border-indigo-300 text-indigo-900'
              : 'bg-sky-50 border-sky-300 text-sky-900'
          }`}
        >
          {ensembleMeta.pool_mode === 'aligned' ? 'Aligned Pool' : 'Union Pool'}
        </span>
        <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
          {data.final_count} {isWeekly ? 'هفته یکتا' : 'همزاد یکتا'} (−{ensembleMeta.duplicates_removed_count} تکراری)
        </span>
      </>
    ) : (
      <>
        <span className="rounded bg-emerald-50 border border-emerald-300 text-emerald-900 px-2 py-0.5 font-bold">
          {appliedStepsCount} از {data.steps.length} پله اعمال شد
        </span>
        <span className="rounded bg-slate-900 text-amber-300 px-2 py-0.5 font-mono font-extrabold ltr-num">
          {data.final_count} {isWeekly ? 'هفته همزاد' : 'همزاد'} ({data.up_count}U/{data.down_count}D)
        </span>
      </>
    )
  ) : null;

  const twinsSummaryPills = data ? (
    <>
      <span className="rounded bg-sky-50 border border-sky-200 text-sky-900 px-2 py-0.5 font-mono font-bold ltr-num">
        N={data.final_count} ({data.up_count} UP / {data.down_count} DOWN)
      </span>
      {isEnsemble && ensembleMeta && (
        <span className="rounded bg-indigo-50 border border-indigo-200 text-indigo-900 px-2 py-0.5 font-mono font-bold ltr-num">
          {ensembleMeta.pool_mode === 'aligned' ? 'Aligned' : 'Union'} · {ensembleMeta.included_members_count}/
          {ensembleMeta.total_members} عضو در استخر
        </span>
      )}
      <span
        dir="ltr"
        className={`rounded border px-2 py-0.5 font-mono font-bold ${
          data.predicted_dir === 'UP'
            ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
            : 'bg-rose-50 border-rose-300 text-rose-800'
        }`}
      >
        {data.predicted_dir} {data.win_rate_pct}%
      </span>
    </>
  ) : null;

  return (
    <div className="flex flex-col gap-3">
      {/* Top Auto-Narrowing Summary Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 p-3.5 bg-white border border-slate-200 rounded-xl shadow-xs text-xs">
        <div className="flex flex-wrap items-center gap-2">
          <Zap className="h-4 w-4 text-sky-700 shrink-0" />
          <span className="text-slate-500 font-medium">فرمول اولویت:</span>
          <span className="font-mono font-extrabold px-2 py-0.5 rounded text-[11px] bg-amber-100 text-amber-900 border border-amber-300">
            {data?.method_badge || (isWeekly ? 'BTC-WEEKLY-OUTER5' : 'BTC-MULTI-1Y')}
          </span>
          {isEnsemble && ensembleMeta && (
            <span className="px-2 py-0.5 rounded bg-indigo-100 text-indigo-900 border border-indigo-300 font-bold text-[11px]">
              🤝 {ensembleMeta.pool_mode === 'aligned' ? 'استخر هم‌جهت اکثریت (Aligned)' : 'استخر یکتای کل (Union)'}
            </span>
          )}

          <span className="inline-flex items-center gap-1 rounded bg-sky-50 border border-sky-200 px-2 py-0.5 text-[11px] font-bold text-sky-800">
            <ShieldCheck className="h-3 w-3 text-sky-600" />
            <span>
              {isWeekly ? 'Week_End' : 'Date'} &lt; {data?.target_date}
            </span>
          </span>

          <span className="text-slate-300">|</span>
          <span dir="ltr" className="font-mono text-emerald-700 font-extrabold tabular-nums">
            UP {data?.up_count ?? 0} (AVG +${formatPrice(data?.avg_up ?? 0)})
          </span>
          <span className="text-slate-300">/</span>
          <span dir="ltr" className="font-mono text-rose-600 font-extrabold tabular-nums">
            DOWN {data?.down_count ?? 0} (AVG -${formatPrice(Math.abs(data?.avg_down ?? 0))})
          </span>
          <span className="text-slate-300">|</span>
          <span className="text-slate-800 font-bold">
            <b className="font-mono">{data?.final_count ?? 0}</b>{' '}
            {isEnsemble
              ? isWeekly
                ? 'هفته یکتای اکسل'
                : 'ردیف یکتای اکسل'
              : isWeekly
              ? 'هفته نهایی اکسل'
              : 'ردیف نهایی اکسل'}
          </span>

          {data && (
            <>
              <span className="text-slate-300">|</span>
              <span className="text-slate-500">
                {isWeekly ? 'سیگنال قطعی هفته:' : 'سیگنال قطعی روز:'}
              </span>
              <ResultBadge dir={data.predicted_dir} />
              <span dir="ltr" className="font-mono font-bold text-slate-700">
                ({data.win_rate_pct}%)
              </span>

              {data.outcome === 'WIN' && (
                <span className="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 border border-emerald-300 font-mono font-extrabold text-[11px]">
                  ✓ WIN (Actual: {data.actual_dir})
                </span>
              )}
              {data.outcome === 'LOSS' && (
                <span className="px-2 py-0.5 rounded bg-rose-100 text-rose-800 border border-rose-300 font-mono font-extrabold text-[11px]">
                  ✗ LOSS (Actual: {data.actual_dir})
                </span>
              )}
              {data.outcome === 'PENDING' && (
                <span className="px-2 py-0.5 rounded bg-sky-100 text-sky-800 border border-sky-300 font-mono font-extrabold text-[11px]">
                  ⏳ PENDING (پیش‌رو)
                </span>
              )}
            </>
          )}
          <span
            data-testid="tab2-dual-pullback-strategy-badge"
            className="inline-flex items-center gap-1 rounded-md bg-emerald-50 border border-emerald-300 px-2.5 py-0.5 text-[11px] font-extrabold text-emerald-950"
          >
            🎯 دو پوزیشنی دقیق: پله ۱ ATM (~50¢) + پله ۲ لیمیت پولبک (انقضا 11:30 ET · بدون TP)
          </span>
        </div>

        <button
          type="button"
          disabled={isEnsemble}
          title={
            isEnsemble
              ? 'فرمول توافقی چندپایه حاصل ترکیب موازی چند فرمول است؛ برای کپی پله‌ها یکی از فرمول‌های پایه را انتخاب کنید.'
              : 'کپی پله‌های اعمال‌شده به تب ۱ فیلتر دستی'
          }
          onClick={onCopyToManualFilters}
          className="h-8 px-3 rounded-md bg-sky-700 hover:bg-sky-800 disabled:opacity-40 disabled:cursor-not-allowed text-white text-xs font-bold flex items-center gap-1.5 shadow-2xs"
        >
          <CopyCheck className="h-3.5 w-3.5" />
          <span>بازکردن همین پله‌ها در فیلتر دستی AutoFilter</span>
        </button>
      </div>

      {/* Deterministic Excel Tie-Break Banner (when UP == DOWN) */}
      {data?.tie_broken_by && (
        <div className="rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs text-amber-950 flex items-center gap-2">
          <Scale className="h-4 w-4 text-amber-700 shrink-0" />
          <span>
            <b>گره‌گشایی قطعی در زیرمجموعه اکسل (بدون حذف {isWeekly ? 'هفته' : 'روز'}):</b>{' '}
            {data.tie_broken_by} ➔ سیگنال نهایی:{' '}
            <b className="font-mono">{data.predicted_dir}</b>
          </span>
        </div>
      )}

      {/* Box 1: Collapsible Progressive Narrowing Trace OR Ensemble Member Execution Status Table */}
      <CollapsibleBox
        storageKey="tab2_narrowing_steps"
        title={
          isEnsemble && ensembleMeta
            ? `۱. وضعیت اجرای تک‌تک فرمول‌های عضو در توافق چندپایه (${ensembleMeta.total_members} عضو · استخر ${
                ensembleMeta.pool_mode === 'aligned' ? 'هم‌جهت اکثریت Aligned' : 'یکتای کل Union'
              })`
            : `۱. مراحل باریک‌سازی پله‌به‌پله در محدوده دیتای اکسل (حداقل نمونه مجاز: ${
                data?.min_samples ?? 5
              } ${isWeekly ? 'هفته' : 'ردیف'})`
        }
        icon={<ListFilter className="h-3.5 w-3.5 text-sky-700" />}
        summaryPills={stepsSummaryPills}
        headerRight={
          <span className="font-mono text-[11px] text-slate-400">{data?.query_ms ?? 0} ms</span>
        }
        bodyClassName="p-0 border-t border-slate-200"
      >
        {isEnsemble ? (
          <div className="overflow-x-auto">
            <table
              className="w-full text-xs"
              dir="rtl"
              data-testid="tab2-ensemble-members-table"
            >
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-bold">
                <tr>
                  <th className="px-3 py-2 text-right w-14">عضو</th>
                  <th className="px-3 py-2 text-right">فرمول عضو (Read-Only)</th>
                  <th className="px-3 py-2 text-right">خلاصه پله‌های اعمال‌شده روی تاریخ هدف</th>
                  <th className="px-3 py-2 text-center w-28">رأی عضو</th>
                  <th className="px-3 py-2 text-center w-36">همزادهای عضو (U/D)</th>
                  <th className="px-3 py-2 text-center w-28">درصد برد عضو</th>
                  <th className="px-3 py-2 text-center w-52">وضعیت مشارکت در استخر نهایی</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {ensembleMembers.map((m) => {
                  const included = m.status === 'INCLUDED';
                  return (
                    <tr
                      key={`${m.member_index}-${m.chain_id}`}
                      data-testid={`tab2-ensemble-member-row-${m.member_index}`}
                      className={
                        included
                          ? 'bg-white hover:bg-slate-50'
                          : 'bg-rose-50/35 text-slate-500 hover:bg-rose-50/60'
                      }
                    >
                      <td className="px-3 py-2 font-mono font-bold text-slate-600">
                        #{m.member_index}
                      </td>
                      <td className="px-3 py-2">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="px-1.5 py-0.5 rounded bg-indigo-50 border border-indigo-200 text-indigo-900 font-bold text-[11px]">
                            {m.short_label}
                          </span>
                          <span className="font-bold text-slate-800">{m.name}</span>
                          <span className="font-mono text-[10px] px-1.5 py-0.2 rounded bg-slate-100 border border-slate-200 text-slate-600">
                            {m.method_badge}
                          </span>
                        </div>
                      </td>
                      <td className="px-3 py-2 font-mono text-[11px] text-sky-900" dir="ltr">
                        {m.applied_preview ||
                          (m.applied_summary && m.applied_summary.length > 0
                            ? m.applied_summary.slice(0, 4).join(' ➔ ')
                            : `${m.applied_steps} applied / ${m.skipped_steps} skipped`)}
                      </td>
                      <td className="px-3 py-2 text-center">
                        <div className="inline-flex items-center gap-1">
                          <ResultBadge dir={m.predicted_dir} />
                          <span
                            className={`text-[10px] font-bold ${
                              m.is_aligned ? 'text-emerald-700' : 'text-rose-600'
                            }`}
                          >
                            {m.is_aligned ? '✓ هم‌سو' : '✕ اقلیت'}
                          </span>
                        </div>
                      </td>
                      <td
                        className="px-3 py-2 text-center font-mono font-bold text-slate-800 tabular-nums"
                        dir="ltr"
                      >
                        N={m.final_count} ({m.up_count}U / {m.down_count}D)
                      </td>
                      <td
                        className="px-3 py-2 text-center font-mono font-extrabold text-slate-800 tabular-nums"
                        dir="ltr"
                      >
                        {m.confidence_pct.toFixed(1)}%
                      </td>
                      <td className="px-3 py-2 text-center font-bold">
                        {included ? (
                          <span
                            data-testid="member-status-included"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-emerald-50 text-emerald-800 border border-emerald-300 text-[11px] font-mono font-extrabold"
                          >
                            <span>INCLUDED</span>
                            <span className="font-sans font-bold text-[10px] text-emerald-700">
                              ({m.status_label})
                            </span>
                          </span>
                        ) : (
                          <span
                            data-testid="member-status-excluded"
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-rose-50 text-rose-800 border border-rose-300 text-[11px] font-mono font-extrabold"
                          >
                            <span>EXCLUDED_MINORITY</span>
                            <span className="font-sans font-bold text-[10px] text-rose-700">
                              ({m.status_label})
                            </span>
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs" dir="rtl">
              <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-bold">
                <tr>
                  <th className="px-3 py-2 text-right w-16">مرحله</th>
                  <th className="px-3 py-2 text-right">ستون اولویت</th>
                  <th className="px-3 py-2 text-right">
                    {isWeekly ? 'مقدار هفته هدف / بازه مقید به اکسل' : 'مقدار روز هدف / بازه مقید به اکسل'}
                  </th>
                  <th className="px-3 py-2 text-center w-24">ردیف قبل</th>
                  <th className="px-3 py-2 text-center w-28">ردیف بعد</th>
                  <th className="px-3 py-2 text-center w-40">وضعیت اعمال</th>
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
                      <td className="px-3 py-2 font-mono font-bold text-slate-600">#{st.step}</td>
                      <td className="px-3 py-2">
                        <span dir="ltr" className="font-mono font-bold text-slate-900">
                          <span className="text-sky-700 mr-1">{st.excel_letter}:</span>
                          {st.name}
                        </span>
                        <span className="text-[11px] text-slate-500 mr-2">({st.persian_label})</span>
                      </td>
                      <td className="px-3 py-2 font-mono font-bold text-sky-800" dir="ltr">
                        {st.applied_value}
                      </td>
                      <td className="px-3 py-2 text-center font-mono text-slate-600">
                        {st.before_count.toLocaleString()}
                      </td>
                      <td
                        className={`px-3 py-2 text-center font-mono font-extrabold ${
                          applied ? 'text-emerald-700' : 'text-amber-600'
                        }`}
                      >
                        {applied
                          ? st.after_count.toLocaleString()
                          : `${st.after_count.toLocaleString()} (خام: ${st.raw_candidate_count})`}
                      </td>
                      <td className="px-3 py-2 text-center font-bold">
                        {applied ? (
                          <span className="px-2 py-0.5 rounded bg-emerald-50 text-emerald-700 border border-emerald-200 text-[11px]">
                            {st.status_label}
                          </span>
                        ) : (
                          <span className="px-2 py-0.5 rounded bg-amber-50 text-amber-800 border border-amber-200 text-[11px]">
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
        )}
      </CollapsibleBox>

      {/* Box 2: Collapsible Kalshi 17:00 ET Barbell Targets, Live Board & Blotter */}
      <KalshiTargetLadderPanel
        kalshi={data?.kalshi_targets}
        profileId={data?.profile_id}
        chainId={activeChainId}
        timeframe={timeframe}
        onSwitchTimeframe={onSwitchTimeframe}
        sourceMode="auto"
        collapsible
        defaultExpanded={true}
        storageKeyPrefix="tab2_kalshi"
        customBasePrice={customBasePrice}
        onChangeCustomBasePrice={onChangeCustomBasePrice}
        scalingMode={scalingMode}
        onChangeScalingMode={onChangeScalingMode}
        strikeStep={resolvedStrikeStep}
        onChangeStrikeStep={onChangeStrikeStep}
        onSelectRefDate={onChangeTargetDate}
      />

      {/* Box 3: Collapsible Exact Surviving Excel Rows (with Projected_Close & Ensemble Overlap Badge) */}
      <CollapsibleBox
        storageKey="tab2_final_twins"
        title={
          <>
            ۲.{' '}
            {isEnsemble
              ? isWeekly
                ? 'استخر یکتای هفته‌های همزاد نهایی (بدون تکرار تاریخ)'
                : 'استخر یکتای همزادهای نهایی اکسل (بدون تکرار تاریخ)'
              : isWeekly
              ? 'هفته‌های نهایی فیلترشده'
              : 'ردیف‌های نهایی فیلترشده'}{' '}
            از دیتابیس اکسل (<span className="font-mono">{data?.final_count ?? 0}</span>{' '}
            {isWeekly ? 'هفته همزاد جمع خام' : 'ردیف مشابه واقعی'})
          </>
        }
        icon={<Layers className="h-3.5 w-3.5 text-emerald-700" />}
        summaryPills={twinsSummaryPills}
        headerRight={
          <span className="text-[11px] text-slate-500">
            کلیک روی تاریخ هر ردیف = انتخاب به عنوان {isWeekly ? 'هفته هدف ★' : 'روز هدف ★'}
          </span>
        }
        bodyClassName="p-0 border-t border-slate-200"
      >
        <div className="overflow-x-auto">
          <table className="w-full text-xs text-right" dir="rtl">
            <thead className="bg-slate-100 border-b border-slate-200 text-slate-600 font-mono text-[10px] font-bold uppercase">
              <tr>
                <th className="px-2.5 py-2 text-center w-12">#</th>
                <th className="px-2.5 py-2 text-right">{isWeekly ? 'WEEK END' : 'DATE'}</th>
                {isEnsemble && (
                  <th className="px-2.5 py-2 text-center bg-indigo-50 text-indigo-950">
                    OVERLAP
                  </th>
                )}
                <th className="px-2.5 py-2 text-right">{isWeekly ? 'TYPE' : 'DAY'}</th>
                <th className="px-2.5 py-2 text-right">PRICE</th>
                <th className="px-2.5 py-2 text-right">Δ USD</th>
                <th className="px-2.5 py-2 text-right">RET %</th>
                <th className="px-2.5 py-2 text-right bg-amber-50 text-amber-950">
                  PROJ CLOSE (17:00)
                </th>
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
                <th className="px-2.5 py-2 text-center">BCD</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {(data?.final_rows || []).map((row) => {
                const projClose =
                  effectiveP0 > 0
                    ? scalingMode === 'dollar'
                      ? row.price_change !== null
                        ? effectiveP0 + row.price_change
                        : null
                      : row.return_pct !== null
                      ? effectiveP0 * (1.0 + row.return_pct / 100.0)
                      : null
                    : row.projected_close ?? null;

                const overlapCount = row.overlap_count ?? 1;
                const overlapDenom =
                  row.overlap_denominator ??
                  ensembleMeta?.included_members_count ??
                  ensembleMeta?.total_members ??
                  3;

                return (
                  <tr key={row.row_order} className="hover:bg-sky-50/40">
                    <td className="px-2.5 py-2 text-center text-slate-400 font-mono">{row.row_order}</td>
                    <td className="px-2.5 py-2 font-mono font-bold text-slate-800 whitespace-nowrap">
                      <button
                        type="button"
                        onClick={() => onChangeTargetDate(row.date)}
                        className="hover:text-sky-700 hover:underline"
                      >
                        {row.date}
                      </button>
                    </td>
                    {isEnsemble && (
                      <td className="px-2.5 py-2 text-center whitespace-nowrap bg-indigo-50/35">
                        <span
                          dir="ltr"
                          data-testid="twin-overlap-badge"
                          title={
                            row.matched_formulas && row.matched_formulas.length > 0
                              ? `فرمول‌های مشترک: ${row.matched_formulas.join(' + ')}`
                              : undefined
                          }
                          className={`inline-block px-2 py-0.5 rounded font-mono text-[10px] font-extrabold border ${
                            overlapCount >= 2
                              ? 'bg-indigo-100 text-indigo-950 border-indigo-300'
                              : 'bg-slate-100 text-slate-700 border-slate-300'
                          }`}
                        >
                          Overlap {overlapCount}/{overlapDenom}
                        </span>
                      </td>
                    )}
                    <td className="px-2.5 py-2 font-mono text-[11px] text-slate-500 whitespace-nowrap">
                      {row.day}
                      {isWeekly && (row.days_badge || row.cells?.Is_Same_Weekday) ? (
                        <span className="ml-1 px-1 py-0.2 rounded bg-indigo-50 border border-indigo-200 text-indigo-800 text-[10px] font-extrabold">
                          {row.days_badge || row.cells?.Is_Same_Weekday}
                        </span>
                      ) : null}
                    </td>
                    <td className="px-2.5 py-2 font-mono text-slate-700 whitespace-nowrap">
                      {formatPrice(row.price)}
                    </td>
                    <td
                      dir="ltr"
                      className={`px-2.5 py-2 font-mono font-bold whitespace-nowrap ${
                        (row.price_change || 0) >= 0 ? 'text-emerald-700' : 'text-rose-600'
                      }`}
                    >
                      {row.price_change !== null
                        ? `${row.price_change >= 0 ? '+' : '-'}${formatPrice(Math.abs(row.price_change))}`
                        : '—'}
                    </td>
                    <td
                      dir="ltr"
                      className={`px-2.5 py-2 font-mono font-semibold whitespace-nowrap ${
                        (row.return_pct || 0) >= 0 ? 'text-emerald-700' : 'text-rose-600'
                      }`}
                    >
                      {row.return_pct !== null
                        ? `${row.return_pct >= 0 ? '+' : ''}${row.return_pct.toFixed(2)}%`
                        : '—'}
                    </td>
                    <td
                      dir="ltr"
                      data-testid="twin-projected-close"
                      className="px-2.5 py-2 font-mono font-extrabold text-amber-950 bg-amber-50/55 whitespace-nowrap"
                    >
                      {projClose !== null ? `$${formatPrice(projClose)}` : '—'}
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
                    <td className="px-2.5 py-2 text-center font-mono font-bold tracking-widest text-violet-700">
                      {row.geo_fig || '—'}
                    </td>
                    <td dir="ltr" className="px-2.5 py-2 text-center font-mono font-bold text-sky-800">
                      {row.cells?.BCD_Phase || '—'}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </CollapsibleBox>
    </div>
  );
};

import React, { useMemo, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Columns,
  Copy,
  Download,
  Plus,
  Search,
  X,
} from 'lucide-react';
import {
  ColumnSchemaItem,
  DatasetAudit,
  DropdownMeta,
  ManualDayResponse,
  ManualFilterInput,
  RowSummary,
} from '../types';
import { ElementCell, ResultBadge, formatPrice } from './TableBadges';

interface Props {
  audit: DatasetAudit | null;
  allColumns: ColumnSchemaItem[];
  targetDate: string;
  onChangeTargetDate: (date: string) => void;
  dayFilter: string;
  onChangeDayFilter: (day: string) => void;
  dateSearch: string;
  onChangeDateSearch: (q: string) => void;
  filters: ManualFilterInput[];
  onChangeFilters: (next: ManualFilterInput[]) => void;
  extraCols: string[];
  onChangeExtraCols: (cols: string[]) => void;
  fullColumns: boolean;
  onToggleFullColumns: () => void;
  page: number;
  onChangePage: (p: number) => void;
  data: ManualDayResponse | null;
  onDownloadXlsx: () => void;
  isDownloading: boolean;
  onNotify: (msg: string) => void;
}

const CORE_9_KEYS = [
  'ELE-PRIM-1',
  'ELE-PRIM-2',
  'ELE-PRIM-3',
  'ELE-PRIM-4',
  'ELE-FINAL-1',
  'ELE-FINAL-2',
  'ELE-FINAL-3',
  'ELE-FINAL-4',
  'GEO-FIG',
];

export const ManualDayTab: React.FC<Props> = ({
  audit,
  allColumns,
  targetDate,
  onChangeTargetDate,
  dayFilter,
  onChangeDayFilter,
  dateSearch,
  onChangeDateSearch,
  filters,
  onChangeFilters,
  extraCols,
  onChangeExtraCols,
  fullColumns,
  onToggleFullColumns,
  page,
  onChangePage,
  data,
  onDownloadXlsx,
  isDownloading,
  onNotify,
}) => {
  const [checkedRows, setCheckedRows] = useState<Record<number, boolean>>({});
  const [colToAdd, setColToAdd] = useState<string>('');

  const dates = audit?.dates || [];
  const currentDateIdx = dates.findIndex((d) => d.date === targetDate);

  const filterMap = useMemo(() => {
    const m: Record<string, ManualFilterInput> = {};
    for (const f of filters) {
      if (f.enabled) m[f.col_key] = f;
    }
    return m;
  }, [filters]);

  const upsertFilter = (nextItem: ManualFilterInput | null, colKey: string) => {
    onChangePage(1);
    const rest = filters.filter((f) => f.col_key !== colKey);
    if (!nextItem) {
      onChangeFilters(rest);
    } else {
      onChangeFilters([...rest, nextItem]);
    }
  };

  const handleQuickFillPrim = () => {
    if (!data?.target_row) return;
    onChangePage(1);
    const primKeys = ['ELE-PRIM-1', 'ELE-PRIM-2', 'ELE-PRIM-3', 'ELE-PRIM-4'];
    const rest = filters.filter((f) => !primKeys.includes(f.col_key));
    const added: ManualFilterInput[] = primKeys
      .map((k, idx) => ({
        col_key: k,
        mode: 'categorical' as const,
        values: data.target_row.prim[idx] ? [data.target_row.prim[idx]] : [],
        tolerance: null,
        enabled: true,
      }))
      .filter((f) => f.values.length > 0);
    onChangeFilters([...rest, ...added]);
  };

  const handleQuickFillFinal = () => {
    if (!data?.target_row) return;
    onChangePage(1);
    const finalKeys = ['ELE-FINAL-1', 'ELE-FINAL-2', 'ELE-FINAL-3', 'ELE-FINAL-4'];
    const rest = filters.filter((f) => !finalKeys.includes(f.col_key));
    const added: ManualFilterInput[] = finalKeys
      .map((k, idx) => ({
        col_key: k,
        mode: 'categorical' as const,
        values: data.target_row.final[idx] ? [data.target_row.final[idx]] : [],
        tolerance: null,
        enabled: true,
      }))
      .filter((f) => f.values.length > 0);
    onChangeFilters([...rest, ...added]);
  };

  const handleAddExtraColumn = (colKey: string) => {
    if (!colKey) return;
    if (!extraCols.includes(colKey) && !CORE_9_KEYS.includes(colKey)) {
      onChangeExtraCols([...extraCols, colKey]);
    }
    setColToAdd('');
  };

  const handleRemoveExtraColumn = (colKey: string) => {
    onChangeExtraCols(extraCols.filter((k) => k !== colKey));
    upsertFilter(null, colKey);
  };

  const checkedList = useMemo(() => {
    const rows = data?.rows || [];
    return rows.filter((r) => checkedRows[r.row_order]);
  }, [data?.rows, checkedRows]);

  const handleCopyChecked = async () => {
    if (checkedList.length === 0) return;
    const lines = checkedList.map((r) =>
      [
        r.date_raw || r.date,
        r.day,
        formatPrice(r.price),
        r.actual_dir,
        ...r.prim,
        ...r.final,
        r.geo_fig,
      ].join('\t')
    );
    await navigator.clipboard.writeText(lines.join('\n'));
    onNotify(`${checkedList.length} ردیف در کلیپ‌بورد کپی شد.`);
  };

  const stats = data?.stats;
  const targetRow: RowSummary | null = data?.target_row || null;
  const dropdowns = data?.dropdowns || [];
  const coreDropdowns = dropdowns.filter((d) => CORE_9_KEYS.includes(d.col_key));
  const extraDropdowns = dropdowns.filter((d) => !CORE_9_KEYS.includes(d.col_key));

  const addableColumns = useMemo(
    () =>
      allColumns.filter(
        (c) =>
          c.kind !== 'blank' &&
          !CORE_9_KEYS.includes(c.col_key) &&
          !extraCols.includes(c.col_key)
      ),
    [allColumns, extraCols]
  );

  const renderDropdownCard = (dd: DropdownMeta, isRemovable: boolean) => {
    const active = filterMap[dd.col_key];
    const selectedVal = active?.values?.[0] || '';
    const activeTol =
      active?.tolerance !== undefined && active?.tolerance !== null ? String(active.tolerance) : '';
    const isActive = Boolean(active);

    const clampedInfo = data?.applied_filters?.find((af) => af.col_key === dd.col_key)?.clamped_range;

    return (
      <div
        key={dd.col_key}
        className={`flex flex-col gap-1.5 p-2.5 rounded-lg border transition ${
          isActive
            ? 'bg-amber-50/70 border-amber-300'
            : 'bg-white border-[#E2E8F0]'
        }`}
      >
        {/* Label row: <SHORT_LABEL> ★ <TARGET_VAL> (<COUNT>) */}
        <div className="flex items-center justify-between gap-1">
          <span
            className={`text-[11px] ltr-num font-semibold truncate ${
              isActive ? 'text-amber-800' : 'text-slate-600'
            }`}
            title={`${dd.excel_letter}:${dd.name} — ${dd.persian_label}`}
          >
            {dd.short_label}{' '}
            {dd.target_value ? (
              <span className="text-amber-600 font-bold">
                ★ {dd.target_value}
                {dd.options.length > 0 ? ` (${dd.target_count})` : ''}
              </span>
            ) : null}
          </span>

          <div className="flex items-center gap-1 shrink-0">
            {/* Numeric Bounded Range around Target Day ([Target - Δ, Target + Δ] clamped to Excel Min..Max) */}
            {dd.has_numeric && dd.target_num !== null && (
              <select
                aria-label={`دامنه ${dd.name}`}
                value={activeTol}
                onChange={(e) => {
                  const v = e.target.value;
                  if (v === '') {
                    upsertFilter(null, dd.col_key);
                  } else {
                    upsertFilter(
                      {
                        col_key: dd.col_key,
                        mode: 'range',
                        values: [],
                        tolerance: Number(v),
                        enabled: true,
                      },
                      dd.col_key
                    );
                  }
                }}
                className={`h-6 rounded border text-[10px] ltr-num px-1 focus:outline-none ${
                  activeTol !== ''
                    ? 'border-blue-400 bg-blue-50 text-blue-800 font-bold'
                    : 'border-slate-200 bg-slate-50 text-slate-500'
                }`}
                title="فیلتر در بازه عددی اطراف مقدار روز هدف [Target - دامنه , Target + دامنه] مقید به کران واقعی اکسل"
              >
                <option value="">± دامنه</option>
                {dd.kind === 'discrete_numeric' ? (
                  <>
                    <option value="0">دقیق (±0)</option>
                    <option value="1">±1</option>
                    <option value="2">±2</option>
                    <option value="3">±3</option>
                  </>
                ) : (
                  (() => {
                    const span =
                      dd.excel_max !== null && dd.excel_min !== null
                        ? Math.max(0.01, dd.excel_max - dd.excel_min)
                        : 10;
                    const t1 = Number((span * 0.03).toFixed(3));
                    const t2 = Number((span * 0.06).toFixed(3));
                    const t3 = Number((span * 0.1).toFixed(3));
                    const t4 = Number((span * 0.15).toFixed(3));
                    return (
                      <>
                        <option value="0">دقیق (±0)</option>
                        <option value={String(t1)}>±{t1} (3%)</option>
                        <option value={String(t2)}>±{t2} (6%)</option>
                        <option value={String(t3)}>±{t3} (10%)</option>
                        <option value={String(t4)}>±{t4} (15%)</option>
                      </>
                    );
                  })()
                )}
              </select>
            )}

            {isRemovable && (
              <button
                type="button"
                onClick={() => handleRemoveExtraColumn(dd.col_key)}
                className="p-0.5 rounded hover:bg-red-100 text-slate-400 hover:text-red-600"
                title="حذف ستون از پنل فیلتر"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Categorical / Discrete Dropdown OR Custom Numeric Range Inputs */}
        {dd.options.length > 0 ? (
          <select
            value={selectedVal}
            onChange={(e) => {
              const val = e.target.value;
              if (!val) {
                upsertFilter(null, dd.col_key);
              } else {
                upsertFilter(
                  {
                    col_key: dd.col_key,
                    mode: 'categorical',
                    values: [val],
                    tolerance: null,
                    enabled: true,
                  },
                  dd.col_key
                );
              }
            }}
            className={`h-8 rounded border text-xs ltr-num px-2 focus:outline-none focus:ring-1 focus:ring-blue-500 ${
              selectedVal
                ? 'border-amber-400 bg-amber-50 text-amber-950 font-semibold'
                : 'border-slate-300 bg-white text-slate-800'
            }`}
          >
            <option value="">— همه —</option>
            {dd.options.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.is_target ? '★ ' : ''}
                {opt.value} ({opt.count})
              </option>
            ))}
          </select>
        ) : (
          <div className="flex items-center gap-1.5">
            <input
              type="number"
              step="any"
              placeholder={dd.excel_min !== null ? `Min (${dd.excel_min})` : 'Min'}
              value={active?.min ?? ''}
              onChange={(e) => {
                const mn = e.target.value;
                const mx = active?.max ?? '';
                if (mn === '' && mx === '') upsertFilter(null, dd.col_key);
                else
                  upsertFilter(
                    {
                      col_key: dd.col_key,
                      mode: 'range',
                      values: [],
                      min: mn,
                      max: mx,
                      tolerance: null,
                      enabled: true,
                    },
                    dd.col_key
                  );
              }}
              className="w-1/2 h-8 rounded border border-slate-300 bg-white px-2 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            <input
              type="number"
              step="any"
              placeholder={dd.excel_max !== null ? `Max (${dd.excel_max})` : 'Max'}
              value={active?.max ?? ''}
              onChange={(e) => {
                const mx = e.target.value;
                const mn = active?.min ?? '';
                if (mn === '' && mx === '') upsertFilter(null, dd.col_key);
                else
                  upsertFilter(
                    {
                      col_key: dd.col_key,
                      mode: 'range',
                      values: [],
                      min: mn,
                      max: mx,
                      tolerance: null,
                      enabled: true,
                    },
                    dd.col_key
                  );
              }}
              className="w-1/2 h-8 rounded border border-slate-300 bg-white px-2 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
          </div>
        )}

        {clampedInfo && (
          <div className="text-[10px] text-blue-700 ltr-num font-medium">
            بازه اکسل: [{clampedInfo[0]} .. {clampedInfo[1]}]
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {/* 1. Target Day Selector & Inline Quick Stats Bar */}
      <div className="flex flex-wrap items-center gap-2.5 p-3 bg-white border border-[#E2E8F0] rounded-lg shadow-sm">
        {/* Target Date Picker + Prev/Next */}
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] text-slate-500 font-medium">تاریخ هدف:</span>
          <button
            type="button"
            disabled={currentDateIdx <= 0}
            onClick={() => currentDateIdx > 0 && onChangeTargetDate(dates[currentDateIdx - 1].date)}
            className="h-8 w-7 rounded border border-slate-300 bg-white hover:bg-slate-50 flex items-center justify-center text-slate-600 disabled:opacity-40"
            title="روز معاملاتی قبل"
          >
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
          <input
            id="manual-target-date"
            type="date"
            min={audit?.min_date || '2012-01-09'}
            max={audit?.max_date || '2027-02-26'}
            value={targetDate}
            onChange={(e) => e.target.value && onChangeTargetDate(e.target.value)}
            className="h-8 rounded border border-slate-300 bg-white px-2 text-xs ltr-num font-semibold text-slate-800 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
          <button
            type="button"
            disabled={currentDateIdx === -1 || currentDateIdx >= dates.length - 1}
            onClick={() =>
              currentDateIdx >= 0 &&
              currentDateIdx < dates.length - 1 &&
              onChangeTargetDate(dates[currentDateIdx + 1].date)
            }
            className="h-8 w-7 rounded border border-slate-300 bg-white hover:bg-slate-50 flex items-center justify-center text-slate-600 disabled:opacity-40"
            title="روز معاملاتی بعد"
          >
            <ChevronLeft className="h-3.5 w-3.5" />
          </button>
        </div>

        {/* DAY Dropdown: روز: ★ ... (هدف) */}
        <div className="flex items-center gap-1.5">
          <span className="text-[11px] text-slate-500 font-medium">روز:</span>
          <select
            id="day-filter-select"
            value={dayFilter}
            onChange={(e) => {
              onChangePage(1);
              onChangeDayFilter(e.target.value);
            }}
            className="h-8 rounded border border-slate-300 bg-white px-2 text-xs font-medium text-slate-800 focus:outline-none focus:ring-1 focus:ring-blue-500"
          >
            <option value="TARGET_DAY">
              ★ {data?.target_day_persian || 'روز هدف'} (هدف)
            </option>
            <option value="ALL">— همه روزهای هفته —</option>
            <option value="MONDAY">دوشنبه (Mon)</option>
            <option value="TUESDAY">سه‌شنبه (Tue)</option>
            <option value="WEDNESDAY">چهارشنبه (Wed)</option>
            <option value="THURSDAY">پنجشنبه (Thu)</option>
            <option value="FRIDAY">جمعه (Fri)</option>
          </select>
        </div>

        {/* Date Search Input: مثلاً 3/2026 */}
        <div className="relative min-w-[145px]">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-3.5 w-3.5 text-slate-400" />
          <input
            id="date-search-input"
            type="text"
            dir="ltr"
            value={dateSearch}
            onChange={(e) => {
              onChangePage(1);
              onChangeDateSearch(e.target.value);
            }}
            placeholder="مثلاً 3/2026"
            className="h-8 w-full rounded border border-slate-300 bg-white pl-8 pr-2.5 ltr-num text-xs text-slate-800 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-blue-500"
          />
        </div>

        <div className="h-5 w-px bg-slate-200 hidden md:block" />

        {/* Exact Inline Stats: UP X (AVG ...) / DOWN Y (AVG ...) | N ردیف */}
        {stats && (
          <div className="flex flex-wrap items-center gap-1.5 ltr-num text-xs">
            <span className="text-emerald-700 font-bold">UP {stats.up_count}</span>
            <span className="text-slate-400 text-[11px]">
              (AVG {stats.avg_up >= 0 ? `+${stats.avg_up}` : stats.avg_up})
            </span>
            <span className="text-slate-300 mx-0.5">/</span>
            <span className="text-red-600 font-bold">DOWN {stats.down_count}</span>
            <span className="text-slate-400 text-[11px]">(AVG {stats.avg_down})</span>
            <span className="text-slate-300 mx-0.5">|</span>
            <span className="text-slate-700 font-semibold" dir="rtl">
              <span className="ltr-num">{stats.total_rows.toLocaleString()}</span> ردیف
            </span>
            {stats.total_rows > 0 && (
              <span
                className={`px-1.5 py-0.5 rounded text-[10px] font-bold ${
                  stats.dominant_dir === 'UP'
                    ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                    : stats.dominant_dir === 'DOWN'
                    ? 'bg-red-50 text-red-700 border border-red-200'
                    : 'bg-slate-100 text-slate-600'
                }`}
              >
                {stats.win_rate_pct}% {stats.dominant_dir}
              </span>
            )}
          </div>
        )}

        {/* Quick-Fill Target Buttons (PRIM amber, FINAL blue, Reset red) */}
        <div className="flex flex-wrap items-center gap-1.5 mr-auto">
          <button
            id="quick-fill-prim-btn"
            type="button"
            onClick={handleQuickFillPrim}
            className="h-7 px-2.5 rounded-md border border-amber-300 bg-white hover:bg-amber-50 text-amber-700 text-[11px] font-semibold shadow-sm transition"
          >
            مقادیر PRIM هدف
          </button>
          <button
            id="quick-fill-final-btn"
            type="button"
            onClick={handleQuickFillFinal}
            className="h-7 px-2.5 rounded-md border border-blue-300 bg-white hover:bg-blue-50 text-blue-700 text-[11px] font-semibold shadow-sm transition"
          >
            مقادیر FINAL هدف
          </button>
          {filters.length > 0 && (
            <button
              id="clear-manual-filters-btn"
              type="button"
              onClick={() => {
                onChangePage(1);
                onChangeFilters([]);
              }}
              className="h-7 px-2.5 rounded-md border border-red-200 bg-white hover:bg-red-50 text-red-600 text-[11px] font-semibold shadow-sm transition"
            >
              پاک‌کردن فیلترها ({filters.length})
            </button>
          )}
        </div>
      </div>

      {/* 2. Clean 3x3 Dropdown Filter Grid + Any of 94 Columns Selector */}
      <div className="p-3 bg-slate-100/75 border border-[#E2E8F0] rounded-lg shadow-sm space-y-2.5">
        {/* Core 3x3 Grid (PRIM-1..4, FINAL-1..4, GEO-FIG) */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2.5">
          {coreDropdowns.map((dd) => renderDropdownCard(dd, false))}
          {extraDropdowns.map((dd) => renderDropdownCard(dd, true))}
        </div>

        {/* Add Any of 94 Columns (A..CP) Bar */}
        <div className="pt-2 border-t border-slate-200/80 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-[11px] font-semibold text-slate-600 flex items-center gap-1">
              <Plus className="h-3.5 w-3.5 text-blue-600" />
              افزودن فیلتر از سایر ۹۴ ستون دیتابیس (A تا CP):
            </span>
            <select
              id="add-94col-filter-select"
              value={colToAdd}
              onChange={(e) => handleAddExtraColumn(e.target.value)}
              className="h-7 rounded border border-slate-300 bg-white px-2 text-xs text-slate-700 focus:outline-none focus:ring-1 focus:ring-blue-500 max-w-xs"
            >
              <option value="">— انتخاب ستون از A تا CP —</option>
              {addableColumns.map((c) => (
                <option key={c.col_key} value={c.col_key}>
                  {c.excel_letter} · {c.name} ({c.persian_label})
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            <button
              id="toggle-94cols-table-btn"
              type="button"
              onClick={onToggleFullColumns}
              className={`h-7 px-2.5 rounded border text-[11px] font-medium flex items-center gap-1 transition ${
                fullColumns
                  ? 'bg-blue-600 text-white border-blue-600'
                  : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-50'
              }`}
            >
              <Columns className="h-3 w-3" />
              <span>{fullColumns ? 'نمایش همه ۹۴ ستون فعال' : 'نمایش همه ۹۴ ستون در جدول'}</span>
            </button>

            <button
              id="export-xlsx-manual-btn"
              type="button"
              onClick={onDownloadXlsx}
              disabled={isDownloading}
              className="h-7 px-2.5 rounded border border-emerald-300 bg-emerald-50 hover:bg-emerald-100 text-emerald-800 text-[11px] font-semibold flex items-center gap-1 transition disabled:opacity-50"
            >
              <Download className="h-3 w-3" />
              <span>{isDownloading ? '...' : 'دانلود اکسل (.xlsx)'}</span>
            </button>
          </div>
        </div>
      </div>

      {/* 3. Main Data Table with Pinned TARGET Row */}
      <div className="rounded-lg border border-[#E2E8F0] overflow-x-auto shadow-sm bg-white">
        {!fullColumns ? (
          <table className="w-full text-right text-xs border-collapse" dir="rtl">
            <thead className="sticky top-0 z-10 bg-slate-100 border-b border-slate-200 text-slate-500 ltr-num text-[10px] font-semibold uppercase tracking-wide">
              <tr>
                <th className="px-2 py-2.5 w-8 text-center" />
                <th className="px-2 py-2.5 w-14 text-center">#</th>
                <th className="px-2.5 py-2.5 text-right">DATE</th>
                <th className="px-2.5 py-2.5 text-right">DAY</th>
                <th className="px-2.5 py-2.5 text-right">PRICE</th>
                <th className="px-2.5 py-2.5 text-center">RESULT</th>
                <th className="px-2 py-2.5 text-center">PRIM-1</th>
                <th className="px-2 py-2.5 text-center">PRIM-2</th>
                <th className="px-2 py-2.5 text-center">PRIM-3</th>
                <th className="px-2 py-2.5 text-center">PRIM-4</th>
                <th className="px-2 py-2.5 text-center">FINAL-1</th>
                <th className="px-2 py-2.5 text-center">FINAL-2</th>
                <th className="px-2 py-2.5 text-center">FINAL-3</th>
                <th className="px-2 py-2.5 text-center">FINAL-4</th>
                <th className="px-2.5 py-2.5 text-center">GEO-FIG</th>
                {extraDropdowns.map((ed) => (
                  <th key={ed.col_key} className="px-2.5 py-2.5 text-center text-blue-700">
                    {ed.excel_letter}:{ed.name}
                  </th>
                ))}
                <th className="px-2.5 py-2.5 text-center text-emerald-700">AVG-UP</th>
                <th className="px-2.5 py-2.5 text-center text-red-600">AVG-DOWN</th>
              </tr>
            </thead>

            <tbody>
              {/* Pinned TARGET Row */}
              {targetRow && (
                <>
                  <tr className="bg-amber-50/90 border-b border-amber-200">
                    <td className="px-2 py-2 text-center" />
                    <td className="px-2 py-2 text-center">
                      <span className="inline-block bg-amber-200 text-amber-900 text-[10px] font-extrabold px-1.5 py-0.5 rounded ltr-num">
                        TARGET
                      </span>
                    </td>
                    <td className="px-2.5 py-2 ltr-num text-[12px] font-bold text-slate-900 whitespace-nowrap">
                      {targetRow.date_raw || targetRow.date}
                    </td>
                    <td className="px-2.5 py-2 ltr-num text-[11px] font-medium text-slate-600 whitespace-nowrap">
                      {targetRow.day}
                    </td>
                    <td className="px-2.5 py-2 ltr-num text-[12px] font-semibold text-slate-800 whitespace-nowrap">
                      {formatPrice(targetRow.price)}
                    </td>
                    <td className="px-2.5 py-2 text-center">
                      <ResultBadge dir={targetRow.actual_dir} />
                    </td>
                    {targetRow.prim.map((v, idx) => (
                      <td key={`tp-${idx}`} className="px-2 py-2 text-center">
                        <ElementCell
                          value={v}
                          highlight={Boolean(filterMap[`ELE-PRIM-${idx + 1}`])}
                        />
                      </td>
                    ))}
                    {targetRow.final.map((v, idx) => (
                      <td key={`tf-${idx}`} className="px-2 py-2 text-center">
                        <ElementCell
                          value={v}
                          highlight={Boolean(filterMap[`ELE-FINAL-${idx + 1}`])}
                        />
                      </td>
                    ))}
                    <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold tracking-widest text-violet-700">
                      {targetRow.geo_fig || '—'}
                    </td>
                    {extraDropdowns.map((ed) => (
                      <td
                        key={`te-${ed.col_key}`}
                        className="px-2.5 py-2 text-center ltr-num text-[11px] font-bold text-blue-800"
                      >
                        {targetRow.cells[ed.col_key] || '—'}
                      </td>
                    ))}
                    <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold text-emerald-700">
                      {stats ? (stats.avg_up >= 0 ? `+${stats.avg_up}` : stats.avg_up) : '—'}
                    </td>
                    <td className="px-2.5 py-2 text-center ltr-num text-[12px] font-bold text-red-600">
                      {stats ? stats.avg_down : '—'}
                    </td>
                  </tr>
                  <tr>
                    <td colSpan={17 + extraDropdowns.length} className="p-0">
                      <div className="h-0.5 bg-amber-200" />
                    </td>
                  </tr>
                </>
              )}

              {/* Historical Filtered Rows */}
              {(data?.rows || []).length === 0 ? (
                <tr>
                  <td
                    colSpan={17 + extraDropdowns.length}
                    className="py-8 text-center text-slate-400 text-xs"
                  >
                    هیچ ردیفی یافت نشد.
                  </td>
                </tr>
              ) : (
                (data?.rows || []).map((row) => {
                  const isChecked = Boolean(checkedRows[row.row_order]);
                  return (
                    <tr
                      key={row.row_order}
                      className="border-b border-slate-100 hover:bg-slate-50/90 transition-colors"
                    >
                      <td className="px-2 py-2 text-center">
                        <input
                          type="checkbox"
                          checked={isChecked}
                          onChange={() =>
                            setCheckedRows((prev) => ({
                              ...prev,
                              [row.row_order]: !prev[row.row_order],
                            }))
                          }
                          className="h-3.5 w-3.5 rounded border-slate-300 accent-blue-600 cursor-pointer"
                        />
                      </td>
                      <td className="px-2 py-2 text-center text-slate-400 text-[11px] ltr-num">
                        {row.row_order}
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[12px] whitespace-nowrap text-slate-800 font-medium">
                        <button
                          type="button"
                          onClick={() => onChangeTargetDate(row.date)}
                          className="hover:text-blue-600 hover:underline"
                          title="انتخاب به عنوان روز هدف"
                        >
                          {row.date_raw || row.date}
                        </button>
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[11px] text-slate-500 whitespace-nowrap">
                        {row.day}
                      </td>
                      <td className="px-2.5 py-2 ltr-num text-[12px] text-slate-600 whitespace-nowrap">
                        {formatPrice(row.price)}
                      </td>
                      <td className="px-2.5 py-2 text-center">
                        <ResultBadge dir={row.actual_dir} />
                      </td>
                      {row.prim.map((v, idx) => (
                        <td key={`rp-${idx}`} className="px-2 py-2 text-center">
                          <ElementCell value={v} />
                        </td>
                      ))}
                      {row.final.map((v, idx) => (
                        <td key={`rf-${idx}`} className="px-2 py-2 text-center">
                          <ElementCell value={v} />
                        </td>
                      ))}
                      <td className="px-2.5 py-2 text-center ltr-num text-[12px] tracking-widest text-violet-700">
                        {row.geo_fig || '—'}
                      </td>
                      {extraDropdowns.map((ed) => (
                        <td
                          key={`re-${ed.col_key}`}
                          className="px-2.5 py-2 text-center ltr-num text-[11px] text-slate-700"
                        >
                          {row.cells[ed.col_key] || '—'}
                        </td>
                      ))}
                      <td className="px-2.5 py-2 text-center text-slate-300 text-[11px] ltr-num">
                        {row.actual_dir === 'UP' && row.price_change !== null
                          ? `+${row.price_change.toFixed(1)}`
                          : ''}
                      </td>
                      <td className="px-2.5 py-2 text-center text-slate-300 text-[11px] ltr-num">
                        {row.actual_dir === 'DOWN' && row.price_change !== null
                          ? row.price_change.toFixed(1)
                          : ''}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        ) : (
          /* All 94 Columns (A..CP) Full Excel View */
          <table className="w-full text-right text-xs border-collapse" dir="rtl">
            <thead className="sticky top-0 z-10 bg-slate-100 border-b border-slate-200 text-slate-600 ltr-num text-[10px] font-semibold">
              <tr>
                <th className="px-2 py-2 text-center border-l border-slate-200">#</th>
                {allColumns.map((col) => (
                  <th
                    key={col.col_key}
                    className="px-2.5 py-2 whitespace-nowrap border-l border-slate-200"
                  >
                    <span className="text-blue-600 font-bold mr-1">{col.excel_letter}</span>
                    {col.name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {targetRow && (
                <tr className="bg-amber-50 border-b-2 border-amber-200 font-semibold">
                  <td className="px-2 py-1.5 text-center border-l border-amber-200">
                    <span className="bg-amber-200 text-amber-900 text-[10px] font-bold px-1.5 py-0.5 rounded ltr-num">
                      TARGET
                    </span>
                  </td>
                  {allColumns.map((col) => (
                    <td
                      key={`t94-${col.col_key}`}
                      className="px-2.5 py-1.5 whitespace-nowrap ltr-num text-[11px] border-l border-amber-100"
                    >
                      {targetRow.cells[col.col_key] || ''}
                    </td>
                  ))}
                </tr>
              )}
              {(data?.rows || []).map((row) => (
                <tr key={row.row_order} className="border-b border-slate-100 hover:bg-slate-50">
                  <td className="px-2 py-1.5 text-center text-slate-400 ltr-num text-[11px] border-l border-slate-100">
                    {row.row_order}
                  </td>
                  {allColumns.map((col) => (
                    <td
                      key={`r94-${row.row_order}-${col.col_key}`}
                      className="px-2.5 py-1.5 whitespace-nowrap ltr-num text-[11px] text-slate-700 border-l border-slate-100"
                    >
                      {col.col_key === 'Actual_Dir' ? (
                        <ResultBadge dir={row.actual_dir} />
                      ) : (
                        row.cells[col.col_key] || ''
                      )}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* 4. Bottom Copy & Pagination Bar (matching reference footer) */}
      {data?.pagination && (
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 pb-4">
          <button
            type="button"
            disabled={checkedList.length === 0}
            onClick={handleCopyChecked}
            className="h-8 px-3 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-slate-700 text-xs font-medium flex items-center gap-1.5 shadow-sm disabled:opacity-50 disabled:cursor-not-allowed"
          >
            <Copy className="h-3.5 w-3.5 text-slate-500" />
            <span>کپی تیک‌خورده‌ها ({checkedList.length})</span>
          </button>

          <div className="flex items-center gap-2">
            <span className="text-xs text-slate-500 ltr-num">
              {data.pagination.from_row}–{data.pagination.to_row} از{' '}
              {data.pagination.total_rows.toLocaleString()}
            </span>
            <button
              type="button"
              disabled={page <= 1}
              onClick={() => onChangePage(page - 1)}
              className="h-8 px-3 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 disabled:opacity-45"
            >
              قبلی
            </button>
            <span className="text-xs ltr-num w-14 text-center text-slate-600 font-semibold">
              {data.pagination.page} / {data.pagination.total_pages}
            </span>
            <button
              type="button"
              disabled={page >= data.pagination.total_pages}
              onClick={() => onChangePage(page + 1)}
              className="h-8 px-3 rounded-md border border-slate-300 bg-white hover:bg-slate-50 text-xs font-medium text-slate-700 disabled:opacity-45"
            >
              بعدی
            </button>
          </div>
        </div>
      )}
    </div>
  );
};

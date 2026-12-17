import React from 'react';
import {
  ArrowDownUp,
  ChevronLeft,
  ChevronRight,
  Columns,
  Download,
  Search,
  Table2,
} from 'lucide-react';
import { ColumnMeta, FilterStep, WorkbenchQueryResponse } from '../types';

interface Props {
  columns: ColumnMeta[];
  keyGridColumns: string[];
  activeFilters: FilterStep[];
  grid: WorkbenchQueryResponse['grid'] | null;
  fullColumns: boolean;
  onToggleFullColumns: () => void;
  includePending: boolean;
  onToggleIncludePending: () => void;
  searchText: string;
  onChangeSearchText: (v: string) => void;
  sortBy: string;
  sortDir: 'ASC' | 'DESC';
  onChangeSort: (colKey: string) => void;
  onChangePage: (page: number) => void;
  onSelectTargetDate: (d: string) => void;
  targetDate: string;
  onDownloadXlsx: () => void;
  isDownloading: boolean;
}

export const FilteredGridSection: React.FC<Props> = ({
  columns,
  keyGridColumns,
  activeFilters,
  grid,
  fullColumns,
  onToggleFullColumns,
  includePending,
  onToggleIncludePending,
  searchText,
  onChangeSearchText,
  sortBy,
  sortDir,
  onChangeSort,
  onChangePage,
  onSelectTargetDate,
  targetDate,
  onDownloadXlsx,
  isDownloading,
}) => {
  const activeColKeys = new Set(activeFilters.map((f) => f.col_key));
  const visibleColumns = fullColumns
    ? columns
    : columns.filter((c) => keyGridColumns.includes(c.col_key) || activeColKeys.has(c.col_key));

  return (
    <section
      id="filtered-database-excel-grid"
      className="bg-obsidian-900 border border-slate-800/90 rounded-2xl p-4 shadow-md space-y-3"
    >
      {/* Header Controls */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Table2 className="w-4 h-4 text-amber-400" />
          <h2 className="text-sm sm:text-base font-extrabold text-slate-100">
            جدول ردیف‌های فیلترشده دیتابیس (Excel Grid)
          </h2>
          {grid && (
            <span className="px-2.5 py-0.5 rounded-full bg-obsidian-800 border border-slate-700 text-xs font-bold text-amber-300 ltr-code">
              {grid.total_rows.toLocaleString()} Rows
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative min-w-[200px]">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute right-3 top-1/2 -translate-y-1/2" />
            <input
              type="text"
              value={searchText}
              onChange={(e) => onChangeSearchText(e.target.value)}
              placeholder="جستجو در ردیف‌ها (تاریخ، رمل، فاز...)"
              className="w-full pr-8 pl-3 py-1.5 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
            />
          </div>

          <button
            type="button"
            onClick={onToggleIncludePending}
            className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition ${
              includePending
                ? 'bg-sky-500/15 border-sky-500/40 text-sky-300'
                : 'bg-obsidian-850 border-slate-700 text-slate-400'
            }`}
          >
            نمایش ردیف‌های PENDING
          </button>

          <button
            id="toggle-all-94-cols-btn"
            type="button"
            onClick={onToggleFullColumns}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold border flex items-center gap-1.5 transition ${
              fullColumns
                ? 'bg-amber-500/20 border-amber-400 text-amber-300'
                : 'bg-obsidian-850 border-slate-700 text-slate-200 hover:bg-obsidian-800'
            }`}
          >
            <Columns className="w-3.5 h-3.5" />
            <span>
              {fullColumns ? 'همه ۹۴ ستون فعال (A..CP)' : `ستون‌های کلیدی (${visibleColumns.length} از ۹۴)`}
            </span>
          </button>

          <button
            id="download-xlsx-btn"
            type="button"
            onClick={onDownloadXlsx}
            disabled={isDownloading}
            className="px-3.5 py-1.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-extrabold text-xs flex items-center gap-1.5 transition shadow-sm disabled:opacity-50"
          >
            <Download className="w-3.5 h-3.5" />
            <span>{isDownloading ? 'در حال تولید اکسل...' : '📥 دانلود خروجی فیلتر فعلی (.xlsx · ۳ شیت)'}</span>
          </button>
        </div>
      </div>

      {/* Dense Scrollable Excel Grid */}
      <div className="max-h-[540px] overflow-auto border border-slate-800 rounded-xl bg-obsidian-950/60">
        <table className="w-full text-xs text-right border-collapse">
          <thead className="bg-obsidian-950 text-slate-300 sticky top-0 z-10 border-b border-slate-800 shadow-sm">
            <tr>
              <th className="py-2 px-2.5 text-center border-l border-slate-800/80 ltr-code text-[10px] text-slate-400">
                #
              </th>
              {visibleColumns.map((col) => {
                const isSorted = sortBy === col.col_key;
                const isFilteredCol = activeColKeys.has(col.col_key);
                return (
                  <th
                    key={col.col_key}
                    onClick={() => onChangeSort(col.col_key)}
                    className={`py-2 px-2.5 border-l border-slate-800/70 whitespace-nowrap cursor-pointer select-none hover:bg-obsidian-850 transition ${
                      isFilteredCol ? 'bg-amber-500/15 text-amber-300' : ''
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <span className="px-1 py-0.2 rounded bg-slate-800/90 text-amber-300 text-[10px] font-extrabold ltr-code">
                        {col.excel_letter}
                      </span>
                      <span className="font-bold ltr-code">{col.name}</span>
                      <ArrowDownUp
                        className={`w-3 h-3 ${
                          isSorted ? 'text-amber-400 opacity-100' : 'text-slate-600 opacity-50'
                        }`}
                      />
                      {isSorted && (
                        <span className="text-[9px] text-amber-400 ltr-code">{sortDir}</span>
                      )}
                    </div>
                  </th>
                );
              })}
            </tr>
          </thead>

          <tbody className="divide-y divide-slate-800/60">
            {(grid?.rows || []).map((row) => {
              const isTarget = row.norm_date && row.norm_date === targetDate;
              const dir = row.actual_dir;
              return (
                <tr
                  key={row.row_order}
                  className={`transition ${
                    isTarget
                      ? 'bg-amber-500/15 hover:bg-amber-500/25'
                      : 'hover:bg-obsidian-850/75'
                  }`}
                >
                  <td className="py-1.5 px-2.5 text-center border-l border-slate-800/50 text-slate-500 ltr-code text-[11px]">
                    {row.row_order}
                  </td>

                  {visibleColumns.map((col) => {
                    const val = row.cells[col.col_key] ?? '';
                    const isDirCol = col.col_key === 'Actual_Dir';
                    const isDateCol = col.col_key === 'Date';
                    const isPriceChg = col.col_key === 'Price_Change' || col.col_key === 'Return_Pct';

                    return (
                      <td
                        key={col.col_key}
                        className="py-1.5 px-2.5 border-l border-slate-800/40 whitespace-nowrap ltr-code text-[11px]"
                      >
                        {isDateCol && val ? (
                          <button
                            type="button"
                            onClick={() => onSelectTargetDate(val)}
                            className={`font-bold underline-offset-2 hover:underline ${
                              isTarget ? 'text-amber-300' : 'text-sky-300'
                            }`}
                            title="انتخاب به عنوان تاریخ هدف"
                          >
                            {val}
                          </button>
                        ) : isDirCol ? (
                          <span
                            className={`px-2 py-0.5 rounded font-extrabold text-[10px] ${
                              dir === 'UP'
                                ? 'bg-emerald-500/20 text-emerald-300'
                                : dir === 'DOWN'
                                ? 'bg-rose-500/20 text-rose-300'
                                : dir === 'PENDING'
                                ? 'bg-sky-500/20 text-sky-300'
                                : 'text-slate-500'
                            }`}
                          >
                            {val || '—'}
                          </span>
                        ) : isPriceChg ? (
                          <span
                            className={`font-bold ${
                              val.startsWith('-')
                                ? 'text-rose-300'
                                : val && val !== '0' && val !== 'N/A'
                                ? 'text-emerald-300'
                                : 'text-slate-400'
                            }`}
                          >
                            {val}
                          </span>
                        ) : (
                          <span className="text-slate-200">{val}</span>
                        )}
                      </td>
                    );
                  })}
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {/* Pagination Footer */}
      {grid && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400 pt-1">
          <span>
            صفحه <strong className="text-slate-200 ltr-code">{grid.page}</strong> از{' '}
            <strong className="text-slate-200 ltr-code">{grid.total_pages}</strong> (کل ردیف‌های منطبق:{' '}
            <strong className="text-amber-300 ltr-code">{grid.total_rows.toLocaleString()}</strong>)
          </span>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              disabled={grid.page <= 1}
              onClick={() => onChangePage(grid.page - 1)}
              className="px-2.5 py-1 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-slate-700 text-slate-200 disabled:opacity-35 flex items-center gap-1"
            >
              <ChevronRight className="w-3.5 h-3.5" />
              <span>قبلی</span>
            </button>
            <button
              type="button"
              disabled={grid.page >= grid.total_pages}
              onClick={() => onChangePage(grid.page + 1)}
              className="px-2.5 py-1 rounded-lg bg-obsidian-850 hover:bg-obsidian-800 border border-slate-700 text-slate-200 disabled:opacity-35 flex items-center gap-1"
            >
              <span>بعدی</span>
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      )}
    </section>
  );
};

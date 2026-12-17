import React, { useMemo, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Crosshair,
  Layers,
  RotateCcw,
  Search,
  SlidersHorizontal,
} from 'lucide-react';
import { ColumnMeta, FilterStep } from '../types';

interface Props {
  columns: ColumnMeta[];
  filters: FilterStep[];
  onUpsertFilter: (step: Omit<FilterStep, 'id'>) => void;
  onRemoveColumnFilter: (colKey: string) => void;
}

const DRAWER_META: Array<{ id: number; title: string; badge: string }> = [
  { id: 1, title: 'کشوی ۱ · شیت اول Narrow Daily، عناصر پایه و شکل رمل', badge: 'A – S · 19 Cols' },
  { id: 2, title: 'کشوی ۲ · تقویم و حاکمان ساعت ۱۷:۰۰ نیویورک', badge: 'T – AB · 9 Cols' },
  { id: 3, title: 'کشوی ۳ · امتیاز عناصر غالب و قفل قطبیت ۵×۵', badge: 'AC – AQ · 15 Cols' },
  { id: 4, title: 'کشوی ۴ · فاز سه‌کاناله B/C/D و اسپرد دلار/طلا', badge: 'AR – AZ · 9 Cols' },
  { id: 5, title: 'کشوی ۵ · ماتریس برهم‌کنش ۴حالته و زوایای سخت/نرم', badge: 'BA – BQ · 17 Cols' },
  { id: 6, title: 'کشوی ۶ · سیارات سریع/بیرونی، قدرت نجومی و خروجی تسویه', badge: 'BR – CP · 25 Cols' },
];

const ColumnFilterCard: React.FC<{
  col: ColumnMeta;
  activeStep?: FilterStep;
  onUpsertFilter: (step: Omit<FilterStep, 'id'>) => void;
  onRemoveColumnFilter: (colKey: string) => void;
}> = ({ col, activeStep, onUpsertFilter, onRemoveColumnFilter }) => {
  const [optSearch, setOptSearch] = useState('');
  const [localMin, setLocalMin] = useState<string>(
    activeStep?.min !== undefined && activeStep?.min !== null ? String(activeStep.min) : ''
  );
  const [localMax, setLocalMax] = useState<string>(
    activeStep?.max !== undefined && activeStep?.max !== null ? String(activeStep.max) : ''
  );

  // Sync local min/max when activeStep resets externally
  React.useEffect(() => {
    setLocalMin(
      activeStep?.min !== undefined && activeStep?.min !== null ? String(activeStep.min) : ''
    );
    setLocalMax(
      activeStep?.max !== undefined && activeStep?.max !== null ? String(activeStep.max) : ''
    );
  }, [activeStep?.min, activeStep?.max, activeStep?.col_key]);

  const selectedValues = activeStep?.values || [];
  const isNegated = Boolean(activeStep?.negate);
  const hasActive = Boolean(
    activeStep &&
      (selectedValues.length > 0 ||
        (activeStep.min !== null && activeStep.min !== undefined && String(activeStep.min) !== '') ||
        (activeStep.max !== null && activeStep.max !== undefined && String(activeStep.max) !== ''))
  );

  const targetVal = col.target_value ?? '';
  const isLockedToTarget =
    hasActive &&
    !isNegated &&
    ((col.options.length > 0 && selectedValues.length === 1 && selectedValues[0] === targetVal) ||
      (col.options.length === 0 &&
        String(activeStep?.min ?? '') === targetVal &&
        String(activeStep?.max ?? '') === targetVal));

  const handleLockToTarget = () => {
    if (!targetVal || targetVal === 'N/A') return;
    if (isLockedToTarget) {
      onRemoveColumnFilter(col.col_key);
      return;
    }
    if (col.kind === 'categorical' || col.kind === 'discrete_numeric') {
      onUpsertFilter({
        col_key: col.col_key,
        mode: 'categorical',
        values: [targetVal],
        min: null,
        max: null,
        negate: false,
        enabled: true,
      });
    } else if (col.has_numeric || col.kind === 'date') {
      const cleaned = targetVal.replace(/[$,%+]/g, '').trim();
      onUpsertFilter({
        col_key: col.col_key,
        mode: 'range',
        values: [],
        min: cleaned,
        max: cleaned,
        negate: false,
        enabled: true,
      });
    }
  };

  const handleToggleOption = (val: string) => {
    const exists = selectedValues.includes(val);
    const nextVals = exists
      ? selectedValues.filter((v) => v !== val)
      : [...selectedValues, val];
    if (
      nextVals.length === 0 &&
      (localMin.trim() === '') &&
      (localMax.trim() === '')
    ) {
      onRemoveColumnFilter(col.col_key);
      return;
    }
    onUpsertFilter({
      col_key: col.col_key,
      mode: 'categorical',
      values: nextVals,
      min: localMin.trim() !== '' ? localMin.trim() : null,
      max: localMax.trim() !== '' ? localMax.trim() : null,
      negate: isNegated,
      enabled: activeStep?.enabled ?? true,
    });
  };

  const handleApplyRange = (nextMin: string, nextMax: string) => {
    if (nextMin.trim() === '' && nextMax.trim() === '' && selectedValues.length === 0) {
      onRemoveColumnFilter(col.col_key);
      return;
    }
    onUpsertFilter({
      col_key: col.col_key,
      mode: selectedValues.length > 0 ? 'categorical' : 'range',
      values: selectedValues,
      min: nextMin.trim() !== '' ? nextMin.trim() : null,
      max: nextMax.trim() !== '' ? nextMax.trim() : null,
      negate: isNegated,
      enabled: activeStep?.enabled ?? true,
    });
  };

  const handleToggleNegate = () => {
    if (!hasActive) return;
    onUpsertFilter({
      col_key: col.col_key,
      mode: activeStep?.mode || 'categorical',
      values: selectedValues,
      min: activeStep?.min ?? null,
      max: activeStep?.max ?? null,
      negate: !isNegated,
      enabled: activeStep?.enabled ?? true,
    });
  };

  const filteredOptions = useMemo(() => {
    if (!optSearch.trim()) return col.options;
    const q = optSearch.trim().toLowerCase();
    return col.options.filter((o) => o.value.toLowerCase().includes(q));
  }, [col.options, optSearch]);

  if (col.kind === 'blank') {
    return (
      <div className="rounded-xl p-2.5 bg-obsidian-950/40 border border-slate-800/50 flex items-center justify-between opacity-65">
        <div className="flex items-center gap-2">
          <span className="px-1.5 py-0.5 rounded bg-slate-800 text-slate-400 text-[11px] font-bold ltr-code">
            {col.excel_letter}
          </span>
          <span className="text-xs font-mono text-slate-400">{col.name}</span>
        </div>
        <span className="text-[10px] text-slate-500">ستون جداکننده شیت</span>
      </div>
    );
  }

  return (
    <div
      className={`rounded-xl p-3 border transition flex flex-col justify-between gap-2.5 ${
        hasActive
          ? isNegated
            ? 'bg-rose-950/20 border-rose-500/50 shadow-sm'
            : 'bg-amber-500/10 border-amber-500/50 shadow-sm'
          : col.is_outcome
          ? 'bg-obsidian-950/80 border-slate-800/90'
          : 'bg-obsidian-950/90 border-slate-800 hover:border-slate-700'
      }`}
    >
      {/* Top Row: Excel Letter + Column Name + Target Badge + [= Target] */}
      <div className="space-y-1.5">
        <div className="flex items-start justify-between gap-1.5">
          <div className="flex items-center gap-1.5 min-w-0">
            <span className="px-1.5 py-0.5 rounded bg-amber-500/20 border border-amber-500/35 text-amber-300 text-[11px] font-extrabold ltr-code shrink-0">
              {col.excel_letter}
            </span>
            <div className="min-w-0">
              <div className="text-xs font-extrabold text-slate-100 truncate ltr-code" title={col.name}>
                {col.name}
              </div>
              <div className="text-[10px] text-slate-400 truncate">{col.persian_label}</div>
            </div>
          </div>

          {col.is_outcome && (
            <span className="text-[9px] px-1.5 py-0.5 rounded bg-rose-500/15 text-rose-300 border border-rose-500/30 shrink-0">
              خروجی تسویه
            </span>
          )}
        </div>

        {/* Target Badge & [= روز هدف] + NOT + Reset */}
        <div className="flex flex-wrap items-center justify-between gap-1.5 pt-1 border-t border-slate-800/70">
          <div className="flex items-center gap-1 text-[10px]">
            <span className="text-slate-400">روز هدف:</span>
            <span className="px-1.5 py-0.5 rounded bg-obsidian-800 border border-slate-700 text-sky-300 font-bold ltr-code max-w-[110px] truncate">
              {targetVal || '—'}
            </span>
          </div>

          <div className="flex items-center gap-1">
            {targetVal && targetVal !== 'N/A' && (
              <button
                type="button"
                onClick={handleLockToTarget}
                className={`px-2 py-0.5 rounded-md text-[10px] font-bold border transition flex items-center gap-1 ${
                  isLockedToTarget
                    ? 'bg-amber-500 text-slate-950 border-amber-400'
                    : 'bg-obsidian-800 hover:bg-obsidian-700 text-amber-300 border-amber-500/30'
                }`}
                title="قفل سریع فیلتر روی مقدار واقعی روز هدف"
              >
                <Crosshair className="w-2.5 h-2.5" />
                <span>= روز هدف</span>
              </button>
            )}

            {hasActive && (
              <>
                <button
                  type="button"
                  onClick={handleToggleNegate}
                  className={`px-1.5 py-0.5 rounded-md text-[10px] font-extrabold ltr-code border transition ${
                    isNegated
                      ? 'bg-rose-500 text-white border-rose-400'
                      : 'bg-obsidian-800 text-slate-300 border-slate-700 hover:text-rose-300'
                  }`}
                  title="حالت معکوس (NOT)"
                >
                  NOT
                </button>
                <button
                  type="button"
                  onClick={() => onRemoveColumnFilter(col.col_key)}
                  className="p-0.5 rounded hover:bg-slate-800 text-slate-400 hover:text-rose-300"
                  title="پاک کردن فیلتر این ستون"
                >
                  <RotateCcw className="w-3 h-3" />
                </button>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Filter Body: Checkboxes (for categorical / discrete_numeric) and/or Range Min-Max */}
      <div className="space-y-2">
        {col.options.length > 0 && (
          <div className="space-y-1.5">
            {col.options.length > 8 && (
              <input
                type="text"
                value={optSearch}
                onChange={(e) => setOptSearch(e.target.value)}
                placeholder="جستجوی مقدار..."
                className="w-full px-2 py-1 rounded-lg bg-obsidian-900 border border-slate-800 text-[11px] text-slate-200 focus:outline-none focus:border-amber-500/50"
              />
            )}
            <div className="max-h-36 overflow-y-auto pr-0.5 grid grid-cols-2 gap-1">
              {filteredOptions.map((opt) => {
                const checked = selectedValues.includes(opt.value);
                const isTargetOpt = opt.value === targetVal;
                return (
                  <label
                    key={opt.value}
                    className={`flex items-center justify-between gap-1 px-2 py-1 rounded-lg text-[11px] cursor-pointer border transition select-none ${
                      checked
                        ? isNegated
                          ? 'bg-rose-500/25 border-rose-400 text-rose-100 font-bold'
                          : 'bg-amber-500/25 border-amber-400 text-amber-100 font-bold'
                        : isTargetOpt
                        ? 'bg-sky-500/10 border-sky-500/30 text-slate-200 hover:bg-obsidian-800'
                        : 'bg-obsidian-900/90 border-slate-800/90 text-slate-300 hover:bg-obsidian-800'
                    }`}
                  >
                    <div className="flex items-center gap-1.5 min-w-0">
                      <input
                        type="checkbox"
                        checked={checked}
                        onChange={() => handleToggleOption(opt.value)}
                        className="accent-amber-500 rounded cursor-pointer shrink-0"
                      />
                      <span className="ltr-code truncate" title={opt.value}>
                        {opt.value}
                      </span>
                    </div>
                    <span className="text-[9px] text-slate-400 ltr-code shrink-0">
                      {opt.count}
                    </span>
                  </label>
                );
              })}
            </div>
          </div>
        )}

        {(col.has_numeric || col.kind === 'date') && (
          <div className="flex items-center gap-1.5 pt-0.5">
            <input
              type={col.kind === 'date' ? 'date' : 'number'}
              step="any"
              value={localMin}
              onChange={(e) => setLocalMin(e.target.value)}
              onBlur={() => handleApplyRange(localMin, localMax)}
              onKeyDown={(e) => e.key === 'Enter' && handleApplyRange(localMin, localMax)}
              placeholder={col.min_val !== null ? `Min (${col.min_val})` : 'Min'}
              className="w-1/2 px-2 py-1 rounded-lg bg-obsidian-900 border border-slate-800 text-[11px] text-slate-100 ltr-code focus:outline-none focus:border-amber-500/60"
            />
            <input
              type={col.kind === 'date' ? 'date' : 'number'}
              step="any"
              value={localMax}
              onChange={(e) => setLocalMax(e.target.value)}
              onBlur={() => handleApplyRange(localMin, localMax)}
              onKeyDown={(e) => e.key === 'Enter' && handleApplyRange(localMin, localMax)}
              placeholder={col.max_val !== null ? `Max (${col.max_val})` : 'Max'}
              className="w-1/2 px-2 py-1 rounded-lg bg-obsidian-900 border border-slate-800 text-[11px] text-slate-100 ltr-code focus:outline-none focus:border-amber-500/60"
            />
          </div>
        )}
      </div>
    </div>
  );
};

export const ManualWorkbench: React.FC<Props> = ({
  columns,
  filters,
  onUpsertFilter,
  onRemoveColumnFilter,
}) => {
  const [openDrawers, setOpenDrawers] = useState<Record<number, boolean>>({
    1: true,
    2: false,
    3: false,
    4: false,
    5: false,
    6: false,
  });
  const [searchCol, setSearchCol] = useState('');
  const [onlyActiveCols, setOnlyActiveCols] = useState(false);

  const filterByColKey = useMemo(() => {
    const map: Record<string, FilterStep> = {};
    for (const f of filters) {
      map[f.col_key] = f;
    }
    return map;
  }, [filters]);

  const filteredColumns = useMemo(() => {
    const q = searchCol.trim().toLowerCase();
    return columns.filter((c) => {
      if (onlyActiveCols && !filterByColKey[c.col_key]) return false;
      if (!q) return true;
      return (
        c.name.toLowerCase().includes(q) ||
        c.excel_letter.toLowerCase() === q ||
        c.persian_label.toLowerCase().includes(q) ||
        c.target_value.toLowerCase().includes(q)
      );
    });
  }, [columns, searchCol, onlyActiveCols, filterByColKey]);

  const toggleAllDrawers = (open: boolean) => {
    setOpenDrawers({ 1: open, 2: open, 3: open, 4: open, 5: open, 6: open });
  };

  return (
    <section
      id="manual-94col-workbench"
      className="bg-obsidian-900 border border-slate-800/90 rounded-2xl p-4 shadow-md space-y-3"
    >
      {/* Workbench Header + Quick Search */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <SlidersHorizontal className="w-4 h-4 text-amber-400" />
          <h2 className="text-sm sm:text-base font-extrabold text-slate-100">
            میز کار فیلتر دستی ۹۴ ستونی (A تا CP · ۶ کشوی ماژولار)
          </h2>
        </div>

        <div className="flex flex-wrap items-center gap-2 flex-1 max-w-2xl justify-end">
          <div className="relative flex-1 min-w-[220px]">
            <Search className="w-3.5 h-3.5 text-slate-400 absolute right-3 top-1/2 -translate-y-1/2" />
            <input
              id="column-quick-search"
              type="text"
              value={searchCol}
              onChange={(e) => setSearchCol(e.target.value)}
              placeholder="جستجوی ستون (مثلاً GEO-FIG، S، BCD_Phase، AX، قطبیت...)"
              className="w-full pr-8 pl-3 py-1.5 rounded-xl bg-obsidian-950 border border-slate-700/90 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
            />
          </div>

          <button
            type="button"
            onClick={() => setOnlyActiveCols((v) => !v)}
            className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition ${
              onlyActiveCols
                ? 'bg-amber-500/20 border-amber-400 text-amber-300'
                : 'bg-obsidian-850 border-slate-700 text-slate-300 hover:text-slate-100'
            }`}
          >
            فقط فیلترهای فعال ({filters.length})
          </button>

          <button
            type="button"
            onClick={() => toggleAllDrawers(true)}
            className="px-2.5 py-1.5 rounded-xl text-xs bg-obsidian-850 hover:bg-obsidian-800 border border-slate-700 text-slate-300"
          >
            باز کردن همه
          </button>
          <button
            type="button"
            onClick={() => toggleAllDrawers(false)}
            className="px-2.5 py-1.5 rounded-xl text-xs bg-obsidian-850 hover:bg-obsidian-800 border border-slate-700 text-slate-300"
          >
            بستن همه
          </button>
        </div>
      </div>

      {/* 6 Modular Collapsible Drawers */}
      <div className="space-y-2.5">
        {DRAWER_META.map((drawer) => {
          const colsInDrawer = filteredColumns.filter((c) => c.drawer_id === drawer.id);
          if ((searchCol.trim() || onlyActiveCols) && colsInDrawer.length === 0) {
            return null;
          }
          const activeInDrawer = colsInDrawer.filter((c) => Boolean(filterByColKey[c.col_key])).length;
          const isOpen =
            Boolean(searchCol.trim()) || onlyActiveCols || Boolean(openDrawers[drawer.id]);

          return (
            <div
              key={drawer.id}
              className="border border-slate-800/90 rounded-xl overflow-hidden bg-obsidian-850/60"
            >
              <button
                type="button"
                onClick={() =>
                  setOpenDrawers((prev) => ({ ...prev, [drawer.id]: !prev[drawer.id] }))
                }
                className="w-full px-3.5 py-2.5 flex items-center justify-between bg-obsidian-850 hover:bg-obsidian-800/90 transition text-right"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Layers className="w-4 h-4 text-amber-400" />
                  <span className="text-xs sm:text-sm font-bold text-slate-100">
                    {drawer.title}
                  </span>
                  <span className="px-2 py-0.5 rounded-md bg-obsidian-950 border border-slate-800 text-[10px] text-slate-400 ltr-code">
                    {drawer.badge}
                  </span>
                  {activeInDrawer > 0 && (
                    <span className="px-2 py-0.5 rounded-full bg-amber-500 text-slate-950 text-[10px] font-extrabold">
                      {activeInDrawer} فیلتر فعال
                    </span>
                  )}
                </div>
                {isOpen ? (
                  <ChevronUp className="w-4 h-4 text-slate-400" />
                ) : (
                  <ChevronDown className="w-4 h-4 text-slate-400" />
                )}
              </button>

              {isOpen && (
                <div className="p-3 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4 gap-2.5 border-t border-slate-800/80">
                  {colsInDrawer.map((col) => (
                    <ColumnFilterCard
                      key={col.col_key}
                      col={col}
                      activeStep={filterByColKey[col.col_key]}
                      onUpsertFilter={onUpsertFilter}
                      onRemoveColumnFilter={onRemoveColumnFilter}
                    />
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </section>
  );
};

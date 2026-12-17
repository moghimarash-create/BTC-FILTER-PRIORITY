import React, { useRef } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Database,
  FastForward,
  FolderUp,
  RefreshCw,
  Settings,
  ShieldCheck,
  Star,
} from 'lucide-react';
import { DatasetAudit, DatasetProfile } from '../types';

interface Props {
  activeProfile: DatasetProfile | null;
  profiles: DatasetProfile[];
  audit: DatasetAudit | null;
  targetDate: string;
  onChangeTargetDate: (d: string) => void;
  walkForward: boolean;
  onToggleWalkForward: () => void;
  dailyOnly: boolean;
  onToggleDailyOnly: () => void;
  onSync: () => void;
  isSyncing: boolean;
  onUploadFile: (f: File) => void;
  isUploading: boolean;
  onOpenSettings: () => void;
  onSwitchProfile: (id: string) => void;
  filterSqlMs: number;
}

export const TopStickyBar: React.FC<Props> = ({
  activeProfile,
  profiles,
  audit,
  targetDate,
  onChangeTargetDate,
  walkForward,
  onToggleWalkForward,
  dailyOnly,
  onToggleDailyOnly,
  onSync,
  isSyncing,
  onUploadFile,
  isUploading,
  onOpenSettings,
  onSwitchProfile,
  filterSqlMs,
}) => {
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const dates = audit?.dates || [];
  const currentIdx = dates.findIndex((d) => d.date === targetDate);

  const handlePrevDay = () => {
    if (currentIdx > 0) {
      onChangeTargetDate(dates[currentIdx - 1].date);
    } else if (dates.length > 0 && currentIdx === -1) {
      onChangeTargetDate(dates[dates.length - 1].date);
    }
  };

  const handleNextDay = () => {
    if (currentIdx >= 0 && currentIdx < dates.length - 1) {
      onChangeTargetDate(dates[currentIdx + 1].date);
    }
  };

  const handleLastSettled = () => {
    if (audit?.last_settled_date) {
      onChangeTargetDate(audit.last_settled_date);
    }
  };

  const handleFirstPending = () => {
    if (audit?.first_pending_date) {
      onChangeTargetDate(audit.first_pending_date);
    }
  };

  const currentDateInfo = currentIdx >= 0 ? dates[currentIdx] : null;

  return (
    <header
      id="top-sticky-audit-bar"
      className="sticky top-0 z-40 bg-obsidian-900/95 backdrop-blur-md border-b border-slate-800/90 shadow-lg"
    >
      <div className="max-w-[1720px] mx-auto px-3 sm:px-5 py-2.5 flex flex-col gap-2">
        {/* Row 1: Brand + Dataset Switcher + Health Audit + Sync/Upload/Settings */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="flex items-center gap-2 bg-obsidian-800/90 border border-amber-500/30 rounded-xl px-3 py-1.5">
              <span className="w-2.5 h-2.5 rounded-full bg-emerald-400 shadow-[0_0_8px_rgba(52,211,153,0.75)]" />
              <h1 className="text-sm sm:text-base font-extrabold tracking-tight text-amber-400 ltr-code">
                GOLD-FILTER-PRIORITY
              </h1>
              <span className="hidden md:inline text-[11px] text-slate-400 border-r border-slate-700 pr-2">
                ۱۰۰٪ دیتابیس‌محور · ۹۴ ستون
              </span>
            </div>

            {/* Dataset Switcher Select */}
            <div className="flex items-center gap-1.5 bg-obsidian-850 border border-slate-700/80 rounded-xl px-2.5 py-1">
              <Database className="w-3.5 h-3.5 text-amber-400 shrink-0" />
              <select
                id="profile-switcher-select"
                value={activeProfile?.id || 'gold'}
                onChange={(e) => onSwitchProfile(e.target.value)}
                className="bg-transparent text-xs font-bold text-slate-100 focus:outline-none cursor-pointer ltr-code"
              >
                {profiles.map((p) => (
                  <option key={p.id} value={p.id} className="bg-obsidian-900 text-slate-100">
                    {p.name}
                  </option>
                ))}
              </select>
            </div>

            {/* Database Health Audit Badges */}
            {audit && (
              <div className="hidden xl:flex items-center gap-1.5 text-[11px] bg-obsidian-950/80 border border-slate-800 rounded-xl px-3 py-1 text-slate-300">
                <span>
                  کل: <strong className="text-slate-100 ltr-code">{audit.total_rows.toLocaleString()}</strong>
                </span>
                <span className="text-slate-600">|</span>
                <span>
                  تسویه‌شده:{' '}
                  <strong className="text-emerald-400 ltr-code">{audit.settled_rows.toLocaleString()}</strong>
                </span>
                <span className="text-slate-600">|</span>
                <span>
                  پیش‌رو (PENDING):{' '}
                  <strong className="text-sky-400 ltr-code">{audit.pending_rows.toLocaleString()}</strong>
                </span>
                <span className="text-slate-600">|</span>
                <span>
                  موتور DuckDB:{' '}
                  <strong className="text-amber-300 ltr-code">{filterSqlMs.toFixed(1)}ms</strong>
                </span>
              </div>
            )}
          </div>

          {/* Right Action Buttons: Daily Toggle + Sync + Upload XLSX + Settings */}
          <div className="flex flex-wrap items-center gap-1.5">
            <button
              id="toggle-daily-only-btn"
              type="button"
              onClick={onToggleDailyOnly}
              className={`px-2.5 py-1.5 rounded-xl text-xs font-semibold border transition flex items-center gap-1.5 ${
                dailyOnly
                  ? 'bg-emerald-500/15 border-emerald-500/50 text-emerald-300'
                  : 'bg-obsidian-850 border-slate-700 text-slate-400 hover:text-slate-200'
              }`}
              title="حذف ردیف‌های WEEKLY و MONTHLY از محاسبات روزانه"
            >
              <span
                className={`w-2 h-2 rounded-full ${dailyOnly ? 'bg-emerald-400' : 'bg-slate-600'}`}
              />
              <span>
                فقط ردیف‌های روزانه ({audit ? audit.daily_rows.toLocaleString() : '3,914'})
              </span>
            </button>

            <button
              id="sync-gsheet-btn"
              type="button"
              onClick={onSync}
              disabled={isSyncing}
              className="px-2.5 py-1.5 rounded-xl text-xs font-semibold bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-slate-200 flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <RefreshCw className={`w-3.5 h-3.5 text-sky-400 ${isSyncing ? 'animate-spin' : ''}`} />
              <span>Sync از Google Sheet</span>
            </button>

            <input
              ref={fileInputRef}
              type="file"
              accept=".xlsx,.xlsm,.csv"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) onUploadFile(file);
                e.target.value = '';
              }}
            />
            <button
              id="upload-xlsx-btn"
              type="button"
              onClick={() => fileInputRef.current?.click()}
              disabled={isUploading}
              className="px-2.5 py-1.5 rounded-xl text-xs font-semibold bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-slate-200 flex items-center gap-1.5 transition disabled:opacity-50"
            >
              <FolderUp className="w-3.5 h-3.5 text-amber-400" />
              <span>{isUploading ? 'در حال آپلود...' : 'آپلود اکسل (.xlsx)'}</span>
            </button>

            <button
              id="open-sheet-settings-btn"
              type="button"
              onClick={onOpenSettings}
              className="px-2.5 py-1.5 rounded-xl text-xs font-semibold bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-slate-200 flex items-center gap-1.5 transition"
            >
              <Settings className="w-3.5 h-3.5 text-slate-300" />
              <span>تنظیمات شیت</span>
            </button>
          </div>
        </div>

        {/* Row 2: Target Date Navigator + Quick Jump Buttons + Walk-Forward Shield */}
        <div className="flex flex-wrap items-center justify-between gap-2 pt-1.5 border-t border-slate-800/70">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-xs text-slate-400 font-medium ml-1">تاریخ هدف (Target Date):</span>

            <button
              id="prev-day-btn"
              type="button"
              onClick={handlePrevDay}
              disabled={currentIdx <= 0}
              className="px-2.5 py-1 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-xs font-medium text-slate-200 disabled:opacity-40 flex items-center gap-1 transition"
            >
              <ChevronRight className="w-3.5 h-3.5" />
              <span>روز قبل</span>
            </button>

            <div className="relative flex items-center bg-obsidian-950 border border-amber-500/50 rounded-lg px-2.5 py-1">
              <input
                id="target-date-input"
                type="date"
                min={audit?.min_date || '2012-01-09'}
                max={audit?.max_date || '2027-02-26'}
                value={targetDate}
                onChange={(e) => e.target.value && onChangeTargetDate(e.target.value)}
                className="bg-transparent text-xs sm:text-sm font-bold text-amber-300 focus:outline-none ltr-code"
              />
              {currentDateInfo && (
                <span
                  className={`mr-2 px-1.5 py-0.5 rounded text-[10px] font-bold ltr-code ${
                    currentDateInfo.actual_dir === 'UP'
                      ? 'bg-emerald-500/20 text-emerald-300'
                      : currentDateInfo.actual_dir === 'DOWN'
                      ? 'bg-rose-500/20 text-rose-300'
                      : 'bg-sky-500/20 text-sky-300'
                  }`}
                >
                  {currentDateInfo.weekday} · {currentDateInfo.actual_dir || 'N/A'}
                </span>
              )}
            </div>

            <button
              id="next-day-btn"
              type="button"
              onClick={handleNextDay}
              disabled={currentIdx === -1 || currentIdx >= dates.length - 1}
              className="px-2.5 py-1 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-xs font-medium text-slate-200 disabled:opacity-40 flex items-center gap-1 transition"
            >
              <span>روز بعد</span>
              <ChevronLeft className="w-3.5 h-3.5" />
            </button>

            <button
              id="last-settled-btn"
              type="button"
              onClick={handleLastSettled}
              className="px-2.5 py-1 rounded-lg bg-amber-500/15 hover:bg-amber-500/25 border border-amber-500/40 text-amber-300 text-xs font-semibold flex items-center gap-1 transition"
            >
              <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
              <span>آخرین تسویه</span>
              {audit?.last_settled_date && (
                <span className="ltr-code text-[10px] opacity-85">({audit.last_settled_date})</span>
              )}
            </button>

            <button
              id="first-pending-btn"
              type="button"
              onClick={handleFirstPending}
              className="px-2.5 py-1 rounded-lg bg-sky-500/15 hover:bg-sky-500/25 border border-sky-500/40 text-sky-300 text-xs font-semibold flex items-center gap-1 transition"
            >
              <FastForward className="w-3 h-3" />
              <span>اولین PENDING</span>
              {audit?.first_pending_date && (
                <span className="ltr-code text-[10px] opacity-85">({audit.first_pending_date})</span>
              )}
            </button>
          </div>

          {/* Walk-Forward Shield Toggle */}
          <button
            id="walk-forward-toggle-btn"
            type="button"
            onClick={onToggleWalkForward}
            className={`px-3 py-1.5 rounded-xl text-xs font-bold border transition flex items-center gap-2 ${
              walkForward
                ? 'bg-sky-500/20 border-sky-400 text-sky-200 shadow-[0_0_15px_rgba(56,189,248,0.2)]'
                : 'bg-obsidian-850 border-slate-700 text-slate-300 hover:border-slate-500'
            }`}
            title="در حالت Walk-Forward، فقط داده‌های قبل از تاریخ هدف (< Target Date) در محاسبات آماری شرکت می‌کنند (صفر نشت آینده)"
          >
            <ShieldCheck className={`w-4 h-4 ${walkForward ? 'text-sky-300' : 'text-slate-400'}`} />
            <span className="ltr-code">Walk-Forward (&lt; Target Date)</span>
            <span
              className={`px-1.5 py-0.5 rounded text-[10px] ltr-code ${
                walkForward ? 'bg-sky-400 text-slate-950 font-extrabold' : 'bg-slate-800 text-slate-400'
              }`}
            >
              {walkForward ? 'ON' : 'OFF'}
            </span>
          </button>
        </div>
      </div>
    </header>
  );
};

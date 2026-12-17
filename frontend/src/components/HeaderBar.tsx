import React, { useRef } from 'react';
import {
  CalendarDays,
  Filter,
  FolderUp,
  Layers,
  RefreshCw,
  Settings,
  Sparkles,
  Zap,
} from 'lucide-react';
import { ActiveTab, DatasetAudit, DatasetProfile, PriorityChain } from '../types';

interface Props {
  activeTab: ActiveTab;
  onChangeTab: (tab: ActiveTab) => void;
  includeToday: boolean;
  onToggleIncludeToday: () => void;
  onSync: () => void;
  isSyncing: boolean;
  onUploadFile: (file: File) => void;
  isUploading: boolean;
  onOpenSettings: () => void;
  activeProfile: DatasetProfile | null;
  audit: DatasetAudit | null;
  activeChain: PriorityChain | null;
}

export const HeaderBar: React.FC<Props> = ({
  activeTab,
  onChangeTab,
  includeToday,
  onToggleIncludeToday,
  onSync,
  isSyncing,
  onUploadFile,
  isUploading,
  onOpenSettings,
  activeProfile,
  audit,
  activeChain,
}) => {
  const fileRef = useRef<HTMLInputElement | null>(null);

  const tabClass = (tab: ActiveTab) =>
    `h-8 px-3 rounded text-xs font-semibold transition-colors border flex items-center gap-1.5 whitespace-nowrap ${
      activeTab === tab
        ? 'bg-[#2563EB] text-white border-[#2563EB] shadow-sm'
        : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-50'
    }`;

  const chainSteps = activeChain?.steps?.filter((s) => s.enabled) || [];

  return (
    <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-white shadow-sm">
      <div className="max-w-[1640px] mx-auto px-4 py-2.5 min-h-[56px] flex flex-wrap items-center justify-between gap-3">
        {/* Right / Center Controls (in RTL) */}
        <div className="flex items-center gap-2 flex-wrap">
          <button
            id="tab-manual-btn"
            type="button"
            onClick={() => onChangeTab('manual')}
            className={tabClass('manual')}
          >
            <Filter className="h-3.5 w-3.5" />
            <span>فیلتر دستی (DAY)</span>
          </button>

          <button
            id="tab-auto-btn"
            type="button"
            onClick={() => onChangeTab('auto')}
            className={tabClass('auto')}
          >
            <Zap className="h-3.5 w-3.5" />
            <span>اجرای خودکار</span>
          </button>

          <button
            id="tab-weekly-btn"
            type="button"
            onClick={() => onChangeTab('weekly')}
            className={tabClass('weekly')}
          >
            <CalendarDays className="h-3.5 w-3.5" />
            <span>جدول روزشمار و هفتگی</span>
          </button>

          <button
            id="tab-optimizer-btn"
            type="button"
            onClick={() => onChangeTab('optimizer')}
            className={tabClass('optimizer')}
          >
            <Sparkles className="h-3.5 w-3.5" />
            <span>بهینه‌ساز اولویت ستون‌ها</span>
          </button>

          <div className="h-6 w-px bg-slate-200 mx-1 hidden sm:block" />

          {/* Blue Toggle Switch: شمول تاریخ خودِ روز */}
          <label
            htmlFor="include-today-switch"
            className="flex items-center gap-2 cursor-pointer select-none px-1"
            title="وقتی خاموش باشد، فقط ردیف‌های قبل از تاریخ هدف (Date < Target · Walk-Forward) بررسی می‌شوند"
          >
            <button
              id="include-today-switch"
              type="button"
              role="switch"
              aria-checked={includeToday}
              onClick={onToggleIncludeToday}
              className={`relative inline-flex h-5 w-9 shrink-0 items-center rounded-full transition-colors focus:outline-none ${
                includeToday ? 'bg-[#2563EB]' : 'bg-slate-300'
              }`}
            >
              <span
                className={`inline-block h-4 w-4 transform rounded-full bg-white shadow transition-transform ${
                  includeToday ? '-translate-x-4' : '-translate-x-0.5'
                }`}
              />
            </button>
            <span className="text-[11px] text-slate-600 font-medium whitespace-nowrap">
              شمول تاریخ خودِ روز
            </span>
          </label>

          <div className="h-6 w-px bg-slate-200 mx-1 hidden sm:block" />

          {/* Refresh from Google Sheets + Upload XLSX + Settings */}
          <button
            id="sync-sheets-btn"
            type="button"
            onClick={onSync}
            disabled={isSyncing}
            className="h-8 px-3 rounded text-xs font-medium border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 flex items-center gap-1.5 transition disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 text-slate-500 ${isSyncing ? 'animate-spin' : ''}`} />
            <span>به‌روزرسانی از شیت‌ها</span>
          </button>

          <input
            ref={fileRef}
            type="file"
            accept=".xlsx,.xlsm,.csv"
            className="hidden"
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) onUploadFile(f);
              e.target.value = '';
            }}
          />
          <button
            id="upload-xlsx-header-btn"
            type="button"
            onClick={() => fileRef.current?.click()}
            disabled={isUploading}
            title="آپلود مستقیم فایل اکسل (.xlsx)"
            className="h-8 px-2.5 rounded text-xs font-medium border border-slate-300 bg-white text-slate-600 hover:bg-slate-50 flex items-center gap-1 transition disabled:opacity-50"
          >
            <FolderUp className="h-3.5 w-3.5 text-slate-500" />
            <span className="hidden lg:inline">{isUploading ? '...' : 'آپلود اکسل'}</span>
          </button>

          <button
            id="settings-header-btn"
            type="button"
            onClick={onOpenSettings}
            title={`تنظیمات دیتابیس (${activeProfile?.name || 'GOLD'})`}
            className="h-8 px-2.5 rounded text-xs font-medium border border-slate-300 bg-white text-slate-600 hover:bg-slate-50 flex items-center gap-1 transition"
          >
            <Settings className="h-3.5 w-3.5 text-slate-500" />
            <span className="hidden xl:inline ltr-num text-[11px]">
              {activeProfile?.symbol || 'XAUUSD'} · {audit ? audit.settled_rows.toLocaleString() : '3,862'}
            </span>
          </button>
        </div>

        {/* Left Side Brand & Dynamic Priority Chain Subtitle (matching reference top-left) */}
        <div className="flex flex-col items-end shrink-0 mr-auto sm:mr-0">
          <h1 className="ltr-num text-base font-bold tracking-tight text-blue-700 flex items-center gap-2">
            <span>GOLD-FILTER-PRIORITY</span>
            <Layers className="h-4 w-4 text-blue-600" />
          </h1>
          <div
            dir="ltr"
            className="text-[10px] font-mono text-slate-400 flex items-center gap-1 mt-0.5 flex-wrap justify-end"
          >
            {chainSteps.length > 0 ? (
              <>
                {chainSteps.slice(0, 5).map((st, i) => (
                  <React.Fragment key={`${st.col_key}-${i}`}>
                    <span>{st.col_key.replace('ELE-', '')}</span>
                    <span>→</span>
                  </React.Fragment>
                ))}
                <span className="text-slate-700 font-semibold">
                  MIN-{activeChain?.min_samples ?? 5}
                </span>
              </>
            ) : (
              <>
                <span>DAY</span>
                <span>→</span>
                <span>ELE-PRIM</span>
                <span>→</span>
                <span>ELE-FINAL</span>
                <span>→</span>
                <span className="text-slate-700 font-semibold">SMART-CAP</span>
              </>
            )}
          </div>
        </div>
      </div>
    </header>
  );
};

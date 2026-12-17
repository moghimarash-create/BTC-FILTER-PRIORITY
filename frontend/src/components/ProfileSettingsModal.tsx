import React, { useState } from 'react';
import { Check, Database, Plus, Trash2, X } from 'lucide-react';
import { DatasetProfile } from '../types';

interface Props {
  isOpen: boolean;
  onClose: () => void;
  profiles: DatasetProfile[];
  activeProfileId: string;
  hasServiceAccountEnv: boolean;
  onSwitchProfile: (id: string) => void;
  onCreateProfile: (payload: {
    name: string;
    symbol: string;
    spreadsheet_url: string;
    sheet_tab: string;
    auto_sync: boolean;
  }) => Promise<void>;
  onDeleteProfile: (id: string) => Promise<void>;
}

export const ProfileSettingsModal: React.FC<Props> = ({
  isOpen,
  onClose,
  profiles,
  activeProfileId,
  hasServiceAccountEnv,
  onSwitchProfile,
  onCreateProfile,
  onDeleteProfile,
}) => {
  const [name, setName] = useState('');
  const [symbol, setSymbol] = useState('');
  const [sheetUrl, setSheetUrl] = useState('');
  const [sheetTab, setSheetTab] = useState('');
  const [autoSync, setAutoSync] = useState(true);
  const [submitting, setSubmitting] = useState(false);

  if (!isOpen) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !sheetUrl.trim() || !sheetTab.trim()) return;
    setSubmitting(true);
    try {
      await onCreateProfile({
        name: name.trim(),
        symbol: symbol.trim() || name.trim().split(' ')[0].toUpperCase(),
        spreadsheet_url: sheetUrl.trim(),
        sheet_tab: sheetTab.trim(),
        auto_sync: autoSync,
      });
      setName('');
      setSymbol('');
      setSheetUrl('');
      setSheetTab('');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      dir="rtl"
      className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
    >
      <div className="w-full max-w-2xl bg-obsidian-900 border border-slate-700 rounded-2xl shadow-2xl overflow-hidden">
        <div className="px-5 py-3.5 bg-obsidian-850 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Database className="w-4 h-4 text-amber-400" />
            <h3 className="text-sm sm:text-base font-extrabold text-slate-100">
              ⚙️ تنظیمات دیتابیس شیت‌ها (Dataset Profile Switcher)
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-400 hover:text-slate-100"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-5 max-h-[82vh] overflow-y-auto">
          {/* Read-Only Credential Status */}
          <div className="rounded-xl p-3 bg-obsidian-950 border border-slate-800 text-xs flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-300">
              حالت اتصال Google Sheets API:{' '}
              <strong className="text-emerald-400">100% Read-Only (spreadsheets.readonly)</strong>
            </span>
            <span
              className={`px-2 py-0.5 rounded font-bold ltr-code text-[11px] ${
                hasServiceAccountEnv
                  ? 'bg-emerald-500/20 text-emerald-300'
                  : 'bg-amber-500/20 text-amber-300'
              }`}
            >
              {hasServiceAccountEnv
                ? 'GOOGLE_SERVICE_ACCOUNT_JSON: ACTIVE'
                : 'Public CSV / Direct XLSX Upload Mode'}
            </span>
          </div>

          {/* Existing Profiles List */}
          <div className="space-y-2">
            <h4 className="text-xs font-bold text-slate-300">پروفایل‌های موجود:</h4>
            <div className="space-y-2">
              {profiles.map((p) => {
                const isActive = p.id === activeProfileId;
                return (
                  <div
                    key={p.id}
                    className={`rounded-xl p-3 border flex flex-wrap items-center justify-between gap-2 ${
                      isActive
                        ? 'bg-amber-500/10 border-amber-500/50'
                        : 'bg-obsidian-950/70 border-slate-800'
                    }`}
                  >
                    <div className="space-y-0.5 min-w-0">
                      <div className="flex items-center gap-2">
                        <span className="text-xs font-extrabold text-slate-100 ltr-code">
                          {p.name}
                        </span>
                        <span
                          className={`text-[10px] px-1.5 py-0.5 rounded ltr-code ${
                            p.has_parquet
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : 'bg-amber-500/20 text-amber-300'
                          }`}
                        >
                          {p.has_parquet ? 'Parquet Ready' : 'Needs Sync / XLSX'}
                        </span>
                      </div>
                      <div className="text-[11px] text-slate-400 ltr-code truncate max-w-md">
                        Tab: <span className="text-sky-300">{p.sheet_tab}</span> · ID:{' '}
                        {p.spreadsheet_id}
                      </div>
                    </div>

                    <div className="flex items-center gap-1.5">
                      {isActive ? (
                        <span className="px-2.5 py-1 rounded-lg bg-amber-500 text-slate-950 font-extrabold text-xs flex items-center gap-1">
                          <Check className="w-3.5 h-3.5" />
                          <span>فعال</span>
                        </span>
                      ) : (
                        <button
                          type="button"
                          onClick={() => onSwitchProfile(p.id)}
                          className="px-2.5 py-1 rounded-lg bg-obsidian-800 hover:bg-obsidian-700 border border-slate-700 text-xs font-bold text-slate-200"
                        >
                          انتخاب پروفایل
                        </button>
                      )}

                      {!p.is_default && (
                        <button
                          type="button"
                          onClick={() => onDeleteProfile(p.id)}
                          className="p-1.5 rounded-lg hover:bg-rose-500/20 text-slate-400 hover:text-rose-300"
                          title="حذف پروفایل"
                        >
                          <Trash2 className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Add New Profile Form */}
          <form onSubmit={handleSubmit} className="space-y-3 pt-3 border-t border-slate-800">
            <h4 className="text-xs font-bold text-amber-300">
              + افزودن پروفایل دیتابیس جدید (مثلاً SILVER یا BTC با ساختار ۹۴ ستونی):
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">نام نمایشی پروفایل</label>
                <input
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="مثلاً SILVER (XAGUSD · 94 Cols)"
                  className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
                />
              </div>
              <div>
                <label className="block text-[11px] text-slate-400 mb-1">نماد کوتاه (Symbol)</label>
                <input
                  type="text"
                  value={symbol}
                  onChange={(e) => setSymbol(e.target.value)}
                  placeholder="مثلاً XAGUSD یا BTCUSD"
                  className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 ltr-code focus:outline-none focus:border-amber-500"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                آدرس کامل Google Sheet یا Spreadsheet ID
              </label>
              <input
                type="text"
                required
                value={sheetUrl}
                onChange={(e) => setSheetUrl(e.target.value)}
                placeholder="https://docs.google.com/spreadsheets/d/.../edit#gid=..."
                className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 ltr-code focus:outline-none focus:border-amber-500"
              />
            </div>

            <div>
              <label className="block text-[11px] text-slate-400 mb-1">
                نام دقیق تب شیت (Sheet Tab Name)
              </label>
              <input
                type="text"
                required
                value={sheetTab}
                onChange={(e) => setSheetTab(e.target.value)}
                placeholder="مثلاً SILVER_TAB3_MERGED_2012_2027"
                className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 ltr-code focus:outline-none focus:border-amber-500"
              />
            </div>

            <label className="flex items-center gap-2 text-xs text-slate-300 cursor-pointer">
              <input
                type="checkbox"
                checked={autoSync}
                onChange={(e) => setAutoSync(e.target.checked)}
                className="accent-amber-500"
              />
              <span>بلافاصله پس از ساخت، Sync از Google Sheet انجام شود</span>
            </label>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 rounded-xl bg-obsidian-800 hover:bg-obsidian-700 text-xs font-semibold text-slate-300"
              >
                بستن
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-extrabold flex items-center gap-1.5 disabled:opacity-50"
              >
                <Plus className="w-4 h-4" />
                <span>{submitting ? 'در حال ذخیره...' : 'افزودن پروفایل'}</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};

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
    kalshi_daily_series?: string;
    kalshi_weekly_series?: string;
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
  const [kalshiDailySeries, setKalshiDailySeries] = useState('KXGOLDD');
  const [kalshiWeeklySeries, setKalshiWeeklySeries] = useState('KXGOLDW');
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
        kalshi_daily_series: kalshiDailySeries.trim().toUpperCase() || undefined,
        kalshi_weekly_series: kalshiWeeklySeries.trim().toUpperCase() || undefined,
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
      className="fixed inset-0 z-50 bg-slate-900/40 backdrop-blur-[2px] flex items-center justify-center p-4"
    >
      <div className="w-full max-w-2xl bg-white border border-slate-200 rounded-xl shadow-xl overflow-hidden text-slate-900">
        <div className="px-5 py-3.5 bg-slate-50 border-b border-slate-200 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Database className="w-4 h-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-800">
              تنظیمات دیتابیس شیت‌ها (۹۴ ستون A تا CP · Read-Only)
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-slate-200/70 text-slate-500"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4 max-h-[80vh] overflow-y-auto">
          <div className="rounded-lg p-3 bg-slate-50 border border-slate-200 text-xs flex flex-wrap items-center justify-between gap-2">
            <span className="text-slate-600">
              اتصال Google Sheets API:{' '}
              <strong className="text-emerald-700">100% Read-Only (spreadsheets.readonly)</strong>
            </span>
            <span
              className={`px-2 py-0.5 rounded font-semibold ltr-num text-[11px] ${
                hasServiceAccountEnv
                  ? 'bg-emerald-100 text-emerald-800'
                  : 'bg-amber-100 text-amber-800'
              }`}
            >
              {hasServiceAccountEnv
                ? 'GOOGLE_SERVICE_ACCOUNT_JSON: ACTIVE'
                : 'Parquet Local Cache + XLSX Upload'}
            </span>
          </div>

          <div className="space-y-2">
            {profiles.map((p) => {
              const isActive = p.id === activeProfileId;
              return (
                <div
                  key={p.id}
                  className={`rounded-lg p-3 border flex flex-wrap items-center justify-between gap-2 ${
                    isActive
                      ? 'bg-blue-50/60 border-blue-300'
                      : 'bg-white border-slate-200'
                  }`}
                >
                  <div className="space-y-0.5 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="text-xs font-bold text-slate-800 ltr-num">{p.name}</span>
                      <span
                        className={`text-[10px] px-1.5 py-0.5 rounded ltr-num ${
                          p.has_parquet
                            ? 'bg-emerald-100 text-emerald-700'
                            : 'bg-amber-100 text-amber-800'
                        }`}
                      >
                        {p.has_parquet ? 'Parquet Ready' : 'Needs Sync / XLSX'}
                      </span>
                      <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 border border-amber-200 text-amber-900 font-mono font-bold ltr-num">
                        Kalshi: {p.kalshi_daily_series || 'KXGOLDD'} / {p.kalshi_weekly_series || 'KXGOLDW'}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-500 ltr-num truncate max-w-md">
                      Tab: <span className="text-blue-700 font-medium">{p.sheet_tab}</span>
                    </div>
                  </div>

                  <div className="flex items-center gap-1.5">
                    {isActive ? (
                      <span className="px-2.5 py-1 rounded bg-blue-600 text-white font-semibold text-xs flex items-center gap-1">
                        <Check className="w-3.5 h-3.5" />
                        <span>فعال</span>
                      </span>
                    ) : (
                      <button
                        type="button"
                        onClick={() => onSwitchProfile(p.id)}
                        className="px-2.5 py-1 rounded bg-white hover:bg-slate-50 border border-slate-300 text-xs font-medium text-slate-700"
                      >
                        انتخاب
                      </button>
                    )}

                    {!p.is_default && (
                      <button
                        type="button"
                        onClick={() => onDeleteProfile(p.id)}
                        className="p-1.5 rounded hover:bg-red-50 text-slate-400 hover:text-red-600"
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          <form onSubmit={handleSubmit} className="space-y-3 pt-3 border-t border-slate-200">
            <h4 className="text-xs font-bold text-slate-700">
              افزودن پروفایل شیت جدید (ساختار ۹۴ ستونی):
            </h4>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                required
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="نام نمایشی (مثلاً SILVER · 94 Cols)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
              <input
                type="text"
                value={symbol}
                onChange={(e) => setSymbol(e.target.value)}
                placeholder="نماد (مثلاً XAGUSD)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
            </div>
            <input
              type="text"
              required
              value={sheetUrl}
              onChange={(e) => setSheetUrl(e.target.value)}
              placeholder="Google Sheet URL / Spreadsheet ID"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            <input
              type="text"
              required
              value={sheetTab}
              onChange={(e) => setSheetTab(e.target.value)}
              placeholder="Sheet Tab Name (مثلاً GOLD_TAB3_MERGED_2012_2027)"
              className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
            />
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <input
                type="text"
                value={kalshiDailySeries}
                onChange={(e) => setKalshiDailySeries(e.target.value)}
                placeholder="سری روزانه کالشی (مثلاً KXGOLDD یا KXBTCD)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
              <input
                type="text"
                value={kalshiWeeklySeries}
                onChange={(e) => setKalshiWeeklySeries(e.target.value)}
                placeholder="سری هفتگی کالشی (مثلاً KXGOLDW یا KXBTC)"
                className="w-full px-3 py-2 rounded-lg bg-white border border-slate-300 text-xs ltr-num focus:outline-none focus:ring-1 focus:ring-blue-500"
              />
            </div>
            <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
              <input
                type="checkbox"
                checked={autoSync}
                onChange={(e) => setAutoSync(e.target.checked)}
                className="accent-blue-600"
              />
              <span>بلافاصله پس از افزودن، Sync از Google Sheet انجام شود</span>
            </label>
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-600 hover:bg-slate-50"
              >
                بستن
              </button>
              <button
                type="submit"
                disabled={submitting}
                className="px-3.5 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 text-white text-xs font-semibold flex items-center gap-1 disabled:opacity-50"
              >
                <Plus className="w-3.5 h-3.5" />
                <span>افزودن پروفایل</span>
              </button>
            </div>
          </form>
        </div>
      </div>
    </div>
  );
};

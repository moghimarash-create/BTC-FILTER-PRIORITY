import React, { useCallback, useEffect, useState } from 'react';
import { BookmarkPlus, X } from 'lucide-react';
import { api } from './api';
import { AutoScannerDrawer } from './components/AutoScannerDrawer';
import { FilteredGridSection } from './components/FilteredGridSection';
import { FormulaBankAndRadar } from './components/FormulaBankAndRadar';
import { KpiStrip } from './components/KpiStrip';
import { ManualWorkbench } from './components/ManualWorkbench';
import { PriorityFunnelBar } from './components/PriorityFunnelBar';
import { ProfileSettingsModal } from './components/ProfileSettingsModal';
import { TopStickyBar } from './components/TopStickyBar';
import {
  ColumnMeta,
  DatasetAudit,
  DatasetProfile,
  FilterStep,
  FormulasAndRadarResponse,
  RadarDay,
  SavedFormula,
  ScannerRule,
  WorkbenchQueryResponse,
} from './types';

export const App: React.FC = () => {
  const [profiles, setProfiles] = useState<DatasetProfile[]>([]);
  const [activeProfileId, setActiveProfileId] = useState<string>('gold');
  const [audit, setAudit] = useState<DatasetAudit | null>(null);
  const [hasServiceAccountEnv, setHasServiceAccountEnv] = useState<boolean>(false);

  const [targetDate, setTargetDate] = useState<string>('2026-12-16');
  const [walkForward, setWalkForward] = useState<boolean>(false);
  const [dailyOnly, setDailyOnly] = useState<boolean>(true);

  const [columns, setColumns] = useState<ColumnMeta[]>([]);
  const [keyGridColumns, setKeyGridColumns] = useState<string[]>([]);
  const [filters, setFilters] = useState<FilterStep[]>([]);

  const [queryRes, setQueryRes] = useState<WorkbenchQueryResponse | null>(null);
  const [radarRes, setRadarRes] = useState<FormulasAndRadarResponse | null>(null);

  // Grid Controls
  const [page, setPage] = useState<number>(1);
  const [fullColumns, setFullColumns] = useState<boolean>(false);
  const [includePending, setIncludePending] = useState<boolean>(true);
  const [searchText, setSearchText] = useState<string>('');
  const [sortBy, setSortBy] = useState<string>('Date');
  const [sortDir, setSortDir] = useState<'ASC' | 'DESC'>('DESC');

  // Action states & Modals
  const [isSyncing, setIsSyncing] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [isDownloading, setIsDownloading] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [saveModalOpen, setSaveModalOpen] = useState(false);
  const [formulaNameInput, setFormulaNameInput] = useState('');
  const [formulaDescInput, setFormulaDescInput] = useState('');

  // Toast Notification
  const [toast, setToast] = useState<{ msg: string; isError: boolean } | null>(null);

  const notify = useCallback((msg: string, isError = false) => {
    setToast({ msg, isError });
    setTimeout(() => {
      setToast((prev) => (prev?.msg === msg ? null : prev));
    }, 5500);
  }, []);

  // 1. Initial Profile & Audit Load
  const loadInitialProfiles = useCallback(async () => {
    try {
      const res = await api.getProfiles();
      setProfiles(res.profiles);
      setActiveProfileId(res.active_profile_id);
      setHasServiceAccountEnv(res.has_service_account_env);
      if (res.active_audit) {
        setAudit(res.active_audit);
        const initialDate =
          res.active_audit.last_settled_date || res.active_audit.max_date || '2026-12-16';
        setTargetDate(initialDate);
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در بارگذاری اطلاعات دیتابیس', true);
    }
  }, [notify]);

  useEffect(() => {
    loadInitialProfiles();
  }, [loadInitialProfiles]);

  // 2. Load 94-Column Metadata & Target Badges
  const refreshColumns = useCallback(async () => {
    if (!activeProfileId) return;
    try {
      const res = await api.getWorkbenchColumns({
        profile_id: activeProfileId,
        target_date: targetDate,
        daily_only: dailyOnly,
      });
      setColumns(res.columns);
      setKeyGridColumns(res.key_grid_columns);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دریافت متادیتای ۹۴ ستون', true);
    }
  }, [activeProfileId, targetDate, dailyOnly, notify]);

  useEffect(() => {
    refreshColumns();
  }, [refreshColumns]);

  // 3. Execute DuckDB Filter Query (Funnel + 4 KPIs + Target Verdict + Grid)
  const refreshWorkbenchQuery = useCallback(async () => {
    if (!activeProfileId) return;
    try {
      const res = await api.queryWorkbench({
        profile_id: activeProfileId,
        filters,
        target_date: targetDate,
        walk_forward: walkForward,
        daily_only: dailyOnly,
        include_pending_in_grid: includePending,
        page,
        page_size: 50,
        sort_by: sortBy,
        sort_dir: sortDir,
        search_text: searchText,
        full_columns: fullColumns,
      });
      setQueryRes(res);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در اجرای کوئری فیلتر', true);
    }
  }, [
    activeProfileId,
    filters,
    targetDate,
    walkForward,
    dailyOnly,
    includePending,
    page,
    sortBy,
    sortDir,
    searchText,
    fullColumns,
    notify,
  ]);

  useEffect(() => {
    refreshWorkbenchQuery();
  }, [refreshWorkbenchQuery]);

  // 4. Refresh Priority Formula Bank & 52-Day Forward Radar
  const refreshFormulasAndRadar = useCallback(async () => {
    if (!activeProfileId) return;
    try {
      const res = await api.getFormulasAndRadar({
        profile_id: activeProfileId,
        walk_forward: walkForward,
        target_date: targetDate,
        daily_only: dailyOnly,
      });
      setRadarRes(res);
    } catch (err: unknown) {
      console.error(err);
    }
  }, [activeProfileId, walkForward, targetDate, dailyOnly]);

  useEffect(() => {
    refreshFormulasAndRadar();
  }, [refreshFormulasAndRadar]);

  // ---- Filter Manipulation Handlers ----
  const handleUpsertFilter = (stepWithoutId: Omit<FilterStep, 'id'>) => {
    setPage(1);
    setFilters((prev) => {
      const idx = prev.findIndex((f) => f.col_key === stepWithoutId.col_key);
      if (idx >= 0) {
        const updated = [...prev];
        updated[idx] = { ...stepWithoutId, id: prev[idx].id };
        return updated;
      }
      return [
        ...prev,
        {
          ...stepWithoutId,
          id: `flt-${stepWithoutId.col_key}-${Date.now()}`,
        },
      ];
    });
  };

  const handleRemoveColumnFilter = (colKey: string) => {
    setPage(1);
    setFilters((prev) => prev.filter((f) => f.col_key !== colKey));
  };

  const handleToggleFunnelStep = (id: string) => {
    setPage(1);
    setFilters((prev) =>
      prev.map((f) => (f.id === id ? { ...f, enabled: !f.enabled } : f))
    );
  };

  const handleMoveFunnelStep = (index: number, dir: -1 | 1) => {
    setFilters((prev) => {
      const targetIdx = index + dir;
      if (targetIdx < 0 || targetIdx >= prev.length) return prev;
      const arr = [...prev];
      const [moved] = arr.splice(index, 1);
      arr.splice(targetIdx, 0, moved);
      return arr;
    });
  };

  const handleRemoveFunnelStep = (id: string) => {
    setPage(1);
    setFilters((prev) => prev.filter((f) => f.id !== id));
  };

  const handleClearAllFilters = () => {
    setPage(1);
    setFilters([]);
  };

  // ---- Sync / Upload / Switch Profile ----
  const handleSync = async () => {
    setIsSyncing(true);
    try {
      const res = await api.syncDataset(activeProfileId);
      setAudit(res.audit);
      notify(res.message);
      await Promise.all([refreshColumns(), refreshWorkbenchQuery(), refreshFormulasAndRadar()]);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در همگام‌سازی Google Sheet', true);
    } finally {
      setIsSyncing(false);
    }
  };

  const handleUploadFile = async (file: File) => {
    setIsUploading(true);
    try {
      const res = await api.uploadDataset(activeProfileId, file);
      setAudit(res.audit);
      if (res.audit.last_settled_date) {
        setTargetDate(res.audit.last_settled_date);
      }
      notify(res.message);
      await Promise.all([refreshColumns(), refreshWorkbenchQuery(), refreshFormulasAndRadar()]);
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در آپلود فایل اکسل', true);
    } finally {
      setIsUploading(false);
    }
  };

  const handleSwitchProfile = async (id: string) => {
    try {
      const res = await api.activateProfile(id);
      setProfiles(res.profiles);
      setActiveProfileId(res.active_profile_id);
      setFilters([]);
      setPage(1);
      if (res.active_audit) {
        setAudit(res.active_audit);
        setTargetDate(res.active_audit.last_settled_date || res.active_audit.max_date);
      } else {
        setAudit(null);
        notify('این پروفایل هنوز فایل Parquet ندارد. لطفاً Sync یا آپلود اکسل انجام دهید.', true);
      }
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در تغییر پروفایل', true);
    }
  };

  const handleCreateProfile = async (payload: {
    name: string;
    symbol: string;
    spreadsheet_url: string;
    sheet_tab: string;
    auto_sync: boolean;
  }) => {
    try {
      const res = await api.createProfile(payload);
      setProfiles(res.profiles);
      setActiveProfileId(res.active_profile_id);
      if (res.sync_error) {
        notify(`پروفایل ساخته شد، اما Sync نیاز به دسترسی دارد: ${res.sync_error}`, true);
      } else {
        notify(`پروفایل «${res.profile.name}» با موفقیت اضافه شد.`);
      }
      await loadInitialProfiles();
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ساخت پروفایل جدید', true);
    }
  };

  const handleDeleteProfile = async (id: string) => {
    try {
      const res = await api.deleteProfile(id);
      setProfiles(res.profiles);
      setActiveProfileId(res.active_profile_id);
      await loadInitialProfiles();
      notify('پروفایل حذف شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در حذف پروفایل', true);
    }
  };

  // ---- Formula Bank & Scanner Actions ----
  const handleSaveFunnelToBank = async (e: React.FormEvent) => {
    e.preventDefault();
    const enabledFilters = filters.filter((f) => f.enabled);
    if (enabledFilters.length === 0) return;
    try {
      await api.createFormula({
        name:
          formulaNameInput.trim() ||
          `فرمول سفارشی (${queryRes?.kpis.full_history.win_rate_pct ?? 0}% ${
            queryRes?.kpis.full_history.dominant_dir ?? ''
          })`,
        description: formulaDescInput.trim(),
        expected_dir: queryRes?.kpis.full_history.dominant_dir,
        filters: enabledFilters,
      });
      setSaveModalOpen(false);
      setFormulaNameInput('');
      setFormulaDescInput('');
      notify('فرمول با موفقیت در بانک اولویت فرمول‌ها ذخیره شد.');
      await refreshFormulasAndRadar();
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ذخیره فرمول', true);
    }
  };

  const handleQuickSaveScannerRule = async (rule: ScannerRule) => {
    try {
      await api.createFormula({
        name: `اسکنر ${rule.win_rate_pct}% ${rule.dominant_dir} (${rule.title})`,
        description: `کشف‌شده برای ${targetDate} · N=${rule.settled_count}`,
        expected_dir: rule.dominant_dir,
        filters: rule.filters.map((f, idx) => ({
          id: `saved-${idx}`,
          col_key: f.col_key,
          mode: 'categorical',
          values: f.values,
          negate: false,
          enabled: true,
        })),
      });
      notify('قانون کشف‌شده به بانک اولویت فرمول‌ها اضافه شد.');
      await refreshFormulasAndRadar();
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در ذخیره قانون اسکنر', true);
    }
  };

  const handleLoadFormulaToWorkbench = (formula: SavedFormula, optionalDate?: string) => {
    setPage(1);
    if (optionalDate) {
      setTargetDate(optionalDate);
    }
    setFilters(
      formula.filters.map((f, idx) => ({
        ...f,
        id: `bank-${formula.id}-${idx}-${Date.now()}`,
        enabled: true,
      }))
    );
    notify(`فرمول «${formula.name}» در میز کار بارگذاری شد.`);
  };

  const handleInspectRadarDate = (day: RadarDay) => {
    setPage(1);
    setTargetDate(day.date);
    if (day.primary_signal) {
      setFilters(
        day.primary_signal.filters.map((f, idx) => ({
          ...f,
          id: `radar-${day.date}-${idx}-${Date.now()}`,
          enabled: true,
        }))
      );
      notify(`تاریخ ${day.date} و فرمول اولویت #${day.primary_signal.priority} در میز کار فعال شد.`);
    } else {
      notify(`تاریخ پیش‌رو ${day.date} به عنوان تاریخ هدف انتخاب شد.`);
    }
  };

  const handleToggleFormula = async (formula: SavedFormula) => {
    await api.updateFormula(formula.id, { enabled: !formula.enabled });
    await refreshFormulasAndRadar();
  };

  const handleMoveFormulaPriority = async (idx: number, dir: -1 | 1) => {
    const list = radarRes?.formulas || [];
    const targetIdx = idx + dir;
    if (targetIdx < 0 || targetIdx >= list.length) return;
    const ids = list.map((f) => f.id);
    const [moved] = ids.splice(idx, 1);
    ids.splice(targetIdx, 0, moved);
    await api.reorderFormulas(ids);
    await refreshFormulasAndRadar();
  };

  const handleDeleteFormula = async (id: string) => {
    await api.deleteFormula(id);
    notify('فرمول از بانک حذف شد.');
    await refreshFormulasAndRadar();
  };

  const handleResetDefaultFormulas = async () => {
    await api.resetDefaultFormulas();
    notify('فرمول‌های پیش‌فرض بالای ۸۰٪ طلا بازیابی شدند.');
    await refreshFormulasAndRadar();
  };

  const handleDownloadXlsx = async () => {
    setIsDownloading(true);
    try {
      await api.downloadXlsx({
        profile_id: activeProfileId,
        filters,
        target_date: targetDate,
        walk_forward: walkForward,
        daily_only: dailyOnly,
      });
      notify('فایل اکسل ۳ شیتی با موفقیت تولید و دانلود شد.');
    } catch (err: unknown) {
      notify(err instanceof Error ? err.message : 'خطا در دانلود خروجی اکسل', true);
    } finally {
      setIsDownloading(false);
    }
  };

  const handleChangeSort = (colKey: string) => {
    setPage(1);
    if (sortBy === colKey) {
      setSortDir((d) => (d === 'DESC' ? 'ASC' : 'DESC'));
    } else {
      setSortBy(colKey);
      setSortDir('DESC');
    }
  };

  const activeProfile = profiles.find((p) => p.id === activeProfileId) || null;

  return (
    <div dir="rtl" className="min-h-screen bg-obsidian-950 text-slate-100 pb-14">
      {/* Toast Alert */}
      {toast && (
        <div
          className={`fixed bottom-5 left-5 z-50 max-w-md px-4 py-3 rounded-xl border shadow-2xl text-xs font-bold flex items-center justify-between gap-3 ${
            toast.isError
              ? 'bg-rose-950/95 border-rose-500 text-rose-200'
              : 'bg-obsidian-850/95 border-amber-500 text-amber-200'
          }`}
        >
          <span>{toast.msg}</span>
          <button type="button" onClick={() => setToast(null)}>
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* 1. Top-Pinned Sticky Navigation & Data Audit Bar */}
      <TopStickyBar
        activeProfile={activeProfile}
        profiles={profiles}
        audit={audit}
        targetDate={targetDate}
        onChangeTargetDate={(d) => {
          setPage(1);
          setTargetDate(d);
        }}
        walkForward={walkForward}
        onToggleWalkForward={() => {
          setPage(1);
          setWalkForward((v) => !v);
        }}
        dailyOnly={dailyOnly}
        onToggleDailyOnly={() => {
          setPage(1);
          setDailyOnly((v) => !v);
        }}
        onSync={handleSync}
        isSyncing={isSyncing}
        onUploadFile={handleUploadFile}
        isUploading={isUploading}
        onOpenSettings={() => setSettingsOpen(true)}
        onSwitchProfile={handleSwitchProfile}
        filterSqlMs={queryRes?.filter_sql_ms ?? audit?.query_ms ?? 0}
      />

      {/* Main Content Stack */}
      <main className="max-w-[1720px] mx-auto px-3 sm:px-5 pt-4 space-y-4">
        {/* 2. Live Step-by-Step Priority Narrowing Funnel */}
        <PriorityFunnelBar
          baseline={queryRes?.baseline || null}
          funnel={queryRes?.funnel || []}
          onToggleStep={handleToggleFunnelStep}
          onMoveStep={handleMoveFunnelStep}
          onRemoveStep={handleRemoveFunnelStep}
          onClearAll={handleClearAllFilters}
          onSaveToFormulaBank={() => setSaveModalOpen(true)}
        />

        {/* 3. Four Anti-Overfitting KPI Cards + Real Target Date Verdict */}
        <KpiStrip kpis={queryRes?.kpis || null} targetAudit={queryRes?.target_audit || null} />

        {/* 4. 94-Column Manual Filter Workbench in 6 Modular Collapsible Drawers */}
        <ManualWorkbench
          columns={columns}
          filters={filters}
          onUpsertFilter={handleUpsertFilter}
          onRemoveColumnFilter={handleRemoveColumnFilter}
        />

        {/* 5. Auto-Rule Scanner 80%+ for Target Date */}
        <AutoScannerDrawer
          profileId={activeProfileId}
          targetDate={targetDate}
          walkForward={walkForward}
          dailyOnly={dailyOnly}
          onApplyRuleToWorkbench={(newFilters) => {
            setPage(1);
            setFilters(newFilters);
            notify('ترکیب کشف‌شده در میز کار اعمال شد.');
          }}
          onQuickSaveRule={handleQuickSaveScannerRule}
          onNotify={notify}
        />

        {/* 6. Priority Formula Bank & 52-Day Forward Radar */}
        <FormulaBankAndRadar
          data={radarRes}
          onLoadFormulaToWorkbench={handleLoadFormulaToWorkbench}
          onToggleFormula={handleToggleFormula}
          onMoveFormulaPriority={handleMoveFormulaPriority}
          onDeleteFormula={handleDeleteFormula}
          onResetDefaults={handleResetDefaultFormulas}
          onInspectRadarDate={handleInspectRadarDate}
        />

        {/* 7. Full Filtered Database Rows Grid (Excel Grid + 3-Sheet .xlsx Download) */}
        <FilteredGridSection
          columns={columns}
          keyGridColumns={keyGridColumns}
          activeFilters={filters}
          grid={queryRes?.grid || null}
          fullColumns={fullColumns}
          onToggleFullColumns={() => setFullColumns((v) => !v)}
          includePending={includePending}
          onToggleIncludePending={() => {
            setPage(1);
            setIncludePending((v) => !v);
          }}
          searchText={searchText}
          onChangeSearchText={(v) => {
            setPage(1);
            setSearchText(v);
          }}
          sortBy={sortBy}
          sortDir={sortDir}
          onChangeSort={handleChangeSort}
          onChangePage={setPage}
          onSelectTargetDate={(d) => setTargetDate(d)}
          targetDate={targetDate}
          onDownloadXlsx={handleDownloadXlsx}
          isDownloading={isDownloading}
        />
      </main>

      {/* Dataset Profile Switcher & Sheet Settings Modal */}
      <ProfileSettingsModal
        isOpen={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        profiles={profiles}
        activeProfileId={activeProfileId}
        hasServiceAccountEnv={hasServiceAccountEnv}
        onSwitchProfile={handleSwitchProfile}
        onCreateProfile={handleCreateProfile}
        onDeleteProfile={handleDeleteProfile}
      />

      {/* Save Current Filter Funnel to Priority Formula Bank Modal */}
      {saveModalOpen && (
        <div
          dir="rtl"
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
        >
          <form
            onSubmit={handleSaveFunnelToBank}
            className="w-full max-w-md bg-obsidian-900 border border-slate-700 rounded-2xl p-5 shadow-2xl space-y-4"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2 text-amber-400">
                <BookmarkPlus className="w-5 h-5" />
                <h3 className="text-sm font-extrabold text-slate-100">
                  ★ ذخیره فیلتر فعلی در بانک اولویت فرمول‌ها
                </h3>
              </div>
              <button
                type="button"
                onClick={() => setSaveModalOpen(false)}
                className="text-slate-400 hover:text-slate-100"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div>
              <label className="block text-xs text-slate-300 mb-1">نام فرمول اولویت</label>
              <input
                type="text"
                required
                value={formulaNameInput}
                onChange={(e) => setFormulaNameInput(e.target.value)}
                placeholder="مثلاً قفل صعودی طلا · رمل + فاز BCD"
                className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
              />
            </div>

            <div>
              <label className="block text-xs text-slate-300 mb-1">توضیح کوتاه (اختیاری)</label>
              <input
                type="text"
                value={formulaDescInput}
                onChange={(e) => setFormulaDescInput(e.target.value)}
                placeholder="یادداشت تحلیلی یا شرایط بازار..."
                className="w-full px-3 py-2 rounded-xl bg-obsidian-950 border border-slate-700 text-xs text-slate-100 focus:outline-none focus:border-amber-500"
              />
            </div>

            <div className="flex justify-end gap-2 pt-1">
              <button
                type="button"
                onClick={() => setSaveModalOpen(false)}
                className="px-4 py-2 rounded-xl bg-obsidian-800 text-xs font-semibold text-slate-300"
              >
                انصراف
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 text-xs font-extrabold"
              >
                ذخیره در بانک فرمول‌ها
              </button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
};

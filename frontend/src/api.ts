import {
  ColumnMeta,
  DatasetAudit,
  DatasetProfile,
  FilterStep,
  FormulasAndRadarResponse,
  ScannerRule,
  WorkbenchQueryResponse,
} from './types';

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...(init?.headers || {}),
    },
  });
  const data = await res.json().catch(() => null);
  if (!res.ok || (data && data.ok === false)) {
    const msg = (data && (data.detail || data.message)) || `خطای ارتباط با سرور (${res.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export const api = {
  getProfiles(): Promise<{
    ok: boolean;
    active_profile_id: string;
    profiles: DatasetProfile[];
    active_audit: DatasetAudit | null;
    has_service_account_env: boolean;
  }> {
    return requestJson('/api/profiles');
  },

  activateProfile(profile_id: string): Promise<{
    ok: boolean;
    active_profile_id: string;
    profiles: DatasetProfile[];
    active_audit: DatasetAudit | null;
  }> {
    return requestJson('/api/profiles/activate', {
      method: 'POST',
      body: JSON.stringify({ profile_id }),
    });
  },

  createProfile(payload: {
    name: string;
    symbol?: string;
    spreadsheet_url: string;
    sheet_tab: string;
    gid?: string;
    auto_sync?: boolean;
  }): Promise<{
    ok: boolean;
    profile: DatasetProfile;
    active_profile_id: string;
    profiles: DatasetProfile[];
    sync_error?: string | null;
  }> {
    return requestJson('/api/profiles', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  deleteProfile(profile_id: string): Promise<{
    ok: boolean;
    active_profile_id: string;
    profiles: DatasetProfile[];
  }> {
    return requestJson(`/api/profiles/${encodeURIComponent(profile_id)}`, {
      method: 'DELETE',
    });
  },

  syncDataset(profile_id: string): Promise<{
    ok: boolean;
    message: string;
    audit: DatasetAudit;
    profile: DatasetProfile;
  }> {
    return requestJson(`/api/datasets/${encodeURIComponent(profile_id)}/sync`, {
      method: 'POST',
    });
  },

  uploadDataset(profile_id: string, file: File): Promise<{
    ok: boolean;
    message: string;
    audit: DatasetAudit;
    profile: DatasetProfile;
  }> {
    const fd = new FormData();
    fd.append('file', file);
    return requestJson(`/api/datasets/${encodeURIComponent(profile_id)}/upload`, {
      method: 'POST',
      body: fd,
    });
  },

  getWorkbenchColumns(params: {
    profile_id: string;
    target_date?: string;
    daily_only: boolean;
  }): Promise<{
    ok: boolean;
    profile: DatasetProfile;
    key_grid_columns: string[];
    columns: ColumnMeta[];
    query_ms: number;
  }> {
    const q = new URLSearchParams({
      profile_id: params.profile_id,
      daily_only: String(params.daily_only),
    });
    if (params.target_date) q.set('target_date', params.target_date);
    return requestJson(`/api/workbench/columns?${q.toString()}`);
  },

  queryWorkbench(payload: {
    profile_id: string;
    filters: FilterStep[];
    target_date?: string;
    walk_forward: boolean;
    daily_only: boolean;
    include_pending_in_grid: boolean;
    page: number;
    page_size: number;
    sort_by: string;
    sort_dir: 'ASC' | 'DESC';
    search_text: string;
    full_columns: boolean;
  }): Promise<WorkbenchQueryResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/workbench/query?q=${encoded}`);
  },

  scanRules(payload: {
    profile_id: string;
    target_date: string;
    min_win_rate: number;
    min_samples: number;
    max_combo_size: number;
    walk_forward: boolean;
    daily_only: boolean;
    direction_filter: string;
    limit?: number;
  }): Promise<{
    ok: boolean;
    target_date: string;
    candidate_features_count: number;
    total_matching_rules: number;
    rules: ScannerRule[];
    query_ms: number;
  }> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/scanner/scan?q=${encoded}`);
  },

  getFormulasAndRadar(params: {
    profile_id: string;
    walk_forward: boolean;
    target_date?: string;
    daily_only: boolean;
  }): Promise<FormulasAndRadarResponse> {
    const q = new URLSearchParams({
      profile_id: params.profile_id,
      walk_forward: String(params.walk_forward),
      daily_only: String(params.daily_only),
    });
    if (params.target_date) q.set('target_date', params.target_date);
    return requestJson(`/api/formulas?${q.toString()}`);
  },

  createFormula(payload: {
    name: string;
    description?: string;
    expected_dir?: string;
    filters: FilterStep[];
  }): Promise<{ ok: boolean }> {
    return requestJson('/api/formulas', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  updateFormula(
    id: string,
    patch: { enabled?: boolean; name?: string; description?: string }
  ): Promise<{ ok: boolean }> {
    return requestJson(`/api/formulas/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(patch),
    });
  },

  deleteFormula(id: string): Promise<{ ok: boolean }> {
    return requestJson(`/api/formulas/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
  },

  reorderFormulas(ordered_ids: string[]): Promise<{ ok: boolean }> {
    return requestJson('/api/formulas/reorder', {
      method: 'PUT',
      body: JSON.stringify({ ordered_ids }),
    });
  },

  resetDefaultFormulas(): Promise<{ ok: boolean }> {
    return requestJson('/api/formulas/reset-defaults', {
      method: 'POST',
    });
  },

  async downloadXlsx(payload: {
    profile_id: string;
    filters: FilterStep[];
    target_date?: string;
    walk_forward: boolean;
    daily_only: boolean;
  }): Promise<void> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    const res = await fetch(`/api/export/xlsx?q=${encoded}`);
    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: 'خطا در تولید فایل اکسل' }));
      throw new Error(err.detail || 'خطا در دانلود فایل اکسل');
    }
    const blob = await res.blob();
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    const tStr = (payload.target_date || 'export').replace(/-/g, '');
    a.download = `GOLD_FILTER_PRIORITY_${payload.profile_id.toUpperCase()}_${tStr}.xlsx`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    window.URL.revokeObjectURL(url);
  },
};

import {
  AutoFilterFacetResponse,
  AutoRunResponse,
  ChainStep,
  ColumnSchemaItem,
  DatasetAudit,
  DatasetProfile,
  ManualDayResponse,
  ManualFilterInput,
  OptimizerResponse,
  PriorityChain,
  WeeklyScheduleResponse,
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
  getSchema(): Promise<{
    ok: boolean;
    columns_count: number;
    groups?: Array<{ id: number; title: string }>;
    columns: ColumnSchemaItem[];
  }> {
    return requestJson('/api/schema');
  },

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

  getPriorityChains(): Promise<{
    ok: boolean;
    core_3x3_columns: string[];
    active_chain_id: string;
    active_chain: PriorityChain;
    chains: PriorityChain[];
  }> {
    return requestJson('/api/priority-chains');
  },

  savePriorityChain(payload: {
    chain_id?: string;
    name?: string;
    method_badge?: string;
    order_mode?: 'priority' | 'largest_freq';
    min_samples?: number;
    max_cap?: number | null;
    steps?: ChainStep[];
    reset_defaults?: boolean;
    delete_chain_id?: string;
  }): Promise<{
    ok: boolean;
    active_chain_id: string;
    active_chain: PriorityChain;
    chains: PriorityChain[];
  }> {
    return requestJson('/api/priority-chains', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  getAutoFilterFacet(payload: {
    profile_id: string;
    col_key: string;
    target_date?: string;
    day_filter: string;
    include_today: boolean;
    filters: ManualFilterInput[];
    search?: string;
    limit?: number;
  }): Promise<AutoFilterFacetResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/autofilter/facet?q=${encoded}`);
  },

  queryManualDay(payload: {
    profile_id: string;
    target_date?: string;
    day_filter: string;
    include_today: boolean;
    filters: ManualFilterInput[];
    date_search: string;
    page: number;
    page_size: number;
    full_columns: boolean;
    extra_dropdown_cols: string[];
    custom_base_price?: number | null;
    scaling_mode?: 'pct' | 'dollar';
    strike_step?: number;
    custom_strike?: number | null;
  }): Promise<ManualDayResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/manual/query?q=${encoded}`);
  },

  runAutoNarrowing(payload: {
    profile_id: string;
    target_date?: string;
    include_today: boolean;
    min_samples?: number;
    max_cap?: number | null;
    order_mode?: string;
    method_badge?: string;
    steps?: ChainStep[];
    custom_base_price?: number | null;
    scaling_mode?: 'pct' | 'dollar';
    strike_step?: number;
    custom_strike?: number | null;
  }): Promise<AutoRunResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/auto/run?q=${encoded}`);
  },

  getWeeklySchedule(payload: {
    profile_id: string;
    window: string;
    min_samples?: number;
    max_cap?: number | null;
    order_mode?: string;
    include_pending_52: boolean;
    start_date?: string;
    end_date?: string;
    steps?: ChainStep[];
    scaling_mode?: 'pct' | 'dollar';
  }): Promise<WeeklyScheduleResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/weekly/schedule?q=${encoded}`);
  },

  runPriorityOptimizer(payload: {
    profile_id: string;
    min_samples: number;
    max_steps: number;
    require_day_first: boolean;
    target_window: string;
  }): Promise<OptimizerResponse> {
    const encoded = encodeURIComponent(JSON.stringify(payload));
    return requestJson(`/api/optimizer/optimize?q=${encoded}`);
  },

  async downloadXlsx(payload: {
    profile_id: string;
    filters: ManualFilterInput[];
    target_date?: string;
    walk_forward: boolean;
    daily_only: boolean;
    day_filter?: string;
    custom_base_price?: number | null;
    scaling_mode?: 'pct' | 'dollar';
    strike_step?: number;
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

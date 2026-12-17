import React from 'react';
import {
  ArrowLeft,
  BookmarkPlus,
  ChevronLeft,
  ChevronRight,
  Filter,
  Power,
  Trash2,
  X,
} from 'lucide-react';
import { FunnelStepResult, StatsBlock } from '../types';

interface Props {
  baseline: StatsBlock | null;
  funnel: FunnelStepResult[];
  onToggleStep: (id: string) => void;
  onMoveStep: (index: number, direction: -1 | 1) => void;
  onRemoveStep: (id: string) => void;
  onClearAll: () => void;
  onSaveToFormulaBank: () => void;
}

export const PriorityFunnelBar: React.FC<Props> = ({
  baseline,
  funnel,
  onToggleStep,
  onMoveStep,
  onRemoveStep,
  onClearAll,
  onSaveToFormulaBank,
}) => {
  return (
    <section
      id="priority-narrowing-funnel"
      className="bg-obsidian-900 border border-slate-800/90 rounded-2xl p-3.5 shadow-md space-y-2.5"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-amber-400" />
          <h2 className="text-xs sm:text-sm font-bold text-slate-100">
            قیف اولویت باریک‌شونده زنده (Step-by-Step Priority Narrowing Funnel)
          </h2>
          <span className="text-[11px] px-2 py-0.5 rounded-full bg-obsidian-800 border border-slate-700 text-slate-300">
            {funnel.length === 0
              ? 'بدون فیلتر فعال (نمایش کل جامعه آماری)'
              : `${funnel.filter((s) => s.enabled).length} از ${funnel.length} پله فعال`}
          </span>
        </div>

        <div className="flex items-center gap-2">
          <button
            id="save-funnel-formula-btn"
            type="button"
            disabled={funnel.filter((s) => s.enabled).length === 0}
            onClick={onSaveToFormulaBank}
            className="px-3 py-1.5 rounded-xl text-xs font-bold bg-amber-500 hover:bg-amber-400 text-slate-950 disabled:opacity-40 disabled:pointer-events-none flex items-center gap-1.5 transition shadow-sm"
          >
            <BookmarkPlus className="w-3.5 h-3.5" />
            <span>★ ذخیره در بانک فرمول‌ها</span>
          </button>

          {funnel.length > 0 && (
            <button
              id="clear-all-filters-btn"
              type="button"
              onClick={onClearAll}
              className="px-2.5 py-1.5 rounded-xl text-xs font-semibold bg-rose-500/15 hover:bg-rose-500/25 border border-rose-500/40 text-rose-300 flex items-center gap-1 transition"
            >
              <Trash2 className="w-3.5 h-3.5" />
              <span>حذف همه ({funnel.length})</span>
            </button>
          )}
        </div>
      </div>

      {/* Horizontal Chain: Baseline -> Step 1 -> Step 2 ... */}
      <div className="flex items-stretch gap-2 overflow-x-auto pb-1">
        {/* Step 0: Baseline */}
        {baseline && (
          <div className="min-w-[235px] shrink-0 bg-obsidian-950/90 border border-slate-800 rounded-xl p-2.5 flex flex-col justify-between">
            <div className="flex items-center justify-between gap-2 text-[11px] text-slate-400">
              <span className="font-bold text-slate-300">پله ۰ · جامعه پایه</span>
              <span className="ltr-code text-[10px] bg-slate-800 px-1.5 py-0.5 rounded text-slate-300">
                100%
              </span>
            </div>
            <div className="my-1.5 flex items-baseline justify-between gap-3">
              <span className="text-sm font-extrabold text-slate-100 ltr-code whitespace-nowrap">
                N = {baseline.settled_count.toLocaleString()}
              </span>
              <span className="text-[11px] font-bold text-slate-300 ltr-code whitespace-nowrap">
                {baseline.up_pct}% UP / {baseline.down_pct}% DN
              </span>
            </div>
            <div className="w-full h-1.5 rounded-full bg-rose-500/40 overflow-hidden flex">
              <div
                className="bg-emerald-400 h-full"
                style={{ width: `${baseline.up_pct}%` }}
              />
            </div>
          </div>
        )}

        {funnel.map((step, idx) => {
          const st = step.stats;
          const isUp = st.dominant_dir === 'UP';
          const isDown = st.dominant_dir === 'DOWN';
          return (
            <React.Fragment key={step.id}>
              <div className="flex items-center justify-center shrink-0 text-slate-600">
                <ArrowLeft className="w-4 h-4" />
              </div>

              <div
                className={`min-w-[235px] max-w-[280px] shrink-0 rounded-xl p-2.5 border transition flex flex-col justify-between ${
                  !step.enabled
                    ? 'bg-obsidian-950/50 border-slate-800/70 opacity-60'
                    : isUp
                    ? 'bg-obsidian-850 border-emerald-500/40'
                    : isDown
                    ? 'bg-obsidian-850 border-rose-500/40'
                    : 'bg-obsidian-850 border-amber-500/40'
                }`}
              >
                {/* Header: Priority Index + Reorder + Toggle ON/OFF + Remove */}
                <div className="flex items-center justify-between gap-1">
                  <div className="flex items-center gap-1">
                    <span className="px-1.5 py-0.5 rounded bg-amber-500/20 text-amber-300 text-[10px] font-extrabold ltr-code">
                      #{step.step_index}
                    </span>
                    <span className="text-[11px] font-bold text-slate-200 truncate max-w-[115px]">
                      {step.persian_label}
                    </span>
                  </div>

                  <div className="flex items-center gap-0.5">
                    <button
                      type="button"
                      onClick={() => onMoveStep(idx, -1)}
                      disabled={idx === 0}
                      title="افزایش اولویت (انتقال به راست)"
                      className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-slate-100 disabled:opacity-30"
                    >
                      <ChevronRight className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onMoveStep(idx, 1)}
                      disabled={idx === funnel.length - 1}
                      title="کاهش اولویت (انتقال به چپ)"
                      className="p-1 rounded hover:bg-slate-800 text-slate-400 hover:text-slate-100 disabled:opacity-30"
                    >
                      <ChevronLeft className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onToggleStep(step.id)}
                      title={step.enabled ? 'خاموش کردن موقت فیلتر' : 'روشن کردن فیلتر'}
                      className={`p-1 rounded transition ${
                        step.enabled
                          ? 'bg-emerald-500/20 text-emerald-300 hover:bg-emerald-500/30'
                          : 'bg-slate-800 text-slate-400 hover:text-slate-200'
                      }`}
                    >
                      <Power className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => onRemoveStep(step.id)}
                      title="حذف این فیلتر"
                      className="p-1 rounded hover:bg-rose-500/20 text-slate-400 hover:text-rose-300"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {/* Exact filter condition */}
                <div
                  className="my-1.5 text-[11px] font-semibold text-amber-200/95 bg-obsidian-950/90 border border-slate-800 rounded-lg px-2 py-1 truncate ltr-code"
                  title={step.label}
                >
                  {step.label}
                </div>

                {/* Remaining N & WinRate */}
                <div className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-extrabold text-slate-100 ltr-code">
                      N = {st.settled_count.toLocaleString()}
                      <span className="text-[10px] font-normal text-slate-400 ml-1">
                        ({step.retention_pct}%)
                      </span>
                    </span>
                    <span
                      className={`font-extrabold ltr-code ${
                        isUp ? 'text-emerald-400' : isDown ? 'text-rose-400' : 'text-slate-300'
                      }`}
                    >
                      {st.win_rate_pct}% {st.dominant_dir}
                    </span>
                  </div>
                  <div className="flex items-center justify-between text-[10px] text-slate-400 ltr-code">
                    <span>UP: {st.up_pct}% ({st.up_count})</span>
                    <span>DN: {st.down_pct}% ({st.down_count})</span>
                  </div>
                  <div className="w-full h-1.5 rounded-full bg-rose-500/40 overflow-hidden flex">
                    <div
                      className="bg-emerald-400 h-full transition-all duration-300"
                      style={{ width: `${st.up_pct}%` }}
                    />
                  </div>
                </div>
              </div>
            </React.Fragment>
          );
        })}
      </div>
    </section>
  );
};

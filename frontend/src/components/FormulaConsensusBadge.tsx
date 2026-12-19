import React from 'react';
import { FormulaConsensusPayload } from '../types';

interface Props {
  consensus: FormulaConsensusPayload | null | undefined;
  activeChainId?: string | null;
  onSelectChainId?: (chainId: string) => void;
  variant?: 'dark' | 'light';
}

export const FormulaConsensusBadge: React.FC<Props> = ({
  consensus,
  activeChainId,
  onSelectChainId,
  variant = 'light',
}) => {
  if (!consensus || !consensus.formulas || consensus.formulas.length === 0) {
    return null;
  }

  const isUp = consensus.consensus_dir === 'UP';
  const isUnanimous = consensus.is_unanimous;
  const isDark = variant === 'dark';

  const mainBadgeCls = isUnanimous
    ? isUp
      ? 'bg-emerald-600 text-white border-emerald-500 shadow-2xs'
      : 'bg-rose-600 text-white border-rose-500 shadow-2xs'
    : 'bg-amber-400 text-slate-950 border-amber-500 shadow-2xs';

  return (
    <div
      data-testid={`formula-consensus-badge-${variant}`}
      className={`inline-flex flex-wrap items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] ${
        isDark
          ? 'bg-slate-950/85 border-slate-700 text-slate-100'
          : 'bg-slate-50 border-slate-200 text-slate-800'
      }`}
    >
      <span
        data-testid="formula-consensus-headline"
        className={`rounded-md border px-2 py-0.5 font-extrabold whitespace-nowrap inline-flex items-center gap-1 ${mainBadgeCls}`}
        title={
          isUnanimous
            ? 'سیگنال یکپارچه برآیند توافق کامل فرمول‌های مرجع فعال بدون نشت داده (Date < Target)'
            : 'سیگنال یکپارچه برآیند اکثریت فرمول‌های مرجع فعال — سایز ۵۰٪ در استراتژی ATM'
        }
      >
        <span>{consensus.badge_text}</span>
        {consensus.consensus_prob_pct !== undefined && (
          <span dir="ltr" className="font-mono text-[10px] opacity-95 ltr-num">
            ({consensus.consensus_prob_pct.toFixed(1)}% · 1/{consensus.total_evaluated})
          </span>
        )}
      </span>

      <div className="inline-flex flex-wrap items-center gap-1">
        {consensus.formulas.map((f) => {
          const isActive = activeChainId === f.chain_id;
          const fUp = f.predicted_dir === 'UP';
          return (
            <button
              key={f.chain_id}
              type="button"
              data-testid={`consensus-tag-${f.slot_type}`}
              onClick={() => onSelectChainId && onSelectChainId(f.chain_id)}
              title={`کلیک برای سوییچ فوری فرمول اولویت فعال به: ${f.name} (${f.up_count}U/${f.down_count}D)`}
              className={`rounded px-1.5 py-0.5 font-bold border transition inline-flex items-center gap-1 whitespace-nowrap ${
                isActive
                  ? isDark
                    ? 'bg-amber-400/20 border-amber-300 text-amber-200 ring-1 ring-amber-300/60'
                    : 'bg-sky-100 border-sky-400 text-sky-950 ring-1 ring-sky-400/40'
                  : isDark
                  ? 'bg-slate-800 hover:bg-slate-700 border-slate-700 text-slate-200'
                  : 'bg-white hover:bg-slate-100 border-slate-300 text-slate-700'
              }`}
            >
              <span>{f.short_label}:</span>
              <span
                dir="ltr"
                className={`font-mono font-extrabold ${
                  fUp
                    ? isDark
                      ? 'text-emerald-400'
                      : 'text-emerald-700'
                    : isDark
                    ? 'text-rose-400'
                    : 'text-rose-600'
                }`}
              >
                {f.predicted_dir} {Math.round(f.confidence_pct)}%
              </span>
            </button>
          );
        })}
      </div>
    </div>
  );
};

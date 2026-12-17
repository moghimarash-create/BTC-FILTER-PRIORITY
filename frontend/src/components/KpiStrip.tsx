import React, { useState } from 'react';
import { CheckCircle2, Clock, TrendingDown, TrendingUp, XCircle } from 'lucide-react';
import { KpiCardData, TargetAudit, WorkbenchQueryResponse } from '../types';

interface Props {
  kpis: WorkbenchQueryResponse['kpis'] | null;
  targetAudit: TargetAudit | null;
}

const SingleKpiCard: React.FC<{
  card: KpiCardData;
  highlight?: boolean;
  showSub30Toggle?: boolean;
}> = ({ card, highlight, showSub30Toggle }) => {
  const [use30d, setUse30d] = useState(false);
  const activeStats = showSub30Toggle && use30d && card.sub_30d ? card.sub_30d : card;
  const isUp = activeStats.dominant_dir === 'UP';
  const isDown = activeStats.dominant_dir === 'DOWN';

  return (
    <div
      className={`rounded-2xl p-3.5 border transition flex flex-col justify-between ${
        highlight
          ? 'bg-obsidian-850 border-amber-500/45 shadow-md'
          : 'bg-obsidian-900 border-slate-800/90'
      }`}
    >
      <div className="flex items-start justify-between gap-2">
        <div>
          <h3 className="text-xs font-bold text-slate-200">{card.title}</h3>
          <p className="text-[10px] text-slate-400 ltr-code mt-0.5">{card.window_label}</p>
        </div>

        {showSub30Toggle && card.sub_30d && (
          <div className="flex rounded-lg bg-obsidian-950 border border-slate-800 p-0.5 text-[10px] ltr-code">
            <button
              type="button"
              onClick={() => setUse30d(false)}
              className={`px-1.5 py-0.5 rounded ${
                !use30d ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-400'
              }`}
            >
              45d
            </button>
            <button
              type="button"
              onClick={() => setUse30d(true)}
              className={`px-1.5 py-0.5 rounded ${
                use30d ? 'bg-amber-500 text-slate-950 font-bold' : 'text-slate-400'
              }`}
            >
              30d
            </button>
          </div>
        )}
      </div>

      <div className="my-2.5 flex items-baseline justify-between gap-2">
        <div className="flex items-center gap-1.5">
          {isUp ? (
            <TrendingUp className="w-5 h-5 text-emerald-400" />
          ) : isDown ? (
            <TrendingDown className="w-5 h-5 text-rose-400" />
          ) : null}
          <span
            className={`text-2xl font-extrabold ltr-code ${
              activeStats.settled_count === 0
                ? 'text-slate-500'
                : isUp
                ? 'text-emerald-400'
                : isDown
                ? 'text-rose-400'
                : 'text-amber-300'
            }`}
          >
            {activeStats.win_rate_pct.toFixed(2)}%
          </span>
          <span
            className={`text-xs font-extrabold px-1.5 py-0.5 rounded ltr-code ${
              isUp
                ? 'bg-emerald-500/20 text-emerald-300'
                : isDown
                ? 'bg-rose-500/20 text-rose-300'
                : 'bg-slate-800 text-slate-400'
            }`}
          >
            {activeStats.dominant_dir}
          </span>
        </div>

        <span className="text-xs font-bold text-slate-200 ltr-code whitespace-nowrap">
          N = {activeStats.settled_count.toLocaleString()}
        </span>
      </div>

      <div className="space-y-1.5">
        <div className="w-full h-1.5 rounded-full bg-rose-500/35 overflow-hidden flex">
          <div
            className="bg-emerald-400 h-full transition-all duration-300"
            style={{ width: `${activeStats.up_pct}%` }}
          />
        </div>

        <div className="flex items-center justify-between text-[11px] text-slate-300 ltr-code">
          <span className="text-emerald-300 whitespace-nowrap">
            UP: {activeStats.up_count} ({activeStats.up_pct}%)
          </span>
          <span className="text-rose-300 whitespace-nowrap">
            DN: {activeStats.down_count} ({activeStats.down_pct}%)
          </span>
        </div>

        <div className="pt-1.5 border-t border-slate-800/80 flex items-center justify-between text-[11px] ltr-code">
          <span className="text-slate-400 whitespace-nowrap">
            Avg Δ:{' '}
            <strong
              className={
                activeStats.avg_price_change > 0
                  ? 'text-emerald-300'
                  : activeStats.avg_price_change < 0
                  ? 'text-rose-300'
                  : 'text-slate-300'
              }
            >
              {activeStats.avg_price_change >= 0 ? '+' : ''}
              ${activeStats.avg_price_change.toFixed(2)}
            </strong>
          </span>
          <span className="text-slate-400 whitespace-nowrap">
            Sum:{' '}
            <strong className="text-slate-200">
              {activeStats.sum_price_change >= 0 ? '+' : ''}
              ${activeStats.sum_price_change.toFixed(1)}
            </strong>
          </span>
        </div>
      </div>
    </div>
  );
};

export const KpiStrip: React.FC<Props> = ({ kpis, targetAudit }) => {
  if (!kpis) return null;

  const verdict = targetAudit?.verdict || 'UNKNOWN';

  return (
    <section id="anti-overfitting-kpis" className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-5 gap-3">
      <SingleKpiCard card={kpis.full_history} highlight />
      <SingleKpiCard card={kpis.last_365d} />
      <SingleKpiCard card={kpis.last_90d} />
      <SingleKpiCard card={kpis.last_45d} showSub30Toggle />

      {/* 5th Card: Real Target Date Verdict (WIN / LOSS / PENDING) */}
      <div
        className={`rounded-2xl p-3.5 border flex flex-col justify-between ${
          verdict === 'WIN'
            ? 'bg-emerald-950/30 border-emerald-500/50'
            : verdict === 'LOSS'
            ? 'bg-rose-950/30 border-rose-500/50'
            : verdict === 'PENDING'
            ? 'bg-sky-950/30 border-sky-500/50'
            : 'bg-obsidian-900 border-slate-800'
        }`}
      >
        <div className="flex items-start justify-between gap-2">
          <div>
            <h3 className="text-xs font-bold text-slate-200">وضعیت واقعی روز هدف</h3>
            <p className="text-xs font-extrabold text-amber-300 ltr-code mt-0.5">
              {targetAudit?.target_date || '—'}
            </p>
          </div>

          <span
            className={`px-2 py-0.5 rounded-lg text-[10px] font-bold whitespace-nowrap ${
              targetAudit?.matches_active_filter
                ? 'bg-emerald-500/20 text-emerald-300 border border-emerald-500/30'
                : 'bg-amber-500/15 text-amber-300 border border-amber-500/30'
            }`}
          >
            {targetAudit?.matches_active_filter ? 'منطبق با فیلتر' : 'خارج از فیلتر'}
          </span>
        </div>

        <div className="my-2 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {verdict === 'WIN' && (
              <>
                <CheckCircle2 className="w-6 h-6 text-emerald-400 shrink-0" />
                <span className="text-lg font-extrabold text-emerald-300 ltr-code">WIN</span>
              </>
            )}
            {verdict === 'LOSS' && (
              <>
                <XCircle className="w-6 h-6 text-rose-400 shrink-0" />
                <span className="text-lg font-extrabold text-rose-300 ltr-code">LOSS</span>
              </>
            )}
            {verdict === 'PENDING' && (
              <>
                <Clock className="w-6 h-6 text-sky-400 shrink-0" />
                <span className="text-lg font-extrabold text-sky-300 ltr-code">PENDING</span>
              </>
            )}
            {(verdict === 'NEUTRAL' || verdict === 'UNKNOWN') && (
              <span className="text-base font-bold text-slate-400 ltr-code">NEUTRAL</span>
            )}
          </div>

          <div className="text-left ltr-code">
            <div className="text-[11px] text-slate-400">
              Actual:{' '}
              <strong
                className={
                  targetAudit?.actual_dir === 'UP'
                    ? 'text-emerald-300'
                    : targetAudit?.actual_dir === 'DOWN'
                    ? 'text-rose-300'
                    : 'text-sky-300'
                }
              >
                {targetAudit?.actual_dir || '—'}
              </strong>
            </div>
            <div className="text-[11px] text-slate-400">
              Pred: <strong className="text-amber-300">{targetAudit?.predicted_dir || '—'}</strong>
            </div>
          </div>
        </div>

        <div className="space-y-1 pt-1.5 border-t border-slate-800/80 text-[11px] ltr-code">
          {targetAudit?.price_change !== null && targetAudit?.price_change !== undefined ? (
            <div className="flex items-center justify-between">
              <span className="text-slate-400">
                {targetAudit.open_price?.toFixed(2)} → {targetAudit.close_price?.toFixed(2)}
              </span>
              <strong
                className={
                  targetAudit.price_change >= 0 ? 'text-emerald-300' : 'text-rose-300'
                }
              >
                {targetAudit.price_change >= 0 ? '+' : ''}
                ${targetAudit.price_change.toFixed(2)} ({targetAudit.return_pct?.toFixed(2)}%)
              </strong>
            </div>
          ) : (
            <div className="flex items-center justify-between text-sky-300/90">
              <span>GEO: {targetAudit?.summary_badges?.['GEO-FIG'] || '—'}</span>
              <span>BCD: {targetAudit?.summary_badges?.['BCD_Phase'] || '—'}</span>
              <span>{targetAudit?.summary_badges?.['Elem_Pair'] || ''}</span>
            </div>
          )}
        </div>
      </div>
    </section>
  );
};

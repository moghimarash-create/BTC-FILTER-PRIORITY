import React, { useEffect, useMemo, useState } from 'react';
import {
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Crosshair,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Target,
  TrendingDown,
  TrendingUp,
  XCircle,
} from 'lucide-react';
import {
  KalshiBasePriceSource,
  KalshiEdgeSide,
  KalshiScalingMode,
  KalshiStrikeRow,
  KalshiTargetLevel,
  KalshiTargetsPayload,
} from '../types';
import {
  computeEdgeAndQuarterKelly,
  recomputeKalshiEmpiricalView,
} from '../utils/kalshiEngine';
import { formatPrice } from './TableBadges';

interface Props {
  kalshi: KalshiTargetsPayload | null | undefined;
  customBasePrice?: number | null;
  onChangeCustomBasePrice?: (next: number | null) => void;
  scalingMode?: KalshiScalingMode;
  onChangeScalingMode?: (mode: KalshiScalingMode) => void;
  strikeStep?: number;
  onChangeStrikeStep?: (step: number) => void;
  collapsible?: boolean;
  defaultExpanded?: boolean;
  titlePrefix?: string;
  onSelectRefDate?: (date: string) => void;
}

const PRESET_STEPS = [5, 10, 15, 20, 25];

const SOURCE_LABELS: Record<KalshiBasePriceSource, { text: string; badgeClass: string }> = {
  actual_open: {
    text: 'Open واقعی اکسل',
    badgeClass: 'bg-emerald-50 text-emerald-800 border-emerald-300',
  },
  latest_settled_close: {
    text: 'آخرین Close تسویه‌شده اکسل',
    badgeClass: 'bg-sky-50 text-sky-800 border-sky-300',
  },
  user_override: {
    text: 'دستی کاربر',
    badgeClass: 'bg-amber-100 text-amber-950 border-amber-400',
  },
};

function formatSignedPct(pct: number | null | undefined): string {
  if (pct === null || pct === undefined || Number.isNaN(pct)) return '—';
  return `${pct >= 0 ? '+' : ''}${pct.toFixed(2)}%`;
}

function formatSignedUsd(delta: number | null | undefined): string {
  if (delta === null || delta === undefined || Number.isNaN(delta)) return '—';
  const sign = delta >= 0 ? '+' : '-';
  return `${sign}$${Math.abs(delta).toLocaleString('en-US', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export const KalshiTargetLadderPanel: React.FC<Props> = ({
  kalshi,
  customBasePrice,
  onChangeCustomBasePrice,
  scalingMode: controlledScalingMode,
  onChangeScalingMode,
  strikeStep: controlledStrikeStep,
  onChangeStrikeStep,
  collapsible = false,
  defaultExpanded = true,
  titlePrefix,
  onSelectRefDate,
}) => {
  const [expanded, setExpanded] = useState<boolean>(defaultExpanded);

  // Support both controlled (shared across App) and uncontrolled (inline per-day Weekly drilldown) modes
  const [localBaseOverride, setLocalBaseOverride] = useState<number | null>(null);
  const [localScalingMode, setLocalScalingMode] = useState<KalshiScalingMode>('pct');
  const [localStrikeStep, setLocalStrikeStep] = useState<number>(10);

  const effCustomBase =
    customBasePrice !== undefined ? customBasePrice : localBaseOverride;
  const setEffCustomBase = onChangeCustomBasePrice || setLocalBaseOverride;

  const effScalingMode = controlledScalingMode ?? localScalingMode;
  const setEffScalingMode = onChangeScalingMode || setLocalScalingMode;

  const effStrikeStep = controlledStrikeStep ?? localStrikeStep;
  const setEffStrikeStep = onChangeStrikeStep || setLocalStrikeStep;

  const [p0Draft, setP0Draft] = useState<string>('');
  const [customStepDraft, setCustomStepDraft] = useState<string>('');
  const [customStrikeInput, setCustomStrikeInput] = useState<string>('');
  const [customMarketCents, setCustomMarketCents] = useState<string>('');
  const [marketPricesByStrike, setMarketPricesByStrike] = useState<Record<string, string>>({});
  const [edgeSide, setEdgeSide] = useState<KalshiEdgeSide>(
    kalshi?.predicted_dir === 'DOWN' ? 'NO' : 'YES'
  );

  // Auto-sync Edge Side default to predicted_dir (YES for UP, NO for DOWN) when target day or signal direction changes
  useEffect(() => {
    if (!kalshi) return;
    setEdgeSide(kalshi.predicted_dir === 'DOWN' ? 'NO' : 'YES');
  }, [kalshi?.target_date, kalshi?.predicted_dir]);

  const parsedCustomStrike = useMemo(() => {
    const n = Number(customStrikeInput);
    return Number.isFinite(n) && n > 0 ? n : null;
  }, [customStrikeInput]);

  const view = useMemo(
    () =>
      recomputeKalshiEmpiricalView(kalshi, {
        customBasePrice: effCustomBase,
        scalingMode: effScalingMode,
        strikeStep: effStrikeStep,
        customStrike: parsedCustomStrike,
      }),
    [kalshi, effCustomBase, effScalingMode, effStrikeStep, parsedCustomStrike]
  );

  useEffect(() => {
    if (view) {
      setP0Draft(String(view.base_price));
    }
  }, [view?.base_price, kalshi?.target_date]);

  if (!kalshi || !view) return null;

  const isUp = kalshi.predicted_dir === 'UP';
  const isSettled =
    (kalshi.actual_dir === 'UP' || kalshi.actual_dir === 'DOWN') &&
    kalshi.actual_close_price !== null;
  const srcMeta = SOURCE_LABELS[view.base_price_source];

  const handleP0InputChange = (raw: string) => {
    setP0Draft(raw);
    const trimmed = raw.trim();
    if (!trimmed) {
      setEffCustomBase(null);
      return;
    }
    const parsed = Number(trimmed);
    if (Number.isFinite(parsed) && parsed > 0) {
      if (Math.abs(parsed - view.default_base_price) < 0.005) {
        setEffCustomBase(null);
      } else {
        setEffCustomBase(parsed);
      }
    }
  };

  const handleResetP0 = () => {
    setEffCustomBase(null);
    setP0Draft(String(view.default_base_price));
  };

  const handleCustomStepChange = (raw: string) => {
    setCustomStepDraft(raw);
    const n = Number(raw);
    if (Number.isFinite(n) && n > 0) {
      setEffStrikeStep(n);
    }
  };

  const renderHitBadge = (level: KalshiTargetLevel | null, isAdverseCard = false) => {
    if (!isSettled || !level || level.hit === null) return null;
    if (level.hit) {
      return (
        <span
          className={`inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-extrabold border ${
            isAdverseCard
              ? 'bg-rose-100 text-rose-800 border-rose-300'
              : 'bg-emerald-100 text-emerald-800 border-emerald-300'
          }`}
          title={`تسویه واقعی ۱۷:۰۰ اکسل: $${formatPrice(kalshi.actual_close_price)}`}
        >
          <CheckCircle2 className="h-3 w-3" />
          <span>✓ اصابت کرد</span>
        </span>
      );
    }
    return (
      <span
        className="inline-flex items-center gap-0.5 rounded px-1.5 py-0.5 text-[10px] font-bold bg-slate-100 text-slate-600 border border-slate-300"
        title={`تسویه واقعی ۱۷:۰۰ اکسل: $${formatPrice(kalshi.actual_close_price)}`}
      >
        <XCircle className="h-3 w-3 text-slate-400" />
        <span>✕ نرسید</span>
      </span>
    );
  };

  const renderStrikeRow = (row: KalshiStrikeRow, isCustomRow = false) => {
    const key = isCustomRow ? 'custom' : String(row.strike);
    const rawMkt = isCustomRow ? customMarketCents : marketPricesByStrike[key] || '';
    const fairForSelectedSide = edgeSide === 'YES' ? row.fair_yes_cents : row.fair_no_cents;
    const edgeCalc = computeEdgeAndQuarterKelly(fairForSelectedSide, rawMkt);

    const hasTp2 = row.tags.includes('TP2');
    const hasTp1 = row.tags.includes('TP1');
    const hasTp3 = row.tags.includes('TP3');
    const hasP0 = row.tags.includes('P0');
    const hasAdv = row.tags.includes('ADV');

    const rowBg = edgeCalc.isPositiveEv
      ? 'bg-emerald-50/80 hover:bg-emerald-100/60'
      : isCustomRow
      ? 'bg-sky-50/70'
      : hasTp2
      ? 'bg-amber-50/80 hover:bg-amber-100/50'
      : hasP0
      ? 'bg-slate-50/90 hover:bg-slate-100/70'
      : 'bg-white hover:bg-slate-50/80';

    const sidePassCount = edgeSide === 'YES' ? row.above_count : row.below_count;

    return (
      <tr key={key} className={`transition-colors ${rowBg}`}>
        {/* 1. Strike Level K */}
        <td className="px-2.5 py-2 whitespace-nowrap">
          <div className="flex items-center gap-1.5 flex-wrap">
            {isCustomRow ? (
              <div className="inline-flex items-center gap-1">
                <span className="text-[10px] font-extrabold text-sky-800 bg-sky-100 border border-sky-300 rounded px-1.5 py-0.5">
                  تست دلخواه
                </span>
                <span dir="ltr" className="ltr-num font-extrabold text-slate-900 text-xs">
                  ${formatPrice(row.strike)}
                </span>
              </div>
            ) : (
              <span dir="ltr" className="ltr-num font-extrabold text-slate-900 text-xs">
                ${formatPrice(row.strike)}
              </span>
            )}

            <span
              dir="ltr"
              className={`ltr-num text-[10px] font-semibold ${
                row.offset_from_p0 > 0
                  ? 'text-emerald-700'
                  : row.offset_from_p0 < 0
                  ? 'text-rose-600'
                  : 'text-slate-500'
              }`}
            >
              ({row.offset_from_p0 >= 0 ? '+' : ''}
              {row.offset_from_p0.toFixed(1)}$ · {formatSignedPct(row.offset_pct)})
            </span>

            {hasP0 && (
              <span className="rounded bg-slate-800 text-slate-100 px-1.5 py-0.2 font-mono text-[9px] font-bold">
                P₀ Center
              </span>
            )}
            {hasTp1 && (
              <span className="rounded bg-teal-100 text-teal-900 border border-teal-300 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ≈ TP1
              </span>
            )}
            {hasTp2 && (
              <span className="rounded bg-amber-300 text-amber-950 border border-amber-400 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ★ TP2
              </span>
            )}
            {hasTp3 && (
              <span className="rounded bg-indigo-100 text-indigo-900 border border-indigo-300 px-1.5 py-0.2 font-mono text-[9px] font-extrabold">
                ≈ TP3
              </span>
            )}
            {hasAdv && (
              <span className="rounded bg-rose-100 text-rose-800 border border-rose-300 px-1.5 py-0.2 font-mono text-[9px] font-bold">
                Adverse
              </span>
            )}
          </div>
        </td>

        {/* 2. Twins Crossing Count (x / N) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div dir="ltr" className="inline-flex items-center gap-1.5 font-mono text-xs">
            <span className="font-extrabold text-slate-900">
              {sidePassCount} / {row.total_count}
            </span>
            <span className="text-[10px] text-slate-500">
              (≥K:{row.above_count} · &lt;K:{row.below_count})
            </span>
          </div>
        </td>

        {/* 3. Fair Value YES Above K (¢ / %) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div
            dir="ltr"
            className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-xs ${
              edgeSide === 'YES'
                ? 'bg-emerald-50 border border-emerald-200 font-extrabold text-emerald-900'
                : 'text-emerald-800 font-semibold'
            }`}
          >
            <span>{row.fair_yes_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-emerald-700/80">({row.prob_above.toFixed(1)}%)</span>
            {isSettled && row.actual_settled_above === true && (
              <span className="text-[10px] text-emerald-700 font-extrabold" title="در تسویه واقعی ۱۷:۰۰ بالای K بسته شد">
                ✓
              </span>
            )}
          </div>
        </td>

        {/* 4. Fair Value NO Below K (¢ / %) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div
            dir="ltr"
            className={`inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-mono text-xs ${
              edgeSide === 'NO'
                ? 'bg-rose-50 border border-rose-200 font-extrabold text-rose-900'
                : 'text-rose-800 font-semibold'
            }`}
          >
            <span>{row.fair_no_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-rose-700/80">({row.prob_below.toFixed(1)}%)</span>
            {isSettled && row.actual_settled_above === false && (
              <span className="text-[10px] text-rose-700 font-extrabold" title="در تسویه واقعی ۱۷:۰۰ زیر K بسته شد">
                ✓
              </span>
            )}
          </div>
        </td>

        {/* 5. Range / Bracket [K, K + Step) (¢ / %) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div dir="ltr" className="font-mono text-[11px] text-slate-700 flex items-center justify-center gap-1">
            <span className="text-[10px] text-slate-400">
              [{row.strike}, {row.bracket_upper})
            </span>
            <span className="font-bold text-slate-800">{row.fair_bracket_cents.toFixed(1)}¢</span>
            <span className="text-[10px] text-slate-500">
              ({row.bracket_count}/{row.total_count})
            </span>
            {isSettled && row.actual_in_bracket && (
              <span className="rounded bg-amber-200 text-amber-950 px-1 text-[9px] font-extrabold">
                ★ تسویه
              </span>
            )}
          </div>
        </td>

        {/* 6. Optional Kalshi Market Price Input (¢) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          <div dir="ltr" className="inline-flex items-center gap-1">
            <input
              type="number"
              min={1}
              max={99}
              step="any"
              value={rawMkt}
              onChange={(e) => {
                const v = e.target.value;
                if (isCustomRow) setCustomMarketCents(v);
                else setMarketPricesByStrike((prev) => ({ ...prev, [key]: v }));
              }}
              placeholder={`${edgeSide} ¢`}
              aria-label={`Kalshi ${edgeSide} market cents for strike ${row.strike}`}
              className="h-7 w-20 rounded border border-slate-300 bg-white px-2 font-mono text-xs font-bold text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-1 focus:ring-sky-600 text-center"
            />
            <span className="font-mono text-[11px] text-slate-400">¢</span>
          </div>
        </td>

        {/* 7. Live Edge (¢) & Quarter-Kelly (%) */}
        <td className="px-2.5 py-2 text-center whitespace-nowrap">
          {edgeCalc.valid && edgeCalc.edgeCents !== null && edgeCalc.quarterKellyPct !== null ? (
            edgeCalc.isPositiveEv ? (
              <div
                dir="ltr"
                className="inline-flex items-center gap-1.5 rounded-md bg-emerald-600 text-white px-2.5 py-0.5 font-mono text-[11px] font-extrabold shadow-2xs"
              >
                <span>+EV</span>
                <span>+{edgeCalc.edgeCents.toFixed(1)}¢</span>
                <span className="opacity-75">|</span>
                <span>¼Kelly: {edgeCalc.quarterKellyPct.toFixed(1)}%</span>
              </div>
            ) : (
              <div
                dir="ltr"
                className="inline-flex items-center gap-1.5 rounded-md bg-slate-100 border border-slate-300 text-slate-600 px-2 py-0.5 font-mono text-[11px] font-semibold"
              >
                <span>{edgeCalc.edgeCents.toFixed(1)}¢</span>
                <span className="text-slate-400">|</span>
                <span>0.0% (No Bet)</span>
              </div>
            )
          ) : (
            <span className="text-[11px] text-slate-400">قیمت ¢ وارد کنید</span>
          )}
        </td>
      </tr>
    );
  };

  return (
    <section
      data-testid="kalshi-target-ladder-panel"
      className="rounded-xl border border-slate-200 bg-white shadow-xs overflow-hidden"
    >
      {/* Header / Collapsible Summary Bar */}
      <div
        onClick={collapsible ? () => setExpanded((v) => !v) : undefined}
        className={`px-3.5 py-2.5 bg-gradient-to-l from-slate-50 via-amber-50/40 to-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 ${
          collapsible ? 'cursor-pointer hover:bg-amber-50/60 transition-colors' : ''
        }`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <Target className="h-4 w-4 text-amber-600 shrink-0" />
          <h3 className="text-xs sm:text-sm font-extrabold text-slate-900">
            {titlePrefix
              ? `${titlePrefix} · `
              : ''}
            تارگت پرایس ۳ پله‌ای باربل و نردبان ارزش منصفانه استرایک ۱۷:۰۰ کالشی (17:00 ET)
          </h3>

          <span
            dir="ltr"
            className={`inline-flex items-center gap-1 rounded px-2 py-0.5 font-mono text-[11px] font-extrabold ${
              isUp
                ? 'bg-emerald-100 text-emerald-800 border border-emerald-300'
                : 'bg-rose-100 text-rose-800 border border-rose-300'
            }`}
          >
            {isUp ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
            <span>{kalshi.predicted_dir}</span>
          </span>

          <span className="inline-flex items-center gap-1 rounded bg-sky-50 border border-sky-200 px-2 py-0.5 text-[10px] font-bold text-sky-900">
            <ShieldCheck className="h-3 w-3 text-sky-600" />
            <span>
              <span className="ltr-num">N={kalshi.total_twins}</span> همزاد بدون نشت (
              <span className="ltr-num">Date &lt; {kalshi.target_date}</span>)
            </span>
          </span>

          {/* Quick Inline Summary Pills (Always Visible Even When Collapsed!) */}
          {view.tp2 && (
            <div
              dir="ltr"
              className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 text-amber-300 px-2.5 py-0.5 font-mono text-[11px] font-extrabold"
            >
              <span>P₀: ${formatPrice(view.base_price)}</span>
              <span className="text-slate-500">➔</span>
              <span>
                TP2 ★ ${formatPrice(view.tp2.price)} ({formatSignedPct(view.tp2.pct)})
              </span>
            </div>
          )}
        </div>

        <div className="flex items-center gap-2">
          {isSettled && (
            <span className="rounded bg-slate-100 border border-slate-300 px-2 py-0.5 text-[11px] font-bold text-slate-800 inline-flex items-center gap-1">
              <span>تسویه واقعی ۱۷:۰۰:</span>
              <span className="ltr-num font-extrabold">${formatPrice(kalshi.actual_close_price)}</span>
            </span>
          )}
          {collapsible && (
            <button
              type="button"
              className="h-7 px-2.5 rounded-md border border-slate-300 bg-white text-[11px] font-bold text-slate-700 inline-flex items-center gap-1"
            >
              <span>{expanded ? 'بستن پنل کالشی' : 'بازکردن تارگت و استرایک کالشی'}</span>
              {expanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
          )}
        </div>
      </div>

      {expanded && (
        <div className="p-3.5 space-y-3.5">
          {/* 1. Top Control Bar: Base Price P0 + Source Badge | Scaling Mode Switch | Strike Step Buttons | Edge Side Switch */}
          <div className="flex flex-wrap items-center justify-between gap-2.5 rounded-lg border border-slate-200 bg-slate-50/90 p-2.5 text-xs">
            {/* Base Price P0 Quick Edit + Source Indicator */}
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-extrabold text-slate-800">قیمت پایه ۱۷:۰۰ (P₀ $):</span>
              <input
                dir="ltr"
                type="number"
                step="0.1"
                min={0.01}
                value={p0Draft}
                onChange={(e) => handleP0InputChange(e.target.value)}
                data-testid="kalshi-p0-input"
                className="h-7 w-28 rounded-md border border-amber-400 bg-white px-2 font-mono text-xs font-extrabold text-slate-900 focus:outline-none focus:ring-1 focus:ring-amber-500"
              />

              <span className={`rounded border px-2 py-0.5 text-[10px] font-bold ${srcMeta.badgeClass}`}>
                {srcMeta.text}
                {view.base_price_source === 'latest_settled_close' && kalshi.latest_settled_date
                  ? ` (${kalshi.latest_settled_date})`
                  : ''}
              </span>

              {view.base_price_source === 'user_override' && (
                <button
                  type="button"
                  onClick={handleResetP0}
                  data-testid="kalshi-reset-p0-btn"
                  className="h-7 px-2 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-[11px] font-bold text-slate-700 inline-flex items-center gap-1"
                  title={`بازگشت به مقدار پیش‌فرض اکسل ($${formatPrice(view.default_base_price)})`}
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>پیش‌فرض اکسل</span>
                </button>
              )}
            </div>

            {/* Two-State Scaling Mode Toggle: Return_Pct (Recommended) vs Raw Dollar Price_Change */}
            <div className="inline-flex rounded-lg border border-slate-300 bg-white p-0.5 text-[11px]">
              <button
                type="button"
                data-testid="kalshi-mode-pct-btn"
                onClick={() => setEffScalingMode('pct')}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  effScalingMode === 'pct'
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                مقیاس درصدی (Return_Pct ★ پیشنهادی)
              </button>
              <button
                type="button"
                data-testid="kalshi-mode-dollar-btn"
                onClick={() => setEffScalingMode('dollar')}
                className={`px-2.5 py-1 rounded-md font-bold transition-colors ${
                  effScalingMode === 'dollar'
                    ? 'bg-slate-900 text-amber-300 shadow-2xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                تغییر دلاری خام (Price_Change)
              </button>
            </div>

            {/* Strike Step Quick Buttons ($5, $10, $15, $20, $25 + Custom Step Input) */}
            <div className="flex flex-wrap items-center gap-1">
              <span className="text-[11px] font-bold text-slate-600 ml-1">گام استرایک:</span>
              {PRESET_STEPS.map((st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => {
                    setCustomStepDraft('');
                    setEffStrikeStep(st);
                  }}
                  className={`h-7 px-2 rounded border font-mono text-[11px] font-extrabold transition ${
                    Math.abs(effStrikeStep - st) < 1e-6 && !customStepDraft
                      ? 'bg-sky-700 text-white border-sky-700'
                      : 'bg-white text-slate-700 border-slate-300 hover:bg-slate-100'
                  }`}
                >
                  ${st}
                </button>
              ))}
              <input
                dir="ltr"
                type="number"
                min={0.05}
                step="any"
                value={customStepDraft}
                onChange={(e) => handleCustomStepChange(e.target.value)}
                placeholder="دلخواه $"
                title="گام استرایک دلخواه (متناسب با GOLD / SILVER / BTC)"
                className="h-7 w-18 rounded border border-slate-300 bg-white px-1.5 font-mono text-[11px] font-bold text-slate-800 focus:outline-none focus:ring-1 focus:ring-sky-600"
              />
            </div>
          </div>

          {/* 2. Row of 4 Empirical Barbell Summary Cards */}
          {kalshi.total_twins === 0 || !view.tp1 || !view.tp2 || !view.tp3 ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-xs text-amber-900 font-semibold">
              برای ترکیب فیلتر فعلی هیچ ردیف تسویه‌شده‌ای با شرط <span dir="ltr" className="font-mono">Date &lt; {kalshi.target_date}</span> در دیتابیس یافت نشد.
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-2.5">
              {/* Card 1: TP1 · Conservative Anchor (P25) */}
              <div
                data-testid="kalshi-card-tp1"
                className="rounded-xl border border-teal-200 bg-teal-50/55 p-3 flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-teal-950">TP1 · لنگر امن (P25)</div>
                    <div className="text-[10px] text-teal-800/85 mt-0.5">
                      در ۷۵٪ روزهای هم‌جهت ({kalshi.aligned_count} ردیف) لمس شده
                    </div>
                  </div>
                  {renderHitBadge(view.tp1)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-lg sm:text-xl font-extrabold text-teal-950">
                    ${formatPrice(view.tp1.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp1.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp1.pct)} ({formatSignedUsd(view.tp1.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-teal-200/70 flex items-center justify-between text-[10px] text-teal-900/90">
                  <span>مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp1!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-bold ${
                      onSelectRefDate ? 'hover:underline text-sky-800 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp1.ref_date} ({formatSignedPct(view.tp1.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp1.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 2: TP2 · Primary 17:00 Median Settlement (P50 — Highlighted Primary Card) */}
              <div
                data-testid="kalshi-card-tp2"
                className={`rounded-xl border-2 p-3 flex flex-col justify-between gap-2 shadow-xs ${
                  isUp
                    ? 'border-emerald-500 bg-gradient-to-b from-emerald-50/90 to-amber-50/50'
                    : 'border-rose-500 bg-gradient-to-b from-rose-50/85 to-amber-50/50'
                }`}
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-slate-950 flex items-center gap-1">
                      <span className="rounded bg-amber-400 text-slate-950 px-1.5 py-0.2 font-mono text-[10px]">
                        ★ TP2
                      </span>
                      <span>تارگت میانه ۱۷:۰۰ (Median)</span>
                    </div>
                    <div className="text-[10px] text-slate-700 mt-0.5 font-medium">
                      محتمل‌ترین نقطه تسویه ۱۷:۰۰ (مقاوم به پرت خبری)
                    </div>
                  </div>
                  {renderHitBadge(view.tp2)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-xl sm:text-2xl font-extrabold text-slate-950">
                    ${formatPrice(view.tp2.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp2.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp2.pct)} ({formatSignedUsd(view.tp2.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-slate-300/70 flex items-center justify-between text-[10px] text-slate-800">
                  <span className="font-semibold">مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp2!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-extrabold ${
                      onSelectRefDate ? 'hover:underline text-sky-900 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp2.ref_date} ({formatSignedPct(view.tp2.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp2.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 3: TP3 · Sniper Stretch (P75) */}
              <div
                data-testid="kalshi-card-tp3"
                className="rounded-xl border border-indigo-200 bg-indigo-50/55 p-3 flex flex-col justify-between gap-2"
              >
                <div className="flex items-start justify-between gap-1.5">
                  <div>
                    <div className="text-xs font-extrabold text-indigo-950 flex items-center gap-1">
                      <Crosshair className="h-3.5 w-3.5 text-indigo-700" />
                      <span>TP3 · اسنایپر باربل (P75)</span>
                    </div>
                    <div className="text-[10px] text-indigo-900/80 mt-0.5">
                      شکار استرایک‌های دور و ارزان کالشی
                      {view.best_twin ? ` · سقف: $${formatPrice(view.best_twin.price)}` : ''}
                    </div>
                  </div>
                  {renderHitBadge(view.tp3)}
                </div>

                <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                  <span className="ltr-num text-lg sm:text-xl font-extrabold text-indigo-950">
                    ${formatPrice(view.tp3.price)}
                  </span>
                  <span
                    className={`ltr-num text-xs font-extrabold ${
                      view.tp3.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                    }`}
                  >
                    {formatSignedPct(view.tp3.pct)} ({formatSignedUsd(view.tp3.delta)})
                  </span>
                </div>

                <div className="pt-1.5 border-t border-indigo-200/70 flex items-center justify-between text-[10px] text-indigo-950/90">
                  <span>مرجع اکسل:</span>
                  <button
                    type="button"
                    disabled={!onSelectRefDate}
                    onClick={() => onSelectRefDate && onSelectRefDate(view.tp3!.ref_date)}
                    dir="ltr"
                    className={`font-mono font-bold ${
                      onSelectRefDate ? 'hover:underline text-sky-800 cursor-pointer' : ''
                    }`}
                  >
                    {view.tp3.ref_date} ({formatSignedPct(view.tp3.ref_return_pct)} /{' '}
                    {formatSignedUsd(view.tp3.ref_price_change)})
                  </button>
                </div>
              </div>

              {/* Card 4: Adverse Bound (Opposing Twins P50 or Pure Subset Floor) */}
              {view.adverse_bound && (
                <div
                  data-testid="kalshi-card-adverse"
                  className={`rounded-xl border p-3 flex flex-col justify-between gap-2 ${
                    view.adverse_bound.is_pure_fallback
                      ? 'border-emerald-200 bg-emerald-50/40'
                      : 'border-rose-200 bg-rose-50/55'
                  }`}
                >
                  <div className="flex items-start justify-between gap-1.5">
                    <div>
                      <div className="text-xs font-extrabold text-slate-900 flex items-center gap-1">
                        <ShieldAlert
                          className={`h-3.5 w-3.5 ${
                            view.adverse_bound.is_pure_fallback ? 'text-emerald-700' : 'text-rose-600'
                          }`}
                        />
                        <span>مرز خلاف‌جهت (Adverse)</span>
                      </div>
                      <div className="text-[10px] text-slate-600 mt-0.5">
                        {view.adverse_bound.is_pure_fallback
                          ? 'زیرمجموعه ۱۰۰٪ خالص (۰ مخالف) · کف هم‌جهت'
                          : `میانه ${view.adverse_bound.adverse_count} ردیف مخالف در زیرمجموعه`}
                      </div>
                    </div>
                    {renderHitBadge(view.adverse_bound, !view.adverse_bound.is_pure_fallback)}
                  </div>

                  <div dir="ltr" className="flex items-baseline justify-between gap-2 pt-1">
                    <span className="ltr-num text-lg sm:text-xl font-extrabold text-slate-900">
                      ${formatPrice(view.adverse_bound.price)}
                    </span>
                    <span
                      className={`ltr-num text-xs font-extrabold ${
                        view.adverse_bound.delta >= 0 ? 'text-emerald-700' : 'text-rose-700'
                      }`}
                    >
                      {formatSignedPct(view.adverse_bound.pct)} ({formatSignedUsd(view.adverse_bound.delta)})
                    </span>
                  </div>

                  <div className="pt-1.5 border-t border-slate-200/80 flex items-center justify-between text-[10px] text-slate-700">
                    <span>مرجع اکسل:</span>
                    <span dir="ltr" className="font-mono font-bold">
                      {view.adverse_bound.ref_date} ({formatSignedPct(view.adverse_bound.ref_return_pct)} /{' '}
                      {formatSignedUsd(view.adverse_bound.ref_price_change)})
                    </span>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 3. Interactive 17:00 ET Strike Fair-Value Ladder Table */}
          {kalshi.total_twins > 0 && (
            <div className="rounded-xl border border-slate-200 overflow-hidden">
              {/* Table Top Toolbar: Unbiased Denominator Note + Edge Side Switch + Custom Strike Input */}
              <div className="px-3 py-2 bg-slate-50 border-b border-slate-200 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-extrabold text-slate-800">
                    جدول نردبان استرایک ۱۷:۰۰ کالشی (17:00 ET Strike Fair-Value Ladder)
                  </span>
                  <span
                    dir="ltr"
                    className="rounded bg-white border border-slate-300 px-2 py-0.5 font-mono text-[10px] font-bold text-slate-700"
                  >
                    N = {kalshi.total_twins} ({kalshi.up_twins} UP + {kalshi.down_twins} DOWN)
                  </span>
                </div>

                <div className="flex flex-wrap items-center gap-2">
                  {/* Edge Side Switch: YES (Above K) vs NO (Below K) */}
                  <div className="inline-flex items-center gap-1 rounded-lg border border-slate-300 bg-white p-0.5 text-[11px]">
                    <span className="px-1.5 text-slate-600 font-bold">سمت محاسبه Edge:</span>
                    <button
                      type="button"
                      data-testid="kalshi-edge-side-yes"
                      onClick={() => setEdgeSide('YES')}
                      className={`px-2 py-0.5 rounded font-extrabold transition ${
                        edgeSide === 'YES'
                          ? 'bg-emerald-600 text-white'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      قرارداد YES (≥ K)
                    </button>
                    <button
                      type="button"
                      data-testid="kalshi-edge-side-no"
                      onClick={() => setEdgeSide('NO')}
                      className={`px-2 py-0.5 rounded font-extrabold transition ${
                        edgeSide === 'NO'
                          ? 'bg-rose-600 text-white'
                          : 'text-slate-600 hover:text-slate-900'
                      }`}
                    >
                      قرارداد NO (&lt; K)
                    </button>
                  </div>

                  {/* Quick Custom Strike Tester */}
                  <div className="inline-flex items-center gap-1 rounded-lg border border-sky-300 bg-sky-50/70 px-2 py-0.5">
                    <span className="text-[11px] font-bold text-sky-900">تست استرایک دلخواه:</span>
                    <input
                      dir="ltr"
                      type="number"
                      step="any"
                      min={0.01}
                      value={customStrikeInput}
                      onChange={(e) => setCustomStrikeInput(e.target.value)}
                      placeholder={`مثلاً ${view.k_center}`}
                      data-testid="kalshi-custom-strike-input"
                      className="h-6 w-24 rounded border border-sky-300 bg-white px-1.5 font-mono text-[11px] font-bold text-slate-900 focus:outline-none focus:ring-1 focus:ring-sky-600"
                    />
                    {customStrikeInput && (
                      <button
                        type="button"
                        onClick={() => {
                          setCustomStrikeInput('');
                          setCustomMarketCents('');
                        }}
                        className="text-slate-400 hover:text-rose-600 font-bold px-1"
                        title="پاک‌کردن استرایک دلخواه"
                      >
                        ×
                      </button>
                    )}
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto">
                <table className="w-full text-xs text-right border-collapse" dir="rtl">
                  <thead className="bg-slate-100 border-b border-slate-200 text-slate-700 text-[11px] font-extrabold">
                    <tr>
                      <th className="px-2.5 py-2 text-right">سطح استرایک (K)</th>
                      <th className="px-2.5 py-2 text-center">
                        عبور همزادها ({edgeSide === 'YES' ? '≥ K' : '< K'} از N)
                      </th>
                      <th className="px-2.5 py-2 text-center text-emerald-800">
                        ارزش منصفانه YES بالای K (¢ / %)
                      </th>
                      <th className="px-2.5 py-2 text-center text-rose-800">
                        ارزش منصفانه NO زیر K (¢ / %)
                      </th>
                      <th className="px-2.5 py-2 text-center">
                        داخل براکت [K , K+{view.strike_step}) (¢ / %)
                      </th>
                      <th className="px-2.5 py-2 text-center">
                        قیمت بازار کالشی ({edgeSide} ¢)
                      </th>
                      <th className="px-2.5 py-2 text-center">
                        برتری Edge (¢) و ۱/۴ کلی (Quarter-Kelly %)
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {view.custom_strike_eval && renderStrikeRow(view.custom_strike_eval, true)}
                    {view.strike_ladder.map((stRow) => renderStrikeRow(stRow, false))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
};

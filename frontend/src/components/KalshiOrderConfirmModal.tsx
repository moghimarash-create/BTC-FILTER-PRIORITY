import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  ShieldCheck,
  Target,
  X,
  Zap,
} from 'lucide-react';
import { api } from '../api';
import {
  KalshiExecutionMode,
  KalshiOrderbookResponse,
} from '../types';
import {
  computeKalshiFeeAdjustedMetrics,
  previewKalshiV2OrderConversion,
} from '../utils/kalshiEngine';

export interface SingleOrderDraft {
  kind: 'single';
  ticker: string;
  strikeDisplay: string;
  side: 'YES' | 'NO';
  action: 'buy' | 'sell';
  count: number;
  priceCents: number;
  fairCents: number;
  enableAutoTp: boolean;
  autoTpCents: number;
  targetDate?: string;
  predictedDir?: string;
  strikeType?: string | null;
  floorStrike?: number | null;
  capStrike?: number | null;
  totalTwins?: number | null;
  winTwins?: number | null;
  require3of3Lock?: boolean;
  consensusAgreeCount?: number | null;
  consensusTotalEvaluated?: number | null;
  duplicateWarning?: string | null;
}

export interface BarbellLegDraft {
  role: string;
  roleLabel: string;
  weightPct?: number;
  ticker: string;
  strikeDisplay: string;
  side: 'YES' | 'NO';
  count: number;
  priceCents: number;
  currentAskCents?: number | null;
  bidCents?: number | null;
  fairCents: number;
  enableAutoTp: boolean;
  autoTpCents: number;
  isRestingMakerLimit?: boolean;
  cancelAfterEt?: string | null;
  freerollContracts?: number;
  runnerContracts?: number;
  evPerDollarPct?: number;
  exitStrategy?: string;
  strikeType?: string | null;
  nominalStrike?: number | null;
  floorStrike?: number | null;
  capStrike?: number | null;
  totalTwins?: number | null;
  winTwins?: number | null;
}

export interface BarbellOrderDraft {
  kind: 'barbell';
  targetDate?: string;
  predictedDir?: string;
  timeframe?: 'daily' | 'weekly';
  chainId?: string;
  splitLabel?: string;
  consensusBadgeText?: string;
  effectiveMultiplier?: number;
  useDualPullbackV1?: boolean;
  useStrategy4?: boolean;
  autoTpEnabled?: boolean;
  makerFirstEnabled?: boolean;
  legs: BarbellLegDraft[];
}

export type OrderModalDraft = SingleOrderDraft | BarbellOrderDraft;

interface Props {
  isOpen: boolean;
  mode: KalshiExecutionMode;
  maxOrderUsd: number;
  draft: OrderModalDraft | null;
  onClose: () => void;
  onExecuted: (message: string) => void;
}

export const KalshiOrderConfirmModal: React.FC<Props> = ({
  isOpen,
  mode,
  maxOrderUsd,
  draft,
  onClose,
  onExecuted,
}) => {
  const [count, setCount] = useState<number>(1);
  const [priceCents, setPriceCents] = useState<number>(50);
  const [timeInForce, setTimeInForce] = useState<
    'good_till_canceled' | 'immediate_or_cancel' | 'fill_or_kill'
  >('good_till_canceled');
  const [enableAutoTp, setEnableAutoTp] = useState<boolean>(false);
  const [autoTpCents, setAutoTpCents] = useState<number>(65);
  const [orderbook, setOrderbook] = useState<KalshiOrderbookResponse | null>(null);
  const [loadingOb, setLoadingOb] = useState<boolean>(false);
  const [submitting, setSubmitting] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen || !draft) return;
    setErrorMsg(null);
    if (draft.kind === 'single') {
      setCount(Math.max(1, Math.floor(draft.count || 1)));
      setPriceCents(Math.min(99, Math.max(1, Math.round(draft.priceCents || 50))));
      setEnableAutoTp(Boolean(draft.enableAutoTp && draft.action === 'buy'));
      setAutoTpCents(
        Math.min(99, Math.max(2, Math.round(draft.autoTpCents || Math.max(draft.priceCents + 5, draft.fairCents))))
      );
      setTimeInForce('good_till_canceled');

      setLoadingOb(true);
      api
        .getKalshiOrderbook(draft.ticker)
        .then((ob) => setOrderbook(ob))
        .catch(() => setOrderbook(null))
        .finally(() => setLoadingOb(false));
    } else {
      setOrderbook(null);
    }
  }, [isOpen, draft]);

  const singleMetrics = useMemo(() => {
    if (!draft || draft.kind !== 'single') return null;
    return computeKalshiFeeAdjustedMetrics({
      fairCents: draft.fairCents,
      priceCents,
      contracts: count,
      isMaker: draft.action === 'sell',
    });
  }, [draft, priceCents, count]);

  const singleV2Preview = useMemo(() => {
    if (!draft || draft.kind !== 'single') return null;
    return previewKalshiV2OrderConversion({
      action: draft.action,
      outcome: draft.side,
      priceCents,
      count,
    });
  }, [draft, priceCents, count]);

  if (!isOpen || !draft) return null;

  const isLive = mode === 'live';

  const handleConfirmSubmit = async () => {
    setSubmitting(true);
    setErrorMsg(null);
    try {
      if (draft.kind === 'single') {
        const res = await api.placeKalshiOrder({
          mode,
          ticker: draft.ticker,
          side: draft.side,
          action: draft.action,
          count: Math.max(1, Math.floor(count)),
          price_cents: Math.min(99, Math.max(1, Math.round(priceCents))),
          time_in_force: timeInForce,
          confirm_live: isLive,
          auto_tp_cents:
            draft.action === 'buy' && enableAutoTp
              ? Math.min(99, Math.max(priceCents + 1, Math.round(autoTpCents)))
              : null,
          target_date: draft.targetDate,
          predicted_dir: draft.predictedDir,
          strike_type: draft.strikeType,
          floor_strike: draft.floorStrike,
          cap_strike: draft.capStrike,
          fair_cents: draft.fairCents,
          total_twins: draft.totalTwins,
          win_twins: draft.winTwins,
          require_3of3_lock: draft.require3of3Lock ?? false,
          consensus_agree_count: draft.consensusAgreeCount ?? null,
          consensus_total_evaluated: draft.consensusTotalEvaluated ?? null,
          prevent_duplicate_event: true,
        });
        onExecuted(res.message);
        onClose();
      } else {
        const isDualV1 = Boolean(draft.useDualPullbackV1);
        const res = await api.placeKalshiBarbell({
          mode,
          confirm_live: isLive,
          target_date: draft.targetDate,
          predicted_dir: draft.predictedDir,
          timeframe: draft.timeframe,
          chain_id: draft.chainId,
          use_dual_pullback_v1: isDualV1,
          use_strategy4: isDualV1 ? false : (draft.useStrategy4 ?? false),
          auto_tp_enabled: isDualV1 ? false : (draft.autoTpEnabled ?? false),
          maker_first_enabled: draft.makerFirstEnabled ?? true,
          legs: draft.legs.map((lg) => ({
            role: lg.role,
            role_label: lg.roleLabel,
            weight_pct: lg.weightPct,
            ticker: lg.ticker,
            side: lg.side,
            count: lg.count,
            price_cents: lg.priceCents,
            current_ask_cents: lg.currentAskCents ?? null,
            bid_cents: lg.bidCents ?? null,
            time_in_force: 'good_till_canceled',
            auto_tp_cents: isDualV1 ? null : (lg.enableAutoTp ? lg.autoTpCents : null),
            strike_type: lg.strikeType,
            nominal_strike: lg.nominalStrike ?? null,
            floor_strike: lg.floorStrike,
            cap_strike: lg.capStrike,
            fair_cents: lg.fairCents,
            total_twins: lg.totalTwins,
            win_twins: lg.winTwins,
          })),
        });
        onExecuted(res.message);
        onClose();
      }
    } catch (err: unknown) {
      setErrorMsg(err instanceof Error ? err.message : 'خطا در ثبت سفارش');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      dir="rtl"
      data-testid="kalshi-order-confirm-modal"
      className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-[2px] flex items-center justify-center p-4"
    >
      <div className="w-full max-w-xl bg-white border border-slate-200 rounded-2xl shadow-2xl overflow-hidden text-slate-900">
        {/* Header */}
        <div
          className={`px-5 py-3.5 flex items-center justify-between text-white ${
            isLive ? 'bg-gradient-to-l from-rose-700 to-amber-600' : 'bg-slate-900'
          }`}
        >
          <div className="flex items-center gap-2">
            {isLive ? (
              <AlertTriangle className="w-4 h-4 text-amber-200" />
            ) : (
              <ShieldCheck className="w-4 h-4 text-emerald-400" />
            )}
            <h3 className="text-sm font-extrabold">
              {isLive
                ? 'تایید نهایی ارسال سفارش واقعی (LIVE) به صرافی Kalshi'
                : 'برگه ثبت سفارش کاغذی امن (Dry-Run · بدون ارسال به صرافی)'}
            </h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded-lg hover:bg-black/20 text-white/80"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-5 space-y-4 max-h-[82vh] overflow-y-auto text-xs">
          {isLive && (
            <div className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-rose-950 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0 mt-0.5" />
              <div>
                <div className="font-extrabold">هشدار حالت LIVE:</div>
                <div className="text-[11px] mt-0.5">
                  با تایید این پنجره، سفارش مستقیماً به اندپوینت رسمی{' '}
                  <span className="font-mono ltr-num">POST /trade-api/v2/portfolio/orders</span> در حساب
                  کالشی شما ارسال می‌شود.
                </div>
              </div>
            </div>
          )}

          {draft.kind === 'single' ? (
            singleMetrics && singleV2Preview && (
            <>
              {/* Ticker & Side Summary */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <div className="font-mono font-extrabold text-sm text-slate-950 ltr-num">
                    {draft.ticker}
                  </div>
                  <div className="text-[11px] text-slate-600 mt-0.5">
                    استرایک: <span className="font-mono font-bold ltr-num">{draft.strikeDisplay}</span> | ارزش
                    منصفانه اکسل:{' '}
                    <span className="font-mono font-extrabold text-sky-900 ltr-num">
                      {draft.fairCents.toFixed(1)}¢
                    </span>
                  </div>
                </div>

                <span
                  className={`px-3 py-1 rounded-lg font-mono text-xs font-extrabold border ${
                    draft.side === 'YES'
                      ? 'bg-emerald-100 text-emerald-900 border-emerald-300'
                      : 'bg-rose-100 text-rose-900 border-rose-300'
                  }`}
                >
                  {draft.action === 'sell' ? 'SELL (حد سود TP)' : 'BUY'} {draft.side}
                </span>
              </div>

              {/* Live Orderbook Depth Strip */}
              <div className="rounded-xl border border-slate-200 p-2.5 bg-white space-y-1.5">
                <div className="flex items-center justify-between text-[11px]">
                  <span className="font-extrabold text-slate-700 inline-flex items-center gap-1">
                    <BookOpen className="w-3.5 h-3.5 text-sky-700" />
                    <span>بهترین سطوح نقدینگی لحظه‌ای اردربوک ({draft.side}):</span>
                  </span>
                  {loadingOb && <span className="text-slate-400">در حال دریافت عمق بوک...</span>}
                </div>
                {orderbook ? (
                  <div className="grid grid-cols-2 gap-2 text-[11px] font-mono ltr-num">
                    <div className="rounded bg-emerald-50/70 border border-emerald-200 p-2">
                      <div className="font-bold text-emerald-900 mb-1">
                        Best {draft.side} Bids (فروش آنی)
                      </div>
                      {(draft.side === 'YES' ? orderbook.yes_bids : orderbook.no_bids)
                        .slice(0, 3)
                        .map((lv, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => setPriceCents(Math.round(lv.price_cents))}
                            className="w-full flex justify-between hover:bg-emerald-100 px-1 rounded"
                          >
                            <span>{lv.price_cents}¢</span>
                            <span className="text-slate-600">{lv.count}×</span>
                          </button>
                        ))}
                      {(draft.side === 'YES' ? orderbook.yes_bids : orderbook.no_bids).length === 0 && (
                        <div className="text-slate-400">بدون Bid فعال</div>
                      )}
                    </div>
                    <div className="rounded bg-rose-50/70 border border-rose-200 p-2">
                      <div className="font-bold text-rose-900 mb-1">
                        Best {draft.side} Asks (خرید آنی)
                      </div>
                      {(draft.side === 'YES' ? orderbook.yes_asks : orderbook.no_asks)
                        .slice(0, 3)
                        .map((lv, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() => setPriceCents(Math.round(lv.price_cents))}
                            className="w-full flex justify-between hover:bg-rose-100 px-1 rounded"
                          >
                            <span>{lv.price_cents}¢</span>
                            <span className="text-slate-600">{lv.count}×</span>
                          </button>
                        ))}
                      {(draft.side === 'YES' ? orderbook.yes_asks : orderbook.no_asks).length === 0 && (
                        <div className="text-slate-400">بدون Ask فعال</div>
                      )}
                    </div>
                  </div>
                ) : (
                  !loadingOb && (
                    <div className="text-[11px] text-slate-400">اطلاعات عمق اردربوک در دسترس نیست.</div>
                  )
                )}
              </div>

              {/* Editable Order Controls */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">
                    تعداد قرارداد (Contracts):
                  </label>
                  <input
                    dir="ltr"
                    type="number"
                    min={1}
                    step={1}
                    value={count}
                    onChange={(e) => setCount(Math.max(1, Math.floor(Number(e.target.value) || 1)))}
                    data-testid="kalshi-modal-count-input"
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono font-extrabold text-xs"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">
                    قیمت لیمیت ({draft.side} ¢):
                  </label>
                  <input
                    dir="ltr"
                    type="number"
                    min={1}
                    max={99}
                    step={1}
                    value={priceCents}
                    onChange={(e) =>
                      setPriceCents(Math.min(99, Math.max(1, Math.round(Number(e.target.value) || 1))))
                    }
                    data-testid="kalshi-modal-price-input"
                    className="w-full px-3 py-2 rounded-lg border border-slate-300 font-mono font-extrabold text-xs"
                  />
                </div>

                <div>
                  <label className="block text-[11px] font-bold text-slate-700 mb-1">
                    اعتبار زمانی (TIF):
                  </label>
                  <select
                    dir="ltr"
                    value={timeInForce}
                    onChange={(e) =>
                      setTimeInForce(
                        e.target.value as
                          | 'good_till_canceled'
                          | 'immediate_or_cancel'
                          | 'fill_or_kill'
                      )
                    }
                    className="w-full px-2.5 py-2 rounded-lg border border-slate-300 font-mono font-bold text-xs bg-white"
                  >
                    <option value="good_till_canceled">GTC (Good-Till-Canceled)</option>
                    <option value="immediate_or_cancel">IOC (Immediate-Or-Cancel)</option>
                    <option value="fill_or_kill">FOK (Fill-Or-Kill)</option>
                  </select>
                </div>
              </div>

              {draft.duplicateWarning && draft.action === 'buy' && (
                <div
                  data-testid="kalshi-modal-duplicate-warning"
                  className="rounded-xl border border-rose-300 bg-rose-50 p-3 text-rose-950 flex items-start gap-2"
                >
                  <AlertTriangle className="w-4 h-4 text-rose-700 shrink-0 mt-0.5" />
                  <div className="text-[11px] font-bold">{draft.duplicateWarning}</div>
                </div>
              )}

              {/* Hold-to-17:00 Settlement Default (Auto-TP OFF by default) */}
              {draft.action === 'buy' && (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 flex flex-wrap items-center justify-between gap-2">
                  <label className="inline-flex items-center gap-2 font-bold text-slate-900 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={enableAutoTp}
                      onChange={(e) => setEnableAutoTp(e.target.checked)}
                      data-testid="kalshi-modal-autotp-checkbox"
                      className="accent-amber-600"
                    />
                    <Target className="w-3.5 h-3.5 text-amber-700" />
                    <span>ثبت سفارش فروش معلق اختیاری (Auto-TP GTC)</span>
                  </label>
                  {enableAutoTp ? (
                    <div className="inline-flex items-center gap-1.5" dir="ltr">
                      <span className="text-[11px] font-bold text-amber-900">TP ¢:</span>
                      <input
                        type="number"
                        min={priceCents + 1}
                        max={99}
                        value={autoTpCents}
                        onChange={(e) => setAutoTpCents(Number(e.target.value) || priceCents + 1)}
                        className="w-18 px-2 py-1 rounded border border-amber-400 bg-white font-mono font-extrabold text-xs text-center"
                      />
                    </div>
                  ) : (
                    <span className="rounded bg-emerald-600 text-white px-2 py-0.5 text-[10px] font-extrabold">
                      ✓ نگهداری تا تسویه نقدی ۱۷:۰۰ نیویورک (صفر سفارش فروش معلق)
                    </span>
                  )}
                </div>
              )}

              {/* Exact Financial & V2 Schema Breakdown */}
              <div className="rounded-xl border border-slate-200 bg-slate-50 p-3 space-y-2">
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-center">
                  <div className="rounded-lg bg-white border border-slate-200 p-2">
                    <div className="text-[10px] text-slate-500">کارمزد تخمینی کالشی</div>
                    <div className="font-mono font-extrabold text-slate-900 ltr-num mt-0.5">
                      ${singleMetrics.activeFeeDollars.toFixed(2)}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white border border-slate-200 p-2">
                    <div className="text-[10px] text-slate-500">حداکثر ریسک دلاری</div>
                    <div
                      className={`font-mono font-extrabold ltr-num mt-0.5 ${
                        draft.action === 'buy' && singleMetrics.totalCostDollars > maxOrderUsd
                          ? 'text-rose-700'
                          : 'text-slate-950'
                      }`}
                    >
                      {draft.action === 'buy'
                        ? `$${singleMetrics.totalCostDollars.toFixed(2)}`
                        : `${count}× پوزیشن`}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white border border-slate-200 p-2">
                    <div className="text-[10px] text-slate-500">تسویه ۱۷:۰۰ (حداکثر بازده)</div>
                    <div className="font-mono font-extrabold text-emerald-700 ltr-num mt-0.5">
                      {draft.action === 'buy'
                        ? `$${singleMetrics.maxPayoutDollars.toFixed(2)} (+$${singleMetrics.maxProfitDollars.toFixed(2)})`
                        : `$${((count * priceCents) / 100).toFixed(2)}`}
                    </div>
                  </div>
                  <div className="rounded-lg bg-white border border-slate-200 p-2">
                    <div className="text-[10px] text-slate-500">Net Edge خالص</div>
                    <div
                      className={`font-mono font-extrabold ltr-num mt-0.5 ${
                        singleMetrics.netEdgeCents > 0 ? 'text-emerald-700' : 'text-rose-600'
                      }`}
                    >
                      {singleMetrics.netEdgeCents >= 0 ? '+' : ''}
                      {singleMetrics.netEdgeCents.toFixed(2)}¢
                    </div>
                  </div>
                </div>

                <div
                  dir="ltr"
                  className="text-[10px] font-mono text-slate-500 bg-white border border-slate-200 rounded px-2.5 py-1.5 flex flex-wrap items-center justify-between gap-2"
                >
                  <span>
                    Kalshi V2 Payload (YES-basis): side=&quot;{singleV2Preview.side}&quot;, price=&quot;
                    {singleV2Preview.price}&quot;, count=&quot;{singleV2Preview.count}&quot;
                  </span>
                  <span>¼Kelly: {singleMetrics.quarterKellyPct.toFixed(2)}%</span>
                </div>
              </div>
            </>
            )
          ) : (
            /* DUAL_ATM_PULLBACK_V1 / Dynamic Consensus-Scaled Barbell / Strategy 4 Summary */
            <div className="space-y-2.5">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="font-extrabold text-slate-800">
                  {draft.useDualPullbackV1
                    ? `🎯 دو پوزیشنی دقیق (ATM ~50¢ + لیمیت پولبک ${draft.splitLabel ? `· ${draft.splitLabel}` : ''}) · بدون TP`
                    : draft.useStrategy4
                    ? `خلاصه سبد استراتژی ۴ · هیبرید تطبیقی ${draft.splitLabel ? `(${draft.splitLabel})` : ''} + خروج Free-Roll`
                    : `خلاصه سبد باربل ${draft.splitLabel ? `(${draft.splitLabel})` : ''}`}{' '}
                  · {draft.legs.length} پله هم‌جهت با سیگنال{' '}
                  <span className="font-mono">{draft.predictedDir}</span>:
                </div>
                {draft.consensusBadgeText && (
                  <span className="rounded-lg bg-slate-900 text-amber-300 px-2.5 py-1 text-[10px] font-extrabold">
                    {draft.consensusBadgeText}
                  </span>
                )}
              </div>

              {draft.useDualPullbackV1 && (
                <div className="rounded-xl border border-emerald-300 bg-emerald-50/80 px-3 py-2 text-[11px] font-bold text-emerald-950 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    🎯 پله ۱ اجرای فوری ATM <span className="font-mono ltr-num">[42¢..60¢]</span> + پله ۲ لیمیت پولبک استراحت‌کننده Maker با انقضای خودکار{' '}
                    <span className="font-mono ltr-num">11:30 ET</span>
                  </span>
                  <span className="rounded bg-emerald-700 text-white px-2 py-0.5 text-[10px] font-extrabold">
                    ✓ بدون حد سود (Hold to 17:00 ET)
                  </span>
                </div>
              )}

              {draft.useStrategy4 && !draft.useDualPullbackV1 && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/75 px-3 py-2 text-[11px] font-bold text-indigo-950 flex flex-wrap items-center justify-between gap-2">
                  <span>
                    🛡️ قفل سخت <span className="font-mono ltr-num">[14¢..62¢]</span> · فقط استرایک جهت‌دار{' '}
                    <span className="font-mono">T</span> · رتبه‌بندی <span className="font-mono">EV/$ ≥ +15%</span>
                  </span>
                  {isLive && (
                    <span className="rounded bg-indigo-700 text-white px-2 py-0.5 text-[10px] font-extrabold">
                      {draft.makerFirstEnabled !== false
                        ? '⚡ ورود Maker-First (ask - 1¢ ➔ 5s ➔ Cancel ➔ Remainder)'
                        : 'ورود مستقیم Taker'}
                    </span>
                  )}
                </div>
              )}

              {draft.legs.map((lg) => {
                const isRestingLeg2 = Boolean(
                  draft.useDualPullbackV1 && (lg.isRestingMakerLimit || lg.role === 'pullback_limit')
                );
                const met = computeKalshiFeeAdjustedMetrics({
                  fairCents: lg.fairCents,
                  priceCents: lg.priceCents,
                  contracts: lg.count,
                  isMaker: isRestingLeg2,
                });
                const v2 = previewKalshiV2OrderConversion({
                  action: 'buy',
                  outcome: lg.side,
                  priceCents: lg.priceCents,
                  count: lg.count,
                });
                const hasFreeRollSplit =
                  draft.useStrategy4 &&
                  !draft.useDualPullbackV1 &&
                  lg.role === 'anchor_atm' &&
                  (lg.freerollContracts ?? 0) > 0;
                return (
                  <div
                    key={lg.ticker}
                    className={`rounded-xl border p-3 space-y-1.5 ${
                      isRestingLeg2
                        ? 'border-amber-300 bg-amber-50/50'
                        : 'border-slate-200 bg-slate-50'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2 flex-wrap">
                      <span className="font-extrabold text-slate-900">{lg.roleLabel}</span>
                      <div className="flex items-center gap-1.5">
                        {isRestingLeg2 && (
                          <span className="rounded bg-amber-200 border border-amber-400 text-amber-950 px-2 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                            RESTING @ {lg.priceCents}¢ تا {lg.cancelAfterEt || '11:30'} ET
                          </span>
                        )}
                        {lg.evPerDollarPct !== undefined && (
                          <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-900 px-1.5 py-0.5 font-mono text-[10px] font-extrabold ltr-num">
                            EV/$: +{lg.evPerDollarPct.toFixed(1)}%
                          </span>
                        )}
                        <span className="font-mono font-bold text-xs ltr-num">{lg.ticker}</span>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] font-mono ltr-num">
                      <span>
                        {isRestingLeg2 ? 'LIMIT BUY (Maker)' : 'BUY'} {lg.count}× {lg.side} @ {lg.priceCents}¢ (Fair: {lg.fairCents.toFixed(1)}¢)
                      </span>
                      <span>
                        {isRestingLeg2 ? 'Maker Fee' : 'Fee'}: ${met.activeFeeDollars.toFixed(2)} |{' '}
                        {isRestingLeg2 ? 'Reserved' : 'Cost'}: ${met.totalCostDollars.toFixed(2)} | Payout: $
                        {met.maxPayoutDollars.toFixed(2)}
                      </span>
                    </div>
                    {draft.useDualPullbackV1 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[10px] font-bold">
                        {isRestingLeg2 ? (
                          <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5">
                            ⏳ سفارش استراحت‌کننده در اردربوک کالشی (۷۵٪ تخفیف کارمزد Maker · لغو خودکار ۱۱:۳۰ ET در صورت پرنشدن با هزینه $0.00)
                          </span>
                        ) : (
                          <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5">
                            ✓ اجرای فوری ATM · نگهداری ۱۰۰٪ تا تسویه ساعت ۱۷:۰۰ ($1.00 · بدون TP)
                          </span>
                        )}
                      </div>
                    )}
                    {draft.useStrategy4 && !draft.useDualPullbackV1 && (
                      <div className="flex flex-wrap items-center gap-1.5 pt-0.5 text-[10px] font-bold">
                        {hasFreeRollSplit ? (
                          <>
                            <span className="rounded bg-amber-100 border border-amber-300 text-amber-950 px-2 py-0.5">
                              🎯 Free-Roll فروش بازگشت کل سرمایه:{' '}
                              <span className="font-mono ltr-num">
                                {lg.freerollContracts}× @ {lg.autoTpCents}¢
                              </span>
                            </span>
                            <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5">
                              🚀 Runner بدون ریسک تا تسویه ۱۷:۰۰:{' '}
                              <span className="font-mono ltr-num">
                                {lg.runnerContracts ?? Math.max(0, lg.count - (lg.freerollContracts ?? 0))}× ➔ $1.00
                              </span>
                            </span>
                          </>
                        ) : lg.enableAutoTp ? (
                          <span className="rounded bg-indigo-100 border border-indigo-300 text-indigo-950 px-2 py-0.5">
                            🚀 سقف سود جهشی (Convex Ceiling):{' '}
                            <span className="font-mono ltr-num">
                              {lg.count}× @ {lg.autoTpCents}¢ / $1.00
                            </span>
                          </span>
                        ) : (
                          <span className="rounded bg-emerald-100 border border-emerald-300 text-emerald-950 px-2 py-0.5">
                            ✓ نگهداری تا تسویه نقدی ۱۷:۰۰ ($1.00 بدون کارمزد خروج)
                          </span>
                        )}
                      </div>
                    )}
                    <div className="text-[10px] font-mono text-slate-500 ltr-num flex justify-between">
                      <span>
                        V2: side=&quot;{v2.side}&quot;, price=&quot;{v2.price}&quot;, count=&quot;{v2.count}&quot;
                      </span>
                      {!draft.useDualPullbackV1 && lg.enableAutoTp && (
                        <span className="text-amber-800 font-bold">
                          {hasFreeRollSplit
                            ? `Free-Roll ${lg.freerollContracts}× @ ${lg.autoTpCents}¢`
                            : `Auto-TP @ ${lg.autoTpCents}¢`}
                        </span>
                      )}
                    </div>
                  </div>
                );
              })}
              {(() => {
                let immediateFilledOutlay = 0;
                let reservedLimitOutlay = 0;
                for (const lg of draft.legs) {
                  const isRest2 = Boolean(
                    draft.useDualPullbackV1 && (lg.isRestingMakerLimit || lg.role === 'pullback_limit')
                  );
                  const m = computeKalshiFeeAdjustedMetrics({
                    fairCents: lg.fairCents,
                    priceCents: lg.priceCents,
                    contracts: lg.count,
                    isMaker: isRest2,
                  });
                  if (isRest2) {
                    reservedLimitOutlay += m.totalCostDollars;
                  } else {
                    immediateFilledOutlay += m.totalCostDollars;
                  }
                }
                const totalOutlay = immediateFilledOutlay + reservedLimitOutlay;
                const overCap = totalOutlay > maxOrderUsd + 1e-6;
                return (
                  <div
                    className={`rounded-xl border px-3 py-2 flex flex-wrap items-center justify-between gap-2 text-[11px] font-bold ${
                      overCap
                        ? 'border-rose-300 bg-rose-50 text-rose-900'
                        : 'border-emerald-200 bg-emerald-50/70 text-emerald-950'
                    }`}
                  >
                    {draft.useDualPullbackV1 ? (
                      <div className="flex flex-wrap items-center gap-2">
                        <span>
                          سرمایه پرشده فوری: <b className="font-mono ltr-num">${immediateFilledOutlay.toFixed(2)}</b>
                        </span>
                        <span className="text-slate-400">|</span>
                        <span className="text-amber-900">
                          سرمایه رزرو لیمیت: <b className="font-mono ltr-num">${reservedLimitOutlay.toFixed(2)}</b>
                        </span>
                      </div>
                    ) : (
                      <span>
                        {draft.useStrategy4
                          ? 'جمع کل هزینه سبد استراتژی ۴ (شامل کارمزد کالشی):'
                          : 'جمع کل هزینه سبد باربل (شامل کارمزد کالشی):'}
                      </span>
                    )}
                    <span className="font-mono font-extrabold ltr-num">
                      جمع متعهدشده: ${totalOutlay.toFixed(2)} / سقف مجاز ${maxOrderUsd.toFixed(2)}
                    </span>
                  </div>
                );
              })()}
            </div>
          )}

          {errorMsg && (
            <div className="rounded-xl border border-rose-300 bg-rose-50 p-2.5 text-rose-900 font-bold">
              {errorMsg}
            </div>
          )}

          {/* Footer Buttons */}
          <div className="pt-2 border-t border-slate-200 flex items-center justify-end gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3.5 py-2 rounded-lg border border-slate-300 font-bold text-slate-700 hover:bg-slate-50"
            >
              انصراف
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleConfirmSubmit}
              data-testid="kalshi-confirm-submit-btn"
              className={`px-4 py-2 rounded-lg font-extrabold text-white inline-flex items-center gap-1.5 shadow-xs disabled:opacity-50 ${
                isLive
                  ? 'bg-rose-600 hover:bg-rose-700'
                  : 'bg-emerald-600 hover:bg-emerald-700'
              }`}
            >
              {isLive ? <Zap className="w-3.5 h-3.5" /> : <CheckCircle2 className="w-3.5 h-3.5" />}
              <span>
                {submitting
                  ? 'در حال ثبت...'
                  : isLive
                  ? 'تایید نهایی و ارسال واقعی به Kalshi'
                  : 'ثبت سفارش کاغذی امن (Dry-Run)'}
              </span>
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};

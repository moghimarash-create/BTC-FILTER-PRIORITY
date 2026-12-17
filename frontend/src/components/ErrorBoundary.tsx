import React from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface State {
  hasError: boolean;
  errorMsg: string;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { hasError: false, errorMsg: '' };
  }

  static getDerivedStateFromError(err: Error): State {
    return { hasError: true, errorMsg: err?.message || 'خطای غیرمنتظره در رندر رابط کاربری' };
  }

  componentDidCatch(error: Error, info: React.ErrorInfo): void {
    console.error('GOLD-FILTER-PRIORITY ErrorBoundary caught:', error, info);
  }

  handleReset = () => {
    this.setState({ hasError: false, errorMsg: '' });
    window.location.reload();
  };

  render() {
    if (this.state.hasError) {
      return (
        <div
          dir="rtl"
          className="min-h-screen bg-obsidian-950 text-slate-100 flex items-center justify-center p-6"
        >
          <div className="max-w-lg w-full bg-obsidian-850 border border-rose-500/40 rounded-2xl p-6 shadow-2xl space-y-4">
            <div className="flex items-center gap-3 text-rose-400">
              <AlertTriangle className="w-7 h-7 shrink-0" />
              <h2 className="text-lg font-bold">محافظ ErrorBoundary فعال شد</h2>
            </div>
            <p className="text-sm text-slate-300 leading-relaxed">
              هنگام نمایش داده‌ها خطایی رخ داد، اما دیتابیس و فیلترهای ذخیره‌شده کاملاً سالم هستند.
            </p>
            <div className="bg-obsidian-950 border border-slate-800 rounded-lg p-3 text-xs text-rose-300 ltr-code overflow-x-auto">
              {this.state.errorMsg}
            </div>
            <button
              onClick={this.handleReset}
              className="w-full py-2.5 px-4 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold text-sm flex items-center justify-center gap-2 transition"
            >
              <RotateCcw className="w-4 h-4" />
              بارگذاری مجدد میز کار
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}

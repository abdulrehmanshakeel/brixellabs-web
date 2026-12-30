import React from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Inbox,
  Info,
  Loader2,
  RefreshCw,
  ShieldAlert,
  X,
} from 'lucide-react';

export function CRMLoadingState({ label = 'Loading CRM workspace...' }) {
  return (
    <div
      role="status"
      aria-live="polite"
      aria-busy="true"
      className="rounded-2xl border border-white/10 bg-[#0A1E2B]/80 p-10 flex flex-col items-center justify-center gap-3 text-center"
    >
      <Loader2 className="w-6 h-6 text-[#2DD8C9] animate-spin" aria-hidden="true" />
      <p className="text-sm font-medium text-white">{label}</p>
      <p className="text-xs text-slate-300">Verifying server-side permissions and records.</p>
    </div>
  );
}

export function CRMEmptyState({
  icon: Icon = Inbox,
  title = 'No records yet',
  description = 'This CRM section foundation is ready for the next implementation phase.',
  action,
}) {
  return (
    <div className="rounded-2xl border border-dashed border-[#2DD8C9]/30 bg-[#0A1E2B]/60 p-8 sm:p-10 text-center flex flex-col items-center gap-3">
      <div className="w-11 h-11 rounded-xl bg-[#2DD8C9]/10 border border-[#2DD8C9]/30 flex items-center justify-center text-[#2DD8C9]">
        <Icon className="w-5 h-5" aria-hidden="true" />
      </div>
      <div className="space-y-1 max-w-md">
        <h3 className="text-base font-semibold text-white">{title}</h3>
        <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">{description}</p>
      </div>
      {action ? <div className="pt-2">{action}</div> : null}
    </div>
  );
}

export function CRMErrorState({
  title = 'Unable to load CRM data',
  message = 'A server error occurred while loading this section.',
  retryLabel = 'Retry',
  onRetry,
}) {
  return (
    <div
      role="alert"
      className="rounded-2xl border border-rose-400/35 bg-[#0A1E2B] p-6 sm:p-8 flex flex-col items-start gap-4"
    >
      <div className="flex items-start gap-3">
        <div className="w-9 h-9 rounded-lg bg-rose-500/15 border border-rose-400/35 flex items-center justify-center text-rose-300 shrink-0">
          <AlertCircle className="w-5 h-5" aria-hidden="true" />
        </div>
        <div className="space-y-1">
          <h3 className="text-base font-semibold text-white">{title}</h3>
          <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">{message}</p>
        </div>
      </div>
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold text-xs hover:bg-[#5ce5d8] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] focus:ring-offset-2 focus:ring-offset-[#0A1E2B] transition-colors cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" aria-hidden="true" />
          <span>{retryLabel}</span>
        </button>
      ) : null}
    </div>
  );
}

export function CRMUnauthorizedState({
  statusCode = 403,
  message = 'You do not have server permission to access this CRM section.',
  onGoBack,
}) {
  return (
    <div
      role="alert"
      className="rounded-2xl border border-amber-400/35 bg-[#0A1E2B] p-8 sm:p-10 text-center flex flex-col items-center gap-4 max-w-2xl mx-auto"
    >
      <div className="w-12 h-12 rounded-2xl bg-amber-500/15 border border-amber-400/35 flex items-center justify-center text-amber-300">
        <ShieldAlert className="w-6 h-6" aria-hidden="true" />
      </div>
      <div className="space-y-1.5">
        <p className="text-[11px] font-mono uppercase tracking-wider text-amber-300">
          HTTP {statusCode} · Access Restricted
        </p>
        <h3 className="text-lg font-bold text-white">
          {statusCode === 401 ? 'Server Sign-In Required' : 'Permission Required'}
        </h3>
        <p className="text-xs sm:text-sm text-slate-300 max-w-md mx-auto leading-relaxed">
          {message}
        </p>
      </div>
      {onGoBack ? (
        <button
          type="button"
          onClick={onGoBack}
          className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-white/20 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
        >
          <span>Return to Dashboard</span>
        </button>
      ) : null}
    </div>
  );
}

export function CRMFeedbackBanner({ type = 'info', message, onDismiss }) {
  if (!message) return null;

  const styles = {
    success: {
      wrap: 'border-[#2DD8C9]/45 bg-[#2DD8C9]/10 text-white',
      icon: CheckCircle2,
      iconColor: 'text-[#2DD8C9]',
      role: 'status',
    },
    error: {
      wrap: 'border-rose-400/45 bg-rose-500/10 text-white',
      icon: AlertCircle,
      iconColor: 'text-rose-300',
      role: 'alert',
    },
    info: {
      wrap: 'border-white/20 bg-white/5 text-white',
      icon: Info,
      iconColor: 'text-[#2DD8C9]',
      role: 'status',
    },
  };

  const current = styles[type] || styles.info;
  const Icon = current.icon;

  return (
    <div
      role={current.role}
      aria-live={type === 'error' ? 'assertive' : 'polite'}
      className={`rounded-xl border px-4 py-3 flex items-center justify-between gap-3 text-xs sm:text-sm ${current.wrap}`}
    >
      <div className="flex items-center gap-2.5 min-w-0">
        <Icon className={`w-4 h-4 shrink-0 ${current.iconColor}`} aria-hidden="true" />
        <span className="leading-snug">{message}</span>
      </div>
      {onDismiss ? (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Dismiss notification"
          className="p-1 rounded hover:bg-white/10 text-slate-300 hover:text-white focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
        >
          <X className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      ) : null}
    </div>
  );
}

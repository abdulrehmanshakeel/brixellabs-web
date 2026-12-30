import React from 'react';
import { ChevronRight, ShieldCheck } from 'lucide-react';

export function CRMLayout({
  title,
  subtitle,
  breadcrumbs = [],
  roleLabel,
  actions,
  onNavigateTab,
  children,
}) {
  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Breadcrumb Navigation */}
      <nav aria-label="CRM breadcrumb" className="overflow-x-auto">
        <ol className="flex items-center gap-1.5 text-xs text-slate-300 whitespace-nowrap">
          {breadcrumbs.map((crumb, idx) => {
            const isLast = idx === breadcrumbs.length - 1;
            return (
              <li key={`${crumb.label}-${idx}`} className="flex items-center gap-1.5">
                {idx > 0 ? (
                  <ChevronRight className="w-3.5 h-3.5 text-slate-500 shrink-0" aria-hidden="true" />
                ) : null}
                {isLast || !crumb.tabId ? (
                  <span
                    aria-current={isLast ? 'page' : undefined}
                    className={isLast ? 'text-[#2DD8C9] font-semibold' : 'text-slate-300'}
                  >
                    {crumb.label}
                  </span>
                ) : (
                  <button
                    type="button"
                    onClick={() => onNavigateTab?.(crumb.tabId)}
                    className="text-slate-300 hover:text-white underline-offset-2 hover:underline focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] rounded px-0.5 cursor-pointer"
                  >
                    {crumb.label}
                  </button>
                )}
              </li>
            );
          })}
        </ol>
      </nav>

      {/* Section Header */}
      <header className="rounded-2xl border border-white/10 bg-[#0A1E2B] px-5 py-5 sm:px-6 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="space-y-1.5 min-w-0">
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-xl sm:text-2xl font-bold text-white tracking-tight">
              {title}
            </h2>
            {roleLabel ? (
              <span className="inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-[11px] font-medium bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/35">
                <ShieldCheck className="w-3 h-3" aria-hidden="true" />
                <span>{roleLabel}</span>
              </span>
            ) : null}
          </div>
          {subtitle ? (
            <p className="text-xs sm:text-sm text-slate-300 leading-relaxed max-w-2xl">
              {subtitle}
            </p>
          ) : null}
        </div>
        {actions ? (
          <div className="flex flex-wrap items-center gap-2 shrink-0">
            {actions}
          </div>
        ) : null}
      </header>

      {/* Main CRM Body */}
      <div className="space-y-5">{children}</div>
    </div>
  );
}

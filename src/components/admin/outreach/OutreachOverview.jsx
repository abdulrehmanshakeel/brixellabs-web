import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  ExternalLink,
  RefreshCw,
  ShieldCheck,
  XCircle,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRMLayout } from '../crm/CRMLayout';
import {
  CRMEmptyState,
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from '../crm/CRMStates';
import { LINKED_CRM_SHORTCUTS, OUTREACH_SECTIONS } from './outreachConfig';

function ReadinessPill({ ok, label, detail }) {
  return (
    <div className="rounded-xl border border-white/10 bg-[#031019]/70 p-4 space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs font-semibold text-white">{label}</span>
        {ok ? (
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-[#2DD8C9]">
            <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" />
            Ready
          </span>
        ) : (
          <span className="inline-flex items-center gap-1 text-[11px] font-medium text-amber-300">
            <XCircle className="w-3.5 h-3.5" aria-hidden="true" />
            Not enabled
          </span>
        )}
      </div>
      <p className="text-[11px] text-slate-300 leading-relaxed">{detail}</p>
    </div>
  );
}

export default function OutreachOverview({ onNavigateTab, crmProfile }) {
  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);

  const load = useCallback(async (isRefresh = false) => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    if (isRefresh) setFeedback(null);

    const res = await apiClient.getOutreachOverview();
    if (seq !== seqRef.current) return;

    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Verify your connection and retry.'
          : res.error || 'Failed to load Outreach overview.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }

    setState({ loading: false, error: null, status: 200, data: res.data });
    if (isRefresh) {
      setFeedback({ type: 'success', message: 'Outreach overview refreshed.' });
    }
  }, []);

  useEffect(() => {
    load(false);
    return () => {
      seqRef.current += 1;
    };
  }, [load]);

  const roleLabel = state.data?.role_label || crmProfile?.role_label || null;
  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'Outreach' },
  ];

  const actions = (
    <button
      type="button"
      onClick={() => load(true)}
      disabled={state.loading}
      className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] disabled:opacity-50 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
    >
      <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
      <span>Refresh</span>
    </button>
  );

  const renderBody = () => {
    if (state.loading) {
      return <CRMLoadingState label="Loading Outreach overview..." />;
    }
    if (state.status === 401 || state.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={state.status}
          message={
            state.status === 401
              ? 'Please sign in with an authorized staff account to access Outreach.'
              : state.error || 'Your role does not have access to Outreach.'
          }
          onGoBack={() => onNavigateTab?.('overview')}
        />
      );
    }
    if (state.error) {
      return <CRMErrorState title="Unable to load Outreach overview" message={state.error} onRetry={() => load(true)} />;
    }

    const m = state.data?.metrics || {};
    const linked = state.data?.linked_crm || {};
    const r = state.data?.readiness || {};
    const allowedSet = new Set(state.data?.allowed_sections || []);
    const calUrl = r.consultations?.booking_url || 'https://cal.com/brixellabs-mqdv2z';
    const hasAnyRecords = (m.prospects || 0) + (m.campaigns || 0) + (m.outbound_messages || 0) > 0;

    const kpis = [
      { label: 'Prospects', value: m.prospects ?? 0, tabId: 'outreach:prospects' },
      { label: 'Campaigns', value: m.campaigns ?? 0, tabId: 'outreach:campaigns' },
      { label: 'Sequences', value: m.sequences ?? 0, tabId: 'outreach:sequences' },
      { label: 'Outbound Messages', value: m.outbound_messages ?? 0, tabId: 'outreach:outbox' },
      { label: 'Replied Threads', value: m.inbound_threads ?? 0, tabId: 'outreach:inbox' },
      { label: 'Outreach Tasks', value: m.outreach_tasks ?? 0, tabId: 'outreach:tasks' },
      { label: 'Bounced', value: m.bounced_messages ?? 0, tabId: 'outreach:outbox' },
      { label: 'Suppressed Emails', value: m.suppressions ?? 0, tabId: 'outreach:settings' },
    ];

    return (
      <>
        {!state.data?.schema_ready ? (
          <CRMFeedbackBanner
            type="info"
            message="Outreach database tables (migration 0014) are staged on the dev branch and not yet applied to this database. Zero existing CRM data is affected."
          />
        ) : null}

        {/* KPI Grid */}
        <section aria-label="Outreach metrics" className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
          {kpis.map((kpi) => (
            <button
              key={kpi.label}
              type="button"
              onClick={() => onNavigateTab?.(kpi.tabId)}
              className="text-left rounded-2xl border border-white/10 bg-[#0A1E2B] hover:border-[#2DD8C9]/50 p-4 sm:p-5 transition-colors focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
            >
              <p className="text-[11px] uppercase tracking-wider text-slate-300 font-medium">{kpi.label}</p>
              <p className="mt-2 text-2xl font-bold text-white tabular-nums">{kpi.value}</p>
            </button>
          ))}
        </section>

        {/* Linked Existing CRM Records Strip */}
        <section aria-label="Linked CRM records" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Linked CRM Workspace</h3>
            <span className="text-[11px] text-slate-300">Shared records — zero duplicate Lead, Client, or Task copies</span>
          </div>
          <div className="flex flex-wrap gap-2">
            {LINKED_CRM_SHORTCUTS.map((link) => {
              if (link.external) {
                return (
                  <a
                    key={link.key}
                    href={calUrl}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-white/15 bg-[#031019] text-xs font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors"
                  >
                    <span>{link.label}</span>
                    <ExternalLink className="w-3 h-3" aria-hidden="true" />
                  </a>
                );
              }
              const count = linked[link.key];
              return (
                <button
                  key={link.key}
                  type="button"
                  onClick={() => onNavigateTab?.(link.tabId)}
                  className="inline-flex items-center gap-2 px-3 py-1.5 rounded-lg border border-white/15 bg-[#031019] text-xs font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
                >
                  <span>{link.label}</span>
                  {count !== null && count !== undefined ? (
                    <span className="px-1.5 py-0.5 rounded bg-[#2DD8C9]/15 text-[#2DD8C9] text-[10px] font-bold tabular-nums">
                      {count}
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>
        </section>

        {/* Sending & Integration Readiness */}
        <section aria-label="Outreach readiness" className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white inline-flex items-center gap-2">
              <ShieldCheck className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
              <span>Sending & Safety Readiness</span>
            </h3>
            <span className="inline-flex items-center gap-1 text-[11px] text-slate-300">
              <Clock className="w-3.5 h-3.5 text-[#2DD8C9]" aria-hidden="true" />
              {r.timezone || 'Asia/Karachi'} · Secrets masked
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <ReadinessPill
              ok={Boolean(r.sending_enabled)}
              label="Sending Kill-Switch"
              detail={
                r.sending_enabled
                  ? 'OUTREACH_SENDING_ENABLED is active.'
                  : 'Paused safely (OUTREACH_SENDING_ENABLED=false).'
              }
            />
            <ReadinessPill
              ok={Boolean(r.email_provider?.configured) && !r.email_provider?.custom_domain_recommended}
              label="Email Provider"
              detail={
                r.email_provider?.configured
                  ? `${String(r.email_provider.provider).toUpperCase()} configured${r.email_provider.custom_domain_recommended ? ' — custom domain API recommended instead of SMTP.' : '.'}`
                  : 'No email provider configured.'
              }
            />
            <ReadinessPill
              ok={Boolean(r.scheduler?.configured)}
              label="Follow-up Scheduler"
              detail={r.scheduler?.reason || 'No cron configured yet.'}
            />
            <ReadinessPill
              ok={Boolean(r.inbound_mailbox?.configured)}
              label="Reply Sync"
              detail={r.inbound_mailbox?.reason || 'Not configured.'}
            />
          </div>
        </section>

        {/* Empty State or Section Directory */}
        {!hasAnyRecords ? (
          <CRMEmptyState
            title="Outreach workspace is ready"
            description="No prospects, campaigns, or outbound messages exist yet. Explore each destination below or check existing CRM Leads and Clients."
            action={
              <button
                type="button"
                onClick={() => onNavigateTab?.('crm:leads')}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] font-semibold text-xs hover:bg-[#5ce5d8] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
              >
                <span>Open CRM Leads</span>
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            }
          />
        ) : null}

        <section aria-label="Outreach destinations" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {OUTREACH_SECTIONS.filter((s) => s.slug !== 'overview' && (allowedSet.size === 0 || allowedSet.has(s.slug))).map((sec) => {
            const IconComp = sec.icon;
            return (
              <button
                key={sec.slug}
                type="button"
                onClick={() => onNavigateTab?.(sec.tabId)}
                className="text-left rounded-2xl border border-white/10 bg-[#0A1E2B] hover:border-[#2DD8C9]/50 p-4 flex items-start gap-3 transition-colors focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer group"
              >
                <div className="w-9 h-9 rounded-lg bg-[#2DD8C9]/10 border border-[#2DD8C9]/30 flex items-center justify-center text-[#2DD8C9] shrink-0">
                  <IconComp className="w-4 h-4" aria-hidden="true" />
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white group-hover:text-[#2DD8C9] transition-colors truncate">
                      {sec.label}
                    </span>
                    <ArrowRight className="w-3.5 h-3.5 text-slate-400 group-hover:text-[#2DD8C9] shrink-0" aria-hidden="true" />
                  </div>
                  <p className="mt-1 text-[11px] text-slate-300 leading-relaxed line-clamp-2">{sec.subtitle}</p>
                </div>
              </button>
            );
          })}
        </section>
      </>
    );
  };

  return (
    <CRMLayout
      title="Outreach Overview"
      subtitle="Workspace snapshot, sending readiness, and linked CRM records."
      breadcrumbs={breadcrumbs}
      roleLabel={roleLabel}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {feedback ? (
        <CRMFeedbackBanner type={feedback.type} message={feedback.message} onDismiss={() => setFeedback(null)} />
      ) : null}
      {renderBody()}
    </CRMLayout>
  );
}

import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  ExternalLink,
  RefreshCw,
  ShieldCheck,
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
import { LINKED_CRM_SHORTCUTS, OUTREACH_SECTION_MAP } from './outreachConfig';

export default function OutreachSectionView({ sectionSlug, onNavigateTab, crmProfile }) {
  const sectionMeta = OUTREACH_SECTION_MAP[sectionSlug] || {
    slug: sectionSlug,
    label: 'Outreach Section',
    subtitle: 'Permission-enforced Outreach workspace.',
    emptyTitle: 'No records yet',
    emptyDescription: 'This section is ready for live Outreach records.',
  };

  const [state, setState] = useState({ loading: true, error: null, status: null, data: null });
  const [feedback, setFeedback] = useState(null);
  const seqRef = useRef(0);

  const load = useCallback(async (isRefresh = false) => {
    const seq = ++seqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    if (isRefresh) setFeedback(null);

    const res = await apiClient.getOutreachSection(sectionSlug);
    if (seq !== seqRef.current) return;

    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Verify your connection and retry.'
          : res.error || 'Failed to load Outreach section.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }

    setState({ loading: false, error: null, status: 200, data: res.data });
    if (isRefresh) {
      setFeedback({ type: 'success', message: `${sectionMeta.label} refreshed.` });
    }
  }, [sectionSlug, sectionMeta.label]);

  useEffect(() => {
    load(false);
    return () => {
      seqRef.current += 1;
    };
  }, [load]);

  const roleLabel = state.data?.role_label || crmProfile?.role_label || null;
  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'Outreach', tabId: 'outreach:overview' },
    { label: sectionMeta.label },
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
      return <CRMLoadingState label={`Loading ${sectionMeta.label}...`} />;
    }
    if (state.status === 401 || state.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={state.status}
          message={
            state.status === 401
              ? 'Please sign in with an authorized staff account to access this Outreach section.'
              : state.error || `Your role does not have permission to view ${sectionMeta.label}.`
          }
          onGoBack={() => onNavigateTab?.('outreach:overview')}
        />
      );
    }
    if (state.error) {
      return (
        <CRMErrorState
          title={`Unable to load ${sectionMeta.label}`}
          message={state.error}
          onRetry={() => load(true)}
        />
      );
    }

    const items = Array.isArray(state.data?.items) ? state.data.items : [];
    const linked = state.data?.linked_crm || {};
    const readiness = state.data?.readiness || {};
    const metrics = state.data?.metrics || {};
    const calUrl = readiness.consultations?.booking_url || 'https://cal.com/brixellabs-mqdv2z';
    const IconComp = sectionMeta.icon;

    const contextualPanels = () => {
      if (sectionSlug === 'ai') {
        return (
          <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-2 text-xs">
            <div className="flex items-center gap-2 text-white font-semibold">
              <ShieldCheck className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
              <span>AI Provider Status (Masked)</span>
            </div>
            <p className="text-slate-300 leading-relaxed">{readiness.ai_provider?.reason}</p>
            <p className="text-slate-400">
              Guardrail: Human approval required before any drafted message is queued or sent. Credentials are never stored in the database.
            </p>
          </div>
        );
      }
      if (sectionSlug === 'settings') {
        return (
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
            <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-1.5">
              <h3 className="font-semibold text-white">Sending Kill-Switch & Caps</h3>
              <p className="text-slate-300">
                Status:{' '}
                <strong className={readiness.sending_enabled ? 'text-[#2DD8C9]' : 'text-amber-300'}>
                  {readiness.sending_enabled ? 'Enabled' : 'Paused (Safe Default)'}
                </strong>
              </p>
              <p className="text-slate-300">Timezone: {readiness.timezone || 'Asia/Karachi'}</p>
              <p className="text-slate-300">Active suppressions: {metrics.suppressions ?? 0}</p>
              <p className="text-slate-300">Consent records: {metrics.consent_records ?? 0}</p>
            </div>
            <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-5 space-y-1.5">
              <h3 className="font-semibold text-white">Connected Services (Masked)</h3>
              <p className="text-slate-300">
                Email Provider: <strong className="text-white">{readiness.email_provider?.provider || 'none'}</strong>
              </p>
              <p className="text-slate-300">
                Scheduler: <strong className="text-white">{readiness.scheduler?.configured ? 'Configured' : 'Not configured'}</strong>
              </p>
              <p className="text-slate-300">
                Inbound Reply Sync: <strong className="text-white">Not configured</strong>
              </p>
              <p className="text-slate-300">
                Cal.com Webhooks: <strong className="text-white">{readiness.consultations?.webhook_configured ? 'Configured' : 'Link only'}</strong>
              </p>
            </div>
          </div>
        );
      }
      if (sectionSlug === 'reports') {
        const rows = [
          { label: 'Companies', value: metrics.companies ?? 0 },
          { label: 'Prospects', value: metrics.prospects ?? 0 },
          { label: 'Campaigns', value: metrics.campaigns ?? 0 },
          { label: 'Outbound Messages', value: metrics.outbound_messages ?? 0 },
          { label: 'Bounced', value: metrics.bounced_messages ?? 0 },
          { label: 'Replied Threads', value: metrics.inbound_threads ?? 0 },
          { label: 'Suppressed Emails', value: metrics.suppressions ?? 0 },
          { label: 'Webhook Events', value: metrics.webhook_events ?? 0 },
        ];
        return (
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            {rows.map((row) => (
              <div key={row.label} className="rounded-2xl border border-white/10 bg-[#0A1E2B] p-4">
                <p className="text-[11px] uppercase tracking-wider text-slate-300">{row.label}</p>
                <p className="mt-1.5 text-2xl font-bold text-white tabular-nums">{row.value}</p>
              </div>
            ))}
          </div>
        );
      }
      return null;
    };

    return (
      <>
        {!state.data?.schema_ready ? (
          <CRMFeedbackBanner
            type="info"
            message="Outreach migration 0014 is not yet applied on this database. Existing CRM records remain untouched."
          />
        ) : null}

        {/* Linked Existing CRM Strip */}
        <section aria-label="Linked CRM records" className="rounded-2xl border border-white/10 bg-[#0A1E2B] px-4 py-3 flex flex-wrap items-center gap-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300 mr-1">
            Linked CRM:
          </span>
          {LINKED_CRM_SHORTCUTS.map((link) => {
            if (link.external) {
              return (
                <a
                  key={link.key}
                  href={calUrl}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg border border-white/15 bg-[#031019] text-[11px] font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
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
                className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg border border-white/15 bg-[#031019] text-[11px] font-medium text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
              >
                <span>{link.label}</span>
                {count !== null && count !== undefined ? (
                  <span className="text-[#2DD8C9] font-bold tabular-nums">{count}</span>
                ) : null}
              </button>
            );
          })}
        </section>

        {contextualPanels()}

        {items.length > 0 ? (
          <div className="rounded-2xl border border-white/10 bg-[#0A1E2B] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-white/10 bg-[#031019]/70 text-slate-300 uppercase tracking-wider text-[11px]">
                  <tr>
                    <th className="py-3 px-4">Record</th>
                    <th className="py-3 px-4">Details</th>
                    <th className="py-3 px-4">Status</th>
                    <th className="py-3 px-4">Meta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-white/[0.06]">
                  {items.map((item) => (
                    <tr key={item.id} className="hover:bg-white/[0.03]">
                      <td className="py-3 px-4 font-semibold text-white">{item.title}</td>
                      <td className="py-3 px-4 text-slate-300">{item.subtitle}</td>
                      <td className="py-3 px-4">
                        <span className="inline-flex px-2 py-0.5 rounded-full text-[11px] font-medium bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">
                          {item.status}
                        </span>
                      </td>
                      <td className="py-3 px-4 text-slate-300">{item.meta}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ) : (
          <CRMEmptyState
            icon={IconComp}
            title={sectionMeta.emptyTitle}
            description={sectionMeta.emptyDescription}
            action={
              <button
                type="button"
                onClick={() => onNavigateTab?.('outreach:overview')}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-lg border border-[#2DD8C9]/40 bg-[#2DD8C9]/10 text-[#2DD8C9] hover:bg-[#2DD8C9]/20 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
              >
                <span>Back to Outreach Overview</span>
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            }
          />
        )}
      </>
    );
  };

  return (
    <CRMLayout
      title={sectionMeta.label}
      subtitle={sectionMeta.subtitle}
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

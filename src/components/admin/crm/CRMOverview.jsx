import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  ArrowRight,
  Clock,
  Layers,
  MessageSquare,
  RefreshCw,
  Users,
} from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRM_SECTION_MAP } from './crmConfig';
import { CRMLayout } from './CRMLayout';
import {
  CRMEmptyState,
  CRMErrorState,
  CRMFeedbackBanner,
  CRMLoadingState,
  CRMUnauthorizedState,
} from './CRMStates';

export default function CRMOverview({ onNavigateTab, crmProfile }) {
  const [state, setState] = useState({
    loading: true,
    error: null,
    status: null,
    data: null,
  });
  const [feedback, setFeedback] = useState(null);
  const requestSeqRef = useRef(0);

  const loadOverview = useCallback(async (isRefresh = false) => {
    const seq = ++requestSeqRef.current;
    setState((prev) => ({ ...prev, loading: true, error: null, status: null }));
    if (isRefresh) setFeedback(null);

    const res = await apiClient.getCRMOverview();
    if (seq !== requestSeqRef.current) return;

    if (!res.ok) {
      setState({
        loading: false,
        error: res.networkError
          ? 'Cannot reach the Django API server. Start the backend or verify your connection and retry.'
          : res.error || 'Failed to load CRM overview.',
        status: res.status || (res.networkError ? 0 : 500),
        data: null,
      });
      return;
    }

    setState({ loading: false, error: null, status: 200, data: res.data });
    if (isRefresh) {
      setFeedback({ type: 'success', message: 'CRM overview refreshed from backend.' });
    }
  }, []);

  useEffect(() => {
    loadOverview(false);
    return () => {
      requestSeqRef.current += 1;
    };
  }, [loadOverview]);

  const roleLabel = state.data?.role_label || crmProfile?.role_label || null;
  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM' },
  ];

  const actions = (
    <button
      type="button"
      onClick={() => loadOverview(true)}
      disabled={state.loading}
      className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] disabled:opacity-50 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
    >
      <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
      <span>Refresh</span>
    </button>
  );

  const renderContent = () => {
    if (state.loading) {
      return <CRMLoadingState label="Loading CRM overview..." />;
    }

    if (state.status === 401 || state.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={state.status}
          message={
            state.status === 401
              ? 'Please sign in with a Django staff account to access the CRM workspace.'
              : state.error
          }
          onGoBack={() => onNavigateTab?.('overview')}
        />
      );
    }

    if (state.error) {
      return <CRMErrorState message={state.error} onRetry={() => loadOverview(true)} />;
    }

    const metrics = state.data?.metrics || {};
    const recentLeads = state.data?.recentLeads || [];
    const recentActivity = state.data?.recentActivity || [];
    const availableSections = state.data?.availableSections || [];
    const canViewLeads = state.data?.canViewLeads ?? (metrics.totalLeads !== null && metrics.totalLeads !== undefined);
    const canViewAudit = state.data?.canViewAudit ?? (state.data?.role === 'admin');

    const kpiCards = [
      {
        label: 'Total Leads',
        value: metrics.totalLeads,
        hint: 'From existing Inquiry records',
        icon: Users,
        visible: metrics.totalLeads !== null && metrics.totalLeads !== undefined,
        onClick: () => onNavigateTab?.('crm:leads'),
      },
      {
        label: 'New Leads',
        value: metrics.newLeads,
        hint: 'Status: New',
        icon: MessageSquare,
        visible: metrics.newLeads !== null && metrics.newLeads !== undefined,
        onClick: () => onNavigateTab?.('crm:leads'),
      },
      {
        label: 'Active Services',
        value: metrics.activeServices ?? 0,
        hint: 'Published CMS services',
        icon: Layers,
        visible: true,
        onClick: () => onNavigateTab?.('services'),
      },
      {
        label: 'Active Team',
        value: metrics.activeTeamMembers ?? 0,
        hint: 'Team directory records',
        icon: Users,
        visible: true,
        onClick: () => onNavigateTab?.('team'),
      },
    ].filter((c) => c.visible);

    return (
      <>
        <CRMFeedbackBanner
          type={feedback?.type}
          message={feedback?.message}
          onDismiss={() => setFeedback(null)}
        />

        {/* KPI Cards */}
        <section aria-label="CRM summary metrics" className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
          {kpiCards.map((card) => {
            const Icon = card.icon;
            return (
              <button
                key={card.label}
                type="button"
                onClick={card.onClick}
                className="text-left p-4 rounded-xl border border-white/10 bg-[#0A1E2B]/85 hover:border-[#2DD8C9]/50 focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
              >
                <div className="flex items-center justify-between gap-2 mb-2">
                  <span className="text-xs text-slate-300 font-medium">{card.label}</span>
                  <Icon className="w-4 h-4 text-[#2DD8C9]" aria-hidden="true" />
                </div>
                <div className="text-2xl font-bold text-white tracking-tight">{card.value}</div>
                <div className="text-[11px] text-slate-400 mt-1">{card.hint}</div>
              </button>
            );
          })}
        </section>

        {/* Foundation Modules Directory */}
        <section aria-label="CRM modules" className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">Authorized CRM Sections</h3>
            <span className="text-[11px] text-slate-400">
              {availableSections.length} module{availableSections.length === 1 ? '' : 's'} enabled for your role
            </span>
          </div>

          {availableSections.length === 0 ? (
            <CRMEmptyState
              title="No CRM modules assigned"
              description="Your account can access CRM Overview, but no additional modules are enabled for your role."
            />
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
              {availableSections.map((sec) => {
                const cfg = CRM_SECTION_MAP[sec.slug];
                const Icon = cfg?.icon || Layers;
                return (
                  <button
                    key={sec.slug}
                    type="button"
                    onClick={() => onNavigateTab?.(`crm:${sec.slug}`)}
                    className="text-left p-4 rounded-xl border border-white/10 bg-[#0A1E2B]/70 hover:bg-[#0A1E2B] hover:border-[#2DD8C9]/50 focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors flex flex-col justify-between gap-3 cursor-pointer"
                  >
                    <div className="space-y-2">
                      <div className="flex items-center justify-between gap-2">
                        <div className="w-8 h-8 rounded-lg bg-[#2DD8C9]/10 border border-[#2DD8C9]/30 flex items-center justify-center text-[#2DD8C9]">
                          <Icon className="w-4 h-4" aria-hidden="true" />
                        </div>
                        <span className="px-2 py-0.5 rounded-full text-[10px] font-mono bg-white/5 border border-white/10 text-slate-300">
                          {sec.phase}
                        </span>
                      </div>
                      <h4 className="text-sm font-semibold text-white">{sec.title}</h4>
                      <p className="text-xs text-slate-300 leading-relaxed">{sec.subtitle}</p>
                    </div>
                    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#2DD8C9]">
                      <span>Open section</span>
                      <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
                    </span>
                  </button>
                );
              })}
            </div>
          )}
        </section>

        {/* Recent Leads & Audit Activity (rendered only for authorized roles) */}
        {(canViewLeads || canViewAudit) ? (
          <div className={`grid grid-cols-1 ${canViewLeads && canViewAudit ? 'lg:grid-cols-2' : ''} gap-4`}>
            {canViewLeads ? (
              <section
                aria-label="Recent inbound leads"
                className="rounded-2xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden"
              >
                <div className="px-4 py-3.5 border-b border-white/10 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">Recent Inquiries</h3>
                  <button
                    type="button"
                    onClick={() => onNavigateTab?.('inquiries')}
                    className="text-xs text-[#2DD8C9] hover:underline focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] rounded px-1 cursor-pointer"
                  >
                    Open Messages
                  </button>
                </div>
                {recentLeads.length === 0 ? (
                  <div className="p-6 text-xs text-slate-300 text-center">
                    No inbound inquiries recorded yet.
                  </div>
                ) : (
                  <ul className="divide-y divide-white/10">
                    {recentLeads.map((lead) => (
                      <li key={lead.id} className="px-4 py-3 flex items-center justify-between gap-3 text-xs">
                        <div className="min-w-0">
                          <p className="font-semibold text-white truncate">{lead.name}</p>
                          <p className="text-slate-300 truncate">
                            {lead.company || 'Individual'} · {lead.service}
                          </p>
                        </div>
                        <span className="shrink-0 px-2 py-0.5 rounded-full text-[10px] font-medium bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">
                          {lead.status}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ) : null}

            {canViewAudit ? (
              <section
                aria-label="Recent audit activity"
                className="rounded-2xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden"
              >
                <div className="px-4 py-3.5 border-b border-white/10 flex items-center justify-between">
                  <h3 className="text-sm font-semibold text-white">Recent Audit Activity</h3>
                  <button
                    type="button"
                    onClick={() => onNavigateTab?.('audit')}
                    className="text-xs text-[#2DD8C9] hover:underline focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] rounded px-1 cursor-pointer"
                  >
                    Open Activity
                  </button>
                </div>
                {recentActivity.length === 0 ? (
                  <div className="p-6 text-xs text-slate-300 text-center">
                    No audit entries recorded yet.
                  </div>
                ) : (
                  <ul className="divide-y divide-white/10">
                    {recentActivity.map((entry) => (
                      <li key={entry.id} className="px-4 py-3 flex items-start justify-between gap-3 text-xs">
                        <div className="min-w-0 space-y-0.5">
                          <p className="font-semibold text-white truncate">{entry.action}</p>
                          <p className="text-slate-300 truncate">{entry.details}</p>
                        </div>
                        <span className="shrink-0 inline-flex items-center gap-1 text-[10px] text-slate-400 font-mono">
                          <Clock className="w-3 h-3" aria-hidden="true" />
                          <span>{entry.user}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            ) : null}
          </div>
        ) : null}
      </>
    );
  };

  return (
    <CRMLayout
      title="CRM Overview"
      subtitle="Foundation workspace connected to existing Django authentication, RBAC groups, and live records."
      breadcrumbs={breadcrumbs}
      roleLabel={roleLabel}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {renderContent()}
    </CRMLayout>
  );
}

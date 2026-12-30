import React, { useCallback, useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, RefreshCw } from 'lucide-react';
import { apiClient } from '../../../api/client';
import { CRM_SECTION_MAP } from './crmConfig';
import { CRMLayout } from './CRMLayout';
import { CRMErrorState, CRMFeedbackBanner, CRMLoadingState, CRMUnauthorizedState, CRMEmptyState } from './CRMStates';
import { decodeDisplayText, formatInquiryDate } from '../../../utils/inquiryUtils';

export default function CRMSectionFoundation({ sectionSlug, onNavigateTab, crmProfile }) {
  const localMeta = CRM_SECTION_MAP[sectionSlug];
  const [state, setState] = useState({
    loading: true,
    error: null,
    status: null,
    data: null,
  });
  const [feedback, setFeedback] = useState(null);
  const [crmLeads, setCrmLeads] = useState([]);
  const [leadsError, setLeadsError] = useState(null);
  const requestSeqRef = useRef(0);

  const loadSection = useCallback(
    async (isRefresh = false) => {
      const seq = ++requestSeqRef.current;
      setState({ loading: true, error: null, status: null, data: null });
      if (isRefresh) setFeedback(null);

      const res = await apiClient.getCRMSection(sectionSlug);
      if (seq !== requestSeqRef.current) return;

      if (!res.ok) {
        setState({
          loading: false,
          error: res.networkError
            ? 'Cannot reach the Django API server. Start the backend or verify your connection and retry.'
            : res.error || 'Unable to verify access for this CRM section.',
          status: res.status || (res.networkError ? 0 : 500),
          data: null,
        });
        return;
      }

      setState({ loading: false, error: null, status: 200, data: res.data });
      if (sectionSlug === 'leads') {
        setLeadsError(null);
        const leadsRes = await apiClient.getCRMLeads();
        if (seq !== requestSeqRef.current) return;
        if (leadsRes.ok && Array.isArray(leadsRes.data)) {
          setCrmLeads(leadsRes.data);
        } else {
          setCrmLeads([]);
          setLeadsError(
            leadsRes.networkError
              ? 'Cannot reach the server to load converted CRM leads.'
              : leadsRes.error || 'Failed to load converted CRM leads.'
          );
        }
      }
      if (isRefresh) {
        setFeedback({ type: 'success', message: `${res.data.title} status refreshed.` });
      }
    },
    [sectionSlug]
  );

  useEffect(() => {
    loadSection(false);
    return () => {
      requestSeqRef.current += 1;
    };
  }, [loadSection]);

  const title = state.data?.title || localMeta?.label || 'CRM Section';
  const subtitle = state.data?.subtitle || localMeta?.subtitle || '';
  const roleLabel = state.data?.role_label || crmProfile?.role_label || null;
  const Icon = localMeta?.icon;

  const breadcrumbs = [
    { label: 'Admin', tabId: 'overview' },
    { label: 'CRM', tabId: 'crm:overview' },
    { label: title },
  ];

  const actions = (
    <>
      <button
        type="button"
        onClick={() => onNavigateTab?.('crm:overview')}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg border border-white/15 bg-white/5 text-white hover:border-[#2DD8C9] hover:text-[#2DD8C9] text-xs font-medium focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
      >
        <ArrowLeft className="w-3.5 h-3.5" aria-hidden="true" />
        <span>Overview</span>
      </button>
      <button
        type="button"
        onClick={() => loadSection(true)}
        disabled={state.loading}
        className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] disabled:opacity-50 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
      >
        <RefreshCw className={`w-3.5 h-3.5 ${state.loading ? 'animate-spin' : ''}`} aria-hidden="true" />
        <span>Refresh</span>
      </button>
    </>
  );

  const renderContent = () => {
    if (state.loading) {
      return <CRMLoadingState label={`Loading ${title}...`} />;
    }

    if (state.status === 401 || state.status === 403) {
      return (
        <CRMUnauthorizedState
          statusCode={state.status}
          message={
            state.status === 401
              ? 'Please sign in with a Django staff account to access this CRM section.'
              : state.error
          }
          onGoBack={() => onNavigateTab?.('crm:overview')}
        />
      );
    }

    if (state.status === 404) {
      return (
        <CRMErrorState
          title="CRM Section Not Found"
          message="The requested CRM route does not exist."
          retryLabel="Back to CRM Overview"
          onRetry={() => onNavigateTab?.('crm:overview')}
        />
      );
    }

    if (state.error) {
      return <CRMErrorState message={state.error} onRetry={() => loadSection(true)} />;
    }

    const existingCount = state.data?.existing_record_count ?? 0;

    return (
      <>
        <CRMFeedbackBanner
          type={feedback?.type}
          message={feedback?.message}
          onDismiss={() => setFeedback(null)}
        />

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-4">
            <p className="text-[11px] uppercase tracking-wider text-slate-400">Module Phase</p>
            <p className="text-sm font-semibold text-white mt-1">{state.data?.phase || 'Foundation'}</p>
          </div>
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-4">
            <p className="text-[11px] uppercase tracking-wider text-slate-400">Access Mode</p>
            <p className="text-sm font-semibold text-[#2DD8C9] mt-1">
              {state.data?.can_write ? 'Read & Write Authorized' : 'Read-Only Authorized'}
            </p>
          </div>
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 p-4">
            <p className="text-[11px] uppercase tracking-wider text-slate-400">Linked Backend Records</p>
            <p className="text-sm font-semibold text-white mt-1">
              {sectionSlug === 'leads' ? existingCount : 'Not wired yet'}
            </p>
          </div>
        </div>

        {sectionSlug === 'leads' ? (
          <div className="rounded-xl border border-white/10 bg-[#0A1E2B]/80 overflow-hidden">
            <div className="px-4 py-3 border-b border-white/10 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h3 className="text-sm font-semibold text-white">Converted CRM Leads ({crmLeads.length})</h3>
                <p className="text-[11px] text-slate-400">
                  Traceable leads converted from website inquiries without altering original inquiry records.
                </p>
              </div>
              <button
                type="button"
                onClick={() => onNavigateTab?.('inquiries')}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-[#2DD8C9] text-[#0A1E2B] hover:bg-[#5ce5d8] text-xs font-semibold cursor-pointer"
              >
                <span>Open Messages &amp; Inquiries</span>
                <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
              </button>
            </div>
            {leadsError ? (
              <div className="p-6">
                <CRMErrorState
                  title="Could Not Load CRM Leads"
                  message={leadsError}
                  onRetry={() => loadSection(true)}
                />
              </div>
            ) : crmLeads.length === 0 ? (
              <div className="p-8 text-center text-xs text-slate-300">
                No inquiries have been converted to CRM leads yet. Open Messages &amp; Inquiries and click &ldquo;Convert to Lead&rdquo;.
              </div>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs text-slate-200">
                  <thead className="bg-[#031019]/70 text-[11px] uppercase tracking-wider text-slate-400 border-b border-white/10">
                    <tr>
                      <th className="py-2.5 px-4">Lead</th>
                      <th className="py-2.5 px-4">Service &amp; Budget</th>
                      <th className="py-2.5 px-4">Stage</th>
                      <th className="py-2.5 px-4">Converted</th>
                      <th className="py-2.5 px-4 text-right">Original Inquiry</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-white/[0.06]">
                    {crmLeads.map((lead) => (
                      <tr key={lead.id} className="hover:bg-white/[0.03]">
                        <td className="py-3 px-4">
                          <div className="font-semibold text-white">{decodeDisplayText(lead.name)}</div>
                          <div className="text-[11px] text-slate-400 font-mono">{decodeDisplayText(lead.email)}</div>
                          {lead.company ? (
                            <div className="text-[11px] text-slate-400">{decodeDisplayText(lead.company)}</div>
                          ) : null}
                        </td>
                        <td className="py-3 px-4">
                          <div className="text-white">{decodeDisplayText(lead.service || '—')}</div>
                          <div className="text-[11px] text-slate-400">{decodeDisplayText(lead.budget || 'Undisclosed')}</div>
                        </td>
                        <td className="py-3 px-4">
                          <span className="px-2 py-0.5 rounded-full text-[10px] font-semibold bg-[#2DD8C9]/15 text-[#2DD8C9] border border-[#2DD8C9]/30">
                            {lead.stage}
                          </span>
                        </td>
                        <td className="py-3 px-4 text-[11px] text-slate-400 font-mono">
                          {formatInquiryDate(lead.converted_at || lead.created_at)}
                        </td>
                        <td className="py-3 px-4 text-right">
                          {lead.source_inquiry_id ? (
                            <button
                              type="button"
                              onClick={() => {
                                const targetUrl = `/admin/messages?inquiry=${encodeURIComponent(lead.source_inquiry_id)}`;
                                window.history.pushState({}, '', targetUrl);
                                onNavigateTab?.('inquiries');
                              }}
                              className="inline-flex items-center gap-1 text-[#2DD8C9] hover:underline font-mono text-[11px] cursor-pointer"
                            >
                              <span>{lead.source_inquiry_id}</span>
                              <ArrowRight className="w-3 h-3" aria-hidden="true" />
                            </button>
                          ) : (
                            <span className="text-slate-500">—</span>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        ) : (
          <CRMEmptyState
            icon={Icon}
            title={`${title} Foundation Ready`}
            description={
              state.data?.description ||
              'Navigation, breadcrumb layout, and server-side RBAC are active. Full module CRUD will be built in the next approved phase.'
            }
          />
        )}
      </>
    );
  };

  return (
    <CRMLayout
      title={title}
      subtitle={subtitle}
      breadcrumbs={breadcrumbs}
      roleLabel={roleLabel}
      actions={actions}
      onNavigateTab={onNavigateTab}
    >
      {renderContent()}
    </CRMLayout>
  );
}

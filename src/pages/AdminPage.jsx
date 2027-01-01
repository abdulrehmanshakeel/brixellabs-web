import React, { useState, useEffect, useRef } from 'react';
import { adminStorage } from '../utils/adminStorage';
import AdminLogin from '../components/admin/AdminLogin';
import AdminSidebar from '../components/admin/AdminSidebar';
import AdminHeader from '../components/admin/AdminHeader';
import AdminOverview from '../components/admin/AdminOverview';
import AdminInquiries from '../components/admin/AdminInquiries';
import AdminServices from '../components/admin/AdminServices';
import AdminPortfolio from '../components/admin/AdminPortfolio';
import AdminTeam from '../components/admin/AdminTeam';
import AdminSettings from '../components/admin/AdminSettings';
import AdminAuditLogs from '../components/admin/AdminAuditLogs';
import CRMOverview from '../components/admin/crm/CRMOverview';
import CRMLeads from '../components/admin/crm/CRMLeads';
import CRMClients from '../components/admin/crm/CRMClients';
import CRMDeals from '../components/admin/crm/CRMDeals';
import CRMProposals from '../components/admin/crm/CRMProposals';
import CRMEmails from '../components/admin/crm/CRMEmails';
import CRMTasks from '../components/admin/crm/CRMTasks';
import CRMNotifications from '../components/admin/crm/CRMNotifications';
import CRMProjects from '../components/admin/crm/CRMProjects';
import CRMInvoices from '../components/admin/crm/CRMInvoices';
import CRMAutomations from '../components/admin/crm/CRMAutomations';
import CRMReports from '../components/admin/crm/CRMReports';
import CRMAuditLogs from '../components/admin/crm/CRMAuditLogs';
import CRMSettings from '../components/admin/crm/CRMSettings';
import CRMSectionFoundation from '../components/admin/crm/CRMSectionFoundation';
import OutreachOverview from '../components/admin/outreach/OutreachOverview';
import OutreachProspects from '../components/admin/outreach/OutreachProspects';
import OutreachCampaigns from '../components/admin/outreach/OutreachCampaigns';
import OutreachSequences from '../components/admin/outreach/OutreachSequences';
import OutreachTemplates from '../components/admin/outreach/OutreachTemplates';
import OutreachAI from '../components/admin/outreach/OutreachAI';
import OutreachTimeline from '../components/admin/outreach/OutreachTimeline';
import OutreachInbox from '../components/admin/outreach/OutreachInbox';
import OutreachOutbox from '../components/admin/outreach/OutreachOutbox';
import OutreachSettings from '../components/admin/outreach/OutreachSettings';
import OutreachReports from '../components/admin/outreach/OutreachReports';
import OutreachSectionView from '../components/admin/outreach/OutreachSectionView';
import { OUTREACH_TAB_PREFIX } from '../components/admin/outreach/outreachConfig';
import {
  CRM_TAB_PREFIX,
  resolveAdminTabFromPath,
  resolvePathFromAdminTab,
} from '../components/admin/crm/crmConfig';
import { apiClient } from '../api/client';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

export default function AdminPage() {
  const [isAuthenticated, setIsAuthenticated] = useState(adminStorage.isAuthenticated());
  const [activeTab, setActiveTabState] = useState(() =>
    resolveAdminTabFromPath(window.location.pathname)
  );
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);
  const [unreadNotifications, setUnreadNotifications] = useState(null);
  const [toast, setToast] = useState(null);
  const [crmProfile, setCrmProfile] = useState(null);
  const [crmAuthError, setCrmAuthError] = useState(null);
  const [inquiryUnreadCount, setInquiryUnreadCount] = useState(0);
  const profileSeqRef = useRef(0);

  const setActiveTab = (nextTab) => {
    setActiveTabState(nextTab);
    const targetPath = resolvePathFromAdminTab(nextTab);
    if (window.location.pathname !== targetPath) {
      window.history.pushState({}, '', targetPath);
    }
  };

  // Dynamic Data States
  const [inquiries, setInquiries] = useState([]);
  const [services, setServices] = useState([]);
  const [portfolio, setPortfolio] = useState([]);
  const [team, setTeam] = useState([]);
  const [settings, setSettings] = useState({});
  const [auditLogs, setAuditLogs] = useState([]);

  const refreshData = () => {
    setInquiries(adminStorage.getInquiries());
    setServices(adminStorage.getServices());
    setPortfolio(adminStorage.getPortfolio());
    setTeam(adminStorage.getTeam());
    setSettings(adminStorage.getSettings());
    setAuditLogs(adminStorage.getAuditLogs());
  };

  const handleSummaryChange = React.useCallback((summary) => {
    if (summary && typeof summary.unread === 'number') {
      setInquiryUnreadCount(summary.unread);
    }
  }, []);

  const loadCrmProfile = async () => {
    const seq = ++profileSeqRef.current;
    const res = await apiClient.getCRMMe();
    if (seq !== profileSeqRef.current) return;
    if (res.ok && res.data) {
      setCrmProfile(res.data);
      setCrmAuthError(null);
      if (res.data.allowed_sections?.includes('leads')) {
        const inqRes = await apiClient.getInquiries({ page: 1, page_size: 1 });
        if (seq !== profileSeqRef.current) return;
        if (inqRes.ok && inqRes.data?.summary) {
          setInquiryUnreadCount(inqRes.data.summary.unread ?? 0);
        }
      }
    } else {
      setCrmProfile(null);
      setCrmAuthError(res.status || 'offline');
    }
  };

  useEffect(() => {
    const handlePopState = () => {
      setActiveTabState(resolveAdminTabFromPath(window.location.pathname));
    };
    window.addEventListener('popstate', handlePopState);
    return () => window.removeEventListener('popstate', handlePopState);
  }, []);

  useEffect(() => {
    // Strictly enforce noindex & nofollow directives for search engine crawlers
    document.title = 'Admin Command Center | BrixelLabs Portal';

    const setMetaTag = (name, content) => {
      let tag = document.querySelector(`meta[name="${name}"]`);
      if (!tag) {
        tag = document.createElement('meta');
        tag.name = name;
        document.head.appendChild(tag);
      }
      tag.content = content;
    };

    setMetaTag('robots', 'noindex, nofollow, noarchive, nosnippet');
    setMetaTag('googlebot', 'noindex, nofollow, noarchive, nosnippet');
    setMetaTag('bingbot', 'noindex, nofollow, noarchive, nosnippet');

    refreshData();
    if (isAuthenticated) {
      loadCrmProfile();
    } else {
      setCrmProfile(null);
      setCrmAuthError(null);
    }
    window.scrollTo(0, 0);
  }, [isAuthenticated]);

  const showToast = (message, type = 'success') => {
    setToast({ message, type });
    setTimeout(() => {
      setToast(null);
    }, 4000);
  };

  const handleLoginSuccess = () => {
    setIsAuthenticated(true);
    refreshData();
    showToast('Welcome back to BrixelLabs Admin', 'success');
  };

  const handleLogout = () => {
    profileSeqRef.current += 1;
    adminStorage.logout();
    setIsAuthenticated(false);
    setCrmProfile(null);
    setCrmAuthError(null);
    setInquiryUnreadCount(0);
    showToast('Logged out successfully', 'info');
  };

  if (!isAuthenticated) {
    return <AdminLogin onLoginSuccess={handleLoginSuccess} />;
  }

  return (
    <div className="min-h-screen bg-[#030c14] text-slate-100 flex relative selection:bg-cyan-400 selection:text-black font-sans">
      {/* Background ambient light effects matching website */}
      <div className="fixed top-0 right-1/4 w-[600px] h-[400px] bg-cyan-500/5 rounded-full blur-[140px] pointer-events-none" />
      <div className="fixed bottom-0 left-1/3 w-[500px] h-[300px] bg-teal-500/5 rounded-full blur-[120px] pointer-events-none" />

      {/* Toast Notification Container */}
      {toast && (
        <div className="fixed top-6 right-6 z-50 animate-bounce-short flex items-center gap-3 px-4 py-3 rounded-2xl bg-[#061523]/95 backdrop-blur-2xl border border-white/10 shadow-[0_12px_40px_0_rgba(0,0,0,0.7)] text-sm">
          {toast.type === 'success' && <CheckCircle2 className="w-5 h-5 text-white" />}
          {toast.type === 'error' && <AlertCircle className="w-5 h-5 text-white" />}
          {toast.type === 'info' && <Info className="w-5 h-5 text-white" />}
          <span className="font-medium text-white">{toast.message}</span>
          <button onClick={() => setToast(null)} className="text-white hover:opacity-80 ml-2 cursor-pointer">
            <X className="w-4 h-4 text-white" />
          </button>
        </div>
      )}

      {/* Admin Sidebar Navigation */}
      <AdminSidebar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        onLogout={handleLogout}
        crmProfile={crmProfile}
        crmAuthError={crmAuthError}
        inquiriesCount={inquiryUnreadCount}
        servicesCount={services.length}
        portfolioCount={portfolio.length}
        teamCount={team.length}
        isOpen={isSidebarOpen}
        onClose={() => setIsSidebarOpen(false)}
      />

      {/* Main Admin Content Body */}
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-y-auto">
        {/* Top Header */}
        <AdminHeader
          activeTab={activeTab}
          crmProfile={crmProfile}
          isSidebarOpen={isSidebarOpen}
          onLogout={handleLogout}
          onToggleSidebar={() => setIsSidebarOpen(!isSidebarOpen)}
          onNavigateTab={setActiveTab}
          unreadNotifications={unreadNotifications}
          onUnreadChange={setUnreadNotifications}
          onAddLead={() => setActiveTab('inquiries')}
          onExportCSV={async () => {
            const res = await apiClient.exportInquiriesCSV();
            if (res.ok) {
              showToast('Customer inquiries exported to CSV', 'success');
            } else {
              showToast(res.error || 'Could not export inquiries CSV', 'error');
            }
          }}
        />

        {/* Tab Content Panes */}
        <main className="p-4 sm:p-6 lg:p-8 flex-1 max-w-7xl w-full mx-auto pb-16">
          {activeTab === 'overview' && (
            <AdminOverview
              inquiries={inquiries}
              services={services}
              portfolio={portfolio}
              team={team}
              auditLogs={auditLogs}
              setActiveTab={setActiveTab}
            />
          )}

          {activeTab === 'inquiries' && (
            <AdminInquiries
              crmProfile={crmProfile}
              onNavigateTab={setActiveTab}
              onSummaryChange={handleSummaryChange}
              showToast={showToast}
            />
          )}

          {activeTab === 'services' && (
            <AdminServices
              services={services}
              onRefresh={refreshData}
              showToast={showToast}
            />
          )}

          {activeTab === 'portfolio' && (
            <AdminPortfolio
              portfolio={portfolio}
              crmProfile={crmProfile}
              onNavigateTab={setActiveTab}
              onRefresh={refreshData}
              showToast={showToast}
            />
          )}

          {activeTab === 'team' && (
            <AdminTeam
              team={team}
              onRefresh={refreshData}
              showToast={showToast}
            />
          )}

          {activeTab === 'settings' && (
            <AdminSettings
              settings={settings}
              onRefresh={refreshData}
              showToast={showToast}
            />
          )}

          {activeTab === 'audit' && (
            <AdminAuditLogs
              auditLogs={auditLogs}
              onRefresh={refreshData}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:overview' && (
            <CRMOverview
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
            />
          )}

          {activeTab === 'crm:leads' && (
            <CRMLeads
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:clients' && (
            <CRMClients
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:pipeline' && (
            <CRMDeals
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:proposals' && (
            <CRMProposals
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:emails' && (
            <CRMEmails
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:follow-ups' && (
            <CRMTasks
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:notifications' && (
            <CRMNotifications
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              onUnreadChange={setUnreadNotifications}
            />
          )}

          {activeTab === 'crm:projects' && (
            <CRMProjects
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:invoices' && (
            <CRMInvoices
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:automations' && (
            <CRMAutomations
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:reports' && (
            <CRMReports
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab === 'crm:activity' && (
            <CRMAuditLogs
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
            />
          )}

          {activeTab === 'crm:settings' && (
            <CRMSettings
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:overview' && (
            <OutreachOverview
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:prospects' && (
            <OutreachProspects
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:campaigns' && (
            <OutreachCampaigns
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:sequences' && (
            <OutreachSequences
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:templates' && (
            <OutreachTemplates
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:ai' && (
            <OutreachAI
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:tasks' && (
            <OutreachTimeline
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:inbox' && (
            <OutreachInbox
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:outbox' && (
            <OutreachOutbox
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:settings' && (
            <OutreachSettings
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab === 'outreach:reports' && (
            <OutreachReports
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
              showToast={showToast}
            />
          )}

          {activeTab.startsWith(OUTREACH_TAB_PREFIX) && activeTab !== 'outreach:overview' && activeTab !== 'outreach:prospects' && activeTab !== 'outreach:campaigns' && activeTab !== 'outreach:sequences' && activeTab !== 'outreach:templates' && activeTab !== 'outreach:ai' && activeTab !== 'outreach:tasks' && activeTab !== 'outreach:inbox' && activeTab !== 'outreach:outbox' && activeTab !== 'outreach:reports' && activeTab !== 'outreach:settings' && (
            <OutreachSectionView
              sectionSlug={activeTab.slice(OUTREACH_TAB_PREFIX.length)}
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
            />
          )}

          {activeTab.startsWith(CRM_TAB_PREFIX) && activeTab !== 'crm:overview' && activeTab !== 'crm:leads' && activeTab !== 'crm:clients' && activeTab !== 'crm:pipeline' && activeTab !== 'crm:proposals' && activeTab !== 'crm:emails' && activeTab !== 'crm:follow-ups' && activeTab !== 'crm:notifications' && activeTab !== 'crm:projects' && activeTab !== 'crm:invoices' && activeTab !== 'crm:automations' && activeTab !== 'crm:reports' && activeTab !== 'crm:activity' && activeTab !== 'crm:settings' && (
            <CRMSectionFoundation
              sectionSlug={activeTab.slice(CRM_TAB_PREFIX.length)}
              onNavigateTab={setActiveTab}
              crmProfile={crmProfile}
            />
          )}
        </main>
      </div>
    </div>
  );
}

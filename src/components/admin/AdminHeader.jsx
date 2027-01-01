import React, { useEffect, useRef, useState } from 'react';
import { Menu, ArrowUpRight, Download, Bell, CheckCheck } from 'lucide-react';
import { apiClient } from '../../api/client';
import { CRM_SECTION_MAP, CRM_TAB_PREFIX } from './crm/crmConfig';
import { OUTREACH_SECTION_MAP, OUTREACH_TAB_PREFIX } from './outreach/outreachConfig';

const TAB_INFO = {
  overview: { title: 'Dashboard', subtitle: 'Overview & recent updates' },
  inquiries: { title: 'Messages', subtitle: 'Customer inquiries & leads' },
  services: { title: 'Services', subtitle: 'Manage website services' },
  portfolio: { title: 'Projects', subtitle: 'Manage case studies & projects' },
  team: { title: 'Team', subtitle: 'Manage team members' },
  settings: { title: 'Settings', subtitle: 'Website & login settings' },
  audit: { title: 'Activity', subtitle: 'Recent system history' },
};

export const AdminHeader = ({
  activeTab = 'overview',
  activeTabTitle,
  crmProfile = null,
  isSidebarOpen = false,
  onLogout,
  onExportCSV,
  onToggleSidebar,
  onNavigateTab,
  unreadNotifications = null,
  onUnreadChange,
}) => {
  const isCrmTab = typeof activeTab === 'string' && activeTab.startsWith(CRM_TAB_PREFIX);
  const crmMeta = isCrmTab ? CRM_SECTION_MAP[activeTab.slice(CRM_TAB_PREFIX.length)] : null;
  const isOutreachTab = typeof activeTab === 'string' && activeTab.startsWith(OUTREACH_TAB_PREFIX);
  const outreachMeta = isOutreachTab ? OUTREACH_SECTION_MAP[activeTab.slice(OUTREACH_TAB_PREFIX.length)] : null;
  const currentInfo = outreachMeta
    ? { title: outreachMeta.label, subtitle: outreachMeta.subtitle }
    : crmMeta
      ? { title: crmMeta.label, subtitle: crmMeta.subtitle }
      : activeTab === 'crm:notifications'
        ? { title: 'Notifications', subtitle: 'In-app alerts scoped to your account' }
        : TAB_INFO[activeTab] || { title: activeTabTitle || (isOutreachTab ? 'Outreach' : isCrmTab ? 'CRM' : 'Dashboard'), subtitle: '' };
  const displayUsername = crmProfile?.user?.username || 'admin';
  const displayInitial = displayUsername.charAt(0).toUpperCase() || 'A';

  const [bellOpen, setBellOpen] = useState(false);
  const [localUnread, setLocalUnread] = useState(0);
  const [recentNotifs, setRecentNotifs] = useState([]);
  const [notifLoading, setNotifLoading] = useState(false);
  const dropdownRef = useRef(null);

  const badgeCount = unreadNotifications !== null ? unreadNotifications : localUnread;

  useEffect(() => {
    if (!crmProfile) return undefined;
    let active = true;
    (async () => {
      const res = await apiClient.getCRMUnreadNotificationCount();
      if (active && res.ok) {
        const count = res.data.unread_count ?? 0;
        setLocalUnread(count);
        onUnreadChange?.(count);
      }
    })();
    return () => { active = false; };
  }, [crmProfile, onUnreadChange]);

  useEffect(() => {
    if (!bellOpen) return undefined;
    const handleOutside = (e) => {
      if (dropdownRef.current && !dropdownRef.current.contains(e.target)) {
        setBellOpen(false);
      }
    };
    const handleKey = (e) => {
      if (e.key === 'Escape') setBellOpen(false);
    };
    document.addEventListener('mousedown', handleOutside);
    window.addEventListener('keydown', handleKey);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      window.removeEventListener('keydown', handleKey);
    };
  }, [bellOpen]);

  const toggleBell = async () => {
    const next = !bellOpen;
    setBellOpen(next);
    if (next && crmProfile) {
      setNotifLoading(true);
      const res = await apiClient.getCRMNotifications({ page_size: 6 });
      setNotifLoading(false);
      if (res.ok) {
        setRecentNotifs(res.data.results || []);
        const count = res.data.unread_count ?? 0;
        setLocalUnread(count);
        onUnreadChange?.(count);
      }
    }
  };

  const handleQuickMarkRead = async (n) => {
    const res = await apiClient.markCRMNotificationRead(n.id);
    if (res.ok) {
      setRecentNotifs((prev) => prev.map((x) => (x.id === n.id ? { ...x, is_read: true } : x)));
      setLocalUnread(res.data.unread_count);
      onUnreadChange?.(res.data.unread_count);
    }
  };

  const handleQuickMarkAll = async () => {
    const res = await apiClient.markAllCRMNotificationsRead();
    if (res.ok) {
      setRecentNotifs((prev) => prev.map((x) => ({ ...x, is_read: true })));
      setLocalUnread(0);
      onUnreadChange?.(0);
    }
  };

  return (
    <header className="sticky top-0 z-30 bg-[#02070e]/95 backdrop-blur-md border-b border-white/[0.06] px-4 sm:px-6 py-3 flex items-center justify-between gap-4">

      {/* Left: Mobile Toggle & Page Title */}
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onToggleSidebar}
          aria-expanded={isSidebarOpen}
          className="lg:hidden p-1.5 rounded-lg text-white hover:bg-white/[0.04] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
          aria-label="Toggle Sidebar"
        >
          <Menu className="w-5 h-5 text-white" />
        </button>

        <div>
          <h1 className="text-base sm:text-lg font-bold text-white tracking-tight">
            {currentInfo.title}
          </h1>
          <p className="text-[11px] text-slate-400 hidden sm:block">
            {currentInfo.subtitle}
          </p>
        </div>
      </div>

      {/* Right Actions */}
      <div className="flex items-center gap-2">
        {(activeTab === 'inquiries' || activeTab === 'overview') && (
          <button
            onClick={onExportCSV}
            className="px-3 py-1.5 rounded-lg text-slate-200 hover:text-white hover:bg-white/[0.04] border border-white/[0.08] text-xs font-medium flex items-center gap-1.5 transition-colors cursor-pointer"
            title="Download inquiries as CSV"
          >
            <Download className="w-3.5 h-3.5 text-white" />
            <span className="hidden sm:inline">Export CSV</span>
          </button>
        )}

        {crmProfile ? (
          <div className="relative" ref={dropdownRef}>
            <button
              type="button"
              onClick={toggleBell}
              aria-label={`Notifications${badgeCount > 0 ? ` (${badgeCount} unread)` : ''}`}
              aria-expanded={bellOpen}
              className="relative p-2 rounded-lg text-slate-200 hover:text-white hover:bg-white/[0.06] border border-white/[0.08] cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
            >
              <Bell className="w-4 h-4" />
              {badgeCount > 0 ? (
                <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-[#2DD8C9] text-[#0A1E2B] text-[10px] font-bold flex items-center justify-center">
                  {badgeCount > 99 ? '99+' : badgeCount}
                </span>
              ) : null}
            </button>

            {bellOpen ? (
              <div
                role="region"
                aria-label="Recent notifications"
                className="absolute right-0 mt-2 w-80 sm:w-96 rounded-xl border border-white/15 bg-[#0A1E2B] shadow-2xl overflow-hidden z-50 text-xs"
              >
                <div className="px-3.5 py-2.5 border-b border-white/10 flex items-center justify-between">
                  <span className="font-semibold text-white">Notifications ({badgeCount} unread)</span>
                  {badgeCount > 0 ? (
                    <button type="button" onClick={handleQuickMarkAll} className="inline-flex items-center gap-1 text-[11px] text-[#2DD8C9] hover:underline cursor-pointer">
                      <CheckCheck className="w-3 h-3" /><span>Mark all</span>
                    </button>
                  ) : null}
                </div>
                <div className="max-h-72 overflow-y-auto divide-y divide-white/[0.06]">
                  {notifLoading ? (
                    <div className="p-4 text-center text-slate-400">Loading...</div>
                  ) : recentNotifs.length === 0 ? (
                    <div className="p-4 text-center text-slate-400">No notifications yet.</div>
                  ) : recentNotifs.map((n) => (
                    <div key={n.id} className={`p-3 flex items-start justify-between gap-2 ${!n.is_read ? 'bg-[#2DD8C9]/[0.05]' : ''}`}>
                      <div className="min-w-0 flex-1">
                        <div className="font-semibold text-white truncate">{n.title}</div>
                        <div className="text-[11px] text-slate-300 line-clamp-2">{n.message}</div>
                        {n.link_path && n.link_path.startsWith('/admin') && !n.link_path.startsWith('//') ? (
                          <button
                            type="button"
                            onClick={async () => {
                              if (!n.is_read) await handleQuickMarkRead(n);
                              setBellOpen(false);
                              window.location.href = n.link_path;
                            }}
                            className="mt-1 text-[10px] font-semibold text-[#2DD8C9] hover:underline cursor-pointer"
                          >
                            Open record
                          </button>
                        ) : null}
                      </div>
                      {!n.is_read ? (
                        <button type="button" onClick={() => handleQuickMarkRead(n)} className="text-[10px] text-[#2DD8C9] shrink-0 hover:underline cursor-pointer">Read</button>
                      ) : null}
                    </div>
                  ))}
                </div>
                <div className="px-3.5 py-2 border-t border-white/10 text-center">
                  <button
                    type="button"
                    onClick={() => { setBellOpen(false); onNavigateTab?.('crm:notifications'); }}
                    className="text-xs font-semibold text-[#2DD8C9] hover:underline cursor-pointer"
                  >
                    View all notifications
                  </button>
                </div>
              </div>
            ) : null}
          </div>
        ) : null}

        <a
          href="/"
          target="_blank"
          rel="noopener noreferrer"
          className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-slate-200 hover:text-white hover:bg-white/[0.04] border border-white/[0.08] text-xs font-medium transition-colors"
          title="Open website in new tab"
        >
          <span>Live Site</span>
          <ArrowUpRight className="w-3.5 h-3.5 text-white" />
        </a>

        {/* User Pill */}
        <div className="flex items-center gap-2 pl-2 border-l border-white/[0.06]">
          <div className="w-7 h-7 rounded-full bg-white/[0.08] border border-white/20 flex items-center justify-center text-xs font-bold text-white">
            {displayInitial}
          </div>
          <span className="text-xs font-medium text-slate-300 hidden md:inline">
            {displayUsername}
          </span>
        </div>
      </div>
    </header>
  );
};

export default AdminHeader;

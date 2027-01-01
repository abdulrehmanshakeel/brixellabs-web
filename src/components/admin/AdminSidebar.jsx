import React, { useEffect, useState } from 'react';
import {
  LayoutDashboard,
  MessageSquare,
  Layers,
  Briefcase,
  Users,
  Settings,
  Activity,
  LogOut,
  Globe,
  ArrowUpRight,
  ChevronDown,
  Lock,
  X,
} from 'lucide-react';
import logoImg from '../../assets/logo.webp';
import { CRM_SECTIONS, CRM_TAB_PREFIX } from './crm/crmConfig';
import { OUTREACH_SECTIONS, OUTREACH_TAB_PREFIX } from './outreach/outreachConfig';

export const AdminSidebar = ({
  activeTab,
  setActiveTab,
  inquiriesCount = 0,
  crmProfile = null,
  crmAuthError = null,
  onLogout,
  onViewLiveSite = () => {
    window.location.href = '/';
  },
  isOpen = false,
  onClose,
}) => {
  const isCrmActive = typeof activeTab === 'string' && activeTab.startsWith(CRM_TAB_PREFIX);
  const isOutreachActive = typeof activeTab === 'string' && activeTab.startsWith(OUTREACH_TAB_PREFIX);
  const [isCrmExpanded, setIsCrmExpanded] = useState(true);
  const [isOutreachExpanded, setIsOutreachExpanded] = useState(isOutreachActive);

  useEffect(() => {
    if (isCrmActive) {
      setIsCrmExpanded(true);
    }
  }, [isCrmActive]);

  useEffect(() => {
    if (isOutreachActive) {
      setIsOutreachExpanded(true);
    }
  }, [isOutreachActive]);

  useEffect(() => {
    if (!isOpen) return undefined;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') onClose?.();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  const menuItems = [
    { id: 'overview', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'inquiries', label: 'Messages', icon: MessageSquare, badge: inquiriesCount > 0 ? inquiriesCount : null },
    { id: 'services', label: 'Services', icon: Layers },
    { id: 'portfolio', label: 'Projects', icon: Briefcase },
    { id: 'team', label: 'Team', icon: Users },
    { id: 'settings', label: 'Settings', icon: Settings },
    { id: 'audit', label: 'Activity', icon: Activity },
  ];

  const allowedSet = Array.isArray(crmProfile?.allowed_sections)
    ? new Set(crmProfile.allowed_sections)
    : null;

  const visibleCrmSections = allowedSet
    ? CRM_SECTIONS.filter((sec) => allowedSet.has(sec.slug))
    : CRM_SECTIONS.filter((sec) => sec.slug === 'overview');

  const allowedOutreachSet = Array.isArray(crmProfile?.allowed_outreach_sections)
    ? new Set(crmProfile.allowed_outreach_sections)
    : null;

  const visibleOutreachSections = allowedOutreachSet
    ? OUTREACH_SECTIONS.filter((sec) => allowedOutreachSet.has(sec.slug))
    : OUTREACH_SECTIONS.filter((sec) => sec.slug === 'overview');

  const handleNavClick = (tabId) => {
    setActiveTab(tabId);
    if (onClose) onClose();
  };

  return (
    <>
      {/* Mobile Backdrop */}
      {isOpen && (
        <div
          onClick={onClose}
          aria-hidden="true"
          className="fixed inset-0 bg-black/70 backdrop-blur-sm z-40 lg:hidden"
        />
      )}

      <aside
        aria-label="Admin navigation"
        className={`fixed lg:static top-0 left-0 bottom-0 z-50 lg:z-10 w-60 shrink-0 h-screen bg-[#02070e] border-r border-white/[0.06] flex flex-col justify-between transition-transform duration-200 ${
          isOpen ? 'translate-x-0' : '-translate-x-full lg:translate-x-0'
        }`}
      >
        {/* Top Minimal Branding & Scrollable Navigation */}
        <div className="flex flex-col min-h-0 flex-1">
          <div className="px-5 py-5 border-b border-white/[0.06] flex items-center justify-between shrink-0">
            <a
              href="/"
              className="flex items-center gap-2.5 group cursor-pointer select-none focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] rounded-lg"
            >
              <div className="w-8 h-8 rounded-lg bg-white/[0.04] border border-white/10 flex items-center justify-center group-hover:border-cyan-400/40 transition-colors">
                <img
                  src={logoImg}
                  alt="BrixelLabs Logo"
                  className="w-5 h-5 object-contain"
                />
              </div>
              <div>
                <div className="font-heading text-sm font-bold tracking-tight text-white group-hover:text-cyan-300 transition-colors">
                  Brixel<span className="text-cyan-400">Labs</span>
                </div>
                <div className="text-[10px] text-slate-400 font-mono">
                  Admin
                </div>
              </div>
            </a>

            <button
              type="button"
              onClick={onClose}
              aria-label="Close navigation menu"
              className="lg:hidden p-1.5 rounded-lg text-slate-300 hover:text-white hover:bg-white/[0.06] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] cursor-pointer"
            >
              <X className="w-4 h-4" aria-hidden="true" />
            </button>
          </div>

          <nav aria-label="Sidebar menu" className="p-3 space-y-1 overflow-y-auto flex-1">
            {/* Existing Admin Navigation (Preserved) */}
            {menuItems.map((item) => {
              const IconComp = item.icon;
              const isActive = activeTab === item.id;

              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleNavClick(item.id)}
                  aria-current={isActive ? 'page' : undefined}
                  className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${
                    isActive
                      ? 'bg-cyan-500/10 text-cyan-300 font-semibold'
                      : 'text-slate-400 hover:text-white hover:bg-white/[0.03]'
                  }`}
                >
                  <div className="flex items-center gap-2.5">
                    <IconComp className="w-4 h-4 text-white" aria-hidden="true" />
                    <span>{item.label}</span>
                  </div>

                  {item.badge && (
                    <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-cyan-400 text-slate-950">
                      {item.badge}
                    </span>
                  )}
                </button>
              );
            })}

            {/* CRM Foundation Group (Permission-aware; server still enforces access) */}
            <div className="pt-3 mt-3 border-t border-white/[0.06]">
              <button
                type="button"
                onClick={() => setIsCrmExpanded((prev) => !prev)}
                aria-expanded={isCrmExpanded}
                aria-controls="admin-crm-submenu"
                className="w-full flex items-center justify-between px-3 py-1.5 rounded-lg text-[11px] font-semibold uppercase tracking-wider text-[#2DD8C9] hover:bg-[#0A1E2B] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
              >
                <span className="inline-flex items-center gap-1.5">
                  <span>CRM</span>
                  {crmAuthError && !crmProfile ? (
                    <Lock className="w-3 h-3 text-amber-300" aria-label="Server sign-in required" />
                  ) : null}
                </span>
                <ChevronDown
                  className={`w-3.5 h-3.5 transition-transform duration-150 ${
                    isCrmExpanded ? 'rotate-0' : '-rotate-90'
                  }`}
                  aria-hidden="true"
                />
              </button>

              {isCrmExpanded ? (
                <ul id="admin-crm-submenu" className="mt-1 space-y-0.5 pl-1">
                  {visibleCrmSections.map((sec) => {
                    const IconComp = sec.icon;
                    const isActive = activeTab === sec.tabId;
                    const crmLeadsCount = Number(crmProfile?.crm_leads_count) || 0;
                    const badge =
                      sec.slug === 'leads' && crmLeadsCount > 0 ? crmLeadsCount : null;

                    return (
                      <li key={sec.tabId}>
                        <button
                          type="button"
                          onClick={() => handleNavClick(sec.tabId)}
                          aria-current={isActive ? 'page' : undefined}
                          className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${
                            isActive
                              ? 'bg-[#0A1E2B] text-[#2DD8C9] font-semibold border border-[#2DD8C9]/30'
                              : 'text-slate-300 hover:text-white hover:bg-white/[0.04] border border-transparent'
                          }`}
                        >
                          <div className="flex items-center gap-2.5 min-w-0">
                            <IconComp
                              className={`w-3.5 h-3.5 shrink-0 ${
                                isActive ? 'text-[#2DD8C9]' : 'text-slate-300'
                              }`}
                              aria-hidden="true"
                            />
                            <span className="truncate">{sec.shortLabel}</span>
                          </div>
                          {badge ? (
                            <span className="px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-[#2DD8C9] text-[#0A1E2B]">
                              {badge}
                            </span>
                          ) : null}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              ) : null}
            </div>

            {/* Outreach Navigation Group (Additive, permission-aware; server enforces RBAC) */}
            {visibleOutreachSections.length > 0 ? (
              <div className="pt-3 mt-3 border-t border-white/[0.06]">
                <button
                  type="button"
                  onClick={() => setIsOutreachExpanded((prev) => !prev)}
                  aria-expanded={isOutreachExpanded}
                  aria-controls="admin-outreach-submenu"
                  className="w-full flex items-center justify-between px-3 py-1.5 rounded-lg text-[11px] font-semibold uppercase tracking-wider text-[#2DD8C9] hover:bg-[#0A1E2B] focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] transition-colors cursor-pointer"
                >
                  <span className="inline-flex items-center gap-1.5">
                    <span>Outreach</span>
                    {crmAuthError && !crmProfile ? (
                      <Lock className="w-3 h-3 text-amber-300" aria-label="Server sign-in required" />
                    ) : null}
                  </span>
                  <ChevronDown
                    className={`w-3.5 h-3.5 transition-transform duration-150 ${
                      isOutreachExpanded ? 'rotate-0' : '-rotate-90'
                    }`}
                    aria-hidden="true"
                  />
                </button>

                {isOutreachExpanded ? (
                  <ul id="admin-outreach-submenu" className="mt-1 space-y-0.5 pl-1" aria-label="Outreach navigation">
                    {visibleOutreachSections.map((sec) => {
                      const IconComp = sec.icon;
                      const isActive = activeTab === sec.tabId;

                      return (
                        <li key={sec.tabId}>
                          <button
                            type="button"
                            onClick={() => handleNavClick(sec.tabId)}
                            aria-current={isActive ? 'page' : undefined}
                            className={`w-full flex items-center justify-between px-3 py-2 rounded-lg text-xs font-medium transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9] ${
                              isActive
                                ? 'bg-[#0A1E2B] text-[#2DD8C9] font-semibold border border-[#2DD8C9]/30'
                                : 'text-slate-300 hover:text-white hover:bg-white/[0.04] border border-transparent'
                            }`}
                          >
                            <div className="flex items-center gap-2.5 min-w-0">
                              <IconComp
                                className={`w-3.5 h-3.5 shrink-0 ${
                                  isActive ? 'text-[#2DD8C9]' : 'text-slate-300'
                                }`}
                                aria-hidden="true"
                              />
                              <span className="truncate">{sec.shortLabel}</span>
                            </div>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                ) : null}
              </div>
            ) : null}
          </nav>
        </div>

        {/* Bottom Minimal Footer Actions */}
        <div className="p-3 border-t border-white/[0.06] space-y-1 shrink-0">
          <button
            type="button"
            onClick={onViewLiveSite}
            className="w-full py-2 px-3 rounded-lg text-slate-400 hover:text-white hover:bg-white/[0.03] text-xs font-medium flex items-center justify-between transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <div className="flex items-center gap-2">
              <Globe className="w-3.5 h-3.5 text-white" aria-hidden="true" />
              <span>Visit Website</span>
            </div>
            <ArrowUpRight className="w-3 h-3 text-white" aria-hidden="true" />
          </button>

          <button
            type="button"
            onClick={onLogout}
            className="w-full py-2 px-3 rounded-lg text-slate-400 hover:text-rose-400 hover:bg-rose-500/5 text-xs font-medium flex items-center gap-2 transition-colors cursor-pointer focus:outline-none focus:ring-2 focus:ring-[#2DD8C9]"
          >
            <LogOut className="w-3.5 h-3.5 text-white" aria-hidden="true" />
            <span>Log Out</span>
          </button>
        </div>
      </aside>
    </>
  );
};

export default AdminSidebar;

// Unified BrixelLabs Django REST API Client
// In production on Vercel Option B (monorepo), default to same-domain '/api'
const API_BASE_URL = import.meta.env.VITE_API_URL || (import.meta.env.PROD ? '/api' : 'http://127.0.0.1:8000/api');

class ApiClient {
  constructor() {
    this.baseUrl = API_BASE_URL;
  }

  getAuthToken() {
    try {
      const jwt = localStorage.getItem('brixel_jwt_token') || sessionStorage.getItem('brixel_jwt_token');
      if (jwt) return jwt;

      const auth = localStorage.getItem('brixel_admin_auth') || sessionStorage.getItem('brixel_admin_auth');
      if (auth) {
        try {
          const parsed = JSON.parse(auth);
          if (parsed && typeof parsed === 'object') {
            return parsed.token || parsed.access || null;
          }
        } catch (_) {}
      }
    } catch (e) {
      console.warn('Could not read auth token', e);
    }
    return null;
  }

  async request(endpoint, options = {}) {
    const url = `${this.baseUrl}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;
    const token = this.getAuthToken();

    const headers = {
      'Content-Type': 'application/json',
      'Accept': 'application/json',
      ...options.headers,
    };

    if (token) {
      headers['Authorization'] = `Bearer ${token}`;
    }

    const config = {
      ...options,
      headers,
    };

    if (options.body && typeof options.body === 'object') {
      config.body = JSON.stringify(options.body);
    }

    try {
      const response = await fetch(url, config);

      if (response.status === 204) {
        return { ok: true };
      }

      const data = await response.json();

      if (!response.ok) {
        let safeError = 'API Request Failed';
        if (typeof data.detail === 'string') {
          safeError = data.detail;
        } else if (typeof data.error === 'string') {
          safeError = data.error;
        } else if (data.error && typeof data.error === 'object') {
          const firstKey = Object.keys(data.error)[0];
          const firstVal = firstKey ? data.error[firstKey] : null;
          if (Array.isArray(firstVal) && firstVal.length > 0) {
            safeError = `${firstKey}: ${String(firstVal[0])}`;
          } else if (typeof firstVal === 'string') {
            safeError = `${firstKey}: ${firstVal}`;
          }
        }
        return {
          ok: false,
          status: response.status,
          error: safeError,
          data,
        };
      }

      return {
        ok: true,
        status: response.status,
        data,
      };
    } catch (error) {
      console.warn(`Django API connection failed for [${endpoint}]:`, error.message);
      return {
        ok: false,
        networkError: true,
        error: error.message,
      };
    }
  }

  // --- Auth APIs ---
  async login(usernameOrEmail, password) {
    return this.request('/auth/login/', {
      method: 'POST',
      body: { username: usernameOrEmail, password },
    });
  }

  async verify2FA(tempToken, code) {
    return this.request('/auth/2fa/verify/', {
      method: 'POST',
      body: { temp_token: tempToken, code },
    });
  }

  async setup2FA() {
    return this.request('/auth/2fa/setup/', {
      method: 'POST',
    });
  }

  async confirm2FA(code) {
    return this.request('/auth/2fa/confirm/', {
      method: 'POST',
      body: { code },
    });
  }

  async refreshToken(refreshToken) {
    return this.request('/auth/token/refresh/', {
      method: 'POST',
      body: { refresh: refreshToken },
    });
  }

  // --- Health Check ---
  async checkHealth() {
    return this.request('/health/', { method: 'GET' });
  }

  // --- Inquiries / Leads ---
  async getInquiries(params = null) {
    let endpoint = '/inquiries/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') {
          qs.set(k, String(v));
        }
      });
      const built = qs.toString();
      if (built) endpoint = `/inquiries/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getInquiry(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createInquiry(inquiryData) {
    return this.request('/inquiries/', {
      method: 'POST',
      body: inquiryData,
    });
  }

  async updateInquiry(id, updates) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  async deleteInquiry(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/`, {
      method: 'DELETE',
    });
  }

  async restoreInquiry(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/restore/`, {
      method: 'POST',
    });
  }

  async markInquiryRead(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/read/`, {
      method: 'POST',
    });
  }

  async markInquiryUnread(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/unread/`, {
      method: 'POST',
    });
  }

  async archiveInquiry(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/archive/`, {
      method: 'POST',
    });
  }

  async unarchiveInquiry(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/unarchive/`, {
      method: 'POST',
    });
  }

  async getInquiryEmailStatus() {
    return this.request('/inquiries/email-status/', { method: 'GET' });
  }

  async replyToInquiry(id, subject, body) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/reply/`, {
      method: 'POST',
      body: { subject, body },
    });
  }

  async convertInquiryToLead(id) {
    return this.request(`/inquiries/${encodeURIComponent(id)}/convert-to-lead/`, {
      method: 'POST',
    });
  }

  async exportInquiriesCSV() {
    const url = `${this.baseUrl}/inquiries/export-csv/`;
    const token = this.getAuthToken();
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    try {
      const response = await fetch(url, { method: 'GET', headers });
      if (!response.ok) {
        return { ok: false, status: response.status, error: 'Could not export inquiries CSV.' };
      }
      const blob = await response.blob();
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      link.download = `BrixelLabs_Inquiries_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(objUrl);
      return { ok: true };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  // --- Admin Stats ---
  async getAdminStats() {
    return this.request('/admin/stats/', { method: 'GET' });
  }

  // --- CRM Foundation & Leads APIs (Server-side RBAC enforced) ---
  async getCRMMe() {
    return this.request('/crm/me/', { method: 'GET' });
  }

  async getCRMOverview() {
    return this.request('/crm/overview/', { method: 'GET' });
  }

  async getCRMLeads(params = null) {
    let endpoint = '/crm/leads/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/leads/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMLead(id) {
    return this.request(`/crm/leads/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMLead(leadData) {
    return this.request('/crm/leads/', {
      method: 'POST',
      body: leadData,
    });
  }

  async updateCRMLead(id, updates) {
    return this.request(`/crm/leads/${encodeURIComponent(id)}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  async changeCRMLeadStage(id, stage, lostReason = '') {
    return this.request(`/crm/leads/${encodeURIComponent(id)}/stage/`, {
      method: 'POST',
      body: { stage, lost_reason: lostReason },
    });
  }

  async getCRMLeadOwners() {
    return this.request('/crm/leads/owners/', { method: 'GET' });
  }

  async checkCRMLeadDuplicate(email, company = '') {
    const qs = new URLSearchParams({ email: email || '', company: company || '' });
    return this.request(`/crm/leads/check-duplicate/?${qs.toString()}`, { method: 'GET' });
  }

  async convertLeadToClient(leadId) {
    return this.request(`/crm/leads/${encodeURIComponent(leadId)}/convert-to-client/`, {
      method: 'POST',
    });
  }

  // --- CRM Clients ---
  async getCRMClients(params = null) {
    let endpoint = '/crm/clients/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/clients/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMClient(id) {
    return this.request(`/crm/clients/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMClient(clientData) {
    return this.request('/crm/clients/', {
      method: 'POST',
      body: clientData,
    });
  }

  async updateCRMClient(id, updates) {
    return this.request(`/crm/clients/${encodeURIComponent(id)}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  async getCRMClientOwners() {
    return this.request('/crm/clients/owners/', { method: 'GET' });
  }

  // --- CRM Private Internal Notes (Strictly RBAC protected on server) ---
  async getPrivateNotes(targetType, targetId) {
    const segment = targetType === 'client' ? 'clients' : 'leads';
    return this.request(`/crm/${segment}/${encodeURIComponent(targetId)}/notes/`, { method: 'GET' });
  }

  async createPrivateNote(targetType, targetId, body) {
    const segment = targetType === 'client' ? 'clients' : 'leads';
    return this.request(`/crm/${segment}/${encodeURIComponent(targetId)}/notes/`, {
      method: 'POST',
      body: { body },
    });
  }

  async updatePrivateNote(noteId, body) {
    return this.request(`/crm/notes/${encodeURIComponent(noteId)}/`, {
      method: 'PATCH',
      body: { body },
    });
  }

  // --- CRM Deals & Proposals ---
  async getCRMDeals(params = null) {
    let endpoint = '/crm/deals/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/deals/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMDeal(id) {
    return this.request(`/crm/deals/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMDeal(data) {
    return this.request('/crm/deals/', { method: 'POST', body: data });
  }

  async updateCRMDeal(id, updates) {
    return this.request(`/crm/deals/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async markCRMDealWon(id) {
    return this.request(`/crm/deals/${encodeURIComponent(id)}/won/`, { method: 'POST' });
  }

  async markCRMDealLost(id, lostReason = '') {
    return this.request(`/crm/deals/${encodeURIComponent(id)}/lost/`, {
      method: 'POST',
      body: { lost_reason: lostReason },
    });
  }

  async getCRMDealOwners() {
    return this.request('/crm/deals/owners/', { method: 'GET' });
  }

  async getCRMProposals(params = null) {
    let endpoint = '/crm/proposals/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/proposals/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMProposal(id) {
    return this.request(`/crm/proposals/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMProposal(data) {
    return this.request('/crm/proposals/', { method: 'POST', body: data });
  }

  async updateCRMProposal(id, updates) {
    return this.request(`/crm/proposals/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async sendCRMProposal(id) {
    return this.request(`/crm/proposals/${encodeURIComponent(id)}/send/`, { method: 'POST' });
  }

  async updateCRMProposalStatus(id, status, responseNote = '') {
    return this.request(`/crm/proposals/${encodeURIComponent(id)}/status/`, {
      method: 'POST',
      body: { status, response_note: responseNote },
    });
  }

  async exportCRMProposalHtml(id, version = null) {
    const qs = version ? `?version=${encodeURIComponent(version)}` : '';
    const url = `${this.baseUrl}/crm/proposals/${encodeURIComponent(id)}/export/${qs}`;
    const token = this.getAuthToken();
    const headers = token ? { Authorization: `Bearer ${token}` } : {};
    try {
      const response = await fetch(url, { method: 'GET', headers });
      if (!response.ok) {
        let errorMsg = 'Could not export proposal.';
        try {
          const errData = await response.json();
          if (errData?.detail) errorMsg = errData.detail;
        } catch {
          // Non-JSON error response; keep safe fallback
        }
        return { ok: false, status: response.status, error: errorMsg };
      }
      const html = await response.text();
      const safeId = String(id).replace(/[^a-zA-Z0-9_-]/g, '') || 'proposal';
      const safeVer = version ? `_v${String(version).replace(/[^0-9]/g, '')}` : '';
      const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      link.download = `BrixelLabs_${safeId}${safeVer}.html`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      return { ok: true, html };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  async getCRMSection(section) {
    return this.request(`/crm/sections/${encodeURIComponent(section)}/`, { method: 'GET' });
  }

  // --- CRM Outbound Email (Inbox-Independent History & Safe Templates) ---
  async getCRMEmailStatus() {
    return this.request('/crm/emails/status/', { method: 'GET' });
  }

  async getCRMEmailTemplates(params = null) {
    let endpoint = '/crm/emails/templates/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/emails/templates/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async createCRMEmailTemplate(data) {
    return this.request('/crm/emails/templates/', { method: 'POST', body: data });
  }

  async updateCRMEmailTemplate(id, updates) {
    return this.request(`/crm/emails/templates/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async deleteCRMEmailTemplate(id) {
    return this.request(`/crm/emails/templates/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  }

  async seedCRMEmailTemplates() {
    return this.request('/crm/emails/templates/seed-defaults/', { method: 'POST' });
  }

  async previewCRMEmail(payload) {
    return this.request('/crm/emails/preview/', { method: 'POST', body: payload });
  }

  async sendCRMEmail(payload) {
    return this.request('/crm/emails/send/', { method: 'POST', body: payload });
  }

  async getCRMEmailHistory(params = null) {
    let endpoint = '/crm/emails/history/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/emails/history/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMEmailLogDetail(id) {
    return this.request(`/crm/emails/history/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  // --- CRM Tasks & Reminders ---
  async getCRMTasks(params = null) {
    let endpoint = '/crm/tasks/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/tasks/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMTask(id) {
    return this.request(`/crm/tasks/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMTask(data) {
    return this.request('/crm/tasks/', { method: 'POST', body: data });
  }

  async updateCRMTask(id, updates) {
    return this.request(`/crm/tasks/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async deleteCRMTask(id) {
    return this.request(`/crm/tasks/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  }

  async getCRMTaskAssignees() {
    return this.request('/crm/tasks/assignees/', { method: 'GET' });
  }

  // --- In-App CRM Notifications ---
  async getCRMNotifications(params = null) {
    let endpoint = '/crm/notifications/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/notifications/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMUnreadNotificationCount() {
    return this.request('/crm/notifications/unread-count/', { method: 'GET' });
  }

  async markCRMNotificationRead(id) {
    return this.request(`/crm/notifications/${encodeURIComponent(id)}/read/`, { method: 'POST' });
  }

  async markAllCRMNotificationsRead() {
    return this.request('/crm/notifications/mark-all-read/', { method: 'POST' });
  }

  async checkCRMTaskDeadlines(windowHours = 24) {
    return this.request('/crm/notifications/check-deadlines/', {
      method: 'POST',
      body: { window_hours: windowHours },
    });
  }

  // --- CRM Projects (Internal Client Delivery, separate from public portfolio) ---
  async getCRMProjects(params = null) {
    let endpoint = '/crm/projects/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/projects/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMProject(id) {
    return this.request(`/crm/projects/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMProject(data) {
    return this.request('/crm/projects/', { method: 'POST', body: data });
  }

  async updateCRMProject(id, updates) {
    return this.request(`/crm/projects/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async deleteCRMProject(id) {
    return this.request(`/crm/projects/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  }

  async getCRMProjectTeam() {
    return this.request('/crm/projects/team/', { method: 'GET' });
  }

  async uploadCRMProjectFile(projectId, fileObj) {
    const token = this.getAuthToken();
    const formData = new FormData();
    formData.append('file', fileObj);
    try {
      const response = await fetch(
        `${this.baseUrl}/crm/projects/${encodeURIComponent(projectId)}/files/`,
        {
          method: 'POST',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          body: formData,
        }
      );
      const data = await response.json().catch(() => ({}));
      if (!response.ok) {
        return {
          ok: false,
          status: response.status,
          error: data?.error || data?.detail || 'File upload failed.',
          data,
        };
      }
      return { ok: true, status: response.status, data };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  async downloadCRMProjectFile(projectId, fileId, downloadName = 'download') {
    const token = this.getAuthToken();
    try {
      const response = await fetch(
        `${this.baseUrl}/crm/projects/${encodeURIComponent(projectId)}/files/${encodeURIComponent(fileId)}/`,
        {
          method: 'GET',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        }
      );
      if (!response.ok) {
        let errorMsg = 'Could not download file.';
        try {
          const err = await response.json();
          if (err?.detail) errorMsg = err.detail;
        } catch {
          // non-JSON
        }
        return { ok: false, status: response.status, error: errorMsg };
      }
      const blob = await response.blob();
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      link.download = downloadName;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      return { ok: true };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  async deleteCRMProjectFile(projectId, fileId) {
    return this.request(
      `/crm/projects/${encodeURIComponent(projectId)}/files/${encodeURIComponent(fileId)}/`,
      { method: 'DELETE' }
    );
  }

  // --- CRM Invoices & Manual Payments (No payment gateway / no card storage) ---
  async getCRMInvoices(params = null) {
    let endpoint = '/crm/invoices/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/invoices/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMInvoice(id) {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createCRMInvoice(data) {
    return this.request('/crm/invoices/', { method: 'POST', body: data });
  }

  async updateCRMInvoice(id, updates) {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async deleteCRMInvoice(id) {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  }

  async transitionCRMInvoiceStatus(id, status, reason = '') {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/status/`, {
      method: 'POST',
      body: { status, reason },
    });
  }

  async recordCRMInvoicePayment(id, payload) {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/payments/`, {
      method: 'POST',
      body: payload,
    });
  }

  async sendCRMInvoiceEmail(id) {
    return this.request(`/crm/invoices/${encodeURIComponent(id)}/send/`, { method: 'POST' });
  }

  async checkCRMOverdueInvoices() {
    return this.request('/crm/invoices/check-overdue/', { method: 'POST' });
  }

  async downloadCRMInvoicePdf(id, invoiceNumber = 'invoice') {
    const token = this.getAuthToken();
    try {
      const response = await fetch(
        `${this.baseUrl}/crm/invoices/${encodeURIComponent(id)}/pdf/`,
        {
          method: 'GET',
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        }
      );
      if (!response.ok) {
        let errorMsg = 'Could not generate invoice PDF.';
        try {
          const err = await response.json();
          if (err?.detail) errorMsg = err.detail;
        } catch {
          // non-JSON
        }
        return { ok: false, status: response.status, error: errorMsg };
      }
      const blob = await response.blob();
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      const safe = String(invoiceNumber).replace(/[^a-zA-Z0-9_-]/g, '_') || 'invoice';
      link.download = `BrixelLabs_${safe}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      return { ok: true };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  // --- CRM Database-Driven Automation Center (Admin only, zero code execution) ---
  async getCRMAutomations() {
    return this.request('/crm/automations/', { method: 'GET' });
  }

  async createCRMAutomation(data) {
    return this.request('/crm/automations/', { method: 'POST', body: data });
  }

  async updateCRMAutomation(id, updates) {
    return this.request(`/crm/automations/${encodeURIComponent(id)}/`, { method: 'PATCH', body: updates });
  }

  async deleteCRMAutomation(id) {
    return this.request(`/crm/automations/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  }

  async seedCRMAutomations() {
    return this.request('/crm/automations/seed-defaults/', { method: 'POST' });
  }

  async dryRunCRMAutomation(id, payload = {}) {
    return this.request(`/crm/automations/${encodeURIComponent(id)}/dry-run/`, {
      method: 'POST',
      body: { payload },
    });
  }

  async runDueCRMAutomations(limit = 50) {
    return this.request('/crm/automations/run-due/', {
      method: 'POST',
      body: { limit },
    });
  }

  async getCRMAutomationRuns(params = null) {
    let endpoint = '/crm/automations/runs/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/automations/runs/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async retryCRMAutomationRun(id, executeNow = true) {
    return this.request(`/crm/automations/runs/${encodeURIComponent(id)}/retry/`, {
      method: 'POST',
      body: { execute_now: executeNow },
    });
  }

  async cancelCRMAutomationRun(id, reason = 'Cancelled manually by admin.') {
    return this.request(`/crm/automations/runs/${encodeURIComponent(id)}/cancel/`, {
      method: 'POST',
      body: { reason },
    });
  }

  // --- CRM Reports & Analytics (Verified DB aggregates, zero demo values) ---
  async getCRMReports(params = null) {
    let endpoint = '/crm/reports/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/reports/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async exportCRMReportsCsv(params = null) {
    const token = this.getAuthToken();
    let endpoint = '/crm/reports/export/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/reports/export/?${built}`;
    }
    try {
      const response = await fetch(`${this.baseUrl}${endpoint}`, {
        method: 'GET',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!response.ok) {
        let errorMsg = 'Could not export report CSV.';
        try {
          const err = await response.json();
          if (err?.detail) errorMsg = err.detail;
        } catch {
          // non-JSON
        }
        return { ok: false, status: response.status, error: errorMsg };
      }
      const blob = await response.blob();
      const objUrl = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = objUrl;
      link.download = `BrixelLabs_CRM_Report_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      setTimeout(() => URL.revokeObjectURL(objUrl), 1000);
      return { ok: true };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  // --- CRM Activity Logs (Append-only, Admin only) & CRM Settings (No secrets in DB) ---
  async getCRMAuditLogs(params = null) {
    let endpoint = '/crm/audit-logs/';
    if (params && typeof params === 'object') {
      const qs = new URLSearchParams();
      Object.entries(params).forEach(([k, v]) => {
        if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
      });
      const built = qs.toString();
      if (built) endpoint = `/crm/audit-logs/?${built}`;
    }
    return this.request(endpoint, { method: 'GET' });
  }

  async getCRMSettings() {
    return this.request('/crm/settings/', { method: 'GET' });
  }

  async updateCRMSettings(payload) {
    return this.request('/crm/settings/', { method: 'PATCH', body: payload });
  }

  // --- Services ---
  async getServices() {
    return this.request('/services/', { method: 'GET' });
  }

  async updateService(id, updates) {
    return this.request(`/services/${id}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  // --- Portfolio ---
  async getPortfolio() {
    return this.request('/portfolio/', { method: 'GET' });
  }

  async updatePortfolioItem(id, updates) {
    return this.request(`/portfolio/${id}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  // --- Team ---
  async getTeam() {
    return this.request('/team/', { method: 'GET' });
  }

  async updateTeamMember(id, updates) {
    return this.request(`/team/${id}/`, {
      method: 'PATCH',
      body: updates,
    });
  }

  // --- Settings ---
  async getSettings() {
    return this.request('/settings/', { method: 'GET' });
  }

  async updateSetting(key, value) {
    return this.request(`/settings/${key}/`, {
      method: 'PATCH',
      body: { value },
    });
  }

  // --- Newsletter ---
  async subscribeNewsletter(email, source = 'Footer Newsletter') {
    return this.request('/newsletter/', {
      method: 'POST',
      body: { email, source },
    });
  }

  // --- Additional CRUD Helpers for Services, Portfolio & Team ---
  async createService(serviceData) {
    return this.request('/services/', {
      method: 'POST',
      body: serviceData,
    });
  }

  async deleteService(id) {
    return this.request(`/services/${id}/`, {
      method: 'DELETE',
    });
  }

  async createPortfolioItem(portfolioData) {
    return this.request('/portfolio/', {
      method: 'POST',
      body: portfolioData,
    });
  }

  async deletePortfolioItem(id) {
    return this.request(`/portfolio/${id}/`, {
      method: 'DELETE',
    });
  }

  async createTeamMember(memberData) {
    return this.request('/team/', {
      method: 'POST',
      body: memberData,
    });
  }

  async deleteTeamMember(id) {
    return this.request(`/team/${id}/`, {
      method: 'DELETE',
    });
  }

  // --- Privacy & Consent Compliance APIs ---
  async requestDataDeletion(email, reason = 'GDPR/CCPA Self-Service Request') {
    return this.request('/privacy/data-deletion/', {
      method: 'POST',
      body: { email, reason },
    });
  }

  async unsubscribeEmail(email) {
    return this.request('/privacy/unsubscribe/', {
      method: 'POST',
      body: { email },
    });
  }

  // --- Outreach Foundation APIs (additive, server RBAC enforced) ---
  async getOutreachOverview(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '' && v !== 'all') qs.append(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/overview/${suffix}`, { method: 'GET' });
  }

  async getOutreachSection(slug) {
    return this.request(`/crm/outreach/sections/${encodeURIComponent(slug)}/`, { method: 'GET' });
  }

  async getOutreachProspects(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.append(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/prospects/${suffix}`, { method: 'GET' });
  }

  async getOutreachProspectOwners() {
    return this.request('/crm/outreach/prospects/owners/', { method: 'GET' });
  }

  async getOutreachProspectDetail(id) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createOutreachProspect(payload) {
    return this.request('/crm/outreach/prospects/', {
      method: 'POST',
      body: payload,
    });
  }

  async updateOutreachProspect(id, payload) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/`, {
      method: 'PATCH',
      body: payload,
    });
  }

  async archiveOutreachProspect(id) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/archive/`, {
      method: 'POST',
    });
  }

  async restoreOutreachProspect(id) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/restore/`, {
      method: 'POST',
    });
  }

  async deleteOutreachProspect(id) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/`, {
      method: 'DELETE',
    });
  }

  async promoteOutreachProspectToLead(id, service = 'Outreach Inquiry') {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(id)}/promote-to-lead/`, {
      method: 'POST',
      body: { service },
    });
  }

  async importOutreachProspectsCSV(file, { dryRun = true, inspectOnly = false, columnMap = null, source = 'CSV Import' } = {}) {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('inspect_only', inspectOnly ? 'true' : 'false');
    formData.append('dry_run', dryRun ? 'true' : 'false');
    formData.append('source', source);
    if (columnMap) formData.append('column_map', JSON.stringify(columnMap));
    const token = this.getAuthToken();
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    try {
      const resp = await fetch(`${this.baseUrl}/crm/outreach/prospects/import-csv/`, {
        method: 'POST',
        headers,
        body: formData,
      });
      const data = await resp.json();
      if (!resp.ok) {
        return { ok: false, status: resp.status, error: data.detail || data.error || 'CSV import failed.', data };
      }
      return { ok: true, status: resp.status, data };
    } catch (err) {
      return { ok: false, networkError: true, error: err.message };
    }
  }

  async exportOutreachProspectsCSV(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.append(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    const token = this.getAuthToken();
    const headers = {};
    if (token) headers['Authorization'] = `Bearer ${token}`;
    try {
      const resp = await fetch(`${this.baseUrl}/crm/outreach/prospects/export-csv/${suffix}`, {
        method: 'GET',
        headers,
      });
      if (!resp.ok) {
        let msg = 'Could not export prospects CSV.';
        try { const d = await resp.json(); msg = d.detail || d.error || msg; } catch (_) {}
        return { ok: false, status: resp.status, error: msg };
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `BrixelLabs_Outreach_Prospects_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      document.body.removeChild(a);
      URL.revokeObjectURL(url);
      return { ok: true };
    } catch (err) {
      return { ok: false, networkError: true, error: err.message };
    }
  }

  async getOutreachEmailAccounts() {
    return this.request('/crm/outreach/email-accounts/', { method: 'GET' });
  }

  async saveOutreachEmailAccounts(payload) {
    return this.request('/crm/outreach/email-accounts/', { method: 'PUT', body: payload });
  }

  async testOutreachEmailConnection() {
    return this.request('/crm/outreach/email-accounts/test-connection/', { method: 'POST' });
  }

  async disconnectOutreachEmailAccount() {
    return this.request('/crm/outreach/email-accounts/disconnect/', { method: 'POST' });
  }

  async refreshOutreachOAuthToken() {
    return this.request('/crm/outreach/email-accounts/refresh-token/', { method: 'POST' });
  }

  async getOutreachSuppressions(q = '') {
    const suffix = q ? `?q=${encodeURIComponent(q)}` : '';
    return this.request(`/crm/outreach/suppressions/${suffix}`, { method: 'GET' });
  }

  async addOutreachSuppression(payload) {
    return this.request('/crm/outreach/suppressions/', { method: 'POST', body: payload });
  }

  async getOutreachSettings() {
    return this.request('/crm/outreach/settings/', { method: 'GET' });
  }

  async saveOutreachSettings(payload) {
    return this.request('/crm/outreach/settings/', { method: 'PATCH', body: payload });
  }

  async checkOutreachDNSAuth(payload) {
    return this.request('/crm/outreach/settings/check-dns/', { method: 'POST', body: payload });
  }

  async getOutreachRoles() {
    return this.request('/crm/outreach/roles/', { method: 'GET' });
  }

  async updateOutreachUserRole(userId, role) {
    return this.request(`/crm/outreach/roles/${encodeURIComponent(userId)}/`, { method: 'PATCH', body: { role } });
  }

  async getOutreachAuditLogs(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/audit/${suffix}`, { method: 'GET' });
  }

  async getOutreachInbox(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/inbox/${suffix}`, { method: 'GET' });
  }

  async getOutreachInboxAssignees() {
    return this.request('/crm/outreach/inbox/assignees/', { method: 'GET' });
  }

  async syncOutreachInbox(payload = null) {
    return this.request('/crm/outreach/inbox/sync/', {
      method: 'POST',
      body: payload || {},
    });
  }

  async logManualOutreachReply(payload) {
    return this.request('/crm/outreach/inbox/manual-log/', {
      method: 'POST',
      body: payload,
    });
  }

  async getOutreachInboxThread(threadId) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/`, { method: 'GET' });
  }

  async setOutreachThreadRead(threadId, isRead) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/read/`, {
      method: 'POST',
      body: { is_read: Boolean(isRead) },
    });
  }

  async setOutreachThreadArchived(threadId, isArchived) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/archive/`, {
      method: 'POST',
      body: { is_archived: Boolean(isArchived) },
    });
  }

  async assignOutreachThread(threadId, assignedToId) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/assign/`, {
      method: 'POST',
      body: { assigned_to_id: assignedToId },
    });
  }

  async classifyOutreachThread(threadId, classification) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/classify/`, {
      method: 'POST',
      body: { classification },
    });
  }

  async resolveOutreachThread(threadId, payload) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/resolve/`, {
      method: 'POST',
      body: payload,
    });
  }

  async replyOutreachThread(threadId, payload) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/reply/`, {
      method: 'POST',
      body: payload,
    });
  }

  async forwardOutreachThread(threadId, payload) {
    return this.request(`/crm/outreach/inbox/${encodeURIComponent(threadId)}/forward/`, {
      method: 'POST',
      body: payload,
    });
  }

  async getOutreachStagesMeta() {
    return this.request('/crm/outreach/stages/', { method: 'GET' });
  }

  async transitionOutreachProspectStage(prospectId, payload) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(prospectId)}/stage/`, {
      method: 'POST',
      body: payload,
    });
  }

  async getOutreachProspectStageHistory(prospectId) {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(prospectId)}/stage-history/`, {
      method: 'GET',
    });
  }

  async recordOutreachFirstOutreach(prospectId, reason = '') {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(prospectId)}/first-outreach/`, {
      method: 'POST',
      body: { reason },
    });
  }

  async qualifyAndLinkProspectLead(prospectId, service = 'Outreach Inquiry') {
    return this.request(`/crm/outreach/prospects/${encodeURIComponent(prospectId)}/qualify-lead/`, {
      method: 'POST',
      body: { service },
    });
  }

  async getOutreachOutbox(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/outbox/${suffix}`, { method: 'GET' });
  }

  async getOutreachOutboxDetail(messageId) {
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/`, { method: 'GET' });
  }

  async createOutreachDraft(payload) {
    return this.request('/crm/outreach/outbox/', { method: 'POST', body: payload });
  }

  async updateOutreachDraft(messageId, payload) {
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/`, { method: 'PATCH', body: payload });
  }

  async scheduleOutreachMessage(messageId, payload) {
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/schedule/`, { method: 'POST', body: payload });
  }

  async cancelOutreachMessage(messageId, reason = '') {
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/cancel/`, { method: 'POST', body: { reason } });
  }

  async sendOutreachMessage(messageId, payload) {
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/send/`, { method: 'POST', body: payload });
  }

  async retryOutreachMessage(messageId, testMode = null) {
    const body = testMode === null ? {} : { test_mode: testMode };
    return this.request(`/crm/outreach/outbox/${encodeURIComponent(messageId)}/retry/`, { method: 'POST', body });
  }

  async getOutreachCampaigns(statusFilter = 'all') {
    const suffix = statusFilter && statusFilter !== 'all' ? `?status=${encodeURIComponent(statusFilter)}` : '';
    return this.request(`/crm/outreach/campaigns/${suffix}`, { method: 'GET' });
  }

  async getOutreachCampaignDetail(id) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createOutreachCampaign(payload) {
    return this.request('/crm/outreach/campaigns/', { method: 'POST', body: payload });
  }

  async updateOutreachCampaign(id, payload) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/`, { method: 'PATCH', body: payload });
  }

  async previewOutreachCampaign(id) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/preview/`, { method: 'GET' });
  }

  async syncOutreachCampaignMembers(id) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/members/`, { method: 'POST' });
  }

  async uploadCampaignAudienceCSV(id, file, addToCampaign = false) {
    const fd = new FormData();
    fd.append('file', file);
    fd.append('add_to_campaign', String(addToCampaign));
    try {
      const token = this.getAuthToken();
      const resp = await fetch(`${this.baseUrl}/crm/outreach/campaigns/${encodeURIComponent(id)}/audience-csv/`, {
        method: 'POST',
        headers: token ? { Authorization: `Bearer ${token}` } : {},
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) return { ok: false, status: resp.status, error: data.detail || 'CSV upload failed', data };
      return { ok: true, status: resp.status, data };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }

  async campaignAction(id, action, payload = {}) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/${action}/`, {
      method: 'POST',
      body: payload,
    });
  }

  async getOutreachCampaignReport(id) {
    return this.request(`/crm/outreach/campaigns/${encodeURIComponent(id)}/report/`, { method: 'GET' });
  }

  async getOutreachSequences() {
    return this.request('/crm/outreach/sequences/', { method: 'GET' });
  }

  async getOutreachSequenceDetail(id) {
    return this.request(`/crm/outreach/sequences/${encodeURIComponent(id)}/`, { method: 'GET' });
  }

  async createOutreachSequence(payload) {
    return this.request('/crm/outreach/sequences/', { method: 'POST', body: payload });
  }

  async updateOutreachSequence(id, payload) {
    return this.request(`/crm/outreach/sequences/${encodeURIComponent(id)}/`, { method: 'PATCH', body: payload });
  }

  async dryRunOutreachSequence(id, prospectId = null) {
    return this.request(`/crm/outreach/sequences/${encodeURIComponent(id)}/dry-run/`, {
      method: 'POST',
      body: prospectId ? { prospect_id: prospectId } : {},
    });
  }

  async enrollOutreachSequence(id, prospectId) {
    return this.request(`/crm/outreach/sequences/${encodeURIComponent(id)}/enroll/`, {
      method: 'POST',
      body: { prospect_id: prospectId },
    });
  }

  async controlOutreachEnrollment(enrollmentId, action) {
    return this.request(`/crm/outreach/enrollments/${encodeURIComponent(enrollmentId)}/${action}/`, {
      method: 'POST',
    });
  }

  async getOutreachTemplates() {
    return this.request('/crm/outreach/templates/', { method: 'GET' });
  }

  async createOutreachTemplate(payload) {
    return this.request('/crm/outreach/templates/', { method: 'POST', body: payload });
  }

  async previewOutreachTemplate(id, payload) {
    return this.request(`/crm/outreach/templates/${encodeURIComponent(id)}/preview/`, { method: 'POST', body: payload });
  }

  async reviewOutreachTemplate(id) {
    return this.request(`/crm/outreach/templates/${encodeURIComponent(id)}/review/`, { method: 'POST' });
  }

  async getOutreachSnippets() {
    return this.request('/crm/outreach/snippets/', { method: 'GET' });
  }

  async createOutreachSnippet(payload) {
    return this.request('/crm/outreach/snippets/', { method: 'POST', body: payload });
  }

  async getOutreachABTests() {
    return this.request('/crm/outreach/ab-tests/', { method: 'GET' });
  }

  async createOutreachABTest(payload) {
    return this.request('/crm/outreach/ab-tests/', { method: 'POST', body: payload });
  }

  async getOutreachAIConfig() {
    return this.request('/crm/outreach/ai/', { method: 'GET' });
  }

  async saveOutreachAIConfig(payload) {
    return this.request('/crm/outreach/ai/', { method: 'PUT', body: payload });
  }

  async runOutreachAITask(payload) {
    return this.request('/crm/outreach/ai/run/', { method: 'POST', body: payload });
  }

  async getOutreachTimeline(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/timeline/${suffix}`, { method: 'GET' });
  }

  async logOutreachChannelActivity(payload) {
    return this.request('/crm/outreach/timeline/', { method: 'POST', body: payload });
  }

  // --- Outreach Reports & Analytics (Verified DB aggregates, zero demo values) ---
  async getOutreachReports(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return this.request(`/crm/outreach/reports/${suffix}`, { method: 'GET' });
  }

  async exportOutreachReportsCsv(params = {}) {
    const qs = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') qs.set(k, String(v));
    });
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    try {
      const resp = await fetch(`${this.baseUrl}/crm/outreach/reports/export/${suffix}`, {
        method: 'GET',
        headers: this.getHeaders({ includeJsonContentType: false }),
      });
      if (!resp.ok) {
        let msg = 'Could not export outreach report CSV.';
        try {
          const data = await resp.json();
          msg = data?.detail || data?.error || msg;
        } catch {
          // ignore non-json body
        }
        return { ok: false, status: resp.status, error: msg };
      }
      const blob = await resp.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `BrixelLabs_Outreach_Report_${new Date().toISOString().slice(0, 10)}.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
      return { ok: true, status: 200 };
    } catch (error) {
      return { ok: false, networkError: true, error: error.message };
    }
  }
}

export const apiClient = new ApiClient();



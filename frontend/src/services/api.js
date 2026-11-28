import axios from 'axios';

// Default backend API URL
const API_BASE_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api/v1';
const ROOT_BASE_URL = import.meta.env.VITE_ROOT_URL || 'http://localhost:8000';

export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  timeout: 30000,
});

// Request Interceptor: Attach JWT Token
apiClient.interceptors.request.use(
  (config) => {
    const token = localStorage.getItem('idp_access_token');
    if (token) {
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  },
  (error) => Promise.reject(error)
);

// Response Interceptor: Handle Global Errors
apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response && error.response.status === 401) {
      // Don't auto-redirect if checking auth
      if (!error.config.url.includes('/auth/me')) {
        localStorage.removeItem('idp_access_token');
      }
    }
    return Promise.reject(error);
  }
);

// =============================================================================
// API Service Modules
// =============================================================================

export const authApi = {
  login: async (credentials) => {
    const response = await apiClient.post('/auth/login', credentials);
    return response.data;
  },
  register: async (userData) => {
    const response = await apiClient.post('/auth/register', userData);
    return response.data;
  },
  getMe: async () => {
    const response = await apiClient.get('/auth/me');
    return response.data;
  },
};

export const documentsApi = {
  upload: async (file, onUploadProgress) => {
    const formData = new FormData();
    formData.append('file', file);
    const response = await apiClient.post('/documents/upload', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      onUploadProgress,
    });
    return response.data;
  },
  list: async (params = { skip: 0, limit: 50 }, config = {}) => {
    const cleanParams = {};
    Object.entries(params || {}).forEach(([k, v]) => {
      if (v !== undefined && v !== null && v !== '') {
        cleanParams[k] = v;
      }
    });
    const response = await apiClient.get('/documents', { ...config, params: cleanParams });
    return response.data;
  },
  rename: async (documentId, displayName) => {
    const response = await apiClient.patch(`/documents/${documentId}`, {
      display_name: displayName,
    });
    return response.data;
  },
  archive: async (documentId) => {
    const response = await apiClient.post(`/documents/${documentId}/archive`);
    return response.data;
  },
  restore: async (documentId) => {
    const response = await apiClient.post(`/documents/${documentId}/restore`);
    return response.data;
  },
  remove: async (documentId) => {
    const response = await apiClient.delete(`/documents/${documentId}`);
    return response.data;
  },
  bulkAction: async (payload) => {
    const response = await apiClient.post('/documents/bulk', payload);
    return response.data;
  },
  get: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}`);
    return response.data;
  },
  getFileBlob: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/file`, {
      responseType: 'blob',
    });
    return response.data;
  },
  process: async (documentId) => {
    const response = await apiClient.post(`/documents/${documentId}/process`);
    return response.data;
  },
  getExtraction: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/extraction`);
    return response.data;
  },
  extractFields: async (documentId, category = null, mode = null) => {
    const params = {};
    if (category) params.category = category;
    if (mode) params.mode = mode;
    const response = await apiClient.post(`/documents/${documentId}/extract`, null, {
      params: Object.keys(params).length > 0 ? params : undefined,
    });
    return response.data;
  },
  getFields: async (documentId, category = null) => {
    const response = await apiClient.get(`/documents/${documentId}/fields`, {
      params: category ? { category } : undefined,
    });
    return response.data;
  },
  updateField: async (documentId, fieldId, fieldValue, structuredValue = undefined) => {
    const payload = {};
    if (fieldValue !== undefined && fieldValue !== null) {
      payload.field_value = fieldValue;
    }
    if (structuredValue !== undefined) {
      payload.structured_value = structuredValue;
    }
    const response = await apiClient.patch(`/documents/${documentId}/fields/${fieldId}`, payload);
    return response.data;
  },
  approveField: async (documentId, fieldId) => {
    const response = await apiClient.post(`/documents/${documentId}/fields/${fieldId}/approve`);
    return response.data;
  },
  classify: async (documentId, force = false) => {
    const response = await apiClient.post(`/documents/${documentId}/classify`, null, {
      params: { force },
    });
    return response.data;
  },
  getClassification: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/classification`);
    return response.data;
  },
  reviewClassification: async (documentId, payload) => {
    const response = await apiClient.patch(`/documents/${documentId}/classification`, payload);
    return response.data;
  },
};

export const jobsApi = {
  submitForDocument: async (documentId, payload = {}) => {
    const response = await apiClient.post(`/documents/${documentId}/jobs`, payload);
    return response.data;
  },
  listForDocument: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/jobs`);
    return response.data;
  },
  list: async (params = { skip: 0, limit: 50 }) => {
    const response = await apiClient.get('/jobs', { params });
    return response.data;
  },
  get: async (jobId) => {
    const response = await apiClient.get(`/jobs/${jobId}`);
    return response.data;
  },
  retry: async (jobId) => {
    const response = await apiClient.post(`/jobs/${jobId}/retry`);
    return response.data;
  },
  cancel: async (jobId) => {
    const response = await apiClient.post(`/jobs/${jobId}/cancel`);
    return response.data;
  },
  getHistory: async (jobId) => {
    const response = await apiClient.get(`/jobs/${jobId}/history`);
    return response.data;
  },
};

export const workflowsApi = {
  execute: async (documentId, force = false) => {
    const response = await apiClient.post(`/documents/${documentId}/workflow/execute`, null, {
      params: { force },
    });
    return response.data;
  },
  get: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/workflow`);
    return response.data;
  },
  update: async (documentId, payload) => {
    const response = await apiClient.patch(`/documents/${documentId}/workflow`, payload);
    return response.data;
  },
  getHistory: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/workflow/history`);
    return response.data;
  },
  list: async (params = { skip: 0, limit: 100 }) => {
    const response = await apiClient.get('/workflows', { params });
    return response.data;
  },
  getQueues: async () => {
    const response = await apiClient.get('/workflows/queues');
    return response.data;
  },
};

export const analyticsApi = {
  getOverview: async (params = {}) => {
    const response = await apiClient.get('/analytics/overview', { params });
    return response.data;
  },
  getDocuments: async (params = {}) => {
    const response = await apiClient.get('/analytics/documents', { params });
    return response.data;
  },
  getProcessing: async (params = {}) => {
    const response = await apiClient.get('/analytics/processing', { params });
    return response.data;
  },
  getClassification: async (params = {}) => {
    const response = await apiClient.get('/analytics/classification', { params });
    return response.data;
  },
  getWorkflows: async (params = {}) => {
    const response = await apiClient.get('/analytics/workflows', { params });
    return response.data;
  },
  getReviews: async (params = {}) => {
    const response = await apiClient.get('/analytics/reviews', { params });
    return response.data;
  },
  getTrends: async (params = {}) => {
    const response = await apiClient.get('/analytics/trends', { params });
    return response.data;
  },
};

export const reportsApi = {
  exportReport: async ({ format = 'csv', reportType = 'inventory', range = 'all', startDate, endDate }) => {
    const params = { format, report_type: reportType, range };
    if (range === 'custom' && startDate && endDate) {
      params.start_date = startDate;
      params.end_date = endDate;
    }
    const response = await apiClient.get('/reports/export', {
      params,
      responseType: 'blob',
    });
    const disposition = response.headers['content-disposition'] || '';
    const match = disposition.match(/filename="?([^"]+)"?/i);
    const filename = match ? match[1] : `idp_${reportType}_report.${format}`;
    return { blob: response.data, filename };
  },
};

const _parseExportDisposition = (response, fallbackName) => {
  const disposition = response.headers['content-disposition'] || '';
  const match = disposition.match(/filename="?([^"]+)"?/i);
  return {
    blob: response.data,
    filename: match ? match[1] : fallbackName,
    exportId: response.headers['x-export-id'] ? Number(response.headers['x-export-id']) : null,
    exportedDocuments: Number(response.headers['x-export-document-count'] ?? 0),
    exportedRecords: Number(response.headers['x-export-record-count'] ?? 0),
    omittedCount: Number(response.headers['x-export-omitted-count'] ?? 0),
    warningsCount: Number(response.headers['x-export-warning-count'] ?? 0),
  };
};

export const exportsApi = {
  getCapabilities: async () => {
    const response = await apiClient.get('/exports/capabilities');
    return response.data;
  },
  getHistory: async (params = { skip: 0, limit: 15 }) => {
    const response = await apiClient.get('/exports/history', { params });
    return response.data;
  },
  createAndDownload: async (payload) => {
    const response = await apiClient.post('/exports', payload, {
      responseType: 'blob',
    });
    return _parseExportDisposition(response, `idp_export.${payload.format || 'json'}`);
  },
  exportSingle: async (documentId, params = { format: 'json' }) => {
    const response = await apiClient.get(`/documents/${documentId}/export`, {
      params,
      responseType: 'blob',
    });
    return _parseExportDisposition(
      response,
      `idp_doc_${documentId}.${params.format || 'json'}`
    );
  },
};

export const systemApi = {
  getHealth: async () => {
    const response = await axios.get(`${ROOT_BASE_URL}/health`);
    return response.data;
  },
  getStatus: async () => {
    const response = await axios.get(`${ROOT_BASE_URL}/status`);
    return response.data;
  },
};

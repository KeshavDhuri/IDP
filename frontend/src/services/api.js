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
  list: async (params = { skip: 0, limit: 50 }) => {
    const response = await apiClient.get('/documents', { params });
    return response.data;
  },
  get: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}`);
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
  extractFields: async (documentId) => {
    const response = await apiClient.post(`/documents/${documentId}/extract`);
    return response.data;
  },
  getFields: async (documentId) => {
    const response = await apiClient.get(`/documents/${documentId}/fields`);
    return response.data;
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

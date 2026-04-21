import axios from 'axios';

const DEFAULT_API_URL = 'http://localhost:8000';
const REMOTE_BASE_URL = process.env.REACT_APP_API_URL || DEFAULT_API_URL;

const remoteApi = axios.create({
  baseURL: REMOTE_BASE_URL,
  timeout: 15000,
});

function readSessionToken() {
  if (typeof window === 'undefined') {
    return '';
  }

  return window.sessionStorage.getItem('chatbot_token') || '';
}

function resolveBaseUrl() {
  const fallbackOrigin = typeof window !== 'undefined' ? window.location.origin : DEFAULT_API_URL;
  return new URL(REMOTE_BASE_URL, fallbackOrigin);
}

let authToken = readSessionToken();

if (authToken) {
  remoteApi.defaults.headers.common.Authorization = `Bearer ${authToken}`;
}

export const getAuthToken = () => authToken || readSessionToken();

export const authAPI = {
  login: (username, password) =>
    remoteApi.post('/auth/login', { username, password }),
  register: (data) =>
    remoteApi.post('/auth/register', data),
  me: () =>
    remoteApi.get('/users/me'),
};

export const chatAPI = {
  sendMessage: (message, conversationId = null, requestId = null) =>
    remoteApi.post('/chat', { message, conversation_id: conversationId, request_id: requestId }, { timeout: 120000 }),
  getUser: () =>
    remoteApi.get('/users/me'),
  getSystemStatus: () =>
    remoteApi.get('/system/status'),
  getChatHistory: (limit = 50) =>
    remoteApi.get('/chat/history', { params: { limit } }),
  resetChatSession: () =>
    remoteApi.post('/chat/new'),
  getProgressStreamUrl: (requestId) => {
    const url = new URL(`/chat/progress/${encodeURIComponent(requestId)}`, resolveBaseUrl());
    const token = getAuthToken();
    if (token) {
      url.searchParams.set('access_token', token);
    }
    return url.toString();
  },
};

export const settingsAPI = {
  changePassword: (payload) =>
    remoteApi.post('/users/change-password', payload),
  changePin: (payload) =>
    remoteApi.post('/users/change-pin', payload),
};

export const adminAPI = {
  getUsers: () =>
    remoteApi.get('/admin/users'),
  setUserActive: (userId, isActive) =>
    remoteApi.patch(`/admin/users/${userId}/active`, { is_active: isActive }),
  deleteUser: (userId) =>
    remoteApi.delete(`/admin/users/${userId}`),
  getTickets: () =>
    remoteApi.get('/admin/tickets'),
  createTicket: (payload) =>
    remoteApi.post('/admin/tickets', payload),
  updateTicket: (ticketId, payload) =>
    remoteApi.put(`/admin/tickets/${ticketId}`, payload),
  deleteTicket: (ticketId) =>
    remoteApi.delete(`/admin/tickets/${ticketId}`),
  getPolicies: () =>
    remoteApi.get('/admin/policies'),
  createPolicy: (payload) =>
    remoteApi.post('/admin/policies', payload),
  updatePolicy: (sn, payload) =>
    remoteApi.put(`/admin/policies/${sn}`, payload),
  deletePolicy: (sn) =>
    remoteApi.delete(`/admin/policies/${sn}`),
};

export const setAuthToken = (token) => {
  authToken = token || null;

  if (token) {
    remoteApi.defaults.headers.common.Authorization = `Bearer ${token}`;
  } else {
    delete remoteApi.defaults.headers.common.Authorization;
  }
};

export default remoteApi;

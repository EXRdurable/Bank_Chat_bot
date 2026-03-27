import axios from 'axios';

const REMOTE_BASE_URL = process.env.REACT_APP_API_URL || 'http://localhost:8000';

const remoteApi = axios.create({
  baseURL: REMOTE_BASE_URL,
  timeout: 15000,
});

let authToken = sessionStorage.getItem('chatbot_token');

if (authToken) {
  remoteApi.defaults.headers.common.Authorization = `Bearer ${authToken}`;
}

export const authAPI = {
  login: (username, password) =>
    remoteApi.post('/auth/login', { username, password }),
  register: (data) =>
    remoteApi.post('/auth/register', data),
  me: () =>
    remoteApi.get('/users/me'),
};

export const chatAPI = {
  sendMessage: (message, conversationId = null) =>
    remoteApi.post('/chat', { message, conversation_id: conversationId }, { timeout: 120000 }),
  getUser: () =>
    remoteApi.get('/users/me'),
  getSystemStatus: () =>
    remoteApi.get('/system/status'),
  getChatHistory: (limit = 50) =>
    remoteApi.get('/chat/history', { params: { limit } }),
  resetChatSession: () =>
    remoteApi.post('/chat/new'),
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

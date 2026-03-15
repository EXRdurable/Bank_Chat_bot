import axios from 'axios';

const api = axios.create({
  // Allow local overrides while keeping localhost simple for development.
  baseURL: process.env.REACT_APP_API_URL || 'http://localhost:8000',
  timeout: 15000,
});

const savedToken = sessionStorage.getItem('chatbot_token');
if (savedToken) {
  api.defaults.headers.common.Authorization = `Bearer ${savedToken}`;
}

export const setAuthToken = (token) => {
  // Attach or remove the bearer token for all future API requests.
  if (token) {
    api.defaults.headers.common.Authorization = `Bearer ${token}`;
  } else {
    delete api.defaults.headers.common.Authorization;
  }
};

export const authAPI = {
  login: (username, password) =>
    api.post('/auth/login', { username, password }),
  register: (data) =>
    api.post('/auth/register', data),
  me: () => api.get('/users/me'),
};

export const chatAPI = {
  sendMessage: (message) =>
    api.post('/chat', { message }),
  getUser: () =>
    api.get('/users/me'),
};

export default api;

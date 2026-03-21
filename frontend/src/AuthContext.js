import { createContext, useCallback, useContext, useState } from 'react';
import { setAuthToken } from './api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const normalizeUser = (userData) => ({
    ...userData,
    username: userData.username ?? userData.user_name ?? '',
    user_name: userData.user_name ?? userData.username ?? '',
    balance: userData.balance ?? userData.account_balance ?? 0,
    account_balance: userData.account_balance ?? userData.balance ?? 0,
    has_pin: Boolean(userData.has_pin),
  });

  // Restore the most recent signed-in session after a refresh.
  const [user, setUser] = useState(() => {
    try {
      const saved = sessionStorage.getItem('chatbot_user');
      return saved ? JSON.parse(saved) : null;
    } catch {
      return null;
    }
  });
  const [token, setToken] = useState(() => sessionStorage.getItem('chatbot_token'));

  const login = useCallback((userData, accessToken) => {
    // Normalize backend field names so the UI can read a consistent user shape.
    const normalized = normalizeUser(userData);
    sessionStorage.setItem('chatbot_user', JSON.stringify(normalized));
    if (accessToken) {
      sessionStorage.setItem('chatbot_token', accessToken);
      setAuthToken(accessToken);
      setToken(accessToken);
    }
    setUser(normalized);
  }, []);

  const logout = useCallback(() => {
    // Clear both local state and the default auth header used by axios.
    sessionStorage.removeItem('chatbot_user');
    sessionStorage.removeItem('chatbot_token');
    setAuthToken(null);
    setToken(null);
    setUser(null);
  }, []);

  const updateBalance = useCallback((newBalance) => {
    // Keep the sidebar balance in sync after balance checks or transfers.
    setUser((currentUser) => {
      const updated = normalizeUser({ ...(currentUser || {}), balance: newBalance, account_balance: newBalance });
      sessionStorage.setItem('chatbot_user', JSON.stringify(updated));
      return updated;
    });
  }, []);

  const updateUser = useCallback((userData) => {
    setUser((currentUser) => {
      const updated = normalizeUser({ ...(currentUser || {}), ...userData });
      sessionStorage.setItem('chatbot_user', JSON.stringify(updated));
      return updated;
    });
  }, []);

  return (
    <AuthContext.Provider value={{ user, token, login, logout, updateBalance, updateUser }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);

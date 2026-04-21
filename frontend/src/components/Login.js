import { useState } from 'react';
import { authAPI, setAuthToken } from '../api';
import { useAuth } from '../AuthContext';
import { toast } from 'react-toastify';
import styles from './Login.module.css';

function getApiErrorMessage(err, fallback) {
  // Pull the most useful validation message out of FastAPI error payloads.
  const detail = err.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const message = detail
      .map(item => item?.msg || item?.message)
      .filter(Boolean)
      .join(', ');
    if (message) {
      return message;
    }
  }
  return fallback;
}

export default function Login() {
  const { login } = useAuth();
  const [mode, setMode] = useState('login'); // 'login' | 'register'
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState({
    username: '', password: '', first_name: '', last_name: '', email: '', phone: ''
  });

  const handle = (e) => setForm({ ...form, [e.target.name]: e.target.value });

  const handleLogin = async (e) => {
    // Login returns a token first, then the profile is fetched separately.
    e.preventDefault();
    setLoading(true);
    try {
      const { data } = await authAPI.login(form.username, form.password);
      setAuthToken(data.access_token);
      const me = await authAPI.me();
      login(me.data, data.access_token);
      // Popup message shown after a successful login.
      toast.success(`Welcome back, ${me.data.first_name || me.data.user_name || form.username}!`);
    } catch (err) {
      // Popup message shown when login fails.
      toast.error(getApiErrorMessage(err, 'Login failed.'));
    } finally {
      setLoading(false);
    }
  };

  const handleRegister = async (e) => {
    // Registration is followed immediately by login so the user lands in chat.
    e.preventDefault();
    setLoading(true);
    try {
      await authAPI.register(form);
      const { data } = await authAPI.login(form.username, form.password);
      setAuthToken(data.access_token);
      const me = await authAPI.me();
      login(me.data, data.access_token);
      // Popup message shown after account creation and auto-login.
      toast.success('Account created! Welcome to BankBot.');
    } catch (err) {
      // Popup message shown when registration fails.
      toast.error(getApiErrorMessage(err, 'Registration failed.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className={styles.container}>
      <div className={styles.card}>
        {/* Header */}
        <div className={styles.header}>
          <div className={styles.logo}>B</div>
          <h1 className={styles.title}>BankBot</h1>
          <p className={styles.subtitle}>Your AI-powered banking assistant</p>
        </div>

        {/* Tabs */}
        <div className={styles.tabs}>
          <button
            className={`${styles.tab} ${mode === 'login' ? styles.tabActive : ''}`}
            onClick={() => setMode('login')}
          >
            Login
          </button>
          <button
            className={`${styles.tab} ${mode === 'register' ? styles.tabActive : ''}`}
            onClick={() => setMode('register')}
          >
            Register
          </button>
        </div>

        {mode === 'login' ? (
          <form className={styles.form} onSubmit={handleLogin}>
            <div className={styles.field}>
              <label>Username</label>
              <input name="username" value={form.username} onChange={handle}
                placeholder="Enter username" required />
            </div>
            <div className={styles.field}>
              <label>Password</label>
              <input name="password" type="password" value={form.password} onChange={handle}
                placeholder="password" required />
            </div>
            <button className={styles.submitBtn} type="submit" disabled={loading}>
              {loading ? 'Signing in...' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form className={styles.form} onSubmit={handleRegister}>
            <div className={styles.row}>
              <div className={styles.field}>
                <label>First Name</label>
                <input name="first_name" value={form.first_name} onChange={handle} placeholder="Enter first name" required />
              </div>
              <div className={styles.field}>
                <label>Last Name</label>
                <input name="last_name" value={form.last_name} onChange={handle} placeholder="Enter last name" required />
              </div>
            </div>
            <div className={styles.field}>
              <label>Username</label>
              <input name="username" value={form.username} onChange={handle} placeholder="Enter username" required />
            </div>
            <div className={styles.field}>
              <label>Email</label>
              <input name="email" type="email" value={form.email} onChange={handle} placeholder="Enter email address" required />
            </div>
            <div className={styles.field}>
              <label>Phone</label>
              <input name="phone" value={form.phone} onChange={handle} placeholder="Enter phone number" required />
            </div>
            <div className={styles.field}>
              <label>Password</label>
              <input name="password" type="password" value={form.password} onChange={handle} placeholder="Enter password" required />
            </div>
            <button className={styles.submitBtn} type="submit" disabled={loading}>
              {loading ? 'Creating Account...' : 'Create Account'}
            </button>
          </form>
        )}
      </div>
    </div>
  );
}

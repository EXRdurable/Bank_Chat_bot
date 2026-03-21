import { useEffect, useState } from 'react';
import { toast } from 'react-toastify';
import { chatAPI, settingsAPI } from '../api';
import { useAuth } from '../AuthContext';
import styles from './Settings.module.css';

function getApiErrorMessage(err, fallback) {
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

export default function Settings({ onBack }) {
  const { user, logout, updateUser } = useAuth();
  const [profile, setProfile] = useState(user);
  const [loadingProfile, setLoadingProfile] = useState(true);
  const [savingPassword, setSavingPassword] = useState(false);
  const [savingPin, setSavingPin] = useState(false);
  const [passwordForm, setPasswordForm] = useState({
    current_password: '',
    new_password: '',
    confirm_password: '',
  });
  const [pinForm, setPinForm] = useState({
    current_pin: '',
    new_pin: '',
    confirm_pin: '',
  });

  useEffect(() => {
    let cancelled = false;

    chatAPI.getUser()
      .then(({ data }) => {
        if (cancelled) {
          return;
        }
        setProfile(data);
        updateUser(data);
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) {
          setLoadingProfile(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [updateUser]);

  const handlePasswordChange = async (event) => {
    event.preventDefault();

    if (passwordForm.new_password !== passwordForm.confirm_password) {
      toast.error('New password and confirmation do not match.');
      return;
    }

    setSavingPassword(true);
    try {
      const { data } = await settingsAPI.changePassword({
        current_password: passwordForm.current_password,
        new_password: passwordForm.new_password,
      });
      setPasswordForm({
        current_password: '',
        new_password: '',
        confirm_password: '',
      });
      toast.success(data.message || 'Password updated successfully.');
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Password update failed.'));
    } finally {
      setSavingPassword(false);
    }
  };

  const handlePinChange = async (event) => {
    event.preventDefault();

    if (pinForm.new_pin !== pinForm.confirm_pin) {
      toast.error('New PIN and confirmation do not match.');
      return;
    }

    setSavingPin(true);
    try {
      const { data } = await settingsAPI.changePin({
        current_pin: pinForm.current_pin || null,
        new_pin: pinForm.new_pin,
      });
      const updatedProfile = { ...profile, has_pin: true };
      setProfile(updatedProfile);
      updateUser(updatedProfile);
      setPinForm({
        current_pin: '',
        new_pin: '',
        confirm_pin: '',
      });
      toast.success(data.message || 'PIN updated successfully.');
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'PIN update failed.'));
    } finally {
      setSavingPin(false);
    }
  };

  const currentProfile = profile || user;

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <div className={styles.brand}>
          <div className={styles.logo}>B</div>
          <div>
            <p className={styles.brandTitle}>BankBot</p>
            <p className={styles.brandSubtitle}>Settings</p>
          </div>
        </div>

        <button className={styles.navBtn} onClick={onBack} type="button">
          Back to Chat
        </button>

        <div className={styles.metaCard}>
          <p className={styles.metaLabel}>Signed In As</p>
          <p className={styles.metaValue}>
            {currentProfile.first_name || currentProfile.user_name || currentProfile.username}
          </p>
          <p className={styles.metaSubvalue}>@{currentProfile.user_name || currentProfile.username}</p>
        </div>

        <button className={styles.logoutBtn} onClick={logout} type="button">
          Sign Out
        </button>
      </aside>

      <main className={styles.content}>
        <header className={styles.header}>
          <div>
            <h1 className={styles.title}>Profile Settings</h1>
            <p className={styles.subtitle}>View account details and update your password or PIN.</p>
          </div>
        </header>

        <section className={styles.grid}>
          <div className={styles.card}>
            <h2 className={styles.cardTitle}>Profile</h2>
            {loadingProfile ? (
              <p className={styles.muted}>Loading profile...</p>
            ) : (
              <div className={styles.profileGrid}>
                <div>
                  <p className={styles.fieldLabel}>Full Name</p>
                  <p className={styles.fieldValue}>
                    {[currentProfile.first_name, currentProfile.last_name].filter(Boolean).join(' ') || '-'}
                  </p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Username</p>
                  <p className={styles.fieldValue}>{currentProfile.user_name || currentProfile.username || '-'}</p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Email</p>
                  <p className={styles.fieldValue}>{currentProfile.email || '-'}</p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Phone</p>
                  <p className={styles.fieldValue}>{currentProfile.phone || '-'}</p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Account Number</p>
                  <p className={styles.fieldValue}>{currentProfile.account_number || '-'}</p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Balance</p>
                  <p className={styles.fieldValue}>
                    NRS {(currentProfile.account_balance ?? currentProfile.balance ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                  </p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>PIN Status</p>
                  <p className={styles.fieldValue}>{currentProfile.has_pin ? 'Configured' : 'Not set'}</p>
                </div>
                <div>
                  <p className={styles.fieldLabel}>Mode</p>
                  <p className={styles.fieldValue}>Remote API</p>
                </div>
              </div>
            )}
          </div>

          <form className={styles.card} onSubmit={handlePasswordChange}>
            <h2 className={styles.cardTitle}>Change Password</h2>
            <div className={styles.formGroup}>
              <label>Current Password</label>
              <input
                type="password"
                value={passwordForm.current_password}
                onChange={(event) => setPasswordForm({ ...passwordForm, current_password: event.target.value })}
                required
              />
            </div>
            <div className={styles.formGroup}>
              <label>New Password</label>
              <input
                type="password"
                value={passwordForm.new_password}
                onChange={(event) => setPasswordForm({ ...passwordForm, new_password: event.target.value })}
                minLength={6}
                required
              />
            </div>
            <div className={styles.formGroup}>
              <label>Confirm New Password</label>
              <input
                type="password"
                value={passwordForm.confirm_password}
                onChange={(event) => setPasswordForm({ ...passwordForm, confirm_password: event.target.value })}
                minLength={6}
                required
              />
            </div>
            <button className={styles.primaryBtn} type="submit" disabled={savingPassword}>
              {savingPassword ? 'Saving...' : 'Update Password'}
            </button>
          </form>

          <form className={styles.card} onSubmit={handlePinChange}>
            <h2 className={styles.cardTitle}>{currentProfile.has_pin ? 'Change PIN' : 'Set PIN'}</h2>
            {currentProfile.has_pin && (
              <div className={styles.formGroup}>
                <label>Current PIN</label>
                <input
                  type="password"
                  inputMode="numeric"
                  pattern="[0-9]{4}"
                  maxLength={4}
                  value={pinForm.current_pin}
                  onChange={(event) => setPinForm({ ...pinForm, current_pin: event.target.value })}
                  required
                />
              </div>
            )}
            <div className={styles.formGroup}>
              <label>New PIN</label>
              <input
                type="password"
                inputMode="numeric"
                pattern="[0-9]{4}"
                maxLength={4}
                value={pinForm.new_pin}
                onChange={(event) => setPinForm({ ...pinForm, new_pin: event.target.value })}
                required
              />
            </div>
            <div className={styles.formGroup}>
              <label>Confirm New PIN</label>
              <input
                type="password"
                inputMode="numeric"
                pattern="[0-9]{4}"
                maxLength={4}
                value={pinForm.confirm_pin}
                onChange={(event) => setPinForm({ ...pinForm, confirm_pin: event.target.value })}
                required
              />
            </div>
            <button className={styles.primaryBtn} type="submit" disabled={savingPin}>
              {savingPin ? 'Saving...' : currentProfile.has_pin ? 'Update PIN' : 'Create PIN'}
            </button>
          </form>
        </section>
      </main>
    </div>
  );
}

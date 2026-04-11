import { useState } from 'react';
import { useAuth } from '../AuthContext';
import styles from './UserLayout.module.css';

const NAV_ITEMS = [
  { id: 'home', label: 'Home' },
  { id: 'chat', label: 'Chat' },
  { id: 'about', label: 'About' },
  { id: 'settings', label: 'Settings' },
];

export default function UserLayout({ activePage, onNavigate, children }) {
  const { user, logout } = useAuth();
  const [menuOpen, setMenuOpen] = useState(false);

  const displayName = user?.first_name || user?.user_name || user?.username || 'User';

  const handleNav = (pageId) => {
    onNavigate(pageId);
    setMenuOpen(false);
  };

  return (
    <div className={styles.layout}>
      <nav className={styles.navbar}>
        <div className={styles.navLeft}>
          <div className={styles.logo}>B</div>
          <span className={styles.brand}>BankBot</span>
        </div>

        <button
          className={styles.menuToggle}
          onClick={() => setMenuOpen((prev) => !prev)}
          type="button"
          aria-label="Toggle navigation"
        >
          {menuOpen ? 'Close' : 'Menu'}
        </button>

        <div className={`${styles.navCenter} ${menuOpen ? styles.navCenterOpen : ''}`}>
          {NAV_ITEMS.map((item) => (
            <button
              key={item.id}
              className={`${styles.navLink} ${activePage === item.id ? styles.navLinkActive : ''}`}
              onClick={() => handleNav(item.id)}
              type="button"
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className={styles.navRight}>
          <span className={styles.navUser}>{displayName}</span>
          <button className={styles.logoutBtn} onClick={logout} type="button">
            Sign Out
          </button>
        </div>
      </nav>

      <div className={styles.content}>
        {children}
      </div>
    </div>
  );
}

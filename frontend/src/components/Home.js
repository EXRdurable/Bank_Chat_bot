import { useEffect, useState } from 'react';
import { chatAPI } from '../api';
import { useAuth } from '../AuthContext';
import styles from './Home.module.css';

function getUserBalance(user) {
  return user?.balance ?? user?.account_balance ?? 0;
}

export default function Home({ onNavigate }) {
  const { user } = useAuth();
  const [systemStatus, setSystemStatus] = useState(null);
  const [userInfo, setUserInfo] = useState(null);

  const displayName = user?.first_name || user?.user_name || user?.username || 'User';
  const current = userInfo || user;
  const balance = getUserBalance(current);
  const accountNumber = current?.account_number || '-';

  useEffect(() => {
    chatAPI.getUser()
      .then(({ data }) => setUserInfo(data))
      .catch(() => {});
    chatAPI.getSystemStatus()
      .then(({ data }) => setSystemStatus(data))
      .catch(() => {});
  }, []);

  const features = [
    {
      img: '/images/features/check_balance.png',
      title: 'Check Balance',
      desc: 'Instantly view your current account balance with a simple message.',
    },
    {
      img: '/images/features/transfer_money.png',
      title: 'Transfer Money',
      desc: 'Send money to other accounts securely with PIN verification.',
    },
    {
      img: '/images/features/loan_info.png',
      title: 'Loan Information',
      desc: 'Inquire about loan options, rates, and application requirements.',
    },
    {
      img: '/images/features/view_policies.png',
      title: 'View Policies',
      desc: 'Access your bank\'s policies on loans, interest rates, and more.',
    },
    {
      img: '/images/features/transaction_history.png',
      title: 'Transaction History',
      desc: 'Review your recent transactions and account activity.',
    },
    {
      img: '/images/features/customer_support.png',
      title: 'Customer Support',
      desc: 'Create support tickets and get help with any banking issue.',
    },
  ];

  return (
    <div className={styles.page}>
      <div className={styles.hero}>
        <div className={styles.heroText}>
          <h1>Welcome back, {displayName}</h1>
          <p>
            BankBot is your AI-powered banking assistant. Ask questions about your
            account, make transfers, check policies, and more through natural
            conversation.
          </p>
        </div>
        <div className={styles.balanceCard}>
          <p className={styles.balanceLabel}>Account Balance</p>
          <p className={styles.balanceAmount}>
            NRS {balance.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </p>
          <p className={styles.balanceAcct}>{accountNumber}</p>
        </div>
      </div>

      <div className={styles.statRow}>
        <div className={styles.statCard}>
          <p className={styles.statTitle}>Assistant</p>
          <p className={styles.statValue}>Online</p>
        </div>
        <div className={styles.statCard}>
          <p className={styles.statTitle}>Privacy</p>
          <p className={styles.statValue}>
            {systemStatus?.presidio?.working ? 'Active' : 'Standard'}
          </p>
        </div>
        <div className={styles.statCard}>
          <p className={styles.statTitle}>Cache</p>
          <p className={styles.statValue}>
            {systemStatus?.cache?.mode === 'redis' ? 'Redis' : 'Memory'}
          </p>
        </div>
        <div className={styles.statCard}>
          <p className={styles.statTitle}>PIN Status</p>
          <p className={styles.statValue}>
            {current?.has_pin ? 'Configured' : 'Not Set'}
          </p>
        </div>
      </div>

      <h2 className={styles.sectionTitle}>What Can BankBot Do?</h2>
      <p className={styles.sectionSub}>Click a feature or head to Chat to get started.</p>
      <div className={styles.featureGrid}>
        {features.map((feature) => (
          <button
            key={feature.title}
            className={styles.featureCard}
            onClick={() => onNavigate('chat')}
            type="button"
          >
            <div className={styles.featureImgWrap}>
              <img
                src={feature.img}
                alt={feature.title}
                className={styles.featureImg}
              />
            </div>
            <p className={styles.featureTitle}>{feature.title}</p>
            <p className={styles.featureDesc}>{feature.desc}</p>
          </button>
        ))}
      </div>

      <div className={styles.ctaBar}>
        <p className={styles.ctaText}>
          <strong>Ready to get started?</strong> Open the chat and type your first
          question. BankBot understands natural language.
        </p>
        <button
          className={styles.ctaBtn}
          onClick={() => onNavigate('chat')}
          type="button"
        >
          Start Chatting
        </button>
      </div>
    </div>
  );
}

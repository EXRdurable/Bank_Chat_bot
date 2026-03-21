import { useState, useEffect, useRef, useCallback, memo } from 'react';
import { chatAPI } from '../api';
import { useAuth } from '../AuthContext';
import { toast } from 'react-toastify';
import styles from './ChatWindow.module.css';

const BOT_NAME = 'BankBot';

const QUICK_ACTIONS = [
  { label: '[Balance] Check Balance', text: 'What is my account balance?' },
  { label: '[Loan] Loan Info', text: 'I want to apply for a loan' },
  { label: '[Policy] View Policy', text: 'Show me the loan policy' },
  { label: '[History] Transaction History', text: 'Show my transaction history' },
  { label: '[Support] Support', text: 'I need customer support' },
];

const Message = memo(function Message({ msg }) {
  // Render both user and bot messages with one reusable bubble component.
  const isBot = msg.sender === 'bot';
  const isPending = msg.status === 'pending';
  return (
    <div className={`${styles.messageRow} ${isBot ? styles.botRow : styles.userRow}`}>
      {isBot && <div className={styles.avatar}>B</div>}
      <div
        className={`${styles.bubble} ${isBot ? styles.botBubble : styles.userBubble} ${isPending ? styles.pendingBubble : ''}`}
      >
        <p className={`${styles.text} ${isPending ? styles.pendingText : ''}`}>{msg.text}</p>
        {msg.intent && msg.intent !== 'fallback' && (
          <span className={styles.intentBadge}>{msg.intent.replace(/_/g, ' ')}</span>
        )}
        <span className={styles.time}>{msg.time}</span>
      </div>
      {!isBot && <div className={styles.avatar}>U</div>}
    </div>
  );
});

export default function ChatWindow({ onOpenSettings }) {
  const { user, logout, updateBalance } = useAuth();
  const [messages, setMessages] = useState([
    {
      id: 1,
      sender: 'bot',
      text: `Hello ${user.first_name || user.user_name || user.username}! I'm BankBot, your personal banking assistant. How can I help you today?`,
      time: now(),
      intent: null,
    },
  ]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [userInfo, setUserInfo] = useState(null);
  const [systemStatus, setSystemStatus] = useState(null);
  const [pendingQuick, setPendingQuick] = useState(null);
  const messagesRef = useRef(null);
  const inputRef = useRef(null);

  useEffect(() => {
    // Auto-scroll while the user is already near the bottom of the chat.
    const el = messagesRef.current;
    if (!el) return;
    const nearBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
    if (!nearBottom) return;
    requestAnimationFrame(() => {
      el.scrollTop = el.scrollHeight;
    });
  }, [messages]);

  useEffect(() => {
    // Refresh the latest profile details for the sidebar after the app loads.
    chatAPI.getUser()
      .then(r => setUserInfo({
        ...r.data,
        balance: r.data.balance ?? r.data.account_balance ?? 0,
      }))
      .catch(() => {});
  }, []);

  useEffect(() => {
    chatAPI.getSystemStatus()
      .then(({ data }) => setSystemStatus(data))
      .catch(() => {});
  }, []);

  function now() {
    return new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  }

  const addMessage = (message) => {
    setMessages(prev => [...prev, message]);
  };

  const updateMessage = (id, patch) => {
    setMessages(prev =>
      prev.map(m => (m.id === id ? { ...m, ...patch } : m))
    );
  };

  const sendMessage = useCallback(async (text) => {
    // Add the user message immediately, then replace the pending bot bubble with the response.
    const trimmed = (text || input).trim();
    if (!trimmed || loading) return;
    setInput('');
    addMessage({
      id: Date.now(),
      sender: 'user',
      text: trimmed,
      time: now(),
      intent: null,
    });

    const pendingId = Date.now() + 1;
    addMessage({
      id: pendingId,
      sender: 'bot',
      text: '...',
      time: now(),
      intent: null,
      status: 'pending',
    });
    setLoading(true);

    try {
      const { data } = await chatAPI.sendMessage(trimmed);
      updateMessage(pendingId, {
        text: data.response,
        intent: data.intent,
        status: null,
      });

      if (data.intent === 'check_balance' && data.data?.balance !== undefined) {
        updateBalance(data.data.balance);
        setUserInfo(prev => prev ? { ...prev, balance: data.data.balance, account_balance: data.data.balance } : prev);
      }
      if (data.intent === 'send_money' && data.data) {
        // Refresh from the backend so the sidebar shows the post-transfer balance.
        const accountSuffix = data.data.recipient_account_number
          ? ` (A/C: ${data.data.recipient_account_number})`
          : '';
        toast.success(`Sent NRS ${data.data.amount} to ${data.data.recipient}${accountSuffix}`);
        chatAPI.getUser().then(r => {
          const updated = {
            ...r.data,
            balance: r.data.balance ?? r.data.account_balance ?? 0,
          };
          setUserInfo(updated);
          updateBalance(updated.balance);
        }).catch(() => {});
      }
      if (data.intent === 'send_money_confirm') {
        toast.info(data.response);
      }
      if (data.intent === 'pin_setup_required') {
        toast.info(data.response);
      }
      if (data.intent === 'support_ticket' && data.data?.ticket_id) {
        toast.success(`Support ticket #${data.data.ticket_id} created.`);
      }
    } catch (err) {
      const msg = err.response?.data?.detail || 'Something went wrong. Please try again.';
      updateMessage(pendingId, {
        text: `Error: ${msg}`,
        intent: 'error',
        status: null,
      });
      toast.error(msg);
    } finally {
      setLoading(false);
      setPendingQuick(null);
      inputRef.current?.focus();
    }
  }, [input, loading, updateBalance]);

  const handleKey = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  };

  return (
    <div className={styles.shell}>
      {/* Sidebar */}
      <aside className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <div className={styles.sidebarLogo}>B</div>
          <span className={styles.sidebarTitle}>BankBot</span>
        </div>

        {/* Account card */}
        <div className={styles.accountCard}>
          <p className={styles.accountLabel}>Account Balance</p>
          <p className={styles.accountBalance}>
            NRS {(userInfo?.balance ?? user.account_balance ?? user.balance ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </p>
          <p className={styles.accountNumber}>
            {userInfo?.account_number || user.account_number || '-'}
          </p>
        </div>

        {/* Quick actions */}
        <div className={styles.quickSection}>
          <p className={styles.quickTitle}>Quick Actions</p>
          {QUICK_ACTIONS.map((a) => (
            <button
              key={a.label}
              className={styles.quickBtn}
              onClick={() => {
                if (loading) return;
                setPendingQuick(a.label);
                sendMessage(a.text);
              }}
              disabled={pendingQuick === a.label}
            >
              {a.label}
            </button>
          ))}
        </div>

        <div className={styles.sidebarFooter}>
          <button
            className={styles.footerActionBtn}
            onClick={onOpenSettings}
            type="button"
          >
            Settings
          </button>
        </div>

        <button className={styles.logoutBtn} onClick={logout}>
          Sign Out
        </button>
      </aside>

      {/* Chat area */}
      <main className={styles.chat}>
        {/* Chat header */}
        <div className={styles.chatHeader}>
          <div className={styles.chatHeaderLeft}>
            <div className={styles.headerAvatar}>B</div>
            <div>
              <p className={styles.headerName}>{BOT_NAME}</p>
              <p className={styles.headerStatus}>
                <span className={styles.onlineDot} /> Online
              </p>
            </div>
          </div>
          <div>
            <div className={styles.headerMeta}>
              {systemStatus?.presidio && (
                <span
                  className={`${styles.statusChip} ${systemStatus.presidio.working ? styles.statusChipOk : styles.statusChipWarn}`}
                  title={systemStatus.presidio.detail}
                >
                  Privacy: {systemStatus.presidio.mode === 'microsoft_presidio' ? 'Presidio' : 'Regex'}
                </span>
              )}
              {systemStatus?.cache && (
                <span
                  className={`${styles.statusChip} ${systemStatus.cache.mode === 'redis' ? styles.statusChipOk : styles.statusChipWarn}`}
                  title={systemStatus.cache.detail}
                >
                  Cache: {systemStatus.cache.mode === 'redis' ? 'Redis' : 'Memory'}
                </span>
              )}
              <span className={styles.welcomeUser}>
                User: {user.first_name || user.user_name || user.username}
              </span>
            </div>
          </div>
        </div>

        {/* Messages */}
        <div className={styles.messages} ref={messagesRef}>
          {messages.map(m => <Message key={m.id} msg={m} />)}
        </div>

        {/* Input bar */}
        <div className={styles.inputBar}>
          <input
            ref={inputRef}
            className={styles.input}
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={handleKey}
            placeholder="Type a message..."
            disabled={loading}
          />
          <button
            className={styles.sendBtn}
            onClick={() => sendMessage()}
            disabled={loading || !input.trim()}
          >
            {loading ? '...' : '>'}
          </button>
        </div>
      </main>
    </div>
  );
}

import { useState, useEffect, useRef, useCallback, memo } from 'react';
import { chatAPI } from '../api';
import { useAuth } from '../AuthContext';
import { toast } from 'react-toastify';
import styles from './ChatWindow.module.css';

const BOT_NAME = 'BankBot';
const HISTORY_LIMIT = 20;
const CHAT_IDLE_TIMEOUT_MS = 15 * 60 * 1000;
const CHAT_IDLE_POLL_MS = 30 * 1000;

const QUICK_ACTIONS = [
  { label: '[Balance] Check Balance', text: 'What is my account balance?' },
  { label: '[Loan] Loan Info', text: 'I want to apply for a loan' },
  { label: '[Policy] View Policy', text: 'Show me the loan policy' },
  { label: '[History] Transaction History', text: 'Show my transaction history' },
  { label: '[Support] Support', text: 'I need customer support' },
];

const Message = memo(function Message({ msg }) {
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

function formatClock(value = new Date()) {
  const date = value instanceof Date ? value : new Date(value);

  if (Number.isNaN(date.getTime())) {
    return String(value || '');
  }

  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function formatHistoryTimestamp(value) {
  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return String(value || '-');
  }

  return date.toLocaleString([], {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function createConversationId() {
  if (typeof window !== 'undefined' && window.crypto?.randomUUID) {
    return `CHAT-${window.crypto.randomUUID()}`;
  }

  return `CHAT-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function buildGreetingMessage(user, conversationId) {
  return {
    id: `${conversationId}-greeting`,
    sender: 'bot',
    text: `Hello ${user.first_name || user.user_name || user.username}! I'm BankBot, your personal banking assistant. How can I help you today?`,
    time: formatClock(new Date()),
    intent: null,
    logId: null,
  };
}

function buildMessagesFromSession(session, user) {
  if (!session?.messages?.length) {
    return [buildGreetingMessage(user, session?.conversation_id || createConversationId())];
  }

  return session.messages.map((message) => ({
    ...message,
    text: message.text || (message.sender === 'user' ? '[REDACTED]' : ''),
    time: formatClock(message.created_at || new Date()),
    intent: null,
    status: null,
  }));
}

export default function ChatWindow({ onOpenSettings }) {
  const { user, logout, updateBalance } = useAuth();
  const initialConversationIdRef = useRef(createConversationId());
  const [messages, setMessages] = useState([buildGreetingMessage(user, initialConversationIdRef.current)]);
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [userInfo, setUserInfo] = useState(null);
  const [systemStatus, setSystemStatus] = useState(null);
  const [pendingQuick, setPendingQuick] = useState(null);
  const [sidebarView, setSidebarView] = useState('chat');
  const [historySessions, setHistorySessions] = useState([]);
  const [historyLoading, setHistoryLoading] = useState(true);
  const [activeConversationId, setActiveConversationId] = useState(initialConversationIdRef.current);
  const [isDraftConversation, setIsDraftConversation] = useState(true);
  const messagesRef = useRef(null);
  const inputRef = useRef(null);
  const lastChatActivityRef = useRef(Date.now());
  const activeConversationIdRef = useRef(initialConversationIdRef.current);
  const loadingRef = useRef(false);
  const hasSessionActivityRef = useRef(false);

  const activeSession = historySessions.find((session) => session.conversation_id === activeConversationId) || null;

  useEffect(() => {
    activeConversationIdRef.current = activeConversationId;
  }, [activeConversationId]);

  useEffect(() => {
    loadingRef.current = loading;
  }, [loading]);

  useEffect(() => {
    hasSessionActivityRef.current = !isDraftConversation || messages.some((message) => (
      message.sender === 'user' || Boolean(message.logId)
    ));
  }, [isDraftConversation, messages]);

  const scrollMessagesToBottom = useCallback((behavior = 'auto') => {
    const element = messagesRef.current;
    if (!element) return;
    element.scrollTo({ top: element.scrollHeight, behavior });
  }, []);

  const markChatActivity = useCallback(() => {
    lastChatActivityRef.current = Date.now();
  }, []);

  const addMessage = useCallback((message) => {
    setMessages(prev => [...prev, message]);
  }, []);

  const updateMessage = useCallback((id, patch) => {
    setMessages(prev => prev.map(message => (
      message.id === id ? { ...message, ...patch } : message
    )));
  }, []);

  const resetConversationLocally = useCallback((reason = 'manual') => {
    const nextConversationId = createConversationId();

    setActiveConversationId(nextConversationId);
    setMessages([buildGreetingMessage(user, nextConversationId)]);
    setIsDraftConversation(true);
    setSidebarView('chat');
    setInput('');
    setPendingQuick(null);
    lastChatActivityRef.current = Date.now();
    hasSessionActivityRef.current = false;

    requestAnimationFrame(() => {
      scrollMessagesToBottom('auto');
      inputRef.current?.focus();
    });

    if (reason === 'automatic') {
      toast.info('Started a new chat after 15 minutes of inactivity.');
    }
  }, [scrollMessagesToBottom, user]);

  const startNewChat = useCallback((reason = 'manual') => {
    if (loadingRef.current) return;

    markChatActivity();
    resetConversationLocally(reason);
    chatAPI.resetChatSession().catch(() => {});
  }, [markChatActivity, resetConversationLocally]);

  const openSession = useCallback((session) => {
    setActiveConversationId(session.conversation_id);
    setMessages(buildMessagesFromSession(session, user));
    setIsDraftConversation(false);
    markChatActivity();

    requestAnimationFrame(() => {
      scrollMessagesToBottom('auto');
    });
  }, [markChatActivity, scrollMessagesToBottom, user]);

  const loadChatHistory = useCallback(async ({
    preferredConversationId = null,
    keepCurrentIfMissing = false,
    syncMessages = true,
  } = {}) => {
    try {
      setHistoryLoading(true);
      const { data } = await chatAPI.getChatHistory(HISTORY_LIMIT);
      const sessions = Array.isArray(data) ? data : [];
      setHistorySessions(sessions);

      const targetSession = preferredConversationId
        ? sessions.find((session) => session.conversation_id === preferredConversationId)
        : null;

      if (targetSession) {
        if (syncMessages) {
          setActiveConversationId(targetSession.conversation_id);
          setMessages(buildMessagesFromSession(targetSession, user));
          setIsDraftConversation(false);
          requestAnimationFrame(() => scrollMessagesToBottom('auto'));
        }
        return sessions;
      }

      if (!keepCurrentIfMissing && syncMessages) {
        if (sessions[0]) {
          setActiveConversationId(sessions[0].conversation_id);
          setMessages(buildMessagesFromSession(sessions[0], user));
          setIsDraftConversation(false);
          requestAnimationFrame(() => scrollMessagesToBottom('auto'));
        } else {
          resetConversationLocally('initial');
        }
      }

      return sessions;
    } catch {
      return [];
    } finally {
      setHistoryLoading(false);
    }
  }, [resetConversationLocally, scrollMessagesToBottom, user]);

  useEffect(() => {
    const element = messagesRef.current;
    if (!element) return;

    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < 80;
    if (!nearBottom) return;

    requestAnimationFrame(() => {
      element.scrollTop = element.scrollHeight;
    });
  }, [messages]);

  useEffect(() => {
    chatAPI.getUser()
      .then(response => setUserInfo({
        ...response.data,
        balance: response.data.balance ?? response.data.account_balance ?? 0,
      }))
      .catch(() => {});
  }, []);

  useEffect(() => {
    chatAPI.getSystemStatus()
      .then(({ data }) => setSystemStatus(data))
      .catch(() => {});
  }, []);

  useEffect(() => {
    loadChatHistory({
      keepCurrentIfMissing: true,
      syncMessages: false,
    });
  }, [loadChatHistory]);

  useEffect(() => {
    const intervalId = window.setInterval(() => {
      if (loadingRef.current || !hasSessionActivityRef.current) {
        return;
      }

      if (Date.now() - lastChatActivityRef.current < CHAT_IDLE_TIMEOUT_MS) {
        return;
      }

      startNewChat('automatic');
    }, CHAT_IDLE_POLL_MS);

    return () => {
      window.clearInterval(intervalId);
    };
  }, [startNewChat]);

  const sendMessage = useCallback(async (text) => {
    const trimmed = (text || input).trim();
    if (!trimmed || loading) return;

    markChatActivity();

    const conversationId = activeConversationIdRef.current || createConversationId();
    setActiveConversationId(conversationId);
    setIsDraftConversation(false);
    setInput('');

    addMessage({
      id: `live-user-${Date.now()}`,
      sender: 'user',
      text: trimmed,
      time: formatClock(new Date()),
      intent: null,
      logId: null,
    });

    const pendingId = `pending-${Date.now()}`;
    addMessage({
      id: pendingId,
      sender: 'bot',
      text: '...',
      time: formatClock(new Date()),
      intent: null,
      status: 'pending',
      logId: null,
    });
    setLoading(true);

    try {
      const { data } = await chatAPI.sendMessage(trimmed, conversationId);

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
        const accountSuffix = data.data.recipient_account_number
          ? ` (A/C: ${data.data.recipient_account_number})`
          : '';
        toast.success(`Sent NRS ${data.data.amount} to ${data.data.recipient}${accountSuffix}`);
        chatAPI.getUser().then(response => {
          const updated = {
            ...response.data,
            balance: response.data.balance ?? response.data.account_balance ?? 0,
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

      await loadChatHistory({
        preferredConversationId: conversationId,
        keepCurrentIfMissing: true,
        syncMessages: false,
      });
    } catch (err) {
      const message = err.response?.data?.detail || 'Something went wrong. Please try again.';
      updateMessage(pendingId, {
        text: `Error: ${message}`,
        intent: 'error',
        status: null,
      });
      toast.error(message);
    } finally {
      setLoading(false);
      setPendingQuick(null);
      inputRef.current?.focus();
    }
  }, [addMessage, input, loadChatHistory, loading, markChatActivity, updateBalance, updateMessage]);

  const handleKey = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      sendMessage();
    }
  };

  return (
    <div
      className={styles.shell}
      onMouseDown={markChatActivity}
      onTouchStart={markChatActivity}
      onKeyDownCapture={markChatActivity}
    >
      <aside className={styles.sidebar}>
        <div className={styles.sidebarHeader}>
          <div className={styles.sidebarLogo}>B</div>
          <span className={styles.sidebarTitle}>BankBot</span>
        </div>

        <div className={styles.accountCard}>
          <p className={styles.accountLabel}>Account Balance</p>
          <p className={styles.accountBalance}>
            NRS {(userInfo?.balance ?? user.account_balance ?? user.balance ?? 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </p>
          <p className={styles.accountNumber}>
            {userInfo?.account_number || user.account_number || '-'}
          </p>
        </div>

        <div className={styles.navSection}>
          <button
            className={`${styles.navBtn} ${sidebarView === 'chat' ? styles.navBtnActive : ''}`}
            onClick={() => setSidebarView('chat')}
            type="button"
          >
            Chat
          </button>
          <button
            className={`${styles.navBtn} ${sidebarView === 'history' ? styles.navBtnActive : ''}`}
            onClick={() => {
              setSidebarView('history');
              loadChatHistory({
                preferredConversationId: activeConversationIdRef.current,
                keepCurrentIfMissing: true,
                syncMessages: false,
              });
            }}
            type="button"
          >
            Chat History
          </button>
        </div>

        <button
          className={styles.newChatBtn}
          disabled={loading}
          onClick={() => startNewChat('manual')}
          type="button"
        >
          + New Chat
        </button>

        {sidebarView === 'history' ? (
          <div className={styles.historySection}>
            <p className={styles.quickTitle}>Previous Chats</p>
            <div className={styles.historyList}>
              {historyLoading && <p className={styles.historyEmpty}>Loading chats by time...</p>}
              {!historyLoading && historySessions.length === 0 && (
                <p className={styles.historyEmpty}>No previous chats found.</p>
              )}
              {!historyLoading && historySessions.map((session) => (
                <button
                  key={session.conversation_id}
                  type="button"
                  className={`${styles.historyItem} ${activeConversationId === session.conversation_id && !isDraftConversation ? styles.historyItemActive : ''}`}
                  onClick={() => openSession(session)}
                >
                  <span className={styles.historyTimestamp}>{formatHistoryTimestamp(session.started_at)}</span>
                  <span className={styles.historyPreview}>{session.preview || 'Saved chat'}</span>
                  <span className={styles.historyMeta}>
                    {session.message_count} messages - Last activity {formatHistoryTimestamp(session.last_message_at)}
                  </span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className={styles.quickSection}>
            <p className={styles.quickTitle}>Quick Actions</p>
            {QUICK_ACTIONS.map((action) => (
              <button
                key={action.label}
                className={styles.quickBtn}
                onClick={() => {
                  if (loading) return;
                  setPendingQuick(action.label);
                  sendMessage(action.text);
                }}
                disabled={pendingQuick === action.label}
                type="button"
              >
                {action.label}
              </button>
            ))}
          </div>
        )}

        <div className={styles.sidebarFooter}>
          <p className={styles.sidebarNote}>Auto-starts a fresh chat after 15 minutes of inactivity.</p>
          <button
            className={styles.footerActionBtn}
            onClick={onOpenSettings}
            type="button"
          >
            Settings
          </button>
        </div>

        <button className={styles.logoutBtn} onClick={logout} type="button">
          Sign Out
        </button>
      </aside>

      <main className={styles.chat}>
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
              <span className={styles.sessionChip}>
                {isDraftConversation ? 'Fresh chat' : `Session: ${formatHistoryTimestamp(activeSession?.started_at || activeSession?.last_message_at)}`}
              </span>
              <span className={styles.idleChip}>Auto new chat after 15m idle</span>
              <span className={styles.welcomeUser}>
                User: {user.first_name || user.user_name || user.username}
              </span>
            </div>
          </div>
        </div>

        {isDraftConversation && (
          <div className={styles.newChatNotice}>
            Fresh chat ready. Open Chat History from the left sidebar to load older conversations by time.
          </div>
        )}

        <div className={styles.messages} ref={messagesRef}>
          {messages.map((message) => <Message key={message.id} msg={message} />)}
        </div>

        <div className={styles.inputBar}>
          <input
            ref={inputRef}
            className={styles.input}
            value={input}
            onChange={event => setInput(event.target.value)}
            onKeyDown={handleKey}
            placeholder="Type a message..."
            disabled={loading}
          />
          <button
            className={styles.sendBtn}
            onClick={() => sendMessage()}
            disabled={loading || !input.trim()}
            type="button"
          >
            {loading ? '...' : '>'}
          </button>
        </div>
      </main>
    </div>
  );
}

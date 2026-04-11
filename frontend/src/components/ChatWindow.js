import { useState, useEffect, useRef, useCallback, memo } from 'react';
import { chatAPI } from '../api';
import { useAuth } from '../AuthContext';
import { toast } from 'react-toastify';
import styles from './ChatWindow.module.css';

const BOT_NAME = 'BankBot';
const HISTORY_LIMIT = 20;
const CHAT_IDLE_TIMEOUT_MS = 15 * 60 * 1000;
const CHAT_IDLE_POLL_MS = 30 * 1000;
const MESSAGE_BOTTOM_THRESHOLD_PX = 80;
const INITIAL_PROGRESS_LABEL = 'Connecting to backend progress...';
const FALLBACK_PROGRESS_LABEL = 'Waiting for backend response...';
const SHOW_INTENT_BADGES = process.env.REACT_APP_SHOW_INTENT_BADGES !== 'false';

const QUICK_ACTIONS = [
  { label: '[Balance] Check Balance', text: 'What is my account balance?' },
  { label: '[Loan] Loan Info', text: 'I want to apply for a loan' },
  { label: '[Policy] View Policy', text: 'Show me the loan policy' },
  { label: '[History] Transaction History', text: 'Show my transaction history' },
  { label: '[Support] Support', text: 'I need customer support' },
];

function shortModelName(value) {
  if (!value) return 'unknown';
  const parts = String(value).split('/');
  return parts[parts.length - 1] || value;
}

function getUserDisplayName(user) {
  return user.first_name || user.user_name || user.username;
}

function getUserBalance(user) {
  return user?.balance ?? user?.account_balance ?? 0;
}

function normalizeUserInfo(userInfo) {
  return {
    ...userInfo,
    balance: getUserBalance(userInfo),
  };
}

function buildProgressStep(id, label, state = 'active') {
  return { id, label, state };
}

function buildPendingMessage(id) {
  return {
    id,
    sender: 'bot',
    text: INITIAL_PROGRESS_LABEL,
    time: formatClock(new Date()),
    intent: null,
    progressSteps: [buildProgressStep('connect', INITIAL_PROGRESS_LABEL)],
    status: 'pending',
    logId: null,
  };
}

function buildWaitingProgressPatch() {
  return {
    text: FALLBACK_PROGRESS_LABEL,
    progressSteps: [buildProgressStep('waiting', FALLBACK_PROGRESS_LABEL)],
  };
}

const Message = memo(function Message({ msg }) {
  const isBot = msg.sender === 'bot';
  const isPending = msg.status === 'pending';
  const shouldShowIntent = isBot && !isPending && SHOW_INTENT_BADGES && msg.intent;
  const progressSteps = Array.isArray(msg.progressSteps) ? msg.progressSteps : [];

  return (
    <div className={`${styles.messageRow} ${isBot ? styles.botRow : styles.userRow}`}>
      {isBot && <div className={styles.avatar}>B</div>}
      <div
        className={`${styles.bubble} ${isBot ? styles.botBubble : styles.userBubble} ${isPending ? styles.pendingBubble : ''}`}
      >
        {isPending ? (
          <div className={styles.pendingWrap}>
            <div className={styles.pendingIndicatorRow}>
              <span className={styles.pendingDots} aria-hidden="true">
                <span />
                <span />
                <span />
              </span>
              <span className={styles.pendingHeadline}>{msg.text}</span>
            </div>
            {progressSteps.length > 0 && (
              <div className={styles.progressStack}>
                {progressSteps.map((step) => (
                  <div
                    key={`${msg.id}-${step.id}`}
                    className={`${styles.progressStep} ${styles[`progressStep${step.state === 'error' ? 'Error' : step.state === 'done' ? 'Done' : 'Active'}`]}`}
                  >
                    <span className={styles.progressStepDot} />
                    <span className={styles.progressStepLabel}>{step.label}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className={styles.text}>{msg.text}</p>
        )}
        {shouldShowIntent && (
          <div className={styles.intentMeta}>
            <span className={styles.intentLabel}>Intent</span>
            <span className={styles.intentBadge}>{msg.intent}</span>
          </div>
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

function createRequestId() {
  if (typeof window !== 'undefined' && window.crypto?.randomUUID) {
    return `REQ-${window.crypto.randomUUID()}`;
  }

  return `REQ-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

function parseProgressPayload(raw, fallbackType) {
  try {
    const payload = JSON.parse(raw);
    return {
      type: fallbackType,
      step: String(payload.step || fallbackType),
      label: String(payload.label || 'Working on your request...'),
    };
  } catch {
    return {
      type: fallbackType,
      step: fallbackType,
      label: 'Working on your request...',
    };
  }
}

function advanceProgressSteps(existingSteps, event) {
  const steps = Array.isArray(existingSteps)
    ? existingSteps.map((step) => ({ ...step }))
    : [];
  const lastIndex = steps.length - 1;

  if (event.type === 'progress') {
    if (lastIndex >= 0 && steps[lastIndex].state === 'active') {
      steps[lastIndex].state = 'done';
    }
    steps.push({
      id: event.step || `step-${steps.length + 1}`,
      label: event.label,
      state: 'active',
    });
  } else if (event.type === 'complete') {
    if (lastIndex >= 0 && steps[lastIndex].state === 'active') {
      steps[lastIndex].state = 'done';
    }
    if (!steps.length || steps[steps.length - 1].label !== event.label) {
      steps.push({
        id: event.step || 'complete',
        label: event.label,
        state: 'done',
      });
    }
  } else if (event.type === 'failed') {
    if (lastIndex >= 0 && steps[lastIndex].state === 'active') {
      steps[lastIndex].state = 'error';
    }
    steps.push({
      id: event.step || `failed-${steps.length + 1}`,
      label: event.label,
      state: 'error',
    });
  }

  return steps.slice(-5);
}

function buildGreetingMessage(user, conversationId) {
  return {
    id: `${conversationId}-greeting`,
    sender: 'bot',
    text: `Hello ${getUserDisplayName(user)}! I'm BankBot, your personal banking assistant. How can I help you today?`,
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
    intent: message.intent ?? null,
    progressSteps: [],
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
  const progressSourceRef = useRef(null);

  const activeSession = historySessions.find((session) => session.conversation_id === activeConversationId) || null;
  const transferEntityStatus = systemStatus?.transfer_entities || null;
  const latestBotIntent = messages
    .slice()
    .reverse()
    .find((message) => message.sender === 'bot' && !message.status && message.intent)?.intent || null;
  const displayBalance = getUserBalance(userInfo || user);
  const displayAccountNumber = userInfo?.account_number || user.account_number || '-';
  const displayUserName = getUserDisplayName(user);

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

  const updateMessage = useCallback((id, patchOrUpdater) => {
    setMessages(prev => prev.map(message => (
      message.id === id
        ? {
          ...message,
          ...(typeof patchOrUpdater === 'function' ? patchOrUpdater(message) : patchOrUpdater),
        }
        : message
    )));
  }, []);

  const closeProgressStream = useCallback(() => {
    if (!progressSourceRef.current) return;
    progressSourceRef.current.close();
    progressSourceRef.current = null;
  }, []);

  useEffect(() => () => {
    closeProgressStream();
  }, [closeProgressStream]);

  const applyProgressEvent = useCallback((messageId, eventType, payload) => {
    updateMessage(messageId, (message) => {
      const progressSteps = advanceProgressSteps(message.progressSteps, { ...payload, type: eventType });
      const latestStep = progressSteps[progressSteps.length - 1];
      return {
        text: latestStep?.label || message.text,
        progressSteps,
      };
    });
  }, [updateMessage]);

  const openProgressStream = useCallback((requestId, messageId) => {
    if (typeof EventSource === 'undefined') {
      return Promise.resolve(false);
    }

    return new Promise((resolve, reject) => {
      closeProgressStream();

      const streamUrl = chatAPI.getProgressStreamUrl(requestId);
      const source = new EventSource(streamUrl);
      const disposeSource = () => {
        source.close();
        if (progressSourceRef.current === source) {
          progressSourceRef.current = null;
        }
      };
      let settled = false;

      const settle = (callback, value) => {
        if (settled) return;
        settled = true;
        window.clearTimeout(timeoutId);
        callback(value);
      };

      const timeoutId = window.setTimeout(() => {
        disposeSource();
        settle(reject, new Error('Progress stream timed out.'));
      }, 4000);

      source.onopen = () => {
        progressSourceRef.current = source;
        settle(resolve, true);
      };

      source.onerror = () => {
        if (!settled) {
          disposeSource();
          settle(reject, new Error('Progress stream unavailable.'));
        } else if (source.readyState === EventSource.CLOSED && progressSourceRef.current === source) {
          closeProgressStream();
        }
      };

      source.addEventListener('progress', (event) => {
        applyProgressEvent(messageId, 'progress', parseProgressPayload(event.data, 'progress'));
      });

      source.addEventListener('complete', (event) => {
        applyProgressEvent(messageId, 'complete', parseProgressPayload(event.data, 'complete'));
        if (progressSourceRef.current === source) {
          closeProgressStream();
        } else {
          disposeSource();
        }
      });

      source.addEventListener('failed', (event) => {
        applyProgressEvent(messageId, 'failed', parseProgressPayload(event.data, 'failed'));
        if (progressSourceRef.current === source) {
          closeProgressStream();
        } else {
          disposeSource();
        }
      });
    });
  }, [applyProgressEvent, closeProgressStream]);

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

    const nearBottom = element.scrollHeight - element.scrollTop - element.clientHeight < MESSAGE_BOTTOM_THRESHOLD_PX;
    if (!nearBottom) return;

    requestAnimationFrame(() => {
      element.scrollTop = element.scrollHeight;
    });
  }, [messages]);

  const refreshUserInfo = useCallback(async (syncBalance = false) => {
    try {
      const response = await chatAPI.getUser();
      const nextUserInfo = normalizeUserInfo(response.data);
      setUserInfo(nextUserInfo);
      if (syncBalance) {
        updateBalance(nextUserInfo.balance);
      }
      return nextUserInfo;
    } catch {
      return null;
    }
  }, [updateBalance]);

  const refreshSystemStatus = useCallback(async () => {
    try {
      const { data } = await chatAPI.getSystemStatus();
      setSystemStatus(data);
      return data;
    } catch {
      return null;
    }
  }, []);

  const applyBalanceUpdate = useCallback((balance) => {
    updateBalance(balance);
    setUserInfo(prev => (
      prev
        ? { ...prev, balance, account_balance: balance }
        : prev
    ));
  }, [updateBalance]);

  const handleChatResponse = useCallback(async (data) => {
    switch (data.intent) {
      case 'check_balance':
        if (data.data?.balance !== undefined) {
          applyBalanceUpdate(data.data.balance);
        }
        break;
      case 'send_money':
        if (data.data) {
          const accountSuffix = data.data.recipient_account_number
            ? ` (A/C: ${data.data.recipient_account_number})`
            : '';
          toast.success(`Sent NRS ${data.data.amount} to ${data.data.recipient}${accountSuffix}`);
          await refreshUserInfo(true);
        }
        break;
      case 'send_money_confirm':
      case 'pin_setup_required':
        toast.info(data.response);
        break;
      case 'support_ticket':
        if (data.data?.ticket_id) {
          toast.success(`Support ticket #${data.data.ticket_id} created.`);
        }
        break;
      default:
        break;
    }
  }, [applyBalanceUpdate, refreshUserInfo]);

  useEffect(() => {
    refreshUserInfo();
  }, [refreshUserInfo]);

  useEffect(() => {
    refreshSystemStatus();
  }, [refreshSystemStatus]);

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
    const requestId = createRequestId();
    addMessage(buildPendingMessage(pendingId));
    setLoading(true);

    try {
      try {
        await openProgressStream(requestId, pendingId);
      } catch {
        updateMessage(pendingId, buildWaitingProgressPatch());
      }

      const { data } = await chatAPI.sendMessage(trimmed, conversationId, requestId);

      updateMessage(pendingId, {
        text: data.response,
        intent: data.intent,
        progressSteps: [],
        status: null,
      });

      await handleChatResponse(data);

      await loadChatHistory({
        preferredConversationId: conversationId,
        keepCurrentIfMissing: true,
        syncMessages: false,
      });
      refreshSystemStatus();
    } catch (err) {
      const message = err.response?.data?.detail || 'Something went wrong. Please try again.';
      updateMessage(pendingId, {
        text: `Error: ${message}`,
        intent: 'error',
        progressSteps: [],
        status: null,
      });
      toast.error(message);
    } finally {
      closeProgressStream();
      setLoading(false);
      setPendingQuick(null);
      inputRef.current?.focus();
    }
  }, [addMessage, closeProgressStream, handleChatResponse, input, loadChatHistory, loading, markChatActivity, openProgressStream, refreshSystemStatus, updateMessage]);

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
            NRS {displayBalance.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
          </p>
          <p className={styles.accountNumber}>
            {displayAccountNumber}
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
              {transferEntityStatus && (
                <span
                  className={`${styles.statusChip} ${transferEntityStatus.working ? styles.statusChipOk : styles.statusChipWarn}`}
                  title={transferEntityStatus.detail}
                >
                  Transfer NLP: {transferEntityStatus.working ? shortModelName(transferEntityStatus.model_name) : transferEntityStatus.mode}
                </span>
              )}
              <span
                className={`${styles.intentChip} ${latestBotIntent ? styles.intentChipActive : styles.intentChipIdle}`}
                title={latestBotIntent ? `Latest detected intent: ${latestBotIntent}` : 'Intent will appear here after the next bot response.'}
              >
                Intent: {latestBotIntent || 'waiting'}
              </span>
              <span className={styles.sessionChip}>
                {isDraftConversation ? 'Fresh chat' : `Session: ${formatHistoryTimestamp(activeSession?.started_at || activeSession?.last_message_at)}`}
              </span>
              <span className={styles.idleChip}>Auto new chat after 15m idle</span>
              <span className={styles.welcomeUser}>
                User: {displayUserName}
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

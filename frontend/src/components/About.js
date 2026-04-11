import styles from './About.module.css';

const SUPPORTED_TASKS = [
  { label: 'Check account balance' },
  { label: 'Transfer money to others' },
  { label: 'Loan inquiries & info' },
  { label: 'View bank policies' },
  { label: 'Transaction history' },
  { label: 'Create support tickets' },
];

const USAGE_TIPS = [
  'Type naturally. BankBot understands plain English questions like "What is my balance?" or "Send 500 to John".',
  'Use the Quick Actions panel in Chat for common operations with one click.',
  'PIN verification is required for money transfers. Set up your PIN in Settings if you have not already.',
  'Your chat history is saved. Access past conversations from the sidebar in Chat.',
  'After 15 minutes of inactivity, a fresh chat session starts automatically.',
];

export default function About() {
  return (
    <div className={styles.page}>
      <div className={styles.header}>
        <h1>About BankBot</h1>
        <p>
          Your intelligent banking assistant powered by AI. Learn about what BankBot
          can do, how to use it, and how your data stays safe.
        </p>
      </div>

      <div className={styles.card}>
        <h2 className={styles.cardTitle}>What is BankBot?</h2>
        <p className={styles.cardText}>
          BankBot is an AI-powered conversational assistant designed for everyday
          banking tasks. Instead of navigating menus, you simply type your
          request in natural language and BankBot handles the rest, from checking
          your balance to sending money and creating support tickets.
        </p>
      </div>

      <div className={styles.card}>
        <h2 className={styles.cardTitle}>Supported Banking Tasks</h2>
        <p className={styles.cardText}>
          BankBot currently supports the following operations:
        </p>
        <div className={styles.taskList}>
          {SUPPORTED_TASKS.map((task) => (
            <div key={task.label} className={styles.taskItem}>
              <span>{task.label}</span>
            </div>
          ))}
        </div>
      </div>

      <div className={styles.card}>
        <h2 className={styles.cardTitle}>How to Use BankBot</h2>
        <ul className={styles.tipList}>
          {USAGE_TIPS.map((tip, index) => (
            <li key={index} className={styles.tipItem}>
              <span className={styles.tipBullet}>-</span>
              <span>{tip}</span>
            </li>
          ))}
        </ul>
      </div>

      <div className={styles.card}>
        <h2 className={styles.cardTitle}>Privacy & Security</h2>
        <p className={styles.cardText}>
          Your security is our top priority. Here is how BankBot keeps your data safe:
        </p>
        <div className={styles.privacyGrid}>
          <div className={styles.privacyItem}>
            <strong>PII Anonymization</strong>
            <span>
              Personal information is automatically detected and anonymized using
              Microsoft Presidio before being processed by the AI model.
            </span>
          </div>
          <div className={styles.privacyItem}>
            <strong>PIN Verification</strong>
            <span>
              Sensitive operations like money transfers require your 4-digit PIN.
              PINs are hashed and never stored in plain text.
            </span>
          </div>
          <div className={styles.privacyItem}>
            <strong>Session Tokens</strong>
            <span>
              Authentication uses secure JWT tokens stored in your browser session.
              Tokens expire and are never shared with third parties.
            </span>
          </div>
          <div className={styles.privacyItem}>
            <strong>Auto Session Reset</strong>
            <span>
              Chat sessions automatically reset after 15 minutes of inactivity to
              prevent unauthorized access to your conversations.
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

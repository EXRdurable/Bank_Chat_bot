import { useEffect, useMemo, useState } from 'react';
import { toast } from 'react-toastify';
import { adminAPI } from '../api';
import { useAuth } from '../AuthContext';
import styles from './Admin_dashboard.module.css';

const EMPTY_TICKET_FORM = {
  user_id: '',
  ticket_type: 'loan',
  status: 'open',
  description: '',
  logs_id: '',
  conversation_id: '',
  resolved_at: '',
};

const EMPTY_POLICY_FORM = {
  policy_type: '',
  policy_topic: '',
  policy_description: '',
};

const ADMIN_PAGES = [
  { id: 'overview', label: 'Dashboard' },
  { id: 'users', label: 'Users' },
  { id: 'tickets', label: 'Tickets' },
  { id: 'policies', label: 'Policies' },
];

function getApiErrorMessage(err, fallback) {
  const detail = err.response?.data?.detail;
  if (typeof detail === 'string' && detail.trim()) {
    return detail;
  }
  if (Array.isArray(detail) && detail.length > 0) {
    const message = detail
      .map((item) => item?.msg || item?.message)
      .filter(Boolean)
      .join(', ');
    if (message) {
      return message;
    }
  }
  return fallback;
}

function formatDateTime(value) {
  if (!value) {
    return '-';
  }
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }
  return date.toLocaleString([], {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

function formatCurrency(value) {
  return Number(value ?? 0).toLocaleString('en-IN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function getDefaultTicketForm(users, currentUserId) {
  return {
    ...EMPTY_TICKET_FORM,
    user_id: users[0]?.id || currentUserId || '',
  };
}

export default function AdminDashboard() {
  const { user, logout } = useAuth();
  const [activePage, setActivePage] = useState('overview');
  const [users, setUsers] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [policies, setPolicies] = useState([]);
  const [loading, setLoading] = useState(true);
  const [savingTicket, setSavingTicket] = useState(false);
  const [savingPolicy, setSavingPolicy] = useState(false);
  const [editingTicketId, setEditingTicketId] = useState(null);
  const [editingPolicySn, setEditingPolicySn] = useState(null);
  const [ticketForm, setTicketForm] = useState(() => getDefaultTicketForm([], user.id));
  const [policyForm, setPolicyForm] = useState(EMPTY_POLICY_FORM);

  const loadDashboardData = async () => {
    setLoading(true);
    try {
      const [usersResponse, ticketsResponse, policiesResponse] = await Promise.all([
        adminAPI.getUsers(),
        adminAPI.getTickets(),
        adminAPI.getPolicies(),
      ]);
      const nextUsers = usersResponse.data || [];
      setUsers(nextUsers);
      setTickets(ticketsResponse.data || []);
      setPolicies(policiesResponse.data || []);
      setTicketForm((current) => (
        current.user_id ? current : getDefaultTicketForm(nextUsers, user.id)
      ));
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to load admin dashboard data.'));
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadDashboardData();
  }, []);

  const dashboardStats = useMemo(() => {
    const configuredPins = users.filter((item) => item.has_pin).length;
    const totalBalance = users.reduce((sum, item) => (
      sum + Number(item.balance ?? item.account_balance ?? 0)
    ), 0);
    const openTickets = tickets.filter((item) => item.status !== 'resolved').length;

    return {
      totalUsers: users.length,
      configuredPins,
      totalPolicies: policies.length,
      openTickets,
      totalBalance,
    };
  }, [users, tickets, policies]);

  const pageMeta = useMemo(() => ({
    overview: {
      title: 'Admin Dashboard',
      subtitle: 'Admin access is limited to dashboard management pages only.',
    },
    users: {
      title: 'Users Table',
      subtitle: 'Review customer records and remove accounts from the system.',
    },
    tickets: {
      title: 'Support Tickets',
      subtitle: 'Create, update, and resolve support tickets on a dedicated page.',
    },
    policies: {
      title: 'Bank Policies',
      subtitle: 'Maintain policy records from a separate admin management page.',
    },
  }), []);

  const resetTicketForm = () => {
    setTicketForm(getDefaultTicketForm(users, user.id));
    setEditingTicketId(null);
  };

  const resetPolicyForm = () => {
    setPolicyForm(EMPTY_POLICY_FORM);
    setEditingPolicySn(null);
  };

  const handleTicketSubmit = async (event) => {
    event.preventDefault();
    setSavingTicket(true);
    try {
      if (editingTicketId) {
        await adminAPI.updateTicket(editingTicketId, ticketForm);
        toast.success(`Ticket #${editingTicketId} updated.`);
      } else {
        await adminAPI.createTicket(ticketForm);
        toast.success('Ticket created successfully.');
      }
      resetTicketForm();
      await loadDashboardData();
      setActivePage('tickets');
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Ticket action failed.'));
    } finally {
      setSavingTicket(false);
    }
  };

  const handlePolicySubmit = async (event) => {
    event.preventDefault();
    setSavingPolicy(true);
    try {
      if (editingPolicySn) {
        await adminAPI.updatePolicy(editingPolicySn, policyForm);
        toast.success(`Policy #${editingPolicySn} updated.`);
      } else {
        await adminAPI.createPolicy(policyForm);
        toast.success('Policy created successfully.');
      }
      resetPolicyForm();
      await loadDashboardData();
      setActivePage('policies');
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Policy action failed.'));
    } finally {
      setSavingPolicy(false);
    }
  };

  const handleDeleteUser = async (userId, username) => {
    const confirmed = window.confirm(`Remove user "${username}"?`);
    if (!confirmed) {
      return;
    }
    try {
      await adminAPI.deleteUser(userId);
      toast.success(`User "${username}" removed.`);
      if (Number(userId) === Number(user.id)) {
        logout();
        return;
      }
      await loadDashboardData();
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to remove user.'));
    }
  };

  const handleDeleteTicket = async (ticketId) => {
    const confirmed = window.confirm(`Delete ticket #${ticketId}?`);
    if (!confirmed) {
      return;
    }
    try {
      await adminAPI.deleteTicket(ticketId);
      toast.success(`Ticket #${ticketId} deleted.`);
      if (Number(editingTicketId) === Number(ticketId)) {
        resetTicketForm();
      }
      await loadDashboardData();
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to delete ticket.'));
    }
  };

  const handleDeletePolicy = async (sn) => {
    const confirmed = window.confirm(`Delete policy #${sn}?`);
    if (!confirmed) {
      return;
    }
    try {
      await adminAPI.deletePolicy(sn);
      toast.success(`Policy #${sn} deleted.`);
      if (Number(editingPolicySn) === Number(sn)) {
        resetPolicyForm();
      }
      await loadDashboardData();
    } catch (err) {
      toast.error(getApiErrorMessage(err, 'Failed to delete policy.'));
    }
  };

  const startTicketEdit = (ticket) => {
    setEditingTicketId(ticket.ticket_id);
    setTicketForm({
      user_id: ticket.user_id,
      ticket_type: ticket.ticket_type || 'loan',
      status: ticket.status || 'open',
      description: ticket.description || '',
      logs_id: ticket.logs_id || '',
      conversation_id: ticket.conversation_id || '',
      resolved_at: ticket.resolved_at || '',
    });
    setActivePage('tickets');
  };

  const startPolicyEdit = (policy) => {
    setEditingPolicySn(policy.sn);
    setPolicyForm({
      policy_type: policy.policy_type || '',
      policy_topic: policy.policy_topic || '',
      policy_description: policy.policy_description || '',
    });
    setActivePage('policies');
  };

  const renderOverviewPage = () => (
    <section className={styles.pageStack}>
      <section className={styles.statsGrid}>
        <article className={styles.statCard}>
          <p className={styles.statLabel}>Application Mode</p>
          <p className={styles.statValue}>Remote API</p>
          <p className={styles.statMeta}>Current frontend data source</p>
        </article>

        <article className={styles.statCard}>
          <p className={styles.statLabel}>Users</p>
          <p className={styles.statValue}>{loading ? '...' : dashboardStats.totalUsers}</p>
          <p className={styles.statMeta}>Admin can remove users only</p>
        </article>

        <article className={styles.statCard}>
          <p className={styles.statLabel}>Open Tickets</p>
          <p className={styles.statValue}>{loading ? '...' : dashboardStats.openTickets}</p>
          <p className={styles.statMeta}>Open or in-progress issues</p>
        </article>

        <article className={styles.statCard}>
          <p className={styles.statLabel}>Policies</p>
          <p className={styles.statValue}>{loading ? '...' : dashboardStats.totalPolicies}</p>
          <p className={styles.statMeta}>Editable policy records</p>
        </article>
      </section>

      <section className={styles.pageGrid}>
        <article className={styles.panel}>
          <div className={styles.sectionHeader}>
            <div>
              <h2 className={styles.panelTitle}>Admin Sections</h2>
              <p className={styles.sectionText}>
                Each table now opens as its own admin page instead of one long combined dashboard.
              </p>
            </div>
          </div>
          <div className={styles.shortcuts}>
            <button className={styles.pageCard} type="button" onClick={() => setActivePage('users')}>
              <span className={styles.pageCardLabel}>Users</span>
              <strong>{loading ? '...' : dashboardStats.totalUsers}</strong>
              <p>Open the user records page.</p>
            </button>
            <button className={styles.pageCard} type="button" onClick={() => setActivePage('tickets')}>
              <span className={styles.pageCardLabel}>Tickets</span>
              <strong>{loading ? '...' : dashboardStats.openTickets}</strong>
              <p>Manage support tickets in a separate page.</p>
            </button>
            <button className={styles.pageCard} type="button" onClick={() => setActivePage('policies')}>
              <span className={styles.pageCardLabel}>Policies</span>
              <strong>{loading ? '...' : dashboardStats.totalPolicies}</strong>
              <p>Edit and create bank policies on their own page.</p>
            </button>
          </div>
        </article>

        <article className={styles.panel}>
          <div className={styles.sectionHeader}>
            <div>
              <h2 className={styles.panelTitle}>Admin Snapshot</h2>
              <p className={styles.sectionText}>
                Quick summary of the current data loaded into the dashboard.
              </p>
            </div>
          </div>
          <div className={styles.miniStatsColumn}>
            <div className={styles.snapshotRow}>
              <span>Total Balance</span>
              <strong>NRS {formatCurrency(dashboardStats.totalBalance)}</strong>
            </div>
            <div className={styles.snapshotRow}>
              <span>Configured PINs</span>
              <strong>{loading ? '...' : dashboardStats.configuredPins}</strong>
            </div>
            <div className={styles.snapshotRow}>
              <span>Admin View</span>
              <strong>Live API mode</strong>
            </div>
          </div>
        </article>
      </section>
    </section>
  );

  const renderUsersPage = () => (
    <article className={styles.panel}>
      <div className={styles.sectionHeader}>
        <div>
          <h2 className={styles.panelTitle}>Users Table</h2>
          <p className={styles.sectionText}>
            Remove users from the system.
          </p>
        </div>
        <div className={styles.miniStats}>
          <span className={styles.metric}>Users: {dashboardStats.totalUsers}</span>
          <span className={styles.metric}>PINs: {dashboardStats.configuredPins}</span>
          <span className={styles.metric}>Balance: NRS {formatCurrency(dashboardStats.totalBalance)}</span>
        </div>
      </div>

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>ID</th>
              <th>Username</th>
              <th>Full Name</th>
              <th>Email</th>
              <th>Phone</th>
              <th>Account Number</th>
              <th>Balance</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {!loading && users.length === 0 && (
              <tr>
                <td colSpan="8" className={styles.emptyCell}>No users found.</td>
              </tr>
            )}
            {users.map((item) => (
              <tr key={item.id}>
                <td>{item.id}</td>
                <td>{item.user_name || item.username}</td>
                <td>{[item.first_name, item.last_name].filter(Boolean).join(' ') || '-'}</td>
                <td>{item.email || '-'}</td>
                <td>{item.phone || '-'}</td>
                <td>{item.account_number || '-'}</td>
                <td>NRS {formatCurrency(item.balance ?? item.account_balance ?? 0)}</td>
                <td>
                  <button
                    className={styles.dangerBtn}
                    type="button"
                    onClick={() => handleDeleteUser(item.id, item.user_name || item.username)}
                  >
                    Remove
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );

  const renderTicketsPage = () => (
    <article className={styles.panel}>
      <div className={styles.sectionHeader}>
        <div>
          <h2 className={styles.panelTitle}>Support Tickets Table</h2>
          <p className={styles.sectionText}>
            Full CRUD for `Support_tickets` with dedicated create and edit controls on this page.
          </p>
        </div>
      </div>

      <form className={styles.formCard} onSubmit={handleTicketSubmit}>
        <div className={styles.formGrid}>
          <div className={styles.formGroup}>
            <label>User ID</label>
            <select
              value={ticketForm.user_id}
              onChange={(event) => setTicketForm({ ...ticketForm, user_id: event.target.value })}
              required
            >
              {users.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.id} - {item.user_name || item.username}
                </option>
              ))}
            </select>
          </div>

          <div className={styles.formGroup}>
            <label>Ticket Type</label>
            <input
              value={ticketForm.ticket_type}
              onChange={(event) => setTicketForm({ ...ticketForm, ticket_type: event.target.value })}
              placeholder="loan"
              required
            />
          </div>

          <div className={styles.formGroup}>
            <label>Status</label>
            <select
              value={ticketForm.status}
              onChange={(event) => setTicketForm({ ...ticketForm, status: event.target.value })}
              required
            >
              <option value="open">open</option>
              <option value="in_progress">in_progress</option>
              <option value="resolved">resolved</option>
            </select>
          </div>

          <div className={styles.formGroup}>
            <label>Logs ID</label>
            <input
              value={ticketForm.logs_id}
              onChange={(event) => setTicketForm({ ...ticketForm, logs_id: event.target.value })}
              placeholder="LOG-2005"
            />
          </div>

          <div className={styles.formGroup}>
            <label>Conversation ID</label>
            <input
              value={ticketForm.conversation_id}
              onChange={(event) => setTicketForm({ ...ticketForm, conversation_id: event.target.value })}
              placeholder="CHAT-..."
            />
          </div>
        </div>

        <div className={styles.formGroup}>
          <label>Description</label>
          <textarea
            value={ticketForm.description}
            onChange={(event) => setTicketForm({ ...ticketForm, description: event.target.value })}
            placeholder="Describe the issue"
            rows="4"
            required
          />
        </div>

        <div className={styles.formActions}>
          <button className={styles.primaryBtn} type="submit" disabled={savingTicket || users.length === 0}>
            {savingTicket ? 'Saving...' : editingTicketId ? `Update Ticket #${editingTicketId}` : 'Create Ticket'}
          </button>
          {editingTicketId && (
            <button className={styles.secondaryBtn} type="button" onClick={resetTicketForm}>
              Cancel Edit
            </button>
          )}
        </div>
      </form>

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>Ticket ID</th>
              <th>User ID</th>
              <th>Type</th>
              <th>Status</th>
              <th>Description</th>
              <th>Logs ID</th>
              <th>Conversation ID</th>
              <th>Created At</th>
              <th>Updated At</th>
              <th>Resolved At</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {!loading && tickets.length === 0 && (
              <tr>
                <td colSpan="11" className={styles.emptyCell}>No tickets found.</td>
              </tr>
            )}
            {tickets.map((item) => (
              <tr key={item.ticket_id}>
                <td>{item.ticket_id}</td>
                <td>{item.user_id}</td>
                <td>{item.ticket_type}</td>
                <td>
                  <span className={`${styles.statusBadge} ${styles[`status_${item.status}`] || ''}`}>
                    {item.status}
                  </span>
                </td>
                <td className={styles.longCell}>{item.description || '-'}</td>
                <td>{item.logs_id || '-'}</td>
                <td>{item.conversation_id || '-'}</td>
                <td>{formatDateTime(item.created_at)}</td>
                <td>{formatDateTime(item.updated_at)}</td>
                <td>{formatDateTime(item.resolved_at)}</td>
                <td>
                  <div className={styles.actionGroup}>
                    <button className={styles.secondaryBtn} type="button" onClick={() => startTicketEdit(item)}>
                      Edit
                    </button>
                    <button className={styles.dangerBtn} type="button" onClick={() => handleDeleteTicket(item.ticket_id)}>
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );

  const renderPoliciesPage = () => (
    <article className={styles.panel}>
      <div className={styles.sectionHeader}>
        <div>
          <h2 className={styles.panelTitle}>Bank Policies Table</h2>
          <p className={styles.sectionText}>
            Full CRUD for `Bank_Policies` on a separate page instead of sharing the main dashboard view.
          </p>
        </div>
      </div>

      <form className={styles.formCard} onSubmit={handlePolicySubmit}>
        <div className={styles.formGrid}>
          <div className={styles.formGroup}>
            <label>Policy Type</label>
            <input
              value={policyForm.policy_type}
              onChange={(event) => setPolicyForm({ ...policyForm, policy_type: event.target.value })}
              placeholder="loan_policy"
              required
            />
          </div>

          <div className={styles.formGroup}>
            <label>Policy Topic</label>
            <input
              value={policyForm.policy_topic}
              onChange={(event) => setPolicyForm({ ...policyForm, policy_topic: event.target.value })}
              placeholder="interest_rate"
              required
            />
          </div>
        </div>

        <div className={styles.formGroup}>
          <label>Policy Description</label>
          <textarea
            value={policyForm.policy_description}
            onChange={(event) => setPolicyForm({ ...policyForm, policy_description: event.target.value })}
            placeholder="Full explanation of the policy"
            rows="4"
            required
          />
        </div>

        <div className={styles.formActions}>
          <button className={styles.primaryBtn} type="submit" disabled={savingPolicy}>
            {savingPolicy ? 'Saving...' : editingPolicySn ? `Update Policy #${editingPolicySn}` : 'Create Policy'}
          </button>
          {editingPolicySn && (
            <button className={styles.secondaryBtn} type="button" onClick={resetPolicyForm}>
              Cancel Edit
            </button>
          )}
        </div>
      </form>

      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th>SN</th>
              <th>Policy Type</th>
              <th>Policy Topic</th>
              <th>Description</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {!loading && policies.length === 0 && (
              <tr>
                <td colSpan="5" className={styles.emptyCell}>No policies found.</td>
              </tr>
            )}
            {policies.map((item) => (
              <tr key={item.sn}>
                <td>{item.sn}</td>
                <td>{item.policy_type}</td>
                <td>{item.policy_topic}</td>
                <td className={styles.longCell}>{item.policy_description}</td>
                <td>
                  <div className={styles.actionGroup}>
                    <button className={styles.secondaryBtn} type="button" onClick={() => startPolicyEdit(item)}>
                      Edit
                    </button>
                    <button className={styles.dangerBtn} type="button" onClick={() => handleDeletePolicy(item.sn)}>
                      Delete
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );

  const renderActivePage = () => {
    switch (activePage) {
      case 'users':
        return renderUsersPage();
      case 'tickets':
        return renderTicketsPage();
      case 'policies':
        return renderPoliciesPage();
      default:
        return renderOverviewPage();
    }
  };

  return (
    <div className={styles.shell}>
      <aside className={styles.sidebar}>
        <div className={styles.brand}>
          <div className={styles.logo}>B</div>
          <div>
            <p className={styles.brandTitle}>BankBot</p>
            <p className={styles.brandSubtitle}>Admin Dashboard</p>
          </div>
        </div>

        <div className={styles.navGroup}>
          {ADMIN_PAGES.map((item) => (
            <button
              key={item.id}
              className={`${styles.navBtn} ${activePage === item.id ? styles.navBtnActive : ''}`}
              type="button"
              onClick={() => setActivePage(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className={styles.metaCard}>
          <p className={styles.metaLabel}>Viewing As</p>
          <p className={styles.metaValue}>
            {user.first_name || user.user_name || user.username}
          </p>
          <p className={styles.metaSubvalue}>
            Connected to remote API
          </p>
        </div>

        <button className={styles.logoutBtn} type="button" onClick={logout}>
          Sign Out
        </button>
      </aside>

      <main className={styles.content}>
        <header className={styles.header}>
          <div>
            <h1 className={styles.title}>{pageMeta[activePage].title}</h1>
            <p className={styles.subtitle}>{pageMeta[activePage].subtitle}</p>
          </div>
        </header>

        {renderActivePage()}
      </main>
    </div>
  );
}

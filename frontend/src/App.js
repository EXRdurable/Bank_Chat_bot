import { ToastContainer } from 'react-toastify';
import { useEffect, useState } from 'react';
import 'react-toastify/dist/ReactToastify.css';
import { AuthProvider, useAuth } from './AuthContext';
import Login from './components/Login';
import ChatWindow from './components/ChatWindow';
import Settings from './components/Settings';
import AdminDashboard from './components/Admin_dashboard';

function AppContent() {
  const { user } = useAuth();
  const [page, setPage] = useState('chat');

  useEffect(() => {
    if (!user) {
      setPage('chat');
    }
  }, [user]);

  if (!user) {
    return <Login />;
  }

  if (user.role === 'admin') {
    return <AdminDashboard />;
  }

  return page === 'settings'
    ? <Settings onBack={() => setPage('chat')} />
    : <ChatWindow onOpenSettings={() => setPage('settings')} />;
}

export default function App() {
  return (
    <AuthProvider>
      <AppContent />
      <ToastContainer
        position="top-right"
        autoClose={3500}
        hideProgressBar={false}
        newestOnTop
        closeOnClick
        pauseOnHover
        theme="light"
        style={{ fontSize: '14px' }}
      />
    </AuthProvider>
  );
}

import { ToastContainer } from 'react-toastify';
import { useEffect, useState } from 'react';
import 'react-toastify/dist/ReactToastify.css';
import { AuthProvider, useAuth } from './AuthContext';
import Login from './components/Login';
import ChatWindow from './components/ChatWindow';
import Settings from './components/Settings';
import AdminDashboard from './components/Admin_dashboard';
import UserLayout from './components/UserLayout';
import Home from './components/Home';
import About from './components/About';

function AppContent() {
  const { user } = useAuth();
  const [page, setPage] = useState('home');

  useEffect(() => {
    if (!user) {
      setPage('home');
    }
  }, [user]);

  if (!user) {
    return <Login />;
  }

  if (user.role === 'admin') {
    return <AdminDashboard />;
  }

  const renderPage = () => {
    switch (page) {
      case 'chat':
        return <ChatWindow />;
      case 'about':
        return <About />;
      case 'settings':
        return <Settings />;
      default:
        return <Home onNavigate={setPage} />;
    }
  };

  return (
    <UserLayout activePage={page} onNavigate={setPage}>
      {renderPage()}
    </UserLayout>
  );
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

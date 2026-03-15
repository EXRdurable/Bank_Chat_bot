import { ToastContainer } from 'react-toastify';
import 'react-toastify/dist/ReactToastify.css';
import { AuthProvider, useAuth } from './AuthContext';
import Login from './components/Login';
import ChatWindow from './components/ChatWindow';

function AppContent() {
  // Switch between auth and chat views using the shared auth context.
  const { user } = useAuth();
  return user ? <ChatWindow /> : <Login />;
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

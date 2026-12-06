import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AppProvider } from './context/AppContext';
import { useApp } from './context/useApp';
import { AppShell } from './components/AppShell';

// Import Pages
import { Login } from './pages/Login';
import { Dashboard } from './pages/Dashboard';
import { Classes } from './pages/Classes';
import { Enrollment } from './pages/Enrollment';
import { LiveAttendance } from './pages/LiveAttendance';
import { Events } from './pages/Events';
import { Reports } from './pages/Reports';
import { Settings } from './pages/Settings';
import { StudentPortal } from './pages/StudentPortal';
import { Leaves } from './pages/Leaves';

const getActiveUser = (user: { role?: string } | null) => {
  if (user) return user;
  const savedUser = localStorage.getItem('user');
  if (!savedUser) return null;
  try {
    return JSON.parse(savedUser) as { role?: string };
  } catch {
    return null;
  }
};

// Route guard requiring authentication
const PrivateRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { token } = useApp();
  const savedToken = localStorage.getItem('token');
  
  if (!token && !savedToken) {
    return <Navigate to="/login" replace />;
  }
  
  return <>{children}</>;
};

// Route guard restricting access to Admin users only
const AdminRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);
  
  if (!activeUser || activeUser.role !== 'admin') {
    return <Navigate to={activeUser?.role === 'student' ? '/student' : '/dashboard'} replace />;
  }
  
  return <>{children}</>;
};

// Route guard restricting access to Staff (Admin / Teacher) users
const StaffRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);

  if (activeUser?.role === 'student') {
    return <Navigate to="/student" replace />;
  }

  return <>{children}</>;
};

// Route guard restricting access to Student users only
const StudentRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);

  if (activeUser?.role !== 'student') {
    return <Navigate to="/dashboard" replace />;
  }

  return <>{children}</>;
};

const RoleHomeRedirect: React.FC = () => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);
  return <Navigate to={activeUser?.role === 'student' ? '/student' : '/dashboard'} replace />;
};

export const AppContent: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        {/* Public login route */}
        <Route path="/login" element={<Login />} />

        {/* Protected application routes wrapped with AppShell and PrivateRoute */}
        <Route
          path="/"
          element={
            <PrivateRoute>
              <AppShell />
            </PrivateRoute>
          }
        >
          <Route index element={<RoleHomeRedirect />} />
          <Route path="student" element={<StudentRoute><StudentPortal /></StudentRoute>} />
          <Route path="dashboard" element={<StaffRoute><Dashboard /></StaffRoute>} />
          <Route path="classes" element={<StaffRoute><Classes /></StaffRoute>} />
          <Route path="enrollment" element={<StaffRoute><Enrollment /></StaffRoute>} />
          <Route path="live" element={<StaffRoute><LiveAttendance /></StaffRoute>} />
          <Route path="events" element={<StaffRoute><Events /></StaffRoute>} />
          <Route path="reports" element={<StaffRoute><Reports /></StaffRoute>} />
          <Route path="leaves" element={<StaffRoute><Leaves /></StaffRoute>} />
          <Route path="settings" element={
            <AdminRoute>
              <Settings />
            </AdminRoute>
          } />
          
          {/* Fallback route */}
          <Route path="*" element={<RoleHomeRedirect />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
};

function App() {
  return (
    <AppProvider>
      <AppContent />
    </AppProvider>
  );
}

export default App;

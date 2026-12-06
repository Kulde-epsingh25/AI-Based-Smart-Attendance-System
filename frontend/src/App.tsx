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
import { HodDashboard } from './pages/HodDashboard';
import { Institution } from './pages/Institution';
import { Timetable } from './pages/Timetable';
import { Corrections } from './pages/Corrections';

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

// Route guard restricting access to Admin or HOD users
const AdminOrHodRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);
  if (!activeUser || (activeUser.role !== 'admin' && activeUser.role !== 'hod')) {
    return <Navigate to={activeUser?.role === 'student' ? '/student' : '/dashboard'} replace />;
  }
  return <>{children}</>;
};

// Route guard restricting access to Teacher or HOD users (operational camera / face enrollment)
const TeacherOrHodRoute: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);
  if (!activeUser || activeUser.role === 'student') {
    return <Navigate to="/student" replace />;
  }
  if (activeUser.role === 'admin') {
    return <Navigate to="/dashboard" replace />;
  }
  return <>{children}</>;
};

// Route guard restricting access to Staff (Admin / HOD / Teacher) users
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
    return <Navigate to={activeUser?.role === 'hod' ? '/hod' : '/dashboard'} replace />;
  }

  return <>{children}</>;
};

const RoleHomeRedirect: React.FC = () => {
  const { user } = useApp();
  const activeUser = getActiveUser(user);
  if (activeUser?.role === 'student') return <Navigate to="/student" replace />;
  if (activeUser?.role === 'hod') return <Navigate to="/hod" replace />;
  return <Navigate to="/dashboard" replace />;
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
          <Route path="hod" element={<AdminOrHodRoute><HodDashboard /></AdminOrHodRoute>} />
          <Route path="institution" element={<AdminOrHodRoute><Institution /></AdminOrHodRoute>} />
          <Route path="dashboard" element={<StaffRoute><Dashboard /></StaffRoute>} />
          <Route path="classes" element={<StaffRoute><Classes /></StaffRoute>} />
          <Route path="timetable" element={<StaffRoute><Timetable /></StaffRoute>} />
          <Route path="corrections" element={<StaffRoute><Corrections /></StaffRoute>} />
          <Route path="enrollment" element={<TeacherOrHodRoute><Enrollment /></TeacherOrHodRoute>} />
          <Route path="live" element={<TeacherOrHodRoute><LiveAttendance /></TeacherOrHodRoute>} />
          <Route path="events" element={<StaffRoute><Events /></StaffRoute>} />
          <Route path="reports" element={<StaffRoute><Reports /></StaffRoute>} />
          <Route path="leaves" element={<StaffRoute><Leaves /></StaffRoute>} />
          <Route path="settings" element={
            <AdminOrHodRoute>
              <Settings />
            </AdminOrHodRoute>
          } />
          
          {/* Fallback route */}
          <Route path="*" element={<RoleHomeRedirect />} />
        </Route>
      </Routes>
    </BrowserRouter>
  );
};

class PageErrorBoundary extends React.Component<
  { children: React.ReactNode },
  { error: Error | null }
> {
  constructor(props: { children: React.ReactNode }) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <div className="zuzo-card" style={{ margin: '2rem', backgroundColor: 'var(--danger-bg)', color: 'var(--danger)' }}>
          <h2 className="zuzo-card-title">Something went wrong on this page</h2>
          <p style={{ fontSize: '0.9rem' }}>{this.state.error.message}</p>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => this.setState({ error: null })}
          >
            Retry
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

function App() {
  return (
    <PageErrorBoundary>
      <AppProvider>
        <AppContent />
      </AppProvider>
    </PageErrorBoundary>
  );
}

export default App;

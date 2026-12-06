import React from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useApp } from '../context/useApp';
import { LogOut, LayoutDashboard, CalendarRange, UserCheck, Play, History, FileSpreadsheet, Settings as SettingsIcon, BookOpen, FileCheck2 } from 'lucide-react';

export const AppShell: React.FC = () => {
  const { user, logout, classes, selectedClassId, setSelectedClassId } = useApp();
  const navigate = useNavigate();
  const isStudent = user?.role === 'student';

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="app-shell">
      {/* Left sidebar */}
      <aside className="app-sidebar">
        <Link to={isStudent ? '/student' : '/dashboard'} className="brand">
          <span className="brand-mark">✣</span> <span>Smart Attendance</span>
        </Link>

        {/* Main navigation */}
        <nav className="main-nav">
          {isStudent ? (
            <NavLink to="/student" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
              <BookOpen size={18} />
              <span>My Attendance</span>
            </NavLink>
          ) : (
            <>
              <NavLink to="/dashboard" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <LayoutDashboard size={18} />
                <span>Dashboard</span>
              </NavLink>
              <NavLink to="/classes" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <CalendarRange size={18} />
                <span>Classes & Roster</span>
              </NavLink>
              <NavLink to="/enrollment" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <UserCheck size={18} />
                <span>Face Enrollment</span>
              </NavLink>
              <NavLink to="/live" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <Play size={18} />
                <span>Live Attendance</span>
              </NavLink>
              <NavLink to="/events" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <History size={18} />
                <span>Recognition Logs</span>
              </NavLink>
              <NavLink to="/reports" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <FileSpreadsheet size={18} />
                <span>Reports</span>
              </NavLink>
              <NavLink to="/leaves" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <FileCheck2 size={18} />
                <span>Leave Requests</span>
              </NavLink>
              {user?.role === 'admin' && (
                <NavLink to="/settings" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                  <SettingsIcon size={18} />
                  <span>Settings</span>
                </NavLink>
              )}
            </>
          )}
        </nav>

        {/* Sidebar footer with current user & sign out */}
        <div className="sidebar-footer" style={{ borderTop: '1px solid var(--border)', paddingTop: '1.25rem', marginTop: 'auto' }}>
          {user && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              <div>
                <div style={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                  {user.full_name || user.username}
                </div>
                <div style={{ fontSize: '0.7rem', color: 'var(--text-muted)', textTransform: 'uppercase', fontWeight: 600, letterSpacing: '0.05em' }}>
                  {isStudent && user.mssv ? `STUDENT · ${user.mssv}` : user.role}
                </div>
              </div>
              <button 
                onClick={handleLogout} 
                className="btn btn-danger" 
                style={{ width: '100%', height: '38px', fontSize: '0.85rem', padding: '0 0.75rem', gap: '0.35rem' }} 
                title="Sign out"
              >
                <LogOut size={14} />
                Sign Out
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main area */}
      <div className="app-main-area">
        {/* Top header */}
        <header className="app-header">
          {/* Breadcrumb */}
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <span style={{ fontSize: '0.85rem', fontWeight: 500, color: 'var(--text-muted)' }}>Portal</span>
            <span style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>/</span>
            <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-primary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
              {user?.role} Portal
            </span>
          </div>

          {/* Header Right: Global class selector (staff only) */}
          {!isStudent && (
            <div className="header-right">
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <span style={{ fontSize: '0.8rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Class:</span>
                <select
                  value={selectedClassId || ''}
                  onChange={(e) => setSelectedClassId(e.target.value ? Number(e.target.value) : null)}
                  className="form-input"
                  style={{ width: '220px', height: '36px', fontSize: '0.85rem', padding: '0 0.5rem' }}
                >
                  <option value="">-- Select a class --</option>
                  {classes.map((cls) => (
                    <option key={cls.id} value={cls.id}>
                      {cls.class_name}
                    </option>
                  ))}
                </select>
              </div>
            </div>
          )}
        </header>

        {/* Page content */}
        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

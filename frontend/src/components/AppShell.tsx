import React, { useCallback, useEffect, useState } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { useApp } from '../context/useApp';
import {
  LogOut,
  LayoutDashboard,
  CalendarRange,
  UserCheck,
  Play,
  History,
  FileSpreadsheet,
  Settings as SettingsIcon,
  BookOpen,
  FileCheck2,
  Building2,
  CalendarClock,
  ShieldCheck,
  Bell,
  CheckCheck,
} from 'lucide-react';

interface NotificationItem {
  id: number;
  title: string;
  message: string;
  category: string;
  link_path?: string | null;
  is_read: boolean;
  created_at: string;
}

export const AppShell: React.FC = () => {
  const { user, logout, classes, selectedClassId, setSelectedClassId, fetchWithAuth } = useApp();
  const navigate = useNavigate();
  const role = user?.role || 'teacher';
  const isStudent = role === 'student';
  const isAdmin = role === 'admin';
  const isHod = role === 'hod';

  const [notifOpen, setNotifOpen] = useState(false);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);

  const loadNotifications = useCallback(async () => {
    if (!user) return;
    try {
      const data = await fetchWithAuth<{ notifications: NotificationItem[]; unread_count: number }>('/api/notifications?limit=15');
      setNotifications(data.notifications || []);
      setUnreadCount(data.unread_count || 0);
    } catch {
      // Non-blocking notification fetch
    }
  }, [user, fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      if (!user || !active) return;
      await loadNotifications();
    };
    void init();
    const timer = window.setInterval(() => {
      if (active && user) void loadNotifications();
    }, 30000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [user, loadNotifications]);

  const markAllRead = async () => {
    try {
      await fetchWithAuth('/api/notifications/read', { method: 'POST', body: JSON.stringify({}) });
      await loadNotifications();
    } catch {
      // Ignore
    }
  };

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  const homePath = isStudent ? '/student' : isHod ? '/hod' : '/dashboard';
  const roleDisplay = isStudent && user?.mssv
    ? `STUDENT · ${user.mssv}`
    : isHod
      ? `HOD${user?.department_names?.length ? ` · ${user.department_names.join(', ')}` : ''}`
      : role === 'admin'
        ? 'SUPER ADMIN'
        : role.toUpperCase();

  return (
    <div className="app-shell">
      {/* Left sidebar */}
      <aside className="app-sidebar">
        <Link to={homePath} className="brand">
          <span className="brand-mark">✣</span> <span>Smart Attendance</span>
        </Link>

        {/* Main navigation */}
        <nav className="main-nav">
          {isStudent ? (
            <NavLink to="/student" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
              <BookOpen size={18} />
              <span>Student Portal</span>
            </NavLink>
          ) : (
            <>
              <NavLink to={isHod ? '/hod' : '/dashboard'} className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <LayoutDashboard size={18} />
                <span>{isHod ? 'HOD Dashboard' : isAdmin ? 'Institution Overview' : 'Teacher Dashboard'}</span>
              </NavLink>
              {(isAdmin || isHod) && (
                <NavLink to="/institution" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                  <Building2 size={18} />
                  <span>{isAdmin ? 'Departments & Policy' : 'Department Setup'}</span>
                </NavLink>
              )}
              <NavLink to="/classes" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <CalendarRange size={18} />
                <span>{role === 'teacher' ? 'My Classes & Subjects' : 'Classes & Roster'}</span>
              </NavLink>
              <NavLink to="/timetable" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <CalendarClock size={18} />
                <span>Timetable & Notices</span>
              </NavLink>
              <NavLink to="/corrections" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <ShieldCheck size={18} />
                <span>Corrections &amp; Locks</span>
              </NavLink>
              {!isAdmin && (
                <>
                  <NavLink to="/enrollment" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                    <UserCheck size={18} />
                    <span>Face Enrollment</span>
                  </NavLink>
                  <NavLink to="/live" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                    <Play size={18} />
                    <span>Live Camera / CCTV</span>
                  </NavLink>
                </>
              )}
              <NavLink to="/events" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <History size={18} />
                <span>{isAdmin ? 'CCTV & Recognition Logs' : 'Recognition Logs'}</span>
              </NavLink>
              <NavLink to="/reports" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <FileSpreadsheet size={18} />
                <span>Reports</span>
              </NavLink>
              <NavLink to="/leaves" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                <FileCheck2 size={18} />
                <span>Leave Requests</span>
              </NavLink>
              {(isAdmin || isHod) && (
                <NavLink to="/settings" className={({ isActive }) => `nav-link ${isActive ? 'active' : ''}`}>
                  <SettingsIcon size={18} />
                  <span>{isAdmin ? 'Users & Audit' : 'Dept Audit History'}</span>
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
                  {roleDisplay}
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
              {roleDisplay} PORTAL
            </span>
          </div>

          {/* Header Right: Notification Bell + Global class selector (staff only) */}
          <div className="header-right" style={{ display: 'flex', alignItems: 'center', gap: '1rem', position: 'relative' }}>
            <div style={{ position: 'relative' }}>
              <button
                type="button"
                className="btn"
                onClick={() => {
                  const next = !notifOpen;
                  setNotifOpen(next);
                  if (next) void loadNotifications();
                }}
                style={{ height: '36px', padding: '0 0.65rem', position: 'relative' }}
                title="Notifications"
              >
                <Bell size={16} />
                {unreadCount > 0 && (
                  <span style={{
                    position: 'absolute',
                    top: '-4px',
                    right: '-4px',
                    backgroundColor: '#ce1628',
                    color: '#fff',
                    borderRadius: '999px',
                    fontSize: '0.68rem',
                    fontWeight: 700,
                    padding: '0.08rem 0.38rem',
                  }}>
                    {unreadCount}
                  </span>
                )}
              </button>
              {notifOpen && (
                <div style={{
                  position: 'absolute',
                  right: 0,
                  top: '44px',
                  width: '340px',
                  maxHeight: '380px',
                  overflowY: 'auto',
                  backgroundColor: '#ffffff',
                  border: '1px solid var(--border)',
                  borderRadius: '10px',
                  boxShadow: '0 12px 30px rgba(15, 23, 42, 0.16)',
                  zIndex: 50,
                  padding: '0.75rem',
                }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.5rem' }}>
                    <strong style={{ fontSize: '0.85rem' }}>Notifications</strong>
                    {unreadCount > 0 && (
                      <button type="button" className="btn" style={{ fontSize: '0.72rem', padding: '0.2rem 0.45rem' }} onClick={() => void markAllRead()}>
                        <CheckCheck size={13} /> Mark all read
                      </button>
                    )}
                  </div>
                  {notifications.length === 0 ? (
                    <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)', padding: '0.75rem 0' }}>No notifications yet.</div>
                  ) : (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                      {notifications.map((n) => (
                        <div
                          key={n.id}
                          onClick={() => {
                            setNotifOpen(false);
                            if (n.link_path) navigate(n.link_path);
                          }}
                          style={{
                            padding: '0.55rem 0.65rem',
                            borderRadius: '8px',
                            backgroundColor: n.is_read ? '#f8fafc' : '#eff6ff',
                            border: '1px solid var(--border)',
                            cursor: n.link_path ? 'pointer' : 'default',
                          }}
                        >
                          <div style={{ display: 'flex', justifyContent: 'space-between', gap: '0.5rem' }}>
                            <strong style={{ fontSize: '0.8rem' }}>{n.title}</strong>
                            <span style={{ fontSize: '0.68rem', color: 'var(--text-muted)' }}>{n.category}</span>
                          </div>
                          <div style={{ fontSize: '0.78rem', color: 'var(--text-secondary)', marginTop: '0.2rem' }}>{n.message}</div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}
            </div>

            {!isStudent && (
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
            )}
          </div>
        </header>

        {/* Page content */}
        <main className="main-content">
          <Outlet />
        </main>
      </div>
    </div>
  );
};

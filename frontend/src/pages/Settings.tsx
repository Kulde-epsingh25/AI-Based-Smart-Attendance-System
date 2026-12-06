import React, { useEffect, useState } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { ShieldAlert, CheckCircle, Database, Server, Clipboard, Users, UserPlus, KeyRound, Lock, Unlock } from 'lucide-react';

interface PreflightData {
  active_identity_count: number;
  face_db_status: string;
  face_db_path: string;
  sqlite_status: string;
  sqlite_db_path: string;
  liveness_enabled: boolean;
}

interface IntegrityReport {
  ok: boolean;
  students_missing_face_embeddings: string[];
  face_embeddings_missing_students: string[];
  missing_raw_dirs: string[];
  missing_processed_dirs: string[];
  attendance_keys_missing_students: string[];
  errors: string[];
}

interface AuditLogRow {
  timestamp?: string;
  action: string;
  target?: string;
  actor_username?: string;
  status: string;
  details?: string;
}

interface UserAccountRow {
  id: number;
  username: string;
  role: string;
  is_active: boolean;
  created_at: string;
  student_id: number | null;
  mssv: string | null;
  full_name: string | null;
  department_ids?: number[];
  department_names?: string[];
}

interface DepartmentOption {
  id: number;
  code: string;
  name: string;
}

export const Settings: React.FC = () => {
  const { selectedClassId, fetchWithAuth, user: currentUser } = useApp();
  const isAdmin = currentUser?.role === 'admin';
  const [activeTab, setActiveTab] = useState<'users' | 'system' | 'integrity' | 'audit'>(
    currentUser?.role === 'hod' ? 'audit' : 'users'
  );
  const [preflight, setPreflight] = useState<PreflightData | null>(null);
  const [integrity, setIntegrity] = useState<IntegrityReport | null>(null);
  const [auditLogs, setAuditLogs] = useState<AuditLogRow[]>([]);

  const [users, setUsers] = useState<UserAccountRow[]>([]);
  const [departments, setDepartments] = useState<DepartmentOption[]>([]);
  const [roleFilter, setRoleFilter] = useState<string>('ALL');
  const [userSearch, setUserSearch] = useState<string>('');
  const [newUsername, setNewUsername] = useState<string>('');
  const [newPassword, setNewPassword] = useState<string>('');
  const [newRole, setNewRole] = useState<'teacher' | 'hod' | 'admin'>('teacher');
  const [newDeptId, setNewDeptId] = useState<number | ''>('');
  const [resetInputs, setResetInputs] = useState<Record<number, string>>({});
  const [userMessage, setUserMessage] = useState<string | null>(null);
  
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadUsers = async (rFilter = roleFilter, sQuery = userSearch) => {
    const params = new URLSearchParams();
    if (rFilter !== 'ALL') params.set('role', rFilter);
    if (sQuery.trim()) params.set('search', sQuery.trim());
    const qs = params.toString();
    const res = await fetchWithAuth<{ users: UserAccountRow[] }>(qs ? `/api/admin/users?${qs}` : '/api/admin/users');
    setUsers(res.users);
  };

  useEffect(() => {
    let active = true;
    const load = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const auditData = await fetchWithAuth<{ rows: AuditLogRow[] }>('/api/audit/logs?limit=50');
        if (!active) return;
        setAuditLogs(auditData.rows);

        if (isAdmin) {
          if (selectedClassId) {
            const preflightData = await fetchWithAuth<PreflightData>(`/api/classes/${selectedClassId}/camera/preflight`);
            if (!active) return;
            setPreflight(preflightData);
          }
          const [usersData, deptData] = await Promise.all([
            fetchWithAuth<{ users: UserAccountRow[] }>('/api/admin/users'),
            fetchWithAuth<{ departments: DepartmentOption[] }>('/api/departments'),
          ]);
          if (!active) return;
          setUsers(usersData.users);
          setDepartments(deptData.departments || []);
        }
      } catch (err: unknown) {
        if (!active) return;
        console.error(err);
        setError(getErrorMessage(err, 'Failed to load system settings data.'));
      } finally {
        if (active) setIsLoading(false);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [selectedClassId, activeTab, isAdmin, fetchWithAuth]);

  const handleCreateStaffUser = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setUserMessage(null);
    try {
      await fetchWithAuth('/api/admin/users', {
        method: 'POST',
        body: JSON.stringify({
          username: newUsername,
          password: newPassword,
          role: newRole,
          department_ids: newDeptId ? [Number(newDeptId)] : undefined,
        }),
      });
      setUserMessage(`Created ${newRole.toUpperCase()} account "${newUsername.trim()}".`);
      setNewUsername('');
      setNewPassword('');
      await loadUsers();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to create user account.'));
    }
  };

  const handleToggleUserStatus = async (row: UserAccountRow) => {
    setError(null);
    setUserMessage(null);
    try {
      await fetchWithAuth(`/api/admin/users/${row.id}/status`, {
        method: 'PATCH',
        body: JSON.stringify({ is_active: !row.is_active }),
      });
      setUserMessage(`${row.username} is now ${!row.is_active ? 'ACTIVE' : 'SUSPENDED'}.`);
      await loadUsers();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to update account status.'));
    }
  };

  const handleResetPassword = async (row: UserAccountRow) => {
    const pw = (resetInputs[row.id] || '').trim();
    if (pw.length < 4) {
      setError('Reset password must be at least 4 characters long.');
      return;
    }
    setError(null);
    setUserMessage(null);
    try {
      await fetchWithAuth(`/api/admin/users/${row.id}/reset-password`, {
        method: 'POST',
        body: JSON.stringify({ new_password: pw }),
      });
      setResetInputs((prev) => ({ ...prev, [row.id]: '' }));
      setUserMessage(`Password reset for "${row.username}".`);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to reset password.'));
    }
  };

  const handleRunIntegrityCheck = async () => {
    setIsLoading(true);
    setError(null);
    setIntegrity(null);
    try {
      const data = await fetchWithAuth<IntegrityReport>('/api/integrity/check', { method: 'POST' });
      setIntegrity(data);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Integrity check failed.'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleCopyIntegrityReport = () => {
    if (!integrity) return;
    const reportText = JSON.stringify(integrity, null, 2);
    navigator.clipboard.writeText(reportText);
    alert('Integrity report copied to clipboard!');
  };

  return (
    <div>
      {/* Page Header */}
      <div style={{ marginBottom: '2rem' }}>
        <h1 className="font-display" style={{ fontSize: '2.5rem', fontWeight: 500 }}>System & Settings</h1>
        <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>Monitor technical configuration, audit logs, and database integrity checks.</p>
      </div>

      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', border: '1px solid rgba(197, 34, 31, 0.2)', color: 'var(--danger)', padding: '1rem', marginBottom: '1.5rem' }}>
          {error}
        </div>
      )}

      {userMessage && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', border: '1px solid rgba(19, 115, 51, 0.2)', color: 'var(--success)', padding: '1rem', marginBottom: '1.5rem' }}>
          {userMessage}
        </div>
      )}

      {/* Tabs Menu */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1.5rem', borderBottom: '1px solid var(--border)', paddingBottom: '0.75rem' }}>
        {isAdmin && (
          <>
            <button
              onClick={() => setActiveTab('users')}
              className="btn"
              style={{
                height: '34px',
                gap: '0.4rem',
                borderColor: activeTab === 'users' ? 'var(--primary)' : 'var(--border)',
                backgroundColor: activeTab === 'users' ? 'var(--surface-raised)' : 'transparent',
                color: activeTab === 'users' ? 'var(--primary)' : 'var(--text-primary)'
              }}
            >
              <Users size={15} /> Users & Roles ({users.length})
            </button>
            <button
              onClick={() => setActiveTab('system')}
              className="btn"
              style={{
                height: '34px',
                borderColor: activeTab === 'system' ? 'var(--primary)' : 'var(--border)',
                backgroundColor: activeTab === 'system' ? 'var(--surface-raised)' : 'transparent',
                color: activeTab === 'system' ? 'var(--primary)' : 'var(--text-primary)'
              }}
            >
              System Configuration
            </button>
            <button
              onClick={() => setActiveTab('integrity')}
              className="btn"
              style={{
                height: '34px',
                borderColor: activeTab === 'integrity' ? 'var(--primary)' : 'var(--border)',
                backgroundColor: activeTab === 'integrity' ? 'var(--surface-raised)' : 'transparent',
                color: activeTab === 'integrity' ? 'var(--primary)' : 'var(--text-primary)'
              }}
            >
              Data Integrity Check
            </button>
          </>
        )}
        <button
          onClick={() => setActiveTab('audit')}
          className="btn"
          style={{
            height: '34px',
            borderColor: activeTab === 'audit' ? 'var(--primary)' : 'var(--border)',
            backgroundColor: activeTab === 'audit' ? 'var(--surface-raised)' : 'transparent',
            color: activeTab === 'audit' ? 'var(--primary)' : 'var(--text-primary)'
          }}
        >
          {isAdmin ? 'Audit Logs' : 'Department Audit History'}
        </button>
      </div>

      {/* Tab 0: Users & Role Governance */}
      {isAdmin && activeTab === 'users' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Create Teacher, HOD, or Admin Account</h3>
            <form onSubmit={handleCreateStaffUser} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 180px 180px auto', gap: '0.75rem', alignItems: 'end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Username *</label>
                <input
                  type="text"
                  className="form-input"
                  value={newUsername}
                  onChange={(e) => setNewUsername(e.target.value)}
                  placeholder="e.g. hod_cse / prof_sharma"
                  required
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Initial Password *</label>
                <input
                  type="password"
                  className="form-input"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Min 6 characters"
                  required
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Role *</label>
                <select
                  className="form-input"
                  value={newRole}
                  onChange={(e) => setNewRole(e.target.value as 'teacher' | 'hod' | 'admin')}
                >
                  <option value="teacher">Teacher (Faculty)</option>
                  <option value="hod">HOD (Sub-Admin)</option>
                  <option value="admin">Super Admin</option>
                </select>
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Department</label>
                <select
                  className="form-input"
                  value={newDeptId}
                  onChange={(e) => setNewDeptId(e.target.value ? Number(e.target.value) : '')}
                  disabled={newRole === 'admin'}
                >
                  <option value="">-- Optional --</option>
                  {departments.map((d) => (
                    <option key={d.id} value={d.id}>{d.code} — {d.name}</option>
                  ))}
                </select>
              </div>
              <button type="submit" className="btn btn-primary" style={{ gap: '0.35rem', whiteSpace: 'nowrap', height: '42px' }}>
                <UserPlus size={15} /> Create
              </button>
            </form>
          </div>

          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', marginBottom: '1rem' }}>
              <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Registered User Accounts</h3>
              <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                <select
                  className="form-input"
                  value={roleFilter}
                  onChange={(e) => {
                    const next = e.target.value;
                    setRoleFilter(next);
                    void loadUsers(next, userSearch);
                  }}
                  style={{ width: '150px', height: '34px', fontSize: '0.82rem' }}
                >
                  <option value="ALL">All Roles</option>
                  <option value="admin">Admin</option>
                  <option value="hod">HOD (Sub-Admin)</option>
                  <option value="teacher">Teacher</option>
                  <option value="student">Student</option>
                </select>
                <input
                  type="text"
                  className="form-input"
                  value={userSearch}
                  onChange={(e) => {
                    const q = e.target.value;
                    setUserSearch(q);
                    void loadUsers(roleFilter, q);
                  }}
                  placeholder="Search username / roll no..."
                  style={{ width: '210px', height: '34px', fontSize: '0.82rem' }}
                />
              </div>
            </div>

            <div className="table-container" style={{ maxHeight: '420px' }}>
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Username</th>
                    <th>Role</th>
                    <th>Linked Student</th>
                    <th>Status</th>
                    <th>Reset Password</th>
                    <th style={{ textAlign: 'right' }}>Account Access</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((row) => {
                    const isSelf = currentUser?.id === row.id;
                    return (
                      <tr key={row.id}>
                        <td className="mono" style={{ fontWeight: 700 }}>{row.username}</td>
                        <td>
                          <span className={`badge ${row.role === 'admin' ? 'badge-absent' : row.role === 'hod' ? 'badge-late' : row.role === 'teacher' ? 'badge-late' : 'badge-present'}`}>
                            {row.role.toUpperCase()}
                          </span>
                          {row.department_names && row.department_names.length > 0 && (
                            <span style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginLeft: '0.35rem' }}>
                              [{row.department_names.join(', ')}]
                            </span>
                          )}
                        </td>
                        <td style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                          {row.full_name ? `${row.full_name} (${row.mssv})` : '--'}
                        </td>
                        <td>
                          <span className={`badge ${row.is_active ? 'badge-present' : 'badge-absent'}`}>
                            {row.is_active ? 'ACTIVE' : 'SUSPENDED'}
                          </span>
                        </td>
                        <td>
                          <div style={{ display: 'flex', gap: '0.35rem', alignItems: 'center' }}>
                            <input
                              type="password"
                              className="form-input"
                              placeholder="New password..."
                              value={resetInputs[row.id] || ''}
                              onChange={(e) => setResetInputs((prev) => ({ ...prev, [row.id]: e.target.value }))}
                              style={{ height: '30px', width: '130px', fontSize: '0.76rem', padding: '0 0.45rem' }}
                            />
                            <button
                              type="button"
                              className="btn"
                              style={{ height: '30px', padding: '0 0.55rem', fontSize: '0.75rem', gap: '0.25rem' }}
                              onClick={() => void handleResetPassword(row)}
                            >
                              <KeyRound size={12} /> Reset
                            </button>
                          </div>
                        </td>
                        <td style={{ textAlign: 'right' }}>
                          <button
                            type="button"
                            className={`btn ${row.is_active ? 'btn-danger' : ''}`}
                            disabled={isSelf}
                            onClick={() => void handleToggleUserStatus(row)}
                            style={{ height: '30px', padding: '0 0.6rem', fontSize: '0.76rem', gap: '0.3rem' }}
                            title={isSelf ? 'Cannot deactivate your own admin session' : ''}
                          >
                            {row.is_active ? <Lock size={12} /> : <Unlock size={12} />}
                            {row.is_active ? 'Suspend' : 'Activate'}
                          </button>
                        </td>
                      </tr>
                    );
                  })}
                  {users.length === 0 && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                        No user accounts match the filter.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Tab 1: System Configuration */}
      {activeTab === 'system' && (
        <div className="zuzo-card" style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <h3 className="zuzo-card-title">Technical Configuration Parameters</h3>
          
          <div className="grid-2">
            <div style={{ border: '1px solid var(--border)', borderRadius: '8px', padding: '1.25rem', display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
              <Server size={24} style={{ color: 'var(--primary)' }} />
              <div>
                <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase' }}>SQLite Database</div>
                <div className="mono" style={{ fontSize: '0.9rem', wordBreak: 'break-all', marginTop: '0.25rem' }}>
                  {preflight?.sqlite_db_path || 'app/attendance.db'}
                </div>
              </div>
            </div>

            <div style={{ border: '1px solid var(--border)', borderRadius: '8px', padding: '1.25rem', display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
              <Database size={24} style={{ color: 'var(--primary)' }} />
              <div>
                <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Face Database Pickle File</div>
                <div className="mono" style={{ fontSize: '0.9rem', wordBreak: 'break-all', marginTop: '0.25rem' }}>
                  {preflight?.face_db_path || 'data/embeddings/db.pkl'}
                </div>
              </div>
            </div>
          </div>

          <div style={{ borderTop: '1px solid var(--border)', paddingTop: '1.5rem' }}>
            <h4 style={{ fontWeight: 600, marginBottom: '0.75rem', fontSize: '0.95rem' }}>AI Model Status:</h4>
            <ul style={{ listStyleType: 'disc', paddingLeft: '1.5rem', fontSize: '0.875rem', display: 'flex', flexDirection: 'column', gap: '0.35rem' }}>
              <li>Face Embedding Model: <strong>InsightFace (Buffalo_L)</strong></li>
              <li>Anti-Spoofing Model: <strong>MiniFASNet (ONNX)</strong></li>
              <li>PAD Model Status: <span className="badge badge-present" style={{ height: '18px' }}>{preflight?.liveness_enabled ? 'ACTIVE' : 'DISABLED'}</span></li>
            </ul>
          </div>
        </div>
      )}

      {/* Tab 2: Integrity Check */}
      {activeTab === 'integrity' && (
        <div className="zuzo-card" style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Data Synchronization Verification</h3>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              {integrity && (
                <button onClick={handleCopyIntegrityReport} className="btn" style={{ gap: '0.35rem' }}>
                  <Clipboard size={16} /> Copy JSON
                </button>
              )}
              <button onClick={handleRunIntegrityCheck} className="btn btn-primary" style={{ gap: '0.35rem' }} disabled={isLoading}>
                {isLoading ? 'Checking...' : 'Run Integrity Check'}
              </button>
            </div>
          </div>

          {integrity ? (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
              {integrity.ok ? (
                <div style={{ backgroundColor: 'var(--success-bg)', border: '1px solid rgba(19, 115, 51, 0.2)', color: 'var(--success)', borderRadius: '8px', padding: '1rem', display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
                  <CheckCircle size={20} />
                  <strong>Data is fully synchronized! No discrepancies found between SQLite, Face DB, and image directories.</strong>
                </div>
              ) : (
                <div style={{ backgroundColor: 'var(--danger-bg)', border: '1px solid rgba(197, 34, 31, 0.2)', color: 'var(--danger)', borderRadius: '8px', padding: '1rem', display: 'flex', gap: '0.75rem', alignItems: 'center' }}>
                  <ShieldAlert size={20} />
                  <strong>Data discrepancies detected! Please review the issue categories below.</strong>
                </div>
              )}

              {/* Detailed error lists */}
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                {integrity.students_missing_face_embeddings.length > 0 && (
                  <div style={{ border: '1px solid var(--border)', borderRadius: '8px', padding: '1rem' }}>
                    <div style={{ fontWeight: 600, color: 'var(--danger)', fontSize: '0.875rem' }}>Students in SQLite missing face embeddings (db.pkl):</div>
                    <ul className="mono" style={{ listStyleType: 'square', paddingLeft: '1.5rem', marginTop: '0.5rem', fontSize: '0.8rem' }}>
                      {integrity.students_missing_face_embeddings.map((s, idx) => <li key={idx}>{s}</li>)}
                    </ul>
                  </div>
                )}

                {integrity.face_embeddings_missing_students.length > 0 && (
                  <div style={{ border: '1px solid var(--border)', borderRadius: '8px', padding: '1rem' }}>
                    <div style={{ fontWeight: 600, color: 'var(--warning)', fontSize: '0.875rem' }}>Orphaned face embeddings in db.pkl (not assigned to any student):</div>
                    <ul className="mono" style={{ listStyleType: 'square', paddingLeft: '1.5rem', marginTop: '0.5rem', fontSize: '0.8rem' }}>
                      {integrity.face_embeddings_missing_students.map((s, idx) => <li key={idx}>{s}</li>)}
                    </ul>
                  </div>
                )}

                {integrity.missing_raw_dirs.length > 0 && (
                  <div style={{ border: '1px solid var(--border)', borderRadius: '8px', padding: '1rem' }}>
                    <div style={{ fontWeight: 600, color: 'var(--warning)', fontSize: '0.875rem' }}>Missing raw image directories on disk:</div>
                    <ul className="mono" style={{ listStyleType: 'square', paddingLeft: '1.5rem', marginTop: '0.5rem', fontSize: '0.8rem' }}>
                      {integrity.missing_raw_dirs.map((s, idx) => <li key={idx}>{s}</li>)}
                    </ul>
                  </div>
                )}
              </div>
            </div>
          ) : (
            <div style={{ textAlign: 'center', padding: '3rem', color: 'var(--text-muted)', border: '1px dashed var(--border)', borderRadius: '8px' }}>
              Click "Run Integrity Check" above to verify database and face embedding consistency.
            </div>
          )}
        </div>
      )}

      {/* Tab 3: Audit Logs */}
      {activeTab === 'audit' && (
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <h3 className="zuzo-card-title">System Audit History</h3>
          
          <div className="table-container" style={{ maxHeight: '450px' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Timestamp</th>
                  <th>Action</th>
                  <th>Target</th>
                  <th>Actor</th>
                  <th style={{ textAlign: 'right' }}>Status</th>
                </tr>
              </thead>
              <tbody>
                {auditLogs.map((row, idx) => (
                  <tr key={idx}>
                    <td className="mono" style={{ fontSize: '0.8rem' }}>
                      {row.timestamp ? row.timestamp.replace('T', ' ').split('.')[0] : '--'}
                    </td>
                    <td style={{ fontWeight: 600 }}>{row.action}</td>
                    <td className="mono" style={{ fontSize: '0.8rem' }}>{row.target || '--'}</td>
                    <td>{row.actor_username || 'system'}</td>
                    <td style={{ textAlign: 'right' }}>
                      <span className={`badge badge-${row.status === 'SUCCESS' ? 'present' : 'absent'}`} style={{ height: '18px', fontSize: '0.7rem' }}>
                        {row.status}
                      </span>
                    </td>
                  </tr>
                ))}
                {auditLogs.length === 0 && !isLoading && (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', color: 'var(--text-muted)', padding: '2rem' }}>No audit logs recorded yet.</td>
                  </tr>
                )}
                {isLoading && (
                  <tr>
                    <td colSpan={5} style={{ textAlign: 'center', padding: '2rem' }}>Loading audit logs...</td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};

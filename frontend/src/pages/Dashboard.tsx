import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp, getErrorMessage } from '../context/useApp';
import { Users, Database, RefreshCw, ArrowRight, Play, UserPlus, ShieldCheck, FileCheck2, AlertTriangle, BookOpen } from 'lucide-react';

interface PreflightData {
  active_identity_count: number;
  face_db_status: string;
  face_db_path: string;
  sqlite_status: string;
  sqlite_db_path: string;
  liveness_enabled: boolean;
}

interface SummaryData {
  roster_count: number;
  registered_count: number;
  has_roster: boolean;
}

interface AttendanceRow {
  mssv: string;
  full_name: string;
  time: string;
  status: string;
}

interface AttendanceTodayData {
  rows: AttendanceRow[];
  summary: {
    present: number;
    late: number;
    absent: number;
    unknown: number;
    total: number;
  };
}

interface AdminOverviewData {
  totals: {
    classes: number;
    students: number;
    enrolled_faces: number;
    face_coverage_pct: number;
    teachers: number;
    subjects: number;
    pending_leaves: number;
    defaulters_count: number;
  };
  defaulters: {
    class_id: number;
    class_name: string;
    mssv: string;
    full_name: string;
    total_sessions: number;
    attended: number;
    percentage: number;
  }[];
}

export const Dashboard: React.FC = () => {
  const { selectedClassId, fetchWithAuth, user } = useApp();
  const navigate = useNavigate();
  const [preflight, setPreflight] = useState<PreflightData | null>(null);
  const [summary, setSummary] = useState<SummaryData | null>(null);
  const [attendance, setAttendance] = useState<AttendanceTodayData | null>(null);
  const [adminOverview, setAdminOverview] = useState<AdminOverviewData | null>(null);
  const [pendingLeavesCount, setPendingLeavesCount] = useState<number>(0);
  const [classSubjectsCount, setClassSubjectsCount] = useState<number>(0);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const isAdmin = user?.role === 'admin';

  const fetchDashboardData = useCallback(async () => {
    if (!selectedClassId) return;
    setIsLoading(true);
    setError(null);
    try {
      const [preflightData, summaryData, attendanceData, leaveData, subjectData] = await Promise.all([
        fetchWithAuth<PreflightData>(`/api/classes/${selectedClassId}/camera/preflight`),
        fetchWithAuth<SummaryData>(`/api/classes/${selectedClassId}/summary`),
        fetchWithAuth<AttendanceTodayData>(`/api/classes/${selectedClassId}/attendance/today?deadline_hour=8&deadline_minute=0`),
        fetchWithAuth<{ counts: { PENDING: number } }>('/api/leaves?status=PENDING'),
        fetchWithAuth<{ subjects: unknown[] }>(`/api/classes/${selectedClassId}/subjects`),
      ]);

      setPreflight(preflightData);
      setSummary(summaryData);
      setAttendance(attendanceData);
      setPendingLeavesCount(leaveData.counts.PENDING);
      setClassSubjectsCount(subjectData.subjects.length);

      if (isAdmin) {
        const overview = await fetchWithAuth<AdminOverviewData>('/api/admin/overview');
        setAdminOverview(overview);
      }
    } catch (err: unknown) {
      console.error(err);
      setError(getErrorMessage(err, 'Failed to load dashboard data.'));
    } finally {
      setIsLoading(false);
    }
  }, [selectedClassId, isAdmin, fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const loadRoleBar = async () => {
      try {
        const leaveData = await fetchWithAuth<{ counts: { PENDING: number } }>('/api/leaves?status=PENDING');
        if (!active) return;
        setPendingLeavesCount(leaveData.counts.PENDING);
        if (isAdmin) {
          const overview = await fetchWithAuth<AdminOverviewData>('/api/admin/overview');
          if (!active) return;
          setAdminOverview(overview);
        }
      } catch (err) {
        console.error(err);
      }
    };
    void loadRoleBar();
    return () => {
      active = false;
    };
  }, [isAdmin, fetchWithAuth]);

  useEffect(() => {
    if (!selectedClassId) return;
    let active = true;
    const load = async () => {
      try {
        const [preflightData, summaryData, attendanceData, subjectData] = await Promise.all([
          fetchWithAuth<PreflightData>(`/api/classes/${selectedClassId}/camera/preflight`),
          fetchWithAuth<SummaryData>(`/api/classes/${selectedClassId}/summary`),
          fetchWithAuth<AttendanceTodayData>(`/api/classes/${selectedClassId}/attendance/today?deadline_hour=8&deadline_minute=0`),
          fetchWithAuth<{ subjects: unknown[] }>(`/api/classes/${selectedClassId}/subjects`),
        ]);
        if (!active) return;
        setPreflight(preflightData);
        setSummary(summaryData);
        setAttendance(attendanceData);
        setClassSubjectsCount(subjectData.subjects.length);
      } catch (err: unknown) {
        if (!active) return;
        console.error(err);
        setError(getErrorMessage(err, 'Failed to load dashboard data.'));
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [selectedClassId, fetchWithAuth]);

  if (!selectedClassId) {
    return (
      <div className="zuzo-card" style={{ minHeight: '400px', display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
        <div>
          <span style={{ fontSize: '3rem', opacity: 0.1, display: 'block', marginBottom: '1rem' }}>🎓</span>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '2rem', fontWeight: 500, marginBottom: '0.5rem' }}>No Class Selected</h2>
          <p style={{ color: 'var(--text-muted)' }}>Please select a class from the top navigation bar to view the overview.</p>
        </div>
      </div>
    );
  }

  const isReadyToRun = preflight && preflight.active_identity_count > 0 && preflight.face_db_status === 'available' && preflight.sqlite_status === 'available';

  return (
    <div>
      {/* Page Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '2rem' }}>
        <div>
          <h1 className="font-display" style={{ fontSize: '2.5rem', fontWeight: 500 }}>Dashboard</h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>Monitor class readiness and today's attendance summary.</p>
        </div>
        <button onClick={fetchDashboardData} className="btn" style={{ marginLeft: 'auto', gap: '0.35rem' }} disabled={isLoading}>
          <RefreshCw size={16} className={isLoading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', border: '1px solid rgba(197, 34, 31, 0.2)', color: 'var(--danger)', padding: '1rem', marginBottom: '1.5rem' }}>
          {error}
        </div>
      )}

      {/* Role-Specific Operations Strip */}
      {isAdmin && adminOverview && (
        <div className="zuzo-card" style={{ marginBottom: '1.75rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <ShieldCheck size={18} color="var(--primary)" />
              <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Institution Admin Overview</h3>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
              <button onClick={() => navigate('/settings')} className="btn" style={{ height: '32px', fontSize: '0.8rem' }}>
                Manage Users & Roles
              </button>
              <button onClick={() => navigate('/leaves')} className="btn btn-primary" style={{ height: '32px', fontSize: '0.8rem' }}>
                Review Leaves ({adminOverview.totals.pending_leaves})
              </button>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))', gap: '0.75rem', marginBottom: adminOverview.defaulters.length > 0 ? '1rem' : 0 }}>
            <div style={{ padding: '0.75rem', borderRadius: '8px', backgroundColor: 'var(--surface-raised)' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Classes / Subjects</div>
              <div className="mono" style={{ fontSize: '1.25rem', fontWeight: 700 }}>{adminOverview.totals.classes} / {adminOverview.totals.subjects}</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', backgroundColor: 'var(--surface-raised)' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Active Teachers</div>
              <div className="mono" style={{ fontSize: '1.25rem', fontWeight: 700 }}>{adminOverview.totals.teachers}</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', backgroundColor: 'var(--surface-raised)' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Face Coverage</div>
              <div className="mono" style={{ fontSize: '1.25rem', fontWeight: 700 }}>{adminOverview.totals.face_coverage_pct}%</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', backgroundColor: 'var(--surface-raised)' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Pending Leaves</div>
              <div className="mono" style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--warning)' }}>{adminOverview.totals.pending_leaves}</div>
            </div>
            <div style={{ padding: '0.75rem', borderRadius: '8px', backgroundColor: 'var(--surface-raised)' }}>
              <div style={{ fontSize: '0.7rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Defaulters (&lt; 75%)</div>
              <div className="mono" style={{ fontSize: '1.25rem', fontWeight: 700, color: 'var(--danger)' }}>{adminOverview.totals.defaulters_count}</div>
            </div>
          </div>

          {adminOverview.defaulters.length > 0 && (
            <div style={{ borderTop: '1px solid var(--border)', paddingTop: '0.85rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', fontWeight: 700, color: 'var(--danger)', marginBottom: '0.5rem' }}>
                <AlertTriangle size={14} /> Low-Attendance Students Across Institution (&lt; 75%)
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
                {adminOverview.defaulters.slice(0, 8).map((d) => (
                  <span key={`${d.class_id}-${d.mssv}`} className="badge badge-absent" style={{ fontSize: '0.75rem' }}>
                    {d.class_name} · {d.full_name} ({d.percentage}%)
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}

      {!isAdmin && (
        <div className="zuzo-card" style={{ marginBottom: '1.75rem', display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '1rem' }}>
          <div style={{ display: 'flex', gap: '1.5rem', flexWrap: 'wrap' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <FileCheck2 size={18} color="var(--warning)" />
              <span style={{ fontSize: '0.88rem' }}>
                <strong className="mono">{pendingLeavesCount}</strong> leave request(s) awaiting approval
              </span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem' }}>
              <BookOpen size={18} color="var(--primary)" />
              <span style={{ fontSize: '0.88rem' }}>
                <strong className="mono">{classSubjectsCount}</strong> teacher-defined subject(s) in class
              </span>
            </div>
          </div>
          <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
            <button onClick={() => navigate('/classes')} className="btn" style={{ height: '32px', fontSize: '0.8rem' }}>
              Subjects &amp; Holidays
            </button>
            <button onClick={() => navigate('/reports')} className="btn" style={{ height: '32px', fontSize: '0.8rem' }}>
              Cumulative Reports
            </button>
            <button onClick={() => navigate('/leaves')} className="btn btn-primary" style={{ height: '32px', fontSize: '0.8rem' }}>
              Review Leaves
            </button>
          </div>
        </div>
      )}

      {/* Metrics Row */}
      <div className="grid-3" style={{ marginBottom: '2rem' }}>
        <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', marginBottom: 0 }}>
          <div style={{ backgroundColor: 'var(--surface-raised)', color: 'var(--primary)', padding: '1rem', borderRadius: '12px' }}>
            <Users size={24} />
          </div>
          <div>
            <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Total Students</div>
            <div className="mono" style={{ fontSize: '1.8rem', fontWeight: 700 }}>
              {isLoading ? '...' : summary?.roster_count ?? 0}
            </div>
          </div>
        </div>

        <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', marginBottom: 0 }}>
          <div style={{ backgroundColor: 'var(--success-bg)', color: 'var(--success)', padding: '1rem', borderRadius: '12px' }}>
            <Database size={24} />
          </div>
          <div>
            <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Enrolled Faces</div>
            <div className="mono" style={{ fontSize: '1.8rem', fontWeight: 700 }}>
              {isLoading ? '...' : summary?.registered_count ?? 0}
            </div>
          </div>
        </div>

        <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.25rem', marginBottom: 0 }}>
          <div style={{ backgroundColor: 'var(--warning-bg)', color: 'var(--warning)', padding: '1rem', borderRadius: '12px' }}>
            <UserPlus size={24} />
          </div>
          <div>
            <div style={{ fontSize: '0.75rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>Missing Faces</div>
            <div className="mono" style={{ fontSize: '1.8rem', fontWeight: 700 }}>
              {isLoading ? '...' : (summary ? (summary.roster_count - summary.registered_count) : 0)}
            </div>
          </div>
        </div>
      </div>

      {/* Main Split Layout */}
      <div className="grid-2">
        {/* Left Column: Today's attendance results */}
        <div className="zuzo-card">
          <h3 className="zuzo-card-title">Today's Attendance</h3>
          {isLoading ? (
            <div style={{ display: 'flex', justifyContent: 'center', padding: '2rem' }}>Loading...</div>
          ) : attendance ? (
            <div>
              <div style={{ display: 'flex', gap: '1rem', justifyContent: 'space-around', padding: '1.5rem 0', borderBottom: '1px solid var(--border)' }}>
                <div style={{ textAlign: 'center' }}>
                  <span className="badge badge-present" style={{ fontSize: '1.2rem', padding: '0.5rem 1rem', height: 'auto' }}>
                    {attendance.summary.present}
                  </span>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.5rem', fontWeight: 600 }}>Present</div>
                </div>
                <div style={{ textAlign: 'center' }}>
                  <span className="badge badge-late" style={{ fontSize: '1.2rem', padding: '0.5rem 1rem', height: 'auto' }}>
                    {attendance.summary.late}
                  </span>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.5rem', fontWeight: 600 }}>Late</div>
                </div>
                <div style={{ textAlign: 'center' }}>
                  <span className="badge badge-absent" style={{ fontSize: '1.2rem', padding: '0.5rem 1rem', height: 'auto' }}>
                    {attendance.summary.absent}
                  </span>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.5rem', fontWeight: 600 }}>Absent</div>
                </div>
                <div style={{ textAlign: 'center' }}>
                  <span className="badge badge-unknown" style={{ fontSize: '1.2rem', padding: '0.5rem 1rem', height: 'auto' }}>
                    {attendance.summary.unknown}
                  </span>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.5rem', fontWeight: 600 }}>Unenrolled</div>
                </div>
              </div>

              {/* Quick attendance preview */}
              <div style={{ marginTop: '1.5rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                  <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Quick Attendance List</span>
                  <button onClick={() => navigate('/reports')} className="btn" style={{ height: '30px', padding: '0 0.5rem', fontSize: '0.75rem', gap: '0.25rem' }}>
                    View Details <ArrowRight size={12} />
                  </button>
                </div>
                
                <div className="table-container" style={{ maxHeight: '200px' }}>
                  <table className="zuzo-table">
                    <thead>
                      <tr>
                        <th>Student ID</th>
                        <th>Full Name</th>
                        <th style={{ textAlign: 'right' }}>Status</th>
                      </tr>
                    </thead>
                    <tbody>
                      {attendance.rows.slice(0, 5).map((row, idx) => (
                        <tr key={idx}>
                          <td className="mono">{row.mssv}</td>
                          <td>{row.full_name}</td>
                          <td style={{ textAlign: 'right' }}>
                            <span className={`badge badge-${row.status.toLowerCase()}`}>
                              {row.status}
                            </span>
                          </td>
                        </tr>
                      ))}
                      {attendance.rows.length === 0 && (
                        <tr>
                          <td colSpan={3} style={{ textAlign: 'center', color: 'var(--text-muted)' }}>No attendance records yet.</td>
                        </tr>
                      )}
                    </tbody>
                  </table>
                </div>
              </div>
            </div>
          ) : (
            <div style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>No attendance records yet.</div>
          )}
        </div>

        {/* Right Column: System Preflight Status */}
        <div className="zuzo-card">
          <h3 className="zuzo-card-title">System Readiness (Preflight)</h3>
          
          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', marginBottom: '2rem' }}>
            <div className="preflight-item">
              <span style={{ fontSize: '0.875rem' }}>SQLite Database:</span>
              <div className="preflight-status">
                <span className={`status-indicator ${preflight?.sqlite_status === 'available' ? 'ok' : 'error'}`} />
                <span className="mono">{preflight?.sqlite_status === 'available' ? 'CONNECTED' : 'UNAVAILABLE'}</span>
              </div>
            </div>

            <div className="preflight-item">
              <span style={{ fontSize: '0.875rem' }}>Face DB Pickle (`db.pkl`):</span>
              <div className="preflight-status">
                <span className={`status-indicator ${preflight?.face_db_status === 'available' ? 'ok' : 'error'}`} />
                <span className="mono">{preflight?.face_db_status === 'available' ? 'LOADED' : 'MISSING'}</span>
              </div>
            </div>

            <div className="preflight-item">
              <span style={{ fontSize: '0.875rem' }}>Active Enrolled Identities:</span>
              <div className="preflight-status">
                <span className={`status-indicator ${preflight && preflight.active_identity_count > 0 ? 'ok' : 'error'}`} />
                <span className="mono">{preflight?.active_identity_count ?? 0} faces</span>
              </div>
            </div>

            <div className="preflight-item">
              <span style={{ fontSize: '0.875rem' }}>Anti-Spoofing (Liveness):</span>
              <div className="preflight-status">
                <span className={`status-indicator ${preflight?.liveness_enabled ? 'ok' : 'warning'}`} />
                <span className="mono">{preflight?.liveness_enabled ? 'ENABLED (PAD)' : 'DISABLED'}</span>
              </div>
            </div>
          </div>

          {/* Quick Actions Panel */}
          <div>
            <div style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase', marginBottom: '0.75rem' }}>Quick Actions</div>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              <button
                onClick={() => navigate('/live')}
                className="btn btn-primary"
                style={{ width: '100%', justifyContent: 'flex-start', gap: '0.75rem' }}
                disabled={!isReadyToRun}
              >
                <Play size={16} />
                Start Live Attendance (Camera)
              </button>
              
              <button
                onClick={() => navigate('/enrollment')}
                className="btn"
                style={{ width: '100%', justifyContent: 'flex-start', gap: '0.75rem' }}
              >
                <UserPlus size={16} />
                Enroll New Student Face
              </button>
            </div>
            {!isReadyToRun && preflight && (
              <p style={{ color: 'var(--danger)', fontSize: '0.75rem', marginTop: '0.5rem', fontWeight: 500 }}>
                * System is not ready for live attendance yet (missing class roster or enrolled face embeddings). Please configure them in Classes & Roster or Face Enrollment first.
              </p>
            )}
          </div>
        </div>
      </div>
      
      {/* CSS Spin effect */}
      <style>{`
        @keyframes spin {
          from { transform: rotate(0deg); }
          to { transform: rotate(360deg); }
        }
        .spin {
          animation: spin 1s linear infinite;
        }
      `}</style>
    </div>
  );
};

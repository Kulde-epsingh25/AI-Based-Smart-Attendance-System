import React, { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp, getErrorMessage } from '../context/useApp';
import {
  Building2,
  Users,
  BookOpen,
  UserCheck,
  AlertTriangle,
  ShieldCheck,
  FileCheck2,
  RefreshCw,
} from 'lucide-react';

interface DepartmentRow {
  id: number;
  code: string;
  name: string;
  description?: string | null;
}

interface ClassMetricRow {
  class_id: number;
  class_name: string;
  student_count: number;
  avg_attendance_pct: number;
  defaulters_count: number;
}

interface DefaulterRow {
  class_id: number;
  class_name: string;
  mssv: string;
  full_name: string;
  percentage: number;
  total_sessions: number;
  attended: number;
}

interface WorkloadRow {
  teacher_user_id: number;
  teacher_username: string;
  assigned_subjects: number;
  weekly_slots: number;
  completed_sessions: number;
}

interface HodDashboardData {
  departments: DepartmentRow[];
  threshold_pct: number;
  totals: {
    departments: number;
    classes: number;
    subjects: number;
    teachers: number;
    students: number;
    enrolled_faces: number;
    pending_leaves: number;
    pending_corrections: number;
    defaulters_count: number;
  };
  class_metrics: ClassMetricRow[];
  defaulters: DefaulterRow[];
  teacher_workload: WorkloadRow[];
}

export const HodDashboard: React.FC = () => {
  const { fetchWithAuth } = useApp();
  const navigate = useNavigate();
  const [data, setData] = useState<HodDashboardData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadDashboard = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await fetchWithAuth<HodDashboardData>('/api/hod/dashboard');
      setData(res);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load department dashboard.'));
    } finally {
      setIsLoading(false);
    }
  }, [fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      if (!active) return;
      await loadDashboard();
    };
    void init();
    return () => {
      active = false;
    };
  }, [loadDashboard]);

  if (isLoading) {
    return (
      <div className="zuzo-card">
        <p style={{ color: 'var(--text-muted)' }}>Loading HOD department analytics...</p>
      </div>
    );
  }

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '1rem' }}>
        <div>
          <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
            Sub-Admin / Head of Department
          </span>
          <h1 className="font-display" style={{ margin: '0.2rem 0 0 0', fontSize: '2.1rem' }}>Department Command Center</h1>
          <p style={{ color: 'var(--text-muted)', marginTop: '0.25rem', fontSize: '0.9rem' }}>
            {data?.departments.length
              ? `Scoped Departments: ${data.departments.map((d) => `${d.code} — ${d.name}`).join(' · ')}`
              : 'No departments assigned yet. Contact Super Admin.'}
          </p>
        </div>
        <div style={{ display: 'flex', gap: '0.65rem', flexWrap: 'wrap' }}>
          <button type="button" className="btn" onClick={() => void loadDashboard()}>
            <RefreshCw size={15} /> Refresh
          </button>
          <button type="button" className="btn btn-primary" onClick={() => navigate('/institution')}>
            <Building2 size={15} /> Manage Faculty & Classes
          </button>
          <button type="button" className="btn" onClick={() => navigate('/timetable')}>
            Publish Notice
          </button>
        </div>
      </div>

      {error && (
        <div className="zuzo-card" style={{ borderColor: 'rgba(197, 34, 31, 0.25)', backgroundColor: 'var(--danger-bg)', color: 'var(--danger)' }}>
          {error}
        </div>
      )}

      {data && (
        <>
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '1rem' }}>
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>STUDENTS</span>
                <Users size={16} color="var(--primary)" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem' }}>{data.totals.students}</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{data.totals.classes} departmental classes</div>
            </div>
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>FACULTY & SUBJECTS</span>
                <BookOpen size={16} color="#0ea5e9" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem' }}>{data.totals.teachers}</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{data.totals.subjects} approved subjects</div>
            </div>
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>FACES ENROLLED</span>
                <UserCheck size={16} color="#16a34a" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem' }}>{data.totals.enrolled_faces}</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>Verified biometrics</div>
            </div>
            <div className="zuzo-card" style={{ marginBottom: 0, cursor: 'pointer' }} onClick={() => navigate('/leaves')}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>PENDING LEAVES</span>
                <FileCheck2 size={16} color="#d97706" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem' }}>{data.totals.pending_leaves}</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>Click to review requests</div>
            </div>
            <div className="zuzo-card" style={{ marginBottom: 0, cursor: 'pointer' }} onClick={() => navigate('/corrections')}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>PENDING CORRECTIONS</span>
                <ShieldCheck size={16} color="#7c3aed" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem' }}>{data.totals.pending_corrections}</div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>Disputes & lock overrides</div>
            </div>
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                <span style={{ fontSize: '0.78rem', fontWeight: 600, color: 'var(--text-muted)' }}>DEFAULTERS (&lt;{data.threshold_pct}%)</span>
                <AlertTriangle size={16} color="#dc2626" />
              </div>
              <div className="mono" style={{ fontSize: '1.7rem', fontWeight: 700, marginTop: '0.35rem', color: data.totals.defaulters_count > 0 ? '#dc2626' : '#16a34a' }}>
                {data.totals.defaulters_count}
              </div>
              <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>Policy threshold: {data.threshold_pct}%</div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.25rem' }}>
            {/* Class Metrics */}
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <h2 className="zuzo-card-title" style={{ marginBottom: '0.25rem' }}>Department Classes Performance</h2>
              <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>Average cumulative attendance and threshold compliance</p>
              <div className="table-container">
                <table className="zuzo-table">
                  <thead>
                    <tr>
                      <th>Class / Section</th>
                      <th>Students</th>
                      <th>Avg Attendance</th>
                      <th>Defaulters</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.class_metrics.length === 0 ? (
                      <tr><td colSpan={4} style={{ color: 'var(--text-muted)' }}>No classes found in your department.</td></tr>
                    ) : (
                      data.class_metrics.map((c) => (
                        <tr key={c.class_id}>
                          <td><strong>{c.class_name}</strong></td>
                          <td>{c.student_count}</td>
                          <td>
                            <span className={`badge ${c.avg_attendance_pct >= data.threshold_pct ? 'badge-present' : 'badge-late'}`}>
                              {c.avg_attendance_pct}%
                            </span>
                          </td>
                          <td>{c.defaulters_count}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Teacher Workload */}
            <div className="zuzo-card" style={{ marginBottom: 0 }}>
              <h2 className="zuzo-card-title" style={{ marginBottom: '0.25rem' }}>Faculty Workload & Completion</h2>
              <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>Assigned subjects, weekly timetable slots, and logged sessions</p>
              <div className="table-container">
                <table className="zuzo-table">
                  <thead>
                    <tr>
                      <th>Teacher</th>
                      <th>Subjects</th>
                      <th>Weekly Slots</th>
                      <th>Sessions Held</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.teacher_workload.length === 0 ? (
                      <tr><td colSpan={4} style={{ color: 'var(--text-muted)' }}>No department teachers registered yet.</td></tr>
                    ) : (
                      data.teacher_workload.map((w) => (
                        <tr key={w.teacher_user_id}>
                          <td><strong>{w.teacher_username}</strong></td>
                          <td>{w.assigned_subjects}</td>
                          <td>{w.weekly_slots}</td>
                          <td>{w.completed_sessions}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>
            </div>
          </div>

          {/* Defaulters */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h2 className="zuzo-card-title" style={{ marginBottom: '0.25rem' }}>Department Defaulter Watchlist (&lt;{data.threshold_pct}%)</h2>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>Students below institutional attendance threshold inside your department</p>
            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Roll No.</th>
                    <th>Student Name</th>
                    <th>Class</th>
                    <th>Attended / Sessions</th>
                    <th>Percentage</th>
                  </tr>
                </thead>
                <tbody>
                  {data.defaulters.length === 0 ? (
                    <tr><td colSpan={5} style={{ color: 'var(--text-muted)' }}>All students meet the {data.threshold_pct}% threshold!</td></tr>
                  ) : (
                    data.defaulters.map((d) => (
                      <tr key={`${d.class_id}-${d.mssv}`}>
                        <td className="mono"><strong>{d.mssv}</strong></td>
                        <td>{d.full_name}</td>
                        <td>{d.class_name}</td>
                        <td>{d.attended} / {d.total_sessions}</td>
                        <td><span className="badge badge-absent">{d.percentage}%</span></td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
};

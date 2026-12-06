import React, { useCallback, useEffect, useState } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { ShieldCheck, Lock, Unlock, CheckCircle, XCircle, Send } from 'lucide-react';

interface CorrectionRow {
  id: number;
  student_id: number;
  mssv: string;
  full_name: string;
  class_id: number;
  class_name: string;
  subject_id?: number | null;
  subject_name?: string | null;
  session_date: string;
  current_status?: string | null;
  requested_status: string;
  reason: string;
  request_type: string;
  requested_by: string;
  requested_by_role: string;
  status: string;
  reviewed_by?: string | null;
  review_note?: string | null;
  created_at: string;
}

interface RosterStudent {
  id: number;
  mssv: string;
  full_name: string;
}

interface SubjectRow {
  id: number;
  class_id: number;
  subject_name: string;
}

export const Corrections: React.FC = () => {
  const { user, classes, selectedClassId, fetchWithAuth } = useApp();
  const canApprove = user?.role === 'admin' || user?.role === 'hod';

  const [corrections, setCorrections] = useState<CorrectionRow[]>([]);
  const [statusFilter, setStatusFilter] = useState<string>('PENDING');
  const [searchTerm, setSearchTerm] = useState<string>('');
  const [roster, setRoster] = useState<RosterStudent[]>([]);
  const [subjects, setSubjects] = useState<SubjectRow[]>([]);

  const [reqClassId, setReqClassId] = useState<number | ''>(selectedClassId || '');
  const [reqStudentId, setReqStudentId] = useState<number | ''>('');
  const [reqSubjectId, setReqSubjectId] = useState<number | ''>('');
  const [reqDate, setReqDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [reqStatus, setReqStatus] = useState('PRESENT');
  const [reqReason, setReqReason] = useState('');

  const [lockClassId, setLockClassId] = useState<number | ''>(selectedClassId || '');
  const [lockSubjectId, setLockSubjectId] = useState<number | ''>('');
  const [lockDate, setLockDate] = useState(() => new Date().toISOString().slice(0, 10));

  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadCorrections = useCallback(async () => {
    setError(null);
    try {
      const q = statusFilter ? `?status=${statusFilter}` : '';
      const res = await fetchWithAuth<{ corrections: CorrectionRow[] }>(`/api/corrections${q}`);
      setCorrections(res.corrections || []);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load correction requests.'));
    }
  }, [fetchWithAuth, statusFilter]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      if (!active) return;
      await loadCorrections();
    };
    void init();
    return () => {
      active = false;
    };
  }, [loadCorrections]);

  useEffect(() => {
    if (!reqClassId) return;
    let active = true;
    const loadScopeData = async () => {
      try {
        const [rRes, sRes] = await Promise.all([
          fetchWithAuth<{ students: RosterStudent[] }>(`/api/classes/${reqClassId}/roster`),
          fetchWithAuth<{ subjects: SubjectRow[] }>(`/api/classes/${reqClassId}/subjects`),
        ]);
        if (!active) return;
        setRoster(rRes.students || []);
        setSubjects(sRes.subjects || []);
      } catch {
        // Non-blocking
      }
    };
    void loadScopeData();
    return () => {
      active = false;
    };
  }, [reqClassId, fetchWithAuth]);

  const handleSubmitCorrection = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!reqClassId || !reqStudentId) return;
    try {
      await fetchWithAuth('/api/corrections', {
        method: 'POST',
        body: JSON.stringify({
          student_id: Number(reqStudentId),
          class_id: Number(reqClassId),
          subject_id: reqSubjectId ? Number(reqSubjectId) : null,
          date: reqDate,
          requested_status: reqStatus,
          reason: reqReason,
        }),
      });
      setReqReason('');
      setFeedback('Attendance correction request submitted for HOD/Admin approval.');
      setError(null);
      await loadCorrections();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not submit correction request.'));
    }
  };

  const handleReview = async (id: number, decision: 'APPROVED' | 'REJECTED') => {
    try {
      await fetchWithAuth(`/api/corrections/${id}/review`, {
        method: 'POST',
        body: JSON.stringify({ decision, review_note: `${decision} via portal` }),
      });
      setFeedback(`Request #${id} ${decision.toLowerCase()}.`);
      setError(null);
      await loadCorrections();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to process correction review.'));
    }
  };

  const handleSessionLock = async (locked: boolean) => {
    if (!lockClassId) return;
    try {
      await fetchWithAuth(`/api/classes/${lockClassId}/attendance/lock`, {
        method: 'POST',
        body: JSON.stringify({
          date: lockDate,
          subject_id: lockSubjectId ? Number(lockSubjectId) : null,
          locked,
        }),
      });
      setFeedback(`Attendance session ${locked ? 'locked' : 'unlocked'} for ${lockDate}.`);
      setError(null);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to update session lock state.'));
    }
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div>
        <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          Audit & Register Governance
        </span>
        <h1 className="font-display" style={{ margin: '0.2rem 0 0 0', fontSize: '2.1rem' }}>Attendance Corrections, Student Disputes & Session Locks</h1>
      </div>

      {error && <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', borderColor: 'rgba(197, 34, 31, 0.2)', color: 'var(--danger)', marginBottom: 0 }}>{error}</div>}
      {feedback && <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', borderColor: 'rgba(19, 115, 51, 0.2)', color: 'var(--success)', marginBottom: 0 }}>{feedback}</div>}

      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(360px, 1fr))', gap: '1.25rem' }}>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Send size={18} color="var(--primary)" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Request Attendance Correction</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Submit an audited change request (required when a session is locked)</p>
          <form onSubmit={handleSubmitCorrection} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.6rem', marginTop: '0.75rem' }}>
            <select className="form-input" value={reqClassId} onChange={(e) => { setReqClassId(e.target.value ? Number(e.target.value) : ''); setReqStudentId(''); }} required>
              <option value="">-- Class --</option>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.class_name}</option>)}
            </select>
            <select className="form-input" value={reqStudentId} onChange={(e) => setReqStudentId(e.target.value ? Number(e.target.value) : '')} required>
              <option value="">-- Student --</option>
              {roster.map((s) => <option key={s.id} value={s.id}>{s.mssv} · {s.full_name}</option>)}
            </select>
            <select className="form-input" value={reqSubjectId} onChange={(e) => setReqSubjectId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">General / All</option>
              {subjects.map((s) => <option key={s.id} value={s.id}>{s.subject_name}</option>)}
            </select>
            <input className="form-input" type="date" value={reqDate} onChange={(e) => setReqDate(e.target.value)} required />
            <select className="form-input" value={reqStatus} onChange={(e) => setReqStatus(e.target.value)}>
              <option value="PRESENT">PRESENT</option>
              <option value="LATE">LATE</option>
              <option value="ABSENT">ABSENT</option>
            </select>
            <input className="form-input" placeholder="Justification reason..." value={reqReason} onChange={(e) => setReqReason(e.target.value)} required />
            <button type="submit" className="btn btn-primary" style={{ gridColumn: '1 / -1' }}>Submit Correction Request</button>
          </form>
        </div>

        {canApprove && (
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
              <ShieldCheck size={18} color="#7c3aed" />
              <h2 className="zuzo-card-title" style={{ margin: 0 }}>Session Finalization & Lock Control</h2>
            </div>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Lock finalized sessions so teachers cannot directly overwrite historical registers</p>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.6rem', marginTop: '0.75rem' }}>
              <select className="form-input" value={lockClassId} onChange={(e) => setLockClassId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">-- Select Class --</option>
                {classes.map((c) => <option key={c.id} value={c.id}>{c.class_name}</option>)}
              </select>
              <select className="form-input" value={lockSubjectId} onChange={(e) => setLockSubjectId(e.target.value ? Number(e.target.value) : '')}>
                <option value="">General Session</option>
                {subjects.map((s) => <option key={s.id} value={s.id}>{s.subject_name}</option>)}
              </select>
              <input className="form-input" type="date" value={lockDate} onChange={(e) => setLockDate(e.target.value)} style={{ gridColumn: '1 / -1' }} />
              <button type="button" className="btn btn-danger" onClick={() => void handleSessionLock(true)} style={{ gap: '0.4rem' }}>
                <Lock size={15} /> Lock Session
              </button>
              <button type="button" className="btn" onClick={() => void handleSessionLock(false)} style={{ gap: '0.4rem' }}>
                <Unlock size={15} /> Unlock Session
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Queue Table */}
      <div className="zuzo-card" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem' }}>
          <div>
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Correction & Student Dispute Queue</h2>
            <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Approved corrections automatically update attendance records and audit logs</p>
          </div>
          <div style={{ display: 'flex', gap: '0.45rem', flexWrap: 'wrap', alignItems: 'center' }}>
            <input
              type="text"
              className="form-input"
              placeholder="Search Roll No. or Name..."
              value={searchTerm}
              onChange={(e) => setSearchTerm(e.target.value)}
              style={{ width: '210px', height: '32px', fontSize: '0.82rem' }}
            />
            {['PENDING', 'APPROVED', 'REJECTED', ''].map((st) => (
              <button
                key={st || 'ALL'}
                type="button"
                className={`btn ${statusFilter === st ? 'btn-primary' : ''}`}
                style={{ padding: '0.35rem 0.7rem', fontSize: '0.8rem' }}
                onClick={() => setStatusFilter(st)}
              >
                {st || 'ALL'}
              </button>
            ))}
          </div>
        </div>

        <div className="table-container" style={{ marginTop: '0.85rem' }}>
          <table className="zuzo-table">
            <thead>
              <tr>
                <th>Date</th>
                <th>Student</th>
                <th>Class / Subject</th>
                <th>Requested Status</th>
                <th>Type & Origin</th>
                <th>Reason</th>
                <th>Status</th>
                {canApprove && <th>Actions</th>}
              </tr>
            </thead>
            <tbody>
              {corrections.length === 0 ? (
                <tr><td colSpan={canApprove ? 8 : 7} style={{ color: 'var(--text-muted)' }}>No correction or dispute records in this view.</td></tr>
              ) : (
                corrections
                  .filter((c) => {
                    const q = searchTerm.trim().toLowerCase();
                    return !q || c.mssv.toLowerCase().includes(q) || c.full_name.toLowerCase().includes(q);
                  })
                  .map((c) => (
                  <tr key={c.id}>
                    <td className="mono">{c.session_date}</td>
                    <td><strong>{c.full_name}</strong><div className="mono" style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{c.mssv}</div></td>
                    <td>{c.class_name}{c.subject_name ? ` · ${c.subject_name}` : ''}</td>
                    <td><span className="badge badge-late">{c.requested_status}</span></td>
                    <td>{c.request_type}<div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>by {c.requested_by} ({c.requested_by_role})</div></td>
                    <td style={{ maxWidth: '240px' }}>{c.reason}</td>
                    <td>
                      <span className={`badge ${c.status === 'APPROVED' ? 'badge-present' : c.status === 'REJECTED' ? 'badge-absent' : 'badge-late'}`}>
                        {c.status}
                      </span>
                    </td>
                    {canApprove && (
                      <td>
                        {c.status === 'PENDING' ? (
                          <div style={{ display: 'flex', gap: '0.35rem' }}>
                            <button type="button" className="btn btn-primary" style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem' }} onClick={() => void handleReview(c.id, 'APPROVED')}>
                              <CheckCircle size={13} /> Approve
                            </button>
                            <button type="button" className="btn btn-danger" style={{ padding: '0.25rem 0.5rem', fontSize: '0.75rem' }} onClick={() => void handleReview(c.id, 'REJECTED')}>
                              <XCircle size={13} /> Reject
                            </button>
                          </div>
                        ) : (
                          <span style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>{c.reviewed_by || 'Reviewed'}</span>
                        )}
                      </td>
                    )}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};

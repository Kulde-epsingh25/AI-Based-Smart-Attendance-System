import React, { useCallback, useEffect, useState } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { AttachmentPreviewModal } from '../components/AttachmentPreviewModal';
import { Check, Eye, FileText, RefreshCw, X, ArrowUpRight } from 'lucide-react';

interface LeaveRequestItem {
  id: number;
  student_id: number;
  mssv: string;
  full_name: string;
  class_id: number | null;
  class_name: string | null;
  subject_id: number | null;
  subject_name: string | null;
  leave_type: string;
  title: string;
  reason: string;
  start_date: string;
  end_date: string;
  has_attachment: boolean;
  attachment_name: string | null;
  attachment_mime: string | null;
  status: 'PENDING' | 'APPROVED' | 'REJECTED';
  reviewer_username: string | null;
  reviewer_note: string | null;
  reviewed_at: string | null;
  escalated_to_admin?: boolean;
  escalation_note?: string | null;
  created_at: string;
}

interface LeaveCounts {
  PENDING: number;
  APPROVED: number;
  REJECTED: number;
  TOTAL: number;
}

export const Leaves: React.FC = () => {
  const { user, selectedClassId, fetchWithAuth } = useApp();

  const [statusFilter, setStatusFilter] = useState<string>('ALL');
  const [scopeSelectedClass, setScopeSelectedClass] = useState<boolean>(false);
  const [escalatedOnly, setEscalatedOnly] = useState<boolean>(false);
  const [leaveSearch, setLeaveSearch] = useState<string>('');

  const [leaves, setLeaves] = useState<LeaveRequestItem[]>([]);
  const [counts, setCounts] = useState<LeaveCounts>({ PENDING: 0, APPROVED: 0, REJECTED: 0, TOTAL: 0 });
  const [notesById, setNotesById] = useState<Record<number, string>>({});

  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [submittingId, setSubmittingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [previewLeave, setPreviewLeave] = useState<LeaveRequestItem | null>(null);

  const buildUrl = useCallback(() => {
    const params = new URLSearchParams();
    if (statusFilter !== 'ALL') params.set('status', statusFilter);
    if (scopeSelectedClass && selectedClassId) params.set('class_id', String(selectedClassId));
    if (escalatedOnly) params.set('escalated_only', 'true');
    const qs = params.toString();
    return qs ? `/api/leaves?${qs}` : '/api/leaves';
  }, [statusFilter, scopeSelectedClass, escalatedOnly, selectedClassId]);

  const fetchLeaves = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const res = await fetchWithAuth<{ leaves: LeaveRequestItem[]; counts: LeaveCounts }>(buildUrl());
      setLeaves(res.leaves);
      setCounts(res.counts);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load student leave requests.'));
    } finally {
      setIsLoading(false);
    }
  }, [fetchWithAuth, buildUrl]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const res = await fetchWithAuth<{ leaves: LeaveRequestItem[]; counts: LeaveCounts }>(buildUrl());
        if (!active) return;
        setLeaves(res.leaves);
        setCounts(res.counts);
        setError(null);
      } catch (err: unknown) {
        if (!active) return;
        setError(getErrorMessage(err, 'Failed to load student leave requests.'));
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [fetchWithAuth, buildUrl]);

  const handleReview = async (leaveId: number, decision: 'APPROVED' | 'REJECTED') => {
    setSubmittingId(leaveId);
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/leaves/${leaveId}/review`, {
        method: 'POST',
        body: JSON.stringify({
          decision,
          reviewer_note: notesById[leaveId] || null,
        }),
      });
      setSuccess(`Leave request #${leaveId} marked as ${decision}.`);
      await fetchLeaves();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to submit leave decision.'));
    } finally {
      setSubmittingId(null);
    }
  };

  const handleEscalate = async (leaveId: number) => {
    setSubmittingId(leaveId);
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/leaves/${leaveId}/escalate`, {
        method: 'POST',
        body: JSON.stringify({
          escalation_note: notesById[leaveId] || 'Escalated for Super Admin review',
        }),
      });
      setSuccess(`Leave request #${leaveId} escalated to Super Admin.`);
      await fetchLeaves();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to escalate leave request.'));
    } finally {
      setSubmittingId(null);
    }
  };

  const getBadgeClass = (st: string) => {
    const lower = st.toLowerCase();
    if (lower === 'approved') return 'badge badge-present';
    if (lower === 'pending') return 'badge badge-late';
    return 'badge badge-absent';
  };

  return (
    <div>
      {/* Header */}
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', marginBottom: '1.75rem' }}>
        <div>
          <h1 className="font-display" style={{ fontSize: '2.4rem', fontWeight: 500 }}>
            Student Leave Requests
          </h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>
            Inspect attached proof documents inline without downloading and approve or reject leave applications.
          </p>
        </div>

        <button
          type="button"
          className="btn btn-primary"
          onClick={() => void fetchLeaves()}
          disabled={isLoading}
          style={{ gap: '0.4rem' }}
        >
          <RefreshCw size={15} className={isLoading ? 'spin' : ''} />
          Refresh
        </button>
      </div>

      {success && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', color: 'var(--success)', padding: '0.9rem 1rem', marginBottom: '1.25rem' }}>
          {success}
        </div>
      )}
      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', color: 'var(--danger)', padding: '0.9rem 1rem', marginBottom: '1.25rem' }}>
          {error}
        </div>
      )}

      {/* KPI Row */}
      <div className="grid-3" style={{ gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem', marginBottom: '1.5rem' }}>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Pending Review</div>
          <div className="mono" style={{ fontSize: '1.85rem', fontWeight: 700, color: 'var(--warning)' }}>{counts.PENDING}</div>
        </div>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Approved</div>
          <div className="mono" style={{ fontSize: '1.85rem', fontWeight: 700, color: 'var(--success)' }}>{counts.APPROVED}</div>
        </div>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Rejected</div>
          <div className="mono" style={{ fontSize: '1.85rem', fontWeight: 700, color: 'var(--danger)' }}>{counts.REJECTED}</div>
        </div>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ fontSize: '0.72rem', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' }}>Total Applications</div>
          <div className="mono" style={{ fontSize: '1.85rem', fontWeight: 700 }}>{counts.TOTAL}</div>
        </div>
      </div>

      {/* Filters */}
      <div className="zuzo-card" style={{ marginBottom: '1.5rem', display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem' }}>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
          {(['ALL', 'PENDING', 'APPROVED', 'REJECTED'] as const).map((st) => (
            <button
              key={st}
              type="button"
              className={`btn ${statusFilter === st ? 'btn-primary' : ''}`}
              onClick={() => setStatusFilter(st)}
              style={{ height: '34px', fontSize: '0.82rem', padding: '0 0.85rem' }}
            >
              {st}
            </button>
          ))}
        </div>

        <div style={{ display: 'flex', gap: '1rem', alignItems: 'center', flexWrap: 'wrap' }}>
          <input
            type="text"
            className="form-input"
            placeholder="Search Roll No. or Name..."
            value={leaveSearch}
            onChange={(e) => setLeaveSearch(e.target.value)}
            style={{ width: '220px', height: '34px', fontSize: '0.84rem' }}
          />
          {user?.role === 'admin' && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.85rem', cursor: 'pointer', fontWeight: 600 }}>
              <input
                type="checkbox"
                checked={escalatedOnly}
                onChange={(e) => setEscalatedOnly(e.target.checked)}
              />
              Escalated to Admin only
            </label>
          )}
          {selectedClassId && (
            <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.85rem', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={scopeSelectedClass}
                onChange={(e) => setScopeSelectedClass(e.target.checked)}
              />
              Show selected class only
            </label>
          )}
        </div>
      </div>

      {/* Applications Table */}
      <div className="zuzo-card" style={{ marginBottom: 0 }}>
        <div className="table-container">
          <table className="zuzo-table">
            <thead>
              <tr>
                <th>Student</th>
                <th>Dates & Scope</th>
                <th>Leave Details</th>
                <th>Attached File</th>
                <th>Decision & Remarks</th>
                <th style={{ textAlign: 'right' }}>Status</th>
              </tr>
            </thead>
            <tbody>
              {leaves
                .filter((lv) => {
                  const q = leaveSearch.trim().toLowerCase();
                  return !q || lv.mssv.toLowerCase().includes(q) || lv.full_name.toLowerCase().includes(q);
                })
                .map((lv) => (
                <tr key={lv.id}>
                  <td>
                    <div style={{ fontWeight: 700 }}>{lv.full_name}</div>
                    <div className="mono" style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                      {lv.mssv}
                    </div>
                  </td>
                  <td>
                    <div className="mono" style={{ fontSize: '0.82rem', fontWeight: 600 }}>
                      {lv.start_date === lv.end_date ? lv.start_date : `${lv.start_date} → ${lv.end_date}`}
                    </div>
                    <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)' }}>
                      {lv.class_name || 'Class'}{lv.subject_name ? ` · ${lv.subject_name}` : ' · All Subjects'}
                    </div>
                  </td>
                  <td style={{ maxWidth: '300px' }}>
                    <div style={{ fontWeight: 600 }}>
                      <span className="mono" style={{ fontSize: '0.72rem', color: 'var(--primary)', marginRight: '0.4rem' }}>
                        [{lv.leave_type}]
                      </span>
                      {lv.title}
                    </div>
                    <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                      {lv.reason}
                    </div>
                  </td>
                  <td>
                    {lv.has_attachment && lv.attachment_name ? (
                      <button
                        type="button"
                        className="btn"
                        style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.65rem', gap: '0.35rem', borderColor: 'var(--primary)', color: 'var(--primary)' }}
                        onClick={() => setPreviewLeave(lv)}
                      >
                        <Eye size={14} /> View File
                      </button>
                    ) : (
                      <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem', display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                        <FileText size={13} /> None
                      </span>
                    )}
                  </td>
                  <td>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '0.4rem', minWidth: '210px' }}>
                      <input
                        type="text"
                        className="form-input"
                        placeholder={lv.reviewer_note || 'Optional remark for student...'}
                        value={notesById[lv.id] ?? ''}
                        onChange={(e) =>
                          setNotesById((prev) => ({ ...prev, [lv.id]: e.target.value }))
                        }
                        style={{ height: '30px', fontSize: '0.78rem', padding: '0 0.5rem' }}
                      />
                      <div style={{ display: 'flex', gap: '0.4rem' }}>
                        <button
                          type="button"
                          className="btn"
                          style={{
                            height: '28px',
                            fontSize: '0.75rem',
                            padding: '0 0.55rem',
                            gap: '0.25rem',
                            backgroundColor: 'var(--success-bg)',
                            color: 'var(--success)',
                            borderColor: 'var(--success)',
                          }}
                          disabled={submittingId === lv.id}
                          onClick={() => void handleReview(lv.id, 'APPROVED')}
                        >
                          <Check size={13} /> Approve
                        </button>
                        <button
                          type="button"
                          className="btn btn-danger"
                          style={{ height: '28px', fontSize: '0.75rem', padding: '0 0.55rem', gap: '0.25rem' }}
                          disabled={submittingId === lv.id}
                          onClick={() => void handleReview(lv.id, 'REJECTED')}
                        >
                          <X size={13} /> Reject
                        </button>
                        {user?.role !== 'admin' && lv.status === 'PENDING' && !lv.escalated_to_admin && (
                          <button
                            type="button"
                            className="btn"
                            style={{ height: '28px', fontSize: '0.75rem', padding: '0 0.55rem', gap: '0.25rem' }}
                            disabled={submittingId === lv.id}
                            onClick={() => void handleEscalate(lv.id)}
                            title="Escalate to Super Admin"
                          >
                            <ArrowUpRight size={13} /> Escalate
                          </button>
                        )}
                      </div>
                    </div>
                  </td>
                  <td style={{ textAlign: 'right' }}>
                    <span className={getBadgeClass(lv.status)}>{lv.status}</span>
                    {lv.escalated_to_admin && (
                      <div style={{ fontSize: '0.7rem', color: 'var(--primary)', fontWeight: 700, marginTop: '0.2rem' }}>
                        ESCALATED
                      </div>
                    )}
                    {lv.reviewer_username && (
                      <div style={{ fontSize: '0.72rem', color: 'var(--text-muted)', marginTop: '0.2rem' }}>
                        by {lv.reviewer_username}
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {leaves.length === 0 && !isLoading && (
                <tr>
                  <td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                    No student leave applications match the current filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Inline File Preview Modal */}
      {previewLeave && previewLeave.attachment_name && (
        <AttachmentPreviewModal
          leaveId={previewLeave.id}
          attachmentName={previewLeave.attachment_name}
          attachmentMime={previewLeave.attachment_mime}
          onClose={() => setPreviewLeave(null)}
        />
      )}
    </div>
  );
};

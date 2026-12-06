import React, { useEffect, useState, useCallback } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { Download, RefreshCw, Calendar, Users, Award, BookOpen, AlertTriangle } from 'lucide-react';

interface AttendanceRow {
  student_id?: number;
  mssv: string;
  full_name: string;
  time: string;
  status: string;
  manual_override?: boolean;
}

interface CumulativeRow {
  student_id: number;
  mssv: string;
  full_name: string;
  joining_date: string | null;
  total_sessions: number;
  present: number;
  late: number;
  on_leave: number;
  absent: number;
  attended: number;
  percentage: number;
  is_defaulter: boolean;
}

export const Reports: React.FC = () => {
  const { selectedClassId, fetchWithAuth, user } = useApp();
  const isHodOrAdmin = user?.role === 'admin' || user?.role === 'hod';
  const [reportTab, setReportTab] = useState<'daily' | 'cumulative'>('daily');

  const [rows, setRows] = useState<AttendanceRow[]>([]);
  const [summary, setSummary] = useState({ present: 0, late: 0, absent: 0, unknown: 0, total: 0 });
  const [targetDate, setTargetDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [deadlineHour, setDeadlineHour] = useState(8);
  const [deadlineMinute, setDeadlineMinute] = useState(0);

  const [subjects, setSubjects] = useState<{ id: number; subject_name: string; subject_code: string | null }[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState<string>('');

  // Cumulative date-range report
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>(() => new Date().toISOString().slice(0, 10));
  const [defaultersOnly, setDefaultersOnly] = useState<boolean>(false);
  const [cumulativeRows, setCumulativeRows] = useState<CumulativeRow[]>([]);
  const [studentSearch, setStudentSearch] = useState<string>('');

  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const fetchReportData = useCallback(async () => {
    if (!selectedClassId) return;
    setIsLoading(true);
    setError(null);
    try {
      const subQuery = selectedSubjectId ? `&subject_id=${selectedSubjectId}` : '';
      const dailyUrl = `/api/classes/${selectedClassId}/attendance/daily?date=${targetDate}&deadline_hour=${deadlineHour}&deadline_minute=${deadlineMinute}${subQuery}`;
      const cumParams = new URLSearchParams();
      if (selectedSubjectId) cumParams.set('subject_id', selectedSubjectId);
      if (startDate) cumParams.set('start_date', startDate);
      if (endDate) cumParams.set('end_date', endDate);
      const cumQs = cumParams.toString();
      const cumUrl = `/api/classes/${selectedClassId}/reports/summary${cumQs ? `?${cumQs}` : ''}`;

      const [dailyData, cumData] = await Promise.all([
        fetchWithAuth<{
          rows: AttendanceRow[];
          summary: { present: number; late: number; absent: number; unknown: number; total: number };
        }>(dailyUrl),
        fetchWithAuth<{ rows: CumulativeRow[] }>(cumUrl),
      ]);
      setRows(dailyData.rows);
      setSummary(dailyData.summary);
      setCumulativeRows(cumData.rows);
    } catch (err: unknown) {
      console.error(err);
      setError(getErrorMessage(err, 'Failed to load attendance report data.'));
    } finally {
      setIsLoading(false);
    }
  }, [selectedClassId, selectedSubjectId, targetDate, deadlineHour, deadlineMinute, startDate, endDate, fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const loadSubjects = async () => {
      if (!selectedClassId) {
        setSubjects([]);
        setSelectedSubjectId('');
        return;
      }
      try {
        const subRes = await fetchWithAuth<{ subjects: { id: number; subject_name: string; subject_code: string | null }[] }>(
          `/api/classes/${selectedClassId}/subjects`
        );
        if (!active) return;
        setSubjects(subRes.subjects);
        setSelectedSubjectId(subRes.subjects.length > 0 ? String(subRes.subjects[0].id) : '');
      } catch (err) {
        console.error('Failed to load subjects:', err);
      }
    };
    void loadSubjects();
    return () => {
      active = false;
    };
  }, [selectedClassId, fetchWithAuth]);

  useEffect(() => {
    if (!selectedClassId) return;
    let active = true;
    const load = async () => {
      try {
        const subQuery = selectedSubjectId ? `&subject_id=${selectedSubjectId}` : '';
        const dailyUrl = `/api/classes/${selectedClassId}/attendance/daily?date=${targetDate}&deadline_hour=${deadlineHour}&deadline_minute=${deadlineMinute}${subQuery}`;
        const cumParams = new URLSearchParams();
        if (selectedSubjectId) cumParams.set('subject_id', selectedSubjectId);
        if (startDate) cumParams.set('start_date', startDate);
        if (endDate) cumParams.set('end_date', endDate);
        const cumQs = cumParams.toString();
        const cumUrl = `/api/classes/${selectedClassId}/reports/summary${cumQs ? `?${cumQs}` : ''}`;

        const [dailyData, cumData] = await Promise.all([
          fetchWithAuth<{
            rows: AttendanceRow[];
            summary: { present: number; late: number; absent: number; unknown: number; total: number };
          }>(dailyUrl),
          fetchWithAuth<{ rows: CumulativeRow[] }>(cumUrl),
        ]);
        if (!active) return;
        setRows(dailyData.rows);
        setSummary(dailyData.summary);
        setCumulativeRows(cumData.rows);
        setError(null);
      } catch (err: unknown) {
        if (!active) return;
        console.error(err);
        setError(getErrorMessage(err, 'Failed to load attendance report data.'));
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [selectedClassId, selectedSubjectId, targetDate, deadlineHour, deadlineMinute, startDate, endDate, fetchWithAuth]);

  const handleManualOverride = async (mssv: string, fullName: string, nextStatus: 'PRESENT' | 'LATE' | 'ABSENT') => {
    if (!selectedClassId) return;
    setError(null);
    setNotice(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/attendance/manual`, {
        method: 'POST',
        body: JSON.stringify({
          mssv,
          status: nextStatus,
          date: targetDate,
          subject_id: selectedSubjectId ? Number(selectedSubjectId) : null,
          reason: 'Manual adjustment by teacher',
        }),
      });
      setNotice(`Marked ${fullName} (${mssv}) as ${nextStatus} for ${targetDate}.`);
      await fetchReportData();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to update student attendance.'));
    }
  };

  const handleToggleLock = async (locked: boolean) => {
    if (!selectedClassId) return;
    setError(null);
    setNotice(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/attendance/lock`, {
        method: 'POST',
        body: JSON.stringify({
          date: targetDate,
          subject_id: selectedSubjectId ? Number(selectedSubjectId) : null,
          locked,
        }),
      });
      setNotice(`Attendance session ${locked ? 'locked' : 'unlocked'} for ${targetDate}.`);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to update session lock.'));
    }
  };

  const handleExportCSV = async () => {
    if (!selectedClassId) return;
    try {
      if (reportTab === 'cumulative') {
        const params = new URLSearchParams();
        if (selectedSubjectId) params.set('subject_id', selectedSubjectId);
        if (startDate) params.set('start_date', startDate);
        if (endDate) params.set('end_date', endDate);
        const qs = params.toString();
        const res = await fetchWithAuth<Response>(`/api/classes/${selectedClassId}/reports/summary.csv${qs ? `?${qs}` : ''}`);
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `cumulative_report_class_${selectedClassId}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      } else {
        const subQuery = selectedSubjectId ? `?subject_id=${selectedSubjectId}` : '';
        const res = await fetchWithAuth<Response>(`/api/classes/${selectedClassId}/attendance/export.csv${subQuery}`);
        const blob = await res.blob();
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `attendance_report_class_${selectedClassId}.csv`;
        document.body.appendChild(a);
        a.click();
        a.remove();
        window.URL.revokeObjectURL(url);
      }
    } catch {
      setError('Failed to export CSV report.');
    }
  };

  if (!selectedClassId) {
    return (
      <div className="zuzo-card" style={{ minHeight: '400px', display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
        <div>
          <span style={{ fontSize: '3rem', opacity: 0.1, display: 'block', marginBottom: '1rem' }}>🎓</span>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '2rem', fontWeight: 500, marginBottom: '0.5rem' }}>No Class Selected</h2>
          <p style={{ color: 'var(--text-muted)' }}>Please select a class from the top navigation bar to view attendance reports.</p>
        </div>
      </div>
    );
  }

  const displayedCumulative = defaultersOnly
    ? cumulativeRows.filter((r) => r.is_defaulter)
    : cumulativeRows;

  return (
    <div>
      {/* Page Header */}
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '1rem', marginBottom: '1.5rem' }}>
        <div>
          <h1 className="font-display" style={{ fontSize: '2.5rem', fontWeight: 500 }}>Attendance Reports</h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>Review daily sessions with manual overrides or generate cumulative semester &amp; defaulter reports.</p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', marginLeft: 'auto', alignItems: 'center' }}>
          <select
            className="form-input"
            value={selectedSubjectId}
            onChange={(e) => setSelectedSubjectId(e.target.value)}
            style={{ width: '210px', height: '36px', fontSize: '0.85rem', padding: '0 0.5rem' }}
          >
            <option value="">{subjects.length > 0 ? 'All Subjects' : 'General Class Session'}</option>
            {subjects.map((sub) => (
              <option key={sub.id} value={String(sub.id)}>
                {sub.subject_name}{sub.subject_code ? ` (${sub.subject_code})` : ''}
              </option>
            ))}
          </select>

          <button onClick={fetchReportData} className="btn" style={{ gap: '0.35rem' }} disabled={isLoading}>
            <RefreshCw size={16} />
            Refresh
          </button>
          <button onClick={handleExportCSV} className="btn btn-primary" style={{ gap: '0.35rem' }} disabled={isLoading}>
            <Download size={16} />
            Export CSV Report
          </button>
        </div>
      </div>

      {/* Report Mode Tabs */}
      <div style={{ display: 'flex', gap: '0.75rem', marginBottom: '1.5rem' }}>
        <button
          type="button"
          className={`btn ${reportTab === 'daily' ? 'btn-primary' : ''}`}
          onClick={() => setReportTab('daily')}
        >
          Daily Session &amp; Manual Correction
        </button>
        <button
          type="button"
          className={`btn ${reportTab === 'cumulative' ? 'btn-primary' : ''}`}
          onClick={() => setReportTab('cumulative')}
        >
          Cumulative Date-Range &amp; Defaulters (&lt; 75%)
        </button>
      </div>

      {notice && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', color: 'var(--success)', padding: '0.9rem 1rem', marginBottom: '1.25rem' }}>
          {notice}
        </div>
      )}

      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', border: '1px solid rgba(197, 34, 31, 0.2)', color: 'var(--danger)', padding: '1rem', marginBottom: '1.5rem' }}>
          {error}
        </div>
      )}

      {reportTab === 'daily' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          {/* Daily Controls + Summary */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'center', marginBottom: '1.25rem', paddingBottom: '1rem', borderBottom: '1px solid var(--border)' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
                <span style={{ fontSize: '0.85rem', fontWeight: 600, color: 'var(--text-muted)' }}>Session Date:</span>
                <input
                  type="date"
                  className="form-input"
                  value={targetDate}
                  onChange={(e) => setTargetDate(e.target.value)}
                  style={{ height: '34px', width: '155px', fontSize: '0.85rem' }}
                />
              </div>

              <div style={{ display: 'flex', alignItems: 'center', gap: '0.35rem' }}>
                <span style={{ fontSize: '0.85rem', color: 'var(--text-muted)' }}>Late Cutoff:</span>
                <input
                  type="number"
                  value={deadlineHour}
                  onChange={(e) => setDeadlineHour(Math.min(23, Math.max(0, parseInt(e.target.value) || 0)))}
                  min={0}
                  max={23}
                  style={{ width: '48px', padding: '4px 6px', border: '1px solid var(--border)', borderRadius: '6px', background: 'var(--surface)', color: 'var(--text-primary)', textAlign: 'center', fontSize: '0.85rem' }}
                />
                <span style={{ color: 'var(--text-muted)' }}>:</span>
                <input
                  type="number"
                  value={deadlineMinute}
                  onChange={(e) => setDeadlineMinute(Math.min(59, Math.max(0, parseInt(e.target.value) || 0)))}
                  min={0}
                  max={59}
                  style={{ width: '48px', padding: '4px 6px', border: '1px solid var(--border)', borderRadius: '6px', background: 'var(--surface)', color: 'var(--text-primary)', textAlign: 'center', fontSize: '0.85rem' }}
                />
              </div>

              {isHodOrAdmin && (
                <div style={{ display: 'flex', gap: '0.4rem', marginLeft: 'auto' }}>
                  <button type="button" className="btn btn-danger" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => void handleToggleLock(true)}>
                    Lock Session
                  </button>
                  <button type="button" className="btn" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => void handleToggleLock(false)}>
                    Unlock Session
                  </button>
                </div>
              )}
            </div>

            <div className="grid-3" style={{ gridTemplateColumns: 'repeat(4, 1fr)', gap: '1rem', marginBottom: 0 }}>
              <div style={{ borderRight: '1px solid var(--border)', paddingRight: '1rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>
                  <Users size={14} /> Present
                </div>
                <div className="mono" style={{ fontSize: '2rem', fontWeight: 700, color: 'var(--success)', marginTop: '0.25rem' }}>{summary.present}</div>
              </div>

              <div style={{ borderRight: '1px solid var(--border)', paddingRight: '1rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>
                  <BookOpen size={14} /> Late
                </div>
                <div className="mono" style={{ fontSize: '2rem', fontWeight: 700, color: 'var(--warning)', marginTop: '0.25rem' }}>{summary.late}</div>
              </div>

              <div style={{ borderRight: '1px solid var(--border)', paddingRight: '1rem' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>
                  <Award size={14} /> Absent
                </div>
                <div className="mono" style={{ fontSize: '2rem', fontWeight: 700, color: 'var(--danger)', marginTop: '0.25rem' }}>{summary.absent}</div>
              </div>

              <div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', color: 'var(--text-muted)', fontSize: '0.75rem', fontWeight: 600, textTransform: 'uppercase' }}>
                  <Calendar size={14} /> Total
                </div>
                <div className="mono" style={{ fontSize: '2rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '0.25rem' }}>{summary.total}</div>
              </div>
            </div>
          </div>

          {/* Daily Table with Manual Mark Actions */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '0.75rem' }}>
              <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Daily Roster &amp; Teacher Manual Override ({targetDate})</h3>
              <input
                type="text"
                className="form-input"
                placeholder="Fast search by Roll No. or Name..."
                value={studentSearch}
                onChange={(e) => setStudentSearch(e.target.value)}
                style={{ width: '250px', height: '34px', fontSize: '0.84rem' }}
              />
            </div>

            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Student ID</th>
                    <th>Full Name</th>
                    <th>Check-in Time</th>
                    <th>Status</th>
                    <th style={{ textAlign: 'right' }}>Manual Adjustment</th>
                  </tr>
                </thead>
                <tbody>
                  {rows
                    .filter((row) => {
                      const q = studentSearch.trim().toLowerCase();
                      return !q || row.mssv.toLowerCase().includes(q) || row.full_name.toLowerCase().includes(q);
                    })
                    .map((row, idx) => (
                    <tr key={idx}>
                      <td className="mono">{row.mssv}</td>
                      <td style={{ fontWeight: 600 }}>
                        {row.full_name}
                        {row.manual_override && (
                          <span style={{ fontSize: '0.7rem', color: 'var(--text-muted)', marginLeft: '0.45rem' }}>(Manual)</span>
                        )}
                      </td>
                      <td className="mono">{row.time}</td>
                      <td>
                        <span className={`badge badge-${row.status.toLowerCase()}`}>
                          {row.status}
                        </span>
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', gap: '0.3rem' }}>
                          {(['PRESENT', 'LATE', 'ABSENT'] as const).map((st) => (
                            <button
                              key={st}
                              type="button"
                              className={`btn ${row.status === st ? 'btn-primary' : ''}`}
                              style={{ height: '26px', padding: '0 0.45rem', fontSize: '0.72rem' }}
                              onClick={() => void handleManualOverride(row.mssv, row.full_name, st)}
                            >
                              {st[0]}
                            </button>
                          ))}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {rows.length === 0 && !isLoading && (
                    <tr>
                      <td colSpan={5} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                        No students in this class yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {reportTab === 'cumulative' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0, display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'end', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '1rem', alignItems: 'end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">From Date</label>
                <input
                  type="date"
                  className="form-input"
                  value={startDate}
                  onChange={(e) => setStartDate(e.target.value)}
                  style={{ height: '36px', width: '165px' }}
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">To Date</label>
                <input
                  type="date"
                  className="form-input"
                  value={endDate}
                  onChange={(e) => setEndDate(e.target.value)}
                  style={{ height: '36px', width: '165px' }}
                />
              </div>
              <label style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem', fontSize: '0.85rem', cursor: 'pointer', height: '36px' }}>
                <input
                  type="checkbox"
                  checked={defaultersOnly}
                  onChange={(e) => setDefaultersOnly(e.target.checked)}
                />
                <AlertTriangle size={14} color="var(--danger)" /> Defaulters Only (&lt; 75%)
              </label>
              <input
                type="text"
                className="form-input"
                placeholder="Fast search Roll No. or Name..."
                value={studentSearch}
                onChange={(e) => setStudentSearch(e.target.value)}
                style={{ height: '36px', width: '230px', fontSize: '0.84rem' }}
              />
            </div>
            <div style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
              Showing <strong className="mono">{displayedCumulative.length}</strong> students
            </div>
          </div>

          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Cumulative Attendance Summary</h3>
            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Roll No</th>
                    <th>Full Name</th>
                    <th>Joined</th>
                    <th>Held</th>
                    <th>Present</th>
                    <th>Late</th>
                    <th>Leave</th>
                    <th>Absent</th>
                    <th>Attendance %</th>
                    <th style={{ textAlign: 'right' }}>Standing</th>
                  </tr>
                </thead>
                <tbody>
                  {displayedCumulative
                    .filter((r) => {
                      const q = studentSearch.trim().toLowerCase();
                      return !q || r.mssv.toLowerCase().includes(q) || r.full_name.toLowerCase().includes(q);
                    })
                    .map((r) => (
                    <tr key={r.student_id}>
                      <td className="mono">{r.mssv}</td>
                      <td style={{ fontWeight: 600 }}>{r.full_name}</td>
                      <td className="mono" style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>{r.joining_date || '--'}</td>
                      <td className="mono">{r.total_sessions}</td>
                      <td className="mono" style={{ color: 'var(--success)' }}>{r.present}</td>
                      <td className="mono" style={{ color: 'var(--warning)' }}>{r.late}</td>
                      <td className="mono" style={{ color: '#0d9488' }}>{r.on_leave}</td>
                      <td className="mono" style={{ color: 'var(--danger)' }}>{r.absent}</td>
                      <td className="mono" style={{ fontWeight: 700, color: r.is_defaulter ? 'var(--danger)' : 'var(--success)' }}>
                        {r.percentage}%
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <span className={`badge ${r.is_defaulter ? 'badge-absent' : 'badge-present'}`}>
                          {r.is_defaulter ? 'DEFAULTER' : 'ELIGIBLE'}
                        </span>
                      </td>
                    </tr>
                  ))}
                  {displayedCumulative.length === 0 && (
                    <tr>
                      <td colSpan={10} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                        No records match the current cumulative filters.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

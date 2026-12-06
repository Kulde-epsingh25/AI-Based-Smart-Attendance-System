import React, { useCallback, useEffect, useState } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { CalendarClock, Megaphone, Repeat, Trash2, Plus } from 'lucide-react';

interface TimetableSlot {
  id: number;
  class_id: number;
  class_name: string;
  subject_id: number;
  subject_name: string;
  subject_code?: string | null;
  teacher_user_id?: number | null;
  teacher_username?: string | null;
  day_of_week: number;
  start_time: string;
  end_time: string;
  room?: string | null;
}

interface SubstitutionRow {
  id: number;
  class_name: string;
  subject_name: string;
  original_teacher_username?: string | null;
  substitute_teacher_username: string;
  sub_date: string;
  reason?: string | null;
  status: string;
}

interface NoticeRow {
  id: number;
  title: string;
  body: string;
  target_role: string;
  department_name: string;
  class_name?: string | null;
  priority: string;
  created_by: string;
  created_at: string;
}

interface TeacherRow {
  id: number;
  username: string;
  role: string;
}

interface SubjectRow {
  id: number;
  class_id: number;
  subject_name: string;
  subject_code?: string | null;
}

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

export const Timetable: React.FC = () => {
  const { user, classes, selectedClassId, fetchWithAuth } = useApp();
  const canManageTimetable = user?.role === 'admin' || user?.role === 'hod';

  const [slots, setSlots] = useState<TimetableSlot[]>([]);
  const [subs, setSubs] = useState<SubstitutionRow[]>([]);
  const [notices, setNotices] = useState<NoticeRow[]>([]);
  const [teachers, setTeachers] = useState<TeacherRow[]>([]);
  const [subjects, setSubjects] = useState<SubjectRow[]>([]);

  const [error, setError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [slotClassId, setSlotClassId] = useState<number | ''>(selectedClassId || '');
  const [slotSubjectId, setSlotSubjectId] = useState<number | ''>('');
  const [slotDay, setSlotDay] = useState<number>(0);
  const [slotStart, setSlotStart] = useState('09:00');
  const [slotEnd, setSlotEnd] = useState('10:00');
  const [slotTeacherId, setSlotTeacherId] = useState<number | ''>('');
  const [slotRoom, setSlotRoom] = useState('');

  const [subClassId, setSubClassId] = useState<number | ''>(selectedClassId || '');
  const [subSubjectId, setSubSubjectId] = useState<number | ''>('');
  const [subTeacherId, setSubTeacherId] = useState<number | ''>('');
  const [subDate, setSubDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [subReason, setSubReason] = useState('');

  const [noticeTitle, setNoticeTitle] = useState('');
  const [noticeBody, setNoticeBody] = useState('');
  const [noticeTarget, setNoticeTarget] = useState('ALL');
  const [noticePriority, setNoticePriority] = useState('NORMAL');

  const loadData = useCallback(async () => {
    setError(null);
    try {
      const [ttRes, subRes, notRes, sjRes] = await Promise.all([
        fetchWithAuth<{ slots: TimetableSlot[] }>('/api/timetable'),
        fetchWithAuth<{ substitutions: SubstitutionRow[] }>('/api/substitutions'),
        fetchWithAuth<{ notices: NoticeRow[] }>('/api/notices'),
        fetchWithAuth<{ subjects: SubjectRow[] }>('/api/subjects'),
      ]);
      setSlots(ttRes.slots || []);
      setSubs(subRes.substitutions || []);
      setNotices(notRes.notices || []);
      setSubjects(sjRes.subjects || []);
      if (canManageTimetable) {
        const tRes = await fetchWithAuth<{ teachers: TeacherRow[] }>('/api/teachers');
        setTeachers(tRes.teachers || []);
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load timetable and notices.'));
    }
  }, [fetchWithAuth, canManageTimetable]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      if (!active) return;
      await loadData();
    };
    void init();
    return () => {
      active = false;
    };
  }, [loadData]);

  const handleAddSlot = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!slotClassId || !slotSubjectId) return;
    try {
      await fetchWithAuth('/api/timetable', {
        method: 'POST',
        body: JSON.stringify({
          class_id: Number(slotClassId),
          subject_id: Number(slotSubjectId),
          day_of_week: Number(slotDay),
          start_time: slotStart,
          end_time: slotEnd,
          teacher_user_id: slotTeacherId ? Number(slotTeacherId) : null,
          room: slotRoom,
        }),
      });
      setSlotRoom('');
      setFeedback('Timetable slot added.');
      setError(null);
      await loadData();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not add timetable slot.'));
    }
  };

  const handleDeleteSlot = async (id: number) => {
    try {
      await fetchWithAuth(`/api/timetable/${id}`, { method: 'DELETE' });
      setFeedback('Timetable slot removed.');
      await loadData();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not remove slot.'));
    }
  };

  const handleAddSub = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!subClassId || !subSubjectId || !subTeacherId) return;
    try {
      await fetchWithAuth('/api/substitutions', {
        method: 'POST',
        body: JSON.stringify({
          class_id: Number(subClassId),
          subject_id: Number(subSubjectId),
          substitute_teacher_id: Number(subTeacherId),
          sub_date: subDate,
          reason: subReason,
        }),
      });
      setSubReason('');
      setFeedback('Faculty substitution scheduled.');
      setError(null);
      await loadData();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not create substitution.'));
    }
  };

  const handlePublishNotice = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await fetchWithAuth('/api/notices', {
        method: 'POST',
        body: JSON.stringify({
          title: noticeTitle,
          body: noticeBody,
          target_role: noticeTarget,
          priority: noticePriority,
          department_id: user?.department_ids?.[0] ?? null,
        }),
      });
      setNoticeTitle('');
      setNoticeBody('');
      setFeedback('Notice published and notifications sent.');
      setError(null);
      await loadData();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not publish notice.'));
    }
  };

  const slotSubjects = slotClassId ? subjects.filter((s) => s.class_id === Number(slotClassId)) : subjects;
  const subSubjects = subClassId ? subjects.filter((s) => s.class_id === Number(subClassId)) : subjects;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div>
        <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          Academic Schedule & Announcements
        </span>
        <h1 className="font-display" style={{ margin: '0.2rem 0 0 0', fontSize: '2.1rem' }}>Timetable, Substitutions & Notices</h1>
      </div>

      {error && <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', borderColor: 'rgba(197, 34, 31, 0.2)', color: 'var(--danger)', marginBottom: 0 }}>{error}</div>}
      {feedback && <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', borderColor: 'rgba(19, 115, 51, 0.2)', color: 'var(--success)', marginBottom: 0 }}>{feedback}</div>}

      {/* Weekly Timetable */}
      <div className="zuzo-card" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <CalendarClock size={18} color="var(--primary)" />
          <h2 className="zuzo-card-title" style={{ margin: 0 }}>Weekly Academic Timetable</h2>
        </div>
        <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
          {canManageTimetable ? 'Configure weekly lecture schedule for classes & assigned teachers' : 'Your personal teaching schedule'}
        </p>

        {canManageTimetable && (
          <form onSubmit={handleAddSlot} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 90px 95px 95px 1fr 90px auto', gap: '0.45rem', marginTop: '0.75rem' }}>
            <select className="form-input" value={slotClassId} onChange={(e) => { setSlotClassId(e.target.value ? Number(e.target.value) : ''); setSlotSubjectId(''); }} required>
              <option value="">-- Class --</option>
              {classes.map((c) => <option key={c.id} value={c.id}>{c.class_name}</option>)}
            </select>
            <select className="form-input" value={slotSubjectId} onChange={(e) => setSlotSubjectId(e.target.value ? Number(e.target.value) : '')} required>
              <option value="">-- Subject --</option>
              {slotSubjects.map((s) => <option key={s.id} value={s.id}>{s.subject_name}</option>)}
            </select>
            <select className="form-input" value={slotDay} onChange={(e) => setSlotDay(Number(e.target.value))}>
              {DAY_NAMES.map((name, idx) => <option key={name} value={idx}>{name}</option>)}
            </select>
            <input className="form-input" type="time" value={slotStart} onChange={(e) => setSlotStart(e.target.value)} required />
            <input className="form-input" type="time" value={slotEnd} onChange={(e) => setSlotEnd(e.target.value)} required />
            <select className="form-input" value={slotTeacherId} onChange={(e) => setSlotTeacherId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">-- Teacher --</option>
              {teachers.map((t) => <option key={t.id} value={t.id}>{t.username}</option>)}
            </select>
            <input className="form-input" placeholder="Room" value={slotRoom} onChange={(e) => setSlotRoom(e.target.value)} />
            <button type="submit" className="btn btn-primary"><Plus size={14} /> Add</button>
          </form>
        )}

        <div className="table-container" style={{ marginTop: '0.75rem' }}>
          <table className="zuzo-table">
            <thead>
              <tr>
                <th>Day</th>
                <th>Time</th>
                <th>Class</th>
                <th>Subject</th>
                <th>Teacher</th>
                <th>Room</th>
                {canManageTimetable && <th></th>}
              </tr>
            </thead>
            <tbody>
              {slots.length === 0 ? (
                <tr><td colSpan={canManageTimetable ? 7 : 6} style={{ color: 'var(--text-muted)' }}>No timetable slots configured yet.</td></tr>
              ) : (
                slots.map((s) => (
                  <tr key={s.id}>
                    <td><strong>{DAY_NAMES[s.day_of_week] ?? s.day_of_week}</strong></td>
                    <td className="mono">{s.start_time} – {s.end_time}</td>
                    <td>{s.class_name}</td>
                    <td>{s.subject_code ? `${s.subject_code} · ` : ''}{s.subject_name}</td>
                    <td>{s.teacher_username || '-'}</td>
                    <td>{s.room || '-'}</td>
                    {canManageTimetable && (
                      <td>
                        <button type="button" className="btn btn-danger" style={{ padding: '0.25rem 0.45rem' }} onClick={() => void handleDeleteSlot(s.id)}>
                          <Trash2 size={14} />
                        </button>
                      </td>
                    )}
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Substitutions + Notices */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: '1.25rem' }}>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Repeat size={18} color="#d97706" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Faculty Substitutions</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Grant temporary same-day substitute access for a lecture</p>

          {canManageTimetable && (
            <form onSubmit={handleAddSub} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem', marginTop: '0.75rem' }}>
              <select className="form-input" value={subClassId} onChange={(e) => { setSubClassId(e.target.value ? Number(e.target.value) : ''); setSubSubjectId(''); }} required>
                <option value="">-- Class --</option>
                {classes.map((c) => <option key={c.id} value={c.id}>{c.class_name}</option>)}
              </select>
              <select className="form-input" value={subSubjectId} onChange={(e) => setSubSubjectId(e.target.value ? Number(e.target.value) : '')} required>
                <option value="">-- Subject --</option>
                {subSubjects.map((s) => <option key={s.id} value={s.id}>{s.subject_name}</option>)}
              </select>
              <select className="form-input" value={subTeacherId} onChange={(e) => setSubTeacherId(e.target.value ? Number(e.target.value) : '')} required>
                <option value="">-- Substitute Teacher --</option>
                {teachers.map((t) => <option key={t.id} value={t.id}>{t.username}</option>)}
              </select>
              <input className="form-input" type="date" value={subDate} onChange={(e) => setSubDate(e.target.value)} required />
              <input className="form-input" placeholder="Reason (optional)" value={subReason} onChange={(e) => setSubReason(e.target.value)} style={{ gridColumn: '1 / -1' }} />
              <button type="submit" className="btn btn-primary" style={{ gridColumn: '1 / -1' }}>Assign Substitute</button>
            </form>
          )}

          <div className="table-container" style={{ marginTop: '0.75rem' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Class / Subject</th>
                  <th>Substitute</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {subs.length === 0 ? (
                  <tr><td colSpan={4} style={{ color: 'var(--text-muted)' }}>No active substitutions.</td></tr>
                ) : (
                  subs.map((s) => (
                    <tr key={s.id}>
                      <td className="mono">{s.sub_date}</td>
                      <td>{s.class_name} · {s.subject_name}</td>
                      <td><strong>{s.substitute_teacher_username}</strong></td>
                      <td><span className="badge badge-present">{s.status}</span></td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>

        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Megaphone size={18} color="#ce1628" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Department & Institutional Notices</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Announcements visible across targeted roles and departments</p>

          {canManageTimetable && (
            <form onSubmit={handlePublishNotice} style={{ display: 'flex', flexDirection: 'column', gap: '0.55rem', marginTop: '0.75rem' }}>
              <input className="form-input" placeholder="Notice Title" value={noticeTitle} onChange={(e) => setNoticeTitle(e.target.value)} required />
              <textarea className="form-input" rows={2} placeholder="Announcement details..." value={noticeBody} onChange={(e) => setNoticeBody(e.target.value)} required style={{ height: 'auto', padding: '0.5rem' }} />
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr auto', gap: '0.5rem' }}>
                <select className="form-input" value={noticeTarget} onChange={(e) => setNoticeTarget(e.target.value)}>
                  <option value="ALL">All (Teachers & Students)</option>
                  <option value="TEACHER">Teachers Only</option>
                  <option value="STUDENT">Students Only</option>
                </select>
                <select className="form-input" value={noticePriority} onChange={(e) => setNoticePriority(e.target.value)}>
                  <option value="NORMAL">Normal</option>
                  <option value="IMPORTANT">Important</option>
                  <option value="URGENT">Urgent</option>
                </select>
                <button type="submit" className="btn btn-primary">Publish</button>
              </div>
            </form>
          )}

          <div style={{ display: 'flex', flexDirection: 'column', gap: '0.6rem', marginTop: '0.9rem' }}>
            {notices.length === 0 ? (
              <div style={{ color: 'var(--text-muted)' }}>No notices published yet.</div>
            ) : (
              notices.map((n) => (
                <div key={n.id} style={{ padding: '0.7rem', borderRadius: '8px', border: '1px solid var(--border)', backgroundColor: '#f8fafc' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.5rem' }}>
                    <strong>{n.title}</strong>
                    <span className={`badge ${n.priority === 'URGENT' ? 'badge-absent' : 'badge-late'}`}>{n.priority} · {n.target_role}</span>
                  </div>
                  <div style={{ fontSize: '0.85rem', marginTop: '0.3rem', color: 'var(--text-secondary)' }}>{n.body}</div>
                  <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)', marginTop: '0.35rem' }}>
                    {n.department_name} · By {n.created_by}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </div>
  );
};

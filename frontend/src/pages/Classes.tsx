import React, { useEffect, useState, useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { useApp, getErrorMessage } from '../context/useApp';
import { API_BASE_URL } from '../config';
import { Plus, Trash2, Download, Upload, Check, X, Users, UserX, BookOpen, Calendar as CalendarIcon, Sun } from 'lucide-react';
import { AttendanceCalendar, type CalendarEventItem } from '../components/AttendanceCalendar';
import type { StudentAttendanceResponse } from './StudentPortal';

interface Student {
  id: number;
  mssv: string;
  full_name: string;
  db_key: string | null;
  joining_date: string | null;
}

interface SubjectItem {
  id: number;
  class_id: number;
  class_name: string;
  subject_name: string;
  subject_code: string | null;
  teacher_name: string | null;
  created_by?: string | null;
}

export const Classes: React.FC = () => {
  const { user, classes, fetchClasses, fetchWithAuth, selectedClassId, setSelectedClassId } = useApp();
  const isHodOrAdmin = user?.role === 'admin' || user?.role === 'hod';
  const [transferTarget, setTransferTarget] = useState<{ student: Student; toClassId: number | '' } | null>(null);
  const navigate = useNavigate();
  const [students, setStudents] = useState<Student[]>([]);
  const [newClassName, setNewClassName] = useState('');
  const [isLoading, setIsLoading] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [deleteConfirmName, setDeleteConfirmName] = useState('');
  const [showDeleteModal, setShowDeleteModal] = useState(false);
  
  const [file, setFile] = useState<File | null>(null);
  const [isUploading, setIsUploading] = useState(false);
  
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const [activeTab, setActiveTab] = useState<'roster' | 'subjects' | 'holidays'>('roster');
  const [subjects, setSubjects] = useState<SubjectItem[]>([]);
  const [newSubjectName, setNewSubjectName] = useState('');
  const [newSubjectCode, setNewSubjectCode] = useState('');
  const [newSubjectTeacher, setNewSubjectTeacher] = useState('');

  const [calendarEvents, setCalendarEvents] = useState<CalendarEventItem[]>([]);
  const [eventDate, setEventDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [eventTitle, setEventTitle] = useState('');
  const [eventType, setEventType] = useState<'HOLIDAY' | 'EVENT'>('HOLIDAY');
  const [eventScope, setEventScope] = useState<'class' | 'all'>('class');
  const [eventDescription, setEventDescription] = useState('');

  const [calendarStudentData, setCalendarStudentData] = useState<StudentAttendanceResponse | null>(null);
  const [isLoadingCalendar, setIsLoadingCalendar] = useState(false);

  const [singleMssv, setSingleMssv] = useState('');
  const [singleFullName, setSingleFullName] = useState('');
  const [singleJoiningDate, setSingleJoiningDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [rosterSearch, setRosterSearch] = useState('');

  const fetchRoster = useCallback(async () => {
    if (!selectedClassId) {
      setStudents([]);
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const data = await fetchWithAuth<{ students: Student[] }>(`/api/classes/${selectedClassId}/roster`);
      setStudents(data.students);
    } catch (err: unknown) {
      console.error(err);
      setError(getErrorMessage(err, 'Failed to load class roster.'));
    } finally {
      setIsLoading(false);
    }
  }, [selectedClassId, fetchWithAuth]);

  const fetchClassExtras = useCallback(async (classId: number) => {
    try {
      const [subData, evData] = await Promise.all([
        fetchWithAuth<{ subjects: SubjectItem[] }>(`/api/classes/${classId}/subjects`),
        fetchWithAuth<{ events: CalendarEventItem[] }>(`/api/calendar/events?class_id=${classId}`),
      ]);
      setSubjects(subData.subjects);
      setCalendarEvents(evData.events);
    } catch (err) {
      console.error('Failed to fetch class subjects/events:', err);
    }
  }, [fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      if (!selectedClassId) {
        setStudents([]);
        setSubjects([]);
        setCalendarEvents([]);
        setSuccess(null);
        return;
      }
      try {
        const [rosterData, subData, evData] = await Promise.all([
          fetchWithAuth<{ students: Student[] }>(`/api/classes/${selectedClassId}/roster`),
          fetchWithAuth<{ subjects: SubjectItem[] }>(`/api/classes/${selectedClassId}/subjects`),
          fetchWithAuth<{ events: CalendarEventItem[] }>(`/api/calendar/events?class_id=${selectedClassId}`),
        ]);
        if (!active) return;
        setStudents(rosterData.students);
        setSubjects(subData.subjects);
        setCalendarEvents(evData.events);
        setSuccess(null);
        setError(null);
      } catch (err: unknown) {
        if (!active) return;
        console.error(err);
        setError(getErrorMessage(err, 'Failed to load class roster.'));
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [selectedClassId, fetchWithAuth]);

  const handleUpdateJoiningDate = async (studentId: number, joiningDate: string) => {
    if (!joiningDate) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/students/${studentId}/joining-date`, {
        method: 'PATCH',
        body: JSON.stringify({ joining_date: joiningDate }),
      });
      setStudents((prev) =>
        prev.map((s) => (s.id === studentId ? { ...s, joining_date: joiningDate } : s))
      );
      setSuccess('Updated student joining date.');
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to update joining date.'));
    }
  };

  const handleAddSingleStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClassId || !singleMssv.trim() || !singleFullName.trim()) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/roster/add-student`, {
        method: 'POST',
        body: JSON.stringify({
          mssv: singleMssv.trim(),
          full_name: singleFullName.trim(),
          joining_date: singleJoiningDate || null,
        }),
      });
      setSuccess(`Added ${singleFullName.trim()} (${singleMssv.trim()}) to class.`);
      setSingleMssv('');
      setSingleFullName('');
      await fetchRoster();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to add student.'));
    }
  };

  const handleRemoveStudent = async (mssv: string, fullName: string) => {
    if (!selectedClassId) return;
    if (!window.confirm(`Remove ${fullName} (${mssv}) from this class roster?`)) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/roster/${encodeURIComponent(mssv)}`, {
        method: 'DELETE',
      });
      setSuccess(`Removed ${fullName} (${mssv}) from class.`);
      await fetchRoster();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to remove student from class.'));
    }
  };

  const handleOpenStudentCalendar = async (studentId: number) => {
    setIsLoadingCalendar(true);
    setError(null);
    try {
      const res = await fetchWithAuth<StudentAttendanceResponse>(
        `/api/staff/students/${studentId}/calendar${selectedClassId ? `?class_id=${selectedClassId}` : ''}`
      );
      setCalendarStudentData(res);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load student calendar.'));
    } finally {
      setIsLoadingCalendar(false);
    }
  };

  const handleCreateSubject = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClassId || !newSubjectName.trim()) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/subjects`, {
        method: 'POST',
        body: JSON.stringify({
          subject_name: newSubjectName,
          subject_code: newSubjectCode || null,
          teacher_name: newSubjectTeacher || null,
        }),
      });
      setSuccess(`Subject "${newSubjectName.trim()}" added successfully.`);
      setNewSubjectName('');
      setNewSubjectCode('');
      setNewSubjectTeacher('');
      await fetchClassExtras(selectedClassId);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to add subject.'));
    }
  };

  const handleDeleteSubject = async (subjectId: number) => {
    if (!selectedClassId) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/subjects/${subjectId}`, { method: 'DELETE' });
      setSuccess('Subject removed.');
      await fetchClassExtras(selectedClassId);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to remove subject.'));
    }
  };

  const handleCreateCalendarEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClassId || !eventTitle.trim() || !eventDate) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth('/api/calendar/events', {
        method: 'POST',
        body: JSON.stringify({
          event_date: eventDate,
          title: eventTitle,
          event_type: eventType,
          class_id: eventScope === 'all' ? null : selectedClassId,
          description: eventDescription || null,
        }),
      });
      setSuccess(`${eventType} "${eventTitle.trim()}" saved for ${eventDate}.`);
      setEventTitle('');
      setEventDescription('');
      await fetchClassExtras(selectedClassId);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to save holiday/event.'));
    }
  };

  const handleDeleteCalendarEvent = async (eventId: number) => {
    if (!selectedClassId) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/calendar/events/${eventId}`, { method: 'DELETE' });
      setSuccess('Calendar event removed.');
      await fetchClassExtras(selectedClassId);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to delete calendar event.'));
    }
  };

  const handleCreateClass = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newClassName.trim()) return;
    setError(null);
    setSuccess(null);

    try {
      const data = await fetchWithAuth<{ id: number; class_name: string }>('/api/classes', {
        method: 'POST',
        body: JSON.stringify({ class_name: newClassName })
      });
      setSuccess(`Class "${newClassName}" created successfully.`);
      setNewClassName('');
      await fetchClasses();
      setSelectedClassId(data.id);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to create class.'));
    }
  };

  const handleDeleteClass = async () => {
    if (!selectedClassId) return;
    const targetClass = classes.find(c => c.id === selectedClassId);
    if (!targetClass) return;

    if (deleteConfirmName !== targetClass.class_name) {
      setError('Confirmation class name does not match.');
      return;
    }

    setIsDeleting(true);
    setError(null);
    setSuccess(null);

    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}`, {
        method: 'DELETE'
      });
      setSuccess(`Deleted class "${targetClass.class_name}".`);
      setShowDeleteModal(false);
      setDeleteConfirmName('');
      setSelectedClassId(null);
      await fetchClasses();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to delete class.'));
    } finally {
      setIsDeleting(false);
    }
  };

  const handleDownloadTemplate = async () => {
    try {
      const res = await fetchWithAuth<Response>('/api/roster/template.csv');
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'roster_template.csv';
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch {
      setError('Failed to download CSV template file.');
    }
  };

  const handleApplyDefaultRoster = async () => {
    if (!selectedClassId) return;
    setError(null);
    setSuccess(null);
    setIsLoading(true);
    try {
      const data = await fetchWithAuth<{ added: number; skipped: number }>(`/api/classes/${selectedClassId}/roster/default`, {
        method: 'POST'
      });
      setSuccess(`Default roster applied: added ${data.added} students.`);
      await fetchRoster();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to apply default roster.'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleImportRoster = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!selectedClassId || !file) return;
    setIsUploading(true);
    setError(null);
    setSuccess(null);

    const formData = new FormData();
    formData.append('file', file);

    const activeToken = localStorage.getItem('token');

    try {
      const res = await fetch(`${API_BASE_URL}/api/classes/${selectedClassId}/roster/import`, {
        method: 'POST',
        headers: {
          'Authorization': `Bearer ${activeToken}`
        },
        body: formData
      });

      if (!res.ok) {
        const errData = await res.json().catch(() => ({}));
        throw new Error(errData.detail || 'Failed to upload roster.');
      }

      const data = await res.json();
      setSuccess(`Roster imported successfully: added ${data.added} students.`);
      setFile(null);
      await fetchRoster();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to upload roster.'));
    } finally {
      setIsUploading(false);
    }
  };

  const isTeacherOrAdmin = user?.role === 'admin' || user?.role === 'hod' || user?.role === 'teacher';
  const isAdmin = user?.role === 'admin';

  const handleTransferStudent = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!transferTarget || !transferTarget.toClassId || !selectedClassId) return;
    setError(null);
    setSuccess(null);
    try {
      await fetchWithAuth(`/api/students/${transferTarget.student.id}/transfer`, {
        method: 'POST',
        body: JSON.stringify({
          from_class_id: selectedClassId,
          to_class_id: Number(transferTarget.toClassId),
          remove_from_old: true,
        }),
      });
      setSuccess(`Transferred ${transferTarget.student.full_name} to target class.`);
      setTransferTarget(null);
      await fetchRoster();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to transfer student.'));
    }
  };

  return (
    <div>
      {/* Page Header */}
      <div style={{ marginBottom: '2rem' }}>
        <h1 className="font-display" style={{ fontSize: '2.5rem', fontWeight: 500 }}>Classes & Roster</h1>
        <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>Manage classes and student rosters for each course.</p>
      </div>

      {success && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', border: '1px solid rgba(19, 115, 51, 0.2)', color: 'var(--success)', padding: '1rem', marginBottom: '1.5rem' }}>
          {success}
        </div>
      )}

      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', border: '1px solid rgba(197, 34, 31, 0.2)', color: 'var(--danger)', padding: '1rem', marginBottom: '1.5rem' }}>
          {error}
        </div>
      )}

      {/* Main Grid Layout */}
      <div className="grid-2" style={{ gridTemplateColumns: '320px 1fr' }}>
        {/* Left Column: Class Management */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title" style={{ fontSize: '1.25rem' }}>Classes</h3>
            
            {/* Class list selector */}
            <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', maxHeight: '300px', overflowY: 'auto', marginBottom: '1.5rem', paddingRight: '0.25rem' }}>
              {classes.map((cls) => (
                <button
                  key={cls.id}
                  onClick={() => setSelectedClassId(cls.id)}
                  style={{
                    width: '100%',
                    padding: '0.75rem',
                    border: '1px solid',
                    borderColor: selectedClassId === cls.id ? 'var(--primary)' : 'var(--border)',
                    backgroundColor: selectedClassId === cls.id ? 'var(--surface-raised)' : 'transparent',
                    color: selectedClassId === cls.id ? 'var(--primary)' : 'var(--text-primary)',
                    borderRadius: '8px',
                    textAlign: 'left',
                    fontWeight: selectedClassId === cls.id ? 600 : 500,
                    cursor: 'pointer',
                    fontSize: '0.875rem'
                  }}
                >
                  {cls.class_name}
                </button>
              ))}
              {classes.length === 0 && (
                <div style={{ color: 'var(--text-muted)', fontSize: '0.875rem', textAlign: 'center', padding: '1rem' }}>No classes yet.</div>
              )}
            </div>

            {/* Create class form (Admin only) */}
            {isAdmin && (
              <form onSubmit={handleCreateClass} style={{ borderTop: '1px solid var(--border)', paddingTop: '1.5rem' }}>
                <div className="form-group">
                  <label className="form-label">Create New Class</label>
                  <input
                    type="text"
                    className="form-input"
                    value={newClassName}
                    onChange={(e) => setNewClassName(e.target.value)}
                    placeholder="Class name..."
                    required
                  />
                </div>
                <button type="submit" className="btn btn-primary" style={{ width: '100%', gap: '0.35rem' }}>
                  <Plus size={16} /> Create Class
                </button>
              </form>
            )}
            
            {/* Delete class button (Admin only) */}
            {isAdmin && selectedClassId && (
              <button
                onClick={() => setShowDeleteModal(true)}
                className="btn btn-danger"
                style={{ width: '100%', marginTop: '1rem', gap: '0.35rem' }}
              >
                <Trash2 size={16} /> Delete This Class
              </button>
            )}
          </div>
        </div>

        {/* Right Column: Roster, Teacher Subjects & Holidays */}
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          {selectedClassId ? (
            <div>
              {/* Section Tabs */}
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', borderBottom: '1px solid var(--border)', paddingBottom: '1rem', marginBottom: '1.5rem' }}>
                <div style={{ display: 'flex', gap: '0.5rem', flexWrap: 'wrap' }}>
                  <button
                    type="button"
                    className={`btn ${activeTab === 'roster' ? 'btn-primary' : ''}`}
                    onClick={() => setActiveTab('roster')}
                    style={{ height: '36px', fontSize: '0.85rem', gap: '0.4rem' }}
                  >
                    <Users size={15} /> Roster & Calendars ({students.length})
                  </button>
                  <button
                    type="button"
                    className={`btn ${activeTab === 'subjects' ? 'btn-primary' : ''}`}
                    onClick={() => setActiveTab('subjects')}
                    style={{ height: '36px', fontSize: '0.85rem', gap: '0.4rem' }}
                  >
                    <BookOpen size={15} /> Subjects ({subjects.length})
                  </button>
                  <button
                    type="button"
                    className={`btn ${activeTab === 'holidays' ? 'btn-primary' : ''}`}
                    onClick={() => setActiveTab('holidays')}
                    style={{ height: '36px', fontSize: '0.85rem', gap: '0.4rem' }}
                  >
                    <Sun size={15} /> Holidays & Events ({calendarEvents.length})
                  </button>
                </div>

                {/* Roster Controls (Teacher/Admin only) */}
                {activeTab === 'roster' && isTeacherOrAdmin && (
                  <div style={{ display: 'flex', gap: '0.5rem' }}>
                    <button onClick={handleDownloadTemplate} className="btn" title="Download sample CSV template" style={{ gap: '0.35rem', height: '36px', fontSize: '0.8rem' }}>
                      <Download size={14} /> CSV Template
                    </button>
                    <button onClick={handleApplyDefaultRoster} className="btn" title="Load default sample roster" style={{ gap: '0.35rem', height: '36px', fontSize: '0.8rem' }} disabled={isLoading}>
                      <Users size={14} /> Sample Roster
                    </button>
                  </div>
                )}
              </div>

              {activeTab === 'roster' && (
                <>
                  {/* Add Single Student & CSV Upload Panels */}
                  {isTeacherOrAdmin && (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem', marginBottom: '1.5rem' }}>
                      <form onSubmit={handleAddSingleStudent} className="zuzo-card" style={{ backgroundColor: 'var(--surface-raised)', padding: '1rem', marginBottom: 0 }}>
                        <div className="grid-3" style={{ gap: '0.75rem', alignItems: 'end' }}>
                          <div className="form-group" style={{ marginBottom: 0 }}>
                            <label className="form-label">Add Single Student — Roll No.</label>
                            <input
                              type="text"
                              className="form-input"
                              value={singleMssv}
                              onChange={(e) => setSingleMssv(e.target.value)}
                              placeholder="e.g. 12311099"
                              required
                            />
                          </div>
                          <div className="form-group" style={{ marginBottom: 0 }}>
                            <label className="form-label">Full Name</label>
                            <input
                              type="text"
                              className="form-input"
                              value={singleFullName}
                              onChange={(e) => setSingleFullName(e.target.value)}
                              placeholder="Student Full Name"
                              required
                            />
                          </div>
                          <div className="form-group" style={{ marginBottom: 0 }}>
                            <label className="form-label">Joining Date</label>
                            <div style={{ display: 'flex', gap: '0.5rem' }}>
                              <input
                                type="date"
                                className="form-input"
                                value={singleJoiningDate}
                                onChange={(e) => setSingleJoiningDate(e.target.value)}
                              />
                              <button type="submit" className="btn btn-primary" style={{ whiteSpace: 'nowrap', gap: '0.3rem' }}>
                                <Plus size={15} /> Add
                              </button>
                            </div>
                          </div>
                        </div>
                      </form>

                      <div className="zuzo-card" style={{ backgroundColor: 'var(--surface-raised)', padding: '1rem', marginBottom: 0 }}>
                        <form onSubmit={handleImportRoster} style={{ display: 'flex', alignItems: 'center', gap: '1rem', flexWrap: 'wrap' }}>
                          <div style={{ flex: 1, minWidth: '200px' }}>
                            <input
                              type="file"
                              accept=".csv,.xlsx,.xls"
                              onChange={(e) => setFile(e.target.files?.[0] || null)}
                              style={{ display: 'none' }}
                              id="roster-uploader"
                            />
                            <label
                              htmlFor="roster-uploader"
                              className="btn"
                              style={{ width: '100%', borderStyle: 'dashed', borderColor: 'var(--primary)', cursor: 'pointer', height: '40px', justifyContent: 'flex-start', gap: '0.5rem' }}
                            >
                              <Upload size={16} />
                              {file ? file.name : 'Or bulk import roster file (.csv, .xlsx)...'}
                            </label>
                          </div>
                          <button type="submit" className="btn btn-primary" disabled={!file || isUploading}>
                            {isUploading ? 'Importing...' : 'Upload & Save'}
                          </button>
                        </form>
                      </div>
                    </div>
                  )}

                  {/* Fast Student Roll No. / Name Search */}
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: '0.75rem', marginBottom: '0.75rem', flexWrap: 'wrap' }}>
                    <input
                      type="text"
                      className="form-input"
                      placeholder="Fast search student by Roll No. or Name..."
                      value={rosterSearch}
                      onChange={(e) => setRosterSearch(e.target.value)}
                      style={{ maxWidth: '340px', height: '36px', fontSize: '0.85rem' }}
                    />
                    <span style={{ fontSize: '0.82rem', color: 'var(--text-muted)' }}>
                      Showing {students.filter((s) => {
                        const q = rosterSearch.trim().toLowerCase();
                        return !q || s.mssv.toLowerCase().includes(q) || s.full_name.toLowerCase().includes(q);
                      }).length} of {students.length} students
                    </span>
                  </div>

                  {/* Roster Table */}
                  <div className="table-container">
                    <table className="zuzo-table">
                      <thead>
                        <tr>
                          <th>Student ID</th>
                          <th>Full Name</th>
                          <th>Joining Date</th>
                          <th>Face Status</th>
                          <th style={{ textAlign: 'right' }}>Calendar</th>
                        </tr>
                      </thead>
                      <tbody>
                        {students
                          .filter((s) => {
                            const q = rosterSearch.trim().toLowerCase();
                            return !q || s.mssv.toLowerCase().includes(q) || s.full_name.toLowerCase().includes(q);
                          })
                          .map((student) => (
                          <tr key={student.id ?? student.mssv}>
                            <td className="mono">{student.mssv}</td>
                            <td style={{ fontWeight: 600 }}>{student.full_name}</td>
                            <td>
                              {isTeacherOrAdmin && student.id ? (
                                <input
                                  type="date"
                                  className="form-input"
                                  value={student.joining_date || ''}
                                  onChange={(e) => void handleUpdateJoiningDate(student.id, e.target.value)}
                                  style={{ height: '32px', fontSize: '0.8rem', padding: '0 0.45rem', width: '142px' }}
                                />
                              ) : (
                                <span className="mono">{student.joining_date || '--'}</span>
                              )}
                            </td>
                            <td>
                              {student.db_key ? (
                                <span className="badge badge-present" style={{ gap: '0.25rem' }}>
                                  <Check size={12} /> Linked
                                </span>
                              ) : (
                                <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem' }}>
                                  <span className="badge badge-unknown" style={{ gap: '0.25rem' }}>
                                    <X size={12} /> Missing
                                  </span>
                                  {isTeacherOrAdmin && (
                                    <button
                                      onClick={() => navigate('/enrollment')}
                                      className="btn"
                                      style={{ height: '24px', padding: '0 0.45rem', fontSize: '0.72rem', borderColor: 'var(--primary)', color: 'var(--primary)' }}
                                    >
                                      Enroll
                                    </button>
                                  )}
                                </div>
                              )}
                            </td>
                            <td style={{ textAlign: 'right' }}>
                              <div style={{ display: 'inline-flex', gap: '0.4rem', alignItems: 'center' }}>
                                <button
                                  type="button"
                                  className="btn"
                                  style={{ height: '30px', fontSize: '0.78rem', padding: '0 0.65rem', gap: '0.35rem' }}
                                  onClick={() => student.id && void handleOpenStudentCalendar(student.id)}
                                  disabled={!student.id || isLoadingCalendar}
                                >
                                  <CalendarIcon size={13} /> Calendar
                                </button>
                                {isHodOrAdmin && classes.length > 1 && (
                                  <button
                                    type="button"
                                    className="btn"
                                    style={{ height: '30px', fontSize: '0.75rem', padding: '0 0.55rem' }}
                                    onClick={() => setTransferTarget({ student, toClassId: '' })}
                                    title="Transfer / Promote student to another section"
                                  >
                                    Transfer
                                  </button>
                                )}
                                {isTeacherOrAdmin && (
                                  <button
                                    type="button"
                                    className="btn btn-danger"
                                    style={{ height: '30px', fontSize: '0.75rem', padding: '0 0.55rem' }}
                                    onClick={() => void handleRemoveStudent(student.mssv, student.full_name)}
                                    title="Remove student from class"
                                  >
                                    Remove
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                        {students.length === 0 && !isLoading && (
                          <tr>
                            <td colSpan={5} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                              No students in this class yet. Please import a roster file.
                            </td>
                          </tr>
                        )}
                        {isLoading && (
                          <tr>
                            <td colSpan={5} style={{ textAlign: 'center', padding: '2rem' }}>Loading student roster...</td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </>
              )}

              {activeTab === 'subjects' && (
                <div>
                  <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                    {isHodOrAdmin
                      ? 'Define the academic subjects taught in this class. Live attendance and student reports are tracked per subject.'
                      : 'Subjects assigned for this class (created and managed by HOD / Admin).'}
                  </p>
                  {isHodOrAdmin && (
                    <form onSubmit={handleCreateSubject} className="zuzo-card" style={{ backgroundColor: 'var(--surface-raised)', padding: '1rem', marginBottom: '1.25rem' }}>
                      <div className="grid-3" style={{ gap: '0.75rem', alignItems: 'end' }}>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Subject Name *</label>
                          <input
                            type="text"
                            className="form-input"
                            value={newSubjectName}
                            onChange={(e) => setNewSubjectName(e.target.value)}
                            placeholder="e.g. Data Structures"
                            required
                          />
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Subject Code</label>
                          <input
                            type="text"
                            className="form-input"
                            value={newSubjectCode}
                            onChange={(e) => setNewSubjectCode(e.target.value)}
                            placeholder="e.g. CS201"
                          />
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Faculty Name</label>
                          <input
                            type="text"
                            className="form-input"
                            value={newSubjectTeacher}
                            onChange={(e) => setNewSubjectTeacher(e.target.value)}
                            placeholder="e.g. Prof. Sharma"
                          />
                        </div>
                      </div>
                      <div style={{ marginTop: '0.85rem', display: 'flex', justifyContent: 'flex-end' }}>
                        <button type="submit" className="btn btn-primary" style={{ gap: '0.35rem' }}>
                          <Plus size={15} /> Add Subject
                        </button>
                      </div>
                    </form>
                  )}

                  <div className="table-container">
                    <table className="zuzo-table">
                      <thead>
                        <tr>
                          <th>Subject Name</th>
                          <th>Code</th>
                          <th>Teacher</th>
                          <th style={{ textAlign: 'right' }}>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {subjects.map((sub) => (
                          <tr key={sub.id}>
                            <td style={{ fontWeight: 600 }}>{sub.subject_name}</td>
                            <td className="mono">{sub.subject_code || '--'}</td>
                            <td>{sub.teacher_name || sub.created_by || '--'}</td>
                            <td style={{ textAlign: 'right' }}>
                              {isHodOrAdmin && (
                                <button
                                  type="button"
                                  className="btn btn-danger"
                                  style={{ height: '28px', padding: '0 0.6rem', fontSize: '0.75rem' }}
                                  onClick={() => void handleDeleteSubject(sub.id)}
                                >
                                  Remove
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                        {subjects.length === 0 && (
                          <tr>
                            <td colSpan={4} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                              No subjects created for this class yet. Add your first subject above.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {activeTab === 'holidays' && (
                <div>
                  <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
                    {isHodOrAdmin
                      ? 'Mark departmental/institutional holidays or special events. Holidays automatically appear on every student calendar and prevent missed sessions from counting as absences.'
                      : 'Scheduled holidays and events for this class (managed by HOD / Admin).'}
                  </p>
                  {isHodOrAdmin && (
                    <form onSubmit={handleCreateCalendarEvent} className="zuzo-card" style={{ backgroundColor: 'var(--surface-raised)', padding: '1rem', marginBottom: '1.25rem' }}>
                      <div className="grid-2" style={{ gap: '0.75rem' }}>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Date *</label>
                          <input
                            type="date"
                            className="form-input"
                            value={eventDate}
                            onChange={(e) => setEventDate(e.target.value)}
                            required
                          />
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Type *</label>
                          <select
                            className="form-input"
                            value={eventType}
                            onChange={(e) => setEventType(e.target.value as 'HOLIDAY' | 'EVENT')}
                          >
                            <option value="HOLIDAY">Holiday (No Classes / Excused)</option>
                            <option value="EVENT">Campus Event (Fest / Seminar / Activity)</option>
                          </select>
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Title *</label>
                          <input
                            type="text"
                            className="form-input"
                            value={eventTitle}
                            onChange={(e) => setEventTitle(e.target.value)}
                            placeholder="e.g. Winter Break / Tech Fest"
                            required
                          />
                        </div>
                        <div className="form-group" style={{ marginBottom: 0 }}>
                          <label className="form-label">Applies To</label>
                          <select
                            className="form-input"
                            value={eventScope}
                            onChange={(e) => setEventScope(e.target.value as 'class' | 'all')}
                          >
                            <option value="class">Selected Class Only</option>
                            <option value="all">All Classes (Institution-wide)</option>
                          </select>
                        </div>
                      </div>
                      <div className="form-group" style={{ marginTop: '0.75rem', marginBottom: 0 }}>
                        <label className="form-label">Notes (Optional)</label>
                        <input
                          type="text"
                          className="form-input"
                          value={eventDescription}
                          onChange={(e) => setEventDescription(e.target.value)}
                          placeholder="Short description for students..."
                        />
                      </div>
                      <div style={{ marginTop: '0.85rem', display: 'flex', justifyContent: 'flex-end' }}>
                        <button type="submit" className="btn btn-primary" style={{ gap: '0.35rem' }}>
                          <Plus size={15} /> Add Calendar Mark
                        </button>
                      </div>
                    </form>
                  )}

                  <div className="table-container">
                    <table className="zuzo-table">
                      <thead>
                        <tr>
                          <th>Date</th>
                          <th>Type</th>
                          <th>Title</th>
                          <th>Scope</th>
                          <th style={{ textAlign: 'right' }}>Actions</th>
                        </tr>
                      </thead>
                      <tbody>
                        {calendarEvents.map((ev) => (
                          <tr key={ev.id}>
                            <td className="mono">{ev.event_date}</td>
                            <td>
                              <span
                                className="badge"
                                style={{
                                  backgroundColor: ev.event_type === 'HOLIDAY' ? 'rgba(37, 99, 235, 0.14)' : 'rgba(147, 51, 234, 0.14)',
                                  color: ev.event_type === 'HOLIDAY' ? '#1d4ed8' : '#7e22ce',
                                }}
                              >
                                {ev.event_type}
                              </span>
                            </td>
                            <td style={{ fontWeight: 600 }}>
                              {ev.title}
                              {ev.description && (
                                <div style={{ fontSize: '0.75rem', fontWeight: 400, color: 'var(--text-muted)' }}>
                                  {ev.description}
                                </div>
                              )}
                            </td>
                            <td>{ev.class_name}</td>
                            <td style={{ textAlign: 'right' }}>
                              {isTeacherOrAdmin && (
                                <button
                                  type="button"
                                  className="btn btn-danger"
                                  style={{ height: '28px', padding: '0 0.6rem', fontSize: '0.75rem' }}
                                  onClick={() => void handleDeleteCalendarEvent(ev.id)}
                                >
                                  Delete
                                </button>
                              )}
                            </td>
                          </tr>
                        ))}
                        {calendarEvents.length === 0 && (
                          <tr>
                            <td colSpan={5} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                              No holidays or events scheduled yet.
                            </td>
                          </tr>
                        )}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          ) : (
            <div style={{ minHeight: '400px', display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center', color: 'var(--text-muted)' }}>
              <div>
                <UserX size={48} style={{ opacity: 0.2, marginBottom: '1rem' }} />
                <p style={{ fontWeight: 500 }}>Please select or create a class on the left panel to view its student roster.</p>
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Student Calendar Modal */}
      {calendarStudentData && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: 'rgba(0,0,0,0.5)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000, padding: '1.5rem' }}>
          <div className="zuzo-card" style={{ width: 'min(1020px, 100%)', maxHeight: '90vh', overflowY: 'auto', backgroundColor: 'var(--surface)', marginBottom: 0 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <div>
                <h2 className="font-display" style={{ fontSize: '1.6rem', fontWeight: 600 }}>
                  {calendarStudentData.student.full_name} ({calendarStudentData.student.mssv})
                </h2>
                <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', margin: 0 }}>
                  Overall Attendance: <strong className="mono">{calendarStudentData.overall.percentage}%</strong> ({calendarStudentData.overall.attended}/{calendarStudentData.overall.total_sessions} sessions)
                </p>
              </div>
              <button type="button" className="btn" onClick={() => setCalendarStudentData(null)}>
                Close
              </button>
            </div>
            <AttendanceCalendar
              calendar={calendarStudentData.calendar}
              joiningDate={calendarStudentData.student.joining_date}
              today={calendarStudentData.today}
            />
          </div>
        </div>
      )}

      {/* Transfer Student Section Modal */}
      {transferTarget && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: 'rgba(0,0,0,0.45)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
          <div className="zuzo-card" style={{ width: '430px', backgroundColor: '#ffffff', boxShadow: '0 8px 30px rgba(0,0,0,0.15)' }}>
            <h3 className="zuzo-card-title">Transfer / Promote Student</h3>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
              Move <strong>{transferTarget.student.full_name}</strong> ({transferTarget.student.mssv}) to another departmental class/section.
            </p>
            <form onSubmit={handleTransferStudent} style={{ display: 'flex', flexDirection: 'column', gap: '0.85rem' }}>
              <select
                className="form-input"
                value={transferTarget.toClassId}
                onChange={(e) => setTransferTarget((prev) => prev ? { ...prev, toClassId: e.target.value ? Number(e.target.value) : '' } : null)}
                required
              >
                <option value="">-- Select Target Class --</option>
                {classes.filter((c) => c.id !== selectedClassId).map((c) => (
                  <option key={c.id} value={c.id}>{c.class_name}</option>
                ))}
              </select>
              <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
                <button type="button" className="btn" onClick={() => setTransferTarget(null)}>Cancel</button>
                <button type="submit" className="btn btn-primary">Confirm Transfer</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Confirmation Modal */}
      {showDeleteModal && (
        <div style={{ position: 'fixed', top: 0, left: 0, right: 0, bottom: 0, backgroundColor: 'rgba(0,0,0,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center', zIndex: 1000 }}>
          <div className="zuzo-card" style={{ width: '450px', backgroundColor: '#ffffff', border: 'none', boxShadow: '0 8px 30px rgba(0,0,0,0.15)' }}>
            <h3 className="zuzo-card-title" style={{ color: 'var(--danger)' }}>Delete Class Warning</h3>
            <p style={{ fontSize: '0.875rem', color: 'var(--text-muted)', marginBottom: '1.5rem' }}>
              This action will permanently delete the class, all linked roster memberships, and attendance history for this class. This CANNOT be undone.
            </p>
            
            <div className="form-group">
              <label className="form-label" style={{ color: 'var(--danger)' }}>
                Type the class name to confirm deletion:
              </label>
              <input
                type="text"
                className="form-input"
                value={deleteConfirmName}
                onChange={(e) => setDeleteConfirmName(e.target.value)}
                placeholder="Enter class name..."
                required
              />
            </div>

            <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '0.75rem', marginTop: '1.5rem' }}>
              <button onClick={() => { setShowDeleteModal(false); setDeleteConfirmName(''); }} className="btn" disabled={isDeleting}>
                Cancel
              </button>
              <button
                onClick={handleDeleteClass}
                className="btn btn-primary"
                style={{ backgroundColor: 'var(--danger)', borderColor: 'var(--danger)' }}
                disabled={isDeleting || deleteConfirmName !== classes.find(c => c.id === selectedClassId)?.class_name}
              >
                {isDeleting ? 'Deleting...' : 'Confirm Permanent Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};

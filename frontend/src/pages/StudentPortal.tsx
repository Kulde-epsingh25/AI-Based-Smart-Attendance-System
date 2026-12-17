import React, { useState, useEffect, useCallback, useRef } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { API_BASE_URL } from '../config';
import {
  AttendanceCalendar,
  type CalendarPayload,
} from '../components/AttendanceCalendar';
import { AttachmentPreviewModal } from '../components/AttachmentPreviewModal';
import {
  BookOpen,
  Calendar,
  Camera,
  Square,
  CheckCircle2,
  Clock,
  AlertTriangle,
  RefreshCw,
  Download,
  KeyRound,
  UserCheck,
  Filter,
  XCircle,
  FilePlus2,
  Eye,
  Upload,
  Sparkles,
  Sun,
  Printer,
  Trash2,
} from 'lucide-react';

interface StudentProfile {
  id: number;
  mssv: string;
  full_name: string;
  joining_date: string;
  face_enrolled: boolean;
}

interface EnrolledClass {
  id: number;
  class_name: string;
}

interface EnrolledSubject {
  id: number;
  class_id: number;
  class_name: string;
  subject_name: string;
  subject_code: string | null;
  teacher_name: string | null;
}

interface SubjectSummary {
  subject_id: number;
  subject_name: string;
  subject_code: string | null;
  teacher_name: string | null;
  class_id: number;
  class_name: string;
  total_sessions: number;
  present: number;
  late: number;
  absent: number;
  on_leave?: number;
  attended: number;
  percentage: number;
  needed_for_75?: number;
  safe_skips?: number;
}

interface OverallSummary {
  total_sessions: number;
  present: number;
  late: number;
  absent: number;
  attended: number;
  percentage: number;
}

interface AttendanceRecord {
  date: string;
  class_id: number;
  class_name: string;
  subject_id: number | null;
  subject_name: string;
  subject_code: string | null;
  status: string;
  check_in_time: string | null;
  confidence: number | null;
}

export interface StudentAttendanceResponse {
  student: StudentProfile;
  today: string;
  enrolled_classes: EnrolledClass[];
  enrolled_subjects: EnrolledSubject[];
  filters: {
    class_id: number | null;
    subject_id: number | null;
    start_date: string | null;
    end_date: string | null;
    effective_start: string;
    effective_end: string;
  };
  overall: OverallSummary;
  subjects: SubjectSummary[];
  records: AttendanceRecord[];
  calendar: CalendarPayload;
}

interface LeaveApplicationItem {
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
  created_at: string;
}

interface StudentDisputeItem {
  id: number;
  class_id: number;
  class_name: string;
  subject_id?: number | null;
  subject_name?: string | null;
  session_date: string;
  requested_status: string;
  reason: string;
  status: string;
  reviewed_by?: string | null;
  review_note?: string | null;
  created_at: string;
}

interface StudentTimetableSlot {
  id: number;
  class_name: string;
  subject_name: string;
  subject_code?: string | null;
  teacher_username?: string | null;
  day_of_week: number;
  start_time: string;
  end_time: string;
  room?: string | null;
}

interface InstNoticeItem {
  id: number;
  title: string;
  body: string;
  target_role: string;
  department_name: string;
  priority: string;
  created_by: string;
  created_at: string;
}

const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];

const formatIsoDate = (d: Date): string => {
  const year = d.getFullYear();
  const month = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${year}-${month}-${day}`;
};

export const StudentPortal: React.FC = () => {
  const { fetchWithAuth } = useApp();

  const [activeTab, setActiveTab] = useState<'attendance' | 'leaves' | 'disputes' | 'timetable' | 'face_id' | 'notices'>('attendance');

  const [selectedSubjectId, setSelectedSubjectId] = useState<string>('');
  const [startDate, setStartDate] = useState<string>('');
  const [endDate, setEndDate] = useState<string>('');

  const [data, setData] = useState<StudentAttendanceResponse | null>(null);
  const [leaves, setLeaves] = useState<LeaveApplicationItem[]>([]);
  const [disputes, setDisputes] = useState<StudentDisputeItem[]>([]);
  const [timetable, setTimetable] = useState<StudentTimetableSlot[]>([]);
  const [instNotices, setInstNotices] = useState<InstNoticeItem[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  // Dispute form state
  const [disputeClassId, setDisputeClassId] = useState<string>('');
  const [disputeSubjectId, setDisputeSubjectId] = useState<string>('');
  const [disputeDate, setDisputeDate] = useState<string>(() => formatIsoDate(new Date()));
  const [disputeRequestedStatus, setDisputeRequestedStatus] = useState<string>('PRESENT');
  const [disputeReason, setDisputeReason] = useState<string>('');
  const [disputeFeedback, setDisputeFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Student Self Face ID Enrollment state
  const [selfEnrollStatus, setSelfEnrollStatus] = useState<{ allowed: boolean; person_key: string; face_enrolled: boolean; image_count: number } | null>(null);
  const [isFaceCapturing, setIsFaceCapturing] = useState(false);
  const [faceCount, setFaceCount] = useState(0);
  const [faceQualityMsg, setFaceQualityMsg] = useState('Look straight at camera under good lighting');
  const [faceQualityOk, setFaceQualityOk] = useState(false);
  const [isFaceFinalizing, setIsFaceFinalizing] = useState(false);
  const [faceEnrollMsg, setFaceEnrollMsg] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const faceVideoRef = useRef<HTMLVideoElement | null>(null);
  const faceOverlayRef = useRef<HTMLCanvasElement | null>(null);
  const faceCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const faceStreamRef = useRef<MediaStream | null>(null);
  const faceTimerRef = useRef<number | null>(null);
  const faceInFlightRef = useRef<boolean>(false);
  const faceCountRef = useRef<number>(0);

  // Change password state
  const [showPasswordPanel, setShowPasswordPanel] = useState<boolean>(false);
  const [currentPassword, setCurrentPassword] = useState<string>('');
  const [newPassword, setNewPassword] = useState<string>('');
  const [confirmPassword, setConfirmPassword] = useState<string>('');
  const [passwordStatus, setPasswordStatus] = useState<{ type: 'success' | 'error'; text: string } | null>(null);
  const [isChangingPassword, setIsChangingPassword] = useState<boolean>(false);

  // Leave application form state
  const [leaveType, setLeaveType] = useState<string>('MEDICAL');
  const [leaveSubjectId, setLeaveSubjectId] = useState<string>('');
  const [leaveStartDate, setLeaveStartDate] = useState<string>(() => formatIsoDate(new Date()));
  const [leaveEndDate, setLeaveEndDate] = useState<string>(() => formatIsoDate(new Date()));
  const [leaveTitle, setLeaveTitle] = useState<string>('');
  const [leaveReason, setLeaveReason] = useState<string>('');
  const [leaveFile, setLeaveFile] = useState<File | null>(null);
  const [isSubmittingLeave, setIsSubmittingLeave] = useState<boolean>(false);
  const [leaveFeedback, setLeaveFeedback] = useState<{ type: 'success' | 'error'; text: string } | null>(null);

  // Inline attachment viewer
  const [previewLeave, setPreviewLeave] = useState<LeaveApplicationItem | null>(null);

  const buildQueryString = useCallback(() => {
    const params = new URLSearchParams();
    if (selectedSubjectId) params.set('subject_id', selectedSubjectId);
    if (startDate) params.set('start_date', startDate);
    if (endDate) params.set('end_date', endDate);
    const qs = params.toString();
    return qs ? `/api/student/me/attendance?${qs}` : '/api/student/me/attendance';
  }, [selectedSubjectId, startDate, endDate]);

  const refreshAll = useCallback(async () => {
    setIsLoading(true);
    setError(null);
    try {
      const [attRes, leaveRes, dispRes, ttRes, notRes, faceSt] = await Promise.all([
        fetchWithAuth<StudentAttendanceResponse>(buildQueryString()),
        fetchWithAuth<{ leaves: LeaveApplicationItem[] }>('/api/student/me/leaves'),
        fetchWithAuth<{ disputes: StudentDisputeItem[] }>('/api/student/me/disputes'),
        fetchWithAuth<{ slots: StudentTimetableSlot[] }>('/api/timetable'),
        fetchWithAuth<{ notices: InstNoticeItem[] }>('/api/notices'),
        fetchWithAuth<{ allowed: boolean; person_key: string; face_enrolled: boolean; image_count: number }>('/api/student/me/face-enroll/status'),
      ]);
      setData(attRes);
      setLeaves(leaveRes.leaves);
      setDisputes(dispRes.disputes || []);
      setTimetable(ttRes.slots || []);
      setInstNotices(notRes.notices || []);
      setSelfEnrollStatus(faceSt);
      setFaceCount(faceSt.image_count || 0);
      faceCountRef.current = faceSt.image_count || 0;
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load your attendance records.'));
    } finally {
      setIsLoading(false);
    }
  }, [fetchWithAuth, buildQueryString]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [attRes, leaveRes, dispRes, ttRes, notRes, faceSt] = await Promise.all([
          fetchWithAuth<StudentAttendanceResponse>(buildQueryString()),
          fetchWithAuth<{ leaves: LeaveApplicationItem[] }>('/api/student/me/leaves'),
          fetchWithAuth<{ disputes: StudentDisputeItem[] }>('/api/student/me/disputes'),
          fetchWithAuth<{ slots: StudentTimetableSlot[] }>('/api/timetable'),
          fetchWithAuth<{ notices: InstNoticeItem[] }>('/api/notices'),
          fetchWithAuth<{ allowed: boolean; person_key: string; face_enrolled: boolean; image_count: number }>('/api/student/me/face-enroll/status'),
        ]);
        if (!active) return;
        setData(attRes);
        setLeaves(leaveRes.leaves);
        setDisputes(dispRes.disputes || []);
        setTimetable(ttRes.slots || []);
        setInstNotices(notRes.notices || []);
        setSelfEnrollStatus(faceSt);
        setFaceCount(faceSt.image_count || 0);
        faceCountRef.current = faceSt.image_count || 0;
        if (attRes.enrolled_classes?.length) {
          setDisputeClassId((prev) => prev || String(attRes.enrolled_classes[0].id));
        }
        setError(null);
      } catch (err: unknown) {
        if (!active) return;
        setError(getErrorMessage(err, 'Failed to load your attendance records.'));
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [fetchWithAuth, buildQueryString]);

  const handleSubmitDispute = async (e: React.FormEvent) => {
    e.preventDefault();
    const targetClassId = disputeClassId ? Number(disputeClassId) : data?.enrolled_classes?.[0]?.id;
    if (!targetClassId) return;
    setDisputeFeedback(null);
    try {
      await fetchWithAuth('/api/student/me/disputes', {
        method: 'POST',
        body: JSON.stringify({
          class_id: targetClassId,
          subject_id: disputeSubjectId ? Number(disputeSubjectId) : null,
          date: disputeDate,
          requested_status: disputeRequestedStatus,
          reason: disputeReason,
        }),
      });
      setDisputeReason('');
      setDisputeFeedback({ type: 'success', text: 'Attendance dispute submitted for HOD/Teacher review.' });
      await refreshAll();
    } catch (err: unknown) {
      setDisputeFeedback({ type: 'error', text: getErrorMessage(err, 'Failed to submit dispute.') });
    }
  };

  const stopSelfFaceWebcam = useCallback(() => {
    if (faceTimerRef.current !== null) {
      window.clearInterval(faceTimerRef.current);
      faceTimerRef.current = null;
    }
    if (faceStreamRef.current) {
      faceStreamRef.current.getTracks().forEach((t) => t.stop());
      faceStreamRef.current = null;
    }
    if (faceVideoRef.current) {
      faceVideoRef.current.srcObject = null;
    }
    const overlay = faceOverlayRef.current;
    if (overlay) {
      overlay.getContext('2d')?.clearRect(0, 0, overlay.width, overlay.height);
    }
    faceInFlightRef.current = false;
    setIsFaceCapturing(false);
  }, []);

  useEffect(() => {
    return () => {
      stopSelfFaceWebcam();
    };
  }, [stopSelfFaceWebcam]);

  const sendSelfFaceFrame = async (forceSave = false) => {
    if (faceInFlightRef.current) return;
    const video = faceVideoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) return;
    if (!faceCanvasRef.current) {
      faceCanvasRef.current = document.createElement('canvas');
    }
    const canvas = faceCanvasRef.current;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    ctx.save();
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    ctx.restore();
    const dataUrl = canvas.toDataURL('image/jpeg', 0.85);

    faceInFlightRef.current = true;
    try {
      const saveIfValid = forceSave || faceCountRef.current < 8;
      const res = await fetchWithAuth<{
        ok: boolean;
        message: string;
        image_count: number;
        bbox: number[] | null;
        frame_width: number;
        frame_height: number;
      }>('/api/student/me/face-enroll/frame', {
        method: 'POST',
        body: JSON.stringify({ image_base64: dataUrl, save_if_valid: saveIfValid }),
      });
      setFaceQualityOk(Boolean(res.ok));
      setFaceQualityMsg(
        res.image_count >= 8 && !forceSave
          ? '8 / 8 valid photos captured! Click Verify & Enroll Face ID.'
          : res.message || 'Scanning...'
      );
      setFaceCount(res.image_count);
      faceCountRef.current = res.image_count;

      const overlay = faceOverlayRef.current;
      if (overlay && faceVideoRef.current && res.frame_width && res.frame_height) {
        const w = faceVideoRef.current.clientWidth || res.frame_width;
        const h = faceVideoRef.current.clientHeight || res.frame_height;
        if (overlay.width !== w || overlay.height !== h) {
          overlay.width = w;
          overlay.height = h;
        }
        const octx = overlay.getContext('2d');
        if (octx) {
          octx.clearRect(0, 0, w, h);
          if (res.bbox) {
            const [bx, by, bw, bh] = res.bbox;
            const sx = w / res.frame_width;
            const sy = h / res.frame_height;
            octx.strokeStyle = res.ok ? '#22c55e' : '#f59e0b';
            octx.lineWidth = 3;
            octx.strokeRect(bx * sx, by * sy, bw * sx, bh * sy);
          }
        }
      }
    } catch (err: unknown) {
      console.error('Self face frame error:', err);
    } finally {
      faceInFlightRef.current = false;
    }
  };

  const handleStartSelfFaceEnroll = async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setFaceEnrollMsg({ type: 'error', text: 'Browser camera is unavailable. Please use Chrome/Edge over HTTPS or localhost.' });
      return;
    }
    setFaceEnrollMsg(null);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 360 } },
        audio: false,
      });
      faceStreamRef.current = stream;
      setIsFaceCapturing(true);
      window.setTimeout(async () => {
        if (faceVideoRef.current) {
          faceVideoRef.current.srcObject = stream;
          await faceVideoRef.current.play().catch(() => {});
        }
        if (faceTimerRef.current !== null) window.clearInterval(faceTimerRef.current);
        faceTimerRef.current = window.setInterval(() => {
          void sendSelfFaceFrame(false);
        }, 450);
      }, 60);
    } catch (err: unknown) {
      stopSelfFaceWebcam();
      setFaceEnrollMsg({ type: 'error', text: getErrorMessage(err, 'Unable to open webcam.') });
    }
  };

  const handleFinalizeSelfFace = async () => {
    stopSelfFaceWebcam();
    setIsFaceFinalizing(true);
    setFaceEnrollMsg(null);
    try {
      const res = await fetchWithAuth<{ ok: boolean; message?: string }>('/api/student/me/face-enroll/finalize', {
        method: 'POST',
        body: JSON.stringify({}),
      });
      setFaceEnrollMsg({ type: res.ok ? 'success' : 'error', text: res.message || 'Face ID enrolled successfully.' });
      await refreshAll();
    } catch (err: unknown) {
      setFaceEnrollMsg({ type: 'error', text: getErrorMessage(err, 'Failed to enroll Face ID.') });
    } finally {
      setIsFaceFinalizing(false);
    }
  };

  const applyDatePreset = (preset: 'all' | '30d' | '7d' | 'today') => {
    if (preset === 'all') {
      setStartDate('');
      setEndDate('');
      return;
    }
    const now = new Date();
    const end = formatIsoDate(now);
    const startObj = new Date(now);
    if (preset === '30d') {
      startObj.setDate(startObj.getDate() - 29);
    } else if (preset === '7d') {
      startObj.setDate(startObj.getDate() - 6);
    }
    setStartDate(formatIsoDate(startObj));
    setEndDate(end);
  };

  const handleExportCsv = () => {
    if (!data) return;
    const header = ['Roll No', 'Full Name', 'Class', 'Subject', 'Date', 'Status', 'Check-in Time', 'Confidence'];
    const escapeCell = (val: string | number | null) => {
      const s = val === null || val === undefined ? '' : String(val);
      return `"${s.replace(/"/g, '""')}"`;
    };
    const lines = [
      header.join(','),
      ...data.records.map((r) =>
        [
          escapeCell(data.student.mssv),
          escapeCell(data.student.full_name),
          escapeCell(r.class_name),
          escapeCell(r.subject_name),
          escapeCell(r.date),
          escapeCell(r.status),
          escapeCell(r.check_in_time || '--'),
          escapeCell(r.confidence !== null ? `${Math.round(r.confidence * 100)}%` : '--'),
        ].join(',')
      ),
    ];
    const blob = new Blob([lines.join('\n')], { type: 'text/csv;charset=utf-8;' });
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `attendance_${data.student.mssv}.csv`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.URL.revokeObjectURL(url);
  };

  const handlePasswordSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setPasswordStatus(null);
    if (newPassword.length < 4) {
      setPasswordStatus({ type: 'error', text: 'New password must be at least 4 characters long.' });
      return;
    }
    if (newPassword !== confirmPassword) {
      setPasswordStatus({ type: 'error', text: 'New password and confirmation do not match.' });
      return;
    }

    setIsChangingPassword(true);
    try {
      const res = await fetchWithAuth<{ ok: boolean; message: string }>('/api/student/change-password', {
        method: 'POST',
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setPasswordStatus({ type: 'success', text: res.message || 'Password updated successfully.' });
      setCurrentPassword('');
      setNewPassword('');
      setConfirmPassword('');
    } catch (err: unknown) {
      setPasswordStatus({
        type: 'error',
        text: getErrorMessage(err, 'Failed to change password.'),
      });
    } finally {
      setIsChangingPassword(false);
    }
  };

  const handleSubmitLeave = async (e: React.FormEvent) => {
    e.preventDefault();
    setLeaveFeedback(null);
    setIsSubmittingLeave(true);

    try {
      const activeToken = localStorage.getItem('token');
      if (!activeToken) {
        throw new Error('Authentication token is missing.');
      }

      const formData = new FormData();
      formData.append('leave_type', leaveType);
      formData.append('title', leaveTitle);
      formData.append('reason', leaveReason);
      formData.append('start_date', leaveStartDate);
      formData.append('end_date', leaveEndDate);
      if (leaveSubjectId) {
        formData.append('subject_id', leaveSubjectId);
      }
      if (leaveFile) {
        formData.append('file', leaveFile);
      }

      const response = await fetch(`${API_BASE_URL}/api/student/me/leaves`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${activeToken}` },
        body: formData,
      });

      if (!response.ok) {
        const errJson = await response.json().catch(() => ({}));
        throw new Error((errJson as { detail?: string }).detail || 'Failed to submit leave application.');
      }

      setLeaveFeedback({
        type: 'success',
        text: 'Leave application submitted to faculty! You can track approval status below.',
      });
      setLeaveTitle('');
      setLeaveReason('');
      setLeaveFile(null);
      await refreshAll();
    } catch (err: unknown) {
      setLeaveFeedback({
        type: 'error',
        text: getErrorMessage(err, 'Failed to submit leave application.'),
      });
    } finally {
      setIsSubmittingLeave(false);
    }
  };

  const handleWithdrawLeave = async (leaveId: number) => {
    if (!window.confirm('Withdraw this pending leave application?')) return;
    setLeaveFeedback(null);
    try {
      await fetchWithAuth(`/api/student/me/leaves/${leaveId}`, { method: 'DELETE' });
      setLeaveFeedback({ type: 'success', text: 'Leave application withdrawn.' });
      await refreshAll();
    } catch (err: unknown) {
      setLeaveFeedback({
        type: 'error',
        text: getErrorMessage(err, 'Failed to withdraw leave application.'),
      });
    }
  };

  const getProgressColor = (pct: number) => {
    if (pct >= 75) return 'var(--success)';
    if (pct >= 60) return 'var(--warning)';
    return 'var(--danger)';
  };

  const getStatusBadgeClass = (statusVal: string) => {
    const normalized = statusVal.toLowerCase();
    if (normalized === 'present' || normalized === 'approved') return 'badge badge-present';
    if (normalized === 'late' || normalized === 'pending') return 'badge badge-late';
    if (normalized === 'on_leave') return 'badge badge-present';
    return 'badge badge-absent';
  };

  const student = data?.student;
  const overall = data?.overall;
  const subjects = data?.subjects ?? [];
  const enrolledClasses = data?.enrolled_classes ?? [];
  const enrolledSubjects = data?.enrolled_subjects ?? [];
  const records = data?.records ?? [];
  const upcomingEvents = data?.calendar.upcoming_events ?? [];
  const pendingLeavesCount = leaves.filter((l) => l.status === 'PENDING').length;

  return (
    <div>
      {/* Header Banner */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '1rem',
          marginBottom: '1.25rem',
        }}
      >
        <div>
          <h1 className="font-display" style={{ fontSize: '2.35rem', fontWeight: 600 }}>
            Student Portal
          </h1>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>
            {student
              ? `${student.full_name} (Roll No: ${student.mssv} · Class: ${enrolledClasses.map((c) => c.class_name).join(', ') || '--'} · Joined: ${student.joining_date})`
              : 'View your attendance, apply for leave with proof documents, and check campus events.'}
          </p>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.65rem', alignItems: 'center' }}>
          {student && (
            <span
              className={`badge ${student.face_enrolled ? 'badge-present' : 'badge-absent'}`}
              style={{ height: '36px', padding: '0 0.85rem', display: 'inline-flex', alignItems: 'center', gap: '0.4rem' }}
            >
              <UserCheck size={14} />
              {student.face_enrolled ? 'Face ID Active' : 'Face Not Enrolled'}
            </span>
          )}
          <button
            type="button"
            className="btn"
            onClick={() => {
              setShowPasswordPanel((prev) => !prev);
              setPasswordStatus(null);
            }}
            style={{ gap: '0.4rem' }}
          >
            <KeyRound size={15} />
            {showPasswordPanel ? 'Hide Password' : 'Change Password'}
          </button>
          <button
            type="button"
            className="btn"
            onClick={handleExportCsv}
            disabled={!data || records.length === 0}
            style={{ gap: '0.4rem' }}
          >
            <Download size={15} />
            Export CSV
          </button>
          <button
            type="button"
            className="btn"
            onClick={() => window.print()}
            style={{ gap: '0.4rem' }}
          >
            <Printer size={15} />
            Print
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => void refreshAll()}
            disabled={isLoading}
            style={{ gap: '0.4rem' }}
          >
            <RefreshCw size={15} className={isLoading ? 'spin' : ''} />
            Refresh
          </button>
        </div>
      </div>

      {/* Section Navigation Pills */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem', marginBottom: '1.5rem' }}>
        <button
          type="button"
          className={`btn ${activeTab === 'attendance' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('attendance')}
          style={{ gap: '0.45rem' }}
        >
          <Calendar size={16} /> My Attendance & Calendar
        </button>
        <button
          type="button"
          className={`btn ${activeTab === 'leaves' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('leaves')}
          style={{ gap: '0.45rem' }}
        >
          <FilePlus2 size={16} /> Leave Applications ({leaves.length}{pendingLeavesCount > 0 ? ` · ${pendingLeavesCount} Pending` : ''})
        </button>
        <button
          type="button"
          className={`btn ${activeTab === 'disputes' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('disputes')}
          style={{ gap: '0.45rem' }}
        >
          Attendance Disputes ({disputes.length})
        </button>
        <button
          type="button"
          className={`btn ${activeTab === 'timetable' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('timetable')}
          style={{ gap: '0.45rem' }}
        >
          My Timetable ({timetable.length})
        </button>
        <button
          type="button"
          className={`btn ${activeTab === 'face_id' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('face_id')}
          style={{ gap: '0.45rem' }}
        >
          <Camera size={16} /> Self Face ID ({student?.face_enrolled ? 'Enrolled' : 'Setup'})
        </button>
        <button
          type="button"
          className={`btn ${activeTab === 'notices' ? 'btn-primary' : ''}`}
          onClick={() => setActiveTab('notices')}
          style={{ gap: '0.45rem' }}
        >
          <Sparkles size={16} /> Notices &amp; Holidays ({instNotices.length + upcomingEvents.length})
        </button>
      </div>

      {/* Inline Change Password Panel */}
      {showPasswordPanel && (
        <div className="zuzo-card" style={{ marginBottom: '1.5rem' }}>
          <h3 className="zuzo-card-title">Update Account Password</h3>
          {passwordStatus && (
            <div
              style={{
                padding: '0.75rem 1rem',
                borderRadius: '8px',
                marginBottom: '1rem',
                fontSize: '0.85rem',
                backgroundColor: passwordStatus.type === 'success' ? 'var(--success-bg)' : 'var(--danger-bg)',
                color: passwordStatus.type === 'success' ? 'var(--success)' : 'var(--danger)',
              }}
            >
              {passwordStatus.text}
            </div>
          )}
          <form onSubmit={handlePasswordSubmit}>
            <div className="grid-3" style={{ gap: '1rem', alignItems: 'end' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Current Password</label>
                <input
                  type="password"
                  className="form-input"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="Default is your Roll No."
                  required
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">New Password</label>
                <input
                  type="password"
                  className="form-input"
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder="Minimum 4 characters"
                  required
                />
              </div>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Confirm New Password</label>
                <input
                  type="password"
                  className="form-input"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Re-enter new password"
                  required
                />
              </div>
            </div>
            <div style={{ marginTop: '1rem', display: 'flex', justifyContent: 'flex-end', gap: '0.5rem' }}>
              <button type="submit" className="btn btn-primary" disabled={isChangingPassword}>
                {isChangingPassword ? 'Updating...' : 'Save New Password'}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* Error Alert */}
      {error && (
        <div
          className="zuzo-card"
          style={{
            backgroundColor: 'var(--danger-bg)',
            border: '1px solid rgba(197, 34, 31, 0.2)',
            color: 'var(--danger)',
            padding: '1rem',
            marginBottom: '1.5rem',
          }}
        >
          {error}
        </div>
      )}

      {activeTab === 'attendance' && (
        <>
          {/* Low Attendance Alert (< 75%) */}
          {overall && overall.total_sessions > 0 && overall.percentage < 75 && (
            <div
              className="zuzo-card"
              style={{
                backgroundColor: 'var(--warning-bg)',
                border: '1px solid rgba(217, 119, 6, 0.25)',
                color: '#92400e',
                display: 'flex',
                alignItems: 'center',
                gap: '0.85rem',
                padding: '0.9rem 1.25rem',
                marginBottom: '1.5rem',
              }}
            >
              <AlertTriangle size={20} style={{ flexShrink: 0, color: 'var(--warning)' }} />
              <div style={{ fontSize: '0.88rem' }}>
                <strong>Attendance Notice:</strong> Your attendance in the selected view is{' '}
                <strong className="mono">{overall.percentage}%</strong>, which is below the recommended 75% threshold.
              </div>
            </div>
          )}

          {/* Overall Summary Cards */}
          <div className="grid-3" style={{ marginBottom: '1.5rem' }}>
            <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.15rem', marginBottom: 0 }}>
              <div style={{ backgroundColor: 'var(--surface-raised)', color: 'var(--primary)', padding: '0.9rem', borderRadius: '12px' }}>
                <Calendar size={22} />
              </div>
              <div>
                <div style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  Overall Subject Attendance
                </div>
                <div className="mono" style={{ fontSize: '1.75rem', fontWeight: 700, color: overall ? getProgressColor(overall.percentage) : 'var(--text-primary)' }}>
                  {overall ? `${overall.percentage}%` : '--'}
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                  {overall ? `${overall.attended} / ${overall.total_sessions} sessions attended` : 'Loading...'}
                </div>
              </div>
            </div>

            <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.15rem', marginBottom: 0 }}>
              <div style={{ backgroundColor: 'var(--success-bg)', color: 'var(--success)', padding: '0.9rem', borderRadius: '12px' }}>
                <CheckCircle2 size={22} />
              </div>
              <div>
                <div style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  Present & Late
                </div>
                <div style={{ display: 'flex', alignItems: 'baseline', gap: '0.75rem' }}>
                  <span className="mono" style={{ fontSize: '1.75rem', fontWeight: 700, color: 'var(--success)' }}>
                    {overall?.present ?? 0}
                  </span>
                  <span style={{ fontSize: '0.85rem', color: 'var(--warning)', fontWeight: 600 }} className="mono">
                    + {overall?.late ?? 0} late
                  </span>
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Verified check-ins</div>
              </div>
            </div>

            <div className="zuzo-card" style={{ display: 'flex', alignItems: 'center', gap: '1.15rem', marginBottom: 0 }}>
              <div style={{ backgroundColor: 'var(--danger-bg)', color: 'var(--danger)', padding: '0.9rem', borderRadius: '12px' }}>
                <XCircle size={22} />
              </div>
              <div>
                <div style={{ fontSize: '0.72rem', fontWeight: 600, color: 'var(--text-muted)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
                  Missed Sessions
                </div>
                <div className="mono" style={{ fontSize: '1.75rem', fontWeight: 700, color: 'var(--danger)' }}>
                  {overall?.absent ?? 0}
                </div>
                <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>Holidays & approved leaves excluded</div>
              </div>
            </div>
          </div>

          {/* Filter Controls (Anytime / Any Subject) */}
          <div className="zuzo-card" style={{ marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '0.75rem', marginBottom: '1rem' }}>
              <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 600 }}>
                <Filter size={16} color="var(--primary)" />
                <span>Filter by Subject & Date Range</span>
              </div>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.4rem' }}>
                <button type="button" className="btn" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => applyDatePreset('all')}>
                  From Joining Date
                </button>
                <button type="button" className="btn" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => applyDatePreset('30d')}>
                  Last 30 Days
                </button>
                <button type="button" className="btn" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => applyDatePreset('7d')}>
                  Last 7 Days
                </button>
                <button type="button" className="btn" style={{ height: '32px', fontSize: '0.78rem', padding: '0 0.7rem' }} onClick={() => applyDatePreset('today')}>
                  Today
                </button>
              </div>
            </div>

            <div className="grid-3" style={{ gap: '1rem' }}>
              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">Subject (Defined by Teacher)</label>
                <select
                  className="form-input"
                  value={selectedSubjectId}
                  onChange={(e) => setSelectedSubjectId(e.target.value)}
                >
                  <option value="">All Subjects ({enrolledSubjects.length})</option>
                  {enrolledSubjects.map((sub) => (
                    <option key={sub.id} value={String(sub.id)}>
                      {sub.subject_name}{sub.subject_code ? ` (${sub.subject_code})` : ''} — {sub.class_name}
                    </option>
                  ))}
                </select>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">From Date</label>
                <input
                  type="date"
                  className="form-input"
                  value={startDate}
                  min={student?.joining_date}
                  max={data?.today}
                  onChange={(e) => setStartDate(e.target.value)}
                />
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label">To Date</label>
                <input
                  type="date"
                  className="form-input"
                  value={endDate}
                  min={student?.joining_date}
                  max={data?.today}
                  onChange={(e) => setEndDate(e.target.value)}
                />
              </div>
            </div>
          </div>

          {/* Calendar View (Joining Date till Today) */}
          {data?.calendar && student && (
            <AttendanceCalendar
              calendar={data.calendar}
              joiningDate={student.joining_date}
              today={data.today}
            />
          )}

          {/* Subject-wise Breakdown Cards with 75% Planner */}
          <div className="zuzo-card" style={{ marginBottom: '1.5rem' }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Subject-wise Attendance & 75% Target Planner</h3>
              {selectedSubjectId && (
                <button
                  type="button"
                  className="btn"
                  style={{ height: '30px', fontSize: '0.75rem', padding: '0 0.65rem' }}
                  onClick={() => setSelectedSubjectId('')}
                >
                  Show All Subjects
                </button>
              )}
            </div>

            {subjects.length === 0 ? (
              <div style={{ padding: '1.5rem', textAlign: 'center', color: 'var(--text-muted)' }}>
                No teacher-defined subjects have been added to your class yet.
              </div>
            ) : (
              <div className="grid-2" style={{ gap: '1rem' }}>
                {subjects.map((sub, idx) => {
                  const isSelected = selectedSubjectId === String(sub.subject_id);
                  const barColor = getProgressColor(sub.percentage);
                  return (
                    <div
                      key={`${sub.subject_id ?? 'sub'}-${idx}`}
                      onClick={() =>
                        setSelectedSubjectId((prev) =>
                          prev === String(sub.subject_id) ? '' : String(sub.subject_id)
                        )
                      }
                      role="button"
                      tabIndex={0}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') {
                          e.preventDefault();
                          setSelectedSubjectId((prev) =>
                            prev === String(sub.subject_id) ? '' : String(sub.subject_id)
                          );
                        }
                      }}
                      style={{
                        border: isSelected ? '2px solid var(--primary)' : '1px solid var(--border)',
                        borderRadius: '10px',
                        padding: '1rem 1.15rem',
                        cursor: 'pointer',
                        backgroundColor: isSelected ? 'var(--surface-raised)' : 'transparent',
                        transition: 'border-color 0.15s ease',
                      }}
                    >
                      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.35rem' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem', fontWeight: 700, fontSize: '1rem' }}>
                          <BookOpen size={16} color="var(--primary)" />
                          <span>{sub.subject_name}</span>
                          {sub.subject_code && (
                            <span className="mono" style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                              ({sub.subject_code})
                            </span>
                          )}
                        </div>
                        <span className="mono" style={{ fontWeight: 700, fontSize: '1.1rem', color: barColor }}>
                          {sub.percentage}%
                        </span>
                      </div>

                      <div style={{ fontSize: '0.76rem', color: 'var(--text-muted)', marginBottom: '0.55rem' }}>
                        Class: {sub.class_name}{sub.teacher_name ? ` · Teacher: ${sub.teacher_name}` : ''}
                      </div>

                      <div
                        style={{
                          width: '100%',
                          height: '8px',
                          backgroundColor: 'var(--surface-raised)',
                          borderRadius: '999px',
                          overflow: 'hidden',
                          marginBottom: '0.75rem',
                        }}
                      >
                        <div
                          style={{
                            width: `${Math.min(100, Math.max(0, sub.percentage))}%`,
                            height: '100%',
                            backgroundColor: barColor,
                            borderRadius: '999px',
                          }}
                        />
                      </div>

                      <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', color: 'var(--text-muted)', marginBottom: '0.35rem' }}>
                        <span>
                          Sessions: <strong className="mono">{sub.total_sessions}</strong>
                        </span>
                        <span style={{ display: 'flex', gap: '0.75rem' }}>
                          <span style={{ color: 'var(--success)' }}>P: <strong className="mono">{sub.present}</strong></span>
                          <span style={{ color: 'var(--warning)' }}>L: <strong className="mono">{sub.late}</strong></span>
                          <span style={{ color: 'var(--danger)' }}>A: <strong className="mono">{sub.absent}</strong></span>
                          {(sub.on_leave ?? 0) > 0 && (
                            <span style={{ color: '#0d9488' }}>Leave: <strong className="mono">{sub.on_leave}</strong></span>
                          )}
                        </span>
                      </div>

                      {sub.total_sessions > 0 && (
                        <div style={{ fontSize: '0.74rem', color: sub.percentage < 75 ? 'var(--warning)' : 'var(--success)', fontWeight: 600 }}>
                          {(sub.needed_for_75 ?? 0) > 0
                            ? `Recovery goal: Attend next ${sub.needed_for_75} session(s) to reach 75%`
                            : `Safe margin: Can miss up to ${sub.safe_skips ?? 0} session(s) while staying ≥ 75%`}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Session-by-Session History Table */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
              <h3 className="zuzo-card-title" style={{ marginBottom: 0 }}>Session Attendance History</h3>
              <span style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                Showing <strong className="mono">{records.length}</strong> record(s)
              </span>
            </div>

            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Date</th>
                    <th>Subject</th>
                    <th>Class</th>
                    <th>Check-in Time</th>
                    <th>Confidence</th>
                    <th style={{ textAlign: 'right' }}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {records.map((rec, idx) => (
                    <tr key={`${rec.class_id}-${rec.subject_id ?? 'g'}-${rec.date}-${idx}`}>
                      <td className="mono">{rec.date}</td>
                      <td style={{ fontWeight: 600 }}>{rec.subject_name}</td>
                      <td style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>{rec.class_name}</td>
                      <td className="mono">
                        {rec.check_in_time ? (
                          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.35rem' }}>
                            <Clock size={13} color="var(--text-muted)" />
                            {rec.check_in_time}
                          </span>
                        ) : (
                          <span style={{ color: 'var(--text-muted)' }}>--</span>
                        )}
                      </td>
                      <td className="mono">
                        {rec.confidence !== null ? `${Math.round(rec.confidence * 100)}%` : '--'}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <span className={getStatusBadgeClass(rec.status)}>
                          {rec.status}
                        </span>
                      </td>
                    </tr>
                  ))}
                  {records.length === 0 && !isLoading && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                        No held attendance sessions found for the selected subject and date range.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {/* TAB 2: STUDENT LEAVE APPLICATIONS */}
      {activeTab === 'leaves' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          {/* Apply Form */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Submit Leave Application to Faculty</h3>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
              Upload a medical certificate, event duty letter, or supporting proof (PDF, PNG, JPG, WEBP, or TXT, up to 5 MB). Teachers can preview the document directly in browser without downloading.
            </p>

            {leaveFeedback && (
              <div
                style={{
                  padding: '0.85rem 1rem',
                  borderRadius: '8px',
                  marginBottom: '1rem',
                  fontSize: '0.86rem',
                  backgroundColor: leaveFeedback.type === 'success' ? 'var(--success-bg)' : 'var(--danger-bg)',
                  color: leaveFeedback.type === 'success' ? 'var(--success)' : 'var(--danger)',
                }}
              >
                {leaveFeedback.text}
              </div>
            )}

            <form onSubmit={handleSubmitLeave}>
              <div className="grid-2" style={{ gap: '1rem' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Leave Category *</label>
                  <select
                    className="form-input"
                    value={leaveType}
                    onChange={(e) => setLeaveType(e.target.value)}
                  >
                    <option value="MEDICAL">Medical / Sick Leave</option>
                    <option value="DUTY">Duty Leave (Hackathon / Sports / Official)</option>
                    <option value="ACADEMIC">Academic / Conference</option>
                    <option value="PERSONAL">Family / Personal</option>
                  </select>
                </div>

                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">Subject (Optional)</label>
                  <select
                    className="form-input"
                    value={leaveSubjectId}
                    onChange={(e) => setLeaveSubjectId(e.target.value)}
                  >
                    <option value="">All Subjects in My Class</option>
                    {enrolledSubjects.map((sub) => (
                      <option key={sub.id} value={String(sub.id)}>
                        {sub.subject_name}{sub.subject_code ? ` (${sub.subject_code})` : ''} — {sub.class_name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">From Date *</label>
                  <input
                    type="date"
                    className="form-input"
                    value={leaveStartDate}
                    onChange={(e) => setLeaveStartDate(e.target.value)}
                    required
                  />
                </div>

                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label">To Date *</label>
                  <input
                    type="date"
                    className="form-input"
                    value={leaveEndDate}
                    min={leaveStartDate}
                    onChange={(e) => setLeaveEndDate(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div className="form-group" style={{ marginTop: '1rem' }}>
                <label className="form-label">Application Title *</label>
                <input
                  type="text"
                  className="form-input"
                  value={leaveTitle}
                  onChange={(e) => setLeaveTitle(e.target.value)}
                  placeholder="e.g. Fever & Doctor Consultation / Smart India Hackathon Duty Leave"
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label">Detailed Reason *</label>
                <textarea
                  className="form-input"
                  rows={3}
                  value={leaveReason}
                  onChange={(e) => setLeaveReason(e.target.value)}
                  placeholder="Explain the dates and reason clearly for your faculty reviewer..."
                  style={{ height: 'auto', paddingTop: '0.6rem', paddingBottom: '0.6rem' }}
                  required
                />
              </div>

              <div className="form-group">
                <label className="form-label">Supporting Document / Proof (Optional)</label>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.75rem', alignItems: 'center' }}>
                  <input
                    id="student-leave-file"
                    type="file"
                    accept=".pdf,.png,.jpg,.jpeg,.webp,.gif,.txt"
                    onChange={(e) => setLeaveFile(e.target.files?.[0] || null)}
                    style={{ display: 'none' }}
                  />
                  <label
                    htmlFor="student-leave-file"
                    className="btn"
                    style={{ borderStyle: 'dashed', borderColor: 'var(--primary)', cursor: 'pointer', gap: '0.45rem' }}
                  >
                    <Upload size={15} />
                    {leaveFile ? leaveFile.name : 'Choose PDF or Image Proof...'}
                  </label>
                  {leaveFile && (
                    <button
                      type="button"
                      className="btn"
                      onClick={() => setLeaveFile(null)}
                      style={{ height: '34px', fontSize: '0.8rem' }}
                    >
                      Clear File
                    </button>
                  )}
                </div>
              </div>

              <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                <button type="submit" className="btn btn-primary" disabled={isSubmittingLeave} style={{ gap: '0.45rem' }}>
                  <FilePlus2 size={16} />
                  {isSubmittingLeave ? 'Submitting...' : 'Submit Leave Application'}
                </button>
              </div>
            </form>
          </div>

          {/* Leave History */}
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">My Leave Application History</h3>
            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Dates</th>
                    <th>Type & Title</th>
                    <th>Scope</th>
                    <th>Attachment</th>
                    <th>Faculty Review</th>
                    <th style={{ textAlign: 'right' }}>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {leaves.map((lv) => (
                    <tr key={lv.id}>
                      <td className="mono" style={{ fontSize: '0.82rem' }}>
                        {lv.start_date === lv.end_date ? lv.start_date : `${lv.start_date} → ${lv.end_date}`}
                      </td>
                      <td>
                        <div style={{ fontWeight: 700 }}>{lv.title}</div>
                        <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                          [{lv.leave_type}] {lv.reason}
                        </div>
                      </td>
                      <td style={{ fontSize: '0.82rem' }}>
                        {lv.subject_name || lv.class_name || 'All Subjects'}
                      </td>
                      <td>
                        {lv.has_attachment && lv.attachment_name ? (
                          <button
                            type="button"
                            className="btn"
                            style={{ height: '30px', fontSize: '0.76rem', padding: '0 0.6rem', gap: '0.35rem' }}
                            onClick={() => setPreviewLeave(lv)}
                          >
                            <Eye size={13} /> View File
                          </button>
                        ) : (
                          <span style={{ color: 'var(--text-muted)', fontSize: '0.8rem' }}>None</span>
                        )}
                      </td>
                      <td style={{ fontSize: '0.8rem' }}>
                        {lv.reviewer_username ? (
                          <div>
                            <strong>{lv.reviewer_username}</strong>
                            {lv.reviewer_note && (
                              <div style={{ color: 'var(--text-muted)' }}>{lv.reviewer_note}</div>
                            )}
                          </div>
                        ) : (
                          <span style={{ color: 'var(--text-muted)' }}>Awaiting review</span>
                        )}
                      </td>
                      <td style={{ textAlign: 'right' }}>
                        <div style={{ display: 'inline-flex', alignItems: 'center', gap: '0.45rem' }}>
                          <span className={getStatusBadgeClass(lv.status)}>
                            {lv.status}
                          </span>
                          {lv.status === 'PENDING' && (
                            <button
                              type="button"
                              className="btn btn-danger"
                              style={{ height: '26px', padding: '0 0.45rem', fontSize: '0.72rem', gap: '0.25rem' }}
                              onClick={() => void handleWithdrawLeave(lv.id)}
                              title="Withdraw pending leave"
                            >
                              <Trash2 size={12} /> Withdraw
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                  {leaves.length === 0 && (
                    <tr>
                      <td colSpan={6} style={{ textAlign: 'center', padding: '2rem', color: 'var(--text-muted)' }}>
                        You have not submitted any leave applications yet.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2B: ATTENDANCE DISPUTES */}
      {activeTab === 'disputes' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Raise Attendance Dispute / Correction</h3>
            <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
              Were you present in class when marked absent or missed by camera? Submit a dispute for HOD/Admin approval.
            </p>
            {disputeFeedback && (
              <div style={{
                padding: '0.75rem 1rem',
                borderRadius: '8px',
                marginBottom: '1rem',
                backgroundColor: disputeFeedback.type === 'success' ? 'var(--success-bg)' : 'var(--danger-bg)',
                color: disputeFeedback.type === 'success' ? 'var(--success)' : 'var(--danger)',
              }}>
                {disputeFeedback.text}
              </div>
            )}
            <form onSubmit={handleSubmitDispute} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '0.75rem', alignItems: 'end' }}>
              <div>
                <label className="form-label">Class</label>
                <select className="form-input" value={disputeClassId} onChange={(e) => setDisputeClassId(e.target.value)} required>
                  {enrolledClasses.map((c) => (
                    <option key={c.id} value={c.id}>{c.class_name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="form-label">Subject (optional)</label>
                <select className="form-input" value={disputeSubjectId} onChange={(e) => setDisputeSubjectId(e.target.value)}>
                  <option value="">All / General Session</option>
                  {(data?.enrolled_subjects || []).map((s) => (
                    <option key={s.id} value={s.id}>{s.subject_name}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="form-label">Date *</label>
                <input className="form-input" type="date" value={disputeDate} onChange={(e) => setDisputeDate(e.target.value)} required />
              </div>
              <div>
                <label className="form-label">Claimed Status</label>
                <select className="form-input" value={disputeRequestedStatus} onChange={(e) => setDisputeRequestedStatus(e.target.value)}>
                  <option value="PRESENT">PRESENT</option>
                  <option value="LATE">LATE</option>
                </select>
              </div>
              <div style={{ gridColumn: '1 / -1' }}>
                <label className="form-label">Reason & Proof Notes *</label>
                <input className="form-input" placeholder="e.g. Attended 10:00 AM lecture in Lab-2, camera missed back row" value={disputeReason} onChange={(e) => setDisputeReason(e.target.value)} required />
              </div>
              <button type="submit" className="btn btn-primary">Submit Dispute</button>
            </form>
          </div>

          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">My Submitted Disputes ({disputes.length})</h3>
            <div className="table-container">
              <table className="zuzo-table">
                <thead>
                  <tr>
                    <th>Session Date</th>
                    <th>Class / Subject</th>
                    <th>Requested</th>
                    <th>Reason</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {disputes.length === 0 ? (
                    <tr><td colSpan={5} style={{ color: 'var(--text-muted)' }}>No attendance disputes raised yet.</td></tr>
                  ) : (
                    disputes.map((d) => (
                      <tr key={d.id}>
                        <td className="mono">{d.session_date}</td>
                        <td>{d.class_name}{d.subject_name ? ` · ${d.subject_name}` : ''}</td>
                        <td><span className="badge badge-late">{d.requested_status}</span></td>
                        <td>{d.reason}</td>
                        <td>
                          <span className={`badge ${d.status === 'APPROVED' ? 'badge-present' : d.status === 'REJECTED' ? 'badge-absent' : 'badge-late'}`}>
                            {d.status}
                          </span>
                        </td>
                      </tr>
                    ))
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* TAB 2C: PERSONAL TIMETABLE */}
      {activeTab === 'timetable' && (
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <h3 className="zuzo-card-title">My Weekly Timetable</h3>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
            Weekly lecture slots configured for your enrolled classes and subjects.
          </p>
          <div className="table-container">
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Day</th>
                  <th>Time</th>
                  <th>Subject</th>
                  <th>Class</th>
                  <th>Faculty</th>
                  <th>Room</th>
                </tr>
              </thead>
              <tbody>
                {timetable.length === 0 ? (
                  <tr><td colSpan={6} style={{ color: 'var(--text-muted)' }}>No timetable slots scheduled yet.</td></tr>
                ) : (
                  timetable.map((slot) => (
                    <tr key={slot.id}>
                      <td><strong>{DAY_NAMES[slot.day_of_week] ?? slot.day_of_week}</strong></td>
                      <td className="mono">{slot.start_time} – {slot.end_time}</td>
                      <td>{slot.subject_code ? `${slot.subject_code} · ` : ''}{slot.subject_name}</td>
                      <td>{slot.class_name}</td>
                      <td>{slot.teacher_username || '-'}</td>
                      <td>{slot.room || '-'}</td>
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* TAB 2D: STUDENT SELF FACE ID ENROLLMENT */}
      {activeTab === 'face_id' && (
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <h3 className="zuzo-card-title">Self Face ID Registration</h3>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1rem' }}>
            Capture 8 clear webcam photos to register your Face ID ({selfEnrollStatus?.person_key || student?.mssv}). Duplicate faces matching another student profile are automatically rejected.
          </p>

          {faceEnrollMsg && (
            <div style={{
              padding: '0.85rem 1rem',
              borderRadius: '8px',
              marginBottom: '1rem',
              backgroundColor: faceEnrollMsg.type === 'success' ? 'var(--success-bg)' : 'var(--danger-bg)',
              color: faceEnrollMsg.type === 'success' ? 'var(--success)' : 'var(--danger)',
              fontWeight: 500,
            }}>
              {faceEnrollMsg.text}
            </div>
          )}

          {selfEnrollStatus && !selfEnrollStatus.allowed ? (
            <div style={{ padding: '1rem', backgroundColor: 'var(--danger-bg)', color: 'var(--danger)', borderRadius: '8px' }}>
              Student self face enrollment is disabled by institutional policy. Please contact your teacher for face registration.
            </div>
          ) : (
            <div style={{ display: 'grid', gridTemplateColumns: 'minmax(280px, 420px) 1fr', gap: '1.25rem', alignItems: 'start' }}>
              <div>
                <div style={{ width: '100%', height: '250px', backgroundColor: '#090d16', borderRadius: '10px', overflow: 'hidden', position: 'relative', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
                  {isFaceCapturing ? (
                    <>
                      <video ref={faceVideoRef} playsInline muted style={{ width: '100%', height: '100%', objectFit: 'cover', transform: 'scaleX(-1)' }} />
                      <canvas ref={faceOverlayRef} style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }} />
                    </>
                  ) : (
                    <div style={{ color: '#9ca3af', textAlign: 'center', padding: '1rem' }}>
                      <Camera size={36} style={{ margin: '0 auto 0.5rem' }} />
                      <div style={{ fontSize: '0.85rem' }}>Click Start Self Camera to capture your 8 Face ID photos.</div>
                    </div>
                  )}
                </div>
                <div style={{ marginTop: '0.75rem', padding: '0.6rem 0.75rem', borderRadius: '8px', backgroundColor: faceQualityOk ? 'var(--success-bg)' : 'var(--surface-raised)', fontSize: '0.82rem' }}>
                  <strong>Captured: {faceCount} / 8</strong> · {faceQualityMsg}
                </div>
              </div>

              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
                <div style={{ fontSize: '0.88rem' }}>
                  <strong>Biometric Identity Key:</strong> <span className="mono">{selfEnrollStatus?.person_key || '--'}</span>
                </div>
                <div style={{ fontSize: '0.88rem' }}>
                  <strong>Current Status:</strong>{' '}
                  <span className={`badge ${student?.face_enrolled ? 'badge-present' : 'badge-late'}`}>
                    {student?.face_enrolled ? 'ENROLLED (Re-enroll allowed)' : 'NOT ENROLLED YET'}
                  </span>
                </div>
                <div style={{ display: 'flex', gap: '0.6rem', flexWrap: 'wrap', marginTop: '0.5rem' }}>
                  {!isFaceCapturing ? (
                    <button type="button" className="btn btn-primary" onClick={() => void handleStartSelfFaceEnroll()} style={{ gap: '0.4rem' }}>
                      <Camera size={15} /> Start Self Camera
                    </button>
                  ) : (
                    <>
                      <button type="button" className="btn" onClick={() => void sendSelfFaceFrame(true)}>
                        Capture Frame Now
                      </button>
                      <button type="button" className="btn btn-danger" onClick={stopSelfFaceWebcam} style={{ gap: '0.4rem' }}>
                        <Square size={14} /> Stop Camera
                      </button>
                    </>
                  )}
                  <button
                    type="button"
                    className="btn btn-primary"
                    disabled={isFaceFinalizing || faceCount < 8}
                    onClick={() => void handleFinalizeSelfFace()}
                  >
                    {isFaceFinalizing ? 'Verifying & Checking Duplicates...' : 'Verify & Enroll Face ID'}
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB 3: NOTICES & UPCOMING HOLIDAYS NOTICEBOARD */}
      {activeTab === 'notices' && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Departmental &amp; Institutional Notices ({instNotices.length})</h3>
            {instNotices.length === 0 ? (
              <p style={{ color: 'var(--text-muted)', fontSize: '0.85rem' }}>No official notices posted for your department yet.</p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                {instNotices.map((n) => (
                  <div key={n.id} style={{ padding: '0.85rem', borderRadius: '8px', border: '1px solid var(--border)', backgroundColor: '#f8fafc' }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong>{n.title}</strong>
                      <span className={`badge ${n.priority === 'URGENT' ? 'badge-absent' : 'badge-late'}`}>{n.priority}</span>
                    </div>
                    <p style={{ margin: '0.35rem 0', fontSize: '0.86rem' }}>{n.body}</p>
                    <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>{n.department_name} · By {n.created_by}</div>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            <h3 className="zuzo-card-title">Upcoming Holidays &amp; Campus Events</h3>
          <p style={{ fontSize: '0.85rem', color: 'var(--text-muted)', marginBottom: '1.25rem' }}>
            Institutional holidays and special events published by your faculty/administration. Holidays are automatically excused on your attendance calendar.
          </p>

          {upcomingEvents.length === 0 ? (
            <div style={{ padding: '2rem', textAlign: 'center', color: 'var(--text-muted)' }}>
              No upcoming holidays or campus events scheduled right now.
            </div>
          ) : (
            <div className="grid-2" style={{ gap: '1rem' }}>
              {upcomingEvents.map((ev) => (
                <div
                  key={ev.id}
                  style={{
                    padding: '1rem',
                    borderRadius: '10px',
                    border: `1px solid ${ev.event_type === 'HOLIDAY' ? '#2563eb' : '#9333ea'}`,
                    backgroundColor:
                      ev.event_type === 'HOLIDAY' ? 'rgba(37, 99, 235, 0.08)' : 'rgba(147, 51, 234, 0.08)',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.4rem' }}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: '0.4rem', fontWeight: 700 }}>
                      {ev.event_type === 'HOLIDAY' ? <Sun size={15} color="#2563eb" /> : <Sparkles size={15} color="#9333ea" />}
                      {ev.title}
                    </span>
                    <span className="mono" style={{ fontSize: '0.82rem', fontWeight: 700 }}>
                      {ev.event_date}
                    </span>
                  </div>
                  <div style={{ fontSize: '0.8rem', color: 'var(--text-muted)' }}>
                    Type: <strong>{ev.event_type}</strong> · Applies to: {ev.class_name}
                  </div>
                  {ev.description && (
                    <p style={{ fontSize: '0.84rem', marginTop: '0.4rem', marginBottom: 0 }}>{ev.description}</p>
                  )}
                </div>
              ))}
            </div>
          )}
          </div>
        </div>
      )}

      {/* Inline Document Viewer Modal */}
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

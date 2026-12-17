import React, { useEffect, useState, useRef, useCallback } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { Play, Square, Camera, AlertTriangle, ShieldCheck } from 'lucide-react';

interface AttendanceRow {
  mssv: string;
  full_name: string;
  time: string;
  status: string;
}

interface TelemetryData {
  student_db_key: string;
  decision: string;
  confidence: number;
  distance: number;
  gap: number;
  created_at: string;
  liveness_score: number;
  liveness_label: string;
  attack_type: string | null;
  live_score: number;
  print_score: number;
  replay_score: number;
  spoof_score: number;
}

interface DetectedFace {
  bbox: [number, number, number, number];
  label: string;
  color: string;
  identity: string | null;
  liveness_label: string;
  liveness_score: number | null;
  liveness_reason: string;
}

const formatTime = (timeStr: string | null | undefined) => {
  if (!timeStr) return '--:--:--';
  try {
    if (timeStr.includes('T')) {
      return timeStr.split('T')[1].split('.')[0];
    }
    const parts = timeStr.split(' ');
    if (parts.length > 1) {
      return parts[1].split('.')[0];
    }
    return timeStr;
  } catch {
    return timeStr;
  }
};

export const LiveAttendance: React.FC = () => {
  const { selectedClassId, fetchWithAuth } = useApp();

  const [deadlineHour, setDeadlineHour] = useState(8);
  const [deadlineMinute, setDeadlineMinute] = useState(0);
  const [subjects, setSubjects] = useState<{ id: number; subject_name: string; subject_code: string | null }[]>([]);
  const [selectedSubjectId, setSelectedSubjectId] = useState<string>('');

  const [isRunning, setIsRunning] = useState(false);
  const [cameraMode, setCameraMode] = useState<'browser' | 'cctv'>('browser');
  const [cctvStreamUrl, setCctvStreamUrl] = useState('');
  const [cctvCameraIndex, setCctvCameraIndex] = useState(0);
  const [cctvProfile, setCctvProfile] = useState<'default' | 'smooth' | 'accurate'>('default');
  const [cctvRunning, setCctvRunning] = useState(false);
  const [windowStatus, setWindowStatus] = useState<{ open: boolean; enforce: boolean; start: string; end: string; message: string } | null>(null);
  const [cameraError, setCameraError] = useState<string | null>(null);
  const [detectedCount, setDetectedCount] = useState(0);

  const [attendanceRows, setAttendanceRows] = useState<AttendanceRow[]>([]);
  const [summary, setSummary] = useState({ present: 0, late: 0, absent: 0, unknown: 0, total: 0 });
  const [latestEvent, setLatestEvent] = useState<TelemetryData | null>(null);

  const [isLoading, setIsLoading] = useState(false);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayRef = useRef<HTMLCanvasElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const frameTimerRef = useRef<number | null>(null);
  const dataTimerRef = useRef<number | null>(null);
  const inFlightRef = useRef<boolean>(false);

  const fetchAttendanceData = useCallback(async () => {
    if (!selectedClassId) return;
    try {
      const subQuery = selectedSubjectId ? `&subject_id=${selectedSubjectId}` : '';
      const data = await fetchWithAuth<{
        rows: AttendanceRow[];
        summary: { present: number; late: number; absent: number; unknown: number; total: number };
      }>(`/api/classes/${selectedClassId}/attendance/today?deadline_hour=${deadlineHour}&deadline_minute=${deadlineMinute}${subQuery}`);
      setAttendanceRows(data.rows);
      setSummary(data.summary);
    } catch (err) {
      console.error('Failed to fetch attendance data:', err);
    }
  }, [selectedClassId, selectedSubjectId, deadlineHour, deadlineMinute, fetchWithAuth]);

  const fetchLatestTelemetryEvent = useCallback(async () => {
    if (!selectedClassId) return;
    try {
      const data = await fetchWithAuth<{ rows: TelemetryData[] }>(`/api/recognition/events?class_id=${selectedClassId}&limit=1`);
      if (data.rows && data.rows.length > 0) {
        setLatestEvent(data.rows[0]);
      }
    } catch (err) {
      console.error('Failed to fetch telemetry event:', err);
    }
  }, [selectedClassId, fetchWithAuth]);

  const stopBrowserCamera = useCallback(() => {
    if (frameTimerRef.current !== null) {
      window.clearInterval(frameTimerRef.current);
      frameTimerRef.current = null;
    }
    if (dataTimerRef.current !== null) {
      window.clearInterval(dataTimerRef.current);
      dataTimerRef.current = null;
    }
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((t) => t.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    const overlay = overlayRef.current;
    if (overlay) {
      const ctx = overlay.getContext('2d');
      ctx?.clearRect(0, 0, overlay.width, overlay.height);
    }
    inFlightRef.current = false;
    setDetectedCount(0);
    setIsRunning(false);
  }, []);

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
    let active = true;
    const load = async () => {
      if (!selectedClassId) return;
      try {
        const subQuery = selectedSubjectId ? `&subject_id=${selectedSubjectId}` : '';
        const winQuery = selectedSubjectId ? `?subject_id=${selectedSubjectId}` : '';
        const [attData, telData, winData, cctvData] = await Promise.all([
          fetchWithAuth<{
            rows: AttendanceRow[];
            summary: { present: number; late: number; absent: number; unknown: number; total: number };
          }>(`/api/classes/${selectedClassId}/attendance/today?deadline_hour=${deadlineHour}&deadline_minute=${deadlineMinute}${subQuery}`),
          fetchWithAuth<{ rows: TelemetryData[] }>(`/api/recognition/events?class_id=${selectedClassId}&limit=1`),
          fetchWithAuth<{ open: boolean; enforce: boolean; start: string; end: string; message: string }>(
            `/api/classes/${selectedClassId}/attendance/window-status${winQuery}`
          ),
          fetchWithAuth<{ running: boolean }>('/api/camera/status'),
        ]);
        if (!active) return;
        setAttendanceRows(attData.rows);
        setSummary(attData.summary);
        setWindowStatus(winData);
        setCctvRunning(Boolean(cctvData.running));
        if (telData.rows && telData.rows.length > 0) {
          setLatestEvent(telData.rows[0]);
        }
      } catch (err) {
        console.error('Failed to initialize live attendance data:', err);
      }
    };
    void load();
    return () => {
      active = false;
      stopBrowserCamera();
    };
  }, [selectedClassId, selectedSubjectId, deadlineHour, deadlineMinute, fetchWithAuth, stopBrowserCamera]);

  const grabMirroredDataUrl = (): string | null => {
    const video = videoRef.current;
    if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) {
      return null;
    }
    if (!captureCanvasRef.current) {
      captureCanvasRef.current = document.createElement('canvas');
    }
    const canvas = captureCanvasRef.current;
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    const ctx = canvas.getContext('2d');
    if (!ctx) return null;
    ctx.save();
    ctx.translate(canvas.width, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
    ctx.restore();
    return canvas.toDataURL('image/jpeg', 0.85);
  };

  const drawFacesOverlay = (faces: DetectedFace[], frameW: number, frameH: number) => {
    const overlay = overlayRef.current;
    const video = videoRef.current;
    if (!overlay || !video) return;
    const w = video.clientWidth || frameW;
    const h = video.clientHeight || frameH;
    if (overlay.width !== w || overlay.height !== h) {
      overlay.width = w;
      overlay.height = h;
    }
    const ctx = overlay.getContext('2d');
    if (!ctx) return;
    ctx.clearRect(0, 0, w, h);

    if (!frameW || !frameH) return;
    const scaleX = w / frameW;
    const scaleY = h / frameH;

    faces.forEach((face) => {
      const [x1, y1, x2, y2] = face.bbox;
      const rx = x1 * scaleX;
      const ry = y1 * scaleY;
      const rw = (x2 - x1) * scaleX;
      const rh = (y2 - y1) * scaleY;
      const stroke = face.color || '#22c55e';

      ctx.strokeStyle = stroke;
      ctx.lineWidth = 3;
      ctx.strokeRect(rx, ry, rw, rh);

      const label = face.label || 'Scanning...';
      ctx.font = '600 12px sans-serif';
      const pad = 6;
      const tw = ctx.measureText(label).width;
      const boxW = Math.min(tw + pad * 2, w - 8);
      const lx = Math.min(Math.max(4, rx), Math.max(4, w - boxW - 4));
      const ly = Math.max(4, ry - 24);
      ctx.fillStyle = 'rgba(15, 23, 42, 0.85)';
      ctx.fillRect(lx, ly, boxW, 22);
      ctx.fillStyle = stroke;
      ctx.fillText(label, lx + pad, ly + 15, boxW - pad * 2);
    });
  };

  const sendAttendanceFrame = async () => {
    if (inFlightRef.current || !selectedClassId) return;
    const dataUrl = grabMirroredDataUrl();
    if (!dataUrl) return;

    inFlightRef.current = true;
    try {
      const res = await fetchWithAuth<{
        faces: DetectedFace[];
        frame_width: number;
        frame_height: number;
      }>(`/api/classes/${selectedClassId}/camera/frame`, {
        method: 'POST',
        body: JSON.stringify({
          image_base64: dataUrl,
          deadline_hour: deadlineHour,
          deadline_minute: deadlineMinute,
          subject_id: selectedSubjectId ? Number(selectedSubjectId) : null
        })
      });
      const faces: DetectedFace[] = res.faces || [];
      setDetectedCount(faces.length);
      drawFacesOverlay(faces, res.frame_width, res.frame_height);
      setCameraError(null);
    } catch (err: unknown) {
      setCameraError(getErrorMessage(err, 'Recognition frame failed.'));
    } finally {
      inFlightRef.current = false;
    }
  };

  const handleStartCamera = async () => {
    if (!selectedClassId) return;
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setCameraError('Browser webcam access is unavailable. Please use Chrome/Edge over HTTPS or localhost.');
      return;
    }

    setIsLoading(true);
    setCameraError(null);
    setLatestEvent(null);

    try {
      const preflight = await fetchWithAuth<{ active_identity_count: number }>(`/api/classes/${selectedClassId}/camera/preflight`);
      if (!preflight.active_identity_count || preflight.active_identity_count === 0) {
        setCameraError('No students in this class have active enrolled faces yet. Enroll at least one student first.');
        setIsLoading(false);
        return;
      }

      await fetchWithAuth(`/api/classes/${selectedClassId}/camera/reset`, { method: 'POST' });

      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: false
      });

      streamRef.current = stream;
      setIsRunning(true);

      window.setTimeout(async () => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
        frameTimerRef.current = window.setInterval(sendAttendanceFrame, 350);
        dataTimerRef.current = window.setInterval(() => {
          fetchAttendanceData();
          fetchLatestTelemetryEvent();
        }, 1500);
      }, 60);

      await fetchAttendanceData();
    } catch (err: unknown) {
      stopBrowserCamera();
      setCameraError(getErrorMessage(err, 'Failed to start browser webcam.'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleStopCamera = async () => {
    stopBrowserCamera();
    await fetchAttendanceData();
    await fetchLatestTelemetryEvent();
  };

  const handleStartCctv = async () => {
    if (!selectedClassId) return;
    setIsLoading(true);
    setCameraError(null);
    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/camera/start`, {
        method: 'POST',
        body: JSON.stringify({
          camera_index: cctvCameraIndex,
          stream_url: cctvStreamUrl.trim() || null,
          deadline_hour: deadlineHour,
          deadline_minute: deadlineMinute,
          profile: cctvProfile,
        }),
      });
      setCctvRunning(true);
      dataTimerRef.current = window.setInterval(() => {
        fetchAttendanceData();
        fetchLatestTelemetryEvent();
      }, 2000);
    } catch (err: unknown) {
      setCameraError(getErrorMessage(err, 'Failed to start CCTV / Native camera feed.'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleStopCctv = async () => {
    setIsLoading(true);
    try {
      await fetchWithAuth('/api/camera/stop', { method: 'POST', body: JSON.stringify({}) });
      setCctvRunning(false);
      if (dataTimerRef.current !== null) {
        window.clearInterval(dataTimerRef.current);
        dataTimerRef.current = null;
      }
      await fetchAttendanceData();
      await fetchLatestTelemetryEvent();
    } catch (err: unknown) {
      setCameraError(getErrorMessage(err, 'Failed to stop CCTV camera.'));
    } finally {
      setIsLoading(false);
    }
  };

  const handleClearAttendance = async () => {
    if (!selectedClassId) return;
    if (!window.confirm("Are you sure you want to clear today's attendance records for this class? This cannot be undone.")) return;

    try {
      await fetchWithAuth(`/api/classes/${selectedClassId}/attendance/clear-today${selectedSubjectId ? `?subject_id=${selectedSubjectId}` : ''}`, { method: 'POST' });
      await fetchWithAuth(`/api/classes/${selectedClassId}/camera/reset`, { method: 'POST' });
      setLatestEvent(null);
      await fetchAttendanceData();
    } catch (err: unknown) {
      alert(getErrorMessage(err, 'Failed to clear attendance history.'));
    }
  };

  const handleExportCSV = async () => {
    if (!selectedClassId) return;
    try {
      const res = await fetchWithAuth<Response>(`/api/classes/${selectedClassId}/attendance/export.csv${selectedSubjectId ? `?subject_id=${selectedSubjectId}` : ''}`);
      const blob = await res.blob();
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `attendance_class_${selectedClassId}_export.csv`;
      document.body.appendChild(a);
      a.click();
      a.remove();
    } catch {
      alert('Failed to export CSV report.');
    }
  };

  if (!selectedClassId) {
    return (
      <div className="zuzo-card" style={{ minHeight: '400px', display: 'flex', alignItems: 'center', justifyContent: 'center', textAlign: 'center' }}>
        <div>
          <span style={{ fontSize: '3rem', opacity: 0.1, display: 'block', marginBottom: '1rem' }}>🎓</span>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '2rem', fontWeight: 500, marginBottom: '0.5rem' }}>No Class Selected</h2>
          <p style={{ color: 'var(--text-muted)' }}>Please select a class from the top navigation bar to open the Live Attendance console.</p>
        </div>
      </div>
    );
  }

  const isPADModelMissing = latestEvent?.liveness_label === 'UNKNOWN' && latestEvent?.liveness_score === 0;

  return (
    <div style={{ padding: '1rem', backgroundColor: 'var(--console-bg)', borderRadius: '16px', border: '1px solid #2b2925' }} className="console-dark">
      {/* Header Console */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '1px solid #2b2925', paddingBottom: '1rem', marginBottom: '1.5rem' }}>
        <div>
          <span style={{ fontSize: '0.75rem', fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.05em' }}>
            ✣ Live Attendance Console
          </span>
          <h1 className="font-display" style={{ fontSize: '2.2rem', fontWeight: 500, color: '#ffffff', marginTop: '0.25rem' }}>
            Real-Time Monitoring
          </h1>
        </div>
        <span
          className="badge"
          style={{
            height: '26px',
            fontSize: '0.75rem',
            backgroundColor: isRunning ? 'rgba(34, 197, 94, 0.15)' : 'rgba(107, 114, 128, 0.15)',
            color: isRunning ? '#22c55e' : '#9ca3af',
            border: `1px solid ${isRunning ? '#22c55e' : '#6b7280'}`
          }}
        >
          {isRunning ? `LIVE (${detectedCount} faces)` : 'READY'}
        </span>
      </div>

      {cameraError && (
        <div className="zuzo-card" style={{ backgroundColor: 'rgba(239, 68, 68, 0.1)', border: '1px solid rgba(239, 68, 68, 0.3)', color: '#f87171', padding: '1rem', marginBottom: '1.5rem' }}>
          <AlertTriangle size={16} style={{ display: 'inline', marginRight: '6px', verticalAlign: 'middle' }} />
          {cameraError}
        </div>
      )}

      {windowStatus && (
        <div
          className="zuzo-card"
          style={{
            backgroundColor: windowStatus.open ? 'rgba(34, 197, 94, 0.08)' : 'rgba(239, 68, 68, 0.12)',
            border: `1px solid ${windowStatus.open ? 'rgba(34, 197, 94, 0.35)' : 'rgba(239, 68, 68, 0.4)'}`,
            color: windowStatus.open ? '#4ade80' : '#fca5a5',
            padding: '0.75rem 1rem',
            marginBottom: '1.25rem',
            fontSize: '0.84rem',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            flexWrap: 'wrap',
            gap: '0.5rem',
          }}
        >
          <span><strong>Attendance Window:</strong> {windowStatus.message}</span>
          <span className="mono" style={{ fontSize: '0.76rem' }}>
            {windowStatus.enforce ? `Enforced (${windowStatus.start}–${windowStatus.end})` : 'Policy: Open'}
          </span>
        </div>
      )}

      {/* 3-Column Grid Layout */}
      <div className="grid-3" style={{ gridTemplateColumns: '420px 1fr 380px', gap: '1.25rem' }}>

        {/* Column 1: Live Browser Camera / CCTV Stream Controls */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="zuzo-card console-dark" style={{ border: '1px solid #2b2925', marginBottom: 0 }}>
            <div style={{ display: 'flex', gap: '0.45rem', marginBottom: '0.9rem' }}>
              <button
                type="button"
                className={`btn ${cameraMode === 'browser' ? 'btn-primary' : ''}`}
                style={{ flex: 1, height: '32px', fontSize: '0.78rem' }}
                disabled={isRunning || cctvRunning}
                onClick={() => setCameraMode('browser')}
              >
                Classroom Webcam
              </button>
              <button
                type="button"
                className={`btn ${cameraMode === 'cctv' ? 'btn-primary' : ''}`}
                style={{ flex: 1, height: '32px', fontSize: '0.78rem' }}
                disabled={isRunning || cctvRunning}
                onClick={() => setCameraMode('cctv')}
              >
                CCTV / RTSP Camera
              </button>
            </div>

            {cameraMode === 'browser' ? (
              <div style={{ width: '100%', height: '250px', backgroundColor: '#090d16', borderRadius: '10px', border: '1px solid #2b2925', position: 'relative', overflow: 'hidden', display: 'flex', alignItems: 'center', justifyContent: 'center', marginBottom: '1rem' }}>
                {isRunning ? (
                  <>
                    <video
                      ref={videoRef}
                      playsInline
                      muted
                      style={{ width: '100%', height: '100%', objectFit: 'cover', transform: 'scaleX(-1)' }}
                    />
                    <canvas
                      ref={overlayRef}
                      style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none' }}
                    />
                  </>
                ) : (
                  <div style={{ textAlign: 'center', color: '#9ca3af', padding: '1rem' }}>
                    <Camera size={36} style={{ color: '#5c5952', margin: '0 auto 0.5rem' }} />
                    <div style={{ fontSize: '0.85rem' }}>Click Start Live Camera below to begin scanning faces.</div>
                  </div>
                )}
              </div>
            ) : (
              <div style={{ padding: '0.85rem', backgroundColor: '#090d16', borderRadius: '10px', border: '1px solid #2b2925', marginBottom: '1rem', display: 'flex', flexDirection: 'column', gap: '0.65rem' }}>
                <div style={{ fontSize: '0.8rem', color: '#cbd5e1' }}>
                  <strong>Fixed CCTV / IP Stream Runner</strong>
                  <div style={{ fontSize: '0.74rem', color: '#94a3b8' }}>Enter RTSP/HTTP URL for a hall CCTV feed or use local device index (0, 1).</div>
                </div>
                <input
                  type="text"
                  className="form-input"
                  placeholder="rtsp://user:pass@192.168.1.50:554/stream1 (optional)"
                  value={cctvStreamUrl}
                  onChange={(e) => setCctvStreamUrl(e.target.value)}
                  disabled={cctvRunning}
                />
                <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.5rem' }}>
                  <input
                    type="number"
                    min={0}
                    max={8}
                    className="form-input"
                    value={cctvCameraIndex}
                    onChange={(e) => setCctvCameraIndex(Number(e.target.value))}
                    disabled={cctvRunning || Boolean(cctvStreamUrl.trim())}
                    title="Camera Index"
                  />
                  <select
                    className="form-input"
                    value={cctvProfile}
                    onChange={(e) => setCctvProfile(e.target.value as 'default' | 'smooth' | 'accurate')}
                    disabled={cctvRunning}
                  >
                    <option value="default">Default Profile</option>
                    <option value="smooth">Smooth (Fast FPS)</option>
                    <option value="accurate">Accurate (Strict)</option>
                  </select>
                </div>
              </div>
            )}

            <div className="form-group">
              <label className="form-label">Subject Session</label>
              <select
                className="form-input"
                value={selectedSubjectId}
                onChange={(e) => setSelectedSubjectId(e.target.value)}
                disabled={isRunning || isLoading}
              >
                {subjects.length === 0 ? (
                  <option value="">General Class Session (Add subjects in Classes)</option>
                ) : (
                  subjects.map((sub) => (
                    <option key={sub.id} value={String(sub.id)}>
                      {sub.subject_name}{sub.subject_code ? ` (${sub.subject_code})` : ''}
                    </option>
                  ))
                )}
              </select>
            </div>

            <div className="form-group" style={{ display: 'flex', gap: '0.5rem' }}>
              <div style={{ flex: 1 }}>
                <label className="form-label">Late Hour</label>
                <input
                  type="number"
                  className="form-input"
                  value={deadlineHour}
                  onChange={(e) => setDeadlineHour(Number(e.target.value))}
                  min={0}
                  max={23}
                  disabled={isRunning || isLoading}
                />
              </div>
              <div style={{ flex: 1 }}>
                <label className="form-label">Late Minute</label>
                <input
                  type="number"
                  className="form-input"
                  value={deadlineMinute}
                  onChange={(e) => setDeadlineMinute(Number(e.target.value))}
                  min={0}
                  max={59}
                  disabled={isRunning || isLoading}
                />
              </div>
            </div>

            <div style={{ marginTop: '1rem', display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
              {cameraMode === 'browser' ? (
                isRunning ? (
                  <button onClick={handleStopCamera} className="btn btn-primary" style={{ backgroundColor: '#ef4444', borderColor: '#ef4444', color: '#ffffff', width: '100%', gap: '0.5rem' }} disabled={isLoading}>
                    <Square size={16} fill="#ffffff" />
                    Stop Camera
                  </button>
                ) : (
                  <button onClick={handleStartCamera} className="btn btn-primary" style={{ width: '100%', gap: '0.5rem' }} disabled={isLoading || (windowStatus !== null && !windowStatus.open)}>
                    <Play size={16} fill="#ffffff" />
                    {windowStatus && !windowStatus.open ? 'Attendance Window Closed' : 'Start Live Camera'}
                  </button>
                )
              ) : cctvRunning ? (
                <button onClick={handleStopCctv} className="btn btn-primary" style={{ backgroundColor: '#ef4444', borderColor: '#ef4444', color: '#ffffff', width: '100%', gap: '0.5rem' }} disabled={isLoading}>
                  <Square size={16} fill="#ffffff" />
                  Stop CCTV / Stream
                </button>
              ) : (
                <button onClick={handleStartCctv} className="btn btn-primary" style={{ width: '100%', gap: '0.5rem' }} disabled={isLoading || (windowStatus !== null && !windowStatus.open)}>
                  <Play size={16} fill="#ffffff" />
                  {windowStatus && !windowStatus.open ? 'Attendance Window Closed' : 'Start CCTV / RTSP Stream'}
                </button>
              )}
            </div>
          </div>
        </div>

        {/* Column 2: Recognition & Liveness Telemetry */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.25rem' }}>
          <div className="zuzo-card console-dark" style={{ border: '1px solid #2b2925', flex: 1, marginBottom: 0, display: 'flex', flexDirection: 'column', justifyContent: 'center' }}>
            <h4 className="form-label" style={{ color: '#ffffff', marginBottom: '1.5rem' }}>Latest Scan Telemetry</h4>

            {isPADModelMissing && (
              <div style={{ backgroundColor: 'rgba(239,68,68,0.15)', border: '1px solid #ef4444', color: '#f87171', borderRadius: '8px', padding: '0.75rem', marginBottom: '1.5rem', display: 'flex', gap: '0.5rem', fontSize: '0.8rem' }}>
                <AlertTriangle size={18} style={{ flexShrink: 0 }} />
                <div>
                  <strong>Anti-Spoofing Error (PAD Model Missing)</strong>
                  <p style={{ color: '#a09d96', marginTop: '0.25rem' }}>
                    Place <code>models/pad/minifasnet.onnx</code> or disable PAD liveness to log attendance (Fail-Closed active).
                  </p>
                </div>
              </div>
            )}

            {latestEvent ? (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start' }}>
                  <div>
                    <h2 style={{ color: '#ffffff', fontSize: '2rem', fontFamily: 'var(--font-sans)', fontWeight: 700 }}>
                      {(latestEvent.student_db_key || 'UNKNOWN').replace(/_/g, ' ')}
                    </h2>
                    <span className="mono" style={{ fontSize: '0.85rem', color: '#a09d96' }}>
                      Event Time: {formatTime(latestEvent.created_at)}
                    </span>
                  </div>
                  <span
                    className="badge"
                    style={{
                      height: '24px',
                      fontSize: '0.75rem',
                      fontWeight: 700,
                      backgroundColor: latestEvent.decision === 'ACCEPT' ? 'rgba(34,197,94,0.15)' : 'rgba(239,68,68,0.15)',
                      color: latestEvent.decision === 'ACCEPT' ? '#22c55e' : '#f87171',
                      border: `1px solid ${latestEvent.decision === 'ACCEPT' ? '#22c55e' : '#ef4444'}`
                    }}
                  >
                    {latestEvent.decision || 'UNKNOWN'}
                  </span>
                </div>

                <div className="telemetry-grid">
                  <span className="telemetry-label">Recognition:</span>
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem', color: '#ffffff' }}>
                      <span className="mono">Confidence</span>
                      <span className="mono">
                        {latestEvent.confidence !== null && latestEvent.confidence !== undefined
                          ? `${(latestEvent.confidence * 100).toFixed(0)}%`
                          : '--'}
                      </span>
                    </div>
                    <div className="score-bar-container">
                      <div
                        className="score-bar"
                        style={{
                          width: `${
                            latestEvent.confidence !== null && latestEvent.confidence !== undefined
                              ? latestEvent.confidence * 100
                              : 0
                          }%`
                        }}
                      />
                    </div>
                  </div>

                  <span className="telemetry-label">Liveness:</span>
                  <div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.25rem' }}>
                      <span
                        className="badge"
                        style={{
                          height: '20px',
                          fontSize: '0.7rem',
                          backgroundColor:
                            (latestEvent.liveness_label || 'UNKNOWN') === 'LIVE'
                              ? 'rgba(34,197,94,0.15)'
                              : 'rgba(239,68,68,0.15)',
                          color: (latestEvent.liveness_label || 'UNKNOWN') === 'LIVE' ? '#22c55e' : '#f87171'
                        }}
                      >
                        {(latestEvent.liveness_label || 'UNKNOWN') === 'LIVE'
                          ? 'LIVE CLEAR'
                          : `${latestEvent.liveness_label || 'UNKNOWN'} REJECTED`}
                      </span>
                      <span className="mono" style={{ fontSize: '0.8rem', color: '#ffffff' }}>
                        {latestEvent.liveness_score !== null && latestEvent.liveness_score !== undefined
                          ? `${(latestEvent.liveness_score * 100).toFixed(0)}%`
                          : '--'}
                      </span>
                    </div>
                    <div className="score-bar-container">
                      <div
                        className={`score-bar ${
                          (latestEvent.liveness_label || 'UNKNOWN') === 'LIVE' ? 'liveness' : 'spoof'
                        }`}
                        style={{
                          width: `${
                            latestEvent.liveness_score !== null && latestEvent.liveness_score !== undefined
                              ? latestEvent.liveness_score * 100
                              : 0
                          }%`
                        }}
                      />
                    </div>
                  </div>
                </div>

                {/* PAD Scores Grid */}
                <div style={{ borderTop: '1px solid #2b2925', paddingTop: '1.25rem' }}>
                  <div style={{ fontSize: '0.7rem', fontWeight: 700, color: '#a09d96', textTransform: 'uppercase', marginBottom: '0.75rem' }}>
                    PAD Score Breakdown (MiniFASNet)
                  </div>
                  <div className="grid-2" style={{ gap: '0.75rem' }}>
                    <div style={{ backgroundColor: '#252320', padding: '0.5rem 0.75rem', borderRadius: '6px', display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem' }}>
                      <span style={{ color: '#a09d96' }}>Live Score</span>
                      <span className="mono" style={{ color: '#ffffff', fontWeight: 600 }}>
                        {latestEvent.live_score !== null && latestEvent.live_score !== undefined
                          ? latestEvent.live_score.toFixed(3)
                          : '--'}
                      </span>
                    </div>
                    <div style={{ backgroundColor: '#252320', padding: '0.5rem 0.75rem', borderRadius: '6px', display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem' }}>
                      <span style={{ color: '#a09d96' }}>Spoof Score</span>
                      <span
                        className="mono"
                        style={{
                          color:
                            latestEvent.spoof_score !== null &&
                            latestEvent.spoof_score !== undefined &&
                            latestEvent.spoof_score > 0.3
                              ? '#ef4444'
                              : '#ffffff',
                          fontWeight: 600
                        }}
                      >
                        {latestEvent.spoof_score !== null && latestEvent.spoof_score !== undefined
                          ? latestEvent.spoof_score.toFixed(3)
                          : '--'}
                      </span>
                    </div>
                    <div style={{ backgroundColor: '#252320', padding: '0.5rem 0.75rem', borderRadius: '6px', display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem' }}>
                      <span style={{ color: '#a09d96' }}>Print Attack</span>
                      <span className="mono" style={{ color: '#ffffff' }}>
                        {latestEvent.print_score !== null && latestEvent.print_score !== undefined
                          ? latestEvent.print_score.toFixed(3)
                          : '--'}
                      </span>
                    </div>
                    <div style={{ backgroundColor: '#252320', padding: '0.5rem 0.75rem', borderRadius: '6px', display: 'flex', justifyContent: 'space-between', fontSize: '0.8rem' }}>
                      <span style={{ color: '#a09d96' }}>Replay Attack</span>
                      <span className="mono" style={{ color: '#ffffff' }}>
                        {latestEvent.replay_score !== null && latestEvent.replay_score !== undefined
                          ? latestEvent.replay_score.toFixed(3)
                          : '--'}
                      </span>
                    </div>
                  </div>
                </div>
              </div>
            ) : (
              <div style={{ textAlign: 'center', padding: '2rem', color: '#a09d96' }}>
                <ShieldCheck size={36} style={{ color: '#5c5952', marginBottom: '0.5rem', display: 'block', margin: '0 auto 0.5rem' }} />
                <span>Waiting for recognition events...</span>
              </div>
            )}
          </div>
        </div>

        {/* Column 3: Live Attendance Roster */}
        <div className="zuzo-card console-dark" style={{ border: '1px solid #2b2925', marginBottom: 0, display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1.25rem', borderBottom: '1px solid #2b2925', paddingBottom: '0.5rem' }}>
            <h4 style={{ color: '#ffffff', fontFamily: 'var(--font-sans)', fontSize: '0.9rem', fontWeight: 600 }}>Class Attendance</h4>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button onClick={handleExportCSV} className="btn" style={{ height: '28px', fontSize: '0.75rem', padding: '0 0.5rem' }}>
                Export CSV
              </button>
              <button onClick={handleClearAttendance} className="btn btn-danger" style={{ height: '28px', fontSize: '0.75rem', padding: '0 0.5rem' }}>
                Reset
              </button>
            </div>
          </div>

          {/* Counts */}
          <div style={{ display: 'flex', justifyContent: 'space-between', backgroundColor: '#252320', borderRadius: '8px', padding: '0.75rem', marginBottom: '1rem', fontSize: '0.8rem' }}>
            <div>Present: <span className="mono" style={{ color: '#22c55e', fontWeight: 700 }}>{summary.present}</span></div>
            <div>Late: <span className="mono" style={{ color: '#eab308', fontWeight: 700 }}>{summary.late}</span></div>
            <div>Absent: <span className="mono" style={{ color: '#ef4444', fontWeight: 700 }}>{summary.absent}</span></div>
            <div>Total: <span className="mono" style={{ color: '#ffffff', fontWeight: 700 }}>{summary.total}</span></div>
          </div>

          {/* Table */}
          <div className="table-container" style={{ flex: 1, maxHeight: '420px' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Student ID</th>
                  <th>Student</th>
                  <th style={{ textAlign: 'right' }}>Time</th>
                </tr>
              </thead>
              <tbody>
                {attendanceRows.filter(row => row.status === 'PRESENT' || row.status === 'LATE').map((row, idx) => (
                  <tr key={idx}>
                    <td className="mono" style={{ fontSize: '0.8rem' }}>{row.mssv}</td>
                    <td style={{ fontWeight: 600, fontSize: '0.85rem' }}>{row.full_name}</td>
                    <td style={{ textAlign: 'right' }}>
                      <span className={`badge badge-${row.status.toLowerCase()}`} style={{ fontSize: '0.7rem', height: '18px' }}>
                        {row.time}
                      </span>
                    </td>
                  </tr>
                ))}
                {attendanceRows.filter(row => row.status === 'PRESENT' || row.status === 'LATE').length === 0 && (
                  <tr>
                    <td colSpan={3} style={{ textAlign: 'center', padding: '2rem', color: '#a09d96', fontSize: '0.85rem' }}>
                      No attendance recorded yet.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

      </div>
    </div>
  );
};

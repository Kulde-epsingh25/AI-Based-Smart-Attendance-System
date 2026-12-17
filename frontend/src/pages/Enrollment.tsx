import React, { useEffect, useState, useRef, useCallback } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { Camera, RefreshCw, Info, CheckCircle2, Square } from 'lucide-react';

interface Student {
  id: number;
  mssv: string;
  full_name: string;
  db_key: string | null;
}

export const Enrollment: React.FC = () => {
  const { selectedClassId, fetchWithAuth } = useApp();
  const [missingStudents, setMissingStudents] = useState<Student[]>([]);
  const [enrollMode, setEnrollMode] = useState<'roster' | 'free'>('roster');
  const [selectedStudent, setSelectedStudent] = useState<Student | null>(null);
  const [studentSearch, setStudentSearch] = useState('');

  const [personKey, setPersonKey] = useState('');
  const [fullName, setFullName] = useState('');
  const [mssv, setMssv] = useState('');

  const [isCapturing, setIsCapturing] = useState(false);
  const [autoCapture, setAutoCapture] = useState(true);
  const [imageCount, setImageCount] = useState(0);
  const [qualityMessage, setQualityMessage] = useState<string>('Align your face inside the frame');
  const [qualityOk, setQualityOk] = useState<boolean>(false);
  const [isFinalizing, setIsFinalizing] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const videoRef = useRef<HTMLVideoElement | null>(null);
  const overlayRef = useRef<HTMLCanvasElement | null>(null);
  const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const loopTimerRef = useRef<number | null>(null);
  const inFlightRef = useRef<boolean>(false);
  const activeKeyRef = useRef<string>('');
  const autoCaptureRef = useRef<boolean>(true);
  const imageCountRef = useRef<number>(0);

  useEffect(() => {
    autoCaptureRef.current = autoCapture;
  }, [autoCapture]);

  useEffect(() => {
    imageCountRef.current = imageCount;
  }, [imageCount]);

  // Fetch students without an enrolled face
  const fetchMissingStudents = useCallback(async () => {
    try {
      const data = await fetchWithAuth<{ students: Student[] }>('/api/students?face=missing');
      if (selectedClassId) {
        const rosterData = await fetchWithAuth<{ students: Student[] }>(`/api/classes/${selectedClassId}/roster`);
        const rosterMssvs = rosterData.students.map((s) => s.mssv);
        const filtered = data.students.filter((s) => rosterMssvs.includes(s.mssv));
        setMissingStudents(filtered);
      } else {
        setMissingStudents(data.students);
      }
    } catch (err) {
      console.error(err);
    }
  }, [selectedClassId, fetchWithAuth]);

  const stopWebcam = useCallback(() => {
    if (loopTimerRef.current !== null) {
      window.clearInterval(loopTimerRef.current);
      loopTimerRef.current = null;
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
    setIsCapturing(false);
  }, []);

  const resetEnrollmentState = useCallback((clearMessages = true) => {
    stopWebcam();
    setSelectedStudent(null);
    setPersonKey('');
    setFullName('');
    setMssv('');
    setImageCount(0);
    imageCountRef.current = 0;
    setQualityMessage('Align your face inside the frame');
    setQualityOk(false);
    if (clearMessages) {
      setError(null);
      setSuccess(null);
    }
  }, [stopWebcam]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const data = await fetchWithAuth<{ students: Student[] }>('/api/students?face=missing');
        if (!active) return;
        if (selectedClassId) {
          const rosterData = await fetchWithAuth<{ students: Student[] }>(`/api/classes/${selectedClassId}/roster`);
          if (!active) return;
          const rosterMssvs = rosterData.students.map((s) => s.mssv);
          setMissingStudents(data.students.filter((s) => rosterMssvs.includes(s.mssv)));
        } else {
          setMissingStudents(data.students);
        }
      } catch (err) {
        console.error(err);
      }
    };
    void load();
    return () => {
      active = false;
      stopWebcam();
    };
  }, [selectedClassId, enrollMode, fetchWithAuth, stopWebcam]);

  const handleStudentSelect = (student: Student) => {
    setSelectedStudent(student);
    setMssv(student.mssv);
    setFullName(student.full_name);
    const suggestedKey = student.full_name
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '') // Strip diacritical marks
      .replace(/[^\w\s]/gi, '')
      .replace(/\s+/g, '_');
    setPersonKey(`${suggestedKey}_${student.mssv}`);
  };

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
    return canvas.toDataURL('image/jpeg', 0.88);
  };

  const drawOverlay = (
    bbox: [number, number, number, number] | null,
    frameW: number,
    frameH: number,
    ok: boolean,
    label: string
  ) => {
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

    if (bbox && frameW > 0 && frameH > 0) {
      const scaleX = w / frameW;
      const scaleY = h / frameH;
      const [bx, by, bw, bh] = bbox;
      const x = bx * scaleX;
      const y = by * scaleY;
      const rw = bw * scaleX;
      const rh = bh * scaleY;

      ctx.strokeStyle = ok ? '#22c55e' : '#f59e0b';
      ctx.lineWidth = 3;
      ctx.strokeRect(x, y, rw, rh);

      ctx.font = '600 13px sans-serif';
      const pad = 6;
      const textW = ctx.measureText(label).width;
      const boxY = Math.max(0, y - 24);
      ctx.fillStyle = ok ? 'rgba(22, 163, 74, 0.85)' : 'rgba(217, 119, 6, 0.85)';
      ctx.fillRect(x, boxY, textW + pad * 2, 22);
      ctx.fillStyle = '#ffffff';
      ctx.fillText(label, x + pad, boxY + 15);
    }
  };

  const sendFrameToBackend = async (forceSave = false) => {
    if (inFlightRef.current || !activeKeyRef.current) return;
    const dataUrl = grabMirroredDataUrl();
    if (!dataUrl) return;

    const shouldSave = forceSave || (autoCaptureRef.current && imageCountRef.current < 8);
    inFlightRef.current = true;
    try {
      const res = await fetchWithAuth<{
        ok: boolean;
        message: string;
        image_count: number;
        bbox: [number, number, number, number] | null;
        frame_width: number;
        frame_height: number;
      }>('/api/faces/enroll/frame', {
        method: 'POST',
        body: JSON.stringify({
          person_key: activeKeyRef.current,
          image_base64: dataUrl,
          save_if_valid: shouldSave
        })
      });
      setQualityOk(Boolean(res.ok));
      setQualityMessage(
        res.image_count >= 8 && !forceSave
          ? '8 / 8 valid photos captured! Click Complete Enrollment.'
          : res.message || 'Scanning...'
      );
      setImageCount(res.image_count);
      imageCountRef.current = res.image_count;
      drawOverlay(res.bbox, res.frame_width, res.frame_height, Boolean(res.ok), res.message);
    } catch (err: unknown) {
      console.error('Frame upload failed:', err);
    } finally {
      inFlightRef.current = false;
    }
  };

  // Start live browser webcam capture
  const handleStartCapture = async () => {
    const key = enrollMode === 'roster' ? personKey : personKey.trim();
    if (!key) {
      setError('Please enter a Face DB Key (Person Key) first.');
      return;
    }
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setError('Browser webcam access is unavailable. Please use Chrome/Edge over HTTPS or localhost.');
      return;
    }

    setError(null);
    setSuccess(null);

    try {
      if (enrollMode === 'free') {
        if (!fullName.trim()) {
          setError('Please enter the student full name.');
          return;
        }
        await fetchWithAuth(`/api/classes/${selectedClassId || 1}/students`, {
          method: 'POST',
          body: JSON.stringify({
            full_name: fullName,
            db_key: key,
            mssv: mssv.trim() || undefined
          })
        });
      } else if (selectedStudent) {
        await fetchWithAuth(`/api/students/${selectedStudent.mssv}/face-link`, {
          method: 'POST',
          body: JSON.stringify({ db_key: key })
        });
      }

      const stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 360 } },
        audio: false
      });

      activeKeyRef.current = key;
      streamRef.current = stream;
      setIsCapturing(true);

      // Attach stream once video element renders
      window.setTimeout(async () => {
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
        }
        const statusData = await fetchWithAuth<{ image_count: number }>(`/api/faces/enroll/status?person_key=${encodeURIComponent(key)}`).catch(() => ({ image_count: 0 }));
        const current = statusData.image_count || 0;
        setImageCount(current);
        imageCountRef.current = current;

        if (loopTimerRef.current !== null) {
          window.clearInterval(loopTimerRef.current);
        }
        loopTimerRef.current = window.setInterval(() => {
          sendFrameToBackend(false);
        }, 450);
      }, 60);
    } catch (err: unknown) {
      stopWebcam();
      setError(getErrorMessage(err, 'Unable to access webcam. Please check browser camera permissions.'));
    }
  };

  // Finalize face enrollment
  const handleFinalize = async () => {
    const key = personKey;
    stopWebcam();
    setIsFinalizing(true);
    setError(null);
    setSuccess(null);

    try {
      const data = await fetchWithAuth<{ ok: boolean; message?: string }>('/api/faces/enroll/finalize', {
        method: 'POST',
        body: JSON.stringify({
          person_key: key,
          start_index: 0
        })
      });

      if (data.ok) {
        resetEnrollmentState(false);
        setSuccess(data.message || 'Face enrollment completed successfully. Face embeddings have been updated.');
        fetchMissingStudents();
      } else {
        setError(data.message || 'Failed to process face images.');
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to save enrollment data.'));
    } finally {
      setIsFinalizing(false);
    }
  };

  // Cancel face enrollment
  const handleCancel = async () => {
    const key = personKey;
    stopWebcam();
    setError(null);
    setSuccess(null);

    try {
      if (key) {
        await fetchWithAuth('/api/faces/enroll/cancel', {
          method: 'POST',
          body: JSON.stringify({ person_key: key })
        });
      }
      resetEnrollmentState(false);
      setSuccess('Capture cancelled and temporary files cleaned up.');
      fetchMissingStudents();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to cancel enrollment.'));
    }
  };

  return (
    <div>
      {/* Page Header */}
      <div style={{ marginBottom: '2rem' }}>
        <h1 className="font-display" style={{ fontSize: '2.5rem', fontWeight: 500 }}>Face Enrollment</h1>
        <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem' }}>Capture student portrait images directly in your browser to build face recognition embeddings.</p>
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
      <div className="grid-2" style={{ gridTemplateColumns: '400px 1fr' }}>
        {/* Left Column: Select student or enter Person Key */}
        <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
          <div className="zuzo-card" style={{ marginBottom: 0 }}>
            {/* Mode toggle */}
            <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.5rem', borderBottom: '1px solid var(--border)', paddingBottom: '0.75rem' }}>
              <button
                onClick={() => setEnrollMode('roster')}
                className="btn"
                style={{
                  flex: 1,
                  height: '34px',
                  borderColor: enrollMode === 'roster' ? 'var(--primary)' : 'var(--border)',
                  backgroundColor: enrollMode === 'roster' ? 'var(--surface-raised)' : 'transparent',
                  color: enrollMode === 'roster' ? 'var(--primary)' : 'var(--text-primary)'
                }}
                disabled={isCapturing}
              >
                From Class Roster
              </button>
              <button
                onClick={() => setEnrollMode('free')}
                className="btn"
                style={{
                  flex: 1,
                  height: '34px',
                  borderColor: enrollMode === 'free' ? 'var(--primary)' : 'var(--border)',
                  backgroundColor: enrollMode === 'free' ? 'var(--surface-raised)' : 'transparent',
                  color: enrollMode === 'free' ? 'var(--primary)' : 'var(--text-primary)'
                }}
                disabled={isCapturing}
              >
                Manual Entry
              </button>
            </div>

            {enrollMode === 'roster' ? (
              <div>
                <label className="form-label" style={{ marginBottom: '0.4rem' }}>Select student without enrolled face</label>
                <input
                  type="text"
                  className="form-input"
                  placeholder="Search by Roll No. or Name..."
                  value={studentSearch}
                  onChange={(e) => setStudentSearch(e.target.value)}
                  style={{ height: '34px', fontSize: '0.84rem', marginBottom: '0.6rem' }}
                  disabled={isCapturing}
                />
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', maxHeight: '300px', overflowY: 'auto' }}>
                  {missingStudents
                    .filter((st) => {
                      const q = studentSearch.trim().toLowerCase();
                      return !q || st.mssv.toLowerCase().includes(q) || st.full_name.toLowerCase().includes(q);
                    })
                    .map((student) => (
                    <button
                      key={student.id}
                      onClick={() => handleStudentSelect(student)}
                      style={{
                        width: '100%',
                        padding: '0.75rem',
                        border: '1px solid',
                        borderColor: selectedStudent?.id === student.id ? 'var(--primary)' : 'var(--border)',
                        backgroundColor: selectedStudent?.id === student.id ? 'var(--surface-raised)' : 'transparent',
                        color: selectedStudent?.id === student.id ? 'var(--primary)' : 'var(--text-primary)',
                        borderRadius: '8px',
                        textAlign: 'left',
                        cursor: 'pointer',
                        fontSize: '0.875rem'
                      }}
                      disabled={isCapturing}
                    >
                      <div style={{ fontWeight: 600 }}>{student.full_name}</div>
                      <div className="mono" style={{ fontSize: '0.75rem', opacity: 0.7 }}>Student ID: {student.mssv}</div>
                    </button>
                  ))}
                  {missingStudents.length === 0 && (
                    <div style={{ color: 'var(--text-muted)', fontSize: '0.875rem', textAlign: 'center', padding: '1rem' }}>
                      All students already have enrolled faces.
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '1rem' }}>
                <div className="form-group">
                  <label className="form-label">Full Name</label>
                  <input
                    type="text"
                    className="form-input"
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="e.g., John Doe"
                    required
                    disabled={isCapturing}
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">Student ID</label>
                  <input
                    type="text"
                    className="form-input"
                    value={mssv}
                    onChange={(e) => setMssv(e.target.value)}
                    placeholder="e.g., CSE2027001"
                    disabled={isCapturing}
                  />
                </div>
                <div className="form-group">
                  <label className="form-label">Face DB Key (Unique Key)</label>
                  <input
                    type="text"
                    className="form-input"
                    value={personKey}
                    onChange={(e) => setPersonKey(e.target.value)}
                    placeholder="e.g., John_Doe_001"
                    required
                    disabled={isCapturing}
                  />
                </div>
              </div>
            )}
          </div>
        </div>

        {/* Right Column: Live Browser Camera Capture */}
        <div className="zuzo-card" style={{ marginBottom: 0, display: 'flex', flexDirection: 'column' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', borderBottom: '2px solid var(--surface-muted)', paddingBottom: '0.5rem', marginBottom: '1.25rem' }}>
            <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '1.25rem', fontWeight: 600, margin: 0 }}>
              Live Camera Capture
            </h3>
            <label style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontSize: '0.8rem', color: 'var(--text-muted)', cursor: 'pointer' }}>
              <input
                type="checkbox"
                checked={autoCapture}
                onChange={(e) => setAutoCapture(e.target.checked)}
              />
              Auto-Capture (8 photos)
            </label>
          </div>

          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', gap: '1.25rem' }}>
            {/* Live Video + Overlay Box */}
            <div
              style={{
                width: '100%',
                height: '360px',
                backgroundColor: 'var(--console-bg)',
                borderRadius: '12px',
                border: '1px solid #2b2925',
                display: 'flex',
                flexDirection: 'column',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#a09d96',
                textAlign: 'center',
                position: 'relative',
                overflow: 'hidden'
              }}
            >
              {isCapturing ? (
                <>
                  <video
                    ref={videoRef}
                    playsInline
                    muted
                    style={{
                      width: '100%',
                      height: '100%',
                      objectFit: 'cover',
                      transform: 'scaleX(-1)'
                    }}
                  />
                  <canvas
                    ref={overlayRef}
                    style={{
                      position: 'absolute',
                      inset: 0,
                      width: '100%',
                      height: '100%',
                      pointerEvents: 'none'
                    }}
                  />
                  <div
                    style={{
                      position: 'absolute',
                      top: '0.75rem',
                      left: '0.75rem',
                      padding: '0.35rem 0.75rem',
                      borderRadius: '999px',
                      fontSize: '0.75rem',
                      fontWeight: 600,
                      backgroundColor: imageCount >= 8 ? 'rgba(22, 163, 74, 0.9)' : qualityOk ? 'rgba(22, 163, 74, 0.85)' : 'rgba(15, 23, 42, 0.8)',
                      color: '#ffffff'
                    }}
                  >
                    {qualityMessage}
                  </div>
                </>
              ) : (
                <div style={{ padding: '2rem' }}>
                  <Camera size={48} style={{ color: '#5c5952', margin: '0 auto 1rem' }} />
                  <h4 style={{ color: '#ffffff', marginBottom: '0.5rem', fontFamily: 'var(--font-sans)' }}>
                    {imageCount >= 8 ? '8 / 8 Photos Ready' : 'Browser Webcam Ready'}
                  </h4>
                  <p style={{ fontSize: '0.85rem' }}>
                    {imageCount >= 8
                      ? 'Click Complete Enrollment below to generate face embeddings.'
                      : 'Select a student on the left and click Start Camera to begin capturing.'}
                  </p>
                </div>
              )}

              {/* Progress bar */}
              {(isCapturing || imageCount > 0) && (
                <div style={{ position: 'absolute', bottom: 0, left: 0, right: 0, padding: '0.75rem 1.25rem', background: 'linear-gradient(transparent, rgba(15,23,42,0.9))' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: '0.75rem', color: '#ffffff', marginBottom: '0.25rem' }}>
                    <span>Captured Valid Images:</span>
                    <span className="mono">{imageCount} / 8</span>
                  </div>
                  <div style={{ width: '100%', height: '6px', backgroundColor: '#2b2925', borderRadius: '3px', overflow: 'hidden' }}>
                    <div style={{ width: `${Math.min(100, (imageCount / 8) * 100)}%`, height: '100%', backgroundColor: imageCount >= 8 ? '#22c55e' : 'var(--primary)', transition: 'width 0.2s ease' }} />
                  </div>
                </div>
              )}
            </div>

            {/* Controls */}
            <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'center', flexWrap: 'wrap' }}>
              {!isCapturing && imageCount === 0 ? (
                <button
                  onClick={handleStartCapture}
                  className="btn btn-primary"
                  style={{ height: '40px', padding: '0 2rem' }}
                  disabled={!personKey}
                >
                  <Camera size={16} /> Start Camera
                </button>
              ) : isCapturing ? (
                <>
                  <button
                    onClick={() => sendFrameToBackend(true)}
                    className="btn"
                    style={{ height: '40px' }}
                  >
                    <Camera size={16} /> Capture Photo
                  </button>
                  <button
                    onClick={handleFinalize}
                    className="btn btn-primary"
                    style={{ height: '40px', flex: 1 }}
                    disabled={imageCount < 8 || isFinalizing}
                  >
                    <CheckCircle2 size={16} />
                    {isFinalizing ? 'Processing Embeddings...' : `Complete Enrollment (${imageCount}/8)`}
                  </button>
                  <button onClick={stopWebcam} className="btn" style={{ height: '40px' }}>
                    <Square size={14} /> Stop
                  </button>
                  <button onClick={handleCancel} className="btn btn-danger" style={{ height: '40px' }}>
                    Cancel
                  </button>
                </>
              ) : (
                <>
                  <button onClick={handleStartCapture} className="btn" style={{ height: '40px' }}>
                    <RefreshCw size={16} /> Capture More
                  </button>
                  <button
                    onClick={handleFinalize}
                    className="btn btn-primary"
                    style={{ height: '40px', flex: 1 }}
                    disabled={imageCount < 8 || isFinalizing}
                  >
                    <CheckCircle2 size={16} />
                    {isFinalizing ? 'Processing Embeddings...' : `Complete Enrollment (${imageCount}/8)`}
                  </button>
                  <button onClick={handleCancel} className="btn btn-danger" style={{ height: '40px' }}>
                    Clear Temp
                  </button>
                </>
              )}
            </div>

            {/* Instruction box */}
            <div style={{ backgroundColor: 'var(--surface-raised)', borderRadius: '8px', padding: '1rem', display: 'flex', gap: '0.75rem', fontSize: '0.85rem' }}>
              <Info size={18} style={{ color: 'var(--primary)', flexShrink: 0, marginTop: '2px' }} />
              <div>
                <p style={{ fontWeight: 600, marginBottom: '0.25rem' }}>Face Enrollment Guidelines:</p>
                <p style={{ color: 'var(--text-muted)' }}>
                  At least <strong style={{ color: 'var(--text-primary)' }}>8 clear face images</strong> are required.
                  Look directly at your webcam under even lighting without sunglasses or face masks.
                  With Auto-Capture enabled, valid frames are saved automatically as soon as your face is clear and centered.
                </p>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};

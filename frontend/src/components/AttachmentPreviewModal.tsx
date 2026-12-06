import React, { useEffect, useState } from 'react';
import { FileText, X, Loader2 } from 'lucide-react';

const API_BASE_URL = 'http://127.0.0.1:8000';

interface AttachmentPreviewModalProps {
  leaveId: number;
  attachmentName: string;
  attachmentMime: string | null;
  onClose: () => void;
}

export const AttachmentPreviewModal: React.FC<AttachmentPreviewModalProps> = ({
  leaveId,
  attachmentName,
  attachmentMime,
  onClose,
}) => {
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [textContent, setTextContent] = useState<string | null>(null);
  const [resolvedMime, setResolvedMime] = useState<string>(attachmentMime || '');
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(true);

  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;

    const loadAttachment = async () => {
      setIsLoading(true);
      setError(null);
      try {
        const token = localStorage.getItem('token');
        if (!token) {
          throw new Error('Authentication session not found.');
        }

        const res = await fetch(`${API_BASE_URL}/api/leaves/${leaveId}/attachment`, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (!res.ok) {
          const errJson = await res.json().catch(() => ({}));
          throw new Error((errJson as { detail?: string }).detail || 'Unable to load attachment preview.');
        }

        const contentType = res.headers.get('Content-Type') || attachmentMime || 'application/octet-stream';
        const blob = await res.blob();
        if (!active) return;

        setResolvedMime(contentType);
        if (contentType.startsWith('text/')) {
          const txt = await blob.text();
          if (!active) return;
          setTextContent(txt);
        } else {
          objectUrl = window.URL.createObjectURL(blob);
          setBlobUrl(objectUrl);
        }
      } catch (err: unknown) {
        if (!active) return;
        setError(err instanceof Error ? err.message : 'Failed to load attachment preview.');
      } finally {
        if (active) {
          setIsLoading(false);
        }
      }
    };

    void loadAttachment();

    return () => {
      active = false;
      if (objectUrl) {
        window.URL.revokeObjectURL(objectUrl);
      }
    };
  }, [leaveId, attachmentMime]);

  const lowerName = attachmentName.toLowerCase();
  const isImage = resolvedMime.startsWith('image/') || /\.(png|jpg|jpeg|webp|gif)$/.test(lowerName);
  const isPdf = resolvedMime.includes('pdf') || lowerName.endsWith('.pdf');
  const isText = resolvedMime.startsWith('text/') || lowerName.endsWith('.txt');

  return (
    <div
      style={{
        position: 'fixed',
        inset: 0,
        backgroundColor: 'rgba(15, 23, 42, 0.72)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        zIndex: 1200,
        padding: '1.5rem',
      }}
      onClick={onClose}
    >
      <div
        className="zuzo-card"
        style={{
          width: 'min(960px, 100%)',
          maxHeight: '90vh',
          display: 'flex',
          flexDirection: 'column',
          backgroundColor: 'var(--surface)',
          marginBottom: 0,
          overflow: 'hidden',
        }}
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div
          style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            paddingBottom: '0.85rem',
            borderBottom: '1px solid var(--border)',
            marginBottom: '1rem',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.55rem' }}>
            <FileText size={18} color="var(--primary)" />
            <div>
              <div style={{ fontWeight: 700, fontSize: '1rem' }}>{attachmentName}</div>
              <div style={{ fontSize: '0.75rem', color: 'var(--text-muted)' }}>
                Inline Document Viewer · {resolvedMime || 'Document'} (View Only — No Download Required)
              </div>
            </div>
          </div>
          <button
            type="button"
            className="btn"
            onClick={onClose}
            style={{ height: '34px', padding: '0 0.75rem', gap: '0.35rem' }}
          >
            <X size={15} /> Close
          </button>
        </div>

        {/* Viewer Body */}
        <div
          style={{
            flex: 1,
            minHeight: '420px',
            maxHeight: '72vh',
            overflow: 'auto',
            borderRadius: '8px',
            backgroundColor: 'var(--surface-raised)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            padding: '0.75rem',
          }}
        >
          {isLoading && (
            <div style={{ display: 'flex', alignItems: 'center', gap: '0.6rem', color: 'var(--text-muted)' }}>
              <Loader2 size={20} className="spin" />
              <span>Loading document preview...</span>
            </div>
          )}

          {!isLoading && error && (
            <div style={{ color: 'var(--danger)', padding: '1.5rem', textAlign: 'center' }}>
              {error}
            </div>
          )}

          {!isLoading && !error && isImage && blobUrl && (
            <img
              src={blobUrl}
              alt={attachmentName}
              style={{
                maxWidth: '100%',
                maxHeight: '68vh',
                objectFit: 'contain',
                borderRadius: '6px',
              }}
            />
          )}

          {!isLoading && !error && isPdf && blobUrl && (
            <iframe
              src={blobUrl}
              title={attachmentName}
              style={{
                width: '100%',
                height: '68vh',
                border: 'none',
                borderRadius: '6px',
                backgroundColor: '#ffffff',
              }}
            />
          )}

          {!isLoading && !error && isText && textContent !== null && (
            <pre
              className="mono"
              style={{
                width: '100%',
                height: '100%',
                margin: 0,
                padding: '1rem',
                whiteSpace: 'pre-wrap',
                fontSize: '0.85rem',
                color: 'var(--text-primary)',
              }}
            >
              {textContent}
            </pre>
          )}

          {!isLoading && !error && !isImage && !isPdf && !isText && (
            <div style={{ color: 'var(--text-muted)', textAlign: 'center', padding: '1.5rem' }}>
              Preview is unavailable for this file format ({resolvedMime}).
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

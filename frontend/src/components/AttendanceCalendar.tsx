import React, { useMemo, useState } from 'react';
import { Calendar as CalendarIcon, ChevronLeft, ChevronRight, Clock, Sparkles, Sun } from 'lucide-react';

export interface CalendarEventItem {
  id: number;
  event_date: string;
  title: string;
  event_type: string;
  class_id: number | null;
  class_name: string;
  description: string | null;
}

export interface CalendarDayEntry {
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

export interface CalendarDay {
  date: string;
  weekday: number;
  day_status: string;
  events: CalendarEventItem[];
  entries: CalendarDayEntry[];
}

export interface CalendarSummary {
  total_days: number;
  present_days: number;
  late_days: number;
  partial_days: number;
  absent_days: number;
  on_leave_days?: number;
  holiday_days: number;
  event_days: number;
  weekend_days: number;
  no_session_days: number;
}

export interface CalendarPayload {
  start_date: string;
  end_date: string;
  summary: CalendarSummary;
  days: CalendarDay[];
  events: CalendarEventItem[];
  upcoming_events?: CalendarEventItem[];
}

interface AttendanceCalendarProps {
  calendar: CalendarPayload;
  joiningDate: string;
  today: string;
}

const WEEKDAY_LABELS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const MONTH_NAMES = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

const STATUS_STYLES: Record<string, { bg: string; border: string; text: string; label: string }> = {
  PRESENT: {
    bg: 'rgba(22, 163, 74, 0.14)',
    border: '#16a34a',
    text: '#15803d',
    label: 'Present',
  },
  LATE: {
    bg: 'rgba(217, 119, 6, 0.14)',
    border: '#d97706',
    text: '#b45309',
    label: 'Late',
  },
  PARTIAL: {
    bg: 'rgba(234, 88, 12, 0.14)',
    border: '#ea580c',
    text: '#c2410c',
    label: 'Partial',
  },
  ABSENT: {
    bg: 'rgba(220, 38, 38, 0.14)',
    border: '#dc2626',
    text: '#b91c1c',
    label: 'Absent',
  },
  ON_LEAVE: {
    bg: 'rgba(13, 148, 136, 0.14)',
    border: '#0d9488',
    text: '#0f766e',
    label: 'On Leave',
  },
  HOLIDAY: {
    bg: 'rgba(37, 99, 235, 0.14)',
    border: '#2563eb',
    text: '#1d4ed8',
    label: 'Holiday',
  },
  EVENT: {
    bg: 'rgba(147, 51, 234, 0.14)',
    border: '#9333ea',
    text: '#7e22ce',
    label: 'Event',
  },
  WEEKEND: {
    bg: 'rgba(100, 116, 139, 0.08)',
    border: '#cbd5e1',
    text: '#64748b',
    label: 'Sunday',
  },
  NO_SESSION: {
    bg: 'rgba(148, 163, 184, 0.08)',
    border: '#e2e8f0',
    text: '#64748b',
    label: 'No Class',
  },
};

const toIso = (year: number, monthIndex: number, day: number): string => {
  const m = String(monthIndex + 1).padStart(2, '0');
  const d = String(day).padStart(2, '0');
  return `${year}-${m}-${d}`;
};

export const AttendanceCalendar: React.FC<AttendanceCalendarProps> = ({
  calendar,
  joiningDate,
  today,
}) => {
  const endParts = (calendar.end_date || today).split('-').map(Number);
  const initialMonthKey =
    endParts.length >= 2 && !Number.isNaN(endParts[0]) && !Number.isNaN(endParts[1])
      ? `${endParts[0]}-${String(endParts[1]).padStart(2, '0')}`
      : today.slice(0, 7);

  const [monthCursor, setMonthCursor] = useState<string>(initialMonthKey);
  const [selectedDate, setSelectedDate] = useState<string>(calendar.end_date || today);

  const daysByDate = useMemo(() => {
    const map = new Map<string, CalendarDay>();
    for (const d of calendar.days) {
      map.set(d.date, d);
    }
    return map;
  }, [calendar.days]);

  const [viewYear, viewMonthOneBased] = monthCursor.split('-').map(Number);
  const viewMonthIndex = (viewMonthOneBased || 1) - 1;

  const firstDayOfMonth = new Date(viewYear, viewMonthIndex, 1);
  // Convert JS getDay (0=Sun..6=Sat) to Mon=0..Sun=6
  const leadingBlanks = (firstDayOfMonth.getDay() + 6) % 7;
  const daysInMonth = new Date(viewYear, viewMonthIndex + 1, 0).getDate();

  const shiftMonth = (delta: number) => {
    const next = new Date(viewYear, viewMonthIndex + delta, 1);
    const key = `${next.getFullYear()}-${String(next.getMonth() + 1).padStart(2, '0')}`;
    setMonthCursor(key);
  };

  const activeDay =
    daysByDate.get(selectedDate) ??
    daysByDate.get(calendar.end_date) ??
    calendar.days[calendar.days.length - 1] ??
    null;

  const minMonth = joiningDate.slice(0, 7);
  const maxMonth = today.slice(0, 7);

  return (
    <div className="zuzo-card" style={{ marginBottom: '1.5rem' }}>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          justifyContent: 'space-between',
          alignItems: 'center',
          gap: '0.75rem',
          marginBottom: '1rem',
        }}
      >
        <div>
          <h3 className="zuzo-card-title" style={{ marginBottom: '0.2rem', display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <CalendarIcon size={18} color="var(--primary)" />
            <span>Attendance Calendar (Joining Date: {joiningDate} → {today})</span>
          </h3>
          <p style={{ fontSize: '0.8rem', color: 'var(--text-muted)', margin: 0 }}>
            Every day since enrollment is marked by subject check-in, holiday, or campus event. Click any date to inspect details.
          </p>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <button
            type="button"
            className="btn"
            style={{ height: '34px', padding: '0 0.65rem' }}
            onClick={() => shiftMonth(-1)}
            disabled={monthCursor <= minMonth}
            title="Previous month"
          >
            <ChevronLeft size={16} />
          </button>
          <span className="mono" style={{ fontWeight: 700, minWidth: '135px', textAlign: 'center', fontSize: '0.9rem' }}>
            {MONTH_NAMES[viewMonthIndex]} {viewYear}
          </span>
          <button
            type="button"
            className="btn"
            style={{ height: '34px', padding: '0 0.65rem' }}
            onClick={() => shiftMonth(1)}
            disabled={monthCursor >= maxMonth}
            title="Next month"
          >
            <ChevronRight size={16} />
          </button>
        </div>
      </div>

      {/* Legend */}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: '0.6rem', marginBottom: '1rem' }}>
        {(['PRESENT', 'LATE', 'PARTIAL', 'ON_LEAVE', 'ABSENT', 'HOLIDAY', 'EVENT', 'WEEKEND', 'NO_SESSION'] as const).map((key) => {
          const st = STATUS_STYLES[key];
          return (
            <span
              key={key}
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '0.35rem',
                fontSize: '0.74rem',
                fontWeight: 600,
                padding: '0.22rem 0.55rem',
                borderRadius: '999px',
                backgroundColor: st.bg,
                color: st.text,
                border: `1px solid ${st.border}`,
              }}
            >
              {st.label}
            </span>
          );
        })}
      </div>

      <div className="grid-2" style={{ gap: '1.25rem', alignItems: 'start' }}>
        {/* Calendar Month Grid */}
        <div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(7, minmax(0, 1fr))',
              gap: '0.35rem',
              marginBottom: '0.35rem',
            }}
          >
            {WEEKDAY_LABELS.map((w) => (
              <div
                key={w}
                style={{
                  textAlign: 'center',
                  fontSize: '0.72rem',
                  fontWeight: 700,
                  color: 'var(--text-muted)',
                  textTransform: 'uppercase',
                  padding: '0.25rem 0',
                }}
              >
                {w}
              </div>
            ))}
          </div>

          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(7, minmax(0, 1fr))',
              gap: '0.35rem',
            }}
          >
            {Array.from({ length: leadingBlanks }).map((_, i) => (
              <div key={`blank-${i}`} style={{ minHeight: '64px' }} />
            ))}

            {Array.from({ length: daysInMonth }).map((_, idx) => {
              const dayNum = idx + 1;
              const iso = toIso(viewYear, viewMonthIndex, dayNum);
              const dayObj = daysByDate.get(iso);
              const isBeforeJoin = iso < joiningDate;
              const isFuture = iso > today;
              const inWindow = Boolean(dayObj);
              const styleDef = dayObj
                ? STATUS_STYLES[dayObj.day_status] ?? STATUS_STYLES.NO_SESSION
                : null;
              const isSelected = activeDay?.date === iso;

              return (
                <button
                  key={iso}
                  type="button"
                  disabled={!inWindow}
                  onClick={() => setSelectedDate(iso)}
                  style={{
                    minHeight: '64px',
                    borderRadius: '8px',
                    padding: '0.35rem',
                    display: 'flex',
                    flexDirection: 'column',
                    justifyContent: 'space-between',
                    alignItems: 'flex-start',
                    textAlign: 'left',
                    cursor: inWindow ? 'pointer' : 'default',
                    backgroundColor: styleDef ? styleDef.bg : 'transparent',
                    border: isSelected
                      ? '2px solid var(--primary)'
                      : `1px solid ${styleDef ? styleDef.border : 'var(--border)'}`,
                    opacity: isBeforeJoin || isFuture ? 0.38 : 1,
                    color: styleDef ? styleDef.text : 'var(--text-muted)',
                  }}
                >
                  <div style={{ width: '100%', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                    <span className="mono" style={{ fontSize: '0.82rem', fontWeight: 700 }}>
                      {dayNum}
                    </span>
                    {iso === joiningDate && (
                      <span style={{ fontSize: '0.6rem', fontWeight: 700, textTransform: 'uppercase' }}>
                        Join
                      </span>
                    )}
                    {iso === today && (
                      <span style={{ fontSize: '0.6rem', fontWeight: 700, textTransform: 'uppercase' }}>
                        Today
                      </span>
                    )}
                  </div>

                  {dayObj && (
                    <div style={{ width: '100%', fontSize: '0.65rem', fontWeight: 600, lineHeight: 1.15 }}>
                      {dayObj.events.length > 0 ? (
                        <div
                          style={{
                            whiteSpace: 'nowrap',
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                          }}
                          title={dayObj.events.map((e) => e.title).join(', ')}
                        >
                          {dayObj.events[0].title}
                        </div>
                      ) : (
                        <span>{STATUS_STYLES[dayObj.day_status]?.label ?? dayObj.day_status}</span>
                      )}
                      {dayObj.entries.length > 0 && (
                        <div className="mono" style={{ fontSize: '0.62rem', opacity: 0.9 }}>
                          {dayObj.entries.length} sub
                        </div>
                      )}
                    </div>
                  )}
                </button>
              );
            })}
          </div>
        </div>

        {/* Selected Date Inspector */}
        <div
          style={{
            border: '1px solid var(--border)',
            borderRadius: '10px',
            padding: '1rem',
            backgroundColor: 'var(--surface-raised)',
          }}
        >
          {activeDay ? (
            <>
              <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.75rem' }}>
                <div>
                  <div className="mono" style={{ fontSize: '1.1rem', fontWeight: 700 }}>
                    {activeDay.date}
                  </div>
                  <div style={{ fontSize: '0.78rem', color: 'var(--text-muted)' }}>
                    {WEEKDAY_LABELS[activeDay.weekday]} · Day Status:{' '}
                    <strong>{STATUS_STYLES[activeDay.day_status]?.label ?? activeDay.day_status}</strong>
                  </div>
                </div>
                <span
                  style={{
                    fontSize: '0.72rem',
                    fontWeight: 700,
                    padding: '0.25rem 0.6rem',
                    borderRadius: '999px',
                    backgroundColor: STATUS_STYLES[activeDay.day_status]?.bg,
                    color: STATUS_STYLES[activeDay.day_status]?.text,
                    border: `1px solid ${STATUS_STYLES[activeDay.day_status]?.border || 'var(--border)'}`,
                  }}
                >
                  {activeDay.day_status}
                </span>
              </div>

              {activeDay.events.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem', marginBottom: '0.85rem' }}>
                  {activeDay.events.map((ev) => (
                    <div
                      key={ev.id}
                      style={{
                        padding: '0.65rem 0.75rem',
                        borderRadius: '8px',
                        backgroundColor:
                          ev.event_type === 'HOLIDAY' ? 'rgba(37, 99, 235, 0.12)' : 'rgba(147, 51, 234, 0.12)',
                        border: `1px solid ${ev.event_type === 'HOLIDAY' ? '#2563eb' : '#9333ea'}`,
                        fontSize: '0.82rem',
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', gap: '0.4rem', fontWeight: 700 }}>
                        {ev.event_type === 'HOLIDAY' ? <Sun size={14} /> : <Sparkles size={14} />}
                        <span>{ev.event_type}: {ev.title}</span>
                      </div>
                      <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', marginTop: '0.15rem' }}>
                        Scope: {ev.class_name}{ev.description ? ` — ${ev.description}` : ''}
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {activeDay.entries.length > 0 ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '0.5rem' }}>
                  {activeDay.entries.map((entry, idx) => (
                    <div
                      key={`${entry.subject_id ?? 'legacy'}-${idx}`}
                      style={{
                        display: 'flex',
                        justifyContent: 'space-between',
                        alignItems: 'center',
                        padding: '0.6rem 0.75rem',
                        borderRadius: '8px',
                        border: '1px solid var(--border)',
                        backgroundColor: 'var(--surface)',
                      }}
                    >
                      <div>
                        <div style={{ fontWeight: 600, fontSize: '0.88rem' }}>{entry.subject_name}</div>
                        <div style={{ fontSize: '0.74rem', color: 'var(--text-muted)', display: 'flex', gap: '0.6rem', alignItems: 'center' }}>
                          <span>Class: {entry.class_name}</span>
                          {entry.check_in_time && (
                            <span className="mono" style={{ display: 'inline-flex', alignItems: 'center', gap: '0.25rem' }}>
                              <Clock size={11} />
                              {entry.check_in_time.includes('T') ? entry.check_in_time.split('T')[1].split('.')[0] : entry.check_in_time}
                            </span>
                          )}
                        </div>
                      </div>
                      <span className={`badge badge-${entry.status.toLowerCase()}`}>
                        {entry.status}
                      </span>
                    </div>
                  ))}
                </div>
              ) : (
                <div style={{ padding: '1rem 0', fontSize: '0.84rem', color: 'var(--text-muted)' }}>
                  No subject sessions were recorded on this date.
                </div>
              )}
            </>
          ) : (
            <div style={{ padding: '1rem 0', fontSize: '0.85rem', color: 'var(--text-muted)' }}>
              No active calendar days in the selected window.
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

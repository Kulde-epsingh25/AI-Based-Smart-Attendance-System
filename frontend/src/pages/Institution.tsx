import React, { useCallback, useEffect, useState } from 'react';
import { useApp, getErrorMessage } from '../context/useApp';
import { Building2, GraduationCap, UserPlus, Link2, Sliders, Trash2, Plus } from 'lucide-react';

interface DepartmentRow {
  id: number;
  code: string;
  name: string;
  description?: string | null;
  hod_usernames?: string[];
  hods?: { id: number; username: string }[];
  class_count?: number;
  classes_count?: number;
  program_count?: number;
  programs_count?: number;
}

interface ProgramRow {
  id: number;
  department_id: number;
  department_code: string;
  department_name: string;
  code: string;
  name: string;
  duration_years: number;
}

interface TeacherRow {
  id: number;
  username: string;
  role?: string;
  is_active: boolean;
  department_ids: number[];
  department_names?: string[];
  departments?: { id: number; code: string; name: string }[];
}

interface AssignmentRow {
  id: number;
  teacher_user_id: number;
  teacher_username: string;
  class_id: number;
  class_name: string;
  subject_id: number;
  subject_name: string;
  subject_code?: string | null;
  academic_year?: string | null;
}

interface SubjectRow {
  id: number;
  class_id: number;
  subject_name: string;
  subject_code?: string | null;
}

export const Institution: React.FC = () => {
  const { user, classes, fetchClasses, fetchWithAuth } = useApp();
  const isAdmin = user?.role === 'admin';

  const [departments, setDepartments] = useState<DepartmentRow[]>([]);
  const [programs, setPrograms] = useState<ProgramRow[]>([]);
  const [teachers, setTeachers] = useState<TeacherRow[]>([]);
  const [assignments, setAssignments] = useState<AssignmentRow[]>([]);
  const [subjects, setSubjects] = useState<SubjectRow[]>([]);
  const [policies, setPolicies] = useState<Record<string, string>>({});

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [deptCode, setDeptCode] = useState('');
  const [deptName, setDeptName] = useState('');
  const [progDeptId, setProgDeptId] = useState<number | ''>('');
  const [progCode, setProgCode] = useState('');
  const [progName, setProgName] = useState('');
  const [progYears, setProgYears] = useState(4);

  const [newTeacherUser, setNewTeacherUser] = useState('');
  const [newTeacherPass, setNewTeacherPass] = useState('');
  const [newTeacherDeptId, setNewTeacherDeptId] = useState<number | ''>('');

  const [asgTeacherId, setAsgTeacherId] = useState<number | ''>('');
  const [asgClassId, setAsgClassId] = useState<number | ''>('');
  const [asgSubjectId, setAsgSubjectId] = useState<number | ''>('');
  const [asgYear, setAsgYear] = useState('2026-27');

  const [newClsName, setNewClsName] = useState('');
  const [newClsDeptId, setNewClsDeptId] = useState<number | ''>('');
  const [newClsProgId, setNewClsProgId] = useState<number | ''>('');
  const [newClsYear, setNewClsYear] = useState('2026-27');
  const [newClsSem, setNewClsSem] = useState('1');
  const [newClsSec, setNewClsSec] = useState('A');

  const loadAll = useCallback(async () => {
    setError(null);
    try {
      const [deptRes, progRes, tRes, asgRes, subRes, polRes] = await Promise.all([
        fetchWithAuth<{ departments: DepartmentRow[] }>('/api/departments'),
        fetchWithAuth<{ programs: ProgramRow[] }>('/api/programs'),
        fetchWithAuth<{ teachers: TeacherRow[] }>('/api/teachers'),
        fetchWithAuth<{ assignments: AssignmentRow[] }>('/api/assignments'),
        fetchWithAuth<{ subjects: SubjectRow[] }>('/api/subjects'),
        fetchWithAuth<{ policies: Record<string, string> }>('/api/policies'),
      ]);
      setDepartments(deptRes.departments || []);
      setPrograms(progRes.programs || []);
      setTeachers(tRes.teachers || []);
      setAssignments(asgRes.assignments || []);
      setSubjects(subRes.subjects || []);
      const flatPolicies: Record<string, string> = {};
      for (const [k, rawVal] of Object.entries(polRes.policies || {})) {
        if (rawVal && typeof rawVal === 'object' && 'value' in rawVal) {
          flatPolicies[k] = String((rawVal as { value: unknown }).value ?? '');
        } else {
          flatPolicies[k] = String(rawVal ?? '');
        }
      }
      setPolicies(flatPolicies);
      if (deptRes.departments?.length) {
        setProgDeptId((prev) => prev || deptRes.departments[0].id);
        setNewTeacherDeptId((prev) => prev || deptRes.departments[0].id);
        setNewClsDeptId((prev) => prev || deptRes.departments[0].id);
      }
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to load institutional configuration.'));
    }
  }, [fetchWithAuth]);

  useEffect(() => {
    let active = true;
    const init = async () => {
      if (!active) return;
      await loadAll();
    };
    void init();
    return () => {
      active = false;
    };
  }, [loadAll]);

  const showNotice = (msg: string) => {
    setNotice(msg);
    setError(null);
  };

  const handleCreateDept = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await fetchWithAuth('/api/departments', {
        method: 'POST',
        body: JSON.stringify({ code: deptCode, name: deptName }),
      });
      setDeptCode('');
      setDeptName('');
      showNotice('Department created successfully.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not create department.'));
    }
  };

  const handleDeleteDept = async (id: number) => {
    try {
      await fetchWithAuth(`/api/departments/${id}`, { method: 'DELETE' });
      showNotice('Department deleted.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not delete department.'));
    }
  };

  const handleCreateProgram = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!progDeptId) return;
    try {
      await fetchWithAuth('/api/programs', {
        method: 'POST',
        body: JSON.stringify({
          department_id: Number(progDeptId),
          code: progCode,
          name: progName,
          duration_years: Number(progYears),
        }),
      });
      setProgCode('');
      setProgName('');
      showNotice('Academic program added.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not create program.'));
    }
  };

  const handleCreateClass = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await fetchWithAuth('/api/classes', {
        method: 'POST',
        body: JSON.stringify({
          class_name: newClsName,
          department_id: newClsDeptId ? Number(newClsDeptId) : null,
          program_id: newClsProgId ? Number(newClsProgId) : null,
          academic_year: newClsYear,
          semester: newClsSem ? Number(newClsSem) : null,
          section: newClsSec,
        }),
      });
      setNewClsName('');
      showNotice('Class/section created.');
      await Promise.all([fetchClasses(), loadAll()]);
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not create class.'));
    }
  };

  const handleCreateTeacher = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await fetchWithAuth('/api/teachers', {
        method: 'POST',
        body: JSON.stringify({
          username: newTeacherUser,
          password: newTeacherPass,
          department_id: newTeacherDeptId ? Number(newTeacherDeptId) : undefined,
        }),
      });
      setNewTeacherUser('');
      setNewTeacherPass('');
      showNotice('Department teacher account created.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not create teacher account.'));
    }
  };

  const handleAssignFaculty = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!asgTeacherId || !asgClassId || !asgSubjectId) return;
    try {
      await fetchWithAuth('/api/assignments', {
        method: 'POST',
        body: JSON.stringify({
          teacher_user_id: Number(asgTeacherId),
          class_id: Number(asgClassId),
          subject_id: Number(asgSubjectId),
          academic_year: asgYear,
        }),
      });
      showNotice('Faculty assigned to class & subject.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not assign teacher.'));
    }
  };

  const handleRemoveAssignment = async (id: number) => {
    try {
      await fetchWithAuth(`/api/assignments/${id}`, { method: 'DELETE' });
      showNotice('Assignment removed.');
      await loadAll();
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Could not remove assignment.'));
    }
  };

  const handleSavePolicies = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await fetchWithAuth<{ policies: Record<string, { value?: string } | string> }>('/api/policies', {
        method: 'PUT',
        body: JSON.stringify(policies),
      });
      const flatPolicies: Record<string, string> = {};
      for (const [k, rawVal] of Object.entries(res.policies || {})) {
        if (rawVal && typeof rawVal === 'object' && 'value' in rawVal) {
          flatPolicies[k] = String(rawVal.value ?? '');
        } else {
          flatPolicies[k] = String(rawVal ?? '');
        }
      }
      setPolicies(flatPolicies);
      showNotice('System policies updated.');
    } catch (err: unknown) {
      setError(getErrorMessage(err, 'Failed to save system policies.'));
    }
  };

  const subjectsForClass = asgClassId
    ? subjects.filter((s) => s.class_id === Number(asgClassId))
    : subjects;

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '1.5rem' }}>
      <div>
        <span style={{ fontSize: '0.78rem', fontWeight: 700, color: 'var(--primary)', textTransform: 'uppercase', letterSpacing: '0.06em' }}>
          {isAdmin ? 'Super Admin Governance' : 'HOD Departmental Governance'}
        </span>
        <h1 className="font-display" style={{ margin: '0.2rem 0 0 0', fontSize: '2.1rem' }}>
          {isAdmin ? 'Departments, Programs, Faculty & Policies' : 'Department Structure & Faculty Assignments'}
        </h1>
      </div>

      {error && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--danger-bg)', borderColor: 'rgba(197, 34, 31, 0.2)', color: 'var(--danger)', marginBottom: 0 }}>
          {error}
        </div>
      )}
      {notice && (
        <div className="zuzo-card" style={{ backgroundColor: 'var(--success-bg)', borderColor: 'rgba(19, 115, 51, 0.2)', color: 'var(--success)', marginBottom: 0 }}>
          {notice}
        </div>
      )}

      {/* Departments & Programs */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: '1.25rem' }}>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <Building2 size={18} color="var(--primary)" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Departments</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
            {isAdmin ? 'Create institutional departments and view assigned HODs' : 'Departments assigned to your HOD account'}
          </p>

          {isAdmin && (
            <form onSubmit={handleCreateDept} style={{ display: 'grid', gridTemplateColumns: '100px 1fr auto', gap: '0.5rem', marginTop: '0.75rem' }}>
              <input className="form-input" placeholder="Code (AI)" value={deptCode} onChange={(e) => setDeptCode(e.target.value)} required />
              <input className="form-input" placeholder="Department Name" value={deptName} onChange={(e) => setDeptName(e.target.value)} required />
              <button type="submit" className="btn btn-primary"><Plus size={15} /> Add</button>
            </form>
          )}

          <div className="table-container" style={{ marginTop: '0.75rem' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Department</th>
                  <th>HOD(s)</th>
                  <th>Classes</th>
                  {isAdmin && <th></th>}
                </tr>
              </thead>
              <tbody>
                {departments.map((d) => {
                  const hodNames = d.hod_usernames?.length
                    ? d.hod_usernames
                    : (d.hods || []).map((h) => h.username);
                  return (
                    <tr key={d.id}>
                      <td className="mono"><strong>{d.code}</strong></td>
                      <td>{d.name}</td>
                      <td>{hodNames.length ? hodNames.join(', ') : <span style={{ color: 'var(--text-muted)' }}>Unassigned</span>}</td>
                      <td>{d.class_count ?? d.classes_count ?? 0}</td>
                      {isAdmin && (
                        <td>
                          <button type="button" className="btn btn-danger" style={{ padding: '0.25rem 0.45rem' }} onClick={() => void handleDeleteDept(d.id)}>
                            <Trash2 size={14} />
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>

        {/* Programs */}
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <GraduationCap size={18} color="#0284c7" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Academic Programs</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Degree offerings under departments (B.Tech, BCA, MCA, M.Tech)</p>

          {isAdmin && (
            <form onSubmit={handleCreateProgram} style={{ display: 'grid', gridTemplateColumns: '1fr 90px 1fr 70px auto', gap: '0.45rem', marginTop: '0.75rem' }}>
              <select className="form-input" value={progDeptId} onChange={(e) => setProgDeptId(Number(e.target.value))} required>
                {departments.map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}
              </select>
              <input className="form-input" placeholder="Code" value={progCode} onChange={(e) => setProgCode(e.target.value)} required />
              <input className="form-input" placeholder="Program Name" value={progName} onChange={(e) => setProgName(e.target.value)} required />
              <input className="form-input" type="number" min={1} max={6} value={progYears} onChange={(e) => setProgYears(Number(e.target.value))} />
              <button type="submit" className="btn btn-primary">Add</button>
            </form>
          )}

          <div className="table-container" style={{ marginTop: '0.75rem' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Dept</th>
                  <th>Code</th>
                  <th>Program</th>
                  <th>Years</th>
                </tr>
              </thead>
              <tbody>
                {programs.map((p) => (
                  <tr key={p.id}>
                    <td className="mono"><strong>{p.department_code}</strong></td>
                    <td>{p.code}</td>
                    <td>{p.name}</td>
                    <td>{p.duration_years} yr</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Create Hierarchical Class + Department Teachers */}
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(380px, 1fr))', gap: '1.25rem' }}>
        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <h2 className="zuzo-card-title" style={{ marginBottom: '0.25rem' }}>Create Department Class / Section</h2>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginBottom: '0.75rem' }}>Link classes to departments, programs, semesters, and sections</p>
          <form onSubmit={handleCreateClass} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0.65rem' }}>
            <input className="form-input" placeholder="Class Name (e.g. CSE-Sem5-A)" value={newClsName} onChange={(e) => setNewClsName(e.target.value)} required />
            <select className="form-input" value={newClsDeptId} onChange={(e) => setNewClsDeptId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">-- Department --</option>
              {departments.map((d) => <option key={d.id} value={d.id}>{d.code} — {d.name}</option>)}
            </select>
            <select className="form-input" value={newClsProgId} onChange={(e) => setNewClsProgId(e.target.value ? Number(e.target.value) : '')}>
              <option value="">-- Program (optional) --</option>
              {programs.map((p) => <option key={p.id} value={p.id}>{p.department_code} · {p.code}</option>)}
            </select>
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 70px 60px', gap: '0.4rem' }}>
              <input className="form-input" placeholder="Year" value={newClsYear} onChange={(e) => setNewClsYear(e.target.value)} />
              <input className="form-input" type="number" min={1} max={12} placeholder="Sem" value={newClsSem} onChange={(e) => setNewClsSem(e.target.value)} />
              <input className="form-input" placeholder="Sec" value={newClsSec} onChange={(e) => setNewClsSec(e.target.value)} />
            </div>
            <button type="submit" className="btn btn-primary" style={{ gridColumn: '1 / -1' }}>
              <Plus size={15} /> Create Class Section
            </button>
          </form>
        </div>

        <div className="zuzo-card" style={{ marginBottom: 0 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
            <UserPlus size={18} color="#16a34a" />
            <h2 className="zuzo-card-title" style={{ margin: 0 }}>Department Teacher Accounts</h2>
          </div>
          <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
            {isAdmin ? 'Create teachers tied to a department' : 'Add faculty accounts inside your department (policy-gated)'}
          </p>
          <form onSubmit={handleCreateTeacher} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr auto', gap: '0.5rem', marginTop: '0.75rem' }}>
            <input className="form-input" placeholder="Username" value={newTeacherUser} onChange={(e) => setNewTeacherUser(e.target.value)} required />
            <input className="form-input" type="password" placeholder="Password (min 6)" value={newTeacherPass} onChange={(e) => setNewTeacherPass(e.target.value)} required minLength={6} />
            <select className="form-input" value={newTeacherDeptId} onChange={(e) => setNewTeacherDeptId(Number(e.target.value))} required>
              {departments.map((d) => <option key={d.id} value={d.id}>{d.code}</option>)}
            </select>
            <button type="submit" className="btn btn-primary">Create</button>
          </form>

          <div className="table-container" style={{ marginTop: '0.75rem', maxHeight: '220px', overflowY: 'auto' }}>
            <table className="zuzo-table">
              <thead>
                <tr>
                  <th>Username</th>
                  <th>Role</th>
                  <th>Departments</th>
                  <th>Status</th>
                </tr>
              </thead>
              <tbody>
                {teachers.map((t) => {
                  const deptLabels = t.department_names?.length
                    ? t.department_names
                    : (t.departments || []).map((dep) => dep.code || dep.name);
                  return (
                    <tr key={t.id}>
                      <td><strong>{t.username}</strong></td>
                      <td>{(t.role || 'teacher').toUpperCase()}</td>
                      <td>{deptLabels.length ? deptLabels.join(', ') : 'Unscoped'}</td>
                      <td><span className={`badge ${t.is_active ? 'badge-present' : 'badge-absent'}`}>{t.is_active ? 'Active' : 'Inactive'}</span></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Faculty Assignments */}
      <div className="zuzo-card" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Link2 size={18} color="#7c3aed" />
          <h2 className="zuzo-card-title" style={{ margin: 0 }}>Faculty Subject Assignments</h2>
        </div>
        <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>Teachers can only access and take attendance for classes & subjects assigned here</p>

        <form onSubmit={handleAssignFaculty} style={{ display: 'grid', gridTemplateColumns: '1fr 1fr 1fr 110px auto', gap: '0.5rem', marginTop: '0.75rem' }}>
          <select className="form-input" value={asgTeacherId} onChange={(e) => setAsgTeacherId(e.target.value ? Number(e.target.value) : '')} required>
            <option value="">-- Teacher --</option>
            {teachers.map((t) => <option key={t.id} value={t.id}>{t.username} ({t.role || 'teacher'})</option>)}
          </select>
          <select className="form-input" value={asgClassId} onChange={(e) => { setAsgClassId(e.target.value ? Number(e.target.value) : ''); setAsgSubjectId(''); }} required>
            <option value="">-- Class --</option>
            {classes.map((c) => <option key={c.id} value={c.id}>{c.class_name}</option>)}
          </select>
          <select className="form-input" value={asgSubjectId} onChange={(e) => setAsgSubjectId(e.target.value ? Number(e.target.value) : '')} required>
            <option value="">-- Subject --</option>
            {subjectsForClass.map((s) => <option key={s.id} value={s.id}>{s.subject_code ? `${s.subject_code} · ` : ''}{s.subject_name}</option>)}
          </select>
          <input className="form-input" value={asgYear} onChange={(e) => setAsgYear(e.target.value)} placeholder="Year" />
          <button type="submit" className="btn btn-primary">Assign</button>
        </form>

        <div className="table-container" style={{ marginTop: '0.75rem' }}>
          <table className="zuzo-table">
            <thead>
              <tr>
                <th>Teacher</th>
                <th>Class</th>
                <th>Subject</th>
                <th>Academic Year</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              {assignments.length === 0 ? (
                <tr><td colSpan={5} style={{ color: 'var(--text-muted)' }}>No faculty assignments yet.</td></tr>
              ) : (
                assignments.map((a) => (
                  <tr key={a.id}>
                    <td><strong>{a.teacher_username}</strong></td>
                    <td>{a.class_name}</td>
                    <td>{a.subject_code ? `${a.subject_code} · ` : ''}{a.subject_name}</td>
                    <td>{a.academic_year || '-'}</td>
                    <td>
                      <button type="button" className="btn btn-danger" style={{ padding: '0.25rem 0.45rem' }} onClick={() => void handleRemoveAssignment(a.id)}>
                        <Trash2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Institutional System Policies */}
      <div className="zuzo-card" style={{ marginBottom: 0 }}>
        <div style={{ display: 'flex', alignItems: 'center', gap: '0.5rem' }}>
          <Sliders size={18} color="#dc2626" />
          <h2 className="zuzo-card-title" style={{ margin: 0 }}>Institutional Attendance & Governance Policies</h2>
        </div>
        <p style={{ fontSize: '0.82rem', color: 'var(--text-muted)', marginTop: '0.25rem' }}>
          {isAdmin ? 'Global rules enforced across all departments (Admin only)' : 'Read-only view of institution-wide policies'}
        </p>
        <form onSubmit={handleSavePolicies} style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '1rem', marginTop: '0.75rem' }}>
          <div>
            <label className="form-label">Defaulter Threshold (%)</label>
            <input
              type="number"
              min={1}
              max={100}
              disabled={!isAdmin}
              className="form-input"
              value={policies.attendance_threshold_pct ?? '75'}
              onChange={(e) => setPolicies((p) => ({ ...p, attendance_threshold_pct: e.target.value }))}
            />
          </div>
          <div>
            <label className="form-label">Correction Window (Days)</label>
            <input
              type="number"
              min={0}
              max={365}
              disabled={!isAdmin}
              className="form-input"
              value={policies.correction_window_days ?? '7'}
              onChange={(e) => setPolicies((p) => ({ ...p, correction_window_days: e.target.value }))}
            />
          </div>
          <div>
            <label className="form-label">HOD Can Create Teachers</label>
            <select
              disabled={!isAdmin}
              className="form-input"
              value={policies.allow_hod_create_teacher ?? 'true'}
              onChange={(e) => setPolicies((p) => ({ ...p, allow_hod_create_teacher: e.target.value }))}
            >
              <option value="true">Allowed</option>
              <option value="false">Blocked</option>
            </select>
          </div>
          <div>
            <label className="form-label">HOD Can Create Classes</label>
            <select
              disabled={!isAdmin}
              className="form-input"
              value={policies.allow_hod_create_class ?? 'true'}
              onChange={(e) => setPolicies((p) => ({ ...p, allow_hod_create_class: e.target.value }))}
            >
              <option value="true">Allowed</option>
              <option value="false">Blocked</option>
            </select>
          </div>
          <div>
            <label className="form-label">Enforce Attendance Time Window</label>
            <select
              disabled={!isAdmin}
              className="form-input"
              value={policies.enforce_attendance_window ?? 'false'}
              onChange={(e) => setPolicies((p) => ({ ...p, enforce_attendance_window: e.target.value }))}
            >
              <option value="true">Enforced (Scheduled Hours Only)</option>
              <option value="false">Open Anytime</option>
            </select>
          </div>
          <div>
            <label className="form-label">Attendance Window Start (HH:MM)</label>
            <input
              type="time"
              disabled={!isAdmin}
              className="form-input"
              value={policies.attendance_window_start ?? '08:00'}
              onChange={(e) => setPolicies((p) => ({ ...p, attendance_window_start: e.target.value }))}
            />
          </div>
          <div>
            <label className="form-label">Attendance Window End (HH:MM)</label>
            <input
              type="time"
              disabled={!isAdmin}
              className="form-input"
              value={policies.attendance_window_end ?? '18:00'}
              onChange={(e) => setPolicies((p) => ({ ...p, attendance_window_end: e.target.value }))}
            />
          </div>
          <div>
            <label className="form-label">Simultaneous Class Conflict Window (Mins)</label>
            <input
              type="number"
              min={0}
              max={720}
              disabled={!isAdmin}
              className="form-input"
              value={policies.duplicate_conflict_minutes ?? '60'}
              onChange={(e) => setPolicies((p) => ({ ...p, duplicate_conflict_minutes: e.target.value }))}
            />
          </div>
          <div>
            <label className="form-label">Student Self Face Enrollment</label>
            <select
              disabled={!isAdmin}
              className="form-input"
              value={policies.allow_student_self_enroll ?? 'true'}
              onChange={(e) => setPolicies((p) => ({ ...p, allow_student_self_enroll: e.target.value }))}
            >
              <option value="true">Allowed (with Duplicate Check)</option>
              <option value="false">Disabled (Teacher Only)</option>
            </select>
          </div>
          {isAdmin && (
            <div style={{ display: 'flex', alignItems: 'flex-end' }}>
              <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>
                Save Global Policies
              </button>
            </div>
          )}
        </form>
      </div>
    </div>
  );
};

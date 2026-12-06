import React, { useState, useEffect, useCallback } from 'react';
import { AppContext, type ClassItem, type User } from './useApp';

const API_BASE_URL = 'http://127.0.0.1:8000';

const readJsonStorage = <T,>(key: string, fallback: T): T => {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
};

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<User | null>(() => readJsonStorage<User | null>('user', null));
  const [token, setToken] = useState<string | null>(() => localStorage.getItem('token'));
  const [permissions, setPermissions] = useState<string[]>(() => readJsonStorage<string[]>('permissions', []));
  const [selectedClassId, setSelectedClassIdState] = useState<number | null>(() => {
    const saved = localStorage.getItem('selectedClassId');
    return saved ? Number(saved) : null;
  });
  const [classes, setClasses] = useState<ClassItem[]>([]);
  const [isLoadingClasses, setIsLoadingClasses] = useState(false);

  const setSelectedClassId = useCallback((classId: number | null) => {
    setSelectedClassIdState(classId);
    if (classId) {
      localStorage.setItem('selectedClassId', String(classId));
    } else {
      localStorage.removeItem('selectedClassId');
    }
  }, []);

  const logout = useCallback(() => {
    setUser(null);
    setToken(null);
    setPermissions([]);
    setClasses([]);
    setSelectedClassId(null);
    localStorage.clear();
  }, [setSelectedClassId]);

  const fetchWithAuth = useCallback(async <T = Record<string, unknown>>(
    endpoint: string,
    options: RequestInit = {}
  ): Promise<T> => {
    const activeToken = token || localStorage.getItem('token');
    if (!activeToken) {
      throw new Error('Not signed in.');
    }

    const headers = {
      'Content-Type': 'application/json',
      ...options.headers,
      'Authorization': `Bearer ${activeToken}`
    };

    const response = await fetch(`${API_BASE_URL}${endpoint}`, {
      ...options,
      headers
    });

    if (response.status === 401) {
      logout();
      throw new Error('Your session has expired. Please sign in again.');
    }

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error((errData as { detail?: string }).detail || 'Failed to connect to the API server.');
    }

    if (endpoint.includes('/export.csv') || endpoint.includes('/template.csv')) {
      return response as unknown as T;
    }

    return (await response.json()) as T;
  }, [token, logout]);

  const fetchClasses = useCallback(async () => {
    if (user?.role === 'student') {
      return;
    }
    setIsLoadingClasses(true);
    try {
      const data = await fetchWithAuth<{ classes: ClassItem[] }>('/api/classes');
      setClasses(data.classes);

      const savedClassId = localStorage.getItem('selectedClassId');
      const hasSaved = savedClassId && data.classes.some((c) => String(c.id) === savedClassId);
      if (!hasSaved) {
        setSelectedClassId(data.classes.length > 0 ? data.classes[0].id : null);
      }
    } catch (err) {
      console.error('Failed to load classes:', err);
    } finally {
      setIsLoadingClasses(false);
    }
  }, [user?.role, fetchWithAuth, setSelectedClassId]);

  const login = useCallback(async (username: string, password: string) => {
    const response = await fetch(`${API_BASE_URL}/api/auth/login`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({ username, password })
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error((errData as { detail?: string }).detail || 'Invalid username or password.');
    }

    const data = (await response.json()) as { token: string; user: User; permissions: string[] };
    setToken(data.token);
    setUser(data.user);
    setPermissions(data.permissions);

    localStorage.setItem('token', data.token);
    localStorage.setItem('user', JSON.stringify(data.user));
    localStorage.setItem('permissions', JSON.stringify(data.permissions));
    return data.user;
  }, []);

  useEffect(() => {
    if (!token || user?.role === 'student') return;
    let active = true;
    const load = async () => {
      try {
        const data = await fetchWithAuth<{ classes: ClassItem[] }>('/api/classes');
        if (!active) return;
        setClasses(data.classes);
        const savedClassId = localStorage.getItem('selectedClassId');
        const hasSaved = savedClassId && data.classes.some((c) => String(c.id) === savedClassId);
        if (!hasSaved) {
          setSelectedClassId(data.classes.length > 0 ? data.classes[0].id : null);
        }
      } catch (err) {
        console.error('Failed to load classes:', err);
      }
    };
    void load();
    return () => {
      active = false;
    };
  }, [token, user?.role, fetchWithAuth, setSelectedClassId]);

  return (
    <AppContext.Provider value={{
      user,
      token,
      permissions,
      selectedClassId,
      classes,
      isLoadingClasses,
      login,
      logout,
      setSelectedClassId,
      fetchClasses,
      fetchWithAuth
    }}>
      {children}
    </AppContext.Provider>
  );
};

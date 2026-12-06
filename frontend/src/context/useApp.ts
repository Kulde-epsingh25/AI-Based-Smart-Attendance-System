import { createContext, useContext } from 'react';

export interface User {
  id: number;
  username: string;
  role: string;
  student_id?: number | null;
  mssv?: string | null;
  full_name?: string | null;
}

export interface ClassItem {
  id: number;
  class_name: string;
  created_at: string;
}

export interface AppContextType {
  user: User | null;
  token: string | null;
  permissions: string[];
  selectedClassId: number | null;
  classes: ClassItem[];
  isLoadingClasses: boolean;
  login: (username: string, password: string) => Promise<User>;
  logout: () => void;
  setSelectedClassId: (classId: number | null) => void;
  fetchClasses: () => Promise<void>;
  fetchWithAuth: <T = Record<string, unknown>>(endpoint: string, options?: RequestInit) => Promise<T>;
}

export const AppContext = createContext<AppContextType | undefined>(undefined);

export const useApp = () => {
  const context = useContext(AppContext);
  if (context === undefined) {
    throw new Error('useApp must be used within an AppProvider');
  }
  return context;
};

export const getErrorMessage = (err: unknown, fallback: string): string => {
  if (err instanceof Error && err.message) {
    return err.message;
  }
  return fallback;
};

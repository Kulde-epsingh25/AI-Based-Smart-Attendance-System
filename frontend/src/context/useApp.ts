import { createContext, useContext } from 'react';

export interface User {
  id: number;
  username: string;
  role: string;
  student_id?: number | null;
  mssv?: string | null;
  full_name?: string | null;
  department_ids?: number[];
  department_names?: string[];
  assigned_class_ids?: number[];
  assigned_subject_ids?: number[];
}

export interface ClassItem {
  id: number;
  class_name: string;
  created_at: string;
  department_id?: number | null;
  department_code?: string | null;
  department_name?: string | null;
  program_id?: number | null;
  program_code?: string | null;
  academic_year?: string | null;
  semester?: number | null;
  section?: string | null;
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

import {
  Student,
  Examination,
  Hall,
  SeatingArrangement,
  EngineStatus,
  EngineMode,
  SystemStats,
  User,
} from '../types';

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '');
const AUTH_TOKEN_KEY = 'smartseat_auth_token';

function getStoredAuthToken(): string | null {
  try {
    return window.sessionStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

function setStoredAuthToken(token: string | null) {
  try {
    if (token) {
      window.sessionStorage.setItem(AUTH_TOKEN_KEY, token);
    } else {
      window.sessionStorage.removeItem(AUTH_TOKEN_KEY);
    }
  } catch {
    // Ignore storage restrictions
  }
}

interface ApiEnvelope<T> {
  success?: boolean;
  message?: string;
  data?: T;
  error?: string;
  details?: unknown;
}

async function requestApi<T>(
  path: string,
  options: RequestInit = {}
): Promise<{ ok: boolean; status: number; data?: T; error?: string; message?: string }> {
  const url = `${API_BASE}${path}`;
  const token = getStoredAuthToken();
  try {
    const response = await fetch(url, {
      credentials: 'include',
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(options.headers || {}),
      },
    });

    const contentType = response.headers.get('content-type') || '';
    let payload: ApiEnvelope<T> | null = null;
    if (contentType.includes('application/json')) {
      payload = (await response.json()) as ApiEnvelope<T>;
    }

    if (!response.ok || payload?.success === false) {
      const errorMsg =
        payload?.error ||
        payload?.message ||
        (response.status === 502 || response.status === 503
          ? 'Backend API server is not responding.'
          : `Request failed with HTTP ${response.status}`);
      return {
        ok: false,
        status: response.status,
        error: errorMsg,
      };
    }

    return {
      ok: true,
      status: response.status,
      data: payload?.data,
      message: payload?.message,
    };
  } catch (err) {
    const message =
      err instanceof Error && err.message && err.message !== 'Failed to fetch'
        ? err.message
        : 'Unable to reach SmartSeat backend API.';
    return {
      ok: false,
      status: 0,
      error: message,
    };
  }
}

export const api = {
  // Stats
  async getStats(): Promise<SystemStats> {
    const res = await requestApi<SystemStats>('/api/reports/summary');
    if (!res.ok || !res.data) {
      throw new Error(res.error || 'Failed to load system summary');
    }
    return res.data;
  },

  // Students
  async getStudents(): Promise<Student[]> {
    const res = await requestApi<Student[]>('/api/students');
    if (!res.ok) {
      throw new Error(res.error || 'Failed to load students');
    }
    return res.data || [];
  },

  async addStudent(
    student: Omit<Student, 'id'>
  ): Promise<{ success: boolean; student?: Student; error?: string }> {
    const res = await requestApi<Student>('/api/students', {
      method: 'POST',
      body: JSON.stringify(student),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, student: res.data };
  },

  async updateStudent(
    id: string,
    updates: Partial<Student>
  ): Promise<{ success: boolean; student?: Student; error?: string }> {
    const res = await requestApi<Student>(`/api/students/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, student: res.data };
  },

  async deleteStudent(id: string): Promise<boolean> {
    const res = await requestApi<null>(`/api/students/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    if (!res.ok) {
      throw new Error(res.error || 'Failed to delete student');
    }
    return true;
  },

  async importStudentsCsv(
    csvText: string
  ): Promise<{ imported: number; skipped: number; errors: string[] }> {
    const res = await requestApi<{ imported: number; skipped: number; errors: string[] }>(
      '/api/students/import-csv',
      {
        method: 'POST',
        body: JSON.stringify({ csv: csvText }),
      }
    );
    if (!res.ok || !res.data) {
      return {
        imported: 0,
        skipped: 0,
        errors: [res.error || 'CSV import failed'],
      };
    }
    return res.data;
  },

  exportStudentsCsv(students: Student[]): string {
    const headers = ['Registration Number', 'Name', 'Department', 'Section', 'Semester', 'Email'];
    const escapeCell = (val: unknown) => `"${String(val ?? '').replace(/"/g, '""')}"`;
    const rows = students.map((s) => [
      escapeCell(s.reg_no),
      escapeCell(s.name),
      escapeCell(s.department),
      escapeCell(s.section),
      s.semester,
      escapeCell(s.email || ''),
    ]);
    return [headers.join(','), ...rows.map((r) => r.join(','))].join('\n');
  },

  // Examinations
  async getExaminations(): Promise<Examination[]> {
    const res = await requestApi<Examination[]>('/api/examinations');
    if (!res.ok) {
      throw new Error(res.error || 'Failed to load examinations');
    }
    return res.data || [];
  },

  async addExamination(
    exam: Omit<Examination, 'id'>
  ): Promise<{ success: boolean; exam?: Examination; error?: string }> {
    const res = await requestApi<Examination>('/api/examinations', {
      method: 'POST',
      body: JSON.stringify(exam),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, exam: res.data };
  },

  async updateExamination(
    id: string,
    updates: Partial<Examination>
  ): Promise<{ success: boolean; exam?: Examination; error?: string }> {
    const res = await requestApi<Examination>(`/api/examinations/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, exam: res.data };
  },

  async deleteExamination(id: string): Promise<boolean> {
    const res = await requestApi<null>(`/api/examinations/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    if (!res.ok) {
      throw new Error(res.error || 'Failed to delete examination');
    }
    return true;
  },

  // Halls
  async getHalls(): Promise<Hall[]> {
    const res = await requestApi<Hall[]>('/api/halls');
    if (!res.ok) {
      throw new Error(res.error || 'Failed to load halls');
    }
    return res.data || [];
  },

  async addHall(
    hall: Omit<Hall, 'id'>
  ): Promise<{ success: boolean; hall?: Hall; error?: string }> {
    const res = await requestApi<Hall>('/api/halls', {
      method: 'POST',
      body: JSON.stringify(hall),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, hall: res.data };
  },

  async updateHall(
    id: string,
    updates: Partial<Hall>
  ): Promise<{ success: boolean; hall?: Hall; error?: string }> {
    const res = await requestApi<Hall>(`/api/halls/${encodeURIComponent(id)}`, {
      method: 'PUT',
      body: JSON.stringify(updates),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, hall: res.data };
  },

  async deleteHall(id: string): Promise<boolean> {
    const res = await requestApi<null>(`/api/halls/${encodeURIComponent(id)}`, {
      method: 'DELETE',
    });
    if (!res.ok) {
      throw new Error(res.error || 'Failed to delete hall');
    }
    return true;
  },

  async toggleSeatBlocked(
    hallId: string,
    seatKey: string
  ): Promise<{ success: boolean; hall?: Hall; error?: string }> {
    const hallRes = await requestApi<Hall>(`/api/halls/${encodeURIComponent(hallId)}`);
    if (!hallRes.ok || !hallRes.data) {
      return { success: false, error: hallRes.error || 'Hall not found' };
    }
    const existing = hallRes.data.blocked_seats || [];
    const nextBlocked = existing.includes(seatKey)
      ? existing.filter((k) => k !== seatKey)
      : [...existing, seatKey];

    return api.updateHall(hallId, { blocked_seats: nextBlocked });
  },

  // Seating
  async getArrangement(examId: string): Promise<SeatingArrangement | null> {
    const res = await requestApi<SeatingArrangement>(
      `/api/seating/arrangement/${encodeURIComponent(examId)}`
    );
    if (res.status === 404) {
      return null;
    }
    if (!res.ok) {
      throw new Error(res.error || 'Failed to load seating arrangement');
    }
    return res.data || null;
  },

  async getAllArrangements(): Promise<SeatingArrangement[]> {
    const res = await requestApi<SeatingArrangement[]>('/api/seating/arrangements');
    if (!res.ok) {
      throw new Error(res.error || 'Failed to load seating arrangements');
    }
    return res.data || [];
  },

  async deleteArrangement(examId: string): Promise<boolean> {
    const res = await requestApi<null>(
      `/api/seating/arrangement/${encodeURIComponent(examId)}`,
      { method: 'DELETE' }
    );
    if (!res.ok) {
      throw new Error(res.error || 'Failed to delete seating arrangement');
    }
    return true;
  },

  async generateSeating(
    examId: string,
    hallId: string,
    preferredEngine?: EngineMode
  ): Promise<{ success: boolean; arrangement?: SeatingArrangement; error?: string }> {
    const res = await requestApi<SeatingArrangement>('/api/seating/generate', {
      method: 'POST',
      body: JSON.stringify({
        exam_id: examId,
        hall_id: hallId,
        ...(preferredEngine ? { preferred_engine: preferredEngine } : {}),
      }),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, arrangement: res.data };
  },

  async saveArrangement(
    examId: string,
    arrangement: SeatingArrangement
  ): Promise<{ success: boolean; arrangement?: SeatingArrangement; error?: string }> {
    const res = await requestApi<SeatingArrangement>('/api/seating/save', {
      method: 'POST',
      body: JSON.stringify({
        exam_id: examId,
        arrangement,
      }),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, arrangement: res.data };
  },

  async saveResetArrangement(examId: string): Promise<{ success: boolean; error?: string }> {
    const res = await requestApi<null>('/api/seating/save-reset', {
      method: 'POST',
      body: JSON.stringify({ exam_id: examId }),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true };
  },

  async moveOrSwapSeat(
    examId: string,
    fromSeatKey: string,
    toSeatKey: string
  ): Promise<{
    success: boolean;
    action?: 'moved' | 'swapped';
    studentMoved?: string;
    studentTarget?: string | null;
    arrangement?: SeatingArrangement;
    error?: string;
  }> {
    const res = await requestApi<{
      action: 'moved' | 'swapped';
      studentMoved: string;
      studentTarget?: string | null;
      arrangement: SeatingArrangement;
    }>('/api/seating/move-swap', {
      method: 'POST',
      body: JSON.stringify({
        exam_id: examId,
        from_seat_key: fromSeatKey,
        to_seat_key: toSeatKey,
      }),
    });
    if (!res.ok || !res.data) {
      return { success: false, error: res.error || 'Failed to update seat position' };
    }
    return {
      success: true,
      ...res.data,
    };
  },

  // Engine
  async getEngineStatus(): Promise<EngineStatus> {
    const res = await requestApi<EngineStatus>('/api/engine/status');
    if (!res.ok || !res.data) {
      throw new Error(res.error || 'Failed to load engine status');
    }
    return res.data;
  },

  async setEnginePreference(preferredEngine: EngineMode): Promise<EngineStatus> {
    const res = await requestApi<EngineStatus>('/api/engine/preference', {
      method: 'POST',
      body: JSON.stringify({ preferred_engine: preferredEngine }),
    });
    if (!res.ok || !res.data) {
      throw new Error(res.error || 'Failed to update engine preference');
    }
    return res.data;
  },

  // Authentication
  async register(data: {
    name: string;
    email: string;
    password: string;
    confirm_password?: string;
  }): Promise<{ success: boolean; user?: User; error?: string }> {
    const res = await requestApi<User>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(data),
    });
    if (!res.ok) {
      return { success: false, error: res.error };
    }
    return { success: true, user: res.data };
  },

  async login(data: {
    email: string;
    password: string;
  }): Promise<{ success: boolean; user?: User; error?: string }> {
    const res = await requestApi<{ user: User; token?: string }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(data),
    });
    if (!res.ok || !res.data?.user) {
      return { success: false, error: res.error || 'Invalid email or password' };
    }
    if (res.data.token) {
      setStoredAuthToken(res.data.token);
    }
    return { success: true, user: res.data.user };
  },

  async getCurrentUser(): Promise<User | null> {
    const res = await requestApi<User>('/api/auth/me');
    if (res.status === 401 || res.status === 404) {
      setStoredAuthToken(null);
      return null;
    }
    if (!res.ok) {
      throw new Error(res.error || 'Failed to verify authentication session');
    }
    return res.data || null;
  },

  async logout(): Promise<void> {
    setStoredAuthToken(null);
    await requestApi<null>('/api/auth/logout', {
      method: 'POST',
    });
  },
};

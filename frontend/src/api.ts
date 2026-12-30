/* CAMS Frontend API Client & Fallback Store (Đặng Huy Hoàng - Sprint 2 & Sprint 3) */

export type Role = "ADMIN" | "OFFICER" | "LECTURER" | "STUDENT";

export interface AuthUser {
  id: number;
  username: string;
  full_name: string;
  email?: string | null;
  role: Role;
  student_code?: string | null;
  department?: string | null;
  is_active: boolean;
}

export interface RoomItem {
  id: number;
  room_code: string;
  room_number?: number | null;
  building: string;
  floor?: number | null;
  capacity: number;
  room_type: string;
  equipment?: string | null;
  notes?: string | null;
  is_available?: boolean;
  occupying_class?: string | null;
  occupying_booking?: string | null;
  busy_shifts?: number[];
  availability_date?: string | null;
  availability_shift?: number | null;
}

export interface CourseClassItem {
  id: number;
  class_code: string;
  course_name: string;
  lecturer?: string | null;
  student_count: number;
  required_room_type: string;
  required_equipment?: string | null;
}

export interface EnrichedSession {
  id: number;
  class_id: number;
  class_code: string;
  course_name: string;
  lecturer: string;
  student_count: number;
  required_room_type: string;
  required_equipment: string;
  weekday: number;
  weekday_label: string;
  start_time: string;
  end_time: string;
  time_range: string;
  shift: number | null;
  shift_label: string;
  room_id: number | null;
  room_code: string | null;
  building: string | null;
  room_capacity: number | null;
  room_type: string | null;
  room_equipment: string | null;
  status: "ASSIGNED" | "UNASSIGNED" | "OVERLOADED";
  wasted_seats: number;
  is_published?: boolean;
  published_at?: string | null;
}

export interface AllocationRunResponse {
  applied: boolean;
  summary: {
    total: number;
    assigned: number;
    unassigned: number;
    invalid: number;
    total_wasted_seats: number;
  };
  assigned: Array<{
    session_id: number;
    class_code: string;
    room_id: number;
    room_code: string;
    wasted_seats: number;
  }>;
  unassigned: Array<{
    session_id: number;
    class_code: string;
    reasons: Array<{ code: string; message: string }>;
  }>;
  invalid: Array<{
    session_id: number;
    class_code: string;
    reasons: Array<{ code: string; message: string }>;
  }>;
}

export interface ChangeRequestItem {
  id: number;
  session_id: number;
  class_code: string;
  course_name: string;
  student_count: number;
  weekday: number;
  weekday_label: string;
  time_range: string;
  lecturer_name: string;
  old_room_id: number | null;
  old_room_code: string;
  requested_room_id: number;
  requested_room_code: string;
  requested_room_capacity: number;
  reason: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  reject_reason?: string | null;
  reviewed_by?: string | null;
  created_at: string;
}

export interface BookingItem {
  id: number;
  room_id: number;
  room_code: string;
  room_label: string;
  requester_name: string;
  use_date: string;
  shift_label: string;
  attendee_count: number;
  purpose: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
}

export interface IssueItem {
  id: number;
  room_id?: number | null;
  room_name: string;
  reporter_name: string;
  issue_type: string;
  description: string;
  status: "RECEIVED" | "IN_PROGRESS" | "RESOLVED";
  created_at: string;
}

export interface NotificationItem {
  id: number;
  category: string;
  tone: "b" | "g" | "r" | "y";
  message: string;
  is_unread: boolean;
  created_at: string;
}

export interface ExportHistoryItem {
  id: number;
  filename: string;
  fmt: string;
  building_filter: string;
  weekday_label: string;
  row_count: number;
  exported_by: string;
  exported_role: string;
  created_at: string;
}

export interface CatalogHistoryItem {
  id: number;
  entity_type: "ROOM" | "CLASS";
  action: "CREATE" | "UPDATE" | "DELETE" | "IMPORT";
  target_code: string;
  summary: string;
  actor_name: string;
  actor_role: string;
  created_at: string;
}

export interface EnrollmentItem {
  id: number;
  student_code: string;
  student_name: string;
  administrative_class: string;
  department: string;
  class_id: number;
  class_code: string;
  course_name: string;
  lecturer: string;
}

export interface EnrollmentImportResponse {
  message: string;
  imported_count: number;
  skipped_count: number;
  replaced_count: number;
  warnings: Array<{ row: number; message: string }>;
}

export interface StatsOverview {
  total_rooms: number;
  total_classes: number;
  total_sessions: number;
  assigned_sessions: number;
  unassigned_sessions: number;
  assignment_rate: number;
  overloaded_sessions: number;
  total_wasted_seats: number;
  average_utilization_pct: number;
  pending_change_requests: number;
  pending_bookings: number;
  open_issues: number;
  by_room: Array<{
    room_id: number;
    room_code: string;
    building: string;
    room_type: string;
    capacity: number;
    sessions_count: number;
    utilization_pct: number;
    seat_fill_pct: number;
    wasted_seats: number;
  }>;
  by_building: Array<{
    building: string;
    room_count: number;
    sessions_count: number;
    total_capacity: number;
    utilization_pct: number;
  }>;
  by_weekday: Array<{
    weekday: number;
    label: string;
    total_sessions: number;
    assigned_sessions: number;
  }>;
}

function resolveApiRoot(): string {
  const env = import.meta.env as Record<string, string | undefined>;
  const raw = env.VITE_API_URL || env.VITE_API_BASE_URL || "";
  return raw.replace(/\/api\/?$/, "").replace(/\/+$/, "");
}

export const API_ROOT = resolveApiRoot();

const TOKEN_KEY = "cams_access_token";
const LEGACY_USER_KEY = "cams_current_user";
export const AUTH_SESSION_EXPIRED_EVENT = "cams:session-expired";

export function getStoredToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function saveAuthSession(token: string): void {
  try {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.removeItem(LEGACY_USER_KEY);
  } catch {
    // Ignore storage quota errors in restricted iframes
  }
}

export function clearAuthSession(): void {
  try {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(LEGACY_USER_KEY);
  } catch {
    // Ignore
  }
}

function clearExpiredSession(path: string, token: string | null, status: number): void {
  if (status !== 401 || !token || path === "/api/auth/login") return;
  clearAuthSession();
  window.dispatchEvent(new Event(AUTH_SESSION_EXPIRED_EVENT));
}

export class ApiError extends Error {
  status: number;
  errors?: Array<{ row: number; message: string }>;

  constructor(status: number, message: string, errors?: Array<{ row: number; message: string }>) {
    super(message);
    this.status = status;
    this.errors = errors;
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = path === "/api/auth/login" ? null : getStoredToken();
  const headers = new Headers(options.headers || {});
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const res = await fetch(`${API_ROOT}${path}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    clearExpiredSession(path, token, res.status);
    let msg = `Lỗi HTTP ${res.status}`;
    let rowErrors: Array<{ row: number; message: string }> | undefined;
    try {
      const payload = await res.json();
      if (typeof payload?.detail === "string") {
        msg = payload.detail;
      } else if (payload?.detail?.message) {
        msg = payload.detail.message;
        rowErrors = payload.detail.errors;
      } else if (Array.isArray(payload?.detail)) {
        msg = payload.detail.map((e: { msg?: string }) => e.msg || "").join("; ");
      }
    } catch {
      // Keep generic HTTP error
    }
    throw new ApiError(res.status, msg, rowErrors);
  }

  return (await res.json()) as T;
}

export async function checkBackendAlive(): Promise<boolean> {
  const ctrl = new AbortController();
  const timer = window.setTimeout(() => ctrl.abort(), 2200);
  try {
    const res = await fetch(`${API_ROOT}/health`, { signal: ctrl.signal });
    return res.ok;
  } catch {
    return false;
  } finally {
    window.clearTimeout(timer);
  }
}

export async function downloadFromApi(path: string, fallbackFilename: string): Promise<void> {
  const token = getStoredToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`${API_ROOT}${path}`, { headers });
  if (!res.ok) {
    clearExpiredSession(path, token, res.status);
    let msg = `Không thể tải file (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") msg = data.detail;
    } catch {
      // Ignore
    }
    throw new ApiError(res.status, msg);
  }

  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fallbackFilename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

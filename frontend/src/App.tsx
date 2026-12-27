import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  apiFetch,
  AUTH_SESSION_EXPIRED_EVENT,
  checkBackendAlive,
  clearAuthSession,
  getStoredToken,
  saveAuthSession,
  type AuthUser,
  type BookingItem,
  type ChangeRequestItem,
  type EnrichedSession,
  type IssueItem,
  type NotificationItem,
  type Role,
  type RoomItem,
} from "./api";
import { StaffWorkspace } from "./StaffWorkspace";
import { Btn, Card, Chip, Empty, Field, I, IMG, inp, Photo, roomImageByType, roomTypeLabel, U } from "./ui";

const DAYS = [
  { v: 1, l: "Thứ 2" },
  { v: 2, l: "Thứ 3" },
  { v: 3, l: "Thứ 4" },
  { v: 4, l: "Thứ 5" },
  { v: 5, l: "Thứ 6" },
  { v: 6, l: "Thứ 7" },
  { v: 7, l: "Chủ nhật" },
];

const BOOKING_SHIFTS: Record<number, string> = {
  1: "Ca 1 · 07:00",
  2: "Ca 2 · 09:45",
  3: "Ca 3 · 13:00",
  4: "Ca 4 · 15:45",
  5: "Ca 5 · 18:15",
  6: "Ca 6 · 20:20",
};

const localToday = () => new Date().toLocaleDateString("sv-SE");
const isoWeekday = (value: string) => {
  const [year, month, day] = value.split("-").map(Number);
  return ((new Date(year, month - 1, day).getDay() + 6) % 7) + 1;
};
const getInitials = (name: string) => {
  const cleaned = name
    .replace(/^(PGS\.?|GS\.?|TS\.?|ThS\.?|KS\.?|CN\.?)\s+/i, "")
    .replace(/^(PGS\.?|GS\.?|TS\.?|ThS\.?|KS\.?|CN\.?)\s+/i, "")
    .trim();
  const parts = cleaned.split(/\s+/).filter(Boolean);
  if (parts.length === 0) return "U";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
};

const inpL =
  "h-11 w-full rounded-lg border border-slate-200 bg-white px-3 text-sm outline-none transition focus:border-[#B08D57] focus:ring-2 focus:ring-[#B08D57]/25";

/* ==================== 1. CỔNG ĐĂNG NHẬP 4 VAI TRÒ & TRA CỨU NHANH MSSV (STU-01) ==================== */
function LoginScreen({
  online,
  authChecking,
  authNotice,
  onRetryConnection,
  onAuthenticated,
}: {
  online: boolean;
  authChecking: boolean;
  authNotice: string;
  onRetryConnection: () => void;
  onAuthenticated: (user: AuthUser) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [errMsg, setErrMsg] = useState("");

  // Tra cứu nhanh TKB theo MSSV công khai (STU-01)
  const [mssvQuery, setMssvQuery] = useState("");
  const [lookupError, setLookupError] = useState("");
  const lookupId = useRef(0);
  const [lookupOpen, setLookupOpen] = useState(false);
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupResult, setLookupResult] = useState<{
    student: { student_code: string; student_name: string; administrative_class?: string } | null;
    sessions: EnrichedSession[];
  } | null>(null);

  const doLogin = async (uName: string, pw: string) => {
    setErrMsg("");
    setLoading(true);
    try {
      if (!online) {
        setErrMsg("Không thể đăng nhập khi máy chủ chưa kết nối. Hãy thử kết nối lại.");
        return;
      }
      const res = await apiFetch<{ access_token: string; user: AuthUser }>("/api/auth/login", {
        method: "POST",
        body: JSON.stringify({ username: uName.trim(), password: pw }),
      });
      saveAuthSession(res.access_token);
      onAuthenticated(res.user);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : "Đăng nhập thất bại");
    } finally {
      setLoading(false);
    }
  };

  const runPublicMssvLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mssvQuery.trim()) return;
    setLookupOpen(true);
    const id = ++lookupId.current;
    setLookupResult(null);
    setLookupError("");
    if (!online) {
      setLookupLoading(false);
      setLookupError("Chưa kết nối máy chủ. Hãy kết nối lại để tra cứu.");
      return;
    }
    setLookupLoading(true);
    try {
      const data = await apiFetch<{
        student: { student_code: string; student_name: string; administrative_class?: string } | null;
        sessions: EnrichedSession[];
      }>(`/api/lookup/timetable?student_code=${encodeURIComponent(mssvQuery.trim())}`);
      if (id === lookupId.current) setLookupResult(data);
    } catch {
      if (id === lookupId.current) setLookupError("Không thể tải lịch học. Vui lòng thử lại.");
    } finally {
      if (id === lookupId.current) setLookupLoading(false);
    }
  };

  return (
    <div className="relative grid min-h-screen overflow-hidden lg:grid-cols-[minmax(400px,28%)_minmax(0,1fr)]">
      <Photo src={U("photo-1562774053-701939374585")} c="absolute inset-0 size-full object-cover" />
      <div className="absolute inset-0 bg-gradient-to-t from-[#0B1220]/90 via-[#0B1220]/60 to-[#0B1220]/35" />

      <div className="relative z-10 flex min-w-0 items-center justify-center p-4 sm:p-6 lg:bg-[#FAF7F2] lg:p-7 lg:shadow-2xl">
        <div className="w-full max-w-[420px] rounded-3xl bg-[#FAF7F2] p-6 shadow-[0_10px_40px_rgba(30,58,138,.15)] lg:max-w-none lg:rounded-none lg:p-0 lg:shadow-none">
          <img src="/logo-vju.webp" alt="Logo Trường Việt Nhật" className="mx-auto size-16 object-contain" />
          <h1 className="mt-3 text-center font-serif text-[28px] font-semibold leading-tight">Phòng học ĐHQG · CAMS</h1>
          <div className="mx-auto mt-2.5 h-px w-12 bg-[#B08D57]" />
          <p className="mt-2 text-center text-xs text-mute">
            Hệ thống Quản lý Xếp phòng Tự động
          </p>

          {authChecking && (
            <p role="status" className="mt-4 rounded-lg bg-blue-50 p-2.5 text-xs text-blue-800">
              Đang kiểm tra kết nối và phiên đăng nhập…
            </p>
          )}
          {authNotice && <p role="alert" className="mt-4 rounded-lg bg-amber-50 p-2.5 text-xs text-amber-800">{authNotice}</p>}
          {!online && !authChecking && (
            <div className="mt-4 flex items-center justify-between gap-3 rounded-lg bg-amber-50 p-2.5 text-xs text-amber-900">
              <span>Máy chủ chưa kết nối; đăng nhập đang tạm khóa.</span>
              <button type="button" className="shrink-0 font-semibold underline" onClick={onRetryConnection}>
                Thử lại
              </button>
            </div>
          )}

          <form
            onSubmit={(e) => {
              e.preventDefault();
              doLogin(username, password);
            }}
            className="mt-4 space-y-3"
          >
            <Field label="Tài khoản / Email / MSSV">
              <input
                type="text"
                className={inpL}
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="Nhập tài khoản hoặc email"
                required
              />
            </Field>
            <Field label="Mật khẩu">
              <input
                type="password"
                className={inpL}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Nhập mật khẩu"
                required
              />
            </Field>

            {errMsg && <p className="rounded-lg bg-red-50 p-2.5 text-xs font-semibold text-red-600">{errMsg}</p>}

            <Btn type="submit" className="w-full" loading={loading} disabled={loading || authChecking || !online}>
              <I n="out" s={18} />
              Đăng nhập hệ thống
            </Btn>
          </form>

          {/* Ô Tra cứu công khai theo MSSV (STU-01) */}
          <div className="mt-5 border-t border-slate-200 pt-4">
            <p className="text-xs font-semibold text-navy">🔍 Tra cứu nhanh Thời khóa biểu theo MSSV (STU-01):</p>
            <form onSubmit={runPublicMssvLookup} className="mt-1.5 flex gap-2">
              <input
                className={`${inpL} !h-10 flex-1`}
                value={mssvQuery}
                onChange={(e) => setMssvQuery(e.target.value)}
                placeholder="Nhập MSSV: 21021234 hoặc SV001"
              />
              <Btn type="submit" v="s" className="!h-10 !px-3 !text-xs">
                Tra cứu
              </Btn>
            </form>
          </div>
        </div>
      </div>

      <div className="relative z-10 hidden flex-col justify-end p-12 lg:flex">
        <div className="mb-4 flex items-center gap-3">
          <span className="h-px w-10 bg-[#B08D57]" />
          <span className="text-xs font-semibold uppercase tracking-[0.2em] text-white/85">
            Cổng thông tin học tập
          </span>
        </div>
        <p className="max-w-lg font-serif text-3xl font-medium leading-snug text-white">
          Quản lý không gian học tập một cách khoa học.
        </p>
        <p className="mt-3 max-w-lg text-sm leading-6 text-white/80">
          Tra cứu thời khóa biểu, tìm phòng phù hợp và theo dõi lịch học trên một nền tảng thống nhất.
        </p>
      </div>

      {/* Popup Kết quả Tra cứu nhanh MSSV */}
      {lookupOpen && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-ink/60 p-4" onClick={() => setLookupOpen(false)}>
          <Card className="max-h-[85vh] w-full max-w-2xl overflow-y-auto space-y-4">
            <div onClick={(e) => e.stopPropagation()} className="space-y-4">
              <div className="flex items-center justify-between">
                <div>
                  <h2 className="text-xl font-bold text-navy">Kết quả tra cứu lịch học cá nhân</h2>
                  {lookupResult?.student && (
                    <p className="text-sm text-mute">
                      Sinh viên: <b>{lookupResult.student.student_name}</b> · MSSV: <b>{lookupResult.student.student_code}</b>{" "}
                      {lookupResult.student.administrative_class ? `(${lookupResult.student.administrative_class})` : ""}
                    </p>
                  )}
                </div>
                <button onClick={() => setLookupOpen(false)} className="rounded-lg p-1.5 hover:bg-soft">
                  <I n="x" />
                </button>
              </div>

              {lookupLoading ? (
                <p className="py-6 text-center text-sm text-mute">Đang tra cứu dữ liệu...</p>
              ) : lookupError ? (
                <p role="alert" className="py-6 text-center text-red-700">{lookupError}</p>
              ) : !lookupResult || lookupResult.sessions.length === 0 ? (
                <Empty t="Không tìm thấy lịch học cho MSSV này" d="Kiểm tra lại mã số sinh viên." />
              ) : (
                <div className="space-y-2.5">
                  {lookupResult.sessions.map((s) => (
                    <div key={s.id} className="rounded-xl border-l-4 border-brand bg-blue-50/60 p-3 text-sm">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <b>
                          {s.course_name} ({s.class_code})
                        </b>
                        <Chip t={s.room_code ? "g" : "y"}>
                          {s.room_code ? `Phòng ${s.room_code} · ${s.building}` : "Đang chờ xếp phòng"}
                        </Chip>
                      </div>
                      <p className="mt-1 text-xs text-mute">
                        {s.weekday_label} · {s.shift_label} ({s.time_range}) · GV: {s.lecturer}
                      </p>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

/* ==================== 2. TRANG CHỦ SINH VIÊN & GIẢNG VIÊN ==================== */
function HomeView({
  user,
  sessions,
  notifications,
  go,
  onQuickSearch,
}: {
  user: AuthUser;
  sessions: EnrichedSession[];
  notifications: NotificationItem[];
  go: (p: string) => void;
  onQuickSearch: (filter: { useDate: string; weekday: number; shift: number }) => void;
}) {
  const today = localToday();
  const [quickDate, setQuickDate] = useState(today);
  const [quickWeekday, setQuickWeekday] = useState(isoWeekday(today));
  const [quickShift, setQuickShift] = useState(1);
  const roomChangeAlerts = notifications.filter((n) => n.category.includes("Đổi phòng") || n.category.includes("Xếp phòng"));
  const assignedCount = sessions.filter((s) => s.room_code).length;
  const unassignedCount = sessions.length - assignedCount;
  const unreadCount = notifications.filter((n) => n.is_unread).length;
  const todayWd = isoWeekday(localToday());

  return (
    <div className="space-y-6">
      {/* Banner thông báo biến động phòng học nổi bật ngay đầu trang (STU-03) */}
      {roomChangeAlerts.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950 shadow-xs">
          <div className="flex items-center gap-2.5">
            <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-amber text-ink">
              <I n="bell" s={16} />
            </span>
            <div>
              <b className="block text-xs uppercase tracking-wide text-amber-800">Thông báo biến động phòng học (STU-03)</b>
              <span>{roomChangeAlerts[0].message}</span>
            </div>
          </div>
          <Btn v="g" className="!h-8 !px-3 !text-xs" onClick={() => go("notif")}>
            Xem chi tiết
          </Btn>
        </div>
      )}

      <div className="relative overflow-hidden rounded-2xl">
        <Photo src={IMG.campus} c="absolute inset-0 size-full" />
        <div className="absolute inset-0 bg-gradient-to-r from-navy via-navy/85 to-brand/60" />
        <div className="relative p-6 text-white md:p-9">
          <p className="text-xs font-medium text-blue-100">
            {user.role === "LECTURER"
              ? `Cổng Giảng viên · ${user.department || "ĐHQG"}`
              : `MSSV ${user.student_code || "Chưa cập nhật"}${user.department ? ` · ${user.department}` : ""}`}
          </p>
          <h1 className="mt-1 text-2xl font-bold sm:text-[30px]">Xin chào, {user.full_name}</h1>
          <p className="mt-1 text-sm text-blue-100">
            Bạn hiện có <b>{sessions.length}</b> buổi {user.role === "LECTURER" ? "giảng dạy" : "học tập"} trong tuần (
            {assignedCount} buổi đã có phòng học).
          </p>
          <div className="mt-5 flex flex-wrap gap-2">
            <Btn className="!bg-amber !text-ink hover:!bg-amber/90" onClick={() => go("search")}>
              <I n="search" s={18} />
              Tìm phòng trống
            </Btn>
            <Btn v="g" className="!text-white hover:!bg-white/10" onClick={() => go("schedule")}>
              Xem thời khóa biểu tuần
            </Btn>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">
            {user.role === "LECTURER" ? "Buổi dạy / tuần" : "Buổi học / tuần"}
          </p>
          <p className="mt-1 text-2xl font-bold text-navy">{sessions.length}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Đã có phòng</p>
          <p className="mt-1 text-2xl font-bold text-green-700">{assignedCount}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Chờ xếp phòng</p>
          <p className="mt-1 text-2xl font-bold text-amber-600">{unassignedCount}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Thông báo chưa đọc</p>
          <p className="mt-1 text-2xl font-bold text-brand">{unreadCount}</p>
        </Card>
      </div>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          ["search", "Phòng trống", "search"],
          ["swap", user.role === "LECTURER" ? "Đổi / Đặt phòng" : "Đặt phòng nhóm", "book"],
          ["warn", "Báo sự cố", "issue"],
          ["user", "Hồ sơ cá nhân", "profile"],
        ].map(([icon, label, page]) => (
          <button
            key={page}
            onClick={() => go(page)}
            className="flex items-center gap-3 rounded-2xl bg-white p-4 text-left text-sm font-semibold shadow-[0_4px_20px_rgba(30,58,138,.07)] transition hover:-translate-y-0.5 hover:shadow-md"
          >
            <span className="grid size-10 shrink-0 place-items-center rounded-lg bg-blue-50 text-navy">
              <I n={icon} />
            </span>
            {label}
          </button>
        ))}
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="lg:col-span-2">
          <div className="mb-4 flex items-center justify-between">
            <h2 className="text-xl font-semibold">
              {user.role === "LECTURER" ? "Lịch giảng dạy cá nhân (LEC-01)" : "Lịch học cá nhân của bạn (STU-01)"}
            </h2>
            <Btn v="g" className="!h-8 !text-xs" onClick={() => go("schedule")}>
              Xem cả tuần
            </Btn>
          </div>
          {sessions.length === 0 ? (
            <Empty t="Chưa có lịch trong học kỳ này" d="Dữ liệu thời khóa biểu sẽ tự động hiển thị sau khi Phòng Đào tạo phân bổ." />
          ) : (
            <div className="space-y-3">
              {sessions.slice(0, 5).map((s) => (
                <div
                  key={s.id}
                  className={`flex flex-col gap-1 rounded-xl border-l-4 p-3 sm:flex-row sm:items-center sm:justify-between ${
                    s.weekday === todayWd ? "border-amber bg-amber-50/60" : "border-brand bg-blue-50/50"
                  }`}
                >
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <b className="text-navy">
                        {s.course_name} <span className="text-xs font-normal text-mute">({s.class_code})</span>
                      </b>
                      {s.weekday === todayWd && <Chip t="y">Hôm nay</Chip>}
                    </div>
                    <p className="text-xs text-mute">
                      {s.weekday_label} · {s.shift_label} ({s.time_range}) · GV: {s.lecturer}
                    </p>
                  </div>
                  <div className="mt-1 sm:mt-0">
                    {s.room_code ? (
                      <Chip t="g">
                        <I n="pin" s={13} />
                        {s.room_code} · {s.building}
                      </Chip>
                    ) : (
                      <Chip t="y">Chờ xếp phòng</Chip>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <div className="space-y-6">
          <Card className="space-y-3">
            <div className="flex items-center justify-between">
              <h2 className="text-lg font-semibold">Thông báo mới</h2>
              <Btn v="g" className="!h-8 !px-2 !text-xs" onClick={() => go("notif")}>
                Tất cả
              </Btn>
            </div>
            {notifications.length === 0 ? (
              <Empty t="Chưa có thông báo" d="Mọi biến động phòng học và kết quả duyệt sẽ hiện tại đây." />
            ) : (
              notifications.slice(0, 4).map((n) => (
                <div key={n.id} className={`rounded-xl p-3 text-xs ${n.is_unread ? "border border-brand/20 bg-blue-50" : "bg-soft/60"}`}>
                  <div className="flex items-center justify-between gap-2">
                    <Chip t={n.tone}>{n.category}</Chip>
                    {n.is_unread && <span className="size-2 rounded-full bg-brand" />}
                  </div>
                  <p className="mt-1.5 text-ink">{n.message}</p>
                </div>
              ))
            )}
          </Card>

          <Card className="space-y-3">
            <div className="flex items-center gap-2">
              <span className="grid size-8 place-items-center rounded-lg bg-blue-50 text-navy">
                <I n="search" s={16} />
              </span>
              <h2 className="text-lg font-semibold">Tìm nhanh phòng trống</h2>
            </div>
            <div className="space-y-2.5">
              {user.role === "LECTURER" ? (
                <select className={inp} value={quickWeekday} onChange={(e) => setQuickWeekday(Number(e.target.value))}>
                  {DAYS.map((d) => (
                    <option key={d.v} value={d.v}>
                      {d.l}
                    </option>
                  ))}
                </select>
              ) : (
                <input
                  type="date"
                  min={today}
                  className={inp}
                  value={quickDate}
                  onChange={(e) => {
                    if (e.target.value) setQuickDate(e.target.value);
                  }}
                />
              )}
              <select className={inp} value={quickShift} onChange={(e) => setQuickShift(Number(e.target.value))}>
                <option value={1}>Ca 1 (07:00 – 09:30)</option>
                <option value={2}>Ca 2 (09:45 – 12:00)</option>
                <option value={3}>Ca 3 (13:00 – 15:30)</option>
                <option value={4}>Ca 4 (15:45 – 18:00)</option>
                <option value={5}>Ca 5 (18:15 – 20:15)</option>
                <option value={6}>Ca 6 (20:20 – 21:50)</option>
              </select>
              <Btn
                className="w-full"
                onClick={() =>
                  onQuickSearch({
                    useDate: quickDate,
                    weekday: user.role === "LECTURER" ? quickWeekday : isoWeekday(quickDate),
                    shift: quickShift,
                  })
                }
              >
                <I n="search" s={16} />
                Tìm phòng ngay
              </Btn>
            </div>
          </Card>
        </div>
      </div>
    </div>
  );
}

/* ==================== 3. THỜI KHÓA BIỂU RESPONSIVE 375PX (STU-01, LEC-01) ==================== */
function ScheduleView({
  online,
  user,
  initialSessions,
}: {
  online: boolean;
  user: AuthUser;
  initialSessions: EnrichedSession[];
}) {
  const [mode, setMode] = useState<"week" | "list">("week");
  const [searchCode, setSearchCode] = useState(user.student_code || "");
  const [displayed, setDisplayed] = useState<EnrichedSession[]>(initialSessions);
  const [studentMeta, setStudentMeta] = useState<string>(
    user.role === "STUDENT" ? `${user.full_name} (MSSV: ${user.student_code || "Chưa cập nhật"})` : user.full_name,
  );

  useEffect(() => {
    setDisplayed(initialSessions);
  }, [initialSessions]);

  const handleLookup = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!online || !searchCode.trim()) {
      setDisplayed(initialSessions);
      return;
    }
    try {
      const data = await apiFetch<{
        student: { student_code: string; student_name: string; administrative_class?: string } | null;
        sessions: EnrichedSession[];
      }>(`/api/lookup/timetable?q=${encodeURIComponent(searchCode.trim())}`);
      setDisplayed(data.sessions);
      if (data.student) {
        setStudentMeta(`${data.student.student_name} · MSSV ${data.student.student_code} (${data.student.administrative_class || ""})`);
      } else {
        setStudentMeta(`Kết quả lọc theo từ khóa "${searchCode.trim()}"`);
      }
    } catch {
      setStudentMeta("Không thể tải lịch học. Vui lòng thử lại.");
      setDisplayed([]);
    }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold sm:text-[28px]">Thời khóa biểu</h1>
          <p className="text-xs text-mute">{studentMeta}</p>
        </div>
        <div className="flex rounded-xl bg-white p-1 shadow-sm">
          <button
            onClick={() => setMode("week")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${mode === "week" ? "bg-navy text-white" : "text-mute"}`}
          >
            Theo Thứ
          </button>
          <button
            onClick={() => setMode("list")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold ${mode === "list" ? "bg-navy text-white" : "text-mute"}`}
          >
            Danh sách
          </button>
        </div>
      </div>

      {/* Thanh tra cứu theo MSSV / Mã lớp / Tên môn / Giảng viên */}
      <Card className="!p-4 space-y-3">
        <form onSubmit={handleLookup} className="flex flex-col gap-2 sm:flex-row">
          <input
            className={`${inp} flex-1`}
            value={searchCode}
            onChange={(e) => setSearchCode(e.target.value)}
            placeholder="Nhập MSSV (VD: 21021234, SV001), mã lớp hoặc tên giảng viên để tra cứu..."
          />
          <div className="flex gap-2">
            <Btn type="submit" className="flex-1 sm:flex-none">
              <I n="search" s={16} />
              Tra cứu TKB
            </Btn>
            <Btn
              v="s"
              onClick={() => {
                setSearchCode(user.student_code || "");
                setDisplayed(initialSessions);
                setStudentMeta(
                  user.role === "STUDENT"
                    ? `${user.full_name} (MSSV: ${user.student_code || "Chưa cập nhật"})`
                    : user.full_name,
                );
              }}
            >
              Lịch của tôi
            </Btn>
          </div>
        </form>
        {displayed.length > 0 && (
          <div className="flex flex-wrap gap-2 text-xs">
            <Chip t="b">Tổng: {displayed.length} buổi</Chip>
            <Chip t="g">Đã có phòng: {displayed.filter((s) => s.room_code).length}</Chip>
            <Chip t="y">Chờ xếp phòng: {displayed.filter((s) => !s.room_code).length}</Chip>
          </div>
        )}
      </Card>

      {displayed.length === 0 ? (
        <Card>
          <Empty t="Không tìm thấy buổi học phù hợp" d="Kiểm tra lại MSSV hoặc từ khóa tìm kiếm." />
        </Card>
      ) : mode === "week" ? (
        /* Thiết kế grid 1 cột trên di động 375px (không cuộn ngang, chuẩn DoD 7.1) và 6 cột trên màn hình lớn */
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
          {DAYS.map((d) => {
            const dayItems = displayed.filter((s) => s.weekday === d.v);
            const isToday = isoWeekday(localToday()) === d.v;
            return (
              <Card key={d.v} className={`!p-3.5 space-y-2.5 ${isToday ? "ring-2 ring-brand/40" : ""}`}>
                <div
                  className={`flex items-center justify-between rounded-lg px-2.5 py-1.5 text-xs font-bold ${
                    isToday ? "bg-navy text-white" : "bg-soft text-navy"
                  }`}
                >
                  <span>{d.l}{isToday ? " · Nay" : ""}</span>
                  <span className={`rounded-full px-1.5 py-0.5 text-[10px] ${isToday ? "bg-white/20 text-white" : "bg-white text-mute"}`}>
                    {dayItems.length}
                  </span>
                </div>
                {dayItems.length === 0 ? (
                  <p className="py-4 text-center text-xs text-mute">Không có lịch</p>
                ) : (
                  dayItems.map((s) => (
                    <div key={s.id} className="rounded-xl border-l-4 border-brand bg-blue-50/70 p-2.5 text-xs space-y-1">
                      <b className="block text-navy">{s.course_name}</b>
                      <span className="block font-medium text-ink">
                        {s.shift_label} ({s.time_range})
                      </span>
                      <span className="block text-mute">
                        Mã: {s.class_code} · {s.lecturer}
                      </span>
                      <span className="inline-block rounded bg-white px-2 py-0.5 font-bold text-green-800">
                        {s.room_code ? `${s.room_code} (${s.building})` : "Chờ xếp phòng"}
                      </span>
                    </div>
                  ))
                )}
              </Card>
            );
          })}
        </div>
      ) : (
        <Card className="space-y-3 !p-4">
          {displayed.map((s) => (
            <div key={s.id} className="flex flex-col justify-between gap-2 rounded-xl border border-slate-100 p-3.5 sm:flex-row sm:items-center">
              <div>
                <b className="text-navy">
                  {s.course_name} · {s.class_code}
                </b>
                <p className="text-xs text-mute">
                  {s.weekday_label} · {s.shift_label} ({s.time_range}) · Giảng viên: {s.lecturer}
                </p>
              </div>
              <Chip t={s.room_code ? "g" : "y"}>
                {s.room_code ? `Phòng ${s.room_code} · ${s.building}` : "Chờ xếp phòng"}
              </Chip>
            </div>
          ))}
        </Card>
      )}
    </div>
  );
}

/* ==================== 4. TRA CỨU PHÒNG HỌC ĐANG TRỐNG (STU-02, LEC-02) ==================== */
function SearchRoomsView({
  online,
  userRole,
  initialFilter,
  onPickRoom,
}: {
  online: boolean;
  userRole: Role;
  initialFilter: { useDate: string; weekday: number; shift: number } | null;
  onPickRoom: (r: RoomItem, mode: "detail" | "book") => void;
}) {
  const today = localToday();
  const useSpecificDate = userRole !== "LECTURER";
  const [useDate, setUseDate] = useState(initialFilter?.useDate || today);
  const [weekday, setWeekday] = useState(initialFilter?.weekday || isoWeekday(today));
  const lookupWeekday = useSpecificDate ? isoWeekday(useDate) : weekday;
  const [shift, setShift] = useState(initialFilter?.shift || 1);

  useEffect(() => {
    if (!initialFilter) return;
    setUseDate(initialFilter.useDate);
    setWeekday(initialFilter.weekday);
    setShift(initialFilter.shift);
  }, [initialFilter]);
  const [building, setBuilding] = useState("Tất cả");
  const [minCap, setMinCap] = useState(10);
  const [roomType, setRoomType] = useState("Tất cả");
  const [onlyFree, setOnlyFree] = useState(false);
  const [q, setQ] = useState("");
  const [rooms, setRooms] = useState<RoomItem[]>([]);
  const [searchState, setSearchState] = useState<"loading" | "ready" | "error">("loading");
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    if (!online) return;
    const controller = new AbortController();
    setSearchState("loading");
    const params = new URLSearchParams({
      weekday: String(lookupWeekday),
      shift: String(shift),
      min_capacity: String(minCap || 1),
      only_free: String(onlyFree),
    });
    if (useSpecificDate) params.set("use_date", useDate);
    if (building !== "Tất cả") params.set("building", building);
    if (roomType !== "Tất cả") params.set("room_type", roomType);
    if (q.trim()) params.set("q", q.trim());

    apiFetch<{ rooms: RoomItem[] }>(`/api/lookup/available-rooms?${params}`, { signal: controller.signal })
      .then((data) => {
        if (controller.signal.aborted) return;
        setRooms(data.rooms);
        setSearchState("ready");
      })
      .catch(() => {
        if (!controller.signal.aborted) setSearchState("error");
      });
    return () => controller.abort();
  }, [online, lookupWeekday, useSpecificDate, useDate, shift, building, minCap, roomType, onlyFree, q, retry]);

  const filtered = online ? rooms : [];

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold sm:text-[28px]">Tra cứu phòng học còn trống</h1>
        <p className="text-xs text-mute">
          {userRole === "STUDENT"
            ? "Tra cứu phòng không có lớp hoặc đơn đặt trong ngày cần sử dụng (STU-02)"
            : "Tra cứu phòng trống theo Thứ & Ca để dạy bù hoặc gửi đơn xin đổi phòng (LEC-02)"}
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-[270px_1fr]">
        <Card className="space-y-3.5 self-start !p-5">
          <h2 className="font-semibold">Bộ lọc thông minh</h2>
          {useSpecificDate ? (
            <Field label="Ngày cần sử dụng">
              <input
                type="date"
                min={today}
                className={inp}
                value={useDate}
                onChange={(e) => {
                  if (e.target.value) setUseDate(e.target.value);
                }}
              />
            </Field>
          ) : (
            <Field label="Thứ trong tuần">
              <select className={inp} value={weekday} onChange={(e) => setWeekday(Number(e.target.value))}>
                {DAYS.map((d) => (
                  <option key={d.v} value={d.v}>
                    {d.l}
                  </option>
                ))}
              </select>
            </Field>
          )}
          <Field label="Ca học kiểm tra">
            <select className={inp} value={shift} onChange={(e) => setShift(Number(e.target.value))}>
              <option value={1}>Ca 1 (07:00 – 09:30)</option>
              <option value={2}>Ca 2 (09:45 – 12:00)</option>
              <option value={3}>Ca 3 (13:00 – 15:30)</option>
              <option value={4}>Ca 4 (15:45 – 18:00)</option>
              <option value={5}>Ca 5 (18:15 – 20:15)</option>
              <option value={6}>Ca 6 (20:20 – 21:50)</option>
            </select>
          </Field>
          <Field label="Tòa nhà">
            <select className={inp} value={building} onChange={(e) => setBuilding(e.target.value)}>
              {["Tất cả", "Tòa A1", "Tòa A2", "Tòa B1", "Tòa B2", "Tòa C3", "Thư viện"].map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Loại phòng">
            <select className={inp} value={roomType} onChange={(e) => setRoomType(e.target.value)}>
              <option value="Tất cả">Tất cả</option>
              <option value="classroom">Lý thuyết tiêu chuẩn</option>
              <option value="lab">Phòng Lab máy tính</option>
              <option value="hall">Giảng đường</option>
              <option value="group">Phòng học nhóm</option>
            </select>
          </Field>
          <Field label="Sức chứa tối thiểu">
            <input type="number" className={inp} value={minCap} onChange={(e) => setMinCap(Number(e.target.value))} />
          </Field>
          <label className="flex items-center gap-2 pt-1 text-sm font-medium text-navy">
            <input type="checkbox" checked={onlyFree} onChange={(e) => setOnlyFree(e.target.checked)} className="size-4 accent-navy" />
            Chỉ hiện phòng đang trống
          </label>
        </Card>

        <div className="space-y-4">
          <input className={inp} placeholder="Tìm nhanh theo mã phòng hoặc tòa nhà (VD: A2-305, C3)…" value={q} onChange={(e) => setQ(e.target.value)} />
          {online && searchState === "loading" ? (
            <p role="status">Đang tra cứu phòng…</p>
          ) : online && searchState === "error" ? (
            <Card><p role="alert">Không tải được danh sách phòng.</p>
              <Btn v="s" onClick={() => setRetry(retry + 1)}>Thử lại</Btn>
            </Card>
          ) : filtered.length === 0 ? (
            <Card>
              <Empty t="Không tìm thấy phòng phù hợp" d="Hãy thử chọn ca học khác hoặc giảm điều kiện lọc." />
            </Card>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {filtered.map((r) => {
                const free = r.is_available !== false;
                return (
                  <Card key={r.id} className="overflow-hidden !p-0 transition hover:shadow-lg">
                    <div className="relative">
                      <Photo src={roomImageByType(r.room_type)} c="aspect-video w-full" />
                      <span className="absolute left-3 top-3">
                        <Chip t={free ? "g" : "r"}>
                          {free ? "Đang trống" : `Bận (${r.occupying_class || r.occupying_booking || "Có lịch/đơn đặt"})`}
                        </Chip>
                      </span>
                    </div>
                    <div className="space-y-2 p-4">
                      <div className="flex items-center justify-between">
                        <h3 className="font-bold text-navy">{r.room_code}</h3>
                        <span className="text-xs font-medium text-mute">{r.capacity} chỗ</span>
                      </div>
                      <p className="text-xs text-mute">
                        {r.building} {r.floor ? `· Tầng ${r.floor}` : ""} · {roomTypeLabel(r.room_type)}
                      </p>
                      <p className="truncate text-xs text-mute">{r.equipment || "Tiêu chuẩn"}</p>
                      <div className="flex gap-2 pt-2">
                        <Btn v="s" className="flex-1 !h-9 !text-xs" onClick={() => onPickRoom(r, "detail")}>
                          Chi tiết ca
                        </Btn>
                        <Btn
                          className="flex-1 !h-9 !text-xs"
                          disabled={!free}
                          onClick={() => onPickRoom(r, "book")}
                        >
                          {userRole === "LECTURER" ? "Đổi / Đặt" : "Đặt phòng"}
                        </Btn>
                      </div>
                    </div>
                  </Card>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function RoomDetailView({
  room,
  userRole,
  onBack,
  onBook,
}: {
  room: RoomItem;
  userRole: Role;
  onBack: () => void;
  onBook: () => void;
}) {
  const busy = room.busy_shifts || [];
  const availabilityDay = room.availability_date
    ? new Date(`${room.availability_date}T00:00:00`).toLocaleDateString("vi-VN")
    : "theo thứ đã chọn";
  return (
    <div className="space-y-5">
      <Btn v="g" onClick={onBack}>
        ← Quay lại danh sách phòng
      </Btn>
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Photo src={roomImageByType(room.room_type)} c="aspect-video w-full rounded-2xl" />
        </div>
        <Card className="space-y-3 self-start">
          <Chip t={room.is_available !== false ? "g" : "r"}>
            {room.is_available !== false ? "Đang còn trống" : "Đã có lịch hoặc đơn đặt"}
          </Chip>
          <h1 className="text-2xl font-bold text-navy">Phòng {room.room_code}</h1>
          <p className="text-sm text-mute">
            {room.building} {room.floor ? `· Tầng ${room.floor}` : ""} · Sức chứa <b>{room.capacity} chỗ</b>
          </p>
          <p className="text-sm text-mute">Phân loại: {roomTypeLabel(room.room_type)}</p>
          <div className="flex flex-wrap gap-1.5">
            {(room.equipment || "Máy chiếu, Điều hòa, Wi-Fi")
              .split(",")
              .filter(Boolean)
              .map((eq) => (
                <Chip key={eq} t="b">
                  {eq.trim()}
                </Chip>
              ))}
          </div>
          <Btn className="w-full" disabled={room.is_available === false} onClick={onBook}>
            {userRole === "LECTURER" ? "Xin đổi / Đặt phòng này" : "Đặt phòng này"}
          </Btn>
        </Card>
      </div>
      <Card>
        <h2 className="mb-3 text-lg font-semibold">
          Trạng thái sử dụng theo 6 ca tiêu chuẩn · {availabilityDay}
        </h2>
        <div className="grid grid-cols-3 gap-2 sm:grid-cols-6">
          {[1, 2, 3, 4, 5, 6].map((c) => (
            <div
              key={c}
              className={`rounded-xl py-3 text-center text-xs font-semibold ${
                busy.includes(c) ? "bg-red-100 text-red-800" : "bg-green-100 text-green-800"
              }`}
            >
              Ca {c}
              <span className="block font-normal">{busy.includes(c) ? "Đã có lớp" : "Trống"}</span>
            </div>
          ))}
        </div>
      </Card>
    </div>
  );
}

/* ==================== 5. ĐƠN XIN ĐỔI PHÒNG (LEC-03) / ĐẶT PHÒNG NHÓM ==================== */
function ActionFormView({
  online,
  user,
  sessions,
  rooms,
  preselectedRoom,
  onDone,
  showToast,
}: {
  online: boolean;
  user: AuthUser;
  sessions: EnrichedSession[];
  rooms: RoomItem[];
  preselectedRoom: RoomItem | null;
  onDone: () => void;
  showToast: (m: string) => void;
}) {
  // Chế độ Giảng viên: có cả Xin đổi phòng dạy (LEC-03) và Đặt phòng dạy bù / họp
  const [lecturerMode, setLecturerMode] = useState<"change" | "book">("change");
  const [sessionId, setSessionId] = useState<string>(sessions[0] ? String(sessions[0].id) : "");
  const [targetRoomId, setTargetRoomId] = useState<string>(preselectedRoom ? String(preselectedRoom.id) : "");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");

  // Chế độ Sinh viên: Đặt phòng học nhóm / thảo luận
  const today = localToday();
  const [useDate, setUseDate] = useState(preselectedRoom?.availability_date || today);
  const [shiftLabel, setShiftLabel] = useState(
    preselectedRoom?.availability_shift
      ? BOOKING_SHIFTS[preselectedRoom.availability_shift]
      : BOOKING_SHIFTS[3],
  );
  const [count, setCount] = useState("8");

  const chosenSession = sessions.find((s) => String(s.id) === sessionId) || sessions[0];
  const suitableRooms = chosenSession
    ? rooms.filter((r) => r.capacity >= chosenSession.student_count && r.id !== chosenSession.room_id)
    : rooms;
  const bookingRoom = rooms.find((r) => r.id === Number(targetRoomId)) || rooms[0];

  const submitLecturerChange = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    if (!sessionId || !targetRoomId || reason.trim().length < 5) {
      setErr("Vui lòng chọn buổi dạy, phòng đề nghị và nhập lý do tối thiểu 5 ký tự.");
      return;
    }
    if (!online) {
      showToast("Chưa kết nối máy chủ. Chưa gửi được yêu cầu.");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/change-requests", {
        method: "POST",
        body: JSON.stringify({
          session_id: Number(sessionId),
          requested_room_id: Number(targetRoomId),
          reason: reason.trim(),
        }),
      });
      showToast("Đã gửi đơn xin đổi phòng thành công, chờ Phòng Đào tạo duyệt!");
      onDone();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Gửi đơn thất bại");
    } finally {
      setBusy(false);
    }
  };

  const submitStudentBooking = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr("");
    const rId = Number(targetRoomId) || rooms[0]?.id;
    const attendeeCount = Number(count);
    if (!rId || reason.trim().length < 10) {
      setErr("Vui lòng chọn phòng và nhập mục đích học nhóm tối thiểu 10 ký tự.");
      return;
    }
    if (!Number.isInteger(attendeeCount) || attendeeCount < 1) {
      setErr("Số thành viên phải là số nguyên lớn hơn 0.");
      return;
    }
    if (bookingRoom && attendeeCount > bookingRoom.capacity) {
      setErr(`Phòng ${bookingRoom.room_code} chỉ nhận tối đa ${bookingRoom.capacity} người.`);
      return;
    }
    if (!online) {
      showToast("Chưa kết nối máy chủ. Chưa gửi được yêu cầu.");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/bookings", {
        method: "POST",
        body: JSON.stringify({
          room_id: rId,
          use_date: useDate,
          shift_label: shiftLabel,
          attendee_count: Number(count),
          purpose: reason.trim(),
        }),
      });
      showToast(
        user.role === "LECTURER"
          ? "Đã gửi yêu cầu đặt phòng dạy bù / họp, chờ xét duyệt!"
          : "Đã gửi yêu cầu đặt phòng học nhóm, chờ xét duyệt!",
      );
      onDone();
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : "Không thể đặt phòng");
    } finally {
      setBusy(false);
    }
  };

  const modeTabs = user.role === "LECTURER" && (
    <div className="flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm w-fit">
      <button
        type="button"
        onClick={() => { setLecturerMode("change"); setErr(""); }}
        className={`rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
          lecturerMode === "change" ? "bg-navy text-white" : "text-mute hover:bg-soft"
        }`}
      >
        Xin đổi phòng dạy
      </button>
      <button
        type="button"
        onClick={() => { setLecturerMode("book"); setErr(""); }}
        className={`rounded-lg px-3.5 py-2 text-xs font-semibold transition ${
          lecturerMode === "book" ? "bg-navy text-white" : "text-mute hover:bg-soft"
        }`}
      >
        Đặt phòng dạy bù / họp
      </button>
    </div>
  );

  if (user.role === "LECTURER" && lecturerMode === "change") {
    const requestedRoom = suitableRooms.find((r) => String(r.id) === targetRoomId) || null;
    const progress = [
      Boolean(chosenSession),
      Boolean(requestedRoom),
      reason.trim().length >= 5,
    ];
    return (
      <div className="space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-2xl font-bold sm:text-[28px]">Gửi đơn xin đổi phòng dạy trực tuyến (LEC-03)</h1>
            <p className="text-xs text-mute">Hệ thống tự động gợi ý các phòng đủ sức chứa cho lớp học phần của bạn</p>
          </div>
          {modeTabs}
        </div>
        <div className="flex gap-2">
          {["1. Chọn buổi dạy", "2. Chọn phòng mới", "3. Nêu lý do & Gửi"].map((label, idx) => (
            <div key={label} className="flex flex-1 flex-col gap-1">
              <i className={`h-1.5 rounded-full transition ${progress[idx] ? "bg-navy" : "bg-slate-200"}`} />
              <span className={`text-xs ${progress[idx] ? "font-semibold text-navy" : "text-mute"}`}>{label}</span>
            </div>
          ))}
        </div>
        <div className="grid gap-6 lg:grid-cols-3">
          <Card className="space-y-4 lg:col-span-2">
            <form onSubmit={submitLecturerChange} className="space-y-4">
              <Field label="Chọn lớp / buổi giảng dạy cần đổi phòng">
                <select className={inp} value={sessionId} onChange={(e) => setSessionId(e.target.value)}>
                  {sessions.length === 0 && <option value="">— Chưa có buổi giảng dạy —</option>}
                  {sessions.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.class_code} · {s.course_name} ({s.student_count} SV) — {s.weekday_label} {s.shift_label} [Hiện tại:{" "}
                      {s.room_code || "Chưa gán"}]
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Phòng mới mong muốn (Đã lọc phòng đủ sức chứa)">
                <select className={inp} value={targetRoomId} onChange={(e) => setTargetRoomId(e.target.value)}>
                  <option value="">— Chọn phòng đề nghị —</option>
                  {suitableRooms.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.room_code} ({r.building}) · {r.capacity} chỗ · {roomTypeLabel(r.room_type)}
                    </option>
                  ))}
                </select>
              </Field>
              <Field label="Lý do xin đổi phòng (Thiết bị hỏng, sĩ số tăng, sự cố kỹ thuật...)">
                <textarea
                  rows={4}
                  className={`${inp} h-auto py-2`}
                  value={reason}
                  onChange={(e) => setReason(e.target.value)}
                  placeholder="VD: Máy chiếu phòng hiện tại bị mờ, xin chuyển sang phòng có máy chiếu rõ hơn..."
                />
              </Field>
              {err && <p className="rounded-lg bg-red-50 p-2.5 text-xs font-semibold text-red-600">{err}</p>}
              <Btn type="submit" loading={busy} disabled={!sessions.length}>
                Gửi đơn lên Phòng Đào tạo
              </Btn>
            </form>
          </Card>

          <Card className="space-y-3 self-start">
            <Photo src={roomImageByType(requestedRoom?.room_type || chosenSession?.room_type)} c="aspect-video w-full rounded-xl" />
            <div>
              <h3 className="font-bold text-navy">
                {requestedRoom ? `Phòng đề nghị: ${requestedRoom.room_code}` : "Tóm tắt đơn xin đổi phòng"}
              </h3>
              <p className="mt-0.5 flex items-center gap-1.5 text-xs text-mute">
                <I n="pin" s={14} />
                {requestedRoom ? `${requestedRoom.building}${requestedRoom.floor ? ` · Tầng ${requestedRoom.floor}` : ""}` : "Chọn phòng mới để xem chi tiết"}
              </p>
            </div>
            <dl className="space-y-2 border-t border-slate-100 pt-3 text-xs">
              <div className="flex justify-between gap-2">
                <dt className="text-mute">Lớp học phần</dt>
                <dd className="font-semibold text-right">{chosenSession ? chosenSession.class_code : "—"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-mute">Lịch dạy</dt>
                <dd className="font-semibold text-right">
                  {chosenSession ? `${chosenSession.weekday_label} · ${chosenSession.shift_label}` : "—"}
                </dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-mute">Sĩ số lớp</dt>
                <dd className="font-semibold">{chosenSession ? `${chosenSession.student_count} SV` : "—"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-mute">Phòng hiện tại</dt>
                <dd className="font-semibold">{chosenSession?.room_code || "Chưa gán"}</dd>
              </div>
              <div className="flex justify-between gap-2">
                <dt className="text-mute">Sức chứa mới</dt>
                <dd className="font-semibold text-green-700">
                  {requestedRoom ? `${requestedRoom.capacity} chỗ` : "—"}
                </dd>
              </div>
            </dl>
            {requestedRoom?.equipment && (
              <div className="flex flex-wrap gap-1.5 border-t border-slate-100 pt-3">
                {requestedRoom.equipment.split(",").filter(Boolean).map((eq) => (
                  <Chip key={eq} t="b">{eq.trim()}</Chip>
                ))}
              </div>
            )}
          </Card>
        </div>
      </div>
    );
  }

  const bookingProgress = [
    Boolean(bookingRoom),
    Boolean(useDate && shiftLabel),
    Number(count) >= 1 && (!bookingRoom || Number(count) <= bookingRoom.capacity),
    reason.trim().length >= 10,
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold sm:text-[28px]">
            {user.role === "LECTURER" ? "Đặt phòng dạy bù / Họp bộ môn" : "Đặt phòng tự học / Thảo luận nhóm"}
          </h1>
          <p className="text-xs text-mute">
            {user.role === "LECTURER"
              ? "Đăng ký phòng trống cho buổi dạy bù, hướng dẫn đồ án hoặc họp chuyên môn"
              : "Gửi đề xuất đặt phòng học nhóm hoặc phòng đọc thư viện"}
          </p>
        </div>
        {modeTabs}
      </div>
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {["1. Chọn phòng", "2. Ngày & Ca", "3. Số người", "4. Mục đích & Gửi"].map((label, idx) => (
          <div key={label} className="flex flex-col gap-1">
            <i className={`h-1.5 rounded-full transition ${bookingProgress[idx] ? "bg-navy" : "bg-slate-200"}`} />
            <span className={`text-xs ${bookingProgress[idx] ? "font-semibold text-navy" : "text-mute"}`}>{label}</span>
          </div>
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-3">
        <Card className="space-y-4 lg:col-span-2">
          <form onSubmit={submitStudentBooking} className="space-y-4">
            <Field label="Chọn phòng học">
              <select
                className={inp}
                value={targetRoomId || (rooms[0]?.id ? String(rooms[0].id) : "")}
                onChange={(e) => setTargetRoomId(e.target.value)}
              >
                {rooms.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.room_code} ({r.building}) · Tối đa {r.capacity} chỗ
                  </option>
                ))}
              </select>
            </Field>
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Ngày sử dụng">
                <input type="date" required min={today} className={inp} value={useDate} onChange={(e) => setUseDate(e.target.value)} />
              </Field>
              <Field label="Ca đăng ký">
                <select className={inp} value={shiftLabel} onChange={(e) => setShiftLabel(e.target.value)}>
                  <option>Ca 1 · 07:00</option>
                  <option>Ca 2 · 09:45</option>
                  <option>Ca 3 · 13:00</option>
                  <option>Ca 4 · 15:45</option>
                  <option>Ca 5 · 18:15</option>
                  <option>Ca 6 · 20:20</option>
                </select>
              </Field>
              <Field label="Số thành viên">
                <input
                  type="number"
                  required
                  min={1}
                  max={bookingRoom?.capacity}
                  className={inp}
                  value={count}
                  onChange={(e) => setCount(e.target.value)}
                />
                {bookingRoom && <span className="text-xs text-mute">Tối đa {bookingRoom.capacity} người cho phòng này.</span>}
              </Field>
            </div>
            <Field
              label={
                user.role === "LECTURER"
                  ? "Mục đích dạy bù / họp chuyên môn (ít nhất 10 ký tự)"
                  : "Mục đích học tập / họp nhóm (ít nhất 10 ký tự)"
              }
            >
              <textarea
                rows={3}
                className={`${inp} h-auto py-2`}
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                placeholder={
                  user.role === "LECTURER"
                    ? "VD: Dạy bù môn Cơ sở dữ liệu lớp INT2211-02"
                    : "VD: Thảo luận nhóm đồ án môn Cơ sở dữ liệu"
                }
              />
            </Field>
            {err && <p className="rounded-lg bg-red-50 p-2.5 text-xs font-semibold text-red-600">{err}</p>}
            <Btn type="submit" loading={busy}>
              Gửi yêu cầu đặt phòng
            </Btn>
          </form>
        </Card>

        <Card className="space-y-3 self-start">
          <Photo src={roomImageByType(bookingRoom?.room_type)} c="aspect-video w-full rounded-xl" />
          <div>
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-bold text-navy">{bookingRoom ? bookingRoom.room_code : "Chưa chọn phòng"}</h3>
              {bookingRoom && <Chip t="b">{roomTypeLabel(bookingRoom.room_type)}</Chip>}
            </div>
            <p className="mt-0.5 flex items-center gap-1.5 text-xs text-mute">
              <I n="pin" s={14} />
              {bookingRoom ? `${bookingRoom.building}${bookingRoom.floor ? ` · Tầng ${bookingRoom.floor}` : ""}` : "—"}
            </p>
          </div>
          <dl className="space-y-2 border-t border-slate-100 pt-3 text-xs">
            <div className="flex justify-between gap-2">
              <dt className="text-mute">Ngày sử dụng</dt>
              <dd className="font-semibold">{useDate || "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-mute">Ca học</dt>
              <dd className="font-semibold">{shiftLabel || "—"}</dd>
            </div>
            <div className="flex justify-between gap-2">
              <dt className="text-mute">Số thành viên</dt>
              <dd className="font-semibold">
                {count || "—"} {bookingRoom ? `/ ${bookingRoom.capacity} chỗ` : ""}
              </dd>
            </div>
          </dl>
          {bookingRoom?.equipment && (
            <div className="flex flex-wrap gap-1.5 border-t border-slate-100 pt-3">
              {bookingRoom.equipment.split(",").filter(Boolean).map((eq) => (
                <Chip key={eq} t="g">{eq.trim()}</Chip>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

/* ==================== 6. LỊCH SỬ ĐƠN (LEC-04), THÔNG BÁO (STU-03) & BÁO SỰ CỐ ==================== */
function HistoryView({
  online,
  user,
  onCreateNew,
  showToast,
}: {
  online: boolean;
  user: AuthUser;
  onCreateNew: () => void;
  showToast: (m: string) => void;
}) {
  const [changeReqs, setChangeReqs] = useState<ChangeRequestItem[]>([]);
  const [bookings, setBookings] = useState<BookingItem[]>([]);
  const [filter, setFilter] = useState<"ALL" | "PENDING" | "APPROVED" | "OTHER">("ALL");

  const load = async () => {
    if (!online) return;
    try {
      const [cr, bk] = await Promise.all([
        apiFetch<ChangeRequestItem[]>("/api/change-requests"),
        apiFetch<BookingItem[]>("/api/bookings"),
      ]);
      setChangeReqs(cr);
      setBookings(bk);
    } catch {
      // Ignore
    }
  };

  useEffect(() => {
    load();
  }, [online]);

  const [cancellingId, setCancellingId] = useState<number | null>(null);

  const cancelBk = async (id: number) => {
    setCancellingId(id);
    try {
      await apiFetch(`/api/bookings/${id}/cancel`, { method: "POST" });
      await load();
      showToast("Đã hủy yêu cầu đặt phòng");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) await load();
      showToast(err instanceof Error ? err.message : "Không thể hủy yêu cầu");
    } finally {
      setCancellingId(null);
    }
  };

  const mapTone: Record<string, { t: string; l: string; border: string }> = {
    PENDING: { t: "y", l: "Chờ duyệt", border: "border-amber" },
    APPROVED: { t: "g", l: "Đã duyệt", border: "border-green-500" },
    REJECTED: { t: "r", l: "Bị từ chối", border: "border-red-500" },
    CANCELLED: { t: "x", l: "Đã hủy", border: "border-slate-300" },
  };

  const matchStatus = (st: string) => {
    if (filter === "ALL") return true;
    if (filter === "OTHER") return st === "REJECTED" || st === "CANCELLED";
    return st === filter;
  };

  const allStatuses = [
    ...(user.role === "LECTURER" ? changeReqs.map((r) => r.status) : []),
    ...bookings.map((b) => b.status),
  ];
  const filteredChanges = changeReqs.filter((r) => matchStatus(r.status));
  const filteredBookings = bookings.filter((b) => matchStatus(b.status));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold sm:text-[28px]">Theo dõi tiến độ đơn yêu cầu (LEC-04)</h1>
          <p className="text-xs text-mute">Xem trạng thái xử lý đơn đổi phòng và yêu cầu đặt phòng của bạn</p>
        </div>
        <Btn onClick={onCreateNew}>
          <I n="plus" s={16} />
          {user.role === "LECTURER" ? "Tạo đơn đổi phòng" : "Đặt phòng mới"}
        </Btn>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Tổng đơn</p>
          <p className="mt-1 text-2xl font-bold text-navy">{allStatuses.length}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Chờ duyệt</p>
          <p className="mt-1 text-2xl font-bold text-amber-600">{allStatuses.filter((s) => s === "PENDING").length}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Đã duyệt</p>
          <p className="mt-1 text-2xl font-bold text-green-700">{allStatuses.filter((s) => s === "APPROVED").length}</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Từ chối / Đã hủy</p>
          <p className="mt-1 text-2xl font-bold text-slate-600">
            {allStatuses.filter((s) => s === "REJECTED" || s === "CANCELLED").length}
          </p>
        </Card>
      </div>

      <div className="flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm w-fit">
        {([
          ["ALL", "Tất cả"],
          ["PENDING", "Chờ duyệt"],
          ["APPROVED", "Đã duyệt"],
          ["OTHER", "Từ chối / Đã hủy"],
        ] as const).map(([k, l]) => (
          <button
            key={k}
            onClick={() => setFilter(k)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              filter === k ? "bg-navy text-white" : "text-mute hover:bg-soft"
            }`}
          >
            {l}
          </button>
        ))}
      </div>

      {user.role === "LECTURER" && (
        <Card className="space-y-3">
          <h2 className="text-lg font-semibold">Đơn xin đổi phòng giảng dạy</h2>
          {filteredChanges.length === 0 ? (
            <Empty t="Không có đơn xin đổi phòng phù hợp" d="Các đơn của bạn sẽ cập nhật trạng thái trực tuyến tại đây." />
          ) : (
            <div className="space-y-2.5">
              {filteredChanges.map((r) => (
                <div
                  key={r.id}
                  className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border-l-4 bg-soft/50 p-3.5 ${mapTone[r.status]?.border || "border-slate-300"}`}
                >
                  <div>
                    <b className="text-navy">
                      {r.class_code} ({r.weekday_label} · {r.time_range})
                    </b>
                    <p className="text-xs text-mute">
                      Phòng {r.old_room_code} → <b>{r.requested_room_code}</b> · Lý do: {r.reason}
                    </p>
                    {r.reject_reason && (
                      <p className="mt-1 text-xs font-semibold text-red-600">Phản hồi từ Phòng Đào tạo: {r.reject_reason}</p>
                    )}
                  </div>
                  <Chip t={mapTone[r.status]?.t || "x"}>{mapTone[r.status]?.l || r.status}</Chip>
                </div>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card className="space-y-3">
        <h2 className="text-lg font-semibold">
          {user.role === "LECTURER" ? "Lịch sử đặt phòng dạy bù / họp" : "Lịch sử đặt phòng học nhóm"}
        </h2>
        {filteredBookings.length === 0 ? (
          <Empty t="Không có lượt đặt phòng phù hợp" d="Yêu cầu đặt phòng của bạn sẽ hiển thị tại đây." />
        ) : (
          <div className="space-y-2.5">
            {filteredBookings.map((b) => (
              <div
                key={b.id}
                className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border-l-4 bg-soft/50 p-3.5 ${mapTone[b.status]?.border || "border-slate-300"}`}
              >
                <div>
                  <b className="text-navy">{b.room_label}</b>
                  <p className="text-xs text-mute">
                    {b.use_date} · {b.shift_label} ({b.attendee_count} người) — {b.purpose}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <Chip t={mapTone[b.status]?.t || "x"}>{mapTone[b.status]?.l || b.status}</Chip>
                  {b.status === "PENDING" && (
                    <Btn v="g" className="!h-8 !px-3 !text-xs !text-red-600" loading={cancellingId === b.id} disabled={cancellingId !== null} onClick={() => cancelBk(b.id)}>
                      Hủy
                    </Btn>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function NotificationsView({
  online,
  notifications,
  onMarkAllRead,
}: {
  online: boolean;
  notifications: NotificationItem[];
  onMarkAllRead: () => void;
}) {
  const [filter, setFilter] = useState<"ALL" | "UNREAD" | "ROOM" | "REVIEW">("ALL");
  const unreadCount = notifications.filter((n) => n.is_unread).length;
  const visible = notifications.filter((n) => {
    if (filter === "UNREAD") return n.is_unread;
    if (filter === "ROOM") return n.category.includes("Đổi phòng") || n.category.includes("Xếp phòng");
    if (filter === "REVIEW") return n.category.includes("duyệt");
    return true;
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold sm:text-[28px]">Thông báo biến động phòng & Phê duyệt</h1>
          <p className="text-xs text-mute">
            {unreadCount > 0 ? `Bạn có ${unreadCount} thông báo chưa đọc` : "Bạn đã đọc tất cả thông báo"}
          </p>
        </div>
        {online && unreadCount > 0 && (
          <Btn v="s" className="!h-9 !text-xs" onClick={onMarkAllRead}>
            <I n="check" s={15} />
            Đánh dấu đã đọc hết
          </Btn>
        )}
      </div>

      <div className="flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm w-fit">
        {([
          ["ALL", `Tất cả (${notifications.length})`],
          ["UNREAD", `Chưa đọc (${unreadCount})`],
          ["ROOM", "Đổi / Xếp phòng"],
          ["REVIEW", "Kết quả duyệt"],
        ] as const).map(([k, l]) => (
          <button
            key={k}
            onClick={() => setFilter(k)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
              filter === k ? "bg-navy text-white" : "text-mute hover:bg-soft"
            }`}
          >
            {l}
          </button>
        ))}
      </div>

      <Card className="space-y-3">
        {visible.length === 0 ? (
          <Empty t="Không có thông báo" d="Chưa có thông báo nào phù hợp với bộ lọc hiện tại." />
        ) : (
          visible.map((n) => (
            <div
              key={n.id}
              className={`rounded-xl border-l-4 p-3.5 text-sm ${
                n.is_unread ? "border-brand bg-blue-50" : "border-slate-200 bg-soft/40"
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Chip t={n.tone}>{n.category}</Chip>
                  {n.is_unread && <span className="size-2 rounded-full bg-brand" />}
                </div>
                <span className="text-xs text-mute">{n.created_at}</span>
              </div>
              <p className="mt-1.5">{n.message}</p>
            </div>
          ))
        )}
      </Card>
    </div>
  );
}

function ProfileView({
  online,
  user,
  sessions,
  notifications,
  go,
  onUserUpdated,
  onLogout,
  showToast,
}: {
  online: boolean;
  user: AuthUser;
  sessions: EnrichedSession[];
  notifications: NotificationItem[];
  go: (p: string) => void;
  onUserUpdated: (u: AuthUser) => void;
  onLogout: () => void;
  showToast: (m: string) => void;
}) {
  const [fullName, setFullName] = useState(user.full_name);
  const [email, setEmail] = useState(user.email || "");
  const [department, setDepartment] = useState(user.department || "");
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileErr, setProfileErr] = useState("");

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [savingPassword, setSavingPassword] = useState(false);
  const [pwErr, setPwErr] = useState("");

  const [pendingCount, setPendingCount] = useState(0);
  const [issueCount, setIssueCount] = useState(0);

  useEffect(() => {
    setFullName(user.full_name);
    setEmail(user.email || "");
    setDepartment(user.department || "");
  }, [user]);

  useEffect(() => {
    if (!online) return;
    let active = true;
    Promise.all([
      apiFetch<ChangeRequestItem[]>("/api/change-requests").catch(() => []),
      apiFetch<BookingItem[]>("/api/bookings").catch(() => []),
      apiFetch<IssueItem[]>("/api/issues").catch(() => []),
    ]).then(([cr, bk, iss]) => {
      if (!active) return;
      const pending =
        (user.role === "LECTURER" ? cr.filter((x) => x.status === "PENDING").length : 0) +
        bk.filter((x) => x.status === "PENDING").length;
      setPendingCount(pending);
      setIssueCount(iss.length);
    });
    return () => {
      active = false;
    };
  }, [online, user.role]);

  const handleSaveProfile = async (e: React.FormEvent) => {
    e.preventDefault();
    setProfileErr("");
    if (!fullName.trim()) {
      setProfileErr("Họ và tên không được để trống.");
      return;
    }
    if (!online) {
      showToast("Chưa kết nối máy chủ. Chưa thể lưu hồ sơ.");
      return;
    }
    setSavingProfile(true);
    try {
      const updated = await apiFetch<AuthUser>("/api/auth/me", {
        method: "PUT",
        body: JSON.stringify({
          full_name: fullName.trim(),
          email: email.trim(),
          department: department.trim(),
        }),
      });
      onUserUpdated(updated);
      showToast("Đã cập nhật thông tin hồ sơ cá nhân");
    } catch (err) {
      setProfileErr(err instanceof Error ? err.message : "Không thể cập nhật hồ sơ");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setPwErr("");
    if (newPassword.length < 3) {
      setPwErr("Mật khẩu mới phải có ít nhất 3 ký tự.");
      return;
    }
    if (newPassword !== confirmPassword) {
      setPwErr("Xác nhận mật khẩu mới chưa khớp.");
      return;
    }
    if (!online) {
      showToast("Chưa kết nối máy chủ. Chưa thể đổi mật khẩu.");
      return;
    }
    setSavingPassword(true);
    try {
      await apiFetch("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmPassword("");
      showToast("Đã đổi mật khẩu thành công");
    } catch (err) {
      setPwErr(err instanceof Error ? err.message : "Đổi mật khẩu thất bại");
    } finally {
      setSavingPassword(false);
    }
  };

  const assignedCount = sessions.filter((s) => s.room_code).length;
  const unreadCount = notifications.filter((n) => n.is_unread).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold sm:text-[28px]">Hồ sơ tài khoản</h1>
          <p className="text-xs text-mute">
            Quản lý thông tin cá nhân, bảo mật tài khoản và theo dõi nhanh hoạt động của bạn
          </p>
        </div>
        <Btn v="s" className="!border-red-200 !text-red-600 hover:!bg-red-50" onClick={onLogout}>
          <I n="out" s={17} />
          Đăng xuất
        </Btn>
      </div>

      {/* Hero Profile Banner */}
      <div className="relative overflow-hidden rounded-2xl shadow-[0_4px_20px_rgba(30,58,138,.12)]">
        <Photo src={IMG.campus} c="absolute inset-0 size-full" />
        <div className="absolute inset-0 bg-gradient-to-r from-navy via-navy/90 to-brand/70" />
        <div className="relative flex flex-col gap-5 p-6 text-white sm:flex-row sm:items-center md:p-8">
          <div className="grid size-20 shrink-0 place-items-center rounded-2xl bg-amber text-2xl font-bold text-ink ring-4 ring-white/25">
            {getInitials(user.full_name)}
          </div>
          <div className="flex-1 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-2xl font-bold">{user.full_name}</h2>
              <span className="rounded-full bg-white/20 px-3 py-0.5 text-xs font-semibold backdrop-blur">
                {user.role === "LECTURER" ? "Giảng viên" : "Sinh viên"}
              </span>
              <span className="rounded-full bg-green-400/25 px-2.5 py-0.5 text-xs font-semibold text-green-100">
                ● Đang hoạt động
              </span>
            </div>
            <p className="text-sm text-blue-100">
              @{user.username}
              {user.student_code ? ` · MSSV: ${user.student_code}` : ""}
              {user.department ? ` · ${user.department}` : ""}
            </p>
            <p className="text-xs text-blue-100/90">
              {user.email ? `Email: ${user.email}` : "Chưa cập nhật email liên hệ"}
            </p>
          </div>
        </div>
      </div>

      {/* KPI tổng quan cá nhân */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">
            {user.role === "LECTURER" ? "Buổi giảng dạy" : "Buổi học / tuần"}
          </p>
          <p className="mt-1 text-2xl font-bold text-navy">{sessions.length}</p>
          <p className="mt-0.5 text-xs text-mute">{assignedCount} buổi đã có phòng</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Đơn đang chờ duyệt</p>
          <p className="mt-1 text-2xl font-bold text-amber-600">{pendingCount}</p>
          <p className="mt-0.5 text-xs text-mute">Đổi / đặt phòng</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Thông báo chưa đọc</p>
          <p className="mt-1 text-2xl font-bold text-brand">{unreadCount}</p>
          <p className="mt-0.5 text-xs text-mute">Trên tổng {notifications.length} tin</p>
        </Card>
        <Card className="!p-4">
          <p className="text-xs font-semibold uppercase text-mute">Sự cố đã ghi nhận</p>
          <p className="mt-1 text-2xl font-bold text-slate-700">{issueCount}</p>
          <p className="mt-0.5 text-xs text-mute">Báo cáo kỹ thuật</p>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        {/* Cột trái: Thông tin hồ sơ */}
        <Card className="space-y-4">
          <div className="flex items-center gap-3 border-b border-slate-100 pb-3">
            <span className="grid size-10 place-items-center rounded-xl bg-blue-50 text-navy">
              <I n="user" s={20} />
            </span>
            <div>
              <h3 className="font-semibold text-navy">Thông tin cá nhân</h3>
              <p className="text-xs text-mute">Cập nhật họ tên, email liên hệ và đơn vị công tác / lớp khoa</p>
            </div>
          </div>

          <form onSubmit={handleSaveProfile} className="space-y-3.5">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Tên đăng nhập">
                <input className={`${inp} bg-soft text-mute`} value={`@${user.username}`} disabled />
              </Field>
              <Field label="Vai trò hệ thống">
                <input
                  className={`${inp} bg-soft text-mute`}
                  value={user.role === "LECTURER" ? "Giảng viên (LECTURER)" : "Sinh viên (STUDENT)"}
                  disabled
                />
              </Field>
            </div>
            {user.student_code && (
              <Field label="Mã số sinh viên (MSSV)">
                <input className={`${inp} bg-soft text-mute`} value={user.student_code} disabled />
              </Field>
            )}
            <Field label="Họ và tên">
              <input className={inp} required value={fullName} onChange={(e) => setFullName(e.target.value)} />
            </Field>
            <Field label="Email liên hệ">
              <input
                type="email"
                className={inp}
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="VD: ten@vju.ac.vn"
              />
            </Field>
            <Field label="Đơn vị / Khoa">
              <input
                className={inp}
                value={department}
                onChange={(e) => setDepartment(e.target.value)}
                placeholder={user.role === "LECTURER" ? "VD: Khoa Công nghệ thông tin" : "VD: K66 - CNTT"}
              />
            </Field>
            {profileErr && <p className="rounded-lg bg-red-50 p-2.5 text-xs font-semibold text-red-600">{profileErr}</p>}
            <Btn type="submit" loading={savingProfile} className="w-full sm:w-auto">
              <I n="check" s={16} />
              Lưu thay đổi hồ sơ
            </Btn>
          </form>
        </Card>

        {/* Cột phải: Bảo mật & Lối tắt */}
        <div className="space-y-6">
          <Card className="space-y-4">
            <div className="flex items-center gap-3 border-b border-slate-100 pb-3">
              <span className="grid size-10 place-items-center rounded-xl bg-amber-50 text-amber-700">
                <I n="lock" s={20} />
              </span>
              <div>
                <h3 className="font-semibold text-navy">Đổi mật khẩu</h3>
                <p className="text-xs text-mute">Khuyên dùng mật khẩu mạnh để bảo vệ tài khoản học tập</p>
              </div>
            </div>

            <form onSubmit={handleChangePassword} className="space-y-3.5">
              <Field label="Mật khẩu hiện tại">
                <input
                  type="password"
                  className={inp}
                  required
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  placeholder="Nhập mật khẩu hiện tại"
                />
              </Field>
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Mật khẩu mới">
                  <input
                    type="password"
                    className={inp}
                    required
                    minLength={3}
                    value={newPassword}
                    onChange={(e) => setNewPassword(e.target.value)}
                    placeholder="Tối thiểu 3 ký tự"
                  />
                </Field>
                <Field label="Xác nhận mật khẩu mới">
                  <input
                    type="password"
                    className={inp}
                    required
                    value={confirmPassword}
                    onChange={(e) => setConfirmPassword(e.target.value)}
                    placeholder="Nhập lại mật khẩu mới"
                  />
                </Field>
              </div>
              {pwErr && <p className="rounded-lg bg-red-50 p-2.5 text-xs font-semibold text-red-600">{pwErr}</p>}
              <Btn type="submit" v="s" loading={savingPassword} className="w-full sm:w-auto">
                <I n="shield" s={16} />
                Cập nhật mật khẩu
              </Btn>
            </form>
          </Card>

          <Card className="space-y-3">
            <h3 className="font-semibold text-navy">Truy cập nhanh</h3>
            <div className="grid grid-cols-2 gap-2.5">
              {[
                ["cal", user.role === "LECTURER" ? "Lịch dạy" : "Lịch học", "schedule"],
                ["search", "Tìm phòng trống", "search"],
                ["hist", "Theo dõi đơn", "history"],
                ["warn", "Báo cáo sự cố", "issue"],
              ].map(([icon, label, target]) => (
                <button
                  key={target}
                  onClick={() => go(target)}
                  className="flex items-center gap-2.5 rounded-xl bg-soft/70 px-3 py-2.5 text-left text-xs font-semibold text-navy transition hover:bg-blue-50"
                >
                  <I n={icon} s={16} />
                  {label}
                </button>
              ))}
            </div>
          </Card>
        </div>
      </div>

      <Card className="space-y-2">
        <div className="flex items-center gap-2 pb-1">
          <span className="grid size-8 place-items-center rounded-lg bg-blue-50 text-navy">
            <I n="help" s={16} />
          </span>
          <h3 className="font-semibold text-navy">Trợ giúp / Câu hỏi thường gặp</h3>
        </div>
        {(user.role === "LECTURER"
          ? [
              ["Làm sao để xin đổi phòng dạy?", "Vào mục Tìm phòng để xem phòng còn trống hoặc vào Xin đổi phòng, chọn buổi dạy, phòng đủ sức chứa và nhập lý do gửi Phòng Đào tạo."],
              ["Khi nào đơn đổi phòng được áp dụng vào thời khóa biểu?", "Ngay khi Cán bộ Đào tạo hoặc Admin bấm Duyệt, hệ thống tự kiểm tra xung đột, cập nhật phòng mới trên TKB và gửi thông báo cho sinh viên."],
              ["Làm sao để báo hỏng thiết bị trong lớp?", "Mở mục Báo sự cố, chọn phòng học và loại sự cố, mô tả tối thiểu 10 ký tự rồi gửi báo cáo."],
            ]
          : [
              ["Làm sao để đặt phòng học nhóm?", "Vào mục Tìm phòng, chọn ngày và ca cần sử dụng, bấm Đặt phòng ở thẻ phòng đang trống rồi điền số thành viên và mục đích."],
              ["Tôi có thể hủy yêu cầu đặt phòng không?", "Có. Vào mục Theo dõi đơn và bấm Hủy ở các yêu cầu còn ở trạng thái Chờ duyệt."],
              ["Khi lịch học đổi phòng tôi có nhận được thông báo không?", "Có. Mọi thay đổi phòng hoặc kết quả duyệt đơn sẽ hiện ở mục Thông báo và ngay đầu Trang chủ."],
            ]
        ).map(([q, a]) => (
          <details key={q} className="border-t border-slate-100 py-3">
            <summary className="cursor-pointer text-sm font-medium text-ink">{q}</summary>
            <p className="mt-1.5 text-sm text-mute">{a}</p>
          </details>
        ))}
      </Card>
    </div>
  );
}

function IssueView({
  online,
  rooms,
  showToast,
}: {
  online: boolean;
  rooms: RoomItem[];
  showToast: (m: string) => void;
}) {
  const [roomName, setRoomName] = useState(rooms[0] ? `${rooms[0].room_code} (${rooms[0].building})` : "A2-305");
  const [issueType, setIssueType] = useState("Thiết bị (máy chiếu, micro)");
  const [desc, setDesc] = useState("");
  const [issues, setIssues] = useState<IssueItem[]>([]);
  const [busy, setBusy] = useState(false);

  const load = () => {
    if (!online) return;
    apiFetch<IssueItem[]>("/api/issues")
      .then(setIssues)
      .catch(() => {});
  };

  useEffect(() => {
    load();
  }, [online]);

  const sendIssue = async () => {
    if (desc.trim().length < 10) return;
    if (!online) {
      showToast("Chưa kết nối máy chủ. Chưa gửi được yêu cầu.");
      return;
    }
    setBusy(true);
    try {
      await apiFetch("/api/issues", {
        method: "POST",
        body: JSON.stringify({ room_name: roomName, issue_type: issueType, description: desc.trim() }),
      });
      setDesc("");
      load();
      showToast("Đã gửi báo cáo sự cố thành công");
    } catch {
      showToast("Không thể gửi báo cáo. Vui lòng thử lại.");
    } finally {
      setBusy(false);
    }
  };

  const stMap: Record<string, [string, string]> = {
    RECEIVED: ["b", "Đã tiếp nhận"],
    IN_PROGRESS: ["y", "Đang xử lý"],
    RESOLVED: ["g", "Đã xử lý"],
  };

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold sm:text-[28px]">Báo cáo sự cố phòng học</h1>
        <p className="text-xs text-mute">Phản ánh nhanh thiết bị hỏng, điện nước hoặc cơ sở vật chất để được hỗ trợ kịp thời</p>
      </div>
      <div className="flex flex-wrap gap-2">
        <Chip t="b">Đã tiếp nhận: {issues.filter((i) => i.status === "RECEIVED").length}</Chip>
        <Chip t="y">Đang xử lý: {issues.filter((i) => i.status === "IN_PROGRESS").length}</Chip>
        <Chip t="g">Đã xử lý: {issues.filter((i) => i.status === "RESOLVED").length}</Chip>
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="space-y-4 self-start">
          <h2 className="text-lg font-semibold">Gửi báo cáo mới</h2>
          <Field label="Phòng học">
            <select className={inp} value={roomName} onChange={(e) => setRoomName(e.target.value)}>
              {rooms.length === 0 ? (
                <option value="Chưa có phòng">Chưa có phòng học</option>
              ) : (
                rooms.map((r) => (
                  <option key={r.id} value={`${r.room_code} (${r.building})`}>
                    {r.room_code} · {r.building}
                  </option>
                ))
              )}
            </select>
          </Field>
          <Field label="Loại sự cố">
            <select className={inp} value={issueType} onChange={(e) => setIssueType(e.target.value)}>
              <option>Thiết bị (máy chiếu, micro)</option>
              <option>Điều hòa / điện</option>
              <option>Máy tính phòng Lab</option>
              <option>Vệ sinh / Bàn ghế</option>
            </select>
          </Field>
          <Field label="Mô tả chi tiết" error={desc.length > 0 && desc.length < 10 ? "Nhập tối thiểu 10 ký tự" : ""}>
            <textarea
              rows={4}
              className={`${inp} h-auto py-2`}
              value={desc}
              onChange={(e) => setDesc(e.target.value)}
              placeholder="Mô tả rõ tình trạng lỗi, vị trí thiết bị..."
            />
          </Field>
          <Btn className="w-full" loading={busy} disabled={desc.trim().length < 10} onClick={sendIssue}>
            Gửi báo cáo kỹ thuật
          </Btn>
        </Card>

        <Card className="space-y-3">
          <h2 className="text-lg font-semibold">Các sự cố đã ghi nhận</h2>
          {issues.length === 0 ? (
            <Empty t="Chưa có báo cáo sự cố" d="Các sự cố phòng học sẽ hiển thị tại đây sau khi được gửi." />
          ) : (
            <div className="space-y-2.5">
              {issues.map((it) => (
                <div key={it.id} className="flex items-start justify-between gap-3 rounded-xl bg-soft/60 p-3 text-sm">
                  <div>
                    <b className="text-navy">{it.room_name}</b> · <span className="text-xs text-mute">{it.issue_type}</span>
                    <p className="mt-1 text-xs text-mute">{it.description}</p>
                  </div>
                  <Chip t={stMap[it.status]?.[0] || "b"}>{stMap[it.status]?.[1] || it.status}</Chip>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

/* ==================== MAIN APP ROOT ==================== */
export default function App() {
  const [online, setOnline] = useState(false);
  const [authChecking, setAuthChecking] = useState(true);
  const [connectionAttempt, setConnectionAttempt] = useState(0);
  const [authNotice, setAuthNotice] = useState("");
  const [user, setUser] = useState<AuthUser | null>(null);
  const [page, setPage] = useState("home");
  const [rooms, setRooms] = useState<RoomItem[]>([]);
  const [mySessions, setMySessions] = useState<EnrichedSession[]>([]);
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [personalState, setPersonalState] = useState<"loading" | "ready" | "error">("loading");
  const [retryPersonal, setRetryPersonal] = useState(0);
  const [selectedRoom, setSelectedRoom] = useState<RoomItem | null>(null);
  const [quickSearch, setQuickSearch] = useState<{ useDate: string; weekday: number; shift: number } | null>(null);
  const [toast, setToast] = useState("");

  const showToast = (m: string) => {
    setToast(m);
    window.setTimeout(() => setToast(""), 3000);
  };

  // Kiểm tra kết nối Backend & tính hợp lệ của phiên đăng nhập (RBAC Guard)
  useEffect(() => {
    let active = true;
    const restoreSession = async () => {
      setAuthChecking(true);
      const alive = await checkBackendAlive();
      if (!active) return;
      setOnline(alive);
      if (!alive || !getStoredToken()) {
        setUser(null);
        setAuthChecking(false);
        return;
      }

      try {
        const me = await apiFetch<AuthUser>("/api/auth/me");
        if (active) {
          setUser(me);
          setAuthNotice("");
        }
      } catch (error) {
        const invalidSession = error instanceof ApiError && [401, 403].includes(error.status);
        if (invalidSession) {
          clearAuthSession();
        }
        if (active) {
          setUser(null);
          setAuthNotice(
            invalidSession
              ? "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại."
              : "Không thể xác minh phiên đăng nhập. Hãy thử kết nối lại.",
          );
        }
      } finally {
        if (active) setAuthChecking(false);
      }
    };
    void restoreSession();
    return () => {
      active = false;
    };
  }, [connectionAttempt]);

  useEffect(() => {
    const handleExpiredSession = () => {
      setUser(null);
      setPage("home");
      setAuthNotice("Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.");
    };
    window.addEventListener(AUTH_SESSION_EXPIRED_EVENT, handleExpiredSession);
    return () => window.removeEventListener(AUTH_SESSION_EXPIRED_EVENT, handleExpiredSession);
  }, []);

  // Chặn truy cập URL quản trị trái phép từ tài khoản Sinh viên/Giảng viên (Security DoD 7.3)
  useEffect(() => {
    const checkHashGuard = () => {
      const h = window.location.hash.toLowerCase();
      if ((h.includes("admin") || h.includes("staff")) && (!user || (user.role !== "ADMIN" && user.role !== "OFFICER"))) {
        window.location.hash = "";
        if (user) {
          showToast("Truy cập bị từ chối (403 RBAC): Khu vực quản trị chỉ dành cho Admin & Cán bộ Đào tạo!");
        }
      }
    };
    checkHashGuard();
    window.addEventListener("hashchange", checkHashGuard);
    return () => window.removeEventListener("hashchange", checkHashGuard);
  }, [user]);

  // Nạp dữ liệu cá nhân hóa cho Sinh viên / Giảng viên
  useEffect(() => {
    setRooms([]);
    setMySessions([]);
    setNotifications([]);
    setSelectedRoom(null);
    setToast("");
    setPersonalState("loading");
    if (!online || !user || user.role === "ADMIN" || user.role === "OFFICER") return;
    let active = true;
    const ttUrl =
      user.role === "STUDENT" && user.student_code
        ? `/api/lookup/timetable?student_code=${encodeURIComponent(user.student_code)}`
        : `/api/lookup/timetable?lecturer=${encodeURIComponent(user.full_name)}`;

    Promise.all([
      apiFetch<RoomItem[]>("/api/rooms"),
      user.role === "STUDENT" && !user.student_code
        ? Promise.resolve({ sessions: [] })
        : apiFetch<{ sessions: EnrichedSession[] }>(ttUrl),
      apiFetch<NotificationItem[]>("/api/notifications"),
    ])
      .then(([rm, tt, nf]) => {
        if (!active) return;
        setRooms(rm);
        setMySessions(tt.sessions);
        setNotifications(nf);
        setPersonalState("ready");
      })
      .catch(() => { if (active) setPersonalState("error"); });
    return () => { active = false; };
  }, [online, user, retryPersonal]);

  const handleLogout = () => {
    clearAuthSession();
    setUser(null);
    setAuthNotice("");
    setPage("home");
  };

  if (!user) {
    return (
      <LoginScreen
        online={online}
        authChecking={authChecking}
        authNotice={authNotice}
        onRetryConnection={() => setConnectionAttempt((attempt) => attempt + 1)}
        onAuthenticated={(u) => {
          setAuthNotice("");
          setUser(u);
        }}
      />
    );
  }

  // Phân luồng RBAC nghiêm ngặt: ADMIN và OFFICER vào StaffWorkspace
  if (user.role === "ADMIN" || user.role === "OFFICER") {
    return <StaffWorkspace user={user} online={online} onLogout={handleLogout} />;
  }

  const navItems: Array<[string, string, string, string]> = [
    ["home", "Trang chủ", "Home", "home"],
    ["schedule", user.role === "LECTURER" ? "Lịch dạy" : "Lịch học", "Schedule", "cal"],
    ["search", "Tìm phòng", "Available Rooms", "search"],
    ["book", user.role === "LECTURER" ? "Đổi / Đặt phòng" : "Đặt phòng", "Request", "swap"],
    ["history", "Theo dõi đơn", "Requests", "hist"],
    ["notif", "Thông báo", "Alerts", "bell"],
    ["issue", "Báo sự cố", "Issues", "warn"],
    ["profile", "Cá nhân", "Profile", "user"],
  ];

  const mobileTabs = ["home", "schedule", "search", "book", "profile"];
  const activeNav = page === "detail" ? "search" : page;

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50/60 to-slate-100 lg:pl-64">
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col bg-white p-4 shadow-sm lg:flex">
        <div className="mb-5 flex items-center gap-3 px-2">
          <img src="/logo-vju.webp" alt="Logo Trường Việt Nhật" className="size-10 shrink-0 object-contain" />
          <div>
            <b className="block text-navy leading-tight">CAMS · UniRoom</b>
            <span className="text-[11px] text-mute">{user.role === "LECTURER" ? "Cổng Giảng viên" : "Cổng Sinh viên"}</span>
          </div>
        </div>
        <nav className="flex-1 space-y-1">
          {navItems.map(([k, l, en, icon]) => {
            const unread = k === "notif" ? notifications.filter((n) => n.is_unread).length : 0;
            return (
              <button
                key={k}
                onClick={() => setPage(k)}
                className={`flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition ${
                  activeNav === k ? "bg-navy text-white" : "text-mute hover:bg-soft"
                }`}
              >
                <I n={icon} s={18} />
                <span className="flex-1 text-left leading-tight">
                  {l}
                  <span className={`block text-[11px] font-normal ${activeNav === k ? "text-blue-100" : "text-slate-500"}`}>
                    {en}
                  </span>
                </span>
                {unread > 0 && (
                  <span className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${activeNav === k ? "bg-amber text-ink" : "bg-red-500 text-white"}`}>
                    {unread}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
        <div className="mt-2 flex items-center gap-3 rounded-xl border-t border-slate-100 pt-3 px-2">
          <span className="grid size-9 place-items-center rounded-full bg-amber text-xs font-bold text-ink">
            {getInitials(user.full_name)}
          </span>
          <span className="flex-1 truncate text-xs">
            <b className="block truncate">{user.full_name}</b>
            <span className="text-mute">{user.student_code || user.role}</span>
          </span>
          <button aria-label="Đăng xuất" onClick={handleLogout} className="text-mute hover:text-red-600">
            <I n="out" s={18} />
          </button>
        </div>
      </aside>

      <header className="sticky top-0 z-20 flex items-center gap-3 bg-white/90 px-4 py-3 backdrop-blur lg:px-8">
        <Chip t={user.role === "LECTURER" ? "b" : "g"}>
          {user.role === "LECTURER" ? "Giảng viên" : `SV · ${user.student_code || "Chưa cập nhật"}`}
        </Chip>
        <Chip t={online ? "g" : "y"}>{online ? "Live API" : "Figma Preview"}</Chip>
        <button
          aria-label="Thông báo"
          onClick={() => setPage("notif")}
          className="relative ml-auto grid size-10 place-items-center rounded-xl hover:bg-soft"
        >
          <I n="bell" />
          {notifications.some((n) => n.is_unread) && (
            <i className="absolute right-2 top-2 size-2 rounded-full bg-red-500" />
          )}
        </button>
        <button onClick={handleLogout} className="text-xs font-semibold text-red-600 lg:hidden">
          Đăng xuất
        </button>
      </header>

      <main className="mx-auto max-w-[1180px] p-4 pb-28 lg:p-8">
        {personalState === "loading" ? <p role="status">Đang tải dữ liệu...</p>
          : personalState === "error" ? (
            <div role="alert">Không thể tải dữ liệu cá nhân. <Btn onClick={() => setRetryPersonal(n => n + 1)}>Thử lại</Btn></div>
          ) : <>
        {page === "home" && (
          <HomeView
            user={user}
            sessions={mySessions}
            notifications={notifications}
            go={setPage}
            onQuickSearch={(filter) => {
              setQuickSearch(filter);
              setPage("search");
            }}
          />
        )}
        {page === "schedule" && (
          <ScheduleView online={online} user={user} initialSessions={mySessions} />
        )}
        {page === "search" && (
          <SearchRoomsView
            online={online}
            userRole={user.role}
            initialFilter={quickSearch}
            onPickRoom={(r, m) => {
              setSelectedRoom(r);
              setPage(m);
            }}
          />
        )}
        {page === "detail" && selectedRoom && (
          <RoomDetailView
            room={selectedRoom}
            userRole={user.role}
            onBack={() => setPage("search")}
            onBook={() => setPage("book")}
          />
        )}
        {page === "book" && (
          <ActionFormView
            online={online}
            user={user}
            sessions={mySessions}
            rooms={rooms}
            preselectedRoom={selectedRoom}
            onDone={() => setPage("history")}
            showToast={showToast}
          />
        )}
        {page === "history" && (
          <HistoryView online={online} user={user} onCreateNew={() => setPage("book")} showToast={showToast} />
        )}
        {page === "notif" && (
          <NotificationsView
            online={online}
            notifications={notifications}
            onMarkAllRead={() => {
              const token = getStoredToken();
              apiFetch("/api/notifications/read-all", { method: "POST" }).then(() => {
                if (token === getStoredToken()) setNotifications((prev) => prev.map((x) => ({ ...x, is_unread: false })));
              }).catch(() => {
                if (token === getStoredToken()) showToast("Không thể cập nhật thông báo.");
              });
            }}
          />
        )}
        {page === "issue" && <IssueView online={online} rooms={rooms} showToast={showToast} />}
        {page === "profile" && (
          <ProfileView
            online={online}
            user={user}
            sessions={mySessions}
            notifications={notifications}
            go={setPage}
            onUserUpdated={setUser}
            onLogout={handleLogout}
            showToast={showToast}
          />
        )}
        </>}
      </main>

      <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-slate-200 bg-white lg:hidden">
        {mobileTabs.map((k) => {
          const [, l, , icon] = navItems.find((n) => n[0] === k)!;
          return (
            <button
              key={k}
              onClick={() => setPage(k)}
              className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${activeNav === k ? "text-navy" : "text-mute"}`}
            >
              <I n={icon} s={20} />
              {l}
            </button>
          );
        })}
      </nav>

      {toast && (
        <div
          role="status"
          className="fixed bottom-20 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2 rounded-xl bg-ink px-4 py-3 text-sm text-white shadow-lg lg:bottom-8"
        >
          <I n="check" s={16} c="text-green-400" />
          {toast}
        </div>
      )}
    </div>
  );
}

import { useEffect, useRef, useState } from "react";
import {
  ApiError,
  apiFetch,
  downloadFromApi,
  type AllocationRunResponse,
  type AuthUser,
  type BookingItem,
  type CatalogHistoryItem,
  type ChangeRequestItem,
  type CourseClassItem,
  type EnrichedSession,
  type EnrollmentImportResponse,
  type EnrollmentItem,
  type ExportHistoryItem,
  type Role,
  type RoomItem,
  type StatsOverview,
} from "./api";
import { Btn, Card, Chip, Empty, Field, I, inp, roomTypeLabel, ToastBanner } from "./ui";

const WEEKDAYS = [
  { v: 1, l: "Thứ 2" },
  { v: 2, l: "Thứ 3" },
  { v: 3, l: "Thứ 4" },
  { v: 4, l: "Thứ 5" },
  { v: 5, l: "Thứ 6" },
  { v: 6, l: "Thứ 7" },
];

const SHIFTS = [
  { n: 1, name: "Ca 1", periods: "Tiết 1–3", start: "07:00:00", end: "09:30:00", short: "07:00–09:30" },
  { n: 2, name: "Ca 2", periods: "Tiết 4–6", start: "09:45:00", end: "12:00:00", short: "09:45–12:00" },
  { n: 3, name: "Ca 3", periods: "Tiết 7–9", start: "13:00:00", end: "15:30:00", short: "13:00–15:30" },
  { n: 4, name: "Ca 4", periods: "Tiết 10–12", start: "15:45:00", end: "18:00:00", short: "15:45–18:00" },
  { n: 5, name: "Ca 5", periods: "Tiết 13–15", start: "18:15:00", end: "20:15:00", short: "18:15–20:15" },
  { n: 6, name: "Ca 6", periods: "Ca phụ tối", start: "20:20:00", end: "21:50:00", short: "20:20–21:50" },
];

function timesOverlap(aStart: string, aEnd: string, bStart: string, bEnd: string): boolean {
  return aStart < bEnd && aEnd > bStart;
}

/* ==================== 1. DASHBOARD THỐNG KÊ (SPRINT 3) ==================== */
function DashboardTab({
  online,
  isAdmin,
  sessions,
  rooms,
  onRefreshAll,
  flash,
}: {
  online: boolean;
  isAdmin: boolean;
  sessions: EnrichedSession[];
  rooms: RoomItem[];
  onRefreshAll: () => Promise<void>;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [stats, setStats] = useState<StatsOverview | null>(null);
  const [seeding, setSeeding] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [statsError, setStatsError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!online) return;
    const controller = new AbortController();
    setStats(null);
    setStatsError(false);
    apiFetch<StatsOverview>("/api/stats/overview", { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setStats(data); })
      .catch(() => { if (!controller.signal.aborted) setStatsError(true); });
    return () => controller.abort();
  }, [online, sessions, rooms, attempt]);

  if (statsError) return <div role="alert">Không thể tải thống kê. <Btn onClick={() => setAttempt(n => n + 1)}>Thử lại</Btn></div>;
  if (!stats) return <p role="status">Đang tải thống kê...</p>;

  const assignedCount = stats.assigned_sessions;
  const totalSessions = stats.total_sessions;
  const unassignedCount = stats.unassigned_sessions;
  const rate = totalSessions ? Math.round((assignedCount / totalSessions) * 1000) / 10 : 0;
  const totalRooms = stats.total_rooms;
  const avgUtil = stats.average_utilization_pct;
  const pendingReqs = stats.pending_change_requests + stats.pending_bookings;

  const resetDemo = async () => {
    if (!online) {
      flash("a", "Đang ở chế độ ngoại tuyến");
      return;
    }
    if (!window.confirm("Thay thế dữ liệu hiện tại bằng dữ liệu mẫu? Thao tác này không thể hoàn tác.")) return;
    setSeeding(true);
    try {
      await apiFetch("/api/demo/seed?reset=true", { method: "POST" });
      await onRefreshAll();
      flash("g", "Đã làm mới bộ dữ liệu mẫu Demo (11 phòng, 12 lớp, 14 buổi học)");
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể làm mới dữ liệu");
    } finally {
      setSeeding(false);
    }
  };

  const resetBusinessData = async () => {
    if (!online) {
      flash("a", "Chức năng reset dữ liệu cần kết nối Backend");
      return;
    }
    if (!window.confirm("Reset lịch đã xếp về 0?\n\nThao tác này chỉ xóa các lớp học phần, buổi học, danh sách đăng ký lớp và đơn xin đổi phòng. Tài nguyên phòng học, đơn đặt phòng, báo cáo sự cố, thông báo và tài khoản người dùng sẽ được giữ nguyên. Không thể hoàn tác.")) return;
    setResetting(true);
    try {
      await apiFetch("/api/admin/reset-data", { method: "POST" });
      await onRefreshAll();
      flash("g", "Đã xóa toàn bộ lịch đã xếp về 0 (giữ nguyên phòng học và các tài nguyên khác)");
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể reset dữ liệu");
    } finally {
      setResetting(false);
    }
  };

  const weekdayBars =
    stats?.by_weekday ||
    WEEKDAYS.map((w) => ({
      weekday: w.v,
      label: w.l,
      total_sessions: sessions.filter((s) => s.weekday === w.v).length,
      assigned_sessions: sessions.filter((s) => s.weekday === w.v && s.room_id).length,
    }));
  const maxWd = Math.max(1, ...weekdayBars.map((x) => x.total_sessions));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold">Thống kê & Hiệu suất khai thác phòng</h1>
          <p className="text-sm text-mute">Tổng hợp mức sử dụng phòng học, tỷ lệ phân bổ tự động và ghế trống lãng phí</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {isAdmin && <Btn v="s" loading={resetting} onClick={resetBusinessData} className="!border-red-300 !bg-red-50 !text-red-700 hover:!bg-red-100">
            Reset dữ liệu = 0
          </Btn>}
          {import.meta.env.DEV && <Btn v="s" loading={seeding} onClick={resetDemo}>
            <I n="hist" s={16} />
            Khởi tạo lại dữ liệu mẫu Demo
          </Btn>}
        </div>
      </div>

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card className="!p-5">
          <p className="text-xs font-semibold uppercase text-mute">Danh mục phòng học</p>
          <p className="mt-2 text-3xl font-bold text-navy">{totalRooms} phòng</p>
          <p className="mt-1 text-xs text-mute">Hiệu suất khai thác TB: <b>{avgUtil}%</b> / tuần</p>
        </Card>
        <Card className="!p-5">
          <p className="text-xs font-semibold uppercase text-mute">Tiến độ xếp phòng TKB</p>
          <p className="mt-2 text-3xl font-bold text-green-700">
            {assignedCount}/{totalSessions} <span className="text-lg">({rate}%)</span>
          </p>
          <p className="mt-1 text-xs text-mute">Còn {unassignedCount} buổi đang chờ xếp phòng</p>
        </Card>
        <Card className="!p-5">
          <p className="text-xs font-semibold uppercase text-mute">Độ lãng phí chỗ ngồi</p>
          <p className="mt-2 text-3xl font-bold text-brand">{stats.total_wasted_seats} ghế</p>
          <p className="mt-1 text-xs text-mute">Tối ưu theo giải thuật Greedy Best-fit</p>
        </Card>
        <Card className="!p-5">
          <p className="text-xs font-semibold uppercase text-mute">Yêu cầu chờ xử lý</p>
          <p className="mt-2 text-3xl font-bold text-amber-600">{pendingReqs} đơn</p>
          <p className="mt-1 text-xs text-mute">Quá tải sức chứa: {stats?.overloaded_sessions ?? 0} buổi</p>
        </Card>
      </div>

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <h2 className="mb-4 text-lg font-semibold">Mật độ buổi học theo Thứ trong tuần</h2>
          <div className="space-y-3">
            {weekdayBars.map((w) => (
              <div key={w.weekday} className="space-y-1">
                <div className="flex justify-between text-xs font-medium">
                  <span>{w.label}</span>
                  <span className="text-mute">
                    Đã xếp {w.assigned_sessions}/{w.total_sessions} buổi
                  </span>
                </div>
                <div className="h-3 overflow-hidden rounded-full bg-soft">
                  <div
                    className="h-full rounded-full bg-navy transition-all"
                    style={{ width: `${Math.max(4, (w.total_sessions / maxWd) * 100)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </Card>

        <Card>
          <h2 className="mb-4 text-lg font-semibold">Khai thác theo Tòa nhà</h2>
          <div className="space-y-3">
            {(stats?.by_building || []).length === 0 ? (
              <p className="text-sm text-mute">Đang hiển thị dữ liệu mẫu cục bộ.</p>
            ) : (
              stats!.by_building.map((b) => (
                <div key={b.building} className="flex items-center justify-between rounded-xl border border-slate-100 p-3 text-sm">
                  <div>
                    <b>{b.building}</b>
                    <p className="text-xs text-mute">
                      {b.room_count} phòng · Tổng {b.total_capacity} chỗ
                    </p>
                  </div>
                  <div className="text-right">
                    <Chip t={b.utilization_pct > 15 ? "g" : "b"}>{b.sessions_count} ca/tuần</Chip>
                    <p className="mt-1 text-xs text-mute">Khai thác {b.utilization_pct}%</p>
                  </div>
                </div>
              ))
            )}
          </div>
        </Card>
      </div>

      {stats && stats.by_room.length > 0 && (
        <Card className="overflow-x-auto !p-0">
          <div className="p-6 pb-3">
            <h2 className="text-lg font-semibold">Chi tiết mức sử dụng từng Phòng học</h2>
          </div>
          <table className="w-full min-w-[680px] text-left text-sm">
            <thead className="border-y border-slate-100 bg-soft/60 text-xs uppercase text-mute">
              <tr>
                <th className="px-4 py-2.5">Mã phòng</th>
                <th className="px-4 py-2.5">Tòa nhà</th>
                <th className="px-4 py-2.5">Loại phòng</th>
                <th className="px-4 py-2.5">Sức chứa</th>
                <th className="px-4 py-2.5">Số ca đã xếp</th>
                <th className="px-4 py-2.5">Độ lấp đầy ghế</th>
                <th className="px-4 py-2.5">Ghế dư</th>
              </tr>
            </thead>
            <tbody>
              {stats.by_room.map((r) => (
                <tr key={r.room_id} className="border-b border-slate-100 last:border-0">
                  <td className="px-4 py-3 font-semibold text-navy">{r.room_code}</td>
                  <td className="px-4 py-3">{r.building}</td>
                  <td className="px-4 py-3">{roomTypeLabel(r.room_type)}</td>
                  <td className="px-4 py-3">{r.capacity} chỗ</td>
                  <td className="px-4 py-3">
                    <Chip t={r.sessions_count > 0 ? "g" : "x"}>{r.sessions_count} ca</Chip>
                  </td>
                  <td className="px-4 py-3">{r.seat_fill_pct}%</td>
                  <td className="px-4 py-3 text-mute">{r.wasted_seats}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      )}
    </div>
  );
}

/* ==================== 2. IMPORT EXCEL TKB (OFF-01) ==================== */
function ImportTKBTab({
  online,
  onImported,
  flash,
}: {
  online: boolean;
  onImported: () => Promise<void>;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [resultMsg, setResultMsg] = useState<{
    count?: number;
    errors?: Array<{ row: number; message: string }>;
    warnings?: Array<{ row: number; message: string }>;
  } | null>(null);

  const handleUpload = async () => {
    if (!file) {
      flash("a", "Vui lòng chọn file Excel (.xlsx) hoặc CSV (.csv) trước khi tải lên");
      return;
    }
    if (!online) {
      flash("g", `Đã mô phỏng đọc file ${file.name}`);
      return;
    }
    setBusy(true);
    setResultMsg(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await apiFetch<{
        message: string;
        imported_count: number;
        warnings?: Array<{ row: number; message: string }>;
      }>("/api/timetable/import", {
        method: "POST",
        body: fd,
      });
      setResultMsg({ count: res.imported_count, warnings: res.warnings });
      setFile(null);
      await onImported();
      flash(
        "g",
        `Đã nhập ${res.imported_count} buổi học ở trạng thái Chờ xếp phòng${res.warnings?.length ? `; bỏ qua ${res.warnings.length} dòng không thể xếp phòng` : ""}`,
      );
    } catch (err) {
      if (err instanceof ApiError && err.errors) {
        setResultMsg({ errors: err.errors });
        flash("r", `${err.message} (${err.errors.length} dòng lỗi)`);
      } else {
        flash("r", err instanceof Error ? err.message : "Tải file thất bại");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold">Import thời khóa biểu thô</h1>
          <p className="text-sm text-mute">Hỗ trợ template 23 cột “File mẫu” (A–W), template ECE 27 cột “Giảng dạy HK2” và file CAMS cũ</p>
        </div>
      </div>

      <Card className="space-y-4">
        <label className="grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed border-brand/50 bg-blue-50/40 px-4 py-10 text-center transition hover:bg-blue-50">
          <input
            type="file"
            accept=".xlsx,.csv"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
          <span className="grid size-14 place-items-center rounded-full bg-navy text-white">
            <I n="down" s={26} c="rotate-180" />
          </span>
          <p className="mt-3 font-semibold">
            {file ? `Đã chọn tệp: ${file.name}` : "Nhấn để chọn hoặc kéo thả file Excel (.xlsx) / CSV (.csv)"}
          </p>
          <p className="mt-1 text-xs text-mute">
            TKB giảng viên: <b>File mẫu</b> (23 cột A–W, tương thích mẫu cũ 22 cột) hoặc <b>Giảng dạy HK2</b> (27 cột), dữ liệu từ hàng 4; vẫn tương thích template CAMS cũ.
            {" "}CSV hỗ trợ: <code>class_code, course_name, lecturer, student_count, weekday, shift (hoặc start_time, end_time), room_code</code>
          </p>
        </label>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <button
            type="button"
            onClick={() =>
              online
                ? downloadFromApi("/api/timetable/template", "CAMS_teacher_timetable_template.xlsx").catch((e) => flash("r", e.message))
                : flash("a", "Hãy chạy Backend để tải file Excel mẫu")
            }
            className="flex items-center gap-2 text-sm font-semibold text-brand hover:underline"
          >
            <I n="down" s={16} />
            Tải template giảng viên CAMS_teacher_timetable_template.xlsx
          </button>

          <Btn disabled={!file} loading={busy} onClick={handleUpload} className="!bg-brand hover:!bg-blue-600">
            <I n="down" s={18} c="rotate-180" />
            Tải lên & Kiểm tra dữ liệu
          </Btn>
        </div>
      </Card>

      {resultMsg && (
        <Card className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-semibold">Kết quả kiểm tra & nạp dữ liệu</h2>
            {resultMsg.count !== undefined && <Chip t="g">Thành công {resultMsg.count} buổi học</Chip>}
            {resultMsg.errors && <Chip t="r">Phát hiện {resultMsg.errors.length} lỗi dữ liệu</Chip>}
          </div>
          {resultMsg.errors && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-red-50 text-xs uppercase text-red-800">
                  <tr>
                    <th className="px-3 py-2">Dòng trên Excel</th>
                    <th className="px-3 py-2">Chi tiết lỗi vi phạm</th>
                  </tr>
                </thead>
                <tbody>
                  {resultMsg.errors.map((er, idx) => (
                    <tr key={idx} className="border-t border-red-100">
                      <td className="px-3 py-2 font-semibold">Dòng {er.row}</td>
                      <td className="px-3 py-2 text-red-700">{er.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {resultMsg.warnings && resultMsg.warnings.length > 0 && (
            <div className="space-y-1 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
              <b>{resultMsg.warnings.length} dòng được bỏ qua</b>
              {resultMsg.warnings.map((warning, index) => (
                <p key={`${warning.row}-${index}`}>Dòng {warning.row}: {warning.message}</p>
              ))}
            </div>
          )}
        </Card>
      )}

      <StudentEnrollmentImportSection online={online} flash={flash} />
    </div>
  );
}

/* ==================== 2B. IMPORT & GÁN SINH VIÊN (MSSV) VÀO LỚP HỌC PHẦN ==================== */
function StudentEnrollmentImportSection({
  online,
  flash,
}: {
  online: boolean;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [replaceAll, setReplaceAll] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [importResult, setImportResult] = useState<{
    imported_count?: number;
    skipped_count?: number;
    replaced_count?: number;
    warnings?: Array<{ row: number; message: string }>;
    errors?: Array<{ row: number; message: string }>;
  } | null>(null);

  const [classes, setClasses] = useState<CourseClassItem[]>([]);
  const [items, setItems] = useState<EnrollmentItem[]>([]);
  const [total, setTotal] = useState(0);
  const [search, setSearch] = useState("");
  const [loadingList, setLoadingList] = useState(false);

  const [mssv, setMssv] = useState("");
  const [classCode, setClassCode] = useState("");
  const [studentName, setStudentName] = useState("");
  const [adminClass, setAdminClass] = useState("");
  const [adding, setAdding] = useState(false);

  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [deletingBulk, setDeletingBulk] = useState(false);

  const loadClasses = async () => {
    if (!online) return;
    try {
      const list = await apiFetch<CourseClassItem[]>("/api/classes");
      setClasses(list);
      if (list.length > 0) {
        setClassCode((prev) => prev || list[0].class_code);
      }
    } catch {
      // Ignore transient error
    }
  };

  const loadEnrollments = async (keyword = search) => {
    if (!online) return;
    setLoadingList(true);
    try {
      const params = new URLSearchParams({ limit: "200" });
      if (keyword.trim()) params.set("q", keyword.trim());
      const res = await apiFetch<{ total: number; items: EnrollmentItem[] }>(`/api/enrollments?${params.toString()}`);
      setItems(res.items);
      setTotal(res.total);
      setSelectedIds((prev) => prev.filter((id) => res.items.some((it) => it.id === id)));
    } catch {
      // Ignore transient error
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    void loadClasses();
    void loadEnrollments("");
  }, [online]);

  const handleUpload = async () => {
    if (!file) {
      flash("a", "Vui lòng chọn file Excel (.xlsx) hoặc CSV (.csv) danh sách sinh viên");
      return;
    }
    if (!online) {
      flash("a", "Chức năng import sinh viên cần kết nối Backend");
      return;
    }
    if (
      replaceAll &&
      !window.confirm(
        "Thay thế toàn bộ danh sách sinh viên – lớp học phần hiện có?\n\nCác liên kết cũ sẽ bị xóa sau khi file mới được kiểm tra hợp lệ.",
      )
    ) {
      return;
    }
    setUploading(true);
    setImportResult(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("replace", String(replaceAll));
      const res = await apiFetch<EnrollmentImportResponse>("/api/enrollments/import", {
        method: "POST",
        body: fd,
      });
      setImportResult({
        imported_count: res.imported_count,
        skipped_count: res.skipped_count,
        replaced_count: res.replaced_count,
        warnings: res.warnings,
      });
      setFile(null);
      await loadEnrollments(search);
      flash(
        res.warnings.length > 0 ? "a" : "g",
        `Đã nhập ${res.imported_count} liên kết (bỏ qua ${res.skipped_count} trùng lặp)` +
          (res.warnings.length > 0 ? ` · ${res.warnings.length} cảnh báo sĩ số` : ""),
      );
    } catch (err) {
      if (err instanceof ApiError && err.errors) {
        setImportResult({ errors: err.errors });
        flash("r", `${err.message} (${err.errors.length} dòng lỗi)`);
      } else {
        flash("r", err instanceof Error ? err.message : "Import danh sách sinh viên thất bại");
      }
    } finally {
      setUploading(false);
    }
  };

  const handleAddSingle = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!mssv.trim() || !classCode.trim()) {
      flash("a", "Vui lòng nhập MSSV và chọn lớp học phần");
      return;
    }
    if (!online) {
      flash("a", "Chức năng gán sinh viên cần kết nối Backend");
      return;
    }
    setAdding(true);
    try {
      await apiFetch("/api/enrollments", {
        method: "POST",
        body: JSON.stringify({
          student_code: mssv.trim(),
          class_code: classCode.trim(),
          student_name: studentName.trim() || null,
          administrative_class: adminClass.trim() || null,
        }),
      });
      setMssv("");
      setStudentName("");
      setAdminClass("");
      await loadEnrollments(search);
      flash("g", `Đã liên kết MSSV ${mssv.trim()} với lớp ${classCode.trim()}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể thêm liên kết");
    } finally {
      setAdding(false);
    }
  };

  const handleDeleteOne = async (id: number, label: string) => {
    if (!online) return;
    try {
      await apiFetch(`/api/enrollments/${id}`, { method: "DELETE" });
      await loadEnrollments(search);
      flash("g", `Đã gỡ liên kết ${label}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể gỡ liên kết");
    }
  };

  const handleBulkDelete = async () => {
    if (selectedIds.length === 0 || !online) return;
    if (!window.confirm(`Xóa ${selectedIds.length} liên kết sinh viên – lớp học phần đã chọn?`)) return;
    setDeletingBulk(true);
    try {
      const res = await apiFetch<{ deleted_count: number; message: string }>("/api/enrollments/bulk-delete", {
        method: "POST",
        body: JSON.stringify({ enrollment_ids: selectedIds }),
      });
      setSelectedIds([]);
      await loadEnrollments(search);
      flash("g", res.message);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa hàng loạt");
    } finally {
      setDeletingBulk(false);
    }
  };

  const allChecked = items.length > 0 && items.every((it) => selectedIds.includes(it.id));

  return (
    <div className="space-y-4 border-t border-slate-200 pt-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Import danh sách sinh viên – lớp học phần</h2>
          <p className="text-sm text-mute">
            Liên kết MSSV với mã lớp học phần để sinh viên xem đúng TKB cá nhân sau khi công bố (import TKB trước khi import danh sách này)
          </p>
        </div>
        <Chip t="b">Hiện có: {total} liên kết</Chip>
      </div>

      <Card className="space-y-4">
        <label className="grid cursor-pointer place-items-center rounded-2xl border-2 border-dashed border-navy/35 bg-slate-50/70 px-4 py-8 text-center transition hover:bg-blue-50/50">
          <input
            type="file"
            accept=".xlsx,.csv"
            className="hidden"
            onChange={(e) => setFile(e.target.files?.[0] || null)}
          />
          <span className="grid size-12 place-items-center rounded-full bg-navy text-white">
            <I n="users" s={22} />
          </span>
          <p className="mt-3 font-semibold">
            {file ? `Đã chọn tệp: ${file.name}` : "Nhấn để chọn file danh sách sinh viên (.xlsx / .csv)"}
          </p>
          <p className="mt-1 text-xs text-mute">
            Cột bắt buộc: <code>student_code</code> (MSSV), <code>class_code</code> (Mã lớp học phần) · Cột tùy chọn:{" "}
            <code>student_name</code>, <code>administrative_class</code>, <code>department</code>
          </p>
        </label>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-4">
            <button
              type="button"
              onClick={() =>
                online
                  ? downloadFromApi("/api/enrollments/template", "CAMS_student_enrollment_template.xlsx").catch((e) => flash("r", e.message))
                  : flash("a", "Hãy chạy Backend để tải file Excel mẫu")
              }
              className="flex items-center gap-2 text-sm font-semibold text-brand hover:underline"
            >
              <I n="down" s={16} />
              Tải file mẫu CAMS_student_enrollment_template.xlsx
            </button>
            <label className="flex items-center gap-2 text-xs font-medium text-mute">
              <input
                type="checkbox"
                checked={replaceAll}
                onChange={(e) => setReplaceAll(e.target.checked)}
                className="size-4 accent-navy"
              />
              Thay thế toàn bộ danh sách cũ
            </label>
          </div>

          <Btn disabled={!file} loading={uploading} onClick={handleUpload}>
            <I n="down" s={18} c="rotate-180" />
            Tải lên danh sách sinh viên
          </Btn>
        </div>
      </Card>

      {importResult && (
        <Card className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-lg font-semibold">Kết quả import sinh viên – lớp học phần</h3>
            <div className="flex flex-wrap gap-2">
              {importResult.imported_count !== undefined && (
                <Chip t="g">Thêm mới: {importResult.imported_count}</Chip>
              )}
              {importResult.skipped_count !== undefined && importResult.skipped_count > 0 && (
                <Chip t="x">Bỏ qua trùng: {importResult.skipped_count}</Chip>
              )}
              {importResult.replaced_count !== undefined && importResult.replaced_count > 0 && (
                <Chip t="y">Đã thay thế: {importResult.replaced_count}</Chip>
              )}
              {importResult.errors && (
                <Chip t="r">Phát hiện {importResult.errors.length} lỗi</Chip>
              )}
            </div>
          </div>
          {importResult.errors && (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="bg-red-50 text-xs uppercase text-red-800">
                  <tr>
                    <th className="px-3 py-2">Dòng trên file</th>
                    <th className="px-3 py-2">Chi tiết lỗi</th>
                  </tr>
                </thead>
                <tbody>
                  {importResult.errors.map((er, idx) => (
                    <tr key={idx} className="border-t border-red-100">
                      <td className="px-3 py-2 font-semibold">Dòng {er.row}</td>
                      <td className="px-3 py-2 text-red-700">{er.message}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {importResult.warnings && importResult.warnings.length > 0 && (
            <div className="space-y-1 rounded-xl bg-amber-50 p-3 text-sm text-amber-900">
              <b>Cảnh báo sĩ số / sức chứa ({importResult.warnings.length})</b>
              {importResult.warnings.map((w, idx) => (
                <p key={idx}>• {w.message}</p>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card className="space-y-3">
        <h3 className="font-semibold">Gán nhanh 1 sinh viên vào lớp học phần</h3>
        <form onSubmit={handleAddSingle} className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          <Field label="MSSV">
            <input
              className={inp}
              value={mssv}
              onChange={(e) => setMssv(e.target.value)}
              placeholder="VD: 21021234"
            />
          </Field>
          <Field label="Lớp học phần">
            <select
              className={inp}
              value={classCode}
              onChange={(e) => setClassCode(e.target.value)}
            >
              {classes.length === 0 ? (
                <option value="">— Chưa có lớp học phần —</option>
              ) : (
                classes.map((c) => (
                  <option key={c.id} value={c.class_code}>
                    {c.class_code} · {c.course_name}
                  </option>
                ))
              )}
            </select>
          </Field>
          <Field label="Họ tên (tùy chọn)">
            <input
              className={inp}
              value={studentName}
              onChange={(e) => setStudentName(e.target.value)}
              placeholder="Tự lấy nếu đã có TK"
            />
          </Field>
          <Field label="Lớp HC (tùy chọn)">
            <input
              className={inp}
              value={adminClass}
              onChange={(e) => setAdminClass(e.target.value)}
              placeholder="VD: K66-CNTT2"
            />
          </Field>
          <div className="flex items-end">
            <Btn type="submit" className="w-full" loading={adding} disabled={classes.length === 0}>
              <I n="plus" s={16} />
              Thêm liên kết
            </Btn>
          </div>
        </form>
      </Card>

      <Card className="overflow-x-auto !p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 p-4">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void loadEnrollments(search);
            }}
            className="flex flex-1 flex-wrap items-center gap-2"
          >
            <input
              className={`${inp} max-w-sm`}
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Tìm theo MSSV, họ tên hoặc mã lớp…"
            />
            <Btn type="submit" v="s" className="!h-10 !px-3 !text-xs" loading={loadingList}>
              <I n="search" s={15} />
              Lọc
            </Btn>
          </form>
          <div className="flex items-center gap-2">
            {selectedIds.length > 0 && (
              <Btn
                v="s"
                loading={deletingBulk}
                onClick={handleBulkDelete}
                className="!h-9 !border-red-300 !bg-red-50 !px-3 !text-xs !text-red-700 hover:!bg-red-100"
              >
                <I n="trash" s={14} />
                Xóa đã chọn ({selectedIds.length})
              </Btn>
            )}
            <Btn
              v="s"
              className="!h-9 !px-3 !text-xs"
              loading={loadingList}
              onClick={() => {
                void loadClasses();
                void loadEnrollments(search);
              }}
            >
              <I n="hist" s={14} />
              Làm mới
            </Btn>
          </div>
        </div>

        {items.length === 0 ? (
          <div className="px-4 pb-6">
            <Empty
              t="Chưa có liên kết sinh viên – lớp học phần"
              d="Import file Excel/CSV ở trên hoặc gán nhanh từng MSSV để sinh viên xem được lịch học cá nhân."
            />
          </div>
        ) : (
          <table className="w-full min-w-[760px] text-left text-xs">
            <thead className="bg-soft uppercase text-mute">
              <tr>
                <th className="w-10 px-4 py-2.5">
                  <input
                    type="checkbox"
                    checked={allChecked}
                    onChange={(e) => setSelectedIds(e.target.checked ? items.map((it) => it.id) : [])}
                    aria-label="Chọn tất cả liên kết"
                    className="size-4 accent-navy"
                  />
                </th>
                <th className="px-4 py-2.5">MSSV</th>
                <th className="px-4 py-2.5">Họ tên</th>
                <th className="px-4 py-2.5">Lớp HC / Khoa</th>
                <th className="px-4 py-2.5">Mã lớp học phần</th>
                <th className="px-4 py-2.5">Môn học</th>
                <th className="px-4 py-2.5 text-right">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {items.map((it) => (
                <tr key={it.id} className="border-t border-slate-100 hover:bg-soft/40">
                  <td className="px-4 py-2.5">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(it.id)}
                      onChange={(e) =>
                        setSelectedIds((prev) =>
                          e.target.checked ? [...prev, it.id] : prev.filter((id) => id !== it.id),
                        )
                      }
                      aria-label={`Chọn ${it.student_code} - ${it.class_code}`}
                      className="size-4 accent-navy"
                    />
                  </td>
                  <td className="px-4 py-2.5 font-semibold text-navy">{it.student_code}</td>
                  <td className="px-4 py-2.5">{it.student_name}</td>
                  <td className="px-4 py-2.5 text-mute">
                    {[it.administrative_class, it.department].filter(Boolean).join(" · ") || "—"}
                  </td>
                  <td className="px-4 py-2.5 font-semibold">{it.class_code}</td>
                  <td className="px-4 py-2.5 text-mute">{it.course_name}</td>
                  <td className="px-4 py-2.5 text-right">
                    <button
                      type="button"
                      onClick={() => handleDeleteOne(it.id, `${it.student_code} – ${it.class_code}`)}
                      className="rounded-lg p-1.5 text-mute hover:bg-red-50 hover:text-red-600"
                      title="Gỡ liên kết"
                    >
                      <I n="trash" s={15} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}

/* ==================== 3. TỰ ĐỘNG XẾP PHÒNG & LƯỚI TKB (OFF-02..OFF-06, BR-01, BR-02) ==================== */
function AssignTab({
  online,
  sessions,
  rooms,
  onReload,
  flash,
}: {
  online: boolean;
  sessions: EnrichedSession[];
  rooms: RoomItem[];
  onReload: () => Promise<void>;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [allocating, setAllocating] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [undoing, setUndoing] = useState(false);
  const [lastAutoAssigned, setLastAutoAssigned] = useState<Array<{ session_id: number; room_id: number }> | null>(null);
  const [allocReport, setAllocReport] = useState<(AllocationRunResponse & { preview: boolean }) | null>(null);
  const [editing, setEditing] = useState<EnrichedSession | null>(null);
  const [selectedRoomId, setSelectedRoomId] = useState<string>("");
  const [onlyFreeFilter, setOnlyFreeFilter] = useState<boolean>(true);
  const [savingManual, setSavingManual] = useState(false);
  const [selectedTableSessionIds, setSelectedTableSessionIds] = useState<number[]>([]);
  const [bulkDeletingSessions, setBulkDeletingSessions] = useState(false);

  // null means all pending sessions; an empty selection must never mean "all".
  const [selection, setSelection] = useState<number[] | null>(null);
  const pending = sessions.filter((s) => !s.room_id);
  const unassignedCount = pending.length;
  const draftSessions = sessions.filter((s) => s.is_published === false);
  const readyToPublish = draftSessions.filter((s) => Boolean(s.room_id));
  const publishedCount = sessions.length - draftSessions.length;
  const targetIds = selection === null ? null : pending.filter((s) => selection.includes(s.id)).map((s) => s.id);
  const targetCount = targetIds?.length ?? unassignedCount;

  useEffect(() => {
    setSelectedTableSessionIds((prev) => prev.filter((id) => sessions.some((s) => s.id === id)));
  }, [sessions]);

  const visibleSessionIds = sessions.map((s) => s.id);
  const allVisibleSessionsSelected =
    visibleSessionIds.length > 0 && visibleSessionIds.every((id) => selectedTableSessionIds.includes(id));

  const toggleSelectAllVisibleSessions = () => {
    if (allVisibleSessionsSelected) {
      setSelectedTableSessionIds((prev) => prev.filter((id) => !visibleSessionIds.includes(id)));
    } else {
      setSelectedTableSessionIds((prev) => Array.from(new Set([...prev, ...visibleSessionIds])));
    }
  };

  const toggleTableSessionSelection = (id: number) => {
    setSelectedTableSessionIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const bulkDeleteSelectedSessions = async () => {
    if (selectedTableSessionIds.length === 0) return;
    if (!online) {
      flash("a", "Chức năng xóa buổi học cần kết nối Backend");
      return;
    }
    const chosen = sessions.filter((s) => selectedTableSessionIds.includes(s.id));
    const publishedChosenCount = chosen.filter((s) => s.is_published !== false).length;
    const sampleLabels = chosen
      .slice(0, 5)
      .map((s) => `${s.class_code} (${s.weekday_label}, ${s.shift_label})`)
      .join(", ");
    const warningPublished =
      publishedChosenCount > 0
        ? `\n\nLưu ý: Có ${publishedChosenCount} buổi đang ở trạng thái Chính thức — Giảng viên và Sinh viên sẽ không còn thấy các buổi này.`
        : "";
    if (
      !window.confirm(
        `Xóa ${chosen.length} buổi học đã chọn (${sampleLabels}${chosen.length > 5 ? "…" : ""})?${warningPublished}\n\nChỉ xóa các buổi khỏi lịch đã xếp (không xóa phòng học hay lớp học phần). Không thể hoàn tác.`,
      )
    ) {
      return;
    }
    setBulkDeletingSessions(true);
    try {
      const res = await apiFetch<{
        deleted_count: number;
        deleted_ids: number[];
        deleted_published_count: number;
        deleted_draft_count: number;
        message: string;
      }>("/api/timetable/sessions/bulk-delete", {
        method: "POST",
        body: JSON.stringify({ session_ids: selectedTableSessionIds }),
      });
      const deletedSet = new Set(res.deleted_ids);
      setSelectedTableSessionIds([]);
      setSelection((prev) => (prev === null ? null : prev.filter((id) => !deletedSet.has(id))));
      setLastAutoAssigned((prev) => {
        if (!prev) return null;
        const remaining = prev.filter((item) => !deletedSet.has(item.session_id));
        return remaining.length > 0 ? remaining : null;
      });
      await onReload();
      flash(res.deleted_count > 0 ? "g" : "a", res.message);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa các buổi học đã chọn");
    } finally {
      setBulkDeletingSessions(false);
    }
  };

  const publishTimetable = async () => {
    if (!online) {
      flash("g", `Đã mô phỏng công bố ${readyToPublish.length} buổi học`);
      return;
    }
    const stillUnassigned = draftSessions.length - readyToPublish.length;
    const msg =
      `Lưu & công bố ${readyToPublish.length} buổi học nháp đã xếp phòng?\n\n` +
      `Sau khi công bố, Giảng viên và Sinh viên sẽ thấy ngay các buổi học này và nhận thông báo chính thức.` +
      (stillUnassigned > 0 ? `\n(${stillUnassigned} buổi chưa có phòng sẽ tiếp tục giữ ở Bản nháp.)` : "");
    if (!window.confirm(msg)) return;
    setPublishing(true);
    try {
      const res = await apiFetch<{
        published_count: number;
        draft_unassigned_count: number;
        message: string;
      }>("/api/timetable/publish", { method: "POST" });
      if (res.published_count > 0) setLastAutoAssigned(null);
      await onReload();
      flash(res.published_count > 0 ? "g" : "a", res.message);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể công bố thời khóa biểu");
    } finally {
      setPublishing(false);
    }
  };

  const runEngine = async (applyToDb: boolean) => {
    if (!online) {
      flash("g", `Thuật toán Best-fit đã xếp thử ${targetCount} buổi học`);
      return;
    }
    setAllocating(true);
    try {
      const res = await apiFetch<AllocationRunResponse>("/api/allocation/run", {
        method: "POST",
        body: JSON.stringify({ session_ids: targetIds, only_unassigned: true, apply: applyToDb }),
      });
      setAllocReport({ ...res, preview: !applyToDb });
      if (applyToDb) {
        if (res.applied && res.assigned.length > 0) {
          setLastAutoAssigned(res.assigned.map((p) => ({ session_id: p.session_id, room_id: p.room_id })));
        }
        await onReload();
        flash(
          res.summary.assigned < res.summary.total ? "a" : "g",
          res.applied ? `Đã gán phòng cho ${res.summary.assigned}/${res.summary.total} buổi học.` : "Không có buổi nào được gán phòng.",
        );
      } else {
        flash("g", `Xem trước Best-fit: Có thể xếp ${res.summary.assigned}/${res.summary.total} buổi chờ xếp phòng.`);
      }
    } catch (err) {
      setAllocReport(null);
      if (err instanceof ApiError && err.status === 409) await onReload();
      flash("r", err instanceof Error ? err.message : "Lỗi chạy thuật toán xếp phòng");
    } finally {
      setAllocating(false);
    }
  };

  const undoLastRun = async () => {
    if (!lastAutoAssigned || lastAutoAssigned.length === 0) return;
    if (!online) {
      flash("a", "Chức năng hoàn tác cần kết nối Backend");
      return;
    }
    if (
      !window.confirm(
        `Hủy kết quả xếp phòng tự động vừa rồi (${lastAutoAssigned.length} buổi)?\n\nCác buổi này (nếu vẫn đang ở Bản nháp) sẽ quay về trạng thái Chờ xếp phòng.`,
      )
    ) {
      return;
    }
    setUndoing(true);
    try {
      const res = await apiFetch<{ reverted_count: number; skipped_count: number; message: string }>(
        "/api/allocation/undo",
        {
          method: "POST",
          body: JSON.stringify({ items: lastAutoAssigned }),
        },
      );
      setLastAutoAssigned(null);
      setAllocReport(null);
      await onReload();
      flash(res.reverted_count > 0 ? "g" : "a", res.message);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể hủy kết quả xếp phòng vừa rồi");
    } finally {
      setUndoing(false);
    }
  };

  const openManualModal = (s: EnrichedSession) => {
    setEditing(s);
    setSelectedRoomId(s.room_id ? String(s.room_id) : "");
  };

  const submitManualChange = async () => {
    if (!editing) return;
    const newRoomId = selectedRoomId ? Number(selectedRoomId) : null;
    const targetRoom = rooms.find((r) => r.id === newRoomId) || null;

    if (targetRoom && editing.student_count > targetRoom.capacity) {
      flash("r", `Phòng ${targetRoom.room_code} không đủ chỗ cho lớp ${editing.class_code}.`);
      return;
    }

    if (!online) {
      flash("g", "Đã mô phỏng cập nhật phòng học");
      setEditing(null);
      return;
    }

    setSavingManual(true);
    try {
      await apiFetch(`/api/timetable/sessions/${editing.id}`, {
        method: "PUT",
        body: JSON.stringify({
          class_id: editing.class_id,
          weekday: editing.weekday,
          start_time: editing.start_time,
          end_time: editing.end_time,
          room_id: newRoomId,
        }),
      });
      await onReload();
      setEditing(null);
      flash("g", `Đã cập nhật phòng ${targetRoom ? targetRoom.room_code : "Chờ xếp"} cho lớp ${editing.class_code}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể đổi phòng do xung đột lịch học");
    } finally {
      setSavingManual(false);
    }
  };

  // Xác định danh sách phòng cho modal đổi phòng thủ công (OFF-04 Smart Filter)
  const candidateRooms = editing
    ? rooms.filter((r) => {
        if (!onlyFreeFilter) return true;
        const occupied = sessions.some(
          (other) =>
            other.id !== editing.id &&
            other.room_id === r.id &&
            other.weekday === editing.weekday &&
            timesOverlap(editing.start_time, editing.end_time, other.start_time, other.end_time),
        );
        return !occupied;
      })
    : [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-[28px] font-bold">Xếp phòng & Lưới Thời khóa biểu</h1>
          <p className="text-sm text-mute">
            Thuật toán <b>Greedy Best-fit</b> ưu tiên lớp khó xếp & thiết bị đặc thù ·{" "}
            <b>{unassignedCount}</b> buổi đang chờ xếp phòng
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Btn v="s" disabled={allocating || !targetCount} loading={allocating} onClick={() => runEngine(false)}>
            Xem trước Best-fit
          </Btn>
          <Btn
            disabled={allocating || !targetCount}
            loading={allocating}
            onClick={() => runEngine(true)}
            className="!bg-amber !text-ink hover:!bg-amber/90"
          >
            <I n="bolt" s={18} />
            Tự động xếp phòng ({targetCount} buổi)
          </Btn>
          {lastAutoAssigned && lastAutoAssigned.length > 0 && (
            <Btn
              v="s"
              disabled={undoing || allocating || publishing}
              loading={undoing}
              onClick={undoLastRun}
              className="!border-red-300 !bg-red-50 !text-red-700 hover:!bg-red-100"
            >
              <I n="hist" s={16} />
              Hủy xếp vừa rồi ({lastAutoAssigned.length})
            </Btn>
          )}
          <Btn
            disabled={publishing || readyToPublish.length === 0}
            loading={publishing}
            onClick={publishTimetable}
          >
            <I n="check" s={18} />
            Lưu & công bố ({readyToPublish.length})
          </Btn>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <Chip t="g">Đã công bố: {publishedCount} buổi</Chip>
        <Chip t={draftSessions.length > 0 ? "y" : "x"}>Bản nháp: {draftSessions.length} buổi</Chip>
        {readyToPublish.length > 0 && (
          <Chip t="b">Sẵn sàng công bố: {readyToPublish.length} buổi</Chip>
        )}
      </div>

      {draftSessions.length > 0 && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm text-amber-950">
          <span>
            Đang có <b>{draftSessions.length}</b> buổi học ở trạng thái <b>Bản nháp</b> (Giảng viên & Sinh viên chưa nhìn thấy).{" "}
            {readyToPublish.length > 0
              ? `Nhấn “Lưu & công bố” để phát hành ${readyToPublish.length} buổi đã xếp phòng.`
              : "Hãy xếp phòng cho các buổi nháp trước khi công bố."}
          </span>
        </div>
      )}

      <fieldset disabled={allocating} className="space-y-2 text-sm">
        <label className="flex items-center gap-2">
          <input type="checkbox" checked={selection !== null} onChange={(event) => {
            setSelection(event.target.checked ? [] : null);
            setAllocReport(null);
          }} />
          Chỉ xếp các buổi được chọn
        </label>
        {selection !== null && (
          <div className="flex max-h-48 flex-wrap gap-2 overflow-y-auto">
            {pending.map((s) => (
              <label key={s.id} className="flex items-center gap-2 rounded-lg bg-white px-3 py-2">
                <input type="checkbox" checked={selection.includes(s.id)} onChange={(event) => {
                  setSelection(event.target.checked ? [...selection, s.id] : selection.filter((id) => id !== s.id));
                  setAllocReport(null);
                }} />
                {s.class_code} · {s.weekday_label} · {s.time_range}
              </label>
            ))}
            {!pending.length && <p>Không có buổi chờ xếp phòng.</p>}
          </div>
        )}
      </fieldset>

      {/* Báo cáo kết quả chạy Auto Allocation Engine (OFF-02) */}
      {allocReport && (
        <Card className="border-2 border-brand/30 bg-blue-50/40 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-bold text-navy">
              {allocReport.applied ? "✅ Đã áp dụng kết quả Tự động xếp phòng" : allocReport.preview ? "🔍 Kết quả Xem trước (Chưa lưu DB)" : "Không có thay đổi phòng học"}
            </h2>
            <div className="flex flex-wrap gap-2">
              <Chip t="g">Xếp thành công: {allocReport.summary.assigned}/{allocReport.summary.total}</Chip>
              <Chip t={allocReport.summary.unassigned > 0 ? "r" : "b"}>
                Thiếu phòng: {allocReport.summary.unassigned}
              </Chip>
              <Chip t="b">Ghế trống dư: {allocReport.summary.total_wasted_seats}</Chip>
            </div>
          </div>

          {allocReport.assigned.length > 0 && (
            <div className="flex flex-wrap gap-2 text-xs">
              {allocReport.assigned.map((p) => (
                <span key={p.session_id} className="rounded-lg bg-white px-2.5 py-1 font-medium shadow-xs">
                  <b>{p.class_code}</b> → <span className="font-bold text-green-700">{p.room_code}</span>{" "}
                  <span className="text-mute">(dư {p.wasted_seats} ghế)</span>
                </span>
              ))}
            </div>
          )}

          {(allocReport.unassigned.length > 0 || allocReport.invalid.length > 0) && (
            <div className="rounded-xl bg-red-50 p-3 text-xs text-red-800 space-y-1">
              <b>Danh sách lớp chưa xếp được phòng & nguyên nhân:</b>
              {[...allocReport.unassigned, ...allocReport.invalid].map((u) => (
                <p key={u.session_id}>
                  • <b>{u.class_code}</b>: {u.reasons.map((r) => r.message).join("; ")}
                </p>
              ))}
            </div>
          )}
        </Card>
      )}

      {/* Thanh chuyển đổi chế độ xem + Chú giải trạng thái màu chuẩn OFF-03 */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex rounded-xl bg-white p-1 shadow-sm">
          {[
            ["grid", "Ma trận Thứ × Ca"],
            ["table", "Danh sách & Điều chỉnh nhanh"],
          ].map(([k, label]) => (
            <button
              key={k}
              onClick={() => setViewMode(k as "grid" | "table")}
              className={`rounded-lg px-3.5 py-1.5 text-sm font-medium ${viewMode === k ? "bg-navy text-white" : "text-mute"}`}
            >
              {label}
            </button>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-3 text-xs font-medium text-mute">
          <span className="flex items-center gap-1.5">
            <i className="inline-block size-3 rounded bg-green-500" />
            Xếp chuẩn (Đủ chỗ)
          </span>
          <span className="flex items-center gap-1.5">
            <i className="inline-block size-3 rounded bg-amber-400" />
            Cảnh báo quá tải
          </span>
          <span className="flex items-center gap-1.5">
            <i className="inline-block size-3 rounded bg-slate-400" />
            Chờ xếp phòng
          </span>
        </div>
      </div>

      {viewMode === "grid" ? (
        <Card className="overflow-x-auto !p-4">
          <table className="w-full min-w-[880px] border-collapse text-left text-xs">
            <thead>
              <tr>
                <th className="w-28 rounded-tl-xl bg-soft p-2.5 font-semibold text-ink">Ca / Thứ</th>
                {WEEKDAYS.map((w) => (
                  <th key={w.v} className="bg-soft p-2.5 text-center font-semibold text-ink">
                    {w.l}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {SHIFTS.slice(0, 5).map((sh) => (
                <tr key={sh.n} className="border-t border-slate-200 align-top">
                  <td className="bg-soft/40 p-2.5">
                    <b className="text-sm text-navy">{sh.name}</b>
                    <span className="block text-[11px] text-mute">{sh.periods}</span>
                    <span className="block text-[11px] text-mute">{sh.short}</span>
                  </td>
                  {WEEKDAYS.map((w) => {
                    const cellSessions = sessions.filter((s) => s.weekday === w.v && (s.shift || 1) === sh.n);
                    return (
                      <td key={w.v} className="min-w-[135px] border-l border-slate-100 p-2 space-y-2">
                        {cellSessions.length === 0 ? (
                          <div className="h-14 rounded-lg border border-dashed border-slate-200/80" />
                        ) : (
                          cellSessions.map((cs) => {
                            const style =
                              cs.status === "OVERLOADED"
                                ? "border-amber-500 bg-amber-50 text-amber-950"
                                : cs.status === "ASSIGNED"
                                  ? "border-green-600 bg-green-50 text-green-950"
                                  : "border-slate-400 bg-slate-100 text-slate-800";
                            return (
                              <button
                                key={cs.id}
                                type="button"
                                onClick={() => openManualModal(cs)}
                                className={`block w-full rounded-xl border-l-4 p-2 text-left transition hover:shadow-md ${style}`}
                              >
                                <div className="flex items-center justify-between gap-1">
                                  <b className="truncate">{cs.class_code}</b>
                                  <span className="shrink-0 rounded bg-white/80 px-1.5 py-0.5 text-[11px] font-bold">
                                    {cs.room_code || "Chờ xếp"}
                                  </span>
                                </div>
                                <p className="mt-0.5 truncate font-medium">{cs.course_name}</p>
                                <p className="mt-0.5 flex items-center justify-between gap-1 text-[11px] opacity-80">
                                  <span className="truncate">
                                    {cs.student_count} SV{cs.room_capacity ? `/${cs.room_capacity}` : ""} · {cs.lecturer}
                                  </span>
                                  {cs.is_published === false && (
                                    <span className="shrink-0 rounded bg-amber-200 px-1.5 py-0.5 text-[10px] font-bold text-amber-950">
                                      Nháp
                                    </span>
                                  )}
                                </p>
                              </button>
                            );
                          })
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ) : (
        <Card className="overflow-x-auto !p-0">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 px-4 py-3">
            <Chip t="b">Hiển thị {sessions.length} buổi học</Chip>
            <div className="flex flex-wrap items-center gap-2">
              {selectedTableSessionIds.length > 0 && (
                <>
                  <Btn v="g" className="!h-9 !px-3 !text-xs" onClick={() => setSelectedTableSessionIds([])}>
                    Bỏ chọn
                  </Btn>
                  <Btn
                    v="s"
                    loading={bulkDeletingSessions}
                    onClick={bulkDeleteSelectedSessions}
                    className="!h-9 !border-red-300 !bg-red-50 !px-3 !text-xs !text-red-700 hover:!bg-red-100"
                  >
                    <I n="trash" s={14} />
                    Xóa đã chọn ({selectedTableSessionIds.length})
                  </Btn>
                </>
              )}
            </div>
          </div>
          <table className="w-full min-w-[860px] text-left text-sm">
            <thead className="bg-soft text-xs uppercase text-mute">
              <tr>
                <th className="w-11 px-4 py-3">
                  <input
                    type="checkbox"
                    aria-label="Chọn tất cả buổi học đang hiển thị"
                    checked={allVisibleSessionsSelected}
                    onChange={toggleSelectAllVisibleSessions}
                    disabled={sessions.length === 0}
                    className="size-4 accent-navy"
                  />
                </th>
                <th className="px-4 py-3">Mã lớp</th>
                <th className="px-4 py-3">Môn học</th>
                <th className="px-4 py-3">Giảng viên</th>
                <th className="px-4 py-3">Sĩ số / Yêu cầu</th>
                <th className="px-4 py-3">Thứ & Ca</th>
                <th className="px-4 py-3">Phòng hiện tại</th>
                <th className="px-4 py-3">Thao tác</th>
              </tr>
            </thead>
            <tbody>
              {sessions.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-6">
                    <Empty
                      t="Chưa có buổi học nào"
                      d="Hãy import file thời khóa biểu để bắt đầu xếp phòng."
                    />
                  </td>
                </tr>
              ) : (
                sessions.map((s) => {
                  const checked = selectedTableSessionIds.includes(s.id);
                  return (
                    <tr key={s.id} className={`border-t border-slate-100 ${checked ? "bg-blue-50/40" : ""}`}>
                      <td className="px-4 py-3">
                        <input
                          type="checkbox"
                          aria-label={`Chọn buổi ${s.class_code} ${s.weekday_label} ${s.shift_label}`}
                          checked={checked}
                          onChange={() => toggleTableSessionSelection(s.id)}
                          className="size-4 accent-navy"
                        />
                      </td>
                      <td className="px-4 py-3 font-semibold text-navy">{s.class_code}</td>
                      <td className="px-4 py-3">{s.course_name}</td>
                      <td className="px-4 py-3">{s.lecturer}</td>
                      <td className="px-4 py-3 text-xs">
                        <b>{s.student_count} SV</b> · {roomTypeLabel(s.required_room_type)}
                        {s.required_equipment && <span className="block text-mute">{s.required_equipment}</span>}
                      </td>
                      <td className="px-4 py-3">
                        {s.weekday_label} · {s.shift_label}
                        <span className="block text-xs text-mute">{s.time_range}</span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex flex-wrap items-center gap-1.5">
                          {s.room_code ? (
                            <Chip t={s.status === "OVERLOADED" ? "y" : "g"}>
                              {s.room_code} ({s.room_capacity} chỗ)
                            </Chip>
                          ) : (
                            <Chip t="x">Chờ xếp phòng</Chip>
                          )}
                          {s.is_published === false ? (
                            <Chip t="y">Nháp</Chip>
                          ) : (
                            <Chip t="b">Chính thức</Chip>
                          )}
                        </div>
                      </td>
                      <td className="px-4 py-3">
                        <Btn v="s" className="!h-9 !px-3 !text-xs" onClick={() => openManualModal(s)}>
                          Đổi phòng
                        </Btn>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </Card>
      )}

      {/* Modal Điều chỉnh phòng thủ công với Smart Filter (OFF-04, OFF-05, OFF-06) */}
      {editing && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-ink/50 p-4" onClick={() => setEditing(null)}>
          <Card className="w-full max-w-lg space-y-4" >
            <div onClick={(e) => e.stopPropagation()} className="space-y-4">
              <div className="flex items-start justify-between">
                <div>
                  <h2 className="text-xl font-bold">Điều chỉnh xếp phòng thủ công</h2>
                  <p className="text-sm text-mute">
                    {editing.class_code} · {editing.course_name} ({editing.student_count} SV) — {editing.weekday_label} ({editing.time_range})
                  </p>
                </div>
                <button onClick={() => setEditing(null)} className="rounded-lg p-1.5 hover:bg-soft">
                  <I n="x" />
                </button>
              </div>

              <label className="flex items-center gap-2 rounded-xl bg-blue-50/70 p-3 text-xs font-medium text-navy">
                <input
                  type="checkbox"
                  checked={onlyFreeFilter}
                  onChange={(e) => setOnlyFreeFilter(e.target.checked)}
                  className="size-4 accent-navy"
                />
                Bộ lọc thông minh: Chỉ hiển thị phòng đang thực sự còn trống trong ca này
              </label>

              <Field label="Chọn phòng học phân bổ">
                <select
                  className={inp}
                  value={selectedRoomId}
                  onChange={(e) => {
                    setSelectedRoomId(e.target.value);
                  }}
                >
                  <option value="">— Bỏ gán phòng (Đưa về Chờ xếp phòng) —</option>
                  {candidateRooms.map((r) => (
                    <option key={r.id} value={r.id} disabled={r.capacity < editing.student_count}>
                      {r.room_code} ({r.building}) · {r.capacity} chỗ · {roomTypeLabel(r.room_type)}
                      {r.capacity < editing.student_count ? " ⚠️ Quá tải sĩ số" : ""}
                    </option>
                  ))}
                </select>
              </Field>

              <div className="flex justify-end gap-2 pt-2">
                <Btn v="s" onClick={() => setEditing(null)}>
                  Hủy
                </Btn>
                <Btn loading={savingManual} onClick={submitManualChange}>
                  Lưu thay đổi
                </Btn>
              </div>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

/* ==================== 4. XÉT DUYỆT ĐƠN ĐỔI PHÒNG & ĐẶT PHÒNG (OFF-07) ==================== */
function ApproveTab({
  online,
  onReload,
  flash,
}: {
  online: boolean;
  onReload: () => Promise<void>;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [reqs, setReqs] = useState<ChangeRequestItem[]>([]);
  const [bookings, setBookings] = useState<BookingItem[]>([]);
  const [tab, setTab] = useState<"ALL" | "PENDING" | "APPROVED" | "REJECTED">("ALL");
  const [rejectModal, setRejectModal] = useState<ChangeRequestItem | null>(null);
  const [rejectReason, setRejectReason] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);

  const loadData = async () => {
    if (!online) return;
    try {
      const [cr, bk] = await Promise.all([
        apiFetch<ChangeRequestItem[]>("/api/change-requests"),
        apiFetch<BookingItem[]>("/api/bookings"),
      ]);
      setReqs(cr);
      setBookings(bk);
    } catch {
      // Ignore
    }
  };

  useEffect(() => {
    loadData();
  }, [online]);

  const handleReview = async (item: ChangeRequestItem, action: "APPROVE" | "REJECT", reason?: string) => {
    if (!online) return;
    setBusyId(item.id);
    try {
      await apiFetch(`/api/change-requests/${item.id}/review`, {
        method: "POST",
        body: JSON.stringify({ action, reject_reason: reason }),
      });
      await loadData();
      await onReload();
      setRejectModal(null);
      setRejectReason("");
      flash("g", action === "APPROVE" ? `Đã duyệt đổi sang phòng ${item.requested_room_code}` : "Đã từ chối đơn đổi phòng");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) await loadData();
      flash("r", err instanceof Error ? err.message : "Xử lý đơn thất bại");
    } finally {
      setBusyId(null);
    }
  };

  const [reviewingBooking, setReviewingBooking] = useState(false);

  const handleBookingReview = async (b: BookingItem, action: "APPROVE" | "REJECT") => {
    if (!online) return;
    setReviewingBooking(true);
    try {
      await apiFetch(`/api/bookings/${b.id}/review`, {
        method: "POST",
        body: JSON.stringify({ action }),
      });
      await loadData();
      flash("g", action === "APPROVE" ? "Đã duyệt yêu cầu đặt phòng" : "Đã từ chối đặt phòng");
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) await loadData();
      flash("r", err instanceof Error ? err.message : "Lỗi xử lý");
    } finally {
      setReviewingBooking(false);
    }
  };

  const filtered = reqs.filter((r) => tab === "ALL" || r.status === tab);
  const statusChip: Record<string, { t: string; l: string }> = {
    PENDING: { t: "y", l: "Chờ duyệt" },
    APPROVED: { t: "g", l: "Đã duyệt" },
    REJECTED: { t: "r", l: "Từ chối" },
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[28px] font-bold">Xét duyệt Đơn xin đổi phòng</h1>
        <p className="text-sm text-mute">Khi bấm Duyệt, hệ thống tự động kiểm tra xung đột lịch, đổi phòng TKB và gửi thông báo</p>
      </div>

      <div className="flex flex-wrap gap-1 rounded-xl bg-white p-1 shadow-sm w-fit">
        {[
          ["ALL", "Tất cả"],
          ["PENDING", "Chờ duyệt"],
          ["APPROVED", "Đã duyệt"],
          ["REJECTED", "Từ chối"],
        ].map(([k, l]) => (
          <button
            key={k}
            onClick={() => setTab(k as typeof tab)}
            className={`rounded-lg px-3.5 py-1.5 text-sm font-medium ${tab === k ? "bg-navy text-white" : "text-mute"}`}
          >
            {l}
          </button>
        ))}
      </div>

      <Card className="overflow-x-auto !p-0">
        {filtered.length === 0 ? (
          <Empty t="Không có đơn xin đổi phòng nào" d="Các đơn do Giảng viên gửi sẽ hiển thị tại đây." />
        ) : (
          <table className="w-full min-w-[880px] text-left text-sm">
            <thead className="bg-soft text-xs uppercase text-mute">
              <tr>
                <th className="px-4 py-3">Giảng viên</th>
                <th className="px-4 py-3">Lớp & Buổi dạy</th>
                <th className="px-4 py-3">Phòng cũ → Đề nghị</th>
                <th className="px-4 py-3">Lý do</th>
                <th className="px-4 py-3">Trạng thái</th>
                <th className="px-4 py-3">Hành động</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((r) => (
                <tr key={r.id} className="border-t border-slate-100">
                  <td className="px-4 py-3 font-semibold">{r.lecturer_name}</td>
                  <td className="px-4 py-3">
                    <b className="text-navy">{r.class_code}</b> ({r.student_count} SV)
                    <span className="block text-xs text-mute">
                      {r.weekday_label} · {r.time_range}
                    </span>
                  </td>
                  <td className="px-4 py-3">
                    <span className="text-mute">{r.old_room_code}</span> →{" "}
                    <b className="text-navy">{r.requested_room_code}</b> ({r.requested_room_capacity} chỗ)
                  </td>
                  <td className="max-w-[260px] px-4 py-3 text-xs text-mute">
                    {r.reason}
                    {r.reject_reason && <span className="mt-1 block font-semibold text-red-600">Lý do từ chối: {r.reject_reason}</span>}
                  </td>
                  <td className="px-4 py-3">
                    <Chip t={statusChip[r.status]?.t || "x"}>{statusChip[r.status]?.l || r.status}</Chip>
                  </td>
                  <td className="px-4 py-3">
                    {r.status === "PENDING" && (
                      <div className="flex gap-2">
                        <Btn
                          className="!h-8 !bg-green-600 !px-3 !text-xs hover:!bg-green-700"
                          loading={busyId === r.id}
                          disabled={busyId === r.id || r.student_count > r.requested_room_capacity}
                          onClick={() => handleReview(r, "APPROVE")}
                        >
                          {r.student_count > r.requested_room_capacity ? "Không đủ chỗ" : "Duyệt"}
                        </Btn>
                        <Btn
                          v="s"
                          className="!h-8 !border-red-300 !px-3 !text-xs !text-red-700"
                          disabled={busyId === r.id}
                          onClick={() => {
                            setRejectModal(r);
                            setRejectReason("");
                          }}
                        >
                          Từ chối
                        </Btn>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>

      {/* Yêu cầu đặt phòng học nhóm từ Sinh viên */}
      {bookings.filter((b) => b.status === "PENDING").length > 0 && (
        <Card className="space-y-3">
          <h2 className="text-lg font-semibold">Yêu cầu đặt phòng học nhóm / tự học đang chờ duyệt</h2>
          {bookings
            .filter((b) => b.status === "PENDING")
            .map((b) => (
              <div key={b.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-100 p-3 text-sm">
                <div>
                  <b>{b.room_label}</b> · {b.use_date} ({b.shift_label}) · {b.attendee_count} người
                  <p className="text-xs text-mute">
                    Người gửi: {b.requester_name} — Mục đích: {b.purpose}
                  </p>
                </div>
                <div className="flex gap-2">
                  <Btn className="!h-8 !bg-green-600 !px-3 !text-xs" disabled={reviewingBooking} onClick={() => handleBookingReview(b, "APPROVE")}>
                    Duyệt mượn
                  </Btn>
                  <Btn v="s" className="!h-8 !px-3 !text-xs !text-red-600" disabled={reviewingBooking} onClick={() => handleBookingReview(b, "REJECT")}>
                    Từ chối
                  </Btn>
                </div>
              </div>
            ))}
        </Card>
      )}

      {/* Modal bắt buộc nhập lý do từ chối (OFF-07) */}
      {rejectModal && (
        <div className="fixed inset-0 z-50 grid place-items-center bg-ink/50 p-4">
          <Card className="w-full max-w-md space-y-4">
            <h2 className="text-lg font-bold">Từ chối đơn đổi phòng ({rejectModal.class_code})</h2>
            <Field label="Lý do từ chối (Bắt buộc)">
              <textarea
                rows={3}
                className={`${inp} h-auto py-2`}
                value={rejectReason}
                onChange={(e) => setRejectReason(e.target.value)}
                placeholder="VD: Phòng A2-305 đang bảo trì hệ thống âm thanh vào chiều Thứ 2..."
              />
            </Field>
            <div className="flex justify-end gap-2">
              <Btn v="s" onClick={() => setRejectModal(null)}>
                Hủy
              </Btn>
              <Btn
                className="!bg-red-600 hover:!bg-red-700"
                disabled={rejectReason.trim().length < 4}
                loading={busyId === rejectModal.id}
                onClick={() => handleReview(rejectModal, "REJECT", rejectReason)}
              >
                Xác nhận từ chối
              </Btn>
            </div>
          </Card>
        </div>
      )}
    </div>
  );
}

/* ==================== 5. QUẢN LÝ DANH MỤC PHÒNG & LỚP HỌC PHẦN (ADM-02) ==================== */
function CatalogTab({
  online,
  rooms,
  onReload,
  flash,
}: {
  online: boolean;
  rooms: RoomItem[];
  onReload: () => Promise<void>;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [sub, setSub] = useState<"rooms" | "classes">("rooms");
  const [classes, setClasses] = useState<CourseClassItem[]>([]);

  const [rCode, setRCode] = useState("");
  const [rNumber, setRNumber] = useState("");
  const [rBld, setRBld] = useState("Tòa A1");
  const [rCap, setRCap] = useState("50");
  const [rType, setRType] = useState("classroom");
  const [rEq, setREq] = useState("Máy chiếu, Điều hòa, Wi-Fi");
  const [roomFile, setRoomFile] = useState<File | null>(null);
  const [importingRooms, setImportingRooms] = useState(false);
  const [roomSearch, setRoomSearch] = useState("");
  const [selectedRoomIds, setSelectedRoomIds] = useState<number[]>([]);
  const [bulkDeletingRooms, setBulkDeletingRooms] = useState(false);

  const [cCode, setCCode] = useState("");
  const [cName, setCName] = useState("");
  const [cLec, setCLec] = useState("");
  const [cCount, setCCount] = useState("45");
  const [cType, setCType] = useState("classroom");
  const [cEq, setCEq] = useState("Máy chiếu");
  const [cWd, setCWd] = useState("2");
  const [cShift, setCShift] = useState("1");

  const [editingRoom, setEditingRoom] = useState<RoomItem | null>(null);
  const [roomForm, setRoomForm] = useState({
    room_code: "",
    room_number: "",
    building: "",
    floor: "",
    capacity: "40",
    room_type: "classroom",
    equipment: "",
  });
  const [savingRoom, setSavingRoom] = useState(false);

  const [editingClass, setEditingClass] = useState<CourseClassItem | null>(null);
  const [classForm, setClassForm] = useState({
    class_code: "",
    course_name: "",
    lecturer: "",
    student_count: "40",
    required_room_type: "classroom",
    required_equipment: "",
  });
  const [savingClass, setSavingClass] = useState(false);

  const [history, setHistory] = useState<CatalogHistoryItem[]>([]);
  const [histFilter, setHistFilter] = useState<"ALL" | "ROOM" | "CLASS">("ALL");
  const [loadingHist, setLoadingHist] = useState(false);

  const loadHistory = async () => {
    if (!online) return;
    setLoadingHist(true);
    try {
      const qs = histFilter === "ALL" ? "?limit=50" : `?entity_type=${histFilter}&limit=50`;
      const rows = await apiFetch<CatalogHistoryItem[]>(`/api/catalog/history${qs}`);
      setHistory(rows);
    } catch {
      // Ignore transient error
    } finally {
      setLoadingHist(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [online, histFilter]);

  const loadClasses = async () => {
    if (!online) return;
    try {
      const list = await apiFetch<CourseClassItem[]>("/api/classes");
      setClasses(list);
    } catch {
      // Ignore
    }
  };

  useEffect(() => {
    loadClasses();
  }, [online]);

  const addRoom = async () => {
    if (!rCode.trim()) {
      flash("a", "Vui lòng nhập mã phòng");
      return;
    }
    const roomNumber = rNumber.trim() ? Number(rNumber) : null;

    if (
      roomNumber !== null &&
      (!Number.isInteger(roomNumber) || roomNumber <= 0)
    ) {
      flash("a", "Số phòng phải là số nguyên dương");
      return;
    }
    try {
      await apiFetch("/api/rooms", {
        method: "POST",
        body: JSON.stringify({
          room_code: rCode.trim(),
          room_number: roomNumber,
          building: rBld.trim(),
          capacity: Number(rCap) || 40,
          room_type: rType,
          equipment: rEq.trim() || null,
        }),
      });
      setRCode("");
      setRNumber("");
      await onReload();
      await loadHistory();
      flash("g", `Đã thêm phòng học ${rCode.trim()}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể tạo phòng");
    }
  };

  const openEditRoom = (r: RoomItem) => {
    setEditingRoom(r);
    setRoomForm({
      room_code: r.room_code,
      room_number: r.room_number != null ? String(r.room_number) : "",
      building: r.building,
      floor: r.floor !== null && r.floor !== undefined ? String(r.floor) : "",
      capacity: String(r.capacity),
      room_type: r.room_type,
      equipment: r.equipment || "",
    });
  };

  const saveEditRoom = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingRoom) return;
    const cap = Number(roomForm.capacity);
    const roomNumber = roomForm.room_number.trim()
      ? Number(roomForm.room_number)
      : null;
    if (
      !roomForm.room_code.trim() ||
      !roomForm.building.trim() ||
      !Number.isInteger(cap) ||
      cap <= 0 ||
      (roomNumber !== null &&
        (!Number.isInteger(roomNumber) || roomNumber <= 0))
    ) {
      flash("a", "Vui lòng nhập mã phòng, tòa nhà, sức chứa và số phòng hợp lệ");
      return;
    }
    if (!online) {
      flash("a", "Chức năng sửa phòng cần kết nối Backend");
      return;
    }
    setSavingRoom(true);
    try {
      await apiFetch(`/api/rooms/${editingRoom.id}`, {
        method: "PUT",
        body: JSON.stringify({
          room_code: roomForm.room_code.trim(),
          room_number: roomNumber,
          building: roomForm.building.trim(),
          floor: roomForm.floor.trim() ? Number(roomForm.floor) : null,
          capacity: cap,
          room_type: roomForm.room_type,
          equipment: roomForm.equipment.trim() || null,
        }),
      });
      setEditingRoom(null);
      await onReload();
      await loadHistory();
      flash("g", `Đã cập nhật phòng ${roomForm.room_code.trim()}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể cập nhật phòng");
    } finally {
      setSavingRoom(false);
    }
  };

  const openEditClass = (c: CourseClassItem) => {
    setEditingClass(c);
    setClassForm({
      class_code: c.class_code,
      course_name: c.course_name,
      lecturer: c.lecturer || "",
      student_count: String(c.student_count),
      required_room_type: c.required_room_type,
      required_equipment: c.required_equipment || "",
    });
  };

  const saveEditClass = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!editingClass) return;
    const sc = Number(classForm.student_count);
    if (!classForm.class_code.trim() || !classForm.course_name.trim() || !Number.isInteger(sc) || sc <= 0) {
      flash("a", "Vui lòng nhập đầy đủ mã lớp, tên môn và sĩ số hợp lệ");
      return;
    }
    if (!online) {
      flash("a", "Chức năng sửa lớp cần kết nối Backend");
      return;
    }
    setSavingClass(true);
    try {
      await apiFetch(`/api/classes/${editingClass.id}`, {
        method: "PUT",
        body: JSON.stringify({
          class_code: classForm.class_code.trim(),
          course_name: classForm.course_name.trim(),
          lecturer: classForm.lecturer.trim() || null,
          student_count: sc,
          required_room_type: classForm.required_room_type,
          required_equipment: classForm.required_equipment.trim() || null,
        }),
      });
      setEditingClass(null);
      await loadClasses();
      await onReload();
      await loadHistory();
      flash("g", `Đã cập nhật lớp ${classForm.class_code.trim()}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể cập nhật lớp học phần");
    } finally {
      setSavingClass(false);
    }
  };

  const removeClass = async (id: number, code: string) => {
    try {
      await apiFetch(`/api/classes/${id}`, { method: "DELETE" });
      await loadClasses();
      await onReload();
      await loadHistory();
      flash("g", `Đã xóa lớp ${code}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa lớp học phần");
    }
  };

  useEffect(() => {
    setSelectedRoomIds((prev) => prev.filter((id) => rooms.some((r) => r.id === id)));
  }, [rooms]);

  const normalizedRoomSearch = roomSearch.trim().toLowerCase();
  const filteredRooms = normalizedRoomSearch
    ? rooms.filter((r) =>
        [r.room_code,r.room_number ?? "", r.building, roomTypeLabel(r.room_type), r.equipment || ""]
          .join(" ")
          .toLowerCase()
          .includes(normalizedRoomSearch),
      )
    : rooms;
  const visibleRoomIds = filteredRooms.map((r) => r.id);
  const allVisibleSelected =
    visibleRoomIds.length > 0 && visibleRoomIds.every((id) => selectedRoomIds.includes(id));

  const toggleSelectAllVisibleRooms = () => {
    if (allVisibleSelected) {
      setSelectedRoomIds((prev) => prev.filter((id) => !visibleRoomIds.includes(id)));
    } else {
      setSelectedRoomIds((prev) => Array.from(new Set([...prev, ...visibleRoomIds])));
    }
  };

  const toggleRoomSelection = (id: number) => {
    setSelectedRoomIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const bulkDeleteSelectedRooms = async () => {
    if (selectedRoomIds.length === 0) return;
    if (!online) {
      flash("a", "Chức năng xóa phòng cần kết nối Backend");
      return;
    }
    const sampleCodes = rooms
      .filter((r) => selectedRoomIds.includes(r.id))
      .slice(0, 5)
      .map((r) => r.room_code)
      .join(", ");
    if (
      !window.confirm(
        `Xóa ${selectedRoomIds.length} phòng học đã chọn (${sampleCodes}${selectedRoomIds.length > 5 ? "…" : ""})?\n\nCác phòng đang có lịch trong thời khóa biểu sẽ tự động được bỏ qua. Không thể hoàn tác.`,
      )
    ) {
      return;
    }
    setBulkDeletingRooms(true);
    try {
      const res = await apiFetch<{
        deleted_count: number;
        blocked_codes: string[];
        message: string;
      }>("/api/rooms/bulk-delete", {
        method: "POST",
        body: JSON.stringify({ room_ids: selectedRoomIds }),
      });
      setSelectedRoomIds([]);
      await onReload();
      await loadHistory();
      flash(res.blocked_codes.length > 0 ? "a" : "g", res.message);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa các phòng đã chọn");
    } finally {
      setBulkDeletingRooms(false);
    }
  };

  const removeRoom = async (id: number, code: string) => {
    try {
      await apiFetch(`/api/rooms/${id}`, { method: "DELETE" });
      await onReload();
      await loadHistory();
      flash("g", `Đã xóa phòng ${code}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa phòng");
    }
  };

  const importRoomCatalog = async () => {
    if (!roomFile) {
      flash("a", "Chọn file danh sách phòng .xlsx trước khi nhập");
      return;
    }
    if (!online) {
      flash("a", "Chức năng import phòng cần kết nối Backend");
      return;
    }
    setImportingRooms(true);
    try {
      const formData = new FormData();
      formData.append("file", roomFile);
      const result = await apiFetch<{
        imported_count: number;
        skipped_count: number;
      }>("/api/rooms/import", { method: "POST", body: formData });
      setRoomFile(null);
      await onReload();
      await loadHistory();
      flash(
        "g",
        `Đã nhập ${result.imported_count} phòng học; bỏ qua ${result.skipped_count} mã đã có`,
      );
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể nhập danh sách phòng");
    } finally {
      setImportingRooms(false);
    }
  };

  const addClassAndSession = async () => {
    if (!cCode.trim() || !cName.trim()) {
      flash("a", "Vui lòng nhập Mã lớp và Tên môn học");
      return;
    }
    try {
      const created = await apiFetch<CourseClassItem>("/api/classes", {
        method: "POST",
        body: JSON.stringify({
          class_code: cCode.trim(),
          course_name: cName.trim(),
          lecturer: cLec.trim() || null,
          student_count: Number(cCount) || 40,
          required_room_type: cType,
          required_equipment: cEq.trim() || null,
        }),
      });
      const sh = SHIFTS.find((x) => x.n === Number(cShift)) || SHIFTS[0];
      await apiFetch("/api/timetable/sessions", {
        method: "POST",
        body: JSON.stringify({
          class_id: created.id,
          weekday: Number(cWd),
          start_time: sh.start,
          end_time: sh.end,
          room_id: null,
        }),
      });
      setCCode("");
      setCName("");
      await loadClasses();
      await onReload();
      await loadHistory();
      flash("g", `Đã tạo lớp ${created.class_code} và đưa vào danh sách Chờ xếp phòng!`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể tạo lớp học phần");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-[28px] font-bold">Danh mục Phòng học & Lớp học phần</h1>
        <div className="flex rounded-xl bg-white p-1 shadow-sm">
          <button
            onClick={() => setSub("rooms")}
            className={`rounded-lg px-4 py-1.5 text-sm font-medium ${sub === "rooms" ? "bg-navy text-white" : "text-mute"}`}
          >
            Phòng học ({rooms.length})
          </button>
          <button
            onClick={() => setSub("classes")}
            className={`rounded-lg px-4 py-1.5 text-sm font-medium ${sub === "classes" ? "bg-navy text-white" : "text-mute"}`}
          >
            Lớp học phần ({classes.length})
          </button>
        </div>
      </div>

      {sub === "rooms" ? (
        <>
          <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
            <Field label="Mã phòng">
              <input className={inp} value={rCode} onChange={(e) => setRCode(e.target.value)} placeholder="VD: B1-302" />
            </Field>

            <Field label="Số phòng">
              <input
                type="number"
                min={1}
                className={inp}
                value={rNumber}
                onChange={(e) => setRNumber(e.target.value)}
                placeholder="VD: 704"
              />
            </Field>
            <Field label="Tòa nhà">
              <input className={inp} value={rBld} onChange={(e) => setRBld(e.target.value)} />
            </Field>
            <Field label="Sức chứa">
              <input type="number" className={inp} value={rCap} onChange={(e) => setRCap(e.target.value)} />
            </Field>
            <Field label="Loại phòng">
              <select className={inp} value={rType} onChange={(e) => setRType(e.target.value)}>
                <option value="classroom">Lý thuyết tiêu chuẩn</option>
                <option value="lab">Phòng Lab máy tính</option>
                <option value="hall">Giảng đường bậc thang</option>
                <option value="group">Phòng học nhóm</option>
              </select>
            </Field>
            <Field label="Thiết bị">
              <input className={inp} value={rEq} onChange={(e) => setREq(e.target.value)} />
            </Field>
            <div className="flex items-end">
              <Btn className="w-full" onClick={addRoom}>
                <I n="plus" s={16} />
                Thêm phòng
              </Btn>
            </div>
          </Card>

          <Card className="space-y-3">
            <h2 className="font-semibold">Nhập danh sách phòng VJU</h2>
            <p className="text-sm text-mute">
              Chọn file có worksheet <b>Du lieu</b>. Hỗ trợ đọc thêm 2 cột tùy chọn <b>Sức chứa</b> (<code>suc_chua</code> / <code>capacity</code>) và{" "}
              <b>Thiết bị</b> (<code>thiet_bi</code> / <code>equipment</code>). Mã phòng đã tồn tại sẽ được giữ nguyên.
            </p>
            <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
              <Field label="File danh sách phòng (.xlsx)">
                <input
                  type="file"
                  accept=".xlsx"
                  className={`${inp} h-auto py-2`}
                  onChange={(event) => setRoomFile(event.target.files?.[0] || null)}
                />
              </Field>
              <div className="flex items-end">
                <Btn loading={importingRooms} disabled={!roomFile} onClick={importRoomCatalog}>
                  Nhập danh sách
                </Btn>
              </div>
            </div>
          </Card>

          <Card className="overflow-x-auto !p-0">
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-100 p-4">
              <div className="flex flex-1 flex-wrap items-center gap-2 min-w-[240px]">
                <input
                  className={`${inp} max-w-md`}
                  value={roomSearch}
                  onChange={(e) => setRoomSearch(e.target.value)}
                  placeholder="Tìm nhanh theo mã phòng, số phòng, tòa nhà, loại phòng hoặc thiết bị…"
                />
                <Chip t="b">
                  Hiển thị {filteredRooms.length}/{rooms.length} phòng
                </Chip>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {selectedRoomIds.length > 0 && (
                  <>
                    <Btn v="g" className="!h-9 !px-3 !text-xs" onClick={() => setSelectedRoomIds([])}>
                      Bỏ chọn
                    </Btn>
                    <Btn
                      v="s"
                      loading={bulkDeletingRooms}
                      onClick={bulkDeleteSelectedRooms}
                      className="!h-9 !border-red-300 !bg-red-50 !px-3 !text-xs !text-red-700 hover:!bg-red-100"
                    >
                      <I n="trash" s={14} />
                      Xóa đã chọn ({selectedRoomIds.length})
                    </Btn>
                  </>
                )}
              </div>
            </div>
            <table className="w-full min-w-[740px] text-left text-sm">
              <thead className="bg-soft text-xs uppercase text-mute">
                <tr>
                  <th className="w-11 px-4 py-3">
                    <input
                      type="checkbox"
                      aria-label="Chọn tất cả phòng đang hiển thị"
                      checked={allVisibleSelected}
                      onChange={toggleSelectAllVisibleRooms}
                      disabled={filteredRooms.length === 0}
                      className="size-4 accent-navy"
                    />
                  </th>
                  <th className="px-4 py-3">Mã phòng</th>
                  <th className="px-4 py-3">Số phòng</th>
                  <th className="px-4 py-3">Tòa nhà</th>
                  <th className="px-4 py-3">Loại phòng</th>
                  <th className="px-4 py-3">Sức chứa</th>
                  <th className="px-4 py-3">Thiết bị</th>
                  <th className="px-4 py-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {filteredRooms.length === 0 ? (
                  <tr>
                    <td colSpan={8} className="px-4 py-6">
                      <Empty
                        t="Không tìm thấy phòng phù hợp"
                        d="Thử đổi từ khóa tìm kiếm hoặc thêm phòng học mới."
                      />
                    </td>
                  </tr>
                ) : (
                  filteredRooms.map((r) => {
                    const checked = selectedRoomIds.includes(r.id);
                    return (
                      <tr key={r.id} className={`border-t border-slate-100 ${checked ? "bg-blue-50/40" : ""}`}>
                        <td className="px-4 py-3">
                          <input
                            type="checkbox"
                            aria-label={`Chọn phòng ${r.room_code}`}
                            checked={checked}
                            onChange={() => toggleRoomSelection(r.id)}
                            className="size-4 accent-navy"
                          />
                        </td>
                        <td className="px-4 py-3 font-semibold text-navy">{r.room_code}</td>
                        <td className="px-4 py-3">{r.room_number ?? "—"}</td>
                        <td className="px-4 py-3">{r.building}</td>
                        <td className="px-4 py-3">{roomTypeLabel(r.room_type)}</td>
                        <td className="px-4 py-3">{r.capacity} chỗ</td>
                        <td className="px-4 py-3 text-xs text-mute">{r.equipment || "—"}</td>
                        <td className="px-4 py-3 text-right">
                          <div className="inline-flex items-center gap-1.5">
                            <Btn v="s" className="!h-8 !px-3 !text-xs" onClick={() => openEditRoom(r)}>
                              Sửa
                            </Btn>
                            <button
                              onClick={() => removeRoom(r.id, r.room_code)}
                              className="rounded-lg p-1.5 text-mute hover:bg-red-50 hover:text-red-600"
                              title="Xóa phòng"
                            >
                              <I n="trash" s={16} />
                            </button>
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </Card>
        </>
      ) : (
        <>
          <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Field label="Mã lớp học phần">
              <input className={inp} value={cCode} onChange={(e) => setCCode(e.target.value)} placeholder="VD: INT3405-01" />
            </Field>
            <Field label="Tên môn học">
              <input className={inp} value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Học máy" />
            </Field>
            <Field label="Giảng viên">
              <input className={inp} value={cLec} onChange={(e) => setCLec(e.target.value)} placeholder="TS. Nguyễn Văn An" />
            </Field>
            <Field label="Sĩ số SV">
              <input type="number" className={inp} value={cCount} onChange={(e) => setCCount(e.target.value)} />
            </Field>
            <Field label="Loại phòng yêu cầu">
              <select className={inp} value={cType} onChange={(e) => setCType(e.target.value)}>
                <option value="classroom">Lý thuyết tiêu chuẩn</option>
                <option value="lab">Phòng Lab máy tính</option>
                <option value="hall">Giảng đường</option>
              </select>
            </Field>
            <Field label="Thiết bị yêu cầu">
              <input className={inp} value={cEq} onChange={(e) => setCEq(e.target.value)} />
            </Field>
            <Field label="Thứ & Ca học">
              <div className="grid grid-cols-2 gap-2">
                <select className={inp} value={cWd} onChange={(e) => setCWd(e.target.value)}>
                  {WEEKDAYS.map((w) => (
                    <option key={w.v} value={w.v}>
                      {w.l}
                    </option>
                  ))}
                </select>
                <select className={inp} value={cShift} onChange={(e) => setCShift(e.target.value)}>
                  {SHIFTS.slice(0, 5).map((s) => (
                    <option key={s.n} value={s.n}>
                      {s.name}
                    </option>
                  ))}
                </select>
              </div>
            </Field>
            <div className="flex items-end">
              <Btn className="w-full" onClick={addClassAndSession}>
                <I n="plus" s={16} />
                Thêm lớp & buổi học
              </Btn>
            </div>
          </Card>

          <Card className="overflow-x-auto !p-0">
            <table className="w-full min-w-[700px] text-left text-sm">
              <thead className="bg-soft text-xs uppercase text-mute">
                <tr>
                  <th className="px-4 py-3">Mã lớp</th>
                  <th className="px-4 py-3">Tên môn</th>
                  <th className="px-4 py-3">Giảng viên</th>
                  <th className="px-4 py-3">Sĩ số</th>
                  <th className="px-4 py-3">Yêu cầu phòng & Thiết bị</th>
                  <th className="px-4 py-3 text-right">Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {classes.map((c) => (
                  <tr key={c.id} className="border-t border-slate-100">
                    <td className="px-4 py-3 font-semibold text-navy">{c.class_code}</td>
                    <td className="px-4 py-3">{c.course_name}</td>
                    <td className="px-4 py-3">{c.lecturer || "—"}</td>
                    <td className="px-4 py-3">{c.student_count} SV</td>
                    <td className="px-4 py-3 text-xs text-mute">
                      {roomTypeLabel(c.required_room_type)} {c.required_equipment ? `· ${c.required_equipment}` : ""}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <div className="inline-flex items-center gap-1.5">
                        <Btn v="s" className="!h-8 !px-3 !text-xs" onClick={() => openEditClass(c)}>
                          Sửa
                        </Btn>
                        <button
                          onClick={() => removeClass(c.id, c.class_code)}
                          className="rounded-lg p-1.5 text-mute hover:bg-red-50 hover:text-red-600"
                          title="Xóa lớp học phần"
                        >
                          <I n="trash" s={16} />
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Card>
        </>
      )}

      <Card className="overflow-x-auto !p-0">
        <div className="flex flex-wrap items-center justify-between gap-3 p-6 pb-3">
          <div>
            <h2 className="text-lg font-semibold">Lịch sử thêm, sửa, xóa</h2>
            <p className="text-xs text-mute">Theo dõi các thao tác cập nhật danh mục Phòng học & Lớp học phần</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex rounded-xl bg-soft p-1">
              {([
                ["ALL", "Tất cả"],
                ["ROOM", "Phòng học"],
                ["CLASS", "Lớp học phần"],
              ] as const).map(([k, label]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setHistFilter(k)}
                  className={`rounded-lg px-3 py-1 text-xs font-semibold transition ${
                    histFilter === k ? "bg-navy text-white" : "text-mute hover:text-navy"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
            <Chip t="b">{history.length} bản ghi</Chip>
            <Btn v="s" className="!h-9 !px-3 !text-xs" loading={loadingHist} onClick={loadHistory}>
              <I n="hist" s={14} />
              Làm mới
            </Btn>
          </div>
        </div>
        {history.length === 0 ? (
          <div className="px-6 pb-6">
            <Empty t="Chưa có lịch sử thao tác" d="Mỗi khi thêm, sửa, xóa hoặc import phòng/lớp, bản ghi sẽ xuất hiện tại đây." />
          </div>
        ) : (
          <table className="w-full min-w-[780px] text-left text-xs">
            <thead className="bg-soft uppercase text-mute">
              <tr>
                <th className="px-4 py-2.5">Thời gian</th>
                <th className="px-4 py-2.5">Danh mục</th>
                <th className="px-4 py-2.5">Thao tác</th>
                <th className="px-4 py-2.5">Mã đối tượng</th>
                <th className="px-4 py-2.5">Chi tiết</th>
                <th className="px-4 py-2.5">Người thực hiện</th>
              </tr>
            </thead>
            <tbody>
              {history.map((h) => {
                const actionMeta: Record<string, [string, string]> = {
                  CREATE: ["g", "Thêm"],
                  UPDATE: ["y", "Sửa"],
                  DELETE: ["r", "Xóa"],
                  IMPORT: ["b", "Import"],
                };
                const [tone, label] = actionMeta[h.action] || ["x", h.action];
                return (
                  <tr key={h.id} className="border-t border-slate-100 hover:bg-soft/40">
                    <td className="px-4 py-3 whitespace-nowrap text-mute">{h.created_at}</td>
                    <td className="px-4 py-3 font-medium">
                      {h.entity_type === "ROOM" ? "Phòng học" : "Lớp học phần"}
                    </td>
                    <td className="px-4 py-3">
                      <Chip t={tone}>{label}</Chip>
                    </td>
                    <td className="px-4 py-3 font-semibold text-navy">{h.target_code}</td>
                    <td className="px-4 py-3 text-mute">{h.summary || "—"}</td>
                    <td className="px-4 py-3">
                      <span className="font-medium text-ink">{h.actor_name}</span>{" "}
                      <Chip t={h.actor_role === "ADMIN" ? "r" : "y"}>{h.actor_role}</Chip>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Card>

      {editingRoom && (
        <div
          className="fixed inset-0 z-50 grid place-items-center bg-ink/50 p-4"
          onClick={() => setEditingRoom(null)}
        >
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-room-title"
            className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl space-y-4"
            onClick={(e) => e.stopPropagation()}
            onSubmit={saveEditRoom}
          >
            <div className="flex items-center justify-between">
              <h2 id="edit-room-title" className="text-xl font-bold text-navy">
                Sửa phòng học {editingRoom.room_code}
              </h2>
              <button
                type="button"
                aria-label="Đóng"
                onClick={() => setEditingRoom(null)}
                className="rounded-lg p-1.5 text-mute hover:bg-soft"
              >
                <I n="x" />
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Mã phòng">
                <input
                  className={inp}
                  required
                  value={roomForm.room_code}
                  onChange={(e) => setRoomForm({ ...roomForm, room_code: e.target.value })}
                />
              </Field>

              <Field label="Số phòng (tùy chọn)">
                <input
                  type="number"
                  min={1}
                  className={inp}
                  value={roomForm.room_number}
                  onChange={(e) =>
                    setRoomForm({ ...roomForm, room_number: e.target.value })
                  }
                />
              </Field>

              <Field label="Tòa nhà">
                <input
                  className={inp}
                  required
                  value={roomForm.building}
                  onChange={(e) => setRoomForm({ ...roomForm, building: e.target.value })}
                />
              </Field>

              <Field label="Tầng (tùy chọn)">
                <input
                  type="number"
                  className={inp}
                  value={roomForm.floor}
                  onChange={(e) => setRoomForm({ ...roomForm, floor: e.target.value })}
                />
              </Field>

              <Field label="Sức chứa (chỗ)">
                <input
                  type="number"
                  min={1}
                  required
                  className={inp}
                  value={roomForm.capacity}
                  onChange={(e) => setRoomForm({ ...roomForm, capacity: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Loại phòng">
              <select
                className={inp}
                value={roomForm.room_type}
                onChange={(e) => setRoomForm({ ...roomForm, room_type: e.target.value })}
              >
                <option value="classroom">Lý thuyết tiêu chuẩn</option>
                <option value="lab">Phòng Lab máy tính</option>
                <option value="hall">Giảng đường bậc thang</option>
                <option value="group">Phòng học nhóm</option>
              </select>
            </Field>
            <Field label="Thiết bị (ngăn cách bằng dấu phẩy)">
              <input
                className={inp}
                value={roomForm.equipment}
                onChange={(e) => setRoomForm({ ...roomForm, equipment: e.target.value })}
                placeholder="VD: Máy chiếu, Điều hòa, Wi-Fi"
              />
            </Field>
            <div className="flex justify-end gap-2 pt-2">
              <Btn v="s" onClick={() => setEditingRoom(null)}>
                Hủy
              </Btn>
              <Btn type="submit" loading={savingRoom}>
                Lưu thay đổi
              </Btn>
            </div>
          </form>
        </div>
      )}

      {editingClass && (
        <div
          className="fixed inset-0 z-50 grid place-items-center bg-ink/50 p-4"
          onClick={() => setEditingClass(null)}
        >
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-class-title"
            className="w-full max-w-lg rounded-2xl bg-white p-6 shadow-xl space-y-4"
            onClick={(e) => e.stopPropagation()}
            onSubmit={saveEditClass}
          >
            <div className="flex items-center justify-between">
              <h2 id="edit-class-title" className="text-xl font-bold text-navy">
                Sửa lớp học phần {editingClass.class_code}
              </h2>
              <button
                type="button"
                aria-label="Đóng"
                onClick={() => setEditingClass(null)}
                className="rounded-lg p-1.5 text-mute hover:bg-soft"
              >
                <I n="x" />
              </button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Mã lớp học phần">
                <input
                  className={inp}
                  required
                  value={classForm.class_code}
                  onChange={(e) => setClassForm({ ...classForm, class_code: e.target.value })}
                />
              </Field>
              <Field label="Sĩ số SV">
                <input
                  type="number"
                  min={1}
                  required
                  className={inp}
                  value={classForm.student_count}
                  onChange={(e) => setClassForm({ ...classForm, student_count: e.target.value })}
                />
              </Field>
            </div>
            <Field label="Tên môn học">
              <input
                className={inp}
                required
                value={classForm.course_name}
                onChange={(e) => setClassForm({ ...classForm, course_name: e.target.value })}
              />
            </Field>
            <Field label="Giảng viên">
              <input
                className={inp}
                value={classForm.lecturer}
                onChange={(e) => setClassForm({ ...classForm, lecturer: e.target.value })}
              />
            </Field>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Loại phòng yêu cầu">
                <select
                  className={inp}
                  value={classForm.required_room_type}
                  onChange={(e) => setClassForm({ ...classForm, required_room_type: e.target.value })}
                >
                  <option value="classroom">Lý thuyết tiêu chuẩn</option>
                  <option value="lab">Phòng Lab máy tính</option>
                  <option value="hall">Giảng đường</option>
                  <option value="group">Phòng học nhóm</option>
                </select>
              </Field>
              <Field label="Thiết bị yêu cầu">
                <input
                  className={inp}
                  value={classForm.required_equipment}
                  onChange={(e) => setClassForm({ ...classForm, required_equipment: e.target.value })}
                />
              </Field>
            </div>
            <div className="flex justify-end gap-2 pt-2">
              <Btn v="s" onClick={() => setEditingClass(null)}>
                Hủy
              </Btn>
              <Btn type="submit" loading={savingClass}>
                Lưu thay đổi
              </Btn>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

/* ==================== 6. XUẤT BẢNG XẾP PHÒNG EXCEL / CSV (OFF-08) ==================== */
function ExportTab({
  online,
  rooms,
  flash,
}: {
  online: boolean;
  rooms: RoomItem[];
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  const [fmt, setFmt] = useState<"xlsx" | "csv">("xlsx");
  const [weekday, setWeekday] = useState("");
  const [building, setBuilding] = useState("Tất cả");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<ExportHistoryItem[]>([]);
  const [loadingHist, setLoadingHist] = useState(false);

  const buildings = ["Tất cả", ...Array.from(new Set(rooms.map((r) => r.building)))];

  const loadHistory = async () => {
    if (!online) return;
    setLoadingHist(true);
    try {
      const items = await apiFetch<ExportHistoryItem[]>("/api/timetable/exports?limit=50");
      setHistory(items);
    } catch {
      // Ignore transient error
    } finally {
      setLoadingHist(false);
    }
  };

  useEffect(() => {
    loadHistory();
  }, [online]);

  const handleExport = async () => {
    if (!online) {
      flash("a", "Hãy chạy Backend để tải file Excel thực tế");
      return;
    }
    setBusy(true);
    try {
      const q = new URLSearchParams({ fmt });
      if (weekday) q.set("weekday", weekday);
      if (building !== "Tất cả") q.set("building", building);
      await downloadFromApi(`/api/timetable/export?${q.toString()}`, `CAMS_timetable_export.${fmt}`);
      await loadHistory();
      flash("g", `Đã xuất và tải xuống CAMS_timetable_export.${fmt}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Xuất file thất bại");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[28px] font-bold">Xuất Bảng Xếp phòng hoàn chỉnh</h1>
        <p className="text-sm text-mute">
          Tải xuống thời khóa biểu chính thức dạng Excel hoặc CSV để phát hành, báo cáo và lưu trữ
        </p>
      </div>

      <Card className="grid gap-4 md:grid-cols-3">
        <Field label="Ngày học">
          <select className={inp} value={weekday} onChange={(e) => setWeekday(e.target.value)}>
            <option value="">Tất cả các ngày</option>
            {WEEKDAYS.map((day) => (
              <option key={day.v} value={day.v}>{day.l}</option>
            ))}
            <option value="7">Chủ nhật</option>
          </select>
        </Field>
        <Field label="Lọc theo Tòa nhà">
          <select className={inp} value={building} onChange={(e) => setBuilding(e.target.value)}>
            {buildings.map((b) => (
              <option key={b} value={b}>
                {b}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Định dạng tệp">
          <div className="grid grid-cols-2 gap-2">
            {(["xlsx", "csv"] as const).map((f) => (
              <button
                key={f}
                type="button"
                onClick={() => setFmt(f)}
                className={`h-11 rounded-xl border-2 text-sm font-semibold ${
                  fmt === f ? "border-navy bg-blue-50 text-navy" : "border-slate-200"
                }`}
              >
                {f === "xlsx" ? "Excel (.xlsx)" : "CSV (.csv)"}
              </button>
            ))}
          </div>
        </Field>
        <div className="md:col-span-3">
          <Btn loading={busy} onClick={handleExport}>
            <I n="down" s={18} />
            Tải xuống Thời khóa biểu chính thức
          </Btn>
        </div>
      </Card>

      <Card className="overflow-x-auto !p-0">
        <div className="flex flex-wrap items-center justify-between gap-2 p-6 pb-3">
          <div>
            <h2 className="text-lg font-semibold">Lịch sử xuất file</h2>
            <p className="text-xs text-mute">Theo dõi các lần xuất bảng xếp phòng theo thời gian, bộ lọc, số buổi học và người thực hiện</p>
          </div>
          <div className="flex items-center gap-2">
            <Chip t="b">{history.length} lượt xuất</Chip>
            <Btn v="s" className="!h-9 !px-3 !text-xs" loading={loadingHist} onClick={loadHistory}>
              <I n="hist" s={14} />
              Làm mới
            </Btn>
          </div>
        </div>
        {history.length === 0 ? (
          <div className="px-6 pb-6">
            <Empty t="Chưa có lịch sử xuất file" d="Nhấn “Tải xuống Thời khóa biểu chính thức” để tạo bản xuất đầu tiên." />
          </div>
        ) : (
          <table className="w-full min-w-[780px] text-left text-xs">
            <thead className="bg-soft uppercase text-mute">
              <tr>
                <th className="px-4 py-2.5">Thời gian xuất</th>
                <th className="px-4 py-2.5">Tên file</th>
                <th className="px-4 py-2.5">Định dạng</th>
                <th className="px-4 py-2.5">Bộ lọc áp dụng</th>
                <th className="px-4 py-2.5">Số buổi học</th>
                <th className="px-4 py-2.5">Người xuất</th>
              </tr>
            </thead>
            <tbody>
              {history.map((item) => (
                <tr key={item.id} className="border-t border-slate-100 hover:bg-soft/40">
                  <td className="px-4 py-3 whitespace-nowrap text-mute">{item.created_at}</td>
                  <td className="px-4 py-3 font-semibold text-navy">{item.filename}</td>
                  <td className="px-4 py-3">
                    <Chip t={item.fmt === "xlsx" ? "g" : "b"}>{item.fmt.toUpperCase()}</Chip>
                  </td>
                  <td className="px-4 py-3 text-mute">
                    {item.building_filter} · {item.weekday_label}
                  </td>
                  <td className="px-4 py-3 font-medium">{item.row_count} buổi</td>
                  <td className="px-4 py-3">
                    <span className="font-medium text-ink">{item.exported_by}</span>{" "}
                    <Chip t={item.exported_role === "ADMIN" ? "r" : "y"}>{item.exported_role}</Chip>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Card>
    </div>
  );
}

/* ==================== 7. QUẢN TRỊ USER RBAC (ADM-01) ==================== */
function UsersAdminTab({
  online,
  currentUserId,
  flash,
}: {
  online: boolean;
  currentUserId: number;
  flash: (t: "r" | "a" | "g", m: string) => void;
}) {
  type UserEditForm = {
    full_name: string;
    email: string;
    role: Role;
    student_code: string;
    department: string;
    is_active: boolean;
  };

  const [users, setUsers] = useState<AuthUser[]>([]);
  const [uName, setUName] = useState("");
  const [uPass, setUPass] = useState("123");
  const [uFull, setUFull] = useState("");
  const [uRole, setURole] = useState<Role>("OFFICER");
  const [uStudentCode, setUStudentCode] = useState("");
  const [editingUser, setEditingUser] = useState<AuthUser | null>(null);
  const [editForm, setEditForm] = useState<UserEditForm | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);

  const load = async () => {
    if (!online) return;
    setUsers(await apiFetch<AuthUser[]>("/api/auth/users"));
  };

  useEffect(() => {
    load().catch((err) => flash("r", err instanceof Error ? err.message : "Không thể tải danh sách tài khoản"));
  }, [online]);

  const createUser = async () => {
    if (!uName.trim() || !uFull.trim()) {
      flash("a", "Nhập đủ tài khoản và họ tên");
      return;
    }
    try {
      await apiFetch("/api/auth/users", {
        method: "POST",
        body: JSON.stringify({
          username: uName.trim(),
          password: uPass,
          full_name: uFull.trim(),
          role: uRole,
          student_code: uStudentCode.trim() || null,
        }),
      });
      setUName("");
      setUFull("");
      setUStudentCode("");
      await load();
      flash("g", "Đã tạo tài khoản mới thành công");
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Lỗi tạo tài khoản");
    }
  };

  const toggleActive = async (u: AuthUser) => {
    if (!online) {
      flash("a", "Chức năng này cần kết nối Backend");
      return;
    }
    try {
      await apiFetch(`/api/auth/users/${u.id}/toggle-active`, { method: "PATCH" });
      await load();
      flash("g", `Đã ${u.is_active ? "khóa" : "mở khóa"} tài khoản @${u.username}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Thao tác thất bại");
    }
  };

  const deleteUser = async (u: AuthUser) => {
    if (u.role === "ADMIN") {
      flash("r", "Không được phép xóa tài khoản ADMIN");
      return;
    }
    if (u.id === currentUserId) {
      flash("a", "Không thể tự xóa tài khoản đang đăng nhập");
      return;
    }
    if (!online) {
      flash("a", "Chức năng này cần kết nối Backend");
      return;
    }
    if (!window.confirm(`Xóa vĩnh viễn tài khoản @${u.username} (${u.full_name})?\n\nThao tác này không thể hoàn tác.`)) {
      return;
    }
    try {
      await apiFetch(`/api/auth/users/${u.id}`, { method: "DELETE" });
      await load();
      flash("g", `Đã xóa tài khoản @${u.username}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể xóa tài khoản");
    }
  };

  const openEdit = (u: AuthUser) => {
    if (!online) {
      flash("a", "Chức năng này cần kết nối Backend");
      return;
    }
    setEditingUser(u);
    setEditForm({
      full_name: u.full_name,
      email: u.email || "",
      role: u.role,
      student_code: u.student_code || "",
      department: u.department || "",
      is_active: u.is_active,
    });
  };

  const saveEdit = async () => {
    if (!editingUser || !editForm) return;
    if (!editForm.full_name.trim()) {
      flash("a", "Họ tên không được để trống");
      return;
    }
    if (!online) {
      flash("a", "Chức năng này cần kết nối Backend");
      return;
    }
    setSavingEdit(true);
    try {
      await apiFetch(`/api/auth/users/${editingUser.id}`, {
        method: "PUT",
        body: JSON.stringify({
          full_name: editForm.full_name.trim(),
          email: editForm.email.trim(),
          role: editForm.role,
          student_code: editForm.student_code.trim(),
          department: editForm.department.trim(),
          is_active: editForm.is_active,
        }),
      });
      await load();
      setEditingUser(null);
      setEditForm(null);
      flash("g", `Đã cập nhật tài khoản @${editingUser.username}`);
    } catch (err) {
      flash("r", err instanceof Error ? err.message : "Không thể cập nhật tài khoản");
    } finally {
      setSavingEdit(false);
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-[28px] font-bold">Quản lý Tài khoản & Phân quyền</h1>
        <p className="text-sm text-mute">Phân quyền nghiêm ngặt 4 vai trò, mật khẩu băm PBKDF2-HMAC-SHA256</p>
      </div>

      <Card className="grid gap-3 sm:grid-cols-2 lg:grid-cols-6">
        <Field label="Tên đăng nhập">
          <input className={inp} value={uName} onChange={(e) => setUName(e.target.value)} placeholder="officer02" />
        </Field>
        <Field label="Họ và tên">
          <input className={inp} value={uFull} onChange={(e) => setUFull(e.target.value)} placeholder="Trần Ngọc Duy" />
        </Field>
        <Field label="Vai trò (Role)">
          <select className={inp} value={uRole} onChange={(e) => setURole(e.target.value as Role)}>
            <option value="ADMIN">ADMIN (Quản trị)</option>
            <option value="OFFICER">OFFICER (Đào tạo)</option>
            <option value="LECTURER">LECTURER (Giảng viên)</option>
            <option value="STUDENT">STUDENT (Sinh viên)</option>
          </select>
        </Field>
        <Field label="MSSV (Nếu SV)">
          <input className={inp} value={uStudentCode} onChange={(e) => setUStudentCode(e.target.value)} placeholder="SV002" />
        </Field>
        <Field label="Mật khẩu">
          <input className={inp} value={uPass} onChange={(e) => setUPass(e.target.value)} />
        </Field>
        <div className="flex items-end">
          <Btn className="w-full" onClick={createUser}>
            <I n="plus" s={16} />
            Tạo tài khoản
          </Btn>
        </div>
      </Card>

      <Card className="overflow-x-auto !p-0">
        <table className="w-full min-w-[720px] text-left text-sm">
          <thead className="bg-soft text-xs uppercase text-mute">
            <tr>
              <th className="px-4 py-3">Username</th>
              <th className="px-4 py-3">Họ tên</th>
              <th className="px-4 py-3">Vai trò</th>
              <th className="px-4 py-3">MSSV / Đơn vị</th>
              <th className="px-4 py-3">Trạng thái</th>
              <th className="px-4 py-3 text-right">Thao tác</th>
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id} className="border-t border-slate-100">
                <td className="px-4 py-3 font-semibold text-navy">@{u.username}</td>
                <td className="px-4 py-3">{u.full_name}</td>
                <td className="px-4 py-3">
                  <Chip t={u.role === "ADMIN" ? "r" : u.role === "OFFICER" ? "y" : u.role === "LECTURER" ? "b" : "g"}>
                    {u.role}
                  </Chip>
                </td>
                <td className="px-4 py-3 text-xs text-mute">
                  {u.student_code ? `MSSV: ${u.student_code} · ` : ""}
                  {u.department || "—"}
                </td>
                <td className="px-4 py-3">
                  <Chip t={u.is_active ? "g" : "x"}>{u.is_active ? "Hoạt động" : "Đang khóa"}</Chip>
                </td>
                <td className="px-4 py-3 text-right">
                  <div className="flex justify-end gap-2">
                    <Btn v="s" className="!h-8 !px-3 !text-xs" onClick={() => openEdit(u)}>
                      Sửa
                    </Btn>
                    <Btn v="s" className="!h-8 !px-3 !text-xs" onClick={() => toggleActive(u)}>
                      {u.is_active ? "Khóa" : "Mở khóa"}
                    </Btn>
                    {u.role !== "ADMIN" && u.id !== currentUserId && (
                      <button
                        type="button"
                        onClick={() => deleteUser(u)}
                        className="rounded-lg p-1.5 text-mute hover:bg-red-50 hover:text-red-600"
                        title={`Xóa tài khoản @${u.username}`}
                        aria-label={`Xóa tài khoản @${u.username}`}
                      >
                        <I n="trash" s={16} />
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {editingUser && editForm && (
        <div className="fixed inset-0 z-40 grid place-items-center overflow-y-auto bg-slate-950/50 p-4">
          <form
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-user-title"
            onSubmit={(event) => {
              event.preventDefault();
              void saveEdit();
            }}
            className="w-full max-w-2xl space-y-4 rounded-2xl bg-white p-6 shadow-xl"
          >
            <div className="flex items-start justify-between gap-4">
              <div>
                <h2 id="edit-user-title" className="text-xl font-bold">Sửa tài khoản @{editingUser.username}</h2>
                <p className="text-sm text-mute">Cập nhật thông tin, vai trò và trạng thái hoạt động.</p>
              </div>
              <button type="button" className="text-sm text-mute hover:text-ink" onClick={() => {
                setEditingUser(null);
                setEditForm(null);
              }}>Đóng</button>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Họ tên">
                <input className={inp} required value={editForm.full_name} onChange={(e) => setEditForm({ ...editForm, full_name: e.target.value })} />
              </Field>
              <Field label="Email">
                <input className={inp} type="email" value={editForm.email} onChange={(e) => setEditForm({ ...editForm, email: e.target.value })} />
              </Field>
              <Field label="Vai trò">
                <select className={inp} value={editForm.role} onChange={(e) => setEditForm({ ...editForm, role: e.target.value as Role })}>
                  <option value="ADMIN">ADMIN (Quản trị)</option>
                  <option value="OFFICER">OFFICER (Đào tạo)</option>
                  <option value="LECTURER">LECTURER (Giảng viên)</option>
                  <option value="STUDENT">STUDENT (Sinh viên)</option>
                </select>
              </Field>
              <Field label="MSSV">
                <input className={inp} value={editForm.student_code} onChange={(e) => setEditForm({ ...editForm, student_code: e.target.value })} />
              </Field>
              <Field label="Đơn vị">
                <input className={inp} value={editForm.department} onChange={(e) => setEditForm({ ...editForm, department: e.target.value })} />
              </Field>
              <label className="flex items-center gap-2 self-end pb-3 text-sm font-medium">
                <input type="checkbox" checked={editForm.is_active} onChange={(e) => setEditForm({ ...editForm, is_active: e.target.checked })} className="size-4 accent-navy" />
                Tài khoản đang hoạt động
              </label>
            </div>
            <div className="flex justify-end gap-2">
              <Btn v="s" onClick={() => {
                setEditingUser(null);
                setEditForm(null);
              }}>Hủy</Btn>
              <Btn type="submit" loading={savingEdit}>Lưu thay đổi</Btn>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}

/* ==================== STAFF / ADMIN SHELL ==================== */
export function StaffWorkspace({
  user,
  online,
  onLogout,
}: {
  user: AuthUser;
  online: boolean;
  onLogout: () => void;
}) {
  const [tab, setTab] = useState("assign");
  const [rooms, setRooms] = useState<RoomItem[]>([]);
  const [sessions, setSessions] = useState<EnrichedSession[]>([]);
  const [loadFailed, setLoadFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const requestId = useRef(0);
  const [toast, setToast] = useState<{ t: "r" | "a" | "g"; m: string } | null>(null);

  const flash = (t: "r" | "a" | "g", m: string) => {
    setToast({ t, m });
    window.setTimeout(() => setToast(null), 3500);
  };

  const reloadAll = async () => {
    const id = ++requestId.current;
    setLoadFailed(false);
    if (!online) { setLoadFailed(true); return; }
    try {
      const [rm, tt] = await Promise.all([
        apiFetch<RoomItem[]>("/api/rooms"),
        apiFetch<{ sessions: EnrichedSession[] }>("/api/lookup/timetable?include_drafts=true"),
      ]);
      if (id !== requestId.current) return;
      setRooms(rm);
      setSessions(tt.sessions);
      setLoaded(true);
    } catch {
      if (id !== requestId.current) return;
      setRooms([]);
      setSessions([]);
      setLoaded(false);
      setLoadFailed(true);
    }
  };

  useEffect(() => {
    reloadAll();
  }, [online]);

  const navItems: Array<[string, string, string, string]> = [
    ["dashboard", "Thống kê", "Analytics", "chart"],
    ["import", "Import TKB", "Import Excel", "down"],
    ["assign", "Xếp phòng", "Auto & Grid", "bolt"],
    ["approve", "Duyệt đổi phòng", "Approvals", "check"],
    ["catalog", "Phòng & Lớp", "Rooms & Classes", "grid"],
    ["export", "Xuất Excel", "Export", "list"],
  ];
  if (user.role === "ADMIN" || user.role === "OFFICER") {
    navItems.push(["users", "Tài khoản RBAC", "User Admin", "shield"]);
  }

  return (
    <div className="min-h-screen bg-gradient-to-br from-blue-50/60 to-slate-100 lg:pl-64">
      <aside className="fixed inset-y-0 left-0 hidden w-64 flex-col bg-white p-4 shadow-sm lg:flex">
        <div className="mb-3 flex items-center gap-3 px-2">
          <img src="/logo-vju.webp" alt="Logo Trường Việt Nhật" className="size-10 shrink-0 object-contain" />
          <div>
            <b className="block text-navy leading-tight">CAMS · UniRoom</b>
            <span className="text-[11px] text-mute">{online ? "🟢 Đã kết nối Backend" : "🟠 Ngoại tuyến"}</span>
          </div>
        </div>
        <span className="mx-2 mb-4 w-fit rounded-full bg-amber/20 px-3 py-1 text-xs font-semibold text-amber-900">
          {user.role === "ADMIN" ? "Quản trị viên (Admin)" : "Cán bộ Đào tạo"}
        </span>
        <nav className="flex-1 space-y-1 overflow-y-auto">
          {navItems.map(([k, l, en, icon]) => (
            <button
              key={k}
              onClick={() => setTab(k)}
              className={`flex w-full items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition ${
                tab === k ? "bg-navy text-white" : "text-mute hover:bg-soft"
              }`}
            >
              <I n={icon} s={18} />
              <span className="text-left leading-tight">
                {l}
                <span className={`block text-[11px] font-normal ${tab === k ? "text-blue-100" : "text-slate-500"}`}>
                  {en}
                </span>
              </span>
            </button>
          ))}
        </nav>
        <div className="mt-2 flex items-center gap-3 rounded-xl border-t border-slate-100 pt-3 px-2">
          <span className="grid size-9 place-items-center rounded-full bg-amber text-xs font-bold text-ink">
            {user.full_name.slice(0, 2).toUpperCase()}
          </span>
          <span className="flex-1 truncate text-xs">
            <b className="block truncate">{user.full_name}</b>
            <span className="text-mute">@{user.username}</span>
          </span>
          <button aria-label="Đăng xuất" onClick={onLogout} className="text-mute hover:text-red-600" title="Đăng xuất">
            <I n="out" s={18} />
          </button>
        </div>
      </aside>

      <header className="sticky top-0 z-20 flex items-center justify-between bg-white/90 px-4 py-3 backdrop-blur lg:px-8">
        <div className="flex items-center gap-2">
          <span className="rounded-full bg-amber/20 px-3 py-1 text-xs font-semibold text-amber-900">
            {user.role === "ADMIN" ? "ADMIN" : "OFFICER"} · {user.full_name}
          </span>
          <Chip t={online ? "g" : "y"}>{online ? "Trực tuyến" : "Ngoại tuyến"}</Chip>
        </div>
        <button onClick={onLogout} className="text-sm font-semibold text-red-600 hover:underline">
          Đăng xuất
        </button>
      </header>

      <main className="mx-auto max-w-[1220px] p-4 pb-28 lg:p-8">
        {loadFailed ? (
          <div role="alert">Không thể tải dữ liệu quản trị. <Btn onClick={reloadAll}>Thử lại</Btn></div>
        ) : !loaded ? <p role="status">Đang tải dữ liệu...</p> : <>
        {tab === "dashboard" && (
          <DashboardTab online={online} isAdmin={user.role === "ADMIN" || user.role === "OFFICER"} sessions={sessions} rooms={rooms} onRefreshAll={reloadAll} flash={flash} />
        )}
        {tab === "import" && (
          <ImportTKBTab online={online} onImported={reloadAll} flash={flash} />
        )}
        {tab === "assign" && (
          <AssignTab online={online} sessions={sessions} rooms={rooms} onReload={reloadAll} flash={flash} />
        )}
        {tab === "approve" && <ApproveTab online={online} onReload={reloadAll} flash={flash} />}
        {tab === "catalog" && <CatalogTab online={online} rooms={rooms} onReload={reloadAll} flash={flash} />}
        {tab === "export" && <ExportTab online={online} rooms={rooms} flash={flash} />}
        {tab === "users" && (user.role === "ADMIN" || user.role === "OFFICER") && (
          <UsersAdminTab online={online} currentUserId={user.id} flash={flash} />
        )}
        </>}
      </main>

      <nav className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-slate-200 bg-white lg:hidden">
        {navItems.slice(0, 5).map(([k, l, , icon]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`flex flex-col items-center gap-0.5 py-2 text-[11px] font-medium ${tab === k ? "text-navy" : "text-mute"}`}
          >
            <I n={icon} s={20} />
            {l}
          </button>
        ))}
      </nav>

      {toast && (
        <div className="fixed bottom-20 left-1/2 z-50 -translate-x-1/2 lg:bottom-8">
          <ToastBanner {...toast} />
        </div>
      )}
    </div>
  );
}

import { useEffect, useState } from "react";
import { loadDraft, saveDraft, type GridState } from "./db";
import { validateStaffRow } from "./validator";
import "./editor.css";

const SYMBOL_COLORS: Record<string, { bg: string; fg: string }> = {
  早: { bg: "#dbeafe", fg: "#1e40af" },
  日: { bg: "#dcfce7", fg: "#166534" },
  遅: { bg: "#fef3c7", fg: "#92400e" },
  休: { bg: "#f1f5f9", fg: "#64748b" },
};

const WEEKDAYS = ["日", "月", "火", "水", "木", "金", "土"];

function dayMeta(isoDate: string): { label: string; weekday: string; kind: "sat" | "sun" | "weekday" } {
  const [y, m, d] = isoDate.split("-").map(Number);
  const dt = new Date(y, (m || 1) - 1, d || 1);
  const dow = dt.getDay();
  return {
    label: isoDate.slice(5).replace("-", "/"),
    weekday: WEEKDAYS[dow] ?? "",
    kind: dow === 6 ? "sat" : dow === 0 ? "sun" : "weekday",
  };
}

export default function App() {
  const [grid, setGrid] = useState<GridState | null>(null);
  const [history, setHistory] = useState<GridState[]>([]);
  const [paintTool, setPaintTool] = useState<string>("menu"); // "menu" | "pin" | pattern.symbol
  const [openCell, setOpenCell] = useState<{ staffIdx: number; day: string } | null>(null);
  const [daysCount, setDaysCount] = useState<14 | 31>(14);
  const [statusText, setStatusText] = useState("読み込み中...");

  useEffect(() => {
    (async () => {
      const injected = (window as unknown as { __NUSHIFT_INITIAL_GRID__?: GridState }).__NUSHIFT_INITIAL_GRID__;
      if (injected) {
        setGrid({ ...injected, updatedAt: new Date().toISOString() });
        setStatusText("施設データ読込完了（自動保存ON）");
        return;
      }
      const saved = await loadDraft().catch(() => null);
      if (saved) {
        setGrid(saved);
        setStatusText(`ローカル復元済み (${new Date(saved.updatedAt).toLocaleTimeString()})`);
        return;
      }
      await fetchSample(14);
    })();
  }, []);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpenCell(null);
    };
    const onDocClick = (e: MouseEvent) => {
      const target = e.target as HTMLElement | null;
      if (target && !target.closest(".ns-cell-wrap")) {
        setOpenCell(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("click", onDocClick);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("click", onDocClick);
    };
  }, []);

  async function fetchSample(count: 14 | 31 = daysCount) {
    setStatusText("シフトデータ読込中...");
    let data: any;
    try {
      const res = await fetch(`/api/v1/sample-grid?days_count=${count}`);
      if (!res.ok) {
        setStatusText(`シフトデータの読込に失敗しました（HTTP ${res.status} ${res.statusText}）`);
        return;
      }
      data = await res.json();
    } catch {
      setStatusText(`シフトデータの読込に失敗しました。通信状況を確認してください。`);
      return;
    }
    const next: GridState = { ...data, updatedAt: new Date().toISOString() };
    setGrid(next);
    setOpenCell(null);
    await saveDraft(next).catch(() => {});
    setStatusText(`初期データ読込完了（${count}日表示・自動保存ON）`);
  }

  function handleDaysToggle() {
    const nextCount: 14 | 31 = daysCount === 14 ? 31 : 14;
    setDaysCount(nextCount);
    fetchSample(nextCount);
  }

  function commit(next: GridState) {
    if (grid) setHistory((prev) => [...prev.slice(-19), grid]);
    const stamped = { ...next, updatedAt: new Date().toISOString() };
    setGrid(stamped);
    saveDraft(stamped)
      .then(() => setStatusText(`自動保存済み (${new Date().toLocaleTimeString()})`))
      .catch(() => setStatusText("ローカル保存に失敗"));
  }

  function applyPattern(staffIdx: number, day: string, sym: string) {
    if (!grid) return;
    const staff = grid.staff[staffIdx];
    if (staff.pinned[day]) return;
    const nextStaff = grid.staff.map((s, idx) =>
      idx === staffIdx ? { ...s, assignments: { ...s.assignments, [day]: sym } } : s,
    );
    commit({ ...grid, staff: nextStaff });
    setOpenCell(null);
  }

  function togglePin(staffIdx: number, day: string) {
    if (!grid) return;
    const staff = grid.staff[staffIdx];
    const isPinned = Boolean(staff.pinned[day]);
    const nextStaff = grid.staff.map((s, idx) =>
      idx === staffIdx ? { ...s, pinned: { ...s.pinned, [day]: !isPinned } } : s,
    );
    commit({ ...grid, staff: nextStaff });
    setOpenCell(null);
  }

  function handleCellClick(staffIdx: number, day: string) {
    if (!grid) return;
    if (paintTool === "pin") {
      togglePin(staffIdx, day);
      return;
    }
    if (paintTool !== "menu") {
      applyPattern(staffIdx, day, paintTool);
      return;
    }
    setOpenCell((cur) =>
      cur && cur.staffIdx === staffIdx && cur.day === day ? null : { staffIdx, day },
    );
  }

  function handleCellKeyDown(e: React.KeyboardEvent<HTMLButtonElement>, staffIdx: number, dayIdx: number) {
    if (!grid) return;
    const day = grid.days[dayIdx];
    if (e.key === "p" || e.key === "P") {
      e.preventDefault();
      togglePin(staffIdx, day);
      return;
    }
    if (e.key === "Delete" || e.key === "Backspace" || e.key === "0") {
      e.preventDefault();
      applyPattern(staffIdx, day, "休");
      return;
    }
    const num = Number(e.key);
    if (num >= 1 && num <= grid.patterns.length) {
      e.preventDefault();
      applyPattern(staffIdx, day, grid.patterns[num - 1].symbol);
      return;
    }
    const move = (r: number, c: number) => {
      const el = document.querySelector<HTMLButtonElement>(`[data-cell="${r}:${c}"]`);
      el?.focus();
    };
    if (e.key === "ArrowRight") { e.preventDefault(); move(staffIdx, Math.min(grid.days.length - 1, dayIdx + 1)); }
    if (e.key === "ArrowLeft") { e.preventDefault(); move(staffIdx, Math.max(0, dayIdx - 1)); }
    if (e.key === "ArrowDown") { e.preventDefault(); move(Math.min(grid.staff.length - 1, staffIdx + 1), dayIdx); }
    if (e.key === "ArrowUp") { e.preventDefault(); move(Math.max(0, staffIdx - 1), dayIdx); }
  }

  function handleUndo() {
    if (!history.length) return;
    const prev = history[history.length - 1];
    setHistory((h) => h.slice(0, -1));
    setGrid(prev);
    setOpenCell(null);
    saveDraft(prev).catch(() => {});
    setStatusText("1手戻しました");
  }

  if (!grid) {
    return <div className="ns-shell">{statusText}</div>;
  }

  return (
    <div className="ns-shell">
      <header className="ns-header-card">
        <div>
          <div className="ns-title-row">
            <span className="ns-badge-engine">⚡ NuShift</span>
            <h1 className="ns-title">月間シフトエディタ</h1>
          </div>
          <div className="ns-status">{statusText}</div>
        </div>
        <div className="ns-actions">
          <button type="button" onClick={handleUndo} disabled={!history.length} className="ns-btn">
            ↩ 元に戻す
          </button>
          <button type="button" onClick={handleDaysToggle} className="ns-btn">
            {daysCount === 14 ? "📅 31日（1ヶ月）表示へ" : "📅 14日表示へ"}
          </button>
          <button type="button" onClick={() => fetchSample(daysCount)} className="ns-btn">
            ↻ サンプルリセット
          </button>
        </div>
      </header>

      <div className="ns-toolbar">
        <div className="ns-paint-group" role="group" aria-label="入力モード">
          <span className="ns-paint-label">⚡ クイック入力:</span>
          <button
            type="button"
            className="ns-paint-btn"
            aria-pressed={paintTool === "menu"}
            onClick={() => setPaintTool("menu")}
          >
            選択メニュー
          </button>
          {grid.patterns.map((p) => (
            <button
              key={p.symbol}
              type="button"
              className="ns-paint-btn"
              aria-pressed={paintTool === p.symbol}
              onClick={() => { setPaintTool(p.symbol); setOpenCell(null); }}
            >
              {p.symbol}
            </button>
          ))}
          <button
            type="button"
            className="ns-paint-btn"
            aria-pressed={paintTool === "pin"}
            onClick={() => { setPaintTool("pin"); setOpenCell(null); }}
          >
            📌 固定切替
          </button>
        </div>
        <div className="ns-sev-legend">
          <span className="ns-sev-pill ns-sev-error">🔴 法令・配置基準違反</span>
          <span className="ns-sev-pill ns-sev-ok">🟢 適法・基準クリア</span>
        </div>
      </div>

      <div className="ns-grid-card">
        <div className="ns-grid-scroll">
          <table className="ns-table">
            <thead>
              <tr>
                <th className="ns-col-staff">職員</th>
                {grid.days.map((d) => {
                  const meta = dayMeta(d);
                  return (
                    <th key={d} className={meta.kind !== "weekday" ? `ns-${meta.kind}` : undefined}>
                      <div>{meta.label}</div>
                      <div style={{ fontSize: 10, fontWeight: 500 }}>{meta.weekday}</div>
                    </th>
                  );
                })}
                <th style={{ minWidth: 96 }}>出勤 / 時間</th>
                <th style={{ minWidth: 168 }}>法令チェック</th>
              </tr>
            </thead>
            <tbody>
              {grid.staff.map((s, sIdx) => {
                const summary = validateStaffRow(s, grid.days, grid.patterns);
                return (
                  <tr key={s.staff_id}>
                    <td className="ns-col-staff">
                      <div>{s.name}</div>
                      <div className="ns-staff-role">{s.role}</div>
                    </td>
                    {grid.days.map((d, dIdx) => {
                      const sym = s.assignments[d] ?? "休";
                      const pinned = Boolean(s.pinned[d]);
                      const c = SYMBOL_COLORS[sym] ?? SYMBOL_COLORS["休"];
                      const meta = dayMeta(d);
                      const isOpen = openCell?.staffIdx === sIdx && openCell?.day === d;
                      return (
                        <td key={d} className={meta.kind !== "weekday" ? `ns-${meta.kind}` : undefined}>
                          <div className="ns-cell-wrap">
                            <button
                              type="button"
                              data-cell={`${sIdx}:${dIdx}`}
                              onClick={() => handleCellClick(sIdx, d)}
                              onKeyDown={(e) => handleCellKeyDown(e, sIdx, dIdx)}
                              title={pinned ? "固定済み（クリックで固定解除メニュー）" : "クリックで勤務を選択（数字キー/P/Del対応）"}
                              className={`ns-cell-btn${pinned ? " ns-cell-pinned" : ""}`}
                              style={{ background: c.bg, color: c.fg }}
                            >
                              {pinned ? `📌${sym}` : sym}
                            </button>
                            {isOpen && (
                              <div className="ns-popover" role="menu">
                                {!pinned && grid.patterns.map((p) => (
                                  <button
                                    key={p.symbol}
                                    type="button"
                                    className="ns-popover-item"
                                    onClick={() => applyPattern(sIdx, d, p.symbol)}
                                  >
                                    <span>{p.symbol}</span>
                                    <span style={{ fontSize: 10, color: "#64748b" }}>{(p.work_minutes / 60).toFixed(1)}h</span>
                                  </button>
                                ))}
                                {!pinned && <div className="ns-popover-sep" />}
                                <button
                                  type="button"
                                  className="ns-popover-item"
                                  onClick={() => togglePin(sIdx, d)}
                                >
                                  <span>{pinned ? "🔓 固定を解除" : "📌 この日を固定"}</span>
                                </button>
                              </div>
                            )}
                          </div>
                        </td>
                      );
                    })}
                    <td className="ns-num">
                      {summary.workDays}日 / {summary.totalHours}h
                    </td>
                    <td>
                      {summary.issues.length === 0 ? (
                        <span className="ns-sev-pill ns-sev-ok">🟢 適法</span>
                      ) : (
                        <span className="ns-sev-pill ns-sev-error">🔴 {summary.issues[0]}</span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <td className="ns-col-staff">日別 出勤人数計</td>
                {grid.days.map((d) => {
                  const workingCount = grid.staff.filter((s) => (s.assignments[d] ?? "休") !== "休").length;
                  return (
                    <td key={d} style={{ color: workingCount < 2 ? "#b91c1c" : "#0f172a" }}>
                      {workingCount}名
                    </td>
                  );
                })}
                <td colSpan={2} style={{ fontSize: 11, color: "#64748b", fontWeight: 400, textAlign: "left", paddingLeft: 10 }}>
                  ※ 2名未満の日は赤表示されます
                </td>
              </tr>
            </tfoot>
          </table>
        </div>
      </div>
    </div>
  );
}

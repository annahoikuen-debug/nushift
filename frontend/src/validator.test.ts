import { test } from "node:test";
import { strictEqual, ok } from "node:assert";
import { validateStaffRow } from "./validator.ts";
import type { ShiftPatternDef, StaffRow } from "./db";

const defaultPatterns: ShiftPatternDef[] = [
    { symbol: "早", label: "早番", work_minutes: 60, break_minutes: 0 },
    { symbol: "日", label: "日勤", work_minutes: 480, break_minutes: 45 },
    { symbol: "遅", label: "遅番", work_minutes: 480, break_minutes: 45 },
    { symbol: "休", label: "休日", work_minutes: 0, break_minutes: 0 },
    { symbol: "残", label: "残業", work_minutes: 660, break_minutes: 60 },
];

const baseStaff: StaffRow = {
    staff_id: "staff-1",
    name: "テスト職員",
    role: "staff",
    daily_hours: 8,
    overtime_allowed: false,
    has_36_agreement: false,
    max_consecutive_days: 5,
    assignments: {},
    pinned: {},
};

test("正常系: 日勤1日で休憩・上限ともに問題なし", () => {
    const staff: StaffRow = { ...baseStaff, assignments: { "2026-10-01": "日" } };
    const result = validateStaffRow(staff, ["2026-10-01"], defaultPatterns);
    strictEqual(result.issues.length, 0);
    strictEqual(result.workDays, 1);
    strictEqual(result.totalHours, 8);
});

test("違反系: 1日上限超過（11時間勤務で36協定なし、上限10時間）", () => {
    const staff: StaffRow = {
        ...baseStaff,
        daily_hours: 8,
        assignments: { "2026-10-01": "残" },
    };
    const result = validateStaffRow(staff, ["2026-10-01"], defaultPatterns);
    ok(result.issues.length > 0);
    ok(result.issues[0].includes("1日上限超過"));
});

test("違反系: 連続勤務上限超過（6日連続で上限5日）", () => {
    const staff: StaffRow = {
        ...baseStaff,
        assignments: {
            "2026-10-01": "日",
            "2026-10-02": "日",
            "2026-10-03": "日",
            "2026-10-04": "日",
            "2026-10-05": "日",
            "2026-10-06": "日",
        },
    };
    const result = validateStaffRow(
        staff,
        ["2026-10-01", "2026-10-02", "2026-10-03", "2026-10-04", "2026-10-05", "2026-10-06"],
        defaultPatterns
    );
    ok(result.issues.some((i) => i.includes("連続勤務")));
});

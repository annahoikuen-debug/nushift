"""Python（statutory_rules.py）と TypeScript（frontend/src/validator.ts）の
休憩・残業境界値一致テスト (C19)。

境界値（6h, 6h01m, 8h, 8h01m）で、Python 側の ``required_break_minutes`` と
``daily_cap_minutes`` の判定が、validator.ts にハードコードされた式と一致する
ことを検証する。validator.ts は Node で実行できない環境を考慮し、
TS 側の式を等価な Python 関数として镜像（mirror）し、差分が出たら将来の
どちらかの変更を検知できるようにする。
"""
from __future__ import annotations

import unittest

from shiftai.statutory_rules import required_break_minutes


def _ts_required_break(work_minutes: int) -> int:
    """frontend/src/validator.ts:34 の式を镜像したもの。

    const reqBreak = workMin > 480 ? 60 : workMin > 360 ? 45 : 0;
    """
    return 60 if work_minutes > 480 else 45 if work_minutes > 360 else 0


def _ts_daily_cap(
    daily_hours: float, overtime_allowed: bool, has_36: bool
) -> int:
    """frontend/src/validator.ts:39-43 の式を镜像したもの。

    const base = Math.round(staff.daily_hours * 60);
    const cap = !overtime_allowed || !has_36
        ? Math.min(base, 480)
        : Math.min(Math.round(base * 1.25), 600);
    """
    from shiftai.domain import Contract

    contract = Contract(
        weekly_hours=daily_hours * 5,
        daily_hours=daily_hours,
        overtime_allowed=overtime_allowed,
        has_36_agreement=has_36,
    )
    # Python 側
    from shiftai.statutory_rules import daily_cap_minutes as py_cap

    py_value = py_cap(contract)
    # TS 側（镜像）
    base = round(daily_hours * 60)
    ts_value = (
        min(base, 480)
        if not overtime_allowed or not has_36
        else min(round(base * 1.25), 600)
    )
    assert py_value == ts_value, (
        f"daily_cap 不一致: daily_hours={daily_hours} "
        f"overtime={overtime_allowed} 36={has_36} py={py_value} ts={ts_value}"
    )
    return py_value


class BreakRulesEquivalenceTests(unittest.TestCase):
    """休憩境界値（6h, 6h01m, 8h, 8h01m）の一致確認。"""

    BOUNDARY_MINUTES = (0, 359, 360, 361, 420, 480, 481, 540, 600, 601)

    def test_break_rules_match_at_boundaries(self):
        for m in self.BOUNDARY_MINUTES:
            with self.subTest(work_minutes=m):
                self.assertEqual(
                    required_break_minutes(m),
                    _ts_required_break(m),
                    f"work_minutes={m} で Python/TS の必要休憩が不一致",
                )

    def test_key_boundaries_semantics(self):
        # 6h00m = 360 分: 休憩不要（TS: >360, PY: >360 で一致）
        self.assertEqual(required_break_minutes(360), 0)
        # 6h01m = 361 分: 45 分
        self.assertEqual(required_break_minutes(361), 45)
        # 8h00m = 480 分: 45 分（>480 ではないので 60 分にはならない）
        self.assertEqual(required_break_minutes(480), 45)
        # 8h01m = 481 分: 60 分
        self.assertEqual(required_break_minutes(481), 60)


class DailyCapEquivalenceTests(unittest.TestCase):
    """1日上限時間（残業あり/なし × 36協定あり/なし）の一致確認。"""

    def test_cap_matches_at_boundaries(self):
        for daily_hours in (4.0, 6.0, 8.0, 9.6, 10.0):
            for overtime in (True, False):
                for has_36 in (True, False):
                    with self.subTest(
                        daily_hours=daily_hours, overtime=overtime, has_36=has_36
                    ):
                        _ts_daily_cap(daily_hours, overtime, has_36)

    def test_no_agreement_caps_at_8h(self):
        # 36協定なし → 480 分（8時間）で頭打ち
        self.assertEqual(_ts_daily_cap(10.0, False, False), 480)
        self.assertEqual(_ts_daily_cap(8.0, False, False), 480)

    def test_with_agreement_caps_at_10h(self):
        # 36協定あり・残業可 → min(base*1.25, 600)
        self.assertEqual(_ts_daily_cap(8.0, True, True), 600)
        self.assertEqual(_ts_daily_cap(4.0, True, True), 300)


if __name__ == "__main__":
    unittest.main()

from datetime import date, time
from unittest.mock import patch

from shiftai import config, local_rules
from shiftai.domain import (
    AgeClass,
    ChildPlan,
    Contract,
    EmploymentType,
    FacilitySettings,
    Role,
    StaffMember,
)
from shiftai.monthly import MonthlySolveContext, solve_monthly_hierarchical
from shiftai.shift_patterns import ShiftPattern
from shiftai.standards import build_requirements


def _build_sample_context(days: list[date]) -> MonthlySolveContext:
    staff = []
    contracts = {}
    for i in range(1, 5):
        sid = f"staff_{i:02d}"
        c = Contract(
            weekly_hours=40.0,
            daily_hours=8.0,
            employment_type=EmploymentType.SEI,
            max_consecutive_days=5,
        )
        staff.append(
            StaffMember(
                staff_id=sid,
                name=f"常勤保育士_{i}",
                roles=(Role.HOIKUSHI,),
                contract=c,
            )
        )
        contracts[sid] = c

    patterns = [
        ShiftPattern(key="EARLY", label="早番", start=time(7, 30), end=time(16, 30)),
        ShiftPattern(key="MID", label="中番", start=time(8, 30), end=time(17, 30)),
        ShiftPattern(key="LATE", label="遅番", start=time(9, 30), end=time(18, 30)),
    ]

    children = [
        ChildPlan(
            child_id=f"c_{i:02d}",
            name=f"園児_{i}",
            day=d,
            age_class=AgeClass.AGE_2,
            arrive=time(8, 0),
            depart=time(18, 0),
        )
        for d in days
        for i in range(1, 13)
    ]

    settings = FacilitySettings()
    standard = local_rules.get_standard(local_rules.DEFAULT_PRESET_KEY)
    req_table = build_requirements(
        children=children,
        days=days,
        standard=standard,
        day_open=time(7, 0),
        day_close=time(19, 0),
    )

    return MonthlySolveContext(
        target_month="2026-11",
        all_days=days,
        staff=staff,
        contracts=contracts,
        preferences={},
        patterns=patterns,
        requirements=req_table,
        facility_settings=settings,
        fixed_assignments={},
        prior_duty_history={},
        monthly_holiday_target=2,
        children=children,
    )


def test_weekly_bound_hours_impact():
    """CHECK_BOUND_HOURS_WEEKLY を True にした際の違反件数変化を確認する。"""
    days = [date(2026, 11, d) for d in range(1, 8)]
    ctx = _build_sample_context(days)

    counts = {}
    for flag in (False, True):
        with patch.object(config, "CHECK_BOUND_HOURS_WEEKLY", flag):
            res = solve_monthly_hierarchical(ctx, time_limit_sec=20)
            counts[flag] = len(res.violations)
            print(f"CHECK_BOUND_HOURS_WEEKLY={flag}: violations={counts[flag]}")

    assert set(counts.keys()) == {False, True}

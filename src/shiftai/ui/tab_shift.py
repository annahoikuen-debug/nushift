"""タブ4「シフト表・微調整」: 日別のシフトグリッド表示と手動編集・再最適化。"""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd
import streamlit as st

from shiftai import gap_analysis, live_validation
from shiftai.config import COLOR_SHORTFALL, COLOR_SHORTFALL_INK, COLOR_WORK, COLOR_WORK_INK
from shiftai.domain import CellState, SolveResult
from shiftai.ui import components, gantt, state, theme

LOCK = components.LOCK


def _current_day() -> date | None:
    """selectbox で選ばれている日を返す。"""
    result = state.get(state.KEY_SOLVE_RESULT)
    options = components.day_options(result)
    if not options:
        return None
    return st.selectbox(
        "日付",
        options=options,
        format_func=theme.format_day,
        key="active_day",
    )


def _render_grid(result: SolveResult, day: date, slots: Any, staff: list[Any]) -> None:
    """シフトグリッドと職員別サマリ。"""
    fixed = state.normalize_fixed(state.get(state.KEY_FIXED_ASSIGNMENTS))
    shift_day = result.day(day)
    st.markdown(f"#### 🗓 {theme.format_day(day)} のシフト")
    components.cell_legend()
    view = st.radio(
        "表示形式",
        options=["マトリクス", "ガントチャート", "月間記号マトリクス"],
        horizontal=True,
        key="shift_grid_view",
        help="「ガントチャート」は職員ごとに勤務・休憩の横棒を時間軸上に並べます。"
        "「月間記号マトリクス」は全期間×全職員の早/日/遅/休を一覧表示します。"
        "時間帯ごとの有無を1セルずつ追うときは「マトリクス」が向いています。",
    )
    if view == "月間記号マトリクス":
        from shiftai.exporter import symbol_matrix_dataframe

        patterns = state.current_patterns()
        sym_df = symbol_matrix_dataframe(result, staff, slots=slots, patterns=patterns)
        if sym_df.empty:
            st.info("表示できる月間記号データがありません。")
        else:
            st.markdown("##### 📅 期間内シフト記号一覧（早/日/遅/休）")
            st.dataframe(
                sym_df,
                hide_index=True,
                width="stretch",
                height=520,
                key=f"symbol_matrix_view_{day.isoformat()}",
            )
            st.caption("※ 出勤日数・実働時間（時間換算）を右端に集計しています。")
        return

    left, right = st.columns([3, 1])
    with left:
        if view == "ガントチャート":
            gantt.render(
                shift_day,
                slots,
                staff,
                day=day,
                fixed=fixed,
                requirements=state.get(state.KEY_REQUIREMENTS),
            )
        else:
            frame = components.shift_grid_frame(shift_day, slots, staff, day=day, fixed=fixed)
            if frame.empty:
                st.info("この日のシフトがありません。")
            else:
                st.dataframe(
                    components.style_shift_grid(frame),
                    width="stretch",
                    height=520,
                    key=f"shift_grid_{day.isoformat()}",
                )
    with right:
        summary = components.staff_day_summary_frame(
            shift_day, slots, staff, result=result, day=day
        )
        st.markdown("##### 職員別サマリ & 制約状況")
        st.dataframe(
            summary,
            hide_index=True,
            width="stretch",
            height=520,
            key=f"shift_summary_{day.isoformat()}",
            column_config={
                "職員ID": st.column_config.TextColumn("職員ID", width="small"),
                "勤務分数": st.column_config.NumberColumn("勤務分数", format="%d"),
                "休憩分数": st.column_config.NumberColumn("休憩分数", format="%d"),
                "実働時間": st.column_config.NumberColumn("実働時間", format="%.2f"),
                "制約状況": st.column_config.TextColumn("制約状況", width="small"),
                "理由・指摘": st.column_config.TextColumn("理由・指摘", width="medium"),
            },
        )


def _apply_edits(
    edited: pd.DataFrame,
    baseline: pd.DataFrame,
    staff: list[Any],
    slots: Any,
    day: date,
) -> tuple[dict[tuple[str, date, str], CellState], dict[tuple[int, str], str]]:
    """編集差分から ``(確定マッピング, 差分)`` を作る。"""
    changes = components.diff_edits(edited, baseline)
    if not changes:
        return {}, {}
    labels = [components.row_label(m.staff_id, m.name) for m in staff]
    fixed = state.normalize_fixed(state.get(state.KEY_FIXED_ASSIGNMENTS))
    for (row, column), value in changes.items():
        if not (0 <= row < len(labels)):
            continue
        staff_id = labels[row].split(" ", 1)[0]
        try:
            cell = CellState(value)
        except ValueError:
            continue
        fixed[(staff_id, day, column)] = cell
    return fixed, changes


def _render_editor(result: SolveResult, day: date, slots: Any, staff: list[Any]) -> None:
    """``st.data_editor`` による手動微調整。"""
    shift_day = result.day(day)
    baseline = components.editable_grid_frame(shift_day, slots, staff)
    if baseline.empty:
        return
    st.markdown("##### ✏️ 微調整（セルの状態を変更できます）")
    slot_label = st.session_state.get("_fix_slot_label")
    staff_id = st.session_state.get("_fix_staff_id")
    if slot_label:
        st.markdown(f"修正セル: **{slot_label}**")
    if staff_id:
        name = state.staff_name_map().get(staff_id, "")
        who = f"{staff_id}（{name}）" if name else staff_id
        st.markdown(f"修正対象の職員: **{who}**")
    st.caption(
        f"💡 セルの状態を変更できます。変更後に「確定して再最適化」を押すと {LOCK} 印で固定されます。"
    )
    column_config = components.editable_column_config(slots)
    edited = st.data_editor(
        baseline,
        key="shift_editor",
        hide_index=True,
        num_rows="fixed",
        disabled=["職員"],
        column_config=column_config,
        width="stretch",
        height=420,
    )
    fixed, changes = _apply_edits(edited, baseline, staff, slots, day)
    if not changes:
        st.caption("変更はありません。セルをクリックして「勤務」「休憩」「オフ」を切り替えます。")
        with st.expander("🔎 現在のシフトの基準チェック結果（配置検証ビュー）", expanded=False):
            _render_live_check(baseline, day, slots, staff, key="base")
        return

    labels = [components.row_label(m.staff_id, m.name) for m in staff]
    live_report = _render_live_check(edited, day, slots, staff, key="edited")
    st.warning(f"未確定の変更が {len(changes)} セルあります。")
    st.dataframe(
        pd.DataFrame.from_records(
            [
                {
                    "職員": labels[row] if 0 <= row < len(labels) else f"行{row}",
                    "時間帯": column,
                    "変更後": value,
                }
                for (row, column), value in sorted(changes.items())
            ]
        ),
        hide_index=True,
        width="stretch",
        key=f"pending_edits_{day.isoformat()}",
    )

    left, right = st.columns(2)
    # fail-closed: 検証できない（live_report が None）ときも確定させない。
    # 以前は None を「問題なし」扱いにしていたため、必要人員未計算の状態で
    # 無検証の確定が通っていた。
    has_errors = live_report is None or live_report.has_errors
    if live_report is None:
        st.warning(
            "🔎 基準の即時チェックを実行できないため確定できません。"
            "必要人員を計算してから編集してください。"
        )
    with left:
        if st.button(
            f"✅ 変更を確定して再最適化する（{len(changes)} セル）",
            type="primary",
            width="stretch",
            key=f"apply_edits_{day.isoformat()}",
            # 配置基準・契約に抵触する変更は確定させない。
            # 修正前: ``disabled`` が無く、重大違反（人員不足・希望休出勤など）を
            # 含む変更でも確定でき、その結果 必要人員が法定基準を満たさない
            # 勤務表として公開されていた。
            disabled=has_errors,
            help=(
                "配置基準または契約に抵触する変更があります。"
                "上の「検証つきのビュー」で赤いセルを確認して修正してください。"
                if has_errors
                else None
            ),
        ):
            _commit_edits(fixed, len(changes))
    with right:
        if st.button(
            "↩️ 変更を破棄",
            width="stretch",
            key=f"discard_edits_{day.isoformat()}",
        ):
            st.session_state.pop("shift_editor", None)
            st.rerun()


def _render_live_check(
    frame: pd.DataFrame,
    day: date,
    slots: Any,
    staff: list[Any],
    *,
    key: str,
) -> Any:
    """編集途中のグリッドを即時に検証して、セル色の付いた表と指摘一覧を出す。

    ``st.data_editor`` は ``Styler`` を渡せないため、ここでは読み取り専用の
    色付きビューを隣に出し、「確定前」に問題が見えるようにする。

    検証できなかったときは ``None`` を返す。``None`` は
    「問題なし」ではなく「判定できない」なので、呼び出し側は
    安全側で停止させること。
    """
    table = state.get(state.KEY_REQUIREMENTS)
    if table is None:
        # 検証できない.None は「検証の結果が問題なし」と区別して扱う。
        # 呼び出し側の fail-closed 判定で「検証不能」を検出できるよう、
        # 理由を返す。
        st.markdown("##### 🔎 検証つきのビュー（確定前）")
        st.warning(
            "基準の即時チェックを実行できないため、確定できません。"
            "必要人員を計算してから編集してください。"
        )
        return None
    grid = components.editable_indexed_frame(frame, slots, staff)
    report = live_validation.validate_day(
        day,
        table,
        staff,
        slots,
        grid,
        preferences=state.get(state.KEY_PREFERENCES) or {},
        settings=state.current_settings(),
        standard=state.current_standard(),
        staff_name_map=state.staff_name_map(),
    )
    labels = {components.row_label(m.staff_id, m.name): m.staff_id for m in staff}
    if report.issues:
        with st.expander(
            f"🔍 基準の即時チェック（{report.summary()}）", expanded=report.has_errors
        ):
            if report.has_errors:
                st.error(
                    "この変更のまま確定すると配置基準・契約に抵触します。"
                    "赤い枠のセルを確認してください。"
                )
            else:
                st.warning("運用上の注意があります（確定はできます）。")
            st.dataframe(
                live_validation.to_dataframe(report),
                hide_index=True,
                width="stretch",
                key=f"live_issues_{key}_{day.isoformat()}",
            )
    st.markdown("##### 🔎 検証つきのビュー（確定前）")
    st.dataframe(
        components.style_live_grid(grid, report, row_labels=labels),
        width="stretch",
        height=420,
        key=f"live_grid_{key}_{day.isoformat()}",
    )
    st.caption("赤枠＝配置基準・契約に抵触、橙枠＝運用上の注意、下線＝時間帯全体で人数が不足。")
    # 呼び出し側（確定ボタン）が ``disabled=`` に使うため、
    # 検証レポートを返す。返さないと重大違反のある変更でも確定できてしまう。
    return report


def _commit_edits(fixed: dict[tuple[str, date, str], CellState], count: int) -> None:
    """確定したセルを保存し、そのまま再最適化する。"""
    from shiftai.ui import tab_solve

    state.set(state.KEY_FIXED_ASSIGNMENTS, fixed)
    st.session_state.pop("shift_editor", None)
    try:
        with st.status(f"{count} セルを確定し、再最適化しています…", expanded=True) as status:
            tab_solve.run_solve()
            status.update(label="再最適化が完了しました", state="complete")
        st.rerun()
    except Exception as exc:  # noqa: BLE001 - 再最適化の失敗で画面を落とさない
        st.error(f"再最適化に失敗しました（確定は保持されています）: {exc}")


def _render_fixed_list(day: date | None = None) -> None:
    """固定済みセルの一覧と全解除。"""
    fixed = state.normalize_fixed(state.get(state.KEY_FIXED_ASSIGNMENTS))
    with st.expander(f"🔒 手動で確定したセル（{len(fixed)} 件）", expanded=False):
        if not fixed:
            st.caption("確定されたセルはありません。")
            return
        names = state.staff_name_map()
        records = [
            {
                "職員ID": staff_id,
                "氏名": names.get(staff_id, ""),
                "日付": theme.format_day(fixed_day),
                "時間帯": label,
                "状態": CellState(cell).value,
            }
            for (staff_id, fixed_day, label), cell in sorted(
                fixed.items(), key=lambda kv: (kv[0][1], kv[0][0], kv[0][2])
            )
        ]
        st.dataframe(records, hide_index=True, width="stretch", key="fixed_list")
        active_day = day or st.session_state.get("active_day")
        day_fixed_count = (
            sum(1 for (_, d, _) in fixed.keys() if d == active_day) if active_day else 0
        )
        if day_fixed_count > 0 and active_day is not None:
            c1, c2 = st.columns(2)
            if c1.button(
                f"🔓 本日（{theme.format_day(active_day)}）の確定のみ解除（{day_fixed_count} 件）",
                key="clear_fixed_day",
                width="stretch",
            ):
                remaining = {k: v for k, v in fixed.items() if k[1] != active_day}
                state.set(state.KEY_FIXED_ASSIGNMENTS, remaining)
                st.session_state.pop("shift_editor", None)
                st.rerun()
            if c2.button("🔓 すべての確定を全解除する", key="clear_fixed", width="stretch"):
                state.reset(state.KEY_FIXED_ASSIGNMENTS)
                st.session_state.pop("shift_editor", None)
                st.rerun()
        else:
            if st.button("🔓 すべての確定を解除する", key="clear_fixed", width="stretch"):
                state.reset(state.KEY_FIXED_ASSIGNMENTS)
                st.session_state.pop("shift_editor", None)
                st.rerun()


def _render_weekday_pivot(result: SolveResult, slots: Any) -> None:
    """職員×曜日の勤務分数ピボット表。"""
    st.markdown("#### 📅 曜日別サマリー（勤務分数）")
    frame = components.weekday_pivot_frame(result, slots)
    if frame.empty:
        st.info("集計できるデータがありません。")
        return
    with st.expander("曜日別の集計ピボット表（クリックで展開）", expanded=False):
        st.dataframe(frame, width="stretch", key="weekday_pivot", height=320)
        st.caption(
            "※ 各曜日の合計時間を、週あたりの法定勤務時間（目安40時間前後）と照らし合わせてご確認ください。"
        )


def _render_coverage_matrix(result: SolveResult) -> None:
    """基準充足マトリクス。"""
    table = state.get(state.KEY_REQUIREMENTS)
    staff = state.get(state.KEY_STAFF) or []
    if table is None:
        return
    with st.expander("🧮 基準充足マトリクス（配置数／必要数）", expanded=False):
        frame = gap_analysis.coverage_matrix(table, result, staff)
        if frame.empty:
            st.info("表示できるデータがありません。")
            return
        styled = frame.style.map(
            lambda v: (
                ""
                if "/" not in str(v)
                else (
                    f"background-color: {COLOR_SHORTFALL}33; color: {COLOR_SHORTFALL_INK}; font-weight:600;"
                    if int(str(v).split("/")[0]) < int(str(v).split("/")[1])
                    else f"background-color: {COLOR_WORK}1a; color: {COLOR_WORK_INK};"
                )
            )
        )
        st.dataframe(styled, width="stretch", key="coverage_matrix")
        st.caption("赤＝配置数が必要数に届いていない時間帯（法令・基準の未達）。")


def _render_score_explanation(result: SolveResult, day: date) -> None:
    """Timefold 思想に基づくスコア説明・制約起因分析 (Score Explanation & Indictment)。"""
    st.markdown("#### 🎯 AIスコア説明・制約起因分析 (Timefold Score Explanation)")
    score = result.score
    if score is None:
        st.info("スコア詳細情報がありません。")
        return

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(
        "Hard スコア (適法性)",
        f"{score.hard_score}",
        delta="完全適法 (BLOCKER 0)"
        if score.hard_score == 0
        else f"{abs(score.hard_score)} 件違反",
        delta_color="normal" if score.hard_score == 0 else "inverse",
    )
    c2.metric(
        "Medium スコア (事業・余剰)",
        f"{score.medium_score:.1f}",
        help="余剰配置・パート契約時間差異・欠員枠のペナルティ。0に近いほど効率的です。",
    )
    c3.metric(
        "Soft スコア (満足度ペナルティ)",
        f"{score.soft_score:.1f}",
        help="0に近いほど希望休・公平性・休憩が理想的に組まれています。",
    )
    c4.metric(
        "総合判定",
        "適法 (Feasible)" if score.is_feasible else "警告あり (Violations)",
    )

    # 過剰制約（Overconstrained Shortfall）の明示
    shortfalls = result.overconstrained_shortfalls or result.stats.get(
        "overconstrained_shortfalls", []
    )
    if shortfalls:
        st.error(
            f"⚠️ 【要ヘルプ・外部派遣】人員・有資格者が不足しているスロットが {len(shortfalls)} 件あります。"
            "現状の配置枠では法令配置基準を満たせないため、外部応援または契約時間の延長を検討してください。"
        )
        with st.expander(f"📋 不足スロット一覧（{len(shortfalls)} 件）", expanded=True):
            st.dataframe(
                pd.DataFrame(shortfalls),
                hide_index=True,
                width="stretch",
                key="overconstrained_shortfalls_table",
            )

    # 当日の Indictment（職員×日付のペナルティ起因）
    day_indictments = [
        {
            "職員ID": ind.staff_id,
            "ハード違反数": ind.hard_penalty_count,
            "ソフトペナルティ": round(ind.soft_penalty_total, 1),
            "ペナルティ合計": round(ind.total_penalty, 1),
            "起因制約・理由": "; ".join(ind.violations),
        }
        for (sid, d), ind in score.indictments.items()
        if d == day and ind.total_penalty > 0
    ]
    with st.expander(
        f"🔍 {theme.format_day(day)} の制約ペナルティ起因分析 (Constraint Indictments)",
        expanded=bool(day_indictments),
    ):
        if not day_indictments:
            st.success(f"{theme.format_day(day)} はすべての制約に適合しています（ペナルティ 0）。")
        else:
            st.dataframe(
                pd.DataFrame(day_indictments),
                hide_index=True,
                width="stretch",
                key=f"indictments_day_{day.isoformat()}",
            )
            st.caption(
                "※ なぜこのシフトになったのか、各職員のシフトがどのルールに起因してペナルティを受けているかを逆引き表示しています。"
            )


def _apply_fix_target() -> None:
    """違反一覧の「修正」ボタンで指定された対象を反映する。

    違反一覧は読み取り専用なので、どこを直せばよいかは分かるが、
    実際の編集画面へ誘導する手段がなかった。ここでは日付を切り替え、
    時間帯ラベル・職員ID を session に残して案内を出す。
    """
    target = state.take_fix_target()
    if target is None:
        return
    iso_day, staff_id, slot_label = target
    wanted = None
    if iso_day:
        try:
            wanted = date.fromisoformat(iso_day)
        except ValueError:
            wanted = None
    options = components.day_options(state.get(state.KEY_SOLVE_RESULT))
    staff_map = state.staff_name_map()
    name = staff_map.get(staff_id, "") if staff_id else ""
    who = f"{staff_id}（{name}）" if staff_id and name else (staff_id or "")

    if wanted is not None:
        if wanted not in options:
            st.session_state.pop("_fix_slot_label", None)
            st.session_state.pop("_fix_staff_id", None)
            st.warning("修正対象の日付が現在のシフトに存在しません。期間を確認してください。")
            st.session_state[state.KEY_FIX_REQUESTED] = False
            return
        st.session_state["active_day"] = wanted

    if slot_label is not None:
        # 日付・時間帯まで特定できる違反（不足時間帯など）
        st.session_state["_fix_slot_label"] = slot_label
        st.session_state.pop("_fix_staff_id", None)
        result = state.get(state.KEY_SOLVE_RESULT)
        slots = state.current_slots()
        staff = state.get(state.KEY_STAFF) or []
        shift_day = result.day(wanted) if wanted is not None else None
        slot_obj = next((s for s in (slots or []) if s.label == slot_label), None)
        candidates: list[str] = []
        candidate_items: list[tuple[str, str]] = []
        if shift_day is not None and slot_obj is not None:
            for member in staff:
                sid = getattr(member, "staff_id", None)
                if not sid or sid == staff_id:
                    continue
                if shift_day.get(sid, slot_obj) is CellState.OFF:
                    mname = staff_map.get(sid, "")
                    candidates.append(f"{sid}（{mname}）" if mname else sid)
                    candidate_items.append((sid, mname))
        shown = ", ".join(candidates[:5])
        more = f"（他 {len(candidates) - 5} 名）" if len(candidates) > 5 else ""
        st.info(
            f"🎯 修正対象: {theme.format_day(wanted)} ／ {slot_label} の時間帯。\n\n"
            "1. 下の候補ボタンまたは「✏️ 微調整」で値を変更する\n"
            "2. 「✅ 変更を確定して再最適化」を押す（確定しないと反映されません）\n"
            "3. 解消したら上の「出力前の確認」が ✅ になります\n\n"
            f"この時間帯にオフの職員候補: {shown}{more}"
        )
        if candidate_items and wanted is not None:
            st.markdown("##### ➕ ワンクリックで勤務を割り当てる（おすすめ候補）")
            top_candidates = candidate_items[:3]
            cols = st.columns(len(top_candidates))
            for i, (csid, cname) in enumerate(top_candidates):
                btn_label = f"＋ {csid}（{cname}）を配置" if cname else f"＋ {csid} を配置"
                if cols[i].button(
                    btn_label,
                    key=f"quick_assign_{wanted}_{csid}_{slot_label}",
                    type="primary",
                    width="stretch",
                ):
                    current_fixed = dict(
                        state.normalize_fixed(state.get(state.KEY_FIXED_ASSIGNMENTS))
                    )
                    current_fixed[(csid, wanted, slot_label)] = CellState.WORK
                    _commit_edits(current_fixed, 1)
    elif staff_id is not None:
        # 職員までは特定できるが日・時間帯は特定できない違反（月間時間など）
        st.session_state["_fix_staff_id"] = staff_id
        st.session_state.pop("_fix_slot_label", None)
        day_part = f"{theme.format_day(wanted)} ／ " if wanted is not None else ""
        st.info(
            f"🎯 修正対象: {day_part}{who} の勤務。\n\n"
            "1. 下の「✏️ 微調整」で該当職員の行を「勤務」「休憩」「オフ」に変える\n"
            "2. 「✅ 変更を確定して再最適化」を押す（確定しないと反映されません）\n"
            "3. 解消したら上の「出力前の確認」が ✅ になります"
        )
    else:
        st.warning("修正対象の日付・職員・時間帯のいずれも特定できていません。")
    st.session_state[state.KEY_FIX_REQUESTED] = False


def render_section(*, in_simple: bool = False) -> None:
    """シフト表の本体。

    ``in_simple=True`` はシンプルモードの「② シフト作成」の中に
    埋め込む場合の描画。ステップ表示と大きな見出しは出さず、
    区切りと小見出しだけを出す。タブ4 の本体と同じ内容を
    1 か所しか持たせないための入口。
    """
    st.divider()
    if in_simple:
        st.subheader("🚻 シフト表・微調整")
    _apply_fix_target()
    result = state.get(state.KEY_SOLVE_RESULT)
    if result is None or not result.shift_days:
        theme.empty_state(f"まず{theme.tab_ref(2)}（シフト作成）でシフトを作成してください。")
        theme.stuck_hint(3, "シフトがまだ作成されていません。")
        return
    staff = state.get(state.KEY_STAFF) or []
    if not staff:
        st.warning("職員データが未投入です。")
        theme.stuck_hint(3, "職員データが 0 名です。")
        return
    slots = state.current_slots()
    if not slots:
        st.error("時間帯を生成できません。サイドバーの開所・閉所時刻を確認してください。")
        theme.stuck_hint(3, "開所・閉所時刻を確認してください。")
        return

    day = _current_day()
    if day is None:
        st.warning("表示できる日がありません。")
        theme.stuck_hint(3, "表示できる日がありません。")
        return

    _render_grid(result, day, slots, staff)
    st.divider()
    _render_editor(result, day, slots, staff)
    st.button(
        f"✅ 修正を確定したら {theme.tab_ref_for('export')} に戻って確認する",
        key="back_to_export_check",
        width="stretch",
        help=(
            "「出力前の確認」がすべて ✅ になると、ダウンロードが有効になります。"
            "ここを押すと出力タブへ移動します。"
        ),
        on_click=theme.goto_tab,
        args=("export",),
    )
    st.divider()
    _render_fixed_list(day)
    st.divider()
    _render_weekday_pivot(result, slots)
    st.divider()
    _render_coverage_matrix(result)
    st.divider()
    _render_score_explanation(result, day)
    st.divider()
    components.render_fairness_panel(
        result,
        staff,
        slots,
        standard=state.current_standard(),
        patterns=state.current_patterns(),
    )
    theme.caveat_box()
    if in_simple:
        theme.next_step_hint(2)
    else:
        theme.next_step_hint(3)


def render() -> None:
    """タブ4（上級者モード）の本体。

    描画の中身は :func:`render_section` に集約する。ここでは
    ステップ表示と大きな見出しだけを出す。
    """
    theme.step_indicator(3)
    theme.heading(3)
    render_section(in_simple=False)

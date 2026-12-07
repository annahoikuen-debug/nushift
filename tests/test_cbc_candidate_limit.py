"""CBC 選択時に区間候補上限が 150 に抑えられることを検証する単体テスト (C13)。

``config.MAX_INTERVAL_CANDIDATES``（HiGHS 用は 400）に対し、CBC のみが使える
環境では ``MAX_INTERVAL_CANDIDATES_CBC``（150）が実効上限になることを、
``model_builder._add_interval_block`` が False（フォールバック）を返すことで確認する。
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import pulp

from shiftai import config
from shiftai.model_builder import _add_interval_block, _ModelCtx


def _make_seq_all_workable(n: int) -> dict[int, object]:
    """全セルが在勤可能（未固定の LpVariable）な列を作る。

    区間候補はランごとに O(n^2) で列挙される。全セル許可のラン 1 本にすると
    候補数は n(n+1)/2 になる。n=30 なら 465 > 400。n=20 なら 210 > 150。
    """
    return {i: pulp.LpVariable(f"cell_{i}", 0, 1, pulp.LpBinary) for i in range(n)}


def _candidates_for(n: int) -> int:
    from shiftai.model_builder import _interval_candidates

    candidates, _ = _interval_candidates(_make_seq_all_workable(n), n)
    return len(candidates)


class CbcCandidateLimitTests(unittest.TestCase):
    def test_config_defines_cbc_limit(self):
        self.assertEqual(config.MAX_INTERVAL_CANDIDATES_CBC, 150)
        self.assertLess(config.MAX_INTERVAL_CANDIDATES_CBC, config.MAX_INTERVAL_CANDIDATES)

    def test_candidate_generation_exceeds_both_limits(self):
        # n=30 で 465 個: 400 と 150 のどちらも超える規模を用意できる
        self.assertGreater(_candidates_for(30), config.MAX_INTERVAL_CANDIDATES)
        self.assertGreater(_candidates_for(30), config.MAX_INTERVAL_CANDIDATES_CBC)
        # n=20 で 210 個: 400 以下・150 超え（CBC だけが弾かれる帯域）
        c20 = _candidates_for(20)
        self.assertGreater(c20, config.MAX_INTERVAL_CANDIDATES_CBC)
        self.assertLessEqual(c20, config.MAX_INTERVAL_CANDIDATES)

    def test_cbc_only_environment_rejects_above_150(self):
        # CBC のみ利用可能（HiGHS なし）を模倣 → 上限 150
        with (
            patch("shiftai.solver_core.backend.is_cbc_available", return_value=True),
            patch("shiftai.solver_core.backend.is_highs_available", return_value=False),
        ):
            ctx = _ModelCtx(prob=__import__("pulp").LpProblem("t", __import__("pulp").LpMinimize))
            # n=20 → 210 候補（>150, <=400）。CBC 環境では False（フォールバック）になる
            ok = _add_interval_block(ctx, _make_seq_all_workable(20), "duty_test", 20)
            self.assertFalse(ok)

    def test_highs_environment_accepts_above_150(self):
        # HiGHS 利用可能 → 上限 400。210 候補は制約を張れる（True）
        with (
            patch("shiftai.solver_core.backend.is_cbc_available", return_value=False),
            patch("shiftai.solver_core.backend.is_highs_available", return_value=True),
        ):
            ctx = _ModelCtx(prob=__import__("pulp").LpProblem("t", __import__("pulp").LpMinimize))
            ok = _add_interval_block(ctx, _make_seq_all_workable(20), "duty_test", 20)
            self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()

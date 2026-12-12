# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Michael L. McKnight (ML), ML Innovations Research Lab
# Prompt Amplifier: https://github.com/ZodiacDog/Prompt-Amplifier · contributor: Korg (AI assistant)
import itertools
import unittest

from prompt_amplifier import policy
from prompt_amplifier.analyzer import LEX


class PolicyTests(unittest.TestCase):
    def test_weights_and_severities_match_lexicon(self):
        gaps = sorted(LEX["gaps"], key=lambda g: g["id"])
        self.assertEqual(tuple(g["weight"] for g in gaps), policy.WEIGHTS)
        sev = {"high": 3, "medium": 2, "low": 1}
        self.assertEqual(tuple(sev[g["severity"]] for g in gaps), policy.SEVERITY)
        self.assertEqual((LEX["thresholds"]["pass_through"], LEX["thresholds"]["light_polish"]),
                         (policy.PASS_MIN, policy.LIGHT_MIN))

    def test_score_bounds_for_every_combination(self):
        for flags in itertools.product((False, True), repeat=policy.GAP_COUNT):
            s = policy.score(flags)
            self.assertTrue(0 <= s <= 100)
            self.assertEqual(s, max(0, 100 - sum(w for f, w in zip(flags, policy.WEIGHTS) if f)))

    def test_action_thresholds(self):
        self.assertEqual([policy.action_for(s) for s in (100, 90, 89, 70, 69, 0)], [1, 1, 2, 2, 3, 3])

    def test_classify(self):
        self.assertEqual(policy.classify([False, True, False, True, False, False, True, False]), ([2, 4, 7], 3))
        self.assertEqual(policy.classify([False] * 8), ([], 0))
        # BROAD_REQUEST (id 8) is medium severity and last in priority
        self.assertEqual(policy.classify([False] * 6 + [True, True]), ([7, 8], 2))
        self.assertEqual(policy.score([False] * 6 + [True, True]), 75)

    def test_coach_zero_nag(self):
        for n in range(policy.GAP_COUNT + 1):
            self.assertEqual(policy.coach(policy.PASS_THROUGH, n, True), (0, 0))
            self.assertLessEqual(policy.coach(policy.AMPLIFY, n, False)[0], min(n, 3))
        self.assertEqual(policy.coach(policy.LIGHT_POLISH, 5, True), (2, 1))
        self.assertEqual(policy.coach(policy.LIGHT_POLISH, 5, False), (1, 1))

    def test_select_format(self):
        self.assertEqual(policy.select_format(1, 1), (1, 0))
        self.assertEqual(policy.select_format(1, 2), (1, 1))
        self.assertEqual(policy.select_format(1, 3), (1, 2))
        self.assertEqual(policy.select_format(4, 1), (4, 2))
        self.assertEqual(policy.select_format(0, 1), (1, 0))
        self.assertEqual(policy.select_format(7, 2), (1, 1))


if __name__ == "__main__":
    unittest.main()

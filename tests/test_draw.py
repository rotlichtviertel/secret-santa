import unittest
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
from pathlib import Path
from tempfile import TemporaryDirectory

from draw import NAMES, Draw, DrawError, choose_recipient


class DrawTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.draw = Draw(Path(temp.name) / "santa.sqlite3")
        self.draw.initialize()

    def test_all_players_at_once(self):
        with ThreadPoolExecutor(max_workers=len(NAMES)) as pool:
            pairs = list(pool.map(self.draw.assign, range(1, len(NAMES) + 1), NAMES))
        self.assertEqual(len(pairs), 11)
        self.assertCountEqual([p.recipient for p in pairs], NAMES)
        self.assertTrue(all(p.giver != p.recipient for p in pairs))
        with self.assertRaisesRegex(DrawError, "не осталось"):
            self.draw.assign(999, "Ксюша")
        self.assertEqual(self.draw.assign(1, "Юля"), pairs[0])

    def test_all_last_two_combinations(self):
        for giver in NAMES:
            for other in set(NAMES) - {giver}:
                for available in combinations(NAMES, 2):
                    chosen = choose_recipient(giver, {giver, other}, set(available))
                    self.assertIn(chosen, available)
                    self.assertNotEqual(chosen, giver)
                    self.assertNotIn(other, set(available) - {chosen})

    def test_two_accounts_try_same_name(self):
        def claim(uid):
            try:
                return self.draw.assign(uid, "Юля")
            except DrawError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(claim, [12, 13]))
        self.assertEqual(results.count(None), 1)
        self.assertEqual(len(self.draw.players()), 1)

    def test_restart_and_name_validation(self):
        with self.assertRaisesRegex(DrawError, "нет в списке"):
            self.draw.assign(1, "Вася")
        pair = self.draw.assign(1, "   аРТЕМ ")
        self.assertEqual(pair.giver, "Артём")
        another = Draw(self.draw.path)
        another.initialize()
        self.assertEqual(another.lookup(1), pair)
        self.assertEqual(another.assign(1, "Настя"), pair)
        with self.assertRaisesRegex(DrawError, "уже участвовали"):
            another.assign(2, "Артём")
        self.assertEqual(another.players(), {"Артём": 1})

    def test_undo_releases_only_one_pair(self):
        pairs = [self.draw.assign(uid, name) for uid, name in enumerate(NAMES, 1)]
        self.assertTrue(self.draw.undo("Даня"))
        self.assertFalse(self.draw.undo("Даня"))
        self.assertIsNone(self.draw.lookup(1))
        self.assertEqual(self.draw.assign(50, "Даня"), pairs[0])
        self.assertEqual(self.draw.lookup(2), pairs[1])
        self.draw.reset()
        self.assertEqual(self.draw.players(), {})
        self.assertEqual(self.draw.assign(50, "Адам").giver, "Адам")

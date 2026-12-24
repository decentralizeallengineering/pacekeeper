"""One tool per job: `pacekeeper tick` forwards to tickwise, and several sessions can share one snapshot."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pacekeeper import hook, meters


def limits(five, seven, now, five_left=4 * 3600, seven_left=3 * 86400):
    return {"rate_limits": {"five_hour": {"used_percentage": five, "resets_at": now + five_left},
                            "seven_day": {"used_percentage": seven, "resets_at": now + seven_left}}}


class Join(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.d = Path(tmp.name)
        self.now = time.time()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("PACEKEEPER_", "TICKWISE_"))}
        self.env.update(PACEKEEPER_STATE_DIR=str(self.d), XDG_STATE_HOME=str(self.d), XDG_CONFIG_HOME=str(self.d))

    def run_cli(self, module, *args, **env):
        path = str(ROOT / "tickwise") if module == "tickwise" else str(ROOT)
        r = subprocess.run([sys.executable, "-m", module, *args], env={**self.env, "PYTHONPATH": path, **env}, cwd=self.d,
                           capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def save(self, *a, **k):
        meters.write_snapshot(limits(*a, self.now, **k), self.now, self.d / "usage-state.json")

    def tick(self, *args, **env):
        r = self.run_cli("pacekeeper", "tick", *args, **env)
        self.assertIn("replaced by `tickwise next`", r.stderr)
        return int(r.stdout.split()[0]), r.stdout

    def test_tick_prints_what_tickwise_prints_and_shares_its_state(self):
        peek = int(self.run_cli("tickwise", "next", "--peek").stdout)
        self.assertEqual(self.tick("--progress", "quiet")[0], peek)
        self.assertEqual(int(self.run_cli("tickwise", "next").stdout), 2 * peek)

    def test_tick_dry_run_saves_nothing(self):
        self.assertEqual([self.tick("--dry-run")[0] for _ in range(2)], [900, 900])

    def test_tick_good_is_the_same_as_quiet(self):
        self.assertEqual(self.tick("--dry-run", "--progress", "good"), self.tick("--dry-run"))

    def test_tick_bad_stays_at_the_shortest_interval(self):
        got = [self.tick("--progress", "bad") for _ in range(3)]
        self.assertEqual([g[0] for g in got], [900] * 3)
        self.assertIn("progress bad", got[0][1])

    def test_tick_old_variables_still_work(self):
        env = {"PACEKEEPER_TICK_MIN": "300", "PACEKEEPER_TICK_BASE": "500"}
        self.assertEqual([self.tick(**env)[0] for _ in range(2)], [300, 500])
        self.save(50, 1)
        self.assertEqual(self.tick("--dry-run", PACEKEEPER_TICK_HIGH_5H="40")[0], 3600)

    def test_week_over_its_line_slows_tick_and_tickwise(self):
        self.save(1, 50)  # four of seven days gone: the even line is 57%
        self.assertEqual(self.tick("--dry-run")[0], 900)
        self.save(1, 60)
        secs, out = self.tick("--dry-run")
        self.assertEqual(secs, 3600)
        self.assertIn("7d usage 60% is over its even line 57%", out)
        self.assertEqual(int(self.run_cli("tickwise", "next", "--peek").stdout), 3600)

    def test_idle_session_does_not_overwrite_a_newer_reading(self):
        self.save(60, 30)
        self.save(20, 10)                                      # same windows, an older and lower reading
        self.save(5, 10, five_left=-60, seven_left=3 * 86400)  # a window that is over
        m = meters.read_snapshot(self.d / "usage-state.json")
        self.assertEqual((m["5h"].used, m["7d"].used), (60, 30))
        self.save(1, 31, five_left=5 * 3600)                   # the next window starts low
        m = meters.read_snapshot(self.d / "usage-state.json")
        self.assertEqual((m["5h"].used, m["7d"].used), (1, 31))

    def test_week_note_once_per_session_and_window(self):
        def say(seven, session="s", week=True, **k):
            ms = meters.parse_snapshot({**limits(1, seven, self.now, **k), "captured_at": self.now})
            cfg = {**hook.DEFAULTS, **({} if week else {"week": None})}
            return hook.decide_week(session, self.now, cfg, ms, self.d)
        self.assertIsNone(say(89))
        self.assertIsNone(say(91, week=False))
        self.assertIn("7d usage is at 91%", say(91))
        self.assertIsNone(say(92))
        self.assertIn("7d", say(91, session="other"))
        self.assertIn("7d", say(91, seven_left=6 * 86400))

    def test_hook_joins_both_notes(self):
        self.save(85, 95)
        r = subprocess.run([sys.executable, "-m", "pacekeeper", "hook"], env={**self.env, "PYTHONPATH": str(ROOT)}, cwd=self.d,
                           input='{"session_id": "s", "hook_event_name": "UserPromptSubmit"}', capture_output=True, text=True,
                           timeout=60, check=False)
        note = json.loads(r.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertIn("5h usage is at 85%", note)
        self.assertIn("7d usage is at 95%", note)


if __name__ == "__main__":
    unittest.main()

from pathlib import Path
import json
import tomllib
import unittest
from unittest.mock import patch
from test_phase1 import PlatformCase
from tools.release_files import eligible

ROOT = Path(__file__).resolve().parents[1]


class Distribution(unittest.TestCase):
    def test_narration_network_isolation(self):
        dockerfile = (ROOT / "Dockerfile").read_text()
        render = [line for line in dockerfile.splitlines()
                  if line.startswith("RUN ") and "python3 tools/python_films.py" in line
                  and "--fetch" not in line]
        self.assertEqual(len(render), 1)
        self.assertTrue(render[0].startswith("RUN --network=none "))

    def test_narration_level_corrections(self):
        from tools.python_films import level_adjustment
        self.assertAlmostEqual(level_adjustment(-24.4, -9.7), 7.4)
        self.assertAlmostEqual(level_adjustment(-16.7, 0.4), -1.9)
        self.assertEqual(level_adjustment(-17, -2.5), 0)
        self.assertLess(level_adjustment(-11, -2), 0)
        self.assertLessEqual(level_adjustment(-55, -34), 12)
        self.assertGreater(level_adjustment(-22, -9), 0)

    def test_media_timeline_bounds(self):
        from tools.film_audit import timeline
        cue = "WEBVTT\n\n00:00:00.000 --> 00:01:00.000\nReview"
        self.assertEqual(timeline(cue, 60), 1)
        for text, duration in [(cue, 59), (cue, 62), (cue+"\n"+cue, 60),
                               (cue.replace("Review", ""), 60)]:
            with self.assertRaises(ValueError):
                timeline(text, duration)

    def test_caption_clock(self):
        from tools.python_films import seconds, stamp
        for ms in (0, 59999, 60000, 127123, 3600000, 3789123):
            self.assertAlmostEqual(seconds(stamp(ms)), ms/1000)
        for value in ("00:60:00.000", "00:00:60.000", "00:00:00x123"):
            with self.assertRaises(ValueError):
                seconds(value)

    def test_release_exclusions(self):
        for name in (
            "instance/db",
            "static/.env.prod",
            "tests/tmp.sqlite3-wal",
            "static/credentials.json",
            "../secret.py",
            "docs/login.png",
            "tools/__pycache__/demo.pyc",
            "static/private.key",
            "output/archive.zip",
        ):
            self.assertFalse(eligible(name), name)
        for name in (
            "app.py",
            "static/sw.js",
            "templates/base.html",
            "tests/test_phase7.py",
            "translations/ar.json",
            "study_words.json",
        ):
            self.assertTrue(eligible(name), name)

    def test_offline_assets(self):
        manifest = json.loads((ROOT / "static/manifest.json").read_text())
        for icon in manifest["icons"]:
            self.assertTrue((ROOT / icon["src"].lstrip("/")).is_file())
        for asset in ("pyodide.js", "pyodide.asm.wasm", "python_stdlib.zip"):
            self.assertGreater(
                (ROOT / "static/vendor/pyodide" / asset).stat().st_size, 1000
            )

    def test_scheduler_is_separate(self):
        config = (ROOT / "fly.toml").read_text()
        self.assertNotIn("reminders =", config)
        workflow = (ROOT / ".github/workflows/reminders.yml").read_text()
        self.assertIn("cron: '17 * * * *'", workflow)
        self.assertIn("reminder_worker.py --once", workflow)
        self.assertIn("flyctl console --app michel-learnflow", workflow)
        parsed = tomllib.loads(config)
        service = parsed["http_service"]
        self.assertEqual(service["min_machines_running"], 0)
        self.assertEqual(service["auto_stop_machines"], "stop")
        self.assertTrue(service["auto_start_machines"])
        self.assertEqual(parsed["primary_region"], "sin")
        self.assertEqual(parsed["vm"][0]["memory"], "512mb")
        self.assertEqual(service["processes"], ["web"])


class Release(PlatformCase):
    def test_health_contract(self):
        response = self.c.get("/healthz")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json, {"ok": True, "version": "1.5.1"})

    def test_deployment_revision(self):
        for value in ("a" * 40, "invalid", "b" * 39 + "\n"):
            with patch.dict("os.environ", LEARNFLOW_REVISION=value):
                response = self.c.get("/healthz")
                expected = value if value == "a" * 40 else None
                self.assertEqual(response.headers.get("X-LearnFlow-Revision"), expected)
        self.assertIn(b'type="password"', self.c.get("/login").data)

    def test_new_release_overrides_initial_fly_revision(self):
        workflow = (ROOT / ".github/workflows/deploy.yml").read_text()
        self.assertIn('LEARNFLOW_DEPLOY_SHA=$GITHUB_SHA', workflow)
        with patch.dict("os.environ", LEARNFLOW_REVISION="a" * 40, LEARNFLOW_DEPLOY_SHA="b" * 40):
            self.assertEqual(self.c.get("/healthz").headers["X-LearnFlow-Revision"], "b" * 40)

    def test_private_responses_and_logout(self):
        self.login()
        for path in ("/portfolio", "/notifications", "/analytics", "/paths"):
            response = self.c.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
        self.post("/logout")
        self.assertEqual(self.c.get("/portfolio").status_code, 302)

    def test_runtime_cannot_use_network_or_origin(self):
        self.login()
        r = self.c.get("/code/runtime")
        self.assertEqual(r.status_code, 200)
        policy = r.headers["Content-Security-Policy"]
        self.assertIn("connect-src 'none'", policy)
        self.assertIn("sandbox allow-scripts", policy)
        self.assertNotIn("allow-same-origin", policy)

    def test_cross_role_and_csrf(self):
        self.login()
        for path in ("/admin/team", "/admin/analytics", "/admin/cms"):
            self.assertEqual(self.c.get(path).status_code, 403)
        for path in ("/api/ask", "/notifications", "/portfolio"):
            self.assertEqual(self.c.post(path).status_code, 400)

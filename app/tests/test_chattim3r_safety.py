from __future__ import annotations

import unittest
from pathlib import Path


SERVER_FILE = Path(__file__).resolve().parents[1] / "core" / "runtime" / "webbased_server.py"


class Chattim3rSafetyTests(unittest.TestCase):
    def test_failed_send_uses_configured_interval_not_fast_retry(self) -> None:
        source = SERVER_FILE.read_text(encoding="utf-8")
        loop = source[source.index("    def chattim3r_loop"):source.index("    def _json_has_runtime_token")]

        self.assertIn('runtime["next_run"][platform] = finished + minutes * 60', loop)
        self.assertNotIn("else 30", loop)
        self.assertNotIn("neuer Versuch in 30 Sekunden", loop)


if __name__ == "__main__":
    unittest.main()

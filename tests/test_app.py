"""Exercise a fresh bin and the printable booklet without reading anyone's inventory."""

import json
import os
from unittest.mock import patch
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "demo"))


class AppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        home = tempfile.TemporaryDirectory()
        cls.addClassCleanup(home.cleanup)
        with patch.dict(os.environ, BRICKS_HOME=home.name):
            import server
        cls.test_home = Path(home.name)
        if server.HOME != cls.test_home:
            raise RuntimeError("The test server must have its own empty bin")

        server.AGENT = None
        server.load_designs()
        cls.app = server
        http = server.BrickServer(("127.0.0.1", 0), server.Handler)
        server.PORT = http.server_port
        cls.url = f"http://127.0.0.1:{server.PORT}"
        threading.Thread(target=http.serve_forever, daemon=True).start()
        cls.addClassCleanup(http.server_close)
        cls.addClassCleanup(http.shutdown)

    def setUp(self):
        (self.test_home / "inventory.json").unlink(missing_ok=True)

    def fetch(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = Request(self.url + path, data=data, headers={"Origin": self.url})
        with urlopen(req, timeout=30) as response:
            return response.read()

    def test_sample_and_manual_entry(self):
        state = json.loads(self.fetch("/api/state"))
        self.assertTrue(state["sample"])
        self.assertEqual(sum(r["qty"] for r in state["inventory"]), 36)
        self.assertEqual(state["parts"]["3003"], "Brick 2 x 2")
        self.fetch("/api/inventory", {"inventory": []})
        row = {"part": "3003", "color": 1, "qty": 2}
        self.fetch("/api/library/add", {"rows": [row, row]})
        state = json.loads(self.fetch("/api/state"))
        self.assertFalse(state["sample"])
        self.assertEqual(state["inventory"], [{**row, "qty": 4}])
        self.assertIn(b"3003,1,4", self.fetch("/api/library.csv"))

    def test_assets_and_booklet(self):
        for asset in ("bin.svg", "bin.js", "bin.css", "base.css", "booklet.css"):
            self.assertTrue(self.fetch("/static/" + asset))
        self.assertTrue(self.fetch("/fonts/BricolageGrotesque-latin.woff2").startswith(b"wOF2"))
        designs = json.loads(self.fetch("/api/designs"))
        model = next(d for d in designs if d["ok"])
        path = "/booklet/" + model["id"]
        html = self.fetch(path)
        self.assertIn(b"Print or save PDF", html)
        self.assertIn(b'Step 1</h2>', html)
        self.assertNotIn(b'loading="lazy"', html)
        if (self.app.LDRAW / "parts").is_dir():
            requests = ["/img/" + model["id"] + ".png", path + "/0.png", path + "/1.png"]
            requests += ["/part/3003/1.png?v=2"] * 12
            with ThreadPoolExecutor(max_workers=12) as pool:
                for data in pool.map(self.fetch, requests):
                    self.assertTrue(data.startswith(b"\x89PNG"))

    def test_photo_disagreement(self):
        row = {"part": "3003", "color": "Blue", "qty": 2, "sure": "high"}
        first = self.app.clean_read([row])
        second = self.app.clean_read([{**row, "qty": 3}])
        result, = self.app.reconcile(first, second)
        self.assertEqual(result["qty"], 2)
        self.assertTrue(result["check"])


if __name__ == "__main__":
    unittest.main()

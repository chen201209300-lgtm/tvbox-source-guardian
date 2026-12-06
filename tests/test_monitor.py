import unittest
from monitor import parse_config, first_vod_id

class ConfigTests(unittest.TestCase):
    def test_single_repo(self):
        cfg = parse_config({"sites": [{"name": "demo", "api": "https://example.org/api/"}]})
        self.assertEqual(cfg["shape"], "tvbox_config")
        self.assertEqual(len(cfg["sites"]), 1)

    def test_multi_repo(self):
        cfg = parse_config({"urls": ["https://example.org/a.json"]})
        self.assertEqual(cfg["shape"], "multi_repo")
        self.assertEqual(len(cfg["repos"]), 1)

    def test_nested_sites(self):
        cfg = parse_config({"data": {"sites": [{"name": "x"}]}})
        self.assertEqual(cfg["shape"], "tvbox_config")

    def test_bad_shape(self):
        self.assertEqual(parse_config({"hello": "world"})["shape"], "json")

    def test_lifecycle_retires_after_three_failures(self):
        from monitor import apply_lifecycle
        old = [{"url": "https://x.test/a.json", "failure_streak": 2}]
        row = {"url": "https://x.test/a.json", "authorized": True,
               "http_ok": False, "structure_ok": False, "discovered_sites": []}
        result = apply_lifecycle([row], old)[0]
        self.assertTrue(result["retired"])
        self.assertFalse(result["active"])

    def test_lifecycle_counts_search_detail_failure(self):
        from monitor import apply_lifecycle
        old = [{"url": "https://x.test/a.json", "failure_streak": 1}]
        row = {"url": "https://x.test/a.json", "authorized": True,
               "http_ok": True, "structure_ok": True, "search_ok": False,
               "detail_ok": False, "discovered_sites": [{"api": "https://x.test/api/"}]}
        result = apply_lifecycle([row], old)[0]
        self.assertEqual(result["failure_streak"], 2)
        self.assertFalse(result["retired"])

    def test_lifecycle_requires_two_successes_before_activation(self):
        from monitor import apply_lifecycle
        row = {"url": "https://x.test/a.json", "authorized": True,
               "http_ok": True, "structure_ok": True,
               "discovered_sites": [{"search_ok": True, "detail_ok": True}]}
        first = apply_lifecycle([row], [])[0]
        self.assertFalse(first["active"])
        self.assertEqual(first["success_streak"], 1)
        second_row = {"url": "https://x.test/a.json", "authorized": True,
                      "http_ok": True, "structure_ok": True,
                      "discovered_sites": [{"search_ok": True, "detail_ok": True}]}
        second = apply_lifecycle([second_row], [first])[0]
        self.assertTrue(second["active"])
        self.assertEqual(second["success_streak"], 2)

    def test_lifecycle_recovers_after_retirement_with_two_successes(self):
        from monitor import apply_lifecycle
        old = [{"url": "https://x.test/a.json", "failure_streak": 3, "success_streak": 0}]
        row = {"url": "https://x.test/a.json", "authorized": True,
               "http_ok": True, "structure_ok": True,
               "discovered_sites": [{"search_ok": True, "detail_ok": True}]}
        first = apply_lifecycle([row], old)[0]
        self.assertTrue(first["retired"])
        self.assertFalse(first["active"])
        row2 = {"url": "https://x.test/a.json", "authorized": True,
                "http_ok": True, "structure_ok": True,
                "discovered_sites": [{"search_ok": True, "detail_ok": True}]}
        second = apply_lifecycle([row2], [first])[0]
        self.assertFalse(second["retired"])
        self.assertTrue(second["active"])

    def test_first_id(self):
        self.assertEqual(first_vod_id({"list": [{"vod_id": 17}]}), 17)
        self.assertIsNone(first_vod_id({"list": []}))

if __name__ == "__main__":
    unittest.main()

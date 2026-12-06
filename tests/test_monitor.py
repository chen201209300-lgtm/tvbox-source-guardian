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

    def test_first_id(self):
        self.assertEqual(first_vod_id({"list": [{"vod_id": 17}]}), 17)
        self.assertIsNone(first_vod_id({"list": []}))

if __name__ == "__main__":
    unittest.main()

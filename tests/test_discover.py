import unittest
from discover import rank_repo, discover, relevant

class DiscoveryTests(unittest.TestCase):
    def test_relevance_filters_unrelated_repositories(self):
        self.assertFalse(relevant({"full_name":"demo/pose-analyzer","description":"exercise pose estimator"}, "open_media"))
        self.assertTrue(relevant({"full_name":"iptv-org/iptv","description":"public IPTV channels"}, "free_iptv"))

    def test_license_and_category_score(self):
        item = {"full_name":"demo/open-media","description":"public domain media",
                "license":{"spdx_id":"MIT"},"pushed_at":"2026-11-01T00:00:00Z",
                "html_url":"https://github.com/demo/open-media","default_branch":"main",
                "stargazers_count":5}
        result = rank_repo(item, "open_media")
        self.assertEqual(result["status"], "待审核")
        self.assertTrue(result["review_required"])
        self.assertGreaterEqual(result["discovery_score"], 4)

    def test_blocked_repo_not_promoted(self):
        item = {"full_name":"demo/crack-iptv","description":"premium paid iptv crack",
                "license":None,"pushed_at":"2026-11-01T00:00:00Z"}
        self.assertEqual(rank_repo(item, "free_iptv")["discovery_score"], 0)

    def test_discovery_never_auto_activates(self):
        calls = []
        def fake(url):
            calls.append(url)
            return {"items":[{"full_name":"demo/repo","description":"open","license":{"spdx_id":"MIT"},
                              "pushed_at":"2026-11-01T00:00:00Z","html_url":"https://github.com/demo/repo"}]}
        result = discover(fake)
        self.assertEqual(result["summary"]["auto_activated"], 0)
        self.assertTrue(all(x["review_required"] for x in result["candidates"]))
        self.assertGreater(len(calls), 0)

if __name__ == "__main__":
    unittest.main()

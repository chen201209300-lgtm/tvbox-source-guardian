import unittest
from discover import rank_repo, discover, relevant, inspect_config_payload, inspect_github_repo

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

    def test_inspect_single_repo_config(self):
        result = inspect_config_payload('{"sites":[{"name":"demo","api":"https://media.example/api.php"}]}')
        self.assertEqual(result["format"], "tvbox_single_repo")
        self.assertTrue(result["structure_ok"])
        self.assertEqual(len(result["site_api_candidates"]), 1)

    def test_inspect_multi_repo_config(self):
        result = inspect_config_payload('{"urls":["https://example.org/a.json"]}')
        self.assertEqual(result["format"], "tvbox_multi_repo")
        self.assertTrue(result["structure_ok"])
        self.assertEqual(result["repo_count"], 1)

    def test_inspect_m3u(self):
        result = inspect_config_payload("#EXTM3U\n#EXTINF:-1,Demo\nhttps://media.example/live.m3u8")
        self.assertEqual(result["format"], "m3u_or_text_playlist")
        self.assertEqual(result["channel_count"], 1)
        self.assertTrue(result["structure_ok"])


    def test_spider_scripts_are_not_misclassified_as_site_apis(self):
        result = inspect_config_payload('{"sites":[{"name":"Spider","api":"https://example.org/spider.js"},{"name":"VOD","api":"https://example.org/api.php"}]}')
        self.assertEqual(len(result["site_api_candidates"]), 1)
        self.assertEqual(len(result["script_refs"]), 1)

    def test_child_config_is_fetched_for_structure_only(self):
        def fake_get(url):
            if "/repos/demo/config" in url and "/git/trees/" not in url:
                return {"default_branch":"main"}
            return {"tree":[{"type":"blob","path":"tvbox.json"}]}
        def fake_raw(url):
            return '{"urls":[{"name":"child","url":"https://public.example/child.json"}]}'
        def fake_child(url):
            self.assertEqual(url, "https://public.example/child.json")
            return '{"sites":[{"name":"Child site","api":"https://site.example/api.php"}]}'
        result = inspect_github_repo({"url":"https://github.com/demo/config"}, fake_get, fake_raw, fake_child)
        self.assertEqual(len(result["child_config_checks"]), 1)
        self.assertEqual(result["valid_config_files"], 2)
        self.assertEqual(len(result["site_api_candidates"]), 1)
        self.assertFalse(result["site_apis_tested"])

    def test_inspect_github_repo_extracts_but_does_not_probe_apis(self):
        def fake_get(url):
            if "/repos/demo/config" in url and "/git/trees/" not in url:
                return {"default_branch":"main"}
            return {"tree":[{"type":"blob","path":"tvbox.json"}]}
        def fake_raw(url):
            return '{"sites":[{"name":"Demo","api":"https://site.example/api.php"}]}'
        result = inspect_github_repo({"url":"https://github.com/demo/config"}, fake_get, fake_raw)
        self.assertTrue(result["repo_available"])
        self.assertEqual(result["valid_config_files"], 1)
        self.assertEqual(len(result["site_api_candidates"]), 1)
        self.assertFalse(result["site_apis_tested"])
        self.assertFalse(result["media_playback_tested"])

    def test_discovery_never_auto_activates(self):
        calls = []
        def fake(url):
            calls.append(url)
            return {"items":[{"full_name":"demo/repo","description":"tvbox config","license":{"spdx_id":"MIT"},
                              "pushed_at":"2026-11-01T00:00:00Z","html_url":"https://github.com/demo/repo"}]}
        def no_probe(candidate):
            return {"inspection_status":"test stub", "valid_config_files":0, "site_api_candidates":[]}
        result = discover(fake, no_probe)
        self.assertEqual(result["summary"]["auto_activated"], 0)
        self.assertTrue(all(x["review_required"] for x in result["candidates"]))
        self.assertGreater(len(calls), 0)

if __name__ == "__main__":
    unittest.main()

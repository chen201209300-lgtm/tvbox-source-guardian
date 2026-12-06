import unittest
from legal_catalog import canonical_license, pick_mp4, build_catalog, build_item, search_docs

class LegalCatalogTests(unittest.TestCase):
    def test_only_allowlisted_licenses_pass(self):
        self.assertEqual(canonical_license("https://creativecommons.org/publicdomain/zero/1.0/"), "https://creativecommons.org/publicdomain/zero/1.0/")
        self.assertEqual(canonical_license("https://creativecommons.org/licenses/by-nc/4.0/"), "")
        self.assertEqual(canonical_license("http://creativecommons.org/licenses/publicdomain/"), "https://creativecommons.org/licenses/publicdomain/")
        self.assertEqual(canonical_license(""), "")

    def test_mp4_picker_skips_private_preview_and_large_files(self):
        files = [
            {"name":"preview.mp4","size":"1000"},
            {"name":"private.mp4","size":"1000","private":"true"},
            {"name":"huge.mp4","size":"9999999999"},
            {"name":"feature.mp4","size":"2000000","format":"MPEG4"}
        ]
        self.assertEqual(pick_mp4(files)["name"], "feature.mp4")

    def test_build_item_requires_license_and_probe(self):
        def metadata(url):
            return {"metadata":{"title":"Demo","licenseurl":"https://creativecommons.org/publicdomain/zero/1.0/","collection":["prelinger"]},
                    "files":[{"name":"demo.mp4","size":"1000","format":"MPEG4"}]}
        item = build_item("demo", {"title":"Demo"}, metadata, lambda url: {"ok": True, "final_url":url,"method":"test"})
        self.assertEqual(item["rights_status"], "explicit_allowlisted_license")
        self.assertTrue(item["stream_probe_ok"])
        self.assertEqual(item["device_playback"], "not_verified")
        self.assertIsNone(build_item("demo", {"title":"Demo"}, lambda url: {"metadata":{"licenseurl":"https://creativecommons.org/licenses/by-nc/4.0/"},"files":[{"name":"x.mp4"}]}, lambda url: {"ok":True}))

    def test_search_is_limited_to_prelinger_public_domain(self):
        seen = []
        def fake(url):
            seen.append(url)
            return {"response":{"docs":[
                {"identifier":"pd","licenseurl":"http://creativecommons.org/licenses/publicdomain/","collection":["prelinger"]},
                {"identifier":"unlicensed","licenseurl":"","collection":["prelinger"]},
                {"identifier":"user-upload","licenseurl":"http://creativecommons.org/licenses/publicdomain/","collection":["opensource_movies"]}
            ]}}
        rows = search_docs(fake)
        self.assertIn("collection%3Aprelinger", seen[0])
        self.assertIn("licenseurl%3Ahttp%2Apublicdomain%2A", seen[0])
        self.assertEqual([x["identifier"] for x in rows], ["pd"])

    def test_item_requires_trusted_prelinger_collection(self):
        def untrusted(url):
            return {"metadata":{"title":"Demo","licenseurl":"https://creativecommons.org/publicdomain/zero/1.0/","collection":["opensource_movies"]},
                    "files":[{"name":"demo.mp4","size":"1000","format":"MPEG4"}]}
        self.assertIsNone(build_item("demo", {"title":"Demo"}, untrusted, lambda url: {"ok":True}))
        def trusted(url):
            return {"metadata":{"title":"Prelinger film","licenseurl":"https://creativecommons.org/publicdomain/zero/1.0/","collection":["prelinger"]},
                    "files":[{"name":"film.mp4","size":"1000","format":"MPEG4"}]}
        self.assertIsNotNone(build_item("demo", {"title":"Prelinger film"}, trusted, lambda url: {"ok":True}))

    def test_catalog_does_not_claim_device_playback(self):
        docs = [{"identifier":"one","title":"One"}]
        item = {"id":"one","title":"One","license":"CC0","stream_probe_ok":True,"device_playback":"not_verified"}
        result = build_catalog(lambda: docs, lambda ident,row:item)
        self.assertEqual(result["summary"]["device_playback_verified"], 0)
        self.assertEqual(result["items"][0]["device_playback"], "not_verified")

if __name__ == "__main__":
    unittest.main()

import unittest
from archivewatch_probe import login_ok, movie_url, api_url

class ArchiveWatchTests(unittest.TestCase):
    def test_login_requires_auth_and_active_status(self):
        self.assertTrue(login_ok({"user_info":{"auth":1,"status":"Active"}}))
        self.assertFalse(login_ok({"user_info":{"auth":0,"status":"Active"}}))
        self.assertFalse(login_ok({"user_info":{"auth":1,"status":"Expired"}}))

    def test_movie_url_uses_vod_id_and_extension(self):
        self.assertEqual(movie_url({"stream_id":123,"container_extension":"mp4"}),
                         "https://archivewatch-pulse.benwilkoff.workers.dev/movie/archivewatch/archivewatch/123.mp4")
        self.assertEqual(movie_url({"stream_id":123,"container_extension":"m3u8"}).endswith("/123.m3u8"), True)
        self.assertEqual(movie_url({"name":"no id"}), "")

    def test_api_url_encodes_public_credentials_and_action(self):
        self.assertIn("username=archivewatch", api_url())
        self.assertIn("action=get_vod_streams", api_url("get_vod_streams"))

if __name__ == "__main__":
    unittest.main()

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gamdl.app.auth import (
    BROWSER_IMPORT_PERMISSION_HINT,
    AuthManager,
    BrowserType,
    LoginMethod,
    SessionStatus,
)
from gamdl.app.paths import AppPaths


COOKIES_TEXT = """# Netscape HTTP Cookie File
.apple.com\tTRUE\t/wss\tFALSE\t0\tgeo\tCN, path=/
.music.apple.com\tTRUE\t/\tTRUE\t0\tmedia-user-token\ttest-media-user-token
"""


class AuthCookiesImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tempdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tempdir.cleanup)
        self.paths = AppPaths(base_dir=Path(self.tempdir.name), app_name="GamdlTest")
        self.manager = AuthManager(self.paths)
        self.paths.ensure()
        self.keyring_values = {}
        self.manager.token_store._keyring = lambda: self  # type: ignore[method-assign]

    def get_password(self, service: str, username: str) -> str | None:
        return self.keyring_values.get((service, username))

    def set_password(self, service: str, username: str, token: str) -> None:
        self.keyring_values[(service, username)] = token

    def delete_password(self, service: str, username: str) -> None:
        self.keyring_values.pop((service, username), None)

    def _verified_session(self, storefront: str = "cn") -> SessionStatus:
        return SessionStatus(
            connected=True,
            storefront=storefront,
            language="zh-CN",
            active_subscription=True,
        )

    def test_import_from_netscape_cookies_stores_token_and_session(self):
        with patch.object(
            self.manager,
            "_verify_token",
            return_value=self._verified_session(),
        ) as verify:
            status = self.manager.import_from_netscape_cookies(
                COOKIES_TEXT,
                language="zh-CN",
            )

        verify.assert_called_once_with("test-media-user-token", language="zh-CN")
        self.assertTrue(status.connected)
        self.assertEqual(status.login_method, LoginMethod.COOKIES_FILE.value)
        self.assertIsNone(status.browser)
        self.assertEqual(status.storefront, "cn")
        self.assertEqual(
            self.keyring_values[("gamdl.desktop", "media-user-token")],
            "test-media-user-token",
        )
        self.assertTrue(self.manager.get_session_status().connected)

    def test_import_accepts_http_only_cookie_prefix(self):
        cookies_text = (
            "#HttpOnly_.music.apple.com\tTRUE\t/\tTRUE\t0\t"
            "media-user-token\thttp-only-token\n"
        )

        with patch.object(
            self.manager,
            "_verify_token",
            return_value=self._verified_session(),
        ):
            status = self.manager.import_from_netscape_cookies(cookies_text)

        self.assertEqual(status.login_method, LoginMethod.COOKIES_FILE.value)
        self.assertEqual(
            self.keyring_values[("gamdl.desktop", "media-user-token")],
            "http-only-token",
        )

    def test_import_rejects_non_apple_music_domains(self):
        cookies_text = ".example.com\tTRUE\t/\tTRUE\t0\tmedia-user-token\tother-token\n"

        with self.assertRaisesRegex(ValueError, "media-user-token"):
            self.manager.import_from_netscape_cookies(cookies_text)

        self.assertFalse(self.keyring_values)

    def test_import_rejects_empty_cookies(self):
        with self.assertRaisesRegex(ValueError, "media-user-token"):
            self.manager.import_from_netscape_cookies("# Netscape HTTP Cookie File\n")

    def test_browser_import_surfaces_permission_hint(self):
        with patch.object(
            self.manager,
            "_load_browser_cookies",
            side_effect=RuntimeError("Unable to read database file"),
        ):
            with self.assertRaises(RuntimeError) as context:
                self.manager.import_from_browser(BrowserType.CHROME)

        self.assertIn("Unable to read database file", str(context.exception))
        self.assertIn(BROWSER_IMPORT_PERMISSION_HINT, str(context.exception))

    def test_import_from_browser_accepts_browser_type_value(self):
        with patch.object(
            self.manager,
            "_load_browser_cookies",
            side_effect=RuntimeError("Failed to find cookies for Edge browser"),
        ) as loader:
            with self.assertRaises(RuntimeError):
                self.manager.import_from_browser(BrowserType.EDGE)

        self.assertEqual(loader.call_args.args[0].value, "edge")


if __name__ == "__main__":
    unittest.main()

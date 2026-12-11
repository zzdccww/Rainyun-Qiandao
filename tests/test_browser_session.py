import os
import unittest
from unittest.mock import Mock, patch

from rainyun.browser.session import BrowserSession
from rainyun.config import Config


class BrowserEnvironmentTests(unittest.TestCase):
    def test_linux_display_mode_preserves_native_browser_without_injection(self):
        for mode, headless in [("false", None), ("new", "--headless=new"), ("", "--headless")]:
            with (
                self.subTest(mode=mode),
                patch.dict(os.environ, {"CHROME_HEADLESS_MODE": mode, "CHROMEDRIVER_LOG_PATH": ""}),
                patch("rainyun.browser.session.webdriver.Chrome") as chrome,
                patch("rainyun.browser.session.os.path.exists", return_value=True),
                patch("rainyun.browser.session.tempfile.mkdtemp", return_value="test-temp"),
            ):
                chrome.return_value = Mock()
                session = BrowserSession(Config.from_env({}), debug=False, linux=True)
                driver, _, _ = session.start()
                args = chrome.call_args.kwargs["options"].arguments
                self.assertEqual([arg for arg in args if arg.startswith("--headless")], [headless] if headless else [])
                self.assertEqual(
                    chrome.call_args.kwargs["options"].capabilities["goog:loggingPrefs"],
                    {"browser": "ALL"},
                )
                driver.execute_cdp_cmd.assert_not_called()
                session.close()
                driver.quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()

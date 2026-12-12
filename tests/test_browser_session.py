import os
import unittest
from unittest.mock import Mock, patch

from rainyun.browser.session import BrowserSession
from rainyun.config import Config


class BrowserEnvironmentTests(unittest.TestCase):
    def test_driver_compatibility_settings_only_apply_to_linux_display_mode(self):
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
                if mode == "false":
                    options = chrome.call_args.kwargs["options"]
                    self.assertEqual(options.experimental_options["excludeSwitches"], ["enable-automation"])
                    self.assertIn("--disable-background-timer-throttling", args)
                    self.assertIn("--window-size=1280,900", args)
                    self.assertNotIn("--disable-gpu", args)
                    driver.execute_cdp_cmd.assert_called_once()
                else:
                    self.assertNotIn("--disable-blink-features=AutomationControlled", args)
                    driver.execute_cdp_cmd.assert_not_called()
                session.close()
                driver.quit.assert_called_once()

    def test_document_configuration_error_closes_browser_and_fails_startup(self):
        with (
            patch.dict(os.environ, {"CHROME_HEADLESS_MODE": "false"}),
            patch.object(BrowserSession, "_init_selenium") as init,
        ):
            driver = Mock()
            driver.execute_cdp_cmd.side_effect = RuntimeError("CDP unavailable")
            init.return_value = driver
            session = BrowserSession(Config.from_env({}), debug=False, linux=True)
            with self.assertRaisesRegex(RuntimeError, "CDP unavailable"):
                session.start()
            driver.quit.assert_called_once()
            self.assertIsNone(session.driver)


@unittest.skipUnless(os.environ.get("RAINYUN_BROWSER_TESTS") == "1", "set RAINYUN_BROWSER_TESTS=1 to run Chrome fixtures")
class BrowserDocumentTests(unittest.TestCase):
    def test_cleanup_removes_driver_markers_and_preserves_native_functions(self):
        from selenium import webdriver
        from selenium.webdriver.support.wait import WebDriverWait

        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        driver = webdriver.Chrome(options=options)
        try:
            BrowserSession._configure_driver_documents(driver)
            driver.get("data:text/html,<p>Browser document fixture</p>")
            driver.execute_script("""
                window.cdc_test_marker = true;
                document.$cdc_test_marker = true;
                window.fixtureArray = Array;
                window.fixtureStringify = JSON.stringify;
            """)
            WebDriverWait(driver, 2).until(lambda d: d.execute_script("""
                return !('cdc_test_marker' in window) && !('$cdc_test_marker' in document);
            """))
            self.assertTrue(driver.execute_script("""
                return Array === window.fixtureArray && JSON.stringify === window.fixtureStringify
                  && new Array(1, 2).join(',') === '1,2';
            """))
        finally:
            driver.quit()


if __name__ == "__main__":
    unittest.main()

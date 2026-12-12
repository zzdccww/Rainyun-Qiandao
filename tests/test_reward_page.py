import unittest
import os
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait

from rainyun.browser.locators import XPATH_CONFIG
from rainyun.browser.pages import RewardPage


class RewardElement:
    def __init__(self, text, on_click=None, visible=True, enabled=True):
        self.text = text
        self.on_click = on_click
        self.visible = visible
        self.enabled = enabled
        self.clicks = 0

    def is_displayed(self):
        return self.visible

    def is_enabled(self):
        return self.enabled

    def click(self):
        self.clicks += 1
        if self.on_click:
            self.on_click()


class RewardDriver:
    def __init__(self, outcome="done", already_signed=False):
        self.outcome = outcome
        self.current_url = ""
        self.dialog_open = False
        self.frame_open = False
        self.switch_to = Mock()
        self.entry = RewardElement("每日签到 已完成" if already_signed else "每日签到 去签到", self.open_dialog)
        self.dialog = RewardElement("选择今日奖励")
        self.status = RewardElement("选择今日奖励 每天可任选一种奖励")
        self.points = RewardElement("500 积分 可提现或抵扣续费", self.claim_points)
        self.frame = RewardElement("captcha")

    def get(self, url):
        self.current_url = url

    def open_dialog(self):
        self.dialog_open = True
        if self.outcome == "already_in_dialog":
            self.status.text = "今日已签到 已领取 500 积分，明天再来"

    def claim_points(self):
        if self.outcome == "done":
            self.finish()
        elif self.outcome == "captcha":
            self.frame_open = True

    def finish(self):
        self.entry.text = "每日签到 已完成"
        self.status.text = "今日已签到 已领取 500 积分，明天再来"
        self.frame_open = False

    def find_elements(self, by, selector):
        locator = (by, selector)
        if locator == XPATH_CONFIG["SIGN_IN_TASK"]:
            return [self.entry]
        if locator == XPATH_CONFIG["SIGN_IN_DIALOG"]:
            return [self.dialog] if self.dialog_open else []
        if locator == XPATH_CONFIG["SIGN_IN_STATUS"]:
            return [self.status] if self.dialog_open else []
        if locator == XPATH_CONFIG["SIGN_IN_POINTS_BTN"]:
            return [self.points] if self.dialog_open else []
        if locator == (By.ID, "tcaptcha_iframe_dy"):
            return [self.frame] if self.frame_open else []
        return []

    def find_element(self, by, selector):
        elements = self.find_elements(by, selector)
        if not elements:
            from selenium.common.exceptions import NoSuchElementException

            raise NoSuchElementException(selector)
        return elements[0]


class ImmediateWait:
    def __init__(self, driver):
        self.driver = driver

    def until(self, condition):
        result = condition(self.driver)
        if not result:
            raise TimeoutException("fixture did not reach expected state")
        return result


class RewardPageTests(unittest.TestCase):
    def make_page(self, outcome="done", already_signed=False):
        driver = RewardDriver(outcome, already_signed)
        api = Mock()
        api.get_user_points.return_value = 1500
        config = SimpleNamespace(
            display_name="test", rainyun_user="test", points_to_cny_rate=2000,
            app_base_url="https://app.rainyun.com",
        )
        ctx = SimpleNamespace(driver=driver, wait=ImmediateWait(driver), api=api, config=config)
        captcha = Mock(return_value=True)
        page = RewardPage(ctx, captcha)
        page._DAILY_SIGN_DONE_WAIT_SECONDS = 0
        return page, driver, captcha

    def test_selects_points_and_finishes_without_captcha(self):
        page, driver, captcha = self.make_page()
        result = page.handle_daily_reward(1000)
        self.assertEqual(result, {"status": "signed", "current_points": 1500, "earned": 500})
        self.assertEqual(driver.entry.clicks, 1)
        self.assertEqual(driver.points.clicks, 1)
        captcha.assert_not_called()
        driver.switch_to.frame.assert_not_called()

    def test_already_signed_does_not_claim_again(self):
        page, driver, captcha = self.make_page(already_signed=True)
        result = page.handle_daily_reward(1500)
        self.assertEqual(result["status"], "already_signed")
        self.assertEqual(driver.entry.clicks, 0)
        self.assertEqual(driver.points.clicks, 0)
        captcha.assert_not_called()

    def test_dialog_already_signed_does_not_claim_again(self):
        page, driver, captcha = self.make_page(outcome="already_in_dialog")
        result = page.handle_daily_reward(1500)
        self.assertEqual(result["status"], "already_signed")
        self.assertEqual(driver.points.clicks, 0)
        captcha.assert_not_called()

    def test_captcha_is_processed_after_selecting_points(self):
        page, driver, captcha = self.make_page(outcome="captcha")
        captcha.side_effect = lambda ctx: driver.finish() or True
        result = page.handle_daily_reward(1000)
        self.assertEqual(result["status"], "signed")
        self.assertEqual(driver.points.clicks, 1)
        captcha.assert_called_once_with(page.ctx)
        driver.switch_to.frame.assert_called_once_with(driver.frame)
        driver.switch_to.default_content.assert_called_once()

    def test_failed_captcha_restores_top_frame_and_fails(self):
        page, driver, captcha = self.make_page(outcome="captcha")
        captcha.return_value = False
        with self.assertRaisesRegex(RuntimeError, "验证码识别"):
            page.handle_daily_reward(1000)
        driver.switch_to.default_content.assert_called_once()

    def test_captcha_success_without_completed_status_fails(self):
        page, driver, captcha = self.make_page(outcome="captcha")
        with self.assertRaisesRegex(RuntimeError, "未检测到每日签到完成"):
            page.handle_daily_reward(1000)
        captcha.assert_called_once()
        driver.switch_to.default_content.assert_called_once()

    def test_no_completion_or_captcha_fails_without_double_claim(self):
        page, driver, captcha = self.make_page(outcome="pending")
        with self.assertRaisesRegex(RuntimeError, "未检测到签到完成或验证码"):
            page.handle_daily_reward(1000)
        self.assertEqual(driver.points.clicks, 1)
        captcha.assert_not_called()

    def test_hidden_completed_state_is_ignored(self):
        page, driver, _ = self.make_page()
        driver.open_dialog()
        driver.status.text = "今日已签到"
        driver.status.visible = False
        self.assertIsNone(page._detect_daily_sign_done_pattern())

    def test_missing_points_choice_does_not_select_ticket(self):
        page, driver, captcha = self.make_page()
        driver.points.enabled = False
        with self.assertRaisesRegex(RuntimeError, "未找到可领取的每日签到积分奖励"):
            page.handle_daily_reward(1000)
        self.assertEqual(driver.points.clicks, 0)
        captcha.assert_not_called()

    def test_missing_entry_reports_structure_change(self):
        page, driver, _ = self.make_page()
        driver.entry.visible = False
        with self.assertRaisesRegex(RuntimeError, "未找到每日签到入口"):
            page.handle_daily_reward(1000)

    def test_api_unavailable_does_not_hide_completed_checkin(self):
        page, _, _ = self.make_page()
        page.ctx.api.get_user_points.side_effect = RuntimeError("offline")
        result = page.handle_daily_reward(1000)
        self.assertEqual(result["status"], "signed")
        self.assertIsNone(result["current_points"])
        self.assertIsNone(result["earned"])

    def test_cap_automation_block_is_reported_without_waiting_for_timeout(self):
        page, _, _ = self.make_page()
        state = SimpleNamespace(get_attribute=Mock(return_value="idle"))
        driver_state = {"clicked": False}

        class Trigger:
            def is_displayed(self):
                return True

            def get_attribute(self, name):
                return None

            def click(self):
                driver_state["clicked"] = True
                state.get_attribute.return_value = "verifying"

        trigger = Trigger()

        class ShadowRoot:
            def find_element(self, by, selector):
                if (by, selector) == XPATH_CONFIG["CAPTCHA_CAP_STATE"]:
                    return state
                if (by, selector) == XPATH_CONFIG["CAPTCHA_CAP_TRIGGER"]:
                    return trigger
                raise AssertionError(f"unexpected Cap locator: {(by, selector)}")

        widget = SimpleNamespace(is_displayed=lambda: True, shadow_root=ShadowRoot())
        driver = page.ctx.driver
        driver.find_elements = lambda by, selector: (
            [widget]
            if (by, selector) == XPATH_CONFIG["CAPTCHA_CAP_WIDGET"]
            else []
        )
        driver.get_log = lambda log_type: (
            [{"message": "[cap worker] [instr_blocked] Instrumentation blocked (automated_browser)"}]
            if driver_state["clicked"]
            else []
        )
        driver.execute_script = Mock()

        class TwoPollWait:
            def __init__(self, driver, timeout, poll_frequency):
                self.driver = driver

            def until(self, condition):
                for _ in range(2):
                    result = condition(self.driver)
                    if result:
                        return result
                raise TimeoutException("fixture did not reach expected state")

        with patch("rainyun.browser.pages.WebDriverWait", TwoPollWait):
            with self.assertRaisesRegex(RuntimeError, "instr_blocked: automated_browser"):
                page._handle_cap_verification()
        self.assertTrue(driver_state["clicked"])
        driver.execute_script.assert_called_once()


@unittest.skipUnless(os.environ.get("RAINYUN_BROWSER_TESTS") == "1", "set RAINYUN_BROWSER_TESTS=1 to run Chrome fixtures")
class RewardBrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from selenium import webdriver

        options = webdriver.ChromeOptions()
        options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        cls.driver = webdriver.Chrome(options=options)
        cls.fixture = Path(__file__).with_name("fixtures").joinpath("daily_checkin.html").resolve().as_uri()

    @classmethod
    def tearDownClass(cls):
        cls.driver.quit()

    def make_page(self, mode):
        api = Mock()
        api.get_user_points.return_value = 1500
        config = SimpleNamespace(display_name="fixture", rainyun_user="fixture", points_to_cny_rate=2000)
        ctx = SimpleNamespace(driver=self.driver, wait=WebDriverWait(self.driver, 2, 0.05), api=api, config=config)
        captcha = Mock(return_value=True)
        page = RewardPage(ctx, captcha)

        def open_fixture():
            self.driver.get("about:blank")
            self.driver.get(self.fixture + "#" + mode)

        page.open = open_fixture
        return page, captcha

    def test_real_dom_selects_points_even_when_ticket_is_first(self):
        page, captcha = self.make_page("direct")
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        self.assertEqual(self.driver.execute_script("return [pointsClaims, ticketClaims]"), [1, 0])
        captcha.assert_not_called()

    def test_real_dom_already_signed_avoids_reward_selection(self):
        page, captcha = self.make_page("already")
        self.assertEqual(page.handle_daily_reward(1500)["status"], "already_signed")
        self.assertEqual(self.driver.execute_script("return [pointsClaims, ticketClaims]"), [0, 0])
        captcha.assert_not_called()

    def test_real_dom_captcha_restores_frame_and_confirms_completion(self):
        page, captcha = self.make_page("captcha")

        def solve(ctx):
            self.assertEqual(ctx.driver.find_element(By.TAG_NAME, "body").text, "fixture captcha")
            ctx.driver.execute_script("parent.finishCheckin()")
            return True

        captcha.side_effect = solve
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        captcha.assert_called_once()
        self.assertEqual(self.driver.execute_script("return [pointsClaims, ticketClaims]"), [1, 0])

    def test_real_dom_pending_reward_is_not_success(self):
        page, captcha = self.make_page("pending")
        with self.assertRaisesRegex(RuntimeError, "未检测到签到完成或验证码"):
            page.handle_daily_reward(1000)
        self.assertEqual(self.driver.execute_script("return [pointsClaims, ticketClaims]"), [1, 0])
        captcha.assert_not_called()

    def test_cap_shadow_button_claims_points_once_and_waits_for_completion(self):
        page, captcha = self.make_page("cap-normal")
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        self.assertEqual(self.driver.execute_script("return [pointsClaims, ticketClaims, capClicks]"), [1, 0, 1])
        captcha.assert_not_called()

    def test_cap_dialog_is_detected_before_delayed_widget_mounts(self):
        page, captcha = self.make_page("cap-delayed")
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        self.assertEqual(self.driver.execute_script("return [capMounted, capClicks]"), [True, 1])
        captcha.assert_not_called()

    def test_cap_disabled_div_is_not_clicked_until_enabled(self):
        page, captcha = self.make_page("cap-disabled")
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        self.assertEqual(self.driver.execute_script("return capClicks"), 1)
        captcha.assert_not_called()

    def test_cap_already_verifying_is_not_clicked_again(self):
        page, captcha = self.make_page("cap-verifying")
        self.assertEqual(page.handle_daily_reward(1000)["status"], "signed")
        self.assertEqual(self.driver.execute_script("return capClicks"), 0)
        captcha.assert_not_called()

    def test_cap_error_fails_without_retrying_or_clicking_reward_again(self):
        page, captcha = self.make_page("cap-error")
        with self.assertRaisesRegex(RuntimeError, "Cap 人机验证失败"):
            page.handle_daily_reward(1000)
        self.assertEqual(self.driver.execute_script("return [pointsClaims, capClicks]"), [1, 0])
        captcha.assert_not_called()

    def test_cap_rejection_dialog_is_reported(self):
        page, captcha = self.make_page("cap-rejected")
        with self.assertRaisesRegex(RuntimeError, "被网站拒绝"):
            page.handle_daily_reward(1000)
        self.assertEqual(self.driver.execute_script("return [pointsClaims, capClicks]"), [1, 1])
        captcha.assert_not_called()

    def test_cap_verified_without_checkin_completion_is_not_success(self):
        page, captcha = self.make_page("cap-done-pending")
        page._CAP_VERIFICATION_WAIT_SECONDS = 0.6
        with self.assertRaisesRegex(RuntimeError, "未确认签到完成"):
            page.handle_daily_reward(1000)
        self.assertEqual(self.driver.execute_script("return [pointsClaims, capClicks]"), [1, 1])
        captcha.assert_not_called()

    def test_cap_mount_timeout_is_reported_without_reclaiming(self):
        page, captcha = self.make_page("cap-never-mounted")
        page._CAP_VERIFICATION_WAIT_SECONDS = 0.1
        with self.assertRaisesRegex(RuntimeError, "组件尚未加载"):
            page.handle_daily_reward(1000)
        self.assertEqual(self.driver.execute_script("return [pointsClaims, capClicks]"), [1, 0])
        captcha.assert_not_called()

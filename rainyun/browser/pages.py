"""页面对象封装。"""

import logging
import re
import time
from typing import Callable

from selenium.common.exceptions import TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.wait import WebDriverWait

from rainyun.browser.cookies import save_cookies
from rainyun.browser.locators import XPATH_CONFIG
from rainyun.browser.session import RuntimeContext
from rainyun.browser.urls import build_app_url

logger = logging.getLogger(__name__)
CaptchaHandler = Callable[[RuntimeContext], bool]


class LoginPage:
    def __init__(self, ctx: RuntimeContext, captcha_handler: CaptchaHandler) -> None:
        self.ctx = ctx
        self.captcha_handler = captcha_handler

    def check_login_status(self) -> bool:
        """检查是否已登录。"""
        user_label = self.ctx.config.display_name or self.ctx.config.rainyun_user
        self.ctx.driver.get(build_app_url(self.ctx.config, "/dashboard"))
        time.sleep(3)
        # 如果跳转到登录页面，说明 cookie 失效
        if "login" in self.ctx.driver.current_url:
            logger.info(f"用户 {user_label} Cookie 已失效，需要重新登录")
            return False
        # 检查是否成功加载 dashboard
        if self.ctx.driver.current_url == build_app_url(self.ctx.config, "/dashboard"):
            logger.info(f"用户 {user_label} Cookie 有效，已登录")
            return True
        return False

    def login(self, user: str, pwd: str) -> bool:
        """执行登录流程。"""
        user_label = self.ctx.config.display_name or user
        logger.info(f"用户 {user_label} 发起登录请求")
        self.ctx.driver.get(build_app_url(self.ctx.config, "/auth/login"))
        try:
            username = self.ctx.wait.until(EC.visibility_of_element_located((By.NAME, "login-field")))
            password = self.ctx.wait.until(EC.visibility_of_element_located((By.NAME, "login-password")))
            # 优化：使用文本和类型定位登录按钮，增强稳定性
            login_button = self.ctx.wait.until(
                EC.visibility_of_element_located((By.XPATH, XPATH_CONFIG["LOGIN_BTN"]))
            )
            username.send_keys(user)
            password.send_keys(pwd)
            login_button.click()
        except TimeoutException:
            logger.error(f"用户 {user_label} 页面加载超时，请尝试延长超时时间或切换到国内网络环境！")
            return False
        try:
            self.ctx.wait.until(EC.visibility_of_element_located((By.ID, "tcaptcha_iframe_dy")))
            logger.warning(f"用户 {user_label} 触发验证码！")
            self.ctx.driver.switch_to.frame("tcaptcha_iframe_dy")
            if not self.captcha_handler(self.ctx):
                logger.error(f"用户 {user_label} 登录验证码识别失败")
                return False
        except TimeoutException:
            logger.info(f"用户 {user_label} 未触发验证码")
        time.sleep(2)  # 给页面一点点缓冲时间
        self.ctx.driver.switch_to.default_content()
        try:
            # 使用显式等待检测登录是否成功（通过判断 URL 变化）
            self.ctx.wait.until(EC.url_contains("dashboard"))
            logger.info(f"用户 {user_label} 登录成功！")
            save_cookies(self.ctx.driver, self.ctx.config)
            return True
        except TimeoutException:
            logger.error(f"用户 {user_label} 登录超时或失败！当前 URL: {self.ctx.driver.current_url}")
            return False


class RewardPage:
    _DAILY_SIGN_DONE_PATTERNS = ("已完成", "今日已签到")
    _DAILY_SIGN_DONE_WAIT_SECONDS = 10

    def __init__(self, ctx: RuntimeContext, captcha_handler: CaptchaHandler) -> None:
        self.ctx = ctx
        self.captcha_handler = captcha_handler

    def open(self) -> None:
        self.ctx.driver.get(build_app_url(self.ctx.config, "/account/reward/earn"))

    def _detect_daily_sign_done_pattern(self) -> str | None:
        for key in ("SIGN_IN_TASK", "SIGN_IN_STATUS"):
            for element in self.ctx.driver.find_elements(*XPATH_CONFIG[key]):
                if not element.is_displayed():
                    continue
                for pattern in self._DAILY_SIGN_DONE_PATTERNS:
                    if pattern in element.text:
                        return pattern
        return None

    def _wait_daily_sign_done_pattern(self, timeout: int | None = None) -> str | None:
        if timeout is None:
            timeout = self._DAILY_SIGN_DONE_WAIT_SECONDS
        wait = WebDriverWait(self.ctx.driver, timeout, poll_frequency=0.5)
        try:
            return wait.until(lambda driver: self._detect_daily_sign_done_pattern() or False)
        except TimeoutException:
            return None

    def _wait_reward_outcome(self) -> str:
        def outcome(driver):
            if self._detect_daily_sign_done_pattern():
                return "done"
            frames = driver.find_elements(By.ID, "tcaptcha_iframe_dy")
            if any(frame.is_displayed() for frame in frames):
                return "captcha"
            return False

        try:
            return self.ctx.wait.until(outcome)
        except TimeoutException as exc:
            raise RuntimeError("选择积分奖励后未检测到签到完成或验证码，奖励可能未领取") from exc

    def handle_daily_reward(self, start_points: int) -> dict:
        user_label = self.ctx.config.display_name or self.ctx.config.rainyun_user
        self.open()
        try:
            self.ctx.wait.until(EC.visibility_of_element_located(XPATH_CONFIG["SIGN_IN_TASK"]))
        except TimeoutException as exc:
            raise RuntimeError("奖励页加载超时：未找到每日签到入口，可能页面结构已变更") from exc

        done_pattern = self._detect_daily_sign_done_pattern()
        if done_pattern:
            logger.info(
                f":down_arrow: 用户 {user_label} 今日已签到（每日签到模块检测到：{done_pattern}），跳过签到流程"
            )
            current_points, earned = self._log_points(start_points)
            return {
                "status": "already_signed",
                "current_points": current_points,
                "earned": earned,
            }

        try:
            entry = self.ctx.wait.until(EC.element_to_be_clickable(XPATH_CONFIG["SIGN_IN_TASK"]))
            logger.info(f"用户 {user_label} 打开每日签到奖励选择")
            entry.click()
            self.ctx.wait.until(EC.visibility_of_element_located(XPATH_CONFIG["SIGN_IN_DIALOG"]))
        except TimeoutException as exc:
            raise RuntimeError("未能打开每日签到奖励选择弹窗") from exc

        if self._detect_daily_sign_done_pattern():
            current_points, earned = self._log_points(start_points)
            logger.info(f"用户 {user_label} 每日签到弹窗显示今日已签到，跳过领取")
            return {"status": "already_signed", "current_points": current_points, "earned": earned}

        try:
            points = self.ctx.wait.until(EC.element_to_be_clickable(XPATH_CONFIG["SIGN_IN_POINTS_BTN"]))
            logger.info(f"用户 {user_label} 选择每日签到积分奖励: {points.text.strip()}")
            points.click()
        except TimeoutException as exc:
            raise RuntimeError("未找到可领取的每日签到积分奖励") from exc

        if self._wait_reward_outcome() == "captcha":
            logger.info(f"用户 {user_label} 积分奖励触发验证码")
            try:
                self.ctx.wait.until(
                    EC.frame_to_be_available_and_switch_to_it((By.ID, "tcaptcha_iframe_dy"))
                )
                if not self.captcha_handler(self.ctx):
                    raise RuntimeError("验证码识别重试次数过多，签到失败")
            finally:
                self.ctx.driver.switch_to.default_content()

        done_pattern = self._wait_daily_sign_done_pattern()
        if not done_pattern:
            raise RuntimeError("领取积分后未检测到每日签到完成状态，签到可能失败")

        current_points, earned = self._log_points(start_points)
        logger.info(f"用户 {user_label} 签到成功（每日签到模块检测到：{done_pattern}）")
        return {
            "status": "signed",
            "current_points": current_points,
            "earned": earned,
        }

    def _log_points(self, start_points: int) -> tuple[int | None, int | None]:
        user_label = self.ctx.config.display_name or self.ctx.config.rainyun_user
        try:
            current_points = self.ctx.api.get_user_points()
            earned = current_points - start_points
            logger.info(
                f"用户 {user_label} 当前剩余积分: {current_points} (本次获得 {earned} 分) | 约为 {current_points / self.ctx.config.points_to_cny_rate:.2f} 元"
            )
            return current_points, earned
        except Exception:
            logger.info(f"用户 {user_label} 无法通过 API 获取当前积分信息")
            return None, None

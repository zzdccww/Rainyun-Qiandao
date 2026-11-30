"""页面定位符。"""

from selenium.webdriver.common.by import By

# 定位符常量化 (让维护更简单)
XPATH_CONFIG = {
    "LOGIN_BTN": "//button[@type='submit' and contains(., '登') and contains(., '录')]",
    "SIGN_IN_TASK": (By.CSS_SELECTOR, "button.daily-check-in-task"),
    "SIGN_IN_DIALOG": (By.CSS_SELECTOR, "[role='dialog'][aria-modal='true'] .daily-check-in"),
    "SIGN_IN_STATUS": (By.CSS_SELECTOR, "[role='dialog'][aria-modal='true'] .daily-check-in__head"),
    "SIGN_IN_POINTS_BTN": (
        By.XPATH,
        "//div[@role='dialog' and @aria-modal='true']//button["
        "contains(concat(' ', normalize-space(@class), ' '), ' daily-check-in__reward ')"
        " and .//span[contains(concat(' ', normalize-space(@class), ' '), ' daily-check-in__amount ')"
        " and contains(normalize-space(.), '积分')]]",
    ),
    "CAPTCHA_CAP_DIALOG": (By.CSS_SELECTOR, ".cap-captcha-dialog"),
    "CAPTCHA_CAP_WIDGET": (By.CSS_SELECTOR, ".cap-captcha-dialog cap-widget"),
    "CAPTCHA_CAP_STATE": (By.CSS_SELECTOR, ".captcha"),
    "CAPTCHA_CAP_TRIGGER": (By.CSS_SELECTOR, ".captcha-trigger[role='button']"),
    "CAPTCHA_ERROR_DIALOG": (By.CSS_SELECTOR, ".swal2-popup.swal2-icon-error"),
    # 验证码相关定位符统一为 (By, selector) 结构，避免 ID/XPath 混用
    "CAPTCHA_SUBMIT": (By.XPATH, "//div[@id='tcStatus']/div[2]/div[2]/div/div"),
    "CAPTCHA_RELOAD": (By.ID, "reload"),
    "CAPTCHA_BG": (By.ID, "slideBg"),
    "CAPTCHA_OP": (By.ID, "tcOperation"),
    "CAPTCHA_IMG_INSTRUCTION": (By.XPATH, "//div[@id='instruction']//img"),
}

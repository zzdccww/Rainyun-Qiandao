"""Compare official Cap widget environments without login or reward requests."""

import json
import os
from pathlib import Path
import sys
import time

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support.wait import WebDriverWait

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rainyun.browser.session import BrowserSession
from rainyun.config import Config


mode = os.environ.get("CAP_PROBE_MODE", "baseline")
os.environ["CHROME_HEADLESS_MODE"] = "false"
session = BrowserSession(Config.from_env({}), debug=False, linux=True)
if mode == "baseline":
    driver, _, _ = session.start()
else:
    options = webdriver.ChromeOptions()
    options.add_argument("--no-sandbox")
    options.add_argument("--disable-dev-shm-usage")
    options.add_argument("--window-size=1280,900")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-features=CalculateNativeWinOcclusion")
    if mode == "upstream":
        # Match LMTXQ/Rainyun-QingLong 754eb8a's clean_browser configuration.
        options.add_argument("--disable-blink-features=AutomationControlled")
        options.add_experimental_option("excludeSwitches", ["enable-automation"])
        options.add_experimental_option("useAutomationExtension", False)
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    options.binary_location = os.environ["CHROME_BIN"]
    driver = webdriver.Chrome(service=Service(os.environ["CHROMEDRIVER_PATH"]), options=options)
    if mode == "upstream":
        driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": """
            (function () {
              function clean() {
                [window, document].forEach(function (target) {
                  Object.keys(target).forEach(function (key) {
                    if (key.indexOf('cdc_') === 0 || key.indexOf('$cdc_') === 0) {
                      try { delete target[key]; } catch (error) {}
                    }
                  });
                });
              }
              clean();
              setTimeout(clean, 0);
              setTimeout(clean, 100);
              setInterval(clean, 500);
              document.addEventListener('DOMContentLoaded', clean);
            })();
        """})

try:
    driver.set_script_timeout(45)
    driver.get("https://app.rainyun.com/auth/login")
    environment = driver.execute_script("""
        return {
          webdriver: navigator.webdriver,
          cores: navigator.hardwareConcurrency,
          outer: [outerWidth, outerHeight],
          screen: [screen.width, screen.height],
          browser: navigator.userAgent
        };
    """)
    print(json.dumps({"mode": mode, "environment": environment}, ensure_ascii=False), flush=True)
    mounted = driver.execute_async_script("""
        const done = arguments[arguments.length - 1];
        const mode = arguments[0];
        const script = document.createElement('script');
        script.src = '/js/3183.ccec400b.js';
        script.onerror = () => done({error: 'official component failed to load'});
        script.onload = () => {
          try {
            window.webpackChunkrainyun.push([[Date.now()], {}, require => require(43183)]);
            const container = document.createElement('div');
            container.style.cssText = 'position:fixed;inset:0;z-index:99999;background:white;padding:80px';
            const widget = document.createElement('cap-widget');
            widget.setAttribute('data-cap-api-endpoint', 'https://cap.rainyun.cn/d70bd4ba88/');
            widget.setAttribute('data-cap-lang', 'zh-cn');
            if (mode !== 'baseline') widget.setAttribute('data-cap-worker-count', '2');
            widget.addEventListener('solve', () => { window.__capProbeResult = 'done'; });
            widget.addEventListener('error', event => {
              window.__capProbeResult = 'error';
              const detail = event.detail || {};
              window.__capProbeError = Object.fromEntries(
                ['code', 'message', 'reason'].filter(key => typeof detail[key] === 'string')
                  .map(key => [key, detail[key].slice(0, 250)])
              );
            });
            container.append(widget);
            document.body.append(container);
            done({mounted: true});
          } catch (error) { done({error: error.message}); }
        };
        document.head.append(script);
    """, mode)
    if not mounted.get("mounted"):
        raise RuntimeError(mounted)
    root = driver.find_element(By.CSS_SELECTOR, "cap-widget").shadow_root
    trigger = root.find_element(By.CSS_SELECTOR, ".captcha-trigger[role=button]")
    WebDriverWait(driver, 20).until(lambda _: trigger.get_attribute("disabled") is None)
    started = time.monotonic()
    trigger.click()
    outcome = WebDriverWait(driver, 120).until(lambda d: d.execute_script("return window.__capProbeResult"))
    print(json.dumps({
        "mode": mode,
        "result": outcome,
        "seconds": round(time.monotonic() - started, 2),
        "error": driver.execute_script("return window.__capProbeError || null"),
    }, ensure_ascii=False), flush=True)
    if outcome != "done":
        raise SystemExit(1)
finally:
    driver.quit()

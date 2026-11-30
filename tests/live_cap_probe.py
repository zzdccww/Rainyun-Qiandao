"""验证官方 Cap 组件的标准按钮交互，不登录、签到或使用返回 token。"""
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


options = webdriver.ChromeOptions()
if os.environ.get("CAP_PROBE_HEADED") != "true":
    options.add_argument("--headless=new")
options.add_argument("--no-sandbox")
options.add_argument("--disable-dev-shm-usage")
options.add_argument("--window-size=1280,900")
options.set_capability("goog:loggingPrefs", {"browser": "ALL", "performance": "ALL"})
if os.environ.get("CHROME_BIN"):
    options.binary_location = os.environ["CHROME_BIN"]
service = Service(os.environ["CHROMEDRIVER_PATH"]) if os.environ.get("CHROMEDRIVER_PATH") else Service()
driver = webdriver.Chrome(service=service, options=options)
try:
    if os.environ.get("CAP_PROBE_STEALTH") == "true":
        BrowserSession(Config.from_env({}), debug=False, linux=True)._apply_stealth(driver)
    driver.set_script_timeout(45)
    driver.get("https://app.rainyun.com/auth/login")
    mounted = driver.execute_async_script("""
        const done = arguments[arguments.length - 1];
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
    """)
    if not mounted.get("mounted"):
        raise RuntimeError(mounted)
    root = driver.find_element(By.CSS_SELECTOR, "cap-widget").shadow_root
    trigger = root.find_element(By.CSS_SELECTOR, ".captcha-trigger[role=button]")
    WebDriverWait(driver, 20).until(lambda _: trigger.get_attribute("disabled") is None)
    started = time.monotonic()
    trigger.click()
    outcome = WebDriverWait(driver, 120).until(
        lambda d: d.execute_script("return window.__capProbeResult")
    )
    print(json.dumps({
        "result": outcome,
        "seconds": round(time.monotonic() - started, 2),
        "error": driver.execute_script("return window.__capProbeError || null"),
        "label": driver.execute_script("return document.querySelector('cap-widget')?.shadowRoot?.querySelector('.label.active')?.textContent"),
    }, ensure_ascii=False))
    events = []
    for item in driver.get_log("performance"):
        message = json.loads(item["message"])["message"]
        params = message.get("params", {})
        response = params.get("response", {})
        if message.get("method") == "Network.responseReceived" and "cap.rainyun.cn" in response.get("url", ""):
            event = {"path": response["url"].split("?")[0], "status": response["status"]}
            if response["status"] >= 400:
                try:
                    body = json.loads(driver.execute_cdp_cmd("Network.getResponseBody", {"requestId": params["requestId"]})["body"])
                    event["error"] = {
                        key: body[key][:300] if isinstance(body[key], str) else body[key]
                        for key in ("code", "error", "message", "reason")
                        if key in body and isinstance(body[key], (str, int, bool))
                    }
                except Exception:
                    event["error"] = "response was not a JSON error"
            events.append(event)
    errors = [
        item["message"][:600]
        for item in driver.get_log("browser")
        if item.get("level") == "SEVERE" or "[cap worker]" in item["message"] or "WebAssembly" in item["message"]
    ]
    print(json.dumps({"network": events, "worker_errors": errors}, ensure_ascii=False))
    if outcome != "done":
        raise SystemExit(1)
finally:
    driver.quit()

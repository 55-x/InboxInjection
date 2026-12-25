import getpass
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

import gpsoauth
import undetected_chromedriver as uc
from selenium.common.exceptions import ElementNotInteractableException, NoSuchElementException, WebDriverException
from selenium.webdriver.common.by import By

EMAIL = ""
ANDROID_ID = "0123456789abcdef"
APP_SIG = "38918a453d07199354f8b19af05ec6562ced5788"

EMBEDDED_SETUP_URL = "https://accounts.google.com/EmbeddedSetup"
COOKIE_TIMEOUT_S = 300

GMAIL_SERVICE = "oauth2:https://mail.google.com/"
DRIVE_SERVICE = "oauth2:https://www.googleapis.com/auth/drive"
GMAIL_APP = "com.google.android.gm"
DRIVE_APP = "com.google.android.apps.docs"

CHROME_CANDIDATES = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Google", "Chrome", "Application", "chrome.exe"),
    os.path.join(
        os.environ.get("LOCALAPPDATA", ""),
        "ms-playwright",
        "chromium-1243",
        "chrome-win64",
        "chrome.exe",
    ),
]


@dataclass
class Credentials:
    email: str
    oauth_token: str
    master_token: str
    gmail_access_token: str | None
    drive_access_token: str | None


def find_chrome() -> str | None:
    env = os.environ.get("CHROME_BIN")
    if env:
        return env
    auto = shutil.which("chrome") or shutil.which("google-chrome") or shutil.which("msedge")
    if auto:
        return auto
    for candidate in CHROME_CANDIDATES:
        if candidate and not os.environ.get("LOCALAPPDATA", "") and candidate.startswith("Google"):
            continue
        if candidate and Path(candidate).exists():
            return candidate
    return None


def launch_browser(browser_path: str, headless: bool = False) -> uc.Chrome:
    options = uc.ChromeOptions()
    options.add_argument("--window-size=1280,800")
    options.add_argument("--start-maximized")
    options.add_argument("--disable-backgrounding-occluded-windows")
    options.add_argument("--disable-renderer-backgrounding")
    options.add_argument("--disable-background-timer-throttling")
    options.add_argument("--disable-features=CalculateNativeWinOcclusion")
    return uc.Chrome(
        options=options,
        browser_executable_path=browser_path,
        headless=headless,
        suppress_welcome=True,
        no_sandbox=True,
    )


def sleep(seconds: float) -> None:
    time.sleep(seconds)


def switch_to_frame_containing(driver: uc.Chrome, selector: str) -> bool:
    driver.switch_to.default_content()
    try:
        driver.find_element(By.CSS_SELECTOR, selector)
        return True
    except NoSuchElementException:
        pass
    frames = driver.find_elements(By.CSS_SELECTOR, "iframe")
    for frame in frames:
        try:
            driver.switch_to.frame(frame)
            driver.find_element(By.CSS_SELECTOR, selector)
            return True
        except (NoSuchElementException, WebDriverException):
            driver.switch_to.default_content()
    return False


def type_into(driver: uc.Chrome, selector: str, text: str) -> None:
    switch_to_frame_containing(driver, selector)
    el = driver.find_element(By.CSS_SELECTOR, selector)
    el.clear()
    sleep(0.15)
    el.send_keys(text)
    driver.switch_to.default_content()


def click_el(driver: uc.Chrome, selector: str) -> None:
    switch_to_frame_containing(driver, selector)
    el = driver.find_element(By.CSS_SELECTOR, selector)
    el.click()
    driver.switch_to.default_content()


def activate_page(driver: uc.Chrome) -> None:
    try:
        driver.switch_to.window(driver.current_window_handle)
    except (NoSuchElementException, WebDriverException):
        pass
    try:
        driver.execute_script("window.focus(); document.body.focus();")
    except WebDriverException:
        pass
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes

            user32 = ctypes.windll.user32
            user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
            user32.GetWindowTextLengthW.restype = ctypes.c_int
            user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
            user32.GetWindowTextW.restype = ctypes.c_int
            user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
            user32.SetForegroundWindow.argtypes = [wintypes.HWND]
            title = getattr(driver, "title", "") or ""
            matches = []

            @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
            def enum_cb(hwnd, _):
                length = user32.GetWindowTextLengthW(hwnd)
                if length and title:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if title in buf.value:
                        matches.append(hwnd)
                return True

            user32.EnumWindows(enum_cb, 0)
            if matches:
                user32.ShowWindow(matches[0], 9)
                user32.SetForegroundWindow(matches[0])
        except Exception:
            pass


def submit_password(driver: uc.Chrome, password: str, attempts: int = 5) -> bool:
    for _ in range(attempts):
        activate_page(driver)
        try:
            if not switch_to_frame_containing(driver, 'input[name="Passwd"]'):
                sleep(0.6)
                continue
            el = driver.find_element(By.CSS_SELECTOR, 'input[name="Passwd"]')
            driver.execute_script("arguments[0].scrollIntoView(true); arguments[0].focus();", el)
            try:
                el.clear()
                el.send_keys(password)
            except ElementNotInteractableException:
                driver.execute_script(
                    "arguments[0].value = arguments[1];"
                    "arguments[0].dispatchEvent(new Event('input', {bubbles: true}));",
                    el,
                    password,
                )
            sleep(0.3)
            try:
                click_el(driver, "#passwordNext")
            except (NoSuchElementException, WebDriverException):
                driver.execute_script("var b = document.querySelector('#passwordNext'); if (b) b.click();")
            driver.switch_to.default_content()
            sleep(2)
            return True
        except (NoSuchElementException, WebDriverException):
            driver.switch_to.default_content()
            sleep(0.6)
    return False


def find_oauth_token_cookie(driver: uc.Chrome) -> str | None:
    cookies = driver.get_cookies()
    for cookie in cookies:
        if cookie.get("name") == "oauth_token" and str(cookie.get("value", "")).startswith("oauth2_"):
            return cookie["value"]
    return None


CODE_INPUT_MAP = {
    "2fa_totp": 'input[name="totpPin"]',
    "2fa_sms": 'input[name="Pin"]',
    "2fa_backup": 'input[name="BackupCodeEntry"]',
    "gco_sc": 'input[name="Pin"]',
}

NEXT_BUTTON_IDS = [
    "#totpNext",
    "#idvPreregisteredPhoneNext",
    "#challengeNext",
]


def classify_2fa_page(url: str, source: str) -> str:
    url = url.lower()
    source = source.lower()
    if 'name="totppin"' in source or "totp" in url:
        return "2fa_totp"
    if 'name="backupcodeentry"' in source:
        return "2fa_backup"
    if "g.co/sc" in url:
        return "gco_sc"
    if 'name="pin"' in source:
        return "2fa_sms"
    if "is it you" in source or "google prompt" in source or "tap " in source:
        return "2fa_prompt"
    if "passkey" in source or "biometric" in source:
        return "2fa_key"
    return "2fa_sms"


def submit_2fa_code(driver: uc.Chrome, page: str, code: str) -> None:
    if page in ("2fa_prompt", "2fa_key"):
        sleep(1.5)
        return
    selector = CODE_INPUT_MAP.get(page, 'input[name="Pin"]')
    type_into(driver, selector, code)
    sleep(0.3)
    for button_id in NEXT_BUTTON_IDS:
        try:
            click_el(driver, button_id)
            break
        except (NoSuchElementException, WebDriverException):
            continue
    sleep(2)


def capture_login_via_uc(
    email: str = EMAIL,
    headless: bool = False,
    timeout_s: int = COOKIE_TIMEOUT_S,
) -> tuple[str, str | None]:
    browser_path = find_chrome()
    if not browser_path:
        print("[!] No Chrome binary found. Set CHROME_BIN=C:\\path\\to\\chrome.exe or install Chrome.")
        return email, None

    print(f"[*] Launching Chrome (undetected-chromedriver): {browser_path}")
    driver = launch_browser(browser_path, headless=headless)

    try:
        driver.set_script_timeout(10)
        driver.get(EMBEDDED_SETUP_URL)
        activate_page(driver)
        sleep(0.8)
        print(f"[*] Opened: {EMBEDDED_SETUP_URL}")

        email = input("Email: ").strip() if not email else email
        print(f"[*] Email entered: {email}")

        sleep(0.5)
        try:
            type_into(driver, 'input[name="identifier"]', email)
            sleep(0.4)
            click_el(driver, "#identifierNext")
            sleep(2)
        except (NoSuchElementException, WebDriverException) as e:
            print(f"[*] email fill error (ignored): {e}")

        password = getpass.getpass("Password: ")
        print("[*] Password entered.")

        sleep(0.5)
        if not submit_password(driver, password):
            print("[!] Could not submit password field.")

        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            activate_page(driver)
            token = find_oauth_token_cookie(driver)
            if token:
                print("[*] oauth_token captured.")
                return email, token

            url = driver.current_url.lower()

            try:
                driver.switch_to.default_content()
                agree = driver.find_element(By.CSS_SELECTOR, 'span[jsname="V67aGc"]')
                if "agree" in agree.text.lower():
                    agree.click()
                    print("[*] Clicked 'I agree' automatically.")
                    sleep(2)
                    continue
            except (NoSuchElementException, WebDriverException):
                pass

            source = driver.page_source.lower()
            if (
                "challenge/pwd" in url or "signin/v2/sl/pwd" in url
            ) and 'name="passwd"' in source:
                print("[*] Password challenge still active; retrying password submission.")
                submit_password(driver, password, attempts=2)
                continue

            if "challenge" not in url and "signin/v2/sl/pwd" not in url:
                sleep(0.8)
                continue

            print(f"[*] 2FA challenge detected at: {url}")
            page = classify_2fa_page(driver.current_url, driver.page_source)
            if page in ("2fa_prompt", "2fa_key"):
                input("Approve the sign-in on your phone, then press Enter...")
                code = ""
            else:
                code = getpass.getpass("2FA code: ").strip()
            print(f"[*] 2FA ({page}) code entered: {'*' * len(code)}")
            try:
                submit_2fa_code(driver, page, code)
            except (NoSuchElementException, WebDriverException) as e:
                print(f"[*] Could not auto-fill 2FA field: {e}")

        token = find_oauth_token_cookie(driver)
        if token:
            print("[*] oauth_token captured.")
            return email, token

        print("[!] Timed out waiting for oauth_token cookie.")
        return email, None
    finally:
        try:
            driver.quit()
        except (OSError, WebDriverException):
            pass
        driver.quit = lambda: None


def capture_oauth_token_via_uc(
    email: str = EMAIL,
    headless: bool = False,
    timeout_s: int = COOKIE_TIMEOUT_S,
) -> str | None:
    _, token = capture_login_via_uc(email=email, headless=headless, timeout_s=timeout_s)
    return token


def get_master_token(
    email: str,
    token: str,
    android_id: str = ANDROID_ID,
) -> str | None:
    try:
        res = gpsoauth.exchange_token(email, token, android_id)
    except Exception as e:
        print("[!] exchangeToken error:", e)
        return None
    if not res.get("Token"):
        print("[!] exchangeToken failed:", res)
        return None
    return res["Token"]


def get_scoped_token(
    email: str,
    master: str,
    android_id: str,
    service: str,
    app: str,
) -> str | None:
    try:
        res = gpsoauth.perform_oauth(email, master, android_id, service, app, APP_SIG)
    except Exception as e:
        print(f"[!] performOauth error for {service}:", e)
        return None
    if not res.get("Auth"):
        print(f"[!] performOauth failed for {service}:", res)
        return None
    return res["Auth"]


def login_and_get_credentials(
    email: str = EMAIL,
    headless: bool = False,
    oauth_token: str | None = None,
    master_token: str | None = None,
) -> Credentials:
    if not oauth_token:
        email, oauth_token = capture_login_via_uc(email=email, headless=headless)
    if not oauth_token:
        raise RuntimeError("No oauth_token received.")

    if not master_token:
        master_token = get_master_token(email, oauth_token)
    if not master_token:
        raise RuntimeError("Could not get master token.")

    gmail_token = get_scoped_token(email, master_token, ANDROID_ID, GMAIL_SERVICE, GMAIL_APP)
    drive_token = get_scoped_token(email, master_token, ANDROID_ID, DRIVE_SERVICE, DRIVE_APP)

    return Credentials(
        email=email,
        oauth_token=oauth_token,
        master_token=master_token,
        gmail_access_token=gmail_token,
        drive_access_token=drive_token,
    )

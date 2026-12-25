import unittest
from unittest.mock import MagicMock, patch

from email import policy
from email import message_from_bytes
from email.utils import parseaddr

from selenium.common.exceptions import ElementNotInteractableException, NoSuchElementException

from inboxinjection import inject, oauth


class FakeElement:
    def __init__(self, text=""):
        self.text = text
        self.sent_keys = []
        self.cleared = False
        self.clicked = False

    def clear(self):
        self.cleared = True

    def send_keys(self, text):
        self.sent_keys.append(text)

    def click(self):
        self.clicked = True


class FakeDriver:
    def __init__(self, elements=None, cookies=None, url="https://accounts.google.com/EmbeddedSetup", source=""):
        self._elements = elements or {}
        self._cookies = cookies or []
        self.current_url = url
        self.page_source = source
        self.current_window_handle = "google-tab"
        self.switch_to = MagicMock()
        self.execute_script = MagicMock()
        self.find_element = MagicMock(side_effect=self._find_element)
        self.find_elements = MagicMock(return_value=[])
        self.get = MagicMock()
        self.get_cookies = MagicMock(return_value=self._cookies)
        self.set_script_timeout = MagicMock()
        self.quit = MagicMock()

    def _find_element(self, by, selector):
        if selector in self._elements:
            return self._elements[selector]
        raise NoSuchElementException(selector)


class FindChromeTests(unittest.TestCase):
    def test_uses_chrome_bin_env(self):
        with patch.dict("os.environ", {"CHROME_BIN": "C:\\custom\\chrome.exe"}):
            self.assertEqual(oauth.find_chrome(), "C:\\custom\\chrome.exe")

    def test_falls_back_to_which(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(
            oauth.shutil, "which", side_effect=lambda name: "C:\\found\\chrome.exe" if name == "chrome" else None
        ):
            self.assertEqual(oauth.find_chrome(), "C:\\found\\chrome.exe")

    def test_returns_none_when_nothing_found(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(
            oauth.shutil, "which", return_value=None
        ), patch.object(oauth, "CHROME_CANDIDATES", []):
            self.assertIsNone(oauth.find_chrome())


class FrameHelperTests(unittest.TestCase):
    def test_switch_to_frame_containing_finds_top_level(self):
        driver = FakeDriver({'input[name="identifier"]': FakeElement()})
        self.assertTrue(oauth.switch_to_frame_containing(driver, 'input[name="identifier"]'))
        driver.switch_to.default_content.assert_called_once()

    def test_switch_to_frame_containing_searches_iframes(self):
        frame = MagicMock()
        driver = FakeDriver({'input[name="Passwd"]': FakeElement()})
        driver.find_elements.return_value = [frame]
        driver.find_element.side_effect = [
            NoSuchElementException("top"),
            FakeElement(),
        ]
        self.assertTrue(oauth.switch_to_frame_containing(driver, 'input[name="Passwd"]'))
        driver.switch_to.frame.assert_called_once_with(frame)

    def test_switch_to_frame_containing_returns_false(self):
        driver = FakeDriver()
        self.assertFalse(oauth.switch_to_frame_containing(driver, "#missing"))
        driver.switch_to.default_content.assert_called()

    def test_type_into_clears_and_sends_keys(self):
        element = FakeElement()
        driver = FakeDriver({'input[name="identifier"]': element})
        with patch.object(oauth, "sleep"):
            oauth.type_into(driver, 'input[name="identifier"]', "user@example.com")
        self.assertTrue(element.cleared)
        self.assertEqual(element.sent_keys, ["user@example.com"])

    def test_click_el_clicks_and_resets_frame(self):
        element = FakeElement()
        driver = FakeDriver({"#identifierNext": element})
        oauth.click_el(driver, "#identifierNext")
        self.assertTrue(element.clicked)
        driver.switch_to.default_content.assert_called()


class Classify2faPageTests(unittest.TestCase):
    def test_classifies_known_pages(self):
        cases = [
            ("https://accounts.google.com/signin/challenge/totp", '<input name="totpPin">', "2fa_totp"),
            ("https://accounts.google.com/signin", '<input name="BackupCodeEntry">', "2fa_backup"),
            ("https://g.co/sc", "", "gco_sc"),
            ("https://accounts.google.com/signin", '<input name="Pin">', "2fa_sms"),
            ("https://accounts.google.com/signin", "Is it you?", "2fa_prompt"),
            ("https://accounts.google.com/signin", "Use your passkey", "2fa_key"),
            ("https://accounts.google.com/signin", "", "2fa_sms"),
        ]
        for url, source, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(oauth.classify_2fa_page(url, source), expected)


class CookieTests(unittest.TestCase):
    def test_finds_oauth2_token_cookie(self):
        driver = FakeDriver(
            cookies=[
                {"name": "SID", "value": "abc"},
                {"name": "oauth_token", "value": "oauth2_4/abc"},
            ]
        )
        self.assertEqual(oauth.find_oauth_token_cookie(driver), "oauth2_4/abc")

    def test_ignores_non_oauth2_cookies(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": "something_else"}])
        self.assertIsNone(oauth.find_oauth_token_cookie(driver))


class Submit2faTests(unittest.TestCase):
    def test_prompt_requires_no_code_entry(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep") as sleep:
            oauth.submit_2fa_code(driver, "2fa_prompt", "")
        sleep.assert_called_once_with(1.5)
        driver.find_element.assert_not_called()

    def test_totp_uses_totp_pin_and_next_button(self):
        element = FakeElement()
        next_btn = FakeElement()
        driver = FakeDriver({'input[name="totpPin"]': element, "#totpNext": next_btn})
        with patch.object(oauth, "sleep"):
            oauth.submit_2fa_code(driver, "2fa_totp", "123456")
        self.assertEqual(element.sent_keys, ["123456"])
        self.assertTrue(next_btn.clicked)

    def test_sms_falls_back_through_next_buttons(self):
        element = FakeElement()
        next_btn = FakeElement()
        driver = FakeDriver({'input[name="Pin"]': element, "#challengeNext": next_btn})
        with patch.object(oauth, "sleep"):
            oauth.submit_2fa_code(driver, "2fa_sms", "654321")
        self.assertEqual(element.sent_keys, ["654321"])
        self.assertTrue(next_btn.clicked)


class TokenExchangeTests(unittest.TestCase):
    def test_get_master_token(self):
        with patch.object(oauth.gpsoauth, "exchange_token", return_value={"Token": "aas_et/abc"}) as ex:
            result = oauth.get_master_token("user@example.com", "oauth2_4/abc", "android-id")
        ex.assert_called_once_with("user@example.com", "oauth2_4/abc", "android-id")
        self.assertEqual(result, "aas_et/abc")

    def test_get_master_token_returns_none_on_failure(self):
        with patch.object(oauth.gpsoauth, "exchange_token", return_value={"Error": "bad"}):
            self.assertIsNone(oauth.get_master_token("u", "t"))

    def test_get_scoped_token(self):
        with patch.object(
            oauth.gpsoauth, "perform_oauth", return_value={"Auth": "ya29.abc"}
        ) as oauth_call:
            result = oauth.get_scoped_token(
                "user@example.com", "aas_et/abc", "android-id", oauth.GMAIL_SERVICE, oauth.GMAIL_APP
            )
        oauth_call.assert_called_once_with(
            "user@example.com", "aas_et/abc", "android-id",
            oauth.GMAIL_SERVICE, oauth.GMAIL_APP, oauth.APP_SIG,
        )
        self.assertEqual(result, "ya29.abc")

    def test_get_scoped_token_returns_none_on_failure(self):
        with patch.object(oauth.gpsoauth, "perform_oauth", return_value={}):
            self.assertIsNone(oauth.get_scoped_token("u", "m", "a", "s", "app"))


class LoginAndGetCredentialsTests(unittest.TestCase):
    def test_returns_all_credentials(self):
        with patch.object(
            oauth, "capture_login_via_uc", return_value=("user@example.com", "oauth2_4/abc")
        ) as capture, patch.object(
            oauth, "get_master_token", return_value="aas_et/abc"
        ), patch.object(
            oauth, "get_scoped_token", side_effect=["ya29.gmail", "ya29.drive"]
        ):
            creds = oauth.login_and_get_credentials(headless=False)

        capture.assert_called_once_with(email="", headless=False)
        self.assertEqual(creds.email, "user@example.com")
        self.assertEqual(creds.oauth_token, "oauth2_4/abc")
        self.assertEqual(creds.master_token, "aas_et/abc")
        self.assertEqual(creds.gmail_access_token, "ya29.gmail")
        self.assertEqual(creds.drive_access_token, "ya29.drive")

    def test_uses_provided_overrides_without_browser(self):
        with patch.object(oauth, "capture_login_via_uc") as capture, patch.object(
            oauth, "get_master_token"
        ) as exchange, patch.object(
            oauth, "get_scoped_token", return_value="ya29.abc"
        ):
            creds = oauth.login_and_get_credentials(
                "u", oauth_token="oauth2_4/x", master_token="aas_et/x"
            )
        capture.assert_not_called()
        exchange.assert_not_called()
        self.assertEqual(creds.master_token, "aas_et/x")

    def test_raises_without_oauth_token(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u", None)):
            with self.assertRaisesRegex(RuntimeError, "No oauth_token"):
                oauth.login_and_get_credentials("u")

    def test_raises_without_master_token(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u", "oauth2_4/x")), patch.object(
            oauth, "get_master_token", return_value=None
        ):
            with self.assertRaisesRegex(RuntimeError, "Could not get master token"):
                oauth.login_and_get_credentials("u")


class CaptureOauthTokenTests(unittest.TestCase):
    def test_captures_cookie_and_closes_browser(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": "oauth2_4/abc"}])
        quit_mock = driver.quit
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="user@example.com"), patch.object(
            oauth.getpass, "getpass", return_value="secret"
        ):
            token = oauth.capture_oauth_token_via_uc()

        self.assertEqual(token, "oauth2_4/abc")
        quit_mock.assert_called_once()

    def test_uses_provided_email_without_prompting(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": "oauth2_4/abc"}])
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input") as prompt, patch.object(
            oauth.getpass, "getpass", return_value="secret"
        ), patch.object(oauth, "type_into") as type_into:
            token = oauth.capture_oauth_token_via_uc(email="saved@example.com")

        self.assertEqual(token, "oauth2_4/abc")
        prompt.assert_not_called()
        type_into.assert_any_call(driver, 'input[name="identifier"]', "saved@example.com")

    def test_returns_none_when_chrome_missing(self):
        with patch.object(oauth, "find_chrome", return_value=None):
            self.assertIsNone(oauth.capture_oauth_token_via_uc())

    def test_activate_page_focuses_tab(self):
        driver = FakeDriver()
        oauth.activate_page(driver)
        driver.switch_to.window.assert_called_once_with("google-tab")
        self.assertTrue(
            any("window.focus()" in str(call) for call in driver.execute_script.call_args_list)
        )

    def test_submit_password_falls_back_to_js_when_not_interactable(self):
        element = FakeElement()
        element.send_keys = MagicMock(side_effect=ElementNotInteractableException("hidden"))
        driver = FakeDriver({'input[name="Passwd"]': element, "#passwordNext": FakeElement()})
        with patch.object(oauth, "sleep"):
            result = oauth.submit_password(driver, "secret", attempts=1)
        self.assertTrue(result)
        self.assertTrue(
            any("secret" in str(call) for call in driver.execute_script.call_args_list)
        )

    def test_password_challenge_does_not_prompt_for_2fa(self):
        driver = FakeDriver(
            cookies=[],
            url="https://accounts.google.com/v3/signin/challenge/pwd?flowname=embeddedsetupandroid",
            source='<input name="Passwd">',
        )
        driver.get_cookies.side_effect = [[], [{"name": "oauth_token", "value": "oauth2_4/abc"}]]
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="user@example.com"), patch.object(
            oauth.getpass, "getpass", return_value="secret"
        ) as prompt, patch.object(oauth, "submit_password", return_value=True) as submit:
            email, token = oauth.capture_login_via_uc()
        self.assertEqual(email, "user@example.com")
        self.assertEqual(token, "oauth2_4/abc")
        self.assertEqual(prompt.call_count, 1)
        self.assertEqual(prompt.call_args.args, ("Password: ",))
        submit.assert_called()

    def test_capture_login_returns_entered_email(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": "oauth2_4/abc"}])
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="user@example.com"), patch.object(
            oauth.getpass, "getpass", return_value="secret"
        ):
            email, token = oauth.capture_login_via_uc()
        self.assertEqual(email, "user@example.com")
        self.assertEqual(token, "oauth2_4/abc")


class InjectionTests(unittest.TestCase):
    def test_validate_details(self):
        self.assertEqual(
            inject.validate_details(inject.InjectionDetails(subject="", html_body="Body")),
            "Subject is required.",
        )
        self.assertEqual(
            inject.validate_details(inject.InjectionDetails(subject="Subj", html_body="")),
            "Email body is required.",
        )
        self.assertEqual(
            inject.validate_details(
                inject.InjectionDetails(subject="Subj", html_body="Body", from_email="bad")
            ),
            "Invalid sender email address.",
        )
        self.assertEqual(
            inject.validate_details(
                inject.InjectionDetails(subject="Subj", html_body="Body", reply_to="bad")
            ),
            "Invalid reply-to email address.",
        )
        self.assertIsNone(
            inject.validate_details(
                inject.InjectionDetails(
                    subject="Subj", html_body="Body", from_email="a@b.com", reply_to="r@b.com"
                )
            )
        )

    def test_build_email_message_sets_headers_and_body(self):
        details = inject.InjectionDetails(
            from_name="Sender",
            from_email="sender@example.com",
            reply_to="reply@example.com",
            subject="Test Subject",
            html_body="<p>Hello <b>there</b></p>",
        )
        parsed = message_from_bytes(
            inject.build_email_message("user@example.com", details), policy=policy.default
        )
        self.assertEqual(parseaddr(parsed["From"]), ("Sender", "sender@example.com"))
        self.assertEqual(parsed["Reply-To"], "reply@example.com")
        self.assertEqual(parsed["To"], "user@example.com")
        self.assertEqual(parsed["Subject"], "Test Subject")
        self.assertEqual(parsed["X-Gmail-Labels"], "Inbox")
        html_part = parsed.get_body(preferencelist=("html",))
        self.assertIn("<p>Hello <b>there</b></p>", html_part.get_content())

    def test_pick_email_details_prompts_for_fields(self):
        answers = iter(
            ["Sender", "sender@example.com", "reply@example.com", "Subject", "<p>Line 1</p>", ""]
        )
        with patch("builtins.input", side_effect=lambda *_: next(answers)):
            details = inject.pick_email_details()
        self.assertEqual(details.from_name, "Sender")
        self.assertEqual(details.from_email, "sender@example.com")
        self.assertEqual(details.reply_to, "reply@example.com")
        self.assertEqual(details.subject, "Subject")
        self.assertEqual(details.html_body, "<p>Line 1</p>")

    def test_build_xoauth2_string(self):
        self.assertEqual(
            inject.build_xoauth2_string("u@b.com", "ya29.token"),
            b"user=u@b.com\x01auth=Bearer ya29.token\x01\x01",
        )

    def test_resolve_gmail_token_from_master_token(self):
        with patch.object(inject, "get_scoped_token", return_value="ya29.from-master") as call:
            token = inject.resolve_gmail_token("u@b.com", master_token="aas_et/abc")
        self.assertEqual(token, "ya29.from-master")
        call.assert_called_once_with(
            "u@b.com", "aas_et/abc", oauth.ANDROID_ID, oauth.GMAIL_SERVICE, oauth.GMAIL_APP
        )

    def test_imap_test_connect_authenticates_xoauth2(self):
        mail = MagicMock()
        mail.__enter__.return_value = mail
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail) as factory:
            result = inject.imap_test_connect("u@b.com", "ya29.token")
        self.assertEqual(result, {"ok": True})
        factory.assert_called_once_with("imap.gmail.com", 993)
        mail.authenticate.assert_called_once()
        self.assertEqual(mail.authenticate.call_args.args[0], "XOAUTH2")

    def test_imap_inject_appends_to_inbox(self):
        details = inject.InjectionDetails("Sender", "a@b.com", "r@b.com", "Subj", "<p>Body</p>")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("OK", [b"APPEND completed"])
        mail.select.return_value = ("OK", [b"1"])
        mail.search.return_value = ("OK", [b"1"])
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail) as factory:
            result = inject.imap_inject("u@b.com", "ya29.token", details)

        self.assertTrue(result["ok"])
        self.assertEqual(result["gmailUser"], "u@b.com")
        self.assertTrue(result["verified"])
        factory.assert_called_once_with("imap.gmail.com", 993)
        mail.authenticate.assert_called_once()
        self.assertEqual(mail.authenticate.call_args.args[0], "XOAUTH2")
        status, flags, date_time, raw = mail.append.call_args.args
        self.assertEqual(status, "INBOX")
        self.assertIn(b"<p>Body</p>", raw)

    def test_imap_inject_uses_master_token_when_no_access_token(self):
        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("OK", [b"OK"])
        mail.select.return_value = ("OK", [b"1"])
        mail.search.return_value = ("OK", [b"1"])
        with patch.object(inject, "get_scoped_token", return_value="ya29.from-master") as call, patch.object(
            inject.imaplib, "IMAP4_SSL", return_value=mail
        ):
            result = inject.imap_inject("u@b.com", master_token="aas_et/abc", details=details)
        self.assertTrue(result["ok"])
        self.assertEqual(result["gmailUser"], "u@b.com")
        self.assertTrue(result["verified"])
        call.assert_called_once()
        auth_string = mail.authenticate.call_args.args[1](b"")
        self.assertIn(b"Bearer ya29.from-master", auth_string)

    def test_imap_inject_returns_error_on_failed_append(self):
        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("NO", [b"denied"])
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            result = inject.imap_inject("u@b.com", "ya29.token", details)
        self.assertFalse(result["ok"])
        self.assertIn("denied", result["error"])

    def test_imap_inject_returns_error_on_auth_failure(self):
        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.authenticate.side_effect = inject.imaplib.IMAP4.error("AUTHENTICATIONFAILED")
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            result = inject.imap_inject("u@b.com", "ya29.bad", details)
        self.assertFalse(result["ok"])
        self.assertIn("AUTHENTICATIONFAILED", result["error"])

    def test_imap_inject_returns_error_without_any_token(self):
        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        result = inject.imap_inject("u@b.com", details=details)
        self.assertFalse(result["ok"])
        self.assertIn("No Gmail access token", result["error"])


class ExportsTests(unittest.TestCase):
    def test_all_exports_resolve(self):
        import inboxinjection as pkg

        for name in pkg.__all__:
            self.assertTrue(hasattr(pkg, name), name)

    def test_inject_email_via_imap_alias(self):
        self.assertIs(inject.inject_email_via_imap, inject.imap_inject)

    def test_constants_match_code_ts(self):
        self.assertEqual(oauth.ANDROID_ID, "0123456789abcdef")
        self.assertEqual(oauth.APP_SIG, "38918a453d07199354f8b19af05ec6562ced5788")
        self.assertEqual(oauth.GMAIL_SERVICE, "oauth2:https://mail.google.com/")
        self.assertEqual(oauth.DRIVE_SERVICE, "oauth2:https://www.googleapis.com/auth/drive")
        self.assertEqual(oauth.GMAIL_APP, "com.google.android.gm")
        self.assertEqual(oauth.DRIVE_APP, "com.google.android.apps.docs")
        self.assertEqual(inject.IMAP_HOST, "imap.gmail.com")
        self.assertEqual(inject.IMAP_PORT, 993)
        self.assertEqual(inject.INBOX, "INBOX")


class FindChromeEdgeTests(unittest.TestCase):
    def test_ignores_relative_candidates_without_localappdata(self):
        with patch.dict("os.environ", {}, clear=True), patch.object(
            oauth.shutil, "which", return_value=None
        ), patch.object(oauth, "CHROME_CANDIDATES", [r"Google\Chrome\Application\chrome.exe"]):
            self.assertIsNone(oauth.find_chrome())

    def test_uses_existing_candidate_when_localappdata_set(self):
        with patch.dict("os.environ", {"LOCALAPPDATA": "C:\\Users\\x\\AppData\\Local"}), patch.object(
            oauth.shutil, "which", return_value=None
        ):
            self.assertEqual(oauth.find_chrome(), oauth.CHROME_CANDIDATES[0])


class LaunchBrowserTests(unittest.TestCase):
    def test_adds_active_page_flags(self):
        options = MagicMock()
        with patch.object(oauth.uc, "ChromeOptions", return_value=options), patch.object(
            oauth.uc, "Chrome", return_value="driver"
        ) as chrome:
            result = oauth.launch_browser("C:\\chrome.exe", headless=True)
        self.assertEqual(result, "driver")
        args = [call.args[0] for call in options.add_argument.call_args_list]
        self.assertIn("--disable-backgrounding-occluded-windows", args)
        self.assertIn("--disable-renderer-backgrounding", args)
        self.assertIn("--start-maximized", args)
        chrome.assert_called_once_with(
            options=options,
            browser_executable_path="C:\\chrome.exe",
            headless=True,
            suppress_welcome=True,
            no_sandbox=True,
        )


class ActivatePageTests(unittest.TestCase):
    def test_survives_webdriver_exceptions(self):
        driver = FakeDriver()
        driver.switch_to.window.side_effect = oauth.WebDriverException("no window")
        driver.execute_script.side_effect = oauth.WebDriverException("no script")
        oauth.activate_page(driver)

    def test_windows_foreground_sets_argtypes(self):
        driver = FakeDriver()
        driver.title = "Sign in - Google Accounts"
        fake_user32 = MagicMock()
        fake_user32.GetWindowTextLengthW.return_value = 26
        fake_user32.GetWindowTextW.side_effect = lambda hwnd, buf, n: setattr(buf, "value", "Sign in - Google Accounts")
        fake_user32.EnumWindows.side_effect = lambda cb, _: cb(123, 0)
        with patch.object(oauth.os, "name", "nt"), patch("ctypes.windll", MagicMock(user32=fake_user32), create=True):
            oauth.activate_page(driver)
        self.assertTrue(hasattr(fake_user32.GetWindowTextLengthW, "argtypes"))
        fake_user32.SetForegroundWindow.assert_called_once()


class SubmitPasswordEdgeTests(unittest.TestCase):
    def test_returns_false_when_password_field_never_appears(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep"):
            result = oauth.submit_password(driver, "secret", attempts=2)
        self.assertFalse(result)

    def test_retries_after_webdriver_exception(self):
        element = FakeElement()
        element.send_keys = MagicMock(side_effect=oauth.WebDriverException("transient"))
        driver = FakeDriver({'input[name="Passwd"]': element, "#passwordNext": FakeElement()})
        with patch.object(oauth, "sleep"):
            result = oauth.submit_password(driver, "secret", attempts=2)
        self.assertFalse(result)
        self.assertEqual(element.send_keys.call_count, 2)

    def test_js_click_fallback_when_next_button_not_found(self):
        element = FakeElement()
        driver = FakeDriver({'input[name="Passwd"]': element})
        with patch.object(oauth, "sleep"):
            result = oauth.submit_password(driver, "secret", attempts=1)
        self.assertTrue(result)
        self.assertTrue(
            any("#passwordNext" in str(call) for call in driver.execute_script.call_args_list)
        )


class Classify2faEdgeTests(unittest.TestCase):
    def test_totp_mixed_case_source(self):
        self.assertEqual(
            oauth.classify_2fa_page("https://accounts.google.com/v3/signin/challenge", '<input name="totpPin">'),
            "2fa_totp",
        )

    def test_totp_in_url(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge/totp/...", ""), "2fa_totp")

    def test_backup_code(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge", '<input name="BackupCodeEntry">'), "2fa_backup")

    def test_gco_sc(self):
        self.assertEqual(oauth.classify_2fa_page("https://g.co/sc", ""), "gco_sc")

    def test_sms_pin(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge", '<input name="Pin">'), "2fa_sms")

    def test_prompt(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge", "Is it you? Tap yes"), "2fa_prompt")

    def test_passkey(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge", "Use your passkey"), "2fa_key")

    def test_default_is_sms(self):
        self.assertEqual(oauth.classify_2fa_page(".../challenge", "unknown"), "2fa_sms")


class Submit2faEdgeTests(unittest.TestCase):
    def test_prompt_does_not_type_code(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep"), patch.object(oauth, "type_into") as type_into:
            oauth.submit_2fa_code(driver, "2fa_prompt", "")
        type_into.assert_not_called()

    def test_key_does_not_type_code(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep"), patch.object(oauth, "type_into") as type_into:
            oauth.submit_2fa_code(driver, "2fa_key", "")
        type_into.assert_not_called()

    def test_totp_types_and_clicks_next(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep"), patch.object(oauth, "type_into") as type_into, patch.object(
            oauth, "click_el"
        ) as click:
            oauth.submit_2fa_code(driver, "2fa_totp", "123456")
        type_into.assert_called_once_with(driver, 'input[name="totpPin"]', "123456")
        click.assert_called_once_with(driver, "#totpNext")

    def test_sms_falls_through_to_challenge_next(self):
        driver = FakeDriver()
        with patch.object(oauth, "sleep"), patch.object(oauth, "type_into"), patch.object(
            oauth, "click_el", side_effect=[NoSuchElementException("#totpNext"), None]
        ) as click:
            oauth.submit_2fa_code(driver, "2fa_sms", "654321")
        self.assertEqual(click.call_args_list[1].args, (driver, "#idvPreregisteredPhoneNext"))


class CookieTestsExtra(unittest.TestCase):
    def test_returns_none_for_empty_cookies(self):
        self.assertIsNone(oauth.find_oauth_token_cookie(FakeDriver(cookies=[])))

    def test_ignores_non_string_values(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": None}])
        self.assertIsNone(oauth.find_oauth_token_cookie(driver))

    def test_returns_first_valid_cookie(self):
        driver = FakeDriver(
            cookies=[
                {"name": "oauth_token", "value": "other"},
                {"name": "oauth_token", "value": "oauth2_4/first"},
                {"name": "oauth_token", "value": "oauth2_4/second"},
            ]
        )
        self.assertEqual(oauth.find_oauth_token_cookie(driver), "oauth2_4/first")


class CaptureLoginEdgeTests(unittest.TestCase):
    def test_clicks_i_agree_then_captures_token(self):
        agree = FakeElement("I agree")
        driver = FakeDriver(
            elements={'span[jsname="V67aGc"]': agree},
            cookies=[],
            url="https://accounts.google.com/consent",
        )
        driver.get_cookies.side_effect = [[], [], [{"name": "oauth_token", "value": "oauth2_4/ok"}]]
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="u@b.com"), patch.object(
            oauth.getpass, "getpass", return_value="pw"
        ), patch.object(oauth, "submit_password", return_value=True):
            email, token = oauth.capture_login_via_uc()
        self.assertTrue(agree.clicked)
        self.assertEqual(token, "oauth2_4/ok")

    def test_2fa_prompt_waits_for_approval(self):
        driver = FakeDriver(
            cookies=[],
            url="https://accounts.google.com/v3/signin/challenge/az",
            source="Is it you? Tap yes",
        )
        driver.get_cookies.side_effect = [
            [],
            [{"name": "oauth_token", "value": "oauth2_4/ok"}],
        ]
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", side_effect=["u@b.com", ""]), patch.object(
            oauth.getpass, "getpass", return_value="pw"
        ), patch.object(oauth, "submit_password", return_value=True):
            email, token = oauth.capture_login_via_uc()
        self.assertEqual(token, "oauth2_4/ok")

    def test_2fa_code_submission(self):
        driver = FakeDriver(
            cookies=[],
            url="https://accounts.google.com/v3/signin/challenge/totp",
            source='<input name="totpPin">',
        )
        driver.get_cookies.side_effect = [
            [],
            [{"name": "oauth_token", "value": "oauth2_4/ok"}],
        ]
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="u@b.com"), patch.object(
            oauth.getpass, "getpass", side_effect=["pw", "123456"]
        ), patch.object(oauth, "submit_password", return_value=True), patch.object(
            oauth, "submit_2fa_code"
        ) as submit_code:
            email, token = oauth.capture_login_via_uc()
        submit_code.assert_called_once_with(driver, "2fa_totp", "123456")
        self.assertEqual(token, "oauth2_4/ok")

    def test_timeout_returns_none(self):
        driver = FakeDriver(cookies=[], url="https://accounts.google.com/EmbeddedSetup", source="")
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="u@b.com"), patch.object(
            oauth.getpass, "getpass", return_value="pw"
        ), patch.object(oauth, "submit_password", return_value=True), patch.object(
            oauth.time, "monotonic", side_effect=[0.0, 1000.0, 1000.0]
        ):
            email, token = oauth.capture_login_via_uc(timeout_s=10)
        self.assertIsNone(token)
        self.assertEqual(email, "u@b.com")

    def test_quit_oserror_is_swallowed(self):
        driver = FakeDriver(cookies=[{"name": "oauth_token", "value": "oauth2_4/ok"}])
        driver.quit.side_effect = OSError(6, "The handle is invalid")
        with patch.object(oauth, "find_chrome", return_value="C:\\chrome.exe"), patch.object(
            oauth, "launch_browser", return_value=driver
        ), patch.object(oauth, "sleep"), patch("builtins.input", return_value="u@b.com"), patch.object(
            oauth.getpass, "getpass", return_value="pw"
        ), patch.object(oauth, "submit_password", return_value=True):
            email, token = oauth.capture_login_via_uc()
        self.assertEqual(token, "oauth2_4/ok")

    def test_wrapper_returns_token_only(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u@b.com", "oauth2_4/ok")):
            self.assertEqual(oauth.capture_oauth_token_via_uc(), "oauth2_4/ok")


class TokenExchangeEdgeTests(unittest.TestCase):
    def test_get_master_token_handles_exception(self):
        with patch.object(oauth.gpsoauth, "exchange_token", side_effect=RuntimeError("network")):
            self.assertIsNone(oauth.get_master_token("u", "t"))

    def test_get_scoped_token_handles_exception(self):
        with patch.object(oauth.gpsoauth, "perform_oauth", side_effect=RuntimeError("network")):
            self.assertIsNone(oauth.get_scoped_token("u", "m", "a", "s", "app"))

    def test_login_allows_none_scoped_tokens(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u@b.com", "oauth2_4/ok")), patch.object(
            oauth, "get_master_token", return_value="aas_et/ok"
        ), patch.object(oauth, "get_scoped_token", return_value=None):
            creds = oauth.login_and_get_credentials()
        self.assertIsNone(creds.gmail_access_token)
        self.assertIsNone(creds.drive_access_token)

    def test_login_with_master_token_skips_exchange(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u@b.com", "oauth2_4/ok")), patch.object(
            oauth, "get_master_token"
        ) as exchange, patch.object(oauth, "get_scoped_token", return_value="ya29.x"):
            creds = oauth.login_and_get_credentials(master_token="aas_et/given")
        exchange.assert_not_called()
        self.assertEqual(creds.master_token, "aas_et/given")

    def test_login_raises_without_master_token_from_exchange(self):
        with patch.object(oauth, "capture_login_via_uc", return_value=("u@b.com", "oauth2_4/ok")), patch.object(
            oauth, "get_master_token", return_value=None
        ):
            with self.assertRaisesRegex(RuntimeError, "Could not get master token"):
                oauth.login_and_get_credentials()


class InjectionEdgeTests(unittest.TestCase):
    def test_empty_details_fail_validation(self):
        result = inject.imap_inject("u@b.com", "ya29.token", inject.InjectionDetails())
        self.assertEqual(result, {"ok": False, "error": "Subject is required."})

    def test_build_email_message_default_from_when_no_from_email(self):
        details = inject.InjectionDetails(from_name="Name", subject="S", html_body="B")
        parsed = message_from_bytes(inject.build_email_message("u@b.com", details), policy=policy.default)
        self.assertEqual(parsed["From"], "u@b.com")
        self.assertNotIn("Reply-To", parsed)

    def test_build_email_message_plain_fallback(self):
        details = inject.InjectionDetails(subject="S", html_body="<p>Hello <b>world</b></p>")
        parsed = message_from_bytes(inject.build_email_message("u@b.com", details), policy=policy.default)
        self.assertEqual(parsed.get_body(preferencelist=("plain",)).get_content().strip(), "Hello world")

    def test_build_email_message_unique_message_ids(self):
        details = inject.InjectionDetails(subject="S", html_body="B")
        first = message_from_bytes(inject.build_email_message("u@b.com", details))["Message-ID"]
        second = message_from_bytes(inject.build_email_message("u@b.com", details))["Message-ID"]
        self.assertNotEqual(first, second)

    def test_imap_test_connect_no_token(self):
        self.assertEqual(
            inject.imap_test_connect("u@b.com"),
            {"ok": False, "error": "No Gmail access token or master token available."},
        )

    def test_imap_test_connect_oserror(self):
        with patch.object(inject.imaplib, "IMAP4_SSL", side_effect=OSError("connection refused")):
            result = inject.imap_test_connect("u@b.com", "ya29.token")
        self.assertFalse(result["ok"])
        self.assertIn("connection refused", result["error"])

    def test_imap_test_connect_uses_master_token(self):
        mail = MagicMock()
        mail.__enter__.return_value = mail
        with patch.object(inject, "get_scoped_token", return_value="ya29.derived"), patch.object(
            inject.imaplib, "IMAP4_SSL", return_value=mail
        ):
            result = inject.imap_test_connect("u@b.com", master_token="aas_et/abc")
        self.assertEqual(result, {"ok": True})
        auth_string = mail.authenticate.call_args.args[1](b"")
        self.assertIn(b"Bearer ya29.derived", auth_string)

    def test_imap_inject_verification_false_when_search_empty(self):
        details = inject.InjectionDetails(subject="S", html_body="B")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("OK", [b"OK"])
        mail.select.return_value = ("OK", [b"1"])
        mail.search.return_value = ("OK", [b""])
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            result = inject.imap_inject("u@b.com", "ya29.token", details)
        self.assertTrue(result["ok"])
        self.assertFalse(result["verified"])

    def test_imap_inject_verification_error_is_nonfatal(self):
        details = inject.InjectionDetails(subject="S", html_body="B")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("OK", [b"OK"])
        mail.select.side_effect = inject.imaplib.IMAP4.error("SELECT failed")
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            result = inject.imap_inject("u@b.com", "ya29.token", details)
        self.assertTrue(result["ok"])
        self.assertIsNone(result["verified"])

    def test_imap_inject_append_exception(self):
        details = inject.InjectionDetails(subject="S", html_body="B")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.side_effect = inject.imaplib.IMAP4.error("BAD")
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            result = inject.imap_inject("u@b.com", "ya29.token", details)
        self.assertFalse(result["ok"])
        self.assertIn("BAD", result["error"])

    def test_imap_inject_custom_mailbox(self):
        details = inject.InjectionDetails(subject="S", html_body="B")
        mail = MagicMock()
        mail.__enter__.return_value = mail
        mail.append.return_value = ("OK", [b"OK"])
        mail.select.return_value = ("OK", [b"1"])
        mail.search.return_value = ("OK", [b"1"])
        with patch.object(inject.imaplib, "IMAP4_SSL", return_value=mail):
            inject.imap_inject("u@b.com", "ya29.token", details, mailbox="[Gmail]/All Mail")
        self.assertEqual(mail.append.call_args.args[0], "[Gmail]/All Mail")


class MainFlowTests(unittest.TestCase):
    def _creds(self):
        return oauth.Credentials("u@b.com", "oauth2_4/ok", "aas_et/ok", "ya29.gmail", "ya29.drive")

    def test_main_success(self):
        import inboxinjection.__main__ as entry

        details = inject.InjectionDetails("Sender", "a@b.com", "r@b.com", "Subj", "Body")
        with patch.object(entry, "login_and_get_credentials", return_value=self._creds()), patch.object(
            entry, "imap_test_connect", return_value={"ok": True}
        ), patch.object(entry, "pick_email_details", return_value=details), patch.object(
            entry, "imap_inject", return_value={"ok": True, "gmailUser": "u@b.com", "verified": True}
        ):
            entry.main()

    def test_main_connection_failure_returns_early(self):
        import inboxinjection.__main__ as entry

        with patch.object(entry, "login_and_get_credentials", return_value=self._creds()), patch.object(
            entry, "imap_test_connect", return_value={"ok": False, "error": "AUTHENTICATIONFAILED"}
        ), patch.object(entry, "pick_email_details") as pick:
            entry.main()
        pick.assert_not_called()

    def test_main_injection_failure_returns_early(self):
        import inboxinjection.__main__ as entry

        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        with patch.object(entry, "login_and_get_credentials", return_value=self._creds()), patch.object(
            entry, "imap_test_connect", return_value={"ok": True}
        ), patch.object(entry, "pick_email_details", return_value=details), patch.object(
            entry, "imap_inject", return_value={"ok": False, "error": "APPEND NO"}
        ):
            entry.main()

    def test_main_warns_when_verification_false(self):
        import inboxinjection.__main__ as entry

        details = inject.InjectionDetails(subject="Subj", html_body="Body")
        with patch.object(entry, "login_and_get_credentials", return_value=self._creds()), patch.object(
            entry, "imap_test_connect", return_value={"ok": True}
        ), patch.object(entry, "pick_email_details", return_value=details), patch.object(
            entry, "imap_inject", return_value={"ok": True, "gmailUser": "u@b.com", "verified": False}
        ), patch("builtins.print") as printer:
            entry.main()
        self.assertTrue(any("Message-ID was not found" in str(c) for c in printer.call_args_list))


if __name__ == "__main__":
    from inboxinjection.__main__ import main

    main()

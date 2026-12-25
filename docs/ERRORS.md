# Errors and Troubleshooting

Catalog of errors produced by `src/inboxinjection`, causes, and fixes.

## Browser / login errors

| Message | Cause | Fix |
| --- | --- | --- |
| `[!] No Chrome binary found. Set CHROME_BIN=C:\path\to\chrome.exe or install Chrome.` | `find_chrome()` returned `None` (no `CHROME_BIN`, no `chrome`/`google-chrome`/`msedge` on PATH, no candidate file). | Set `CHROME_BIN` or install Chrome. |
| `[*] email fill error (ignored): ...` | `input[name="identifier"]` or `#identifierNext` absent/interactable failure during initial email step. | Non-fatal; polling loop keeps running. If it persists, check Google's page/connection. |
| `element not interactable` on `input[name="Passwd"]` | Google's page checks that the Chrome window/tab is active and visible before accepting password input. | `activate_page()` focuses the tab, calls `window.focus()` / `document.body.focus()`, brings the Chrome window to the foreground on Windows, and `launch_browser()` disables occlusion/background throttling. `submit_password()` retries with a JS value + `input` event fallback. |
| `[!] Could not submit password field.` | `submit_password()` exhausted all attempts without finding an interactable `input[name="Passwd"]`. | Keep Chrome focused; rerun. The polling loop also retries on `challenge/pwd` while `input[name="Passwd"]` is present. |
| `[*] Password challenge still active; retrying password submission.` | URL is `/v3/signin/challenge/pwd` or `signin/v2/sl/pwd` with `name="Passwd"` in page source; password was not accepted yet. | Expected retry path, **not** a 2FA challenge; `submit_password()` re-submits instead of prompting for a 2FA code. |
| False `2FA code:` prompt | Older code treated any URL containing `challenge` as 2FA. | Fixed: password challenges (`challenge/pwd`, `signin/v2/sl/pwd` with `name="Passwd"`) are handled before 2FA detection. |
| `[*] 2FA challenge detected at: <url>` / `[*] 2FA (<page>) code entered: ******` | Real second-factor challenge (`totp`, `sms`, `backup`, `g.co/sc`, `prompt`, `passkey`). | Enter code or approve phone prompt; `submit_2fa_code()` fills `CODE_INPUT_MAP[page]` and tries `NEXT_BUTTON_IDS`. |
| `[*] Clicked 'I agree' automatically.` | Google consent screen (`span[jsname="V67aGc"]` with text containing "agree"). | Handled automatically. |
| `[!] Timed out waiting for oauth_token cookie.` | No `oauth2_` cookie within `COOKIE_TIMEOUT_S` (300s). | Increase `timeout_s`, complete the 2FA/consent step, or check for CAPTCHA/account lock. |
| `Exception ignored in: <function Chrome.__del__ ...>` / `OSError: [WinError 6] The handle is invalid` | `undetected_chromedriver.Chrome.__del__` called `self.quit()` again after explicit quit on Windows. | `finally` in `capture_login_via_uc()` catches `(OSError, WebDriverException)` and sets `driver.quit = lambda: None`. |
| `[!] exchangeToken error: ...` / `[!] exchangeToken failed: {...}` | `gpsoauth.exchange_token` raised or returned no `Token`. | Check email, `oauth_token`, network, and Google account state. Raises `RuntimeError("Could not get master token.")` in `login_and_get_credentials()`. |
| `[!] performOauth error for <service>: ...` / `[!] performOauth failed for <service>: {...}` | `gpsoauth.perform_oauth` raised or returned no `Auth`. | Check master token and scopes; `gmail_access_token`/`drive_access_token` become `None`. |
| `RuntimeError("No oauth_token received.")` | `capture_login_via_uc` returned `None`. | See browser/login errors above. |
| `RuntimeError("Could not get master token.")` | `get_master_token` returned `None`. | See `exchangeToken` errors above. |

## IMAP / injection errors

| Message | Cause | Fix |
| --- | --- | --- |
| `No Gmail access token or master token available.` | Both `access_token` and `master_token` empty/None. | Capture credentials first or pass `master_token`; `resolve_gmail_token()` derives the Gmail token from the master token. |
| `AUTHENTICATE command error: BAD [b'Invalid SASL argument. ...']` | SASL string was base64-encoded **twice**; `imaplib.authenticate()` already base64-encodes the callback result. | `build_xoauth2_string()` returns raw bytes `user=<email>\x01auth=Bearer <token>\x01\x01` — do not pre-encode. |
| `AUTHENTICATE command error: BAD [b'AUTHENTICATIONFAILED ...']` / `Invalid credentials` | Gmail token expired, lacks `https://mail.google.com/` scope, or IMAP is disabled. | Re-run login; ensure Gmail IMAP is enabled in Gmail settings; check `GMAIL_SERVICE` and `GMAIL_APP`. |
| `Subject is required.` / `Email body is required.` / `Invalid sender email address.` / `Invalid reply-to email address.` | `validate_details()` rejected `InjectionDetails`. | Match `mail/send/route.ts` validation: non-empty subject/htmlBody, valid email regex `^[^\s@]+@[^\s@]+\.[^\s@]+$`. |
| `IMAP APPEND failed.` / `APPEND returned NO: [b'...']` | Gmail rejected `APPEND`; server response is included when available. | Check mailbox name (`INBOX`), message headers, and token scope. |
| `[!] APPEND returned OK, but Message-ID was not found in INBOX via IMAP SEARCH.` (`verified=False`) | `APPEND` succeeded but Gmail filed the message elsewhere (commonly Spam) due to mismatched `From`/`Reply-To` (e.g., `admin@fbi.gov`). | `build_email_message()` sets `X-Gmail-Labels: Inbox`; also check Spam / `[Gmail]/All Mail` in Gmail UI. |
| `OSError` / `socket` / `SSL` errors during connect | Network blocked, `imap.gmail.com:993` unreachable. | Verify network/firewall; `imap_test_connect()` and `imap_inject()` return `{"ok": False, "error": ...}` instead of raising. |

## Verification commands

```powershell
python -m unittest discover -s tests -p "test.py" -v
python -m py_compile src/inboxinjection/*.py tests/test.py
python tests/test.py
```

`python tests/test.py` launches a live Chrome login and IMAP injection; unit tests are mocked and do not touch the network.

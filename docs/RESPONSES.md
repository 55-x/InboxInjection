# Responses

Documents every return value and printed response produced by `src/inboxinjection` and the `mail/connect` / `mail/send` routes.

## Python API

### `oauth.find_chrome() -> str | None`
- Path to a Chrome/Chromium/Edge binary, checked in order: `CHROME_BIN`, `shutil.which`, `CHROME_CANDIDATES`.
- `None` when no binary exists; caller `capture_login_via_uc` prints `[!] No Chrome binary found. Set CHROME_BIN=C:\path\to\chrome.exe or install Chrome.`

### `oauth.launch_browser(browser_path, headless=False) -> uc.Chrome`
- Returns an `undetected_chromedriver.Chrome` instance with active-page flags (`--start-maximized`, `--disable-backgrounding-occluded-windows`, `--disable-renderer-backgrounding`, `--disable-background-timer-throttling`, `--disable-features=CalculateNativeWinOcclusion`).

### `oauth.switch_to_frame_containing(driver, selector) -> bool`
- `True` if `selector` was found in top-level DOM or an iframe (leaves `driver` switched into that frame).
- `False` if not found (leaves `driver` on `default_content()`).

### `oauth.type_into(driver, selector, text) -> None` / `oauth.click_el(driver, selector) -> None`
- No return value; resets to `default_content()` after the action.
- Raises `NoSuchElementException` when the selector is absent.

### `oauth.activate_page(driver) -> None`
- No return value; focuses the Selenium tab and (on Windows) tries to bring the matching Chrome window to the foreground. All failures are swallowed.

### `oauth.submit_password(driver, password, attempts=5) -> bool`
- `True` if the password was submitted (via Selenium `send_keys` or JS value/input-event fallback + `#passwordNext` click).
- `False` if the password field never became interactable within `attempts`.

### `oauth.find_oauth_token_cookie(driver) -> str | None`
- `oauth2_...` cookie value, or `None` if absent/not yet issued.

### `oauth.classify_2fa_page(url, source) -> str`
| Value | Trigger |
| --- | --- |
| `2fa_totp` | `name="totpPin"` in source or `totp` in URL |
| `2fa_backup` | `name="BackupCodeEntry"` in source |
| `gco_sc` | `g.co/sc` in URL |
| `2fa_sms` | `name="Pin"` in source, or default fallback |
| `2fa_prompt` | `"is it you"` / `"google prompt"` / `"tap "` in source |
| `2fa_key` | `"passkey"` / `"biometric"` in source |

### `oauth.submit_2fa_code(driver, page, code) -> None`
- No return value. For `2fa_prompt`/`2fa_key`, waits 1.5s without typing. Otherwise types `code` into `CODE_INPUT_MAP[page]` and clicks the first available button in `NEXT_BUTTON_IDS`.

### `oauth.capture_login_via_uc(email="", headless=False, timeout_s=300) -> tuple[str, str | None]`
- `(email, oauth_token)` on success; `email` is the entered email (or provided `email`), `oauth_token` starts with `oauth2_`.
- `(email, None)` when Chrome is missing or `oauth_token` never appeared before `timeout_s`.
- Console progress lines: `[*] Launching Chrome ...`, `[*] Opened: ...`, `[*] Email entered: ...`, `[*] Password entered.`, `[*] Clicked 'I agree' automatically.`, `[*] Password challenge still active; retrying password submission.`, `[*] 2FA challenge detected at: ...`, `[*] oauth_token captured.`, `[!] Timed out waiting for oauth_token cookie.`

### `oauth.capture_oauth_token_via_uc(...) -> str | None`
- Returns only the `oauth_token` string, or `None`.

### `oauth.get_master_token(email, token, android_id=ANDROID_ID) -> str | None`
- `aas_et/...` master token from `gpsoauth.exchange_token`, or `None` on error/missing `Token`.

### `oauth.get_scoped_token(email, master, android_id, service, app) -> str | None`
- `ya29....` access token from `gpsoauth.perform_oauth` (using `APP_SIG`), or `None` on error/missing `Auth`.

### `oauth.login_and_get_credentials(...) -> Credentials`
- `Credentials(email, oauth_token, master_token, gmail_access_token, drive_access_token)`.
- Raises `RuntimeError("No oauth_token received.")` or `RuntimeError("Could not get master token.")`.
- `gmail_access_token` / `drive_access_token` may be `None` if scoped token exchange failed.

### `inject.InjectionDetails`
- Dataclass fields: `from_name`, `from_email`, `reply_to`, `subject`, `html_body` (all `str`, default `""`).

### `inject.pick_email_details() -> InjectionDetails`
- Prompts: `From name: `, `From email: `, `Reply email (Reply-To): `, `Subject: `, `HTML body (empty line to finish):` followed by lines until an empty line.

### `inject.validate_details(details) -> str | None`
| Return | Meaning |
| --- | --- |
| `None` | Valid |
| `"Subject is required."` | Empty subject |
| `"Email body is required."` | Empty HTML body |
| `"Invalid sender email address."` | `from_email` fails `^[^\s@]+@[^\s@]+\.[^\s@]+$` |
| `"Invalid reply-to email address."` | `reply_to` fails the same regex |

### `inject.build_xoauth2_string(email, access_token) -> bytes`
- Raw SASL bytes: `b"user=<email>\x01auth=Bearer <token>\x01\x01"`. `imaplib.authenticate("XOAUTH2", cb)` base64-encodes this itself; do **not** pre-encode.

### `inject.resolve_gmail_token(gmail_user, access_token="", master_token="", android_id=ANDROID_ID) -> str | None`
- Prefers `access_token`; otherwise derives one from `master_token` via `get_scoped_token(..., GMAIL_SERVICE, GMAIL_APP)`; otherwise `None`.

### `inject.build_email_message(gmail_user, details) -> bytes`
- MIME multipart message with `X-Gmail-Labels: Inbox`, `From` (from `from_email` + optional `from_name`, else `gmail_user`), `To: gmail_user`, optional `Reply-To`, `Subject`, `Date`, unique `Message-ID`, plain-text fallback, and `text/html` alternative. `imaplib.append` converts LF to CRLF.

### `inject.imap_test_connect(...) -> dict`
- `{"ok": True}` on successful `IMAP4_SSL("imap.gmail.com", 993)` + `AUTHENTICATE XOAUTH2`.
- `{"ok": False, "error": "<message>"}` on missing token, `imaplib.IMAP4.error`, or `OSError`.

### `inject.imap_inject(...) -> dict` (alias `inject_email_via_imap`)
- Success: `{"ok": True, "gmailUser": "<email>", "verified": True | False | None}`
  - `verified=True`: `SELECT` + `SEARCH HEADER Message-ID` found the appended message.
  - `verified=False`: `APPEND` returned `OK` but `SEARCH` did not find the Message-ID (e.g., filtered into Spam).
  - `verified=None`: post-append verification could not run; `APPEND` still succeeded.
- Failure: `{"ok": False, "error": "<message>"}` (validation error, missing token, auth error, `APPEND` `NO`/`BAD`, or socket error).
- Console lines: `[*] IMAP: connecting to ...`, `[*] IMAP: XOAUTH2 authenticated; sending APPEND...`, `[*] IMAP: APPEND returned <STATUS>: <response>`.

## CLI (`python tests/test.py` or `python -m inboxinjection`)
1. Step 1 prints `oauth_token`, `Master token`, `Gmail token`, `Drive token`, then `IMAP connected: <email>`.
2. Step 2 prints `[!] IMAP connection failed: <error>` and exits early on connection failure.
3. Step 3 prompts for email fields, prints `[*] Email injected into <email> inbox.` or `[!] Injection failed: <error>`, and warns `[!] APPEND returned OK, but Message-ID was not found in INBOX via IMAP SEARCH.` when `verified is False`.
4. Summary repeats `Email`, `Master token`, `Gmail token`, `Drive token`, then `[*] Done.`

## Next.js route responses (`mail/connect/route.ts`, `mail/send/route.ts`)
| Route | Status | Body | Condition |
| --- | --- | --- | --- |
| `POST /mail/connect` | 401 | `{"error": "Unauthorized"}` | Invalid/missing `SESSION_COOKIE` |
| `POST /mail/connect` | 401 | `{"error": "<imapTestConnect.error>"}` | IMAP login failed |
| `POST /mail/connect` | 200 | `{"ok": true}` | IMAP login succeeded |
| `POST /mail/send` | 401 | `{"error": "Unauthorized"}` | Invalid/missing `SESSION_COOKIE` |
| `POST /mail/send` | 400 | `{"error": "Subject is required."}` | Empty `subject` |
| `POST /mail/send` | 400 | `{"error": "Email body is required."}` | Empty `htmlBody` |
| `POST /mail/send` | 400 | `{"error": "Invalid sender email address."}` | Bad `fromEmail` |
| `POST /mail/send` | 400 | `{"error": "Invalid reply-to email address."}` | Bad `replyTo` |
| `POST /mail/send` | 502 | `{"error": "<imapInject.error>"}` | IMAP injection failed |
| `POST /mail/send` | 200 | `{"ok": true}` | Success; logs activity `"FA Mailer injected"` |

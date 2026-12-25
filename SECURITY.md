# Threat Model

## Document status

- **Scope:** Repository-wide threat model
- **System:** `inboxinjection`, an educational Python CLI for Google authentication research and Gmail IMAP testing
- **Audience:** Maintainers, security reviewers, and authorized users
- **Last review:** 2026-12-25
- **Review cadence:** With authentication, token handling, browser automation, or IMAP changes

## Intended use and safety constraints

This package is for controlled security research and testing against accounts the operator is authorized to access. It must not be used to collect credentials for a third party, obtain account access without consent, or inject deceptive messages into third-party mailboxes.

This model assumes that a user intentionally starts the CLI on a trusted workstation, provides their own account details, and uses isolated test infrastructure or a mailbox they control.

## System overview

The CLI:

1. Finds a local Chrome/Chromium/Edge executable.
2. Opens Google's Embedded Setup page in an automated browser.
3. Collects the account email and password entered by the user and handles supported 2FA interactions.
4. Reads an `oauth2_` cookie from the browser session.
5. Exchanges the OAuth cookie for a master token through `gpsoauth`.
6. Exchanges the master token for Gmail and Drive scoped tokens.
7. Authenticates to Gmail IMAP over TLS using an XOAUTH2 token.
8. Builds and appends a MIME message to the selected mailbox.

```mermaid
flowchart LR
    U[Authorized account owner] -->|Email, password, 2FA| C[InboxInjection CLI]
    C -->|Credential prompts| U
    C -->|Browser automation| B[Local Chrome]
    B -->|Embedded Google sign-in| G[Google Accounts]
    G -->|OAuth cookie| B
    B -->|Browser cookies| C
    C -->|ExchangeToken / performOAuth| GP[gpsoauth Google endpoints]
    GP -->|Master and scoped tokens| C
    C -->|XOAUTH2 over TLS| I[Gmail IMAP]
    C -->|MIME APPEND| I
    I -->|Status and message data| C
    C -->|Console output| U
```

## Assets

| Asset | Security requirement | Example impact |
| --- | --- | --- |
| Google account password | Confidentiality; use only in Google's official flow; never persist | Account takeover, session abuse |
| OAuth cookie | Confidentiality and short lifetime | Account session hijacking |
| Master token | Confidentiality; no disclosure or logging | Long-lived account capability |
| Gmail and Drive access tokens | Confidentiality; least privilege | Mailbox or Drive data exposure |
| Email address and message content | Confidentiality and integrity | Privacy loss, phishing, spoofing |
| 2FA codes and approval state | Confidentiality, user intent | Session compromise |
| Browser profile/session | Isolation and integrity | Credential, cookie, or token theft |
| Local workstation | Integrity and availability | Malicious automation or data exfiltration |
| IMAP connection | TLS confidentiality and server authentication | Credential or message interception |
| MIME message and headers | Integrity and controlled use | Deceptive or unauthenticated mail |

## Actors and trust boundaries

### Actors

- **Authorized account owner:** Supplies credentials and approves sign-in.
- **Maintainer/operator:** Runs or modifies the package.
- **Third-party content/attachments:** Are not fetched or parsed by the current implementation, but sign-in pages and network responses are treated as untrusted.
- **Google Accounts and APIs:** Trusted identity and account providers, but network responses remain untrusted input.
- **Gmail IMAP service:** Trusted protocol peer only after TLS certificate and hostname validation.
- **Local malware or untrusted process:** Potential attacker with access to process memory, console, browser state, or local files.
- **Remote attacker:** Potentially controls network traffic or malicious package inputs.

### Trust boundaries

1. Browser automation crosses from the local process to Google's sign-in pages.
2. Credential prompts cross from the process to user-controlled terminal input.
3. Token exchange crosses the process/network boundary to Google-related services.
4. TLS-protected XOAUTH2 authentication crosses to Gmail IMAP.
5. User-provided message fields cross into MIME construction and the Gmail mailbox.
6. Browser DOM and cookie values cross from WebDriver into application memory.
7. Console output crosses from secret-bearing application state to terminal, shell history, recordings, or CI logs.

## Entry points

| Entry point | Input | Relevant controls |
| --- | --- | --- |
| `main()` / package CLI | Account email, password, 2FA response, message fields | Interactive terminal; no remote listener |
| `capture_login_via_uc()` | `email`, browser path, timeout, DOM/page state | Email may be pre-supplied; WebDriver queries Google DOM |
| `get_master_token()` | Email and OAuth cookie | `gpsoauth.exchange_token` exception handling |
| `get_scoped_token()` | Master token, service, application | Scoped Gmail/Drive token exchange |
| `resolve_gmail_token()` | Access token or master token | Prefers explicit access token |
| `imap_inject()` | Gmail address, token, mailbox, sender fields, HTML body | Required subject/body and sender/reply-to regex |
| `build_email_message()` | From name/email, reply-to, subject, HTML | Plain-text fallback and MIME alternative construction |

## STRIDE threat analysis

| ID | Threat | Category | Security impact | Likelihood | Impact | Priority |
| --- | --- | --- | --- | --- | --- | --- |
| T-01 | Credential or 2FA capture by a compromised workstation or fake sign-in UI | Spoofing / Information disclosure | Account takeover | Medium | Critical | P0 |
| T-02 | OAuth cookie, master token, or scoped tokens exposed in memory, process output, shell recording, or crash diagnostics | Information disclosure | Unauthorized mailbox or Drive access | Medium | Critical | P0 |
| T-03 | Console output reveals tokens to terminal logs or CI capture | Information disclosure | Credential replay | High | Critical | P0 |
| T-04 | Malicious dependency or modified package intercepts browser automation or token exchange | Tampering / Elevation of privilege | Full account compromise | Low | Critical | P0 |
| T-04a | Weak or missing dependency verification allows supply-chain substitution | Tampering | Arbitrary code execution and credential theft | Low | Critical | P0 |
| T-05 | Browser automation accepts a misleading Google page or an unintended challenge | Spoofing / Tampering | Credential disclosure | Medium | High | P1 |
| T-06 | Static Android ID, app signature, or master-token flow is abused outside authorized testing | Elevation of privilege | Account abuse and provider policy breach | Medium | High | P1 |
| T-07 | Hardcoded or overly broad Drive scope increases token value beyond actual need | Elevation of privilege | Unauthorized Drive access | Medium | High | P1 |
| T-08 | Network attacker interferes with token exchange or IMAP despite TLS misconfiguration | Tampering / Information disclosure | Token or message exposure | Low | Critical | P1 |
| T-09 | HTML or header inputs are used to create deceptive messages or display unsafe content | Tampering / Repudiation | Phishing, trust abuse, misleading results | Medium | High | P1 |
| T-10 | APPEND succeeds but verification fails or message is filed outside INBOX | Denial of service / Repudiation | Misreported success or evasion | Medium | Medium | P2 |
| T-11 | Exception text or server responses disclose account details or internal state | Information disclosure | Reduced account privacy | Medium | Medium | P2 |
| T-12 | No policy enforcement prevents repeated or bulk mailbox injection | Denial of service / Abuse | Inbox pollution and provider policy violation | Medium | High | P1 |
| T-13 | Local Chrome artifacts or browser cookies persist longer than intended | Information disclosure | Account-session reuse | Medium | High | P1 |
| T-14 | The automated browser disables sandbox or browser hardening (`no_sandbox=True`) | Elevation of privilege | Renderer escape can reach local process or secrets | Low | Critical | P0 |
| T-15 | Malicious URL or page script causes unintended Selenium selectors to submit credentials | Spoofing / Tampering | Password/2FA disclosure | Low | High | P1 |
| T-16 | Repository documentation presents the implementation as supported OAuth 2.0 despite its password and OAuth-cookie collection flow | Spoofing / Repudiation | Operators misunderstand provider approval and account-risk boundaries | High | High | P1 |

## Threat details and controls

### T-01/T-05: Credential and sign-in spoofing

**Existing behavior**

- The browser opens `https://accounts.google.com/EmbeddedSetup`.
- Password and 2FA values are read interactively and sent through Selenium into Google-controlled page elements.
- The implementation does not display a separate credential-capture UI.

**Gaps**

- Browser automation makes it difficult to guarantee which Google origin or page a user is viewing.
- The 2FA and password flows rely on DOM selectors and can misclassify unexpected challenge pages.
- Password entry is intentionally performed outside the official Google OAuth consent screen.

**Mitigations**

1. Enforce a hostname allowlist for sign-in navigation and challenge redirects.
2. Stop and require explicit confirmation for unexpected hosts or challenge types.
3. Document that credentials must be entered only in a recognized Google-hosted browser session.
4. Prefer Google's supported OAuth device or authorization-code flow over credential and cookie acquisition.

### T-02/T-03/T-13: Token and secret handling

**Existing behavior**

- Credentials are held in the `Credentials` dataclass and local variables.
- `__main__.py` prints the OAuth, master, Gmail, and Drive tokens.
- Browser cookies are read through WebDriver.

**Gaps**

- The summary exposes highly sensitive values to terminal history, screen capture, and CI logs.
- Credentials and tokens are not wiped after use.
- Browser state and cookies are not explicitly isolated or cleaned up.

**Mitigations**

1. Remove token printing and print only account identity and operation status.
2. Reduce token lifetime by using OAuth APIs and scoped short-lived credentials where possible.
3. Zero or overwrite in-memory secret variables as soon as they are no longer needed.
4. Use an isolated browser profile and delete it after the session.
5. Never write secrets to files, environment variables, or exception diagnostics.
6. Reject or mask secrets passed into logs and error-reporting systems.

### T-04/T-04a: Supply-chain and dependency abuse

**Existing behavior**

- The project uses `gpsoauth`, Selenium, and `undetected_chromedriver`.
- Dependencies are declared in `pyproject.toml` with minimum versions.

**Gaps**

- Dependencies are not pinned or cryptographically locked.
- There is no stated provenance, signing, or update policy.
- `undetected_chromedriver` introduces a browser automation and anti-detection dependency surface.

**Mitigations**

1. Add a lock file or reproducible dependency set for supported releases.
2. Generate hashes and verify them in CI and release artifacts.
3. Minimize dependencies and remove browser automation when the task can use supported OAuth APIs.
4. Pin a reviewed Chrome/WebDriver version and reject mismatched or downloaded binaries.
5. Scan dependencies and review source changes before updates.

### T-06/T-07: Token scope and privilege

**Existing behavior**

- Gmail and Drive use separate scoped tokens.
- `GMAIL_SERVICE` requests `https://mail.google.com/`, and `DRIVE_SERVICE` requests Drive access.
- The app requests a Gmail and a Drive token even if only one is used.

**Gaps**

- Mail access via `https://mail.google.com/` is broad.
- The current workflow obtains a Drive token even when no Drive operation is performed.
- Static application identifiers are embedded in the source.

**Mitigations**

1. Make Gmail and Drive token acquisition independent.
2. Do not acquire a Drive token unless a Drive operation is selected.
3. Document the Gmail scope and why IMAP append requires it.
4. Revoke credentials after testing and expose a clear account/logout control.
5. Move reusable application constants to explicit reviewed configuration rather than concealing them.

### T-08: Transport and endpoint compromise

**Existing behavior**

- IMAP uses `IMAP4_SSL` to `imap.gmail.com:993`.
- Requests are made through `gpsoauth` and browser networking.

**Gaps**

- IMAP host and port are overrideable API parameters, allowing a caller to point a secret-bearing function at an attacker-controlled server.
- Endpoint and certificate behavior should be explicitly constrained for credential-bearing operations.

**Mitigations**

1. Restrict production authentication to `imap.gmail.com:993`.
2. Permit test hosts only through an explicit opt-in.
3. Never log the XOAUTH2 SASL string or raw callback bytes.
4. Treat any DNS or TLS validation failure as fatal.

### T-09/T-12: Message abuse and deceptive delivery

**Existing behavior**

- Subject and body are required.
- Sender and Reply-To fields are validated as email-like strings.
- MIME messages can set arbitrary display sender names and HTML bodies.
- `X-Gmail-Labels: Inbox` and `APPEND` can place messages directly in the mailbox.

**Gaps**

- Validation does not prove sender identity or authorization.
- HTML can contain deceptive links or tracking content.
- There is no user confirmation, quota, audit trail, or bulk-rate limit.

**Mitigations**

1. Require an explicit test-mailbox or authorized-account confirmation before APPEND.
2. Clearly label generated messages and prevent production or third-party mailbox use.
3. Sanitize or warn about HTML that impersonates providers, payment pages, or real brands.
4. Add confirmation of sender, recipient, mailbox, and message subject before submission.
5. Add per-session and per-account append limits.
6. Log append attempts without body content or secrets.
7. Forbid deceptive use in code-level configuration or policy and preserve the repository's educational-use notice.

### T-10/T-11: Verification and information disclosure

**Existing behavior**

- The implementation attempts post-append verification with `SELECT` and `HEADER Message-ID` search.
- Server error text is returned to callers and can reach the console.
- Verification can fail with `verified=False` or `verified=None`.

**Gaps**

- The verification block currently runs after the `IMAP4_SSL` context exits, so the normal implementation may no longer have an active connection; `verified` may remain `None`.
- A missing Message-ID can mean spam filtering, delayed indexing, or different mailbox behavior.
- Raw server responses may expose account or infrastructure details.

**Mitigations**

1. Keep success tied to the server's APPEND status, not post-search heuristics.
2. Display verification uncertainty explicitly rather than as confirmed delivery.
3. Redact or structure server error text before logs or API output.
4. Retain a stable diagnostic code separate from provider-specific details.
5. Keep the IMAP session open through verification or open a new authenticated session before reporting `verified=True`.

### T-16: Documentation and authorization mismatch

**Existing behavior**

- The README describes Google-supported OAuth 2.0 and advises against password and master-token collection.
- The implementation prompts for the account password and 2FA code, reads an OAuth cookie, and exchanges that cookie for tokens.

**Gaps**

- Operators may reasonably infer that the implementation uses Google's approved authorization flow.
- Security and legal assumptions can be misread when documentation and implementation differ.

**Mitigations**

1. Replace the README authentication description with an explicit warning that this is a credential/cookie collection prototype.
2. Label unsupported or provider-sensitive behavior prominently.
3. State that the intended design should use Google's supported OAuth authorization flow.
4. Keep README security principles consistent with the actual implementation until the flow is redesigned.

### T-14: Automated browser hardening

**Existing behavior**

- `launch_browser()` enables `no_sandbox=True` and suppresses the welcome page.
- Browser window activation and occlusion settings are configured for automation reliability.

**Gaps**

- Disabling Chromium's sandbox is unsafe on an untrusted workstation.
- Chrome starts with DOM automation access to account secrets.

**Mitigations**

1. Remove `no_sandbox=True` outside explicitly approved Linux container/test environments.
2. Run browser automation as a separate low-privilege account or container.
3. Mount only required browser/profile state and prohibit access to unrelated credentials.
4. Avoid downloading or executing browser binaries from untrusted locations.

## Existing controls summary

| Control | Implementation |
| --- | --- |
| Authorized-account purpose | README and legal/disclaimer documentation |
| TLS IMAP | `imaplib.IMAP4_SSL` |
| Sender/reply-to validation | `validate_details()` and `EMAIL_RE` |
| Required subject and body | `validate_details()` |
| Explicit scoped Gmail and Drive exchanges | `GMAIL_SERVICE`, `DRIVE_SERVICE`, `get_scoped_token()` |
| Input-safe email regex | `EMAIL_RE` |
| MIME plain-text fallback | `build_email_message()` |
| Exception handling | Token exchange and IMAP operations return controlled failures |
| Post-append verification attempt | `SELECT` and `HEADER Message-ID` search, with implementation/testing caveats |
| Timeout on browser login | `COOKIE_TIMEOUT_S` and `timeout_s` |

## Priority remediation plan

| Priority | Action | Acceptance test |
| --- | --- | --- |
| P0 | Remove OAuth, master, Gmail, and Drive token printing | CLI output contains no secret values in success and failure paths |
| P0 | Replace credential/cookie collection with a supported OAuth authorization flow where feasible | Unit tests verify no password or 2FA prompt is required and no account cookie is read |
| P0 | Remove or strictly isolate Chrome sandbox disabling | Automated browser is sandboxed in normal execution; container/test bypass requires explicit flag |
| P0 | Add dependency lock and hash verification | Clean CI install reproduces the tested dependency set |
| P1 | Enforce Gmail-only host and test-host opt-in | Default `imap.gmail.com:993` is non-overridable in credential-bearing production calls |
| P1 | Make Drive token acquisition optional | A Gmail-only operation does not call `perform_oauth` for Drive |
| P1 | Add isolated browser profile and cleanup | Browser profile is deleted after success, timeout, and failure |
| P1 | Add explicit authorized target confirmation and append limits | APPEND is blocked until target and policy checks pass |
| P1 | Add secret-safe error handling | Tests confirm token values and SASL strings never appear in return values or logs |
| P1 | Align README with the actual authentication implementation | Documentation clearly warns about password/cookie collection and no longer describes it as supported OAuth 2.0 |
| P2 | Add structured verification and stable diagnostic codes | Delivery status distinguishes APPEND success, search uncertainty, and provider failure |

## Residual risk

After mitigations, residual risks include:

- User-approved Google sign-in activity may still be abused if the operator's local workstation is compromised.
- Provider-side anti-abuse, account, and policy controls remain outside the package's control.
- An authorized mailbox operator may misuse the injection feature even if controls are present.
- Browser, Google, and third-party library vulnerabilities cannot be eliminated by application-level code.
- Email forgery and spoofing behavior will remain subject to recipient and provider trust decisions.

## Testing and monitoring recommendations

1. Unit-test secret-bearing functions to ensure no token, password, or XOAUTH2 string is logged or returned unexpectedly.
2. Unit-test that unexpected sign-in hosts or redirects are rejected.
3. Unit-test sender validation and MIME header construction.
4. Verify that Gmail-only runs do not request Drive tokens.
5. Verify that browser cleanup runs on success, timeout, and exceptions.
6. Add static secret scanning and dependency scanning to CI.
7. Monitor provider authentication failures, repeated APPEND failures, and unusual mailbox activity.
8. Treat live `tests/test.py` execution as authorized, isolated, and manually reviewed rather than an automated CI test.

## Assumptions

- The package is run only by an operator who has authorization for the selected account and mailbox.
- Google and Gmail provide valid certificates and enforce their own account and anti-abuse controls.
- The local terminal and workstation are initially trusted.
- Source, dependencies, and built artifacts are controlled by the maintainer.

## Review triggers

Re-run this threat model review when:

- OAuth, browser sign-in, or 2FA behavior changes.
- Credential, master token, or scoped-token handling changes.
- Gmail or Drive scopes change.
- IMAP endpoint or mailbox behavior changes.
- Token or message output is introduced to logs or new API surfaces.
- A dependency with browser or account access is upgraded.

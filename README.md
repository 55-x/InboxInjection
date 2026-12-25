# InboxInjection

**Educational Use Only | Gmail API | OAuth2 | Email Security Research**

## Overview

This project is an educational cybersecurity and email-security research package designed to explore Gmail authentication, Google API authorisation, token management and email integrity.

The package investigates how Google's authentication mechanisms work, how authorised applications obtain access to Gmail and Google Drive resources, and how email authenticity can be evaluated.

It is intended for controlled testing, security research and educational environments.

## Features

### 1. Gmail Account Authentication

The package explores Gmail account authentication using Google's supported authorisation mechanisms.

Users can provide an account email address and initiate an authorised authentication flow.

Authentication is handled through Google's supported OAuth 2.0 process.

**Note:** A Gmail password, 2FA code or master token should never be collected or treated as interchangeable authentication credentials. Applications should use Google's official authorisation process.

### 2. OAuth2 Token Management

The package demonstrates how authorised Google credentials can provide access to different Google services.

Depending on the granted permissions, this may include:

- Gmail API access.
- Google Drive API access.
- Access-token management.
- Refresh-token handling.
- Permission and scope management.

Access is restricted to the permissions explicitly granted by the account owner.

### 3. Gmail Inbox Access

The package explores authorised Gmail API functionality, including:

- Retrieving inbox messages.
- Reading email metadata.
- Viewing message headers.
- Accessing message content where authorised.
- Searching messages.
- Reviewing attachments.
- Managing email labels.

All account access must be explicitly authorised by the account owner.

### 4. Email Integrity & Spoofing Research

The project includes research into email authenticity, message integrity and email spoofing techniques.

This functionality is intended to demonstrate how forged messages can be created and how email systems identify, process and distinguish between genuine and unauthenticated messages.

Testing should take place using isolated test mailboxes or controlled mail infrastructure.

The package must not be used to inject deceptive messages into third-party accounts or bypass Gmail's security controls.

### 5. Google API Integration

The project explores integration with Google's APIs and associated authentication infrastructure.

Potential integrations include:

- Gmail API.
- Google Drive API.
- Google OAuth 2.0.
- Google API credential management.

## Technology

The project may utilise:

| Technology | Purpose |
|---|---|
| Python | Core application |
| Gmail API | Authorised Gmail access |
| Google Drive API | Authorised Drive access |
| OAuth 2.0 | Account authorisation |
| Google API Client | API communication |
| JSON | Configuration and data handling |

## Security & Privacy

This package interacts with potentially sensitive account information.

The following security principles apply:

- Never store account passwords in plaintext.
- Never expose OAuth access or refresh tokens.
- Never request or collect users' 2FA codes outside Google's official authentication flow.
- Use the minimum API permissions necessary.
- Protect credentials using secure storage.
- Revoke credentials when access is no longer required.
- Only access accounts with explicit authorisation.

## Legal Notice

This software is provided strictly for educational, research and authorised cybersecurity testing purposes.

Unauthorised account access, credential theft, deceptive email distribution and misuse of Google services are prohibited.

Users are responsible for ensuring their activities comply with applicable legislation and Google's terms and policies.

See [DISCLAIMER.md](DISCLAIMER.md) for the full legal disclaimer.

## Disclaimer

This project is not affiliated with, endorsed by or officially associated with Google or Gmail.

Google, Gmail and Google Drive are trademarks of Google LLC.

## Licence

See [LICENSE](LICENSE) for licensing and redistribution conditions.

---

**Educational Use Only.**

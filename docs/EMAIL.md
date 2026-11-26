# Email & SMTP Delivery Architecture: MicroInsight

## 1. Overview
MicroInsight dispatches transactional emails (account verification, password reset, organization invitations) and critical alert notifications (incident alerts, escalations, resolutions) via asynchronous SMTP.

In local development and test environments, SMTP traffic is captured by **Mailpit** (SMTP port `1025`, HTTP API / UI port `8025`). In deployed production and staging environments, emails are dispatched through authenticated TLS relays (such as Amazon SES, SendGrid, or Google Workspace SMTP).

---

## 2. Mailpit Local Test Environment
- **SMTP Port**: `1025` (unauthenticated, plain TCP or optional STARTTLS)
- **Web UI & REST API**: `http://localhost:8025`
  - Messages endpoint: `GET http://localhost:8025/api/v1/messages`
  - Message detail: `GET http://localhost:8025/api/v1/message/{id}`
  - Delete all messages: `DELETE http://localhost:8025/api/v1/messages`

### Configuration
```env
SMTP_HOST=mailpit
SMTP_PORT=1025
SMTP_USER=
SMTP_PASSWORD=
SMTP_USE_TLS=false
SMTP_FROM=alerts@microinsight.io
```

---

## 3. Production Sending-Domain Setup & Email Authentication

To ensure high deliverability and prevent spoofing or phishing, all production emails must adhere to modern email authentication standards: **SPF**, **DKIM**, and **DMARC**.

### 3.1 SPF (Sender Policy Framework)
SPF allows receiving mail transfer agents (MTAs) to verify that incoming emails from `microinsight.io` originate from IP addresses authorized by the domain administrators.

- **DNS Record Type**: `TXT`
- **Host**: `@` (or `microinsight.io`)
- **Value**:
  ```text
  v=spf1 include:_spf.google.com include:amazonses.com ~all
  ```
- **Policy Notes**:
  - `~all` (SoftFail) is recommended during initial rollout and transition periods.
  - `-all` (Fail / Hard Reject) should be enforced once all authorized sending sources are fully enumerated.
  - Ensure the record does not exceed the standard 10 DNS lookup limit.

### 3.2 DKIM (DomainKeys Identified Mail)
DKIM provides cryptographic authenticity and tamper-proofing by signing the email headers and body with a private RSA key. The receiving MTA fetches the public key from DNS to verify the digital signature (`DKIM-Signature` header).

- **Key Length**: 2048-bit RSA key.
- **Canonicalization**: `relaxed/simple` or `relaxed/relaxed`.
- **Selector Example**: `s1` or `k1`
- **DNS Record Type**: `CNAME` or `TXT`
- **Host**: `s1._domainkey.microinsight.io`
- **Value**:
  ```text
  v=DKIM1; k=rsa; p=MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA...
  ```
- **Rotation**: DKIM keys should be rotated semi-annually or annually using dual-selector transitions (`s1` and `s2`) without downtime.

### 3.3 DMARC (Domain-based Message Authentication, Reporting, and Conformance)
DMARC ties SPF and DKIM together, dictating the policy receiving servers should apply when authentication fails, and generating aggregate forensic reports.

- **DNS Record Type**: `TXT`
- **Host**: `_dmarc.microinsight.io`
- **Recommended Phased Deployment**:
  1. **Monitoring Phase (`p=none`)**:
     ```text
     v=DMARC1; p=none; rua=mailto:dmarc-reports@microinsight.io; ruf=mailto:dmarc-forensics@microinsight.io; fo=1; pct=100
     ```
  2. **Quarantine Phase (`p=quarantine`)**:
     ```text
     v=DMARC1; p=quarantine; rua=mailto:dmarc-reports@microinsight.io; pct=100; adkim=r; aspf=r
     ```
  3. **Strict Enforcement Phase (`p=reject`)**:
     ```text
     v=DMARC1; p=reject; rua=mailto:dmarc-reports@microinsight.io; pct=100; adkim=s; aspf=s
     ```
- **Parameters**:
  - `p=reject`: Unauthenticated emails claiming to be from `microinsight.io` are dropped.
  - `sp=reject`: Strict rejection applied to all subdomains.
  - `rua`: Mailbox destination for daily XML aggregate feedback reports.
  - `ruf`: Mailbox destination for real-time forensic failure alerts.
  - `adkim=s`, `aspf=s`: Strict domain alignment between the "From" header and the SPF/DKIM domains.

### 3.4 BIMI (Brand Indicators for Message Identification)
- Optional extension to DMARC: Displays the verified MicroInsight company logo alongside incoming emails in supporting clients (Apple Mail, Gmail). Requires `p=quarantine` or `p=reject` with 100% enforcement and a Verified Mark Certificate (VMC).

---

## 4. Header Injection & CRLF Prevention
In `backend/app/notifications/email.py`:
- Recipient email addresses and subjects are strictly sanitized.
- Any presence of newline characters (`\r` or `\n`), comma, or semicolon in unquoted address fields raises a validation error immediately before message assembly.
- Custom email templates use standard MIME multipart structuring (`text/plain` fallback with rich `text/html`).

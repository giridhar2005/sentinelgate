# Security Policy

## Supported Versions

We provide active security patches and vulnerability remediation for the latest releases of SentinelGate:

| Version | Supported          |
| ------- | ------------------ |
| 0.1.x   | :white_check_mark: |
| < 0.1.0 | :x:                |

---

## Reporting a Vulnerability

We take the security of SentinelGate and its users seriously. If you discover a security vulnerability, please report it privately:

1. **Email Disclosure**: Email the maintainer directly at `ggirebathini@gmail.com` with the subject line `[SECURITY] SentinelGate Vulnerability Report`.
2. **Details to Include**:
   - Detailed description of the vulnerability.
   - Steps to reproduce or proof-of-concept payload (e.g. prompt injection evasion or SSRF attack).
   - Affected components (`agent_guard`, `streaming_redactor`, `circuit_breaker`, etc.).
   - Potential impact and any suggested mitigations.
3. **Response Window**: You will receive an initial response within 48 hours acknowledging the report.
4. **Resolution**: We will provide updates on the investigation and coordinate a release and advisory before public disclosure.

Please do **not** file public GitHub issues for security vulnerabilities.

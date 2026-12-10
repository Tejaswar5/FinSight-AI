# Release notes

## Unreleased — FinSight AI Enterprise 3.1.0 maintenance

- Reject negative optional revenue values during financial dataset validation, consistent with the documented import rules.
- Aggregate period data chronologically before conventional forecasts and chronological holdout evaluation.
- Add regression coverage for OTP delivery failure, expiry, attempt limits, resend invalidation, and the Gmail STARTTLS flow using mocked SMTP.
- Upgrade GitHub Actions references to Node 24-compatible major versions to address runner deprecation warnings.

This maintenance work is not release-qualified until Gmail AUTH and delivery to an accessible mailbox succeed. No credentials or real OTPs are recorded here.

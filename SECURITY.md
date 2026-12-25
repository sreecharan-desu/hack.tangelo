# Security Policy

## Supported versions

| Version | Supported |
| ------- | --------- |
| 0.1.x   | Yes       |

## Reporting a vulnerability

Please don't open a public issue for security problems. Report them privately with
[GitHub's private vulnerability reporting](https://github.com/sreecharan-desu/hack.tangelo/security/advisories/new).

Include the Tangelo version or commit, steps to reproduce against a local instance, and the impact you see. Use fictional `@example.com` accounts and a local Postgres/Redis setup. Do not include production credentials, tokens, or real employee records.

You should get a reply within a week, and we'll keep you posted while a fix is prepared.

## Scope

Tangelo is an HR API: authentication, role checks, employee records, leave, documents, and related admin routes. Of particular interest are issues where a caller can:

- authenticate or refresh a session without valid credentials
- read or change another person's employee, leave, compensation, or document data
- bypass role or permission checks
- upload or fetch stored files they should not reach
- trigger login lockout, password reset, or internal routes in a way the API does not intend

Out of scope: reports that require production credentials, social engineering, or denial of service against a hosted deployment you do not operate.

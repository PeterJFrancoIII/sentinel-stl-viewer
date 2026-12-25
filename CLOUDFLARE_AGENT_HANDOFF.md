# Cloudflare Agent Handoff

**Status: Completed & Verified — 2026-12-24**

The Cloudflare agent supplied durable user API token
`sentinel-stl-viewer-pages-deploy` with no expiration. It has account-scoped
`Cloudflare Pages: Edit` and `Account Settings: Read` permissions. The token was
stored as the GitHub Actions `CLOUDFLARE_API_TOKEN` secret on
`2026-12-24T23:57:33Z`; its value was not committed or disclosed.

Deployment run https://github.com/PeterJFrancoIII/sentinel-stl-viewer/actions/runs/51672724769
attempt 3 succeeded, including staging, Cloudflare deployment, and HTTP
verification. Independent verification on 2026-12-25 confirmed HTTP `200`,
`measureToggle`, `metricsBox`, `x-content-type-options: nosniff`, and
`x-robots-tag: index, follow` on the production site.

The handoff below remains the reference for future credential or deployment
changes.

Give this document to the AI agent that manages Cloudflare permissions. It has
permission to perform only the Cloudflare and GitHub Actions tasks listed below.

## Current state

- Repository: `PeterJFrancoIII/sentinel-stl-viewer`
- Cloudflare account ID: `01281ee8963a5e80fd55a2bed9a1dcec` (not a secret)
- Pages project: `sentinel-stl-viewer`
- Production URL: https://sentinel-stl-viewer.pages.dev/
- Deployment workflow: `.github/workflows/deploy.yml`
- Viewer release commit: `a650100`
- Current GitHub Actions run `51672724769`, attempt 2: **succeeded**
- Current `CLOUDFLARE_API_TOKEN`: a refreshed Wrangler OAuth credential that
  expires on **2026-12-24 at 23:51:27 UTC**. It is not a durable API token.

## Required Cloudflare permissions

Create a **user API token** with the longest available expiration and these
minimum permissions:

| Resource | Permission |
| --- | --- |
| Account → Cloudflare Pages | Edit |
| Account → Account Settings | Read |

Restrict the token to account `01281ee8963a5e80fd55a2bed9a1dcec`. The token must
be able to read and update Pages deployments for the existing project
`sentinel-stl-viewer`; do not create a new Pages project.

The previous OAuth credential could deploy through Wrangler but could not list
or create API tokens through `GET /user/tokens` or `POST /user/tokens`
(Cloudflare error `9109`). The user must create the durable token in the
Cloudflare dashboard or provide another authorized way to create it.

## GitHub Actions updates

Use the repository's existing GitHub authentication to update the repository
secret:

- Secret name: `CLOUDFLARE_API_TOKEN`
- Secret value: the new durable Cloudflare API token
- Do not commit or print the token value.
- Leave `CLOUDFLARE_ACCOUNT_ID` set to `01281ee8963a5e80fd55a2bed9a1dcec`.

GitHub encrypts repository secrets using the repository's Actions public key.
If an API client is used, encrypt the token with libsodium sealed-box encryption;
plain base64 encoding alone is not sufficient.

## Completion and verification

After updating the secret:

1. Rerun GitHub Actions run `51672724769`.
2. Confirm the `Deploy to Cloudflare Pages` workflow finishes successfully,
   including its HTTP verification step.
3. Confirm https://sentinel-stl-viewer.pages.dev/ returns HTTP `200` and still
   contains the `measureToggle` and `metricsBox` controls.
4. Confirm the response includes `x-content-type-options: nosniff` and
   `x-robots-tag: index, follow`.
5. Report the workflow run URL, deployment result, and token expiration date.
   Do not report the token value.

If any step fails, stop and report the failing command, HTTP status, and
Cloudflare/GitHub error. Do not change application code or create another Pages
project to work around a permissions problem.

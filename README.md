# LOOQME | Meta Ads → Google Sheets

Daily ad-level Meta reporting for LOOQME Hub, GetBuzz, Reports and THINK.

**Meta account:** `act_112735379517842`  
**Google Sheet:** https://docs.google.com/spreadsheets/d/1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos/edit  
**From:** 2026-11-01  
**Schedule:** Every day at 09:00 Europe/Kyiv, GitHub Actions.

### Setup (no secrets in code!)

Open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `META_ACCESS_TOKEN` — Meta System User access token, with `ads_read`, ideally Never expiry.
- `GOOGLE_SHEET_ID` — `1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos`.

**No `GOOGLE_CREDENTIALS_JSON` required.** The new Google Cloud LOOQME project disallows service-account keys by policy. GitHub OIDC + Workload Identity Federation (WIF) is used instead.

Under **Settings → Secrets and variables → Actions → Variables**, configure:
- `GCP_WORKLOAD_IDENTITY_PROVIDER` = `projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github-looqme/providers/looqme`
- `GCP_SERVICE_ACCOUNT_EMAIL` = the `looqme-bot@PROJECT_ID.iam.gserviceaccount.com` email from Google Cloud Service Accounts.

These two values are identifiers, not credentials.

In Google Cloud project **LOOQME Dashboard**:
1. Enable IAM, IAM Service Account Credentials, Security Token Service, and Google Sheets APIs.
2. Create Workload Identity Pool `github-looqme`, OIDC provider `looqme` with issuer `https://token.actions.githubusercontent.com`.
3. Attribute mapping: `google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.repository_id=assertion.repository_id,attribute.ref=assertion.ref`.
4. Provider attribute condition: `assertion.repository_id == "1480579078" && assertion.ref == "refs/heads/main"` (this grants trust only to the LOOQME GitHub repository and branch).
5. Grant `roles/iam.workloadIdentityUser` on the `looqme-bot` service account to the provider pool's repository principal set. Example:
   `principalSet://iam.googleapis.com/projects/PROJECT_NUMBER/locations/global/workloadIdentityPools/github-looqme/attribute.repository/olehodukalets456-cpu/LOOQME`.
6. Share the dashboard Sheet with `looqme-bot`'s `client_email` as **Editor**.
7. Complete GitHub Variables and run the workflow manually to test. The action uses short-lived credentials, no persistent JSON key.

You need rights to administer Workload Identity Pools and IAM bindings in the LOOQME project; don't weaken the key-creation organization policy.

Never paste tokens or other credentials into repository files, Sheets or chat.

Optional **Repository Variables**: `META_API_VERSION=v27.0`, `META_EXPECTED_CURRENCY=USD`. Optional action mappings for custom conversions: `META_TRIAL_ACTION_TYPES`, `META_REGISTRATION_ACTION_TYPES`, `META_QUALIFIED_ACTION_TYPES` as comma-separated action_type IDs.

Then go to **Actions → LOOQME Meta Ads daily sync → Run workflow**. If valid, the next runs are automatic.

### What it updates

- `raw_meta`: daily historical rows keyed by date + ad ID, with 35-day incremental attribution refresh.
- `Креативи` plus independent `Креативи · LOOQME Hub`, `Креативи · GetBuzz`, `Креативи · Reports`, `Креативи · THINK`.
- Campaign breakdowns on each direction tab. Funnel steps and conversions on direction tabs are spreadsheet formulas.

Priority classification: THINK → GetBuzz → Reports → LOOQME Hub; all unrecognized campaigns remain `Unmapped` in raw data. Never silently discard them.

GetBuzz stages require actual Meta-attributed `CompleteRegistration` and `StartTrial`. No event in Meta means no measured trial, even if website trials happened. `instagram_profile_follow` is requested as an Insights metric; unavailable counts remain blank, not 0. These are Meta-attributed results, not de-duplicated CRM leads.

A Meta System User token with Never expiration avoids the 60-day user token rotation, but can be revoked. Check failed workflow runs in Actions. `Google Ads` integration follows in a later phase.

Adapted from the existing UTactic implementation.

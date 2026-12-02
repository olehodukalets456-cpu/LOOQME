# LOOQME | Meta Ads → Google Sheets

Daily ad-level Meta reporting for LOOQME Hub, GetBuzz, Reports and THINK.

**Meta account:** `act_112735379517842`  
**Google Sheet:** https://docs.google.com/spreadsheets/d/1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos/edit  
**From:** 2026-11-01  
**Schedule:** Every day at 09:00 Europe/Kyiv, GitHub Actions.

### Setup — service-account JSON for LOOQME only

Open **Settings → Secrets and variables → Actions → New repository secret**:

- `META_ACCESS_TOKEN` — Meta System User access token, `ads_read`.
- `GOOGLE_CREDENTIALS_JSON` — full JSON file of the dedicated `looqme-bot` service account, pasted into GitHub Secrets only.
- `GOOGLE_SHEET_ID` — `1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos`.

**Do not use `utactic-bot` or modify its keys.** LOOQME is its own Google Cloud project with a dedicated `looqme-bot`.

In Google Cloud project **LOOQME Dashboard**:
1. Enable Google Sheets API.
2. In **Organization Policies**, check **legacy** `iam.disableServiceAccountKeyCreation` (not `iam.managed.disableServiceAccountKeyCreation`). If enforced, request an authorized exception scoped to LOOQME project. The managed constraint on its own showing "Not enforced" is insufficient.
3. Create a JSON key under **Service Accounts → looqme-bot → Keys → Add Key → Create new key → JSON**. Download once. Treat it as a private credential.
4. After key creation, **restore the key-creation policy to its prior protective setting**.
5. Share the Google Sheet with the service account's `client_email` as **Editor**; grant no unnecessary Google Cloud project roles.
6. Paste the JSON into `GOOGLE_CREDENTIALS_JSON` secret, then delete unneeded local copies and avoid placing keys in repository or chat.

No Workload Identity Pool or GitHub OIDC variables are needed for this JSON workflow.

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

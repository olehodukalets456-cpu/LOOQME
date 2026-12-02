# LOOQME | Meta Ads → Google Sheets

Daily ad-level Meta reporting for LOOQME Hub, GetBuzz, Reports and THINK.

**Meta account:** `act_112735379517842`  
**Google Sheet:** https://docs.google.com/spreadsheets/d/1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos/edit  
**From:** 2026-11-01  
**Schedule:** Every day at 09:00 Europe/Kyiv, GitHub Actions.

### Setup (no secrets in code!)

Open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `META_ACCESS_TOKEN` — Meta System User access token, with `ads_read`, ideally Never expiry.
- `GOOGLE_CREDENTIALS_JSON` — Google service account JSON (the entire JSON).
- `GOOGLE_SHEET_ID` — `1MGgE2w-Sodol1GirnHGdUOVPrptDX2KTZf_4N2xtZos`.

Share this Google Sheet with the service account's `client_email` as Editor. Do not paste any secrets into repository files or chat.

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

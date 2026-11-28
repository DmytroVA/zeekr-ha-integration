# Zeekr Cloud — Home Assistant integration

Unofficial Home Assistant integration for **China-market Zeekr vehicles** (Zeekr 001
tested) that use the `zeekrlife.com` cloud (phone number + SMS login, `+86`).
Domain `zeekr_cloud`. Version 2.x is a rewrite from scratch on top of a client library
reverse-engineered from the official app; it **replaces** the old `zeekr` 1.9.x
integration of this repository (kept in git history, tag `v1.9.1`) — no entity or
`unique_id` migration.

> Unofficial project, not affiliated with Zeekr/Geely. It uses the private API of the
> official app, which can change at any time. Control commands act on a real car.

## Status

| Part | State |
|---|---|
| Login (SMS / token transfer / reauth), polling, device, diagnostics, research recording | ✅ 2.0.0 (I1) |
| Read entities (battery, charging, V2L, doors, windows, tyres, location…) | ✅ (I2) |
| Controls (climate, seats, locks, windows, sentry, charging, V2L) | planned (I3) |
| Car charge schedule | planned (I5) |


## Install (HACS)

1. HACS → ⋮ → **Custom repositories** → this repository, category **Integration**.
2. Install **Zeekr Cloud**, restart Home Assistant.
3. **Settings → Devices & services → Add integration → Zeekr Cloud**, then one of:
   - **Log in with an SMS code** — phone number of the Zeekr account (11 digits, country
     code `+86` by default), then the SMS code. ⚠ The Zeekr app on the phone will ask you
     to log in once more (the account has one gateway session slot); logging in again on
     the phone does not log Home Assistant out.
   - **Transfer existing tokens** — paste an `account.json` of the `zeekr-cloud` client
     (no SMS, no phone logout). Stop the other client first: the cloud gives one token
     per account, two clients cannot share it.

4. **Vehicles** (if the account has several) — choose which to add. One entry covers the
   whole account: all its cars share one cloud session (the cloud gives one token per
   account, so a second login for another car would log the first one out).
5. **Name** of each car — suggested: its nickname from the Zeekr app, else the model
   (`Zeekr 001`, `Zeekr X`, `Zeekr 009`, `Zeekr 007`, `Zeekr 7X` by series code; unknown
   → `Zeekr`; two cars with the same name get the plate appended). Home Assistant builds
   entity IDs from it once (`sensor.zeekr_001_…`); renaming the device later does not
   change them.

If the session ends (refresh failed, or another client of the same API logged in with
SMS), Home Assistant asks to **re-authenticate** with the same two options.

## Entities (read)

One device per car; `unique_id` = `<VIN>_<key>`, names are translated (en/uk). Entities
stay available with the last value while the car sleeps. Full list with sources:
[`docs/ENTITIES.uk.md`](docs/ENTITIES.uk.md).

| Group | Enabled by default | Disabled by default |
|---|---|---|
| Battery & charging | battery, range, charging state, cable, charging, current, voltage, power, time to full, charge lid, cold battery | charging speed, scheduled charging, DC charger voltage/current |
| V2L | V2L delivering, voltage, current, power, time to discharge limit | |
| Body | doors ×4, trunk, trunk lock, hood, windows open | door locks ×4, window positions ×4, parking brake, low/high beam |
| Cabin | interior temperature, PM2.5 | |
| Driving & state | awake, usage mode, gear, speed, odometer, Trip B, average consumption, last update, location | Trip A |
| Maintenance | tyre pressure ×4, tyre warning, distance/days to service | tyre temperature ×4 |
| Raw codes (diagnostic) | | 15 codes whose meaning is not known yet (`carMode`, `stateOfCharge`, `powerMode`…) |

Notes: battery and range keep the previous value when the car sends `0` (as the app
does) and are restored after a restart; "windows open" ignores the frameless-glass
drop while a door is open; the location updates only while `posCanBeTrusted` is true.

## Polling

| What | When |
|---|---|
| Status document v2 | every 60 s while the car is awake, 5 min while it sleeps (reads never wake the car) |
| Quick charging status (`qrvs`) | with each status read, only when a charge cable or V2L adapter is connected |
| Charge / V2L discharge limits | every 15 min |
| Car charge schedule | every 30 min (read only) |
| Access token | checked once a day, refreshed when < 1 day is left; 401 → refresh + retry |

"Awake" = `temStatus.powerMode ≠ 1` and the last upload is younger than 5 min. A failing
cloud keeps the last data; the integration becomes unavailable only after 3+ failed
cycles and more than 10 minutes without data.

## Options

**Vehicles** — add or remove cars of the account and rename them. The list is read
from the cloud when possible (else the stored one). A removed car loses its device and
entities; a new name changes the device name but not existing entity IDs. The entry
reloads after a change.

**Research mode** — **Off / Record (default) / Record + raw services.** Recording writes every cloud reply
to `/config/zeekr_cloud/captures/<VIN>/YYYYMMDD.jsonl` (one folder per car) in the line format of the
`zeekr-cloud` recorder (`meta`, `sample`, `mark`, `error`, `auth`, `stop`); finished days
are gzipped, files older than 180 days are deleted. The files contain the VIN and
coordinates — they stay on the Home Assistant host.

Service `zeekr_cloud.mark` (`text`) adds an event mark to the recording of every car.
Raw services (`api_get`, `raw_command`) — planned (I6).

## Diagnostics

Download diagnostics from the device page: last status document, limits, polling and
token state. Phone number, tokens, VIN, plate and coordinates are redacted.

## Development

The client library lives in `custom_components/zeekr_cloud/api/` (vendored from the
private research repository — do not edit it here, see `api/VENDORED.md`).
Dependencies are only what Home Assistant ships (`aiohttp`, `cryptography`).

```sh
python3.13 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

Entity catalogue (Ukrainian): [`docs/ENTITIES.uk.md`](docs/ENTITIES.uk.md).

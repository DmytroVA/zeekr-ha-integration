# Zeekr Cloud — Home Assistant integration

Unofficial Home Assistant integration for **China-market Zeekr vehicles** (Zeekr 001
tested) that use the `zeekrlife.com` cloud (phone number + SMS login, `+86`).
Domain `zeekr_cloud`, built on a client library reverse-engineered from the official
app. An older `zeekr` integration (1.x) is not supported and has no migration path:
remove it before installing this one.

> **Disclaimer.** Unofficial project, not affiliated with, endorsed or supported by
> Zeekr or Geely. It talks to the private API of the official app, which can change or
> be blocked at any time, and using it may be against the Zeekr terms of service.
> Control commands act on a **real car** (locks, windows, climate, charging, horn).
> Provided "as is", without warranty of any kind (MIT license, see [`LICENSE`](LICENSE)); you use it at your
> own risk and are responsible for what your Home Assistant does with your car and
> account. Your phone number, tokens and car data stay in your Home Assistant — the
> integration talks only to the Zeekr/Geely cloud.

## Status

| Part | State |
|---|---|
| Login (SMS / token transfer / reauth), polling, device, diagnostics, research recording | ✅ 2.0.0 (I1) |
| Read entities (battery, charging, V2L, doors, windows, tyres, location…) | ✅ (I2) |
| Controls (climate, seats, locks, windows, sentry, charging, V2L) | ✅ code (I3); live check — I4 |
| Car charge schedule (2 windows, start/end, «to the limit») | ✅ code (I5); live check in progress |


## Install (HACS)

1. HACS → ⋮ → **Custom repositories** → this repository, category **Integration**.
2. Install **Zeekr Cloud**, restart Home Assistant.
3. **Settings → Devices & services → Add integration → Zeekr Cloud**, then one of:
   - **Log in with an SMS code** — phone number of the Zeekr account (11 digits, country
     code `+86` by default), then the SMS code. ⚠ The Zeekr app on the phone will ask you
     to log in once more (the account has one gateway session slot); logging in again on
     the phone does not log Home Assistant out.
   - **Transfer existing tokens (advanced)** — paste a JSON with the account tokens
     (`{"tokens": {"access_token": …, "refresh_token": …}, "device": {…}, "vehicles":
     [{"vin": …}]}`) taken from another client of this API — no SMS, no phone logout.
     Stop that client first: the cloud gives one token per account, two clients cannot
     share it. If unsure, use the SMS login.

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
| Driving & state | awake, usage mode, gear, speed, odometer, Trip A (screen «Trip», manual reset), Trip B (screen «After parking»), distance since charging (computed from the odometer at unplugging), average consumption (driving consumption of «After parking»), last update, location | |
| Maintenance | tyre pressure ×4, tyre warning, distance/days to service | tyre temperature ×4 |
| Raw codes (diagnostic) | | 15 codes whose meaning is not known yet (`carMode`, `stateOfCharge`, `powerMode`…) |

Notes: battery and range keep the previous value when the car sends `0` (as the app
does) and are restored after a restart; "windows open" ignores the frameless-glass
drop while a door is open; the location updates only while `posCanBeTrusted` is true.

## Controls

> ⚠ Every control sends a **real command to the car** (climate, locks, windows, horn…).

| Entity | Command | What the car does |
|---|---|---|
| button «Rapid warm-up» / «Rapid cool-down» | `ZAF RW` / `RC`, 15 min | cabin heats / cools at maximum for 15 min |
| switch «Climate» | `ZAF AC` + temperature + duration / `AC=false` | A/C runs with the settings below, then stops by itself / stops (also rapid modes); state — `preClimateActive`, set temperature — attribute |
| number «Climate temperature» (16–28 °C), select «Climate and heaters duration» (5–30 min) | — | **settings only**, stored in HA; while the climate runs, a new temperature is sent (`ZAF AC`) |
| select «Seat heating» ×4, «Seat ventilation» ×2 (off/1/2/3) | `ZAF SH.<pos>` / `SV.<pos>` + level + duration / `=false` | seat heats / ventilates / stops |
| switch «Steering wheel heating», «Windscreen defrost» | `ZAF SW` (level 3) / `ZAF DF` (level 2, 15 min) | wheel heats / windscreen defrost |
| lock «Locks» | `RDU start door=all` / `RDL stop door=all` | unlocks all doors **and the trunk** (the car relocks if nothing is opened) / locks |
| button «Unlock driver's door» ⏸ | `RDU start door=front-left` | depends on the car setting (with "all doors" — all) |
| button «Unlock trunk» | `RDU start target=trunk` | trunk lock only, the lid does not lift |
| cover «Windows» | `RWS start` / `stop target=window` | all 4 windows fully down / up (no positions) |
| button «Windows: ventilation» | `RWS start target=ventilate` | all 4 windows down to a gap (8 %) |
| button «Flash lights» / «Lights and horn» | `RHL light-flash` / `horn-light-flash` | lights flash / and a **loud** horn |
| switch «Sentry mode» | `RSM start/stop rsm=6` | sentry cameras on / off |
| switch «Battery preconditioning» | `ZAN start/stop` | traction battery preconditioning |
| switch «Charging» (only with a cable) | `RCS start rcs.restart=1` / `stop rcs.terminate=1` | starts / stops charging, the cable stays |
| number «Charge limit» (50–100 %) | `RCS start soc=<%×10> rcs.setting=1` | the car charges up to this level |
| switch «V2L» ⏸ (only with the adapter) | `RCS start rcs.restart=2` / `stop rcs.terminate=2` | 220 V output on / off |
| number «V2L discharge limit» ⏸ (disabled) | `RCS start soc=<%×10> rcs.setting=2` | V2L stops at this level |

| switch «Charge schedule 1/2», «Charge schedule: to the limit»; time «… start/end» ×4 ⏸ | `setBookingCharge` `ZAZ` — the **whole** schedule in one request (last read + changes; changes within 1.5 s go together) | the car charges only inside the enabled windows (⚠ with an Eveus/OCPP schedule too — only in their overlap) |

⏸ — format from the app, not verified on the car yet.

**How commands run.** One command at a time per car (the car rejects a second one while
running the first) — calls return at once, the integration queues them. Climate, seat,
wheel and defrost changes arriving within 1.5 s go to the car as **one** `ZAF` request
(so a script "climate + driver seat + wheel" is one command with one verdict). The
verdict is polled every 2 s up to 60 s (windows 45 s): *done*, *rejected by the car* or
*no answer*. After *done* the entity shows the requested state until the car uploads
the change (≈ 21 s, at most 90 s); the status is read again at +25 s and +45 s. Every
command goes to the logbook, the event `zeekr_cloud_command` (`vin`, `service`,
`label`, `result`, `detail`, `seconds`) and the research recording.

**Services.** `zeekr_cloud.refresh` (`device_id` optional) — read the status now (does
not wake the car). `zeekr_cloud.climate_start` — climate with temperature, duration,
seat levels, wheel and defrost in the call itself, sent as one `ZAF`; `device_id` may
be omitted with one car.

Not done on purpose: no `climate` thermostat entity, no cabin ventilation `CV`, sunshade,
`PAI`, `RPP` (the car/cloud refuses), no hood/flaps, wake-up, geofences, digital key, OTA.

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

**Research mode** — **Off (default) / Record / Record + raw services.** Useful only for debugging or researching the API. Recording writes every cloud reply
to `/config/zeekr_cloud/captures/<VIN>/YYYYMMDD.jsonl` (one folder per car; line types
`meta`, `sample`, `mark`, `error`, `auth`, `stop`); finished days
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

## License

[MIT](LICENSE). Zeekr and Geely are trademarks of their owners; this project is not
affiliated with them.

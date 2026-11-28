# Сутності Zeekr Cloud у Home Assistant

Інтеграція `zeekr_cloud` 2.x (нова, з нуля; стара `zeekr` 1.9.x — тег `v1.9.1`). Повний перелік
запланованих сутностей і керування — специфікація R8 (`docs/integration-spec.md` у приватному
репозиторії досліджень); цей каталог наповнюється разом із кодом.

## Стан

| Версія | Що є |
|---|---|
| 2.0.0 (I1) | лише **пристрій** — сутностей ще немає |
| I2 ✅ | сутності читання (батарея, зарядка, V2L, кузов, клімат, рух, шини, ТО, сирі коди) — нижче |
| I3 ✅ код | керування 1–22 (клімат, сидіння, кермо, скло, замки, вікна, фари, вартовий, батарея, зарядка, V2L) — нижче; перевірка наживо — I4 |
| I5 | розклад зарядки авто |

## Пристрій

Один запис інтеграції = **акаунт** (токен один на акаунт), у ньому — вибрані авто, **пристрій на кожен VIN**:
виробник Zeekr, модель — за кодом серії (`DC1E` → Zeekr 001, `BX1E` → X, `EF1E` → 009, `CS1E` → 007, `CX1E` → 7X;
невідомий → без моделі), ID моделі — `appModelCode` (`DC1E-A2`), ПЗ — `displayOSVersion`, серійний номер — VIN
(дані з `vehicle-list` під час налаштування). **Назву** кожного авто вибирають під час налаштування; пропонується
`nickName` із застосунку, інакше модель (невідома — «Zeekr»); однакові назви доповнюються номером. З назви HA один
раз утворює `entity_id` (`sensor.zeekr_001_battery`); пізніше перейменування пристрою їх не змінює. Reauth назв не
питає. **Параметри → Авто** — додати / прибрати / перейменувати авто (список — з `vehicle-list`, якщо хмара його
віддає, інакше збережений); у прибраного зникають пристрій і сутності, запис перезавантажується.

## Сутності читання (I2)

`entity_id` — від назви пристрою й англійської назви (`sensor.zeekr_001_battery`). Позначки: **У** — увімкнена
за замовчуванням, **В** — вимкнена, **Д** — діагностика. Поля — з документа статусу v2
(`status/latest`), секція скорочено: EV = `electricVehicleStatus`, кузов = `drivingSafetyStatus`,
клімат = `climateStatus`, ТО = `additionalMaintenanceStatus`. Позиції: `fl` перед. ліве (`Driver`),
`fr` перед. праве (`Passenger`), `rl` задн. ліве (`DriverRear`), `rr` задн. праве (`PassengerRear`).

### Батарея й зарядка

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `sensor.…_battery` | Заряд батареї | EV `chargeLevel` | %; `0`/порожнє — лишається попереднє (як у застосунку), відновлюється після перезапуску | У |
| `sensor.…_range` | Запас ходу | EV `distanceToEmptyOnBatteryOnly` | км; `0` — лишається попереднє | У |
| `sensor.…_charging_state` | Стан зарядки | EV `statusOfChargerConnection`, `dcDcConnectStatus`, `chargerState` | див. «Стан зарядки» нижче; атрибути — сирі коди | У |
| `binary_sensor.…_charge_cable` | Кабель зарядки | роз'єм AC ≠ 0 і не V2L (`5`/`7`), або DC ≠ 0 | `plug` | У |
| `binary_sensor.…_charging` | Заряджається | `chargerState` ∈ {2, 15, 16, 24, 28} | `battery_charging` | У |
| `sensor.…_charging_current` / `_voltage` | Струм / напруга зарядки | EV `chargeIAct` / `chargeUAct` | А / В | У |
| `sensor.…_charging_power` | Потужність зарядки | `qrvs.chargePower` | кВт; без кабелю — 0 (`qrvs` не читається) | У |
| `sensor.…_charging_speed` | Швидкість зарядки | `qrvs.chargeSpeed` | км пробігу за годину | В |
| `sensor.…_time_to_full` | До повного заряду | EV `timeToFullyCharged` | хв; ≥ 2046 → невідомо | У |
| `binary_sensor.…_charge_port_lid` | Лючок зарядки | EV `chargeLidDcAcStatus == 1` | `opening` | У |
| `binary_sensor.…_scheduled_charging` | Зарядка за розкладом | EV `chargeSts` ∈ {1, 2, 4}; атрибути — вікна `getBookingCharge` | ✅ 2026-11-28: вікно увімкнено → `chargeSts` 3 → 1 | У |
| `sensor.…_cold_battery` | Холодна батарея | EV `hvTempLevel` | `normal` / `slightly_cold` 1 / `cold` 2 / `very_cold` 3 | У |
| `sensor.…_dc_charger_voltage` / `_current` | Напруга / струм DC-станції | EV `dcChargePileUAct` / `IAct` | В / А; DC не перевірено | В |

**Стан зарядки** (`charging_state`): `disconnected` не під'єднано (обидва роз'єми 0 — `chargerState` ігнорується, як у
застосунку) · `waiting_station` кабель є, станція струму не дає · `charging` заряджається · `stopped_station`
зупинено станцією (`chargerState 3`) · `stopped_car` зупинено з авто/застосунку (`25`) · `finished` завершено (ліміт,
`4`/`26`) · `scheduled` чекає розкладу (`chargerState 6`, або `chargeSts` 1/2/4 при простої з кабелем — `6` приходить на ~3 хв пізніше) · `battery_conditioning` термопідготовка (`5`) · `v2l_active` V2L віддає ·
`v2l_no_output` V2L увімкнено, напруги немає · `v2l_finished` V2L зупинено · `error` помилка зарядки/V2L/роз'єму.

### V2L

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `binary_sensor.…_v2l_delivering` | V2L віддає | `chargerState == 8` або `disChargeConnectStatus == 7` | `power` | У |
| `sensor.…_v2l_voltage` / `_current` | Напруга / струм V2L | EV `disChargeUAct` / `disChargeIAct` | В / А, раз на 60 с | У |
| `sensor.…_v2l_power` | Потужність V2L | U × I | Вт | У |
| `sensor.…_v2l_time_to_discharge_limit` | V2L до ліміту розряду | EV `timeToTargetDisCharged` | хв; 2046/2047 → невідомо | У |

### Кузов, замки, вікна

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `binary_sensor.…_door_<поз>` ×4 | Двері … | кузов `doorOpenStatus*` == 1 | `door` | У |
| `binary_sensor.…_trunk` | Багажник | кузов `trunkOpenStatus == 1` | `opening` | У |
| `binary_sensor.…_trunk_lock` | Замок багажника | кузов `trunkLockStatus == 0` | `lock` (увімк. = відімкнено) | У |
| `binary_sensor.…_hood` | Капот | кузов `engineHoodOpenStatus` ∈ {1, 3} | `opening` | У |
| `binary_sensor.…_windows_open` | Вікна відчинені | будь-яке `winPos* > 0` за зачинених дверей | `window`; поки двері відчинені — лишається попередній стан (опуск безрамкового скла) | У |
| `binary_sensor.…_door_lock_<поз>` ×4 | Замок дверей … | кузов `doorLockStatus*` == 0 | `lock` (увімк. = відімкнено) | В |
| `sensor.…_window_<поз>` ×4 | Вікно … | клімат `winPos*` | %; атрибут `frameless_drop` — 8/12/52 при відчинених дверях | В |
| `binary_sensor.…_parking_brake` | Ручник | кузов `electricParkBrakeStatus == 1` | | В |
| `binary_sensor.…_low_beam` / `_high_beam` | Ближнє / дальнє світло | `runningStatus.loBeam` / `hiBeam` == 1 | `light` | В |

### Салон

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `sensor.…_interior_temperature` | Температура в салоні | клімат `interiorTemp` | °C; атрибути `updated`, `stale` (старше 10 хв) | У |
| `sensor.…_interior_pm2_5` | PM2.5 у салоні | `pollutionStatus.interiorPM25` | мкг/м³ | У |

### Рух і стан авто

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `binary_sensor.…_awake` | Авто не спить | `temStatus.powerMode ≠ 1` і вивантаження молодше 5 хв | атрибут `power_mode` | У |
| `sensor.…_usage_mode` | Режим | `basic.usageMode` | `asleep` 0 / `awake` 1 / `occupied` 2 / `ready` 13 / інше — сирий код; атрибут `code` | У |
| `sensor.…_gear` | Передача | `gearAutoStatus` | `p` / `r` / `n` / `d` | У |
| `sensor.…_speed` | Швидкість | `basic.speed` | км/год | У |
| `sensor.…_odometer` | Одометр | ТО `odometer` | км | У |
| `sensor.…_trip_b` | Пробіг — після паркування | `runningStatus.tripMeter2` | км; = вкладка «Після паркування» на екрані авто, скидається, коли авто вмикають після стоянки довшої за ~3–5 год (у хмарі — з першим вивантаженням після ввімкнення) | У |
| `sensor.…_trip_a` | Пробіг — проміжна поїздка | `runningStatus.tripMeter1` | км; = вкладка «Проміжна поїздка», скидається вручну на екрані | У |
| `sensor.…_distance_since_charging` | Пробіг — після заряджання | рахує інтеграція: одометр − одометр у момент, коли витягли кабель | км; ≈ вкладка «Після заряджання» (окремого поля хмара не дає; на екрані вона скидається з початком зарядки); точка відліку — атрибут `odometer_at_charge`, зберігається між перезапусками; до першого підключення кабелю — невідомо | У |
| `sensor.…_average_consumption` | Витрата в русі (після паркування) | EV `averPowerConsumption` | кВт·год/100 км — **витрата в русі** за вкладкою «Після паркування» (= «Витрата в русі» / пробіг; звірено 2026-11-28: 19,8 / 75,6 = 26,2). Загальної витрати (зі стоянкою) і витрат інших вкладок хмара не дає | У |
| `sensor.…_last_update` | Оновлено | `updateTime` | час вивантаження авто | У, Д |
| `device_tracker.…_location` | Розташування | `basic.position` | GPS; оновлюється лише при `posCanBeTrusted = true` (інакше — остання довірена); атрибути `pos_trusted`, `mars_coordinates` | У |

### Обслуговування

| Сутність | Назва | Джерело | Стан | |
|---|---|---|---|---|
| `sensor.…_tyre_pressure_<поз>` ×4 | Тиск шини … | ТО `tyreStatus*` | кПа | У |
| `sensor.…_tyre_temperature_<поз>` ×4 | Температура шини … | ТО `tyreTemp*` | °C | В |
| `binary_sensor.…_tyre_warning` | Попередження шин | будь-яке `tyrePreWarning*` / `tyreTempWarning*` ≠ 0 | `problem`; по колесах — атрибути | У |
| `sensor.…_distance_to_service` / `_days_to_service` | До ТО (км / дні) | ТО `distanceToService` / `daysToService` | км / дні | У |

### Сирі коди (В, Д)

Значення не зрозуміле (застосунок їх не трактує) — сенсор показує код як є: `carMode`, `engineStatus`,
`climateStatus.activeStatus`, `stateOfCharge`, `chargeSts`, `dcChargeSts`, `hvBatteryHTMStatus`,
`hvBatteryOptimizeFlag`, `brakeFluidLevelStatus`, `engineCoolantLevelStatus`, `washerFluidLevelStatus`,
`interiorPM25Level`, `powerMode`, `fragActive`, `storageBoxStatus` (`id:status`). `entity_id` — `sensor.…_code_<поле>`.

**Не показуємо:** `avgSpeed` (сміття), `hwl`/`trunIndrLe/Ri` (мить вивантаження), `dkamModel`, `isPluggedIn`
(завжди `false`), `chargeLidAcStatus` (у 001 не змінюється), `curtainPos` (шторки немає), `currentTemperature`
(буде атрибутом клімату в I3). Ліміт заряду й розряду — `number` у I3.

## Керування (I3)

⚠ Кожна сутність нижче шле **реальну команду в авто**. ✅ — перевірено наживо (R7f/R7g), ⏸ — формат із застосунку,
наживо не перевірено (→ R7g / I4). Номер — рядок специфікації.

| # | Сутність | Назва | Команда | Що відбувається з авто | Стан |
|---|---|---|---|---|---|
| 1 ✅ | `button.…_rapid_warm_up` | Швидкий обігрів | `ZAF RW=true`, `RW.duration 15` | салон гріється на максимумі 15 хв | — |
| 2 ✅ | `button.…_rapid_cool_down` | Швидке охолодження | `ZAF RC=true`, `RC.duration 15` | салон охолоджується 15 хв | — |
| 3 ✅ | `switch.…_climate` | Клімат | `ZAF AC=true`, `AC.temp`, `AC.duration` / `AC=false` | кондиціонер на температуру й тривалість з налаштувань (далі вимикається сам) / вимикається | `preClimateActive`; атрибут `target_temperature` = `currentTemperature` |
| 4 ✅ | `number.…_climate_temperature` | Температура клімату (16–28, крок 0,5) | поки клімат вимкнено — **нічого**; працює — `ZAF AC=true` з новою | налаштування запуску / зміна заданої температури | зберігається в HA |
| 5 | `select.…_climate_and_heaters_duration` | Тривалість клімату й підігрівів (5/10/15/20/30 хв) | нічого — `.duration` для 3, 6–8 | нічого | зберігається в HA |
| 6 ✅ | `select.…_seat_heating_<driver/passenger/rear_left/rear_right>` | Підігрів сидіння … (вимк./1/2/3) | `ZAF SH.11/19/21/29` + `.level` + `.duration` / `=false` | сидіння гріється / вимикається | `drvHeatLv`… (`0`, `7` = вимк.) |
| 7 ✅ | `select.…_seat_ventilation_<driver/passenger>` | Вентиляція сидіння … | `ZAF SV.11/19` + `.level` + `.duration` / `=false` | обдув сидіння / вимикається | `drvVentDetail`, `passVentDetail` |
| 8 ✅ | `switch.…_steering_wheel_heating` | Підігрів керма | `ZAF SW=true`, `SW.level "3"`, `.duration` / `SW=false` | кермо гріється / вимикається | `steerWhlHeatingSts == 1` |
| 9 ✅ | `switch.…_windscreen_defrost` | Обдув лобового скла | `ZAF DF=true`, `DF.level "2"`, `DF.duration 15` / `DF=false` | обдув і обігрів скла / вимикається | `defrost` |
| 10 ✅ | `lock.…_locks` | Замки | `RDU start door=all` / `RDL stop door=all` | відмикаються всі двері **і багажник** (авто замкне саме, якщо не відчинити) / усе замикається | `centralLockingStatus` (`0` = відімкнено) |
| 11 ⏸ | `button.…_unlock_driver_s_door` | Відімкнути двері водія | `RDU start door=front-left` | з налаштуванням авто «лише двері водія» — лише вони; з «усі двері» — усі | — |
| 12 ✅ | `button.…_unlock_trunk` | Відімкнути багажник | `RDU start target=trunk` | лише замок багажника, кришка не піднімається | — |
| 13 ✅ | `cover.…_windows` | Вікна | `RWS start target=window` / `RWS stop target=window` | усі 4 вікна вниз повністю / вгору; позицій немає (⏸ `pos` не перевірено) | закрито = усі `winPos` 0; атрибути `position_<поз>` |
| 14 ✅ | `button.…_windows_ventilation` | Вікна — провітрювання | `RWS start target=ventilate` | усі 4 вікна на щілину (8 %); закрити — «Вікна» → закрити | — |
| 15 ✅ | `button.…_flash_lights` | Блимнути фарами | `RHL rhl=light-flash` | фари блимають | — |
| 16 ✅ | `button.…_lights_and_horn` | Фари й сигнал | `RHL rhl=horn-light-flash` | фари блимають і **гучно** сигналить | — |
| 17 ✅ | `switch.…_sentry_mode` | Вартовий режим | `RSM start/stop rsm=6` | камери й охорона вартового вмик./вимик. | `vstdModeStatus` 1–4 |
| 18 ✅ | `switch.…_battery_preconditioning` | Підігрів батареї | `ZAN start` / `ZAN stop` (без `setting`) | термопідготовка тягової батареї | `hvBatteryPreHeatingActive` |
| 19 ✅ | `switch.…_charging` | Зарядка | `RCS start rcs.restart=1` / `RCS stop rcs.terminate=1` | під'єднане авто починає / зупиняє зарядку (кабель лишається) | «Заряджається»; **недоступна без кабелю** |
| 20 ✅ | `number.…_charge_limit` | Ліміт заряду (50–100 %, крок 1) | `RCS start soc=<%×10> rcs.setting=1 altCurrent=1` | авто заряджатиметься до цього рівня | `getLatestSoc` / 10; після команди — перечитується |
| 21 ⏸ | `switch.…_v2l` | V2L | `RCS start rcs.restart=2` / `RCS stop rcs.terminate=2` | віддача 220 В через адаптер вмик./вимик. | «V2L віддає»; **недоступна без адаптера** (роз'єм `5`/`7`) |
| 22 ⏸ | `number.…_v2l_discharge_limit` | Ліміт розряду V2L (20–90 %) — **вимкнена** | `RCS start soc=<%×10> rcs.setting=2 altCurrent=1` | V2L зупиниться на цьому рівні | `getLatestDischargeSoc` / 10 (`0` = не задано) |

| 23 ✅ | `switch.…_charge_schedule_1` / `_2` | Розклад зарядки 1 / 2 | `setBookingCharge` `ZAZ`, `settings[i].sts` 1 / 0 | авто заряджатиметься / не заряджатиметься в цьому вікні | `getBookingCharge` (раз на 30 хв; після команди — одразу); атрибути `start`, `end` |
| 24 ✅ | `time.…_charge_schedule_<1/2>_<start/end>` | Розклад 1 / 2 — початок / кінець | `ZAZ`, `startTime` / `endTime` (`HH:mm:ss`) | змінюється вікно. **Авто застосовує розклад за китайським часом (UTC+8)** — сутність показує й приймає час у часовому поясі HA і переводить (23:00 Київ взимку = 05:00 в авто) | у перемикачі — атрибути `start`/`end` (HA) і `start_car_utc8`/`end_car_utc8` |
| 25 ⏸ | `switch.…_charge_schedule_to_the_limit` | Розклад — до ліміту | `ZAZ`, `priorityToSoc` | старт за розкладом, кінець — за лімітом заряду | |

`ZAZ` перезаписує **весь** розклад: запит збирається в момент виконання з останнього прочитаного (або щойно прийнятого
авто) розкладу плюс зміни; зміни протягом 1,5 с (початок + кінець + увімкнути) — одним запитом. ⚠ Якщо розклад авто й
розклад Eveus/OCPP увімкнені обидва, зарядка йде лише в перетині — для `eveus-ocpp` розклад авто має бути вимкнений.

Ліміт розряду: у застосунку 5.0.8 діалогу для нього **немає** (`setDischargeSoc` ніхто не викликає) — діапазон
20–90 % вибрано нами; сутність вимкнена за замовчуванням до перевірки наживо.

### Як виконується команда

1. **Черга на авто:** одна команда за раз (другу під час першої авто відхиляє). Виклик повертається одразу.
2. **Зони `ZAF` разом:** клімат, швидкий обігрів/охолодження, сидіння, кермо, обдув, що прийшли протягом **1,5 с**,
   ідуть в авто **одним** `ZAF` — одна команда, один вердикт для всіх сутностей. Інші служби (`RDU`, `ZAN`, `RCS`…) —
   по черзі.
3. `POST` → `sessionId` (`code ≠ 000000` — помилка з кодом, напр. `046111`); `queryProcessResult` раз на 2 с до 60 с
   (вікна — 45 с): `1` виконано, `2` «авто відхилило» (причини хмара не дає), нічого — «немає відповіді».
4. Після «виконано» сутність показує **бажаний стан** до вивантаження, у якому поле змінилось (≈ 21 с), але не довше
   90 с; при помилці — одразу стан авто. Статус перечитується через 25 і 45 с.
5. Кожна команда — рядок у журналі HA (logbook), подія `zeekr_cloud_command` (`vin`, `service`, `command`, `label`,
   `result` = `done`/`rejected`/`no_answer`/`error`, `detail`, `seconds`) і рядок `command` у записі дослідження.

**Чого не робимо:** термостата (`climate`) і імітації стану; провітрювання салону `CV`, шторки, `PAI`, `RPP` (авто/хмара
відмовляє); `ZAT`, капот і лючки, пробудження, відео вартового, геозони, цифровий ключ, OTA, план поїздки.

## Сервіси

| Сервіс | Що | |
|---|---|---|
| `zeekr_cloud.refresh` | позачергово прочитати статус (`device_id` — необов'язково, порожньо — усі авто); авто не будить | |
| `zeekr_cloud.climate_start` | **реальна команда:** клімат (`temperature`, `duration`) + `seat_heat_<driver/passenger/rear_left/rear_right>`, `seat_vent_<driver/passenger>` (0–3), `steering_wheel_heat`, `defrost` — **одним `ZAF`**; параметри лише з виклику (без них — налаштування-сутності) | `device_id` можна не вказувати, якщо авто одне |
| `zeekr_cloud.mark` | мітка події (`text`) у запис дослідження кожного авто (`/config/zeekr_cloud/captures/<VIN>/`) | помилка, якщо запис вимкнено в параметрах |

## Правила для сутностей

- `unique_id` = `<VIN>_<ключ>`; назви — переклади `uk`/`en`.
- Поки авто спить, сутності доступні з останнім значенням; `unavailable` — лише коли хмара не
  відповідає > 10 хв (3+ невдалих циклів поспіль).
- Сенсори з незрозумілим значенням (сирі коди) — вимкнені за замовчуванням, діагностика.

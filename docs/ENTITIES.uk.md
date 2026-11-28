# Сутності Zeekr Cloud у Home Assistant

Інтеграція `zeekr_cloud` 2.x (нова, з нуля; стара `zeekr` 1.9.x — тег `v1.9.1`). Повний перелік
запланованих сутностей і керування — специфікація R8 (`docs/integration-spec.md` у приватному
репозиторії досліджень); цей каталог наповнюється разом із кодом.

## Стан

| Версія | Що є |
|---|---|
| 2.0.0 (I1) | лише **пристрій** — сутностей ще немає |
| I2 ✅ | сутності читання (батарея, зарядка, V2L, кузов, клімат, рух, шини, ТО, сирі коди) — нижче |
| I3 | керування 1–22 (клімат, сидіння, кермо, скло, замки, вікна, фари, вартовий, батарея, зарядка, V2L) |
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
| `binary_sensor.…_scheduled_charging` | Зарядка за розкладом | EV `chargeSts` ∈ {1, 2, 4}; атрибути — вікна `getBookingCharge` | не перевірено наживо | В |
| `sensor.…_cold_battery` | Холодна батарея | EV `hvTempLevel` | `normal` / `slightly_cold` 1 / `cold` 2 / `very_cold` 3 | У |
| `sensor.…_dc_charger_voltage` / `_current` | Напруга / струм DC-станції | EV `dcChargePileUAct` / `IAct` | В / А; DC не перевірено | В |

**Стан зарядки** (`charging_state`): `disconnected` не під'єднано (обидва роз'єми 0 — `chargerState` ігнорується, як у
застосунку) · `waiting_station` кабель є, станція струму не дає · `charging` заряджається · `stopped_station`
зупинено станцією (`chargerState 3`) · `stopped_car` зупинено з авто/застосунку (`25`) · `finished` завершено (ліміт,
`4`/`26`) · `scheduled` чекає розкладу (`6`) · `battery_conditioning` термопідготовка (`5`) · `v2l_active` V2L віддає ·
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
| `sensor.…_trip_b` / `_trip_a` | Trip B / Trip A | `runningStatus.tripMeter2` / `tripMeter1` | км | У / В |
| `sensor.…_average_consumption` | Середня витрата | EV `averPowerConsumption` | кВт·год/100 км (за Trip B) | У |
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

## Сервіси

| Сервіс | Що | |
|---|---|---|
| `zeekr_cloud.mark` | мітка події (`text`) у запис дослідження кожного авто (`/config/zeekr_cloud/captures/<VIN>/`) | помилка, якщо запис вимкнено в параметрах |

## Правила для сутностей

- `unique_id` = `<VIN>_<ключ>`; назви — переклади `uk`/`en`.
- Поки авто спить, сутності доступні з останнім значенням; `unavailable` — лише коли хмара не
  відповідає > 10 хв (3+ невдалих циклів поспіль).
- Сенсори з незрозумілим значенням (сирі коди) — вимкнені за замовчуванням, діагностика.

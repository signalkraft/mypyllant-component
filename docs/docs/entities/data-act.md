---
description: Sensors and statistics from Vaillant's EU Data Act portal
weight: 10
---

# EU Data Act Data

Under the EU Data Act, Vaillant provides the raw data of your devices on the
[EU Data Act portal](https://www.eu-data-act.vaillant-group.com), the same data as "Download your product raw data" in
the app. mypyllant-component can download this data with your myVAILLANT login and turn it into sensors and long-term
statistics.

!!! warning "Experimental, EU only, one day delay"

    The portal isn't an official API and may change or disappear. It's only available in EU countries.
    It only provides the **previous day's** data, so every value on this page is at least a day old.

    Older days can't be downloaded, so history starts on the day you enable the sensors and grows by one day per
    download. A day that isn't downloaded is lost, except for its energy, which the lifetime meters add to the first
    hour after the gap.

## What's in the Data

The export contains data that the myVAILLANT API doesn't provide:

* **Lifetime energy meters** per device, energy type and operation mode, as shown on the device's display
  (updated hourly, in steps of 1 kWh)
* **eBUS readings** of the heat generator every 5-10 minutes: compressor frequency, air inlet temperature, precise
  flow and return temperature, pump PWM, water pressure, compressor/pump/fan on/off, status codes and fault lists
* Compressor operating hours and whether grid load control (§14a EnWG) limited the system

## Enabling

In the integration's options ([Settings :material-arrow-right: Devices & services :material-arrow-right: myVAILLANT](https://my.home-assistant.io/redirect/integration/?domain=mypyllant)
:material-arrow-right: Configure):

| Option                                    | Default        | Description                                                                                                  |
|-------------------------------------------|----------------|--------------------------------------------------------------------------------------------------------------|
| Enable EU Data Act sensors                | off            | Adds the sensors and statistics below. The first export is downloaded right away                             |
| Download the EU Data Act export once per day | off         | Downloads the previous day's export between 09:00 and 10:00, the portal often times out at night              |
| Source of energy sensors                  | myVAILLANT API | `EU Data Act (previous day)` fills the existing energy sensors from the export instead of the myVAILLANT API |

Without the daily download, the data only updates when you call
[mypyllant.data_act_export](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.data_act_export).

### Custom Schedule

There's deliberately no interval setting: the export only changes once per day. If you want a different time, leave
the daily download off and call the service from your own automation:

```yaml
alias: Download myVAILLANT EU Data Act export
triggers:
  - trigger: time
    at: "07:15:00"
actions:
  - action: mypyllant.data_act_export
    data: {}
mode: single
```

The service updates the sensors and statistics like the daily download does. Calling it more than once per day
only downloads the same data again.

## Sensors

These sensors are added to the existing devices (names depend on your home and devices). An export can
span two days, "daily" values cover its last 24 hours, up to the `data_end` attribute.

| Entity                                                         | Unit | Notes                                                                       |
|----------------------------------------------------------------|------|-----------------------------------------------------------------------------|
| Home EU Data Act Export                                        |      | End of the newest export's data, to see how old the values are             |
| Home Daily Heating Energy Efficiency                           |      | Generated heat divided by consumed electrical energy                        |
| Home Daily Domestic Hot Water Energy Efficiency                |      |                                                                             |
| Home Daily Grid Load Limitation                                |      | Binary sensor, on if grid load control limited the system that day          |
| Home Device 1 aroTHERM plus Consumed Electrical Energy Heating Total | kWh  | Lifetime meter, one per energy type and operation mode                      |
| Home Device 1 aroTHERM plus Heat Generated Heating Total       | kWh  | Derived from consumed electrical and earned environment energy              |
| Home Device 1 aroTHERM plus Daily Compressor Runtime           | h    | `status_minutes` attribute: minutes per status code                         |
| Home Device 1 aroTHERM plus Daily Compressor Runtime Heating   | h    |                                                                             |
| Home Device 1 aroTHERM plus Daily Compressor Runtime Domestic Hot Water | h    |                                                                             |
| Home Device 1 aroTHERM plus Daily Compressor Starts            |      | Lower bound, cycles shorter than ~5 minutes are missed                      |
| Home Device 1 aroTHERM plus Daily Mean Compressor Frequency    | Hz   | While running, Hz is the same as rps                                        |
| Home Device 1 aroTHERM plus Daily Max Compressor Frequency     | Hz   |                                                                             |
| Home Device 1 aroTHERM plus Daily Mean Air Inlet Temperature   | °C   | `min` and `max` attributes                                                  |
| Home Device 1 aroTHERM plus Daily Min Water Pressure           | bar  |                                                                             |
| Home Device 1 aroTHERM plus Compressor Operating Hours         | h    |                                                                             |
| Home Device 1 aroTHERM plus Daily Faults                       |      | Number of fault codes, `fault_codes` attribute                              |

Lifetime meters have no state class on purpose: their own statistics would count a whole day of energy at the time of
the download. Use the statistics below for the [energy dashboard](https://my.home-assistant.io/redirect/config_energy/).

## Statistics

eBUS readings are imported as hourly long-term statistics (mean, min, max) with their original timestamps, named
`... (EU Data Act)`, for example `Home Device 1 aroTHERM plus Compressor Frequency (EU Data Act)`. They aren't entities:
show them with a [Statistics graph card](https://www.home-assistant.io/dashboards/statistics-graph/) and search for
"EU Data Act".

## Energy Source

With **Source of energy sensors** set to `EU Data Act (previous day)`, the existing energy sensors (i.e.
`Home Device 1 aroTHERM plus Consumed Electrical Energy Heating`) keep their entity IDs but get their values from the
export:

* Their `... (hourly)` statistics, which are the ones to use in the energy dashboard, are written with the export's
  hourly meter readings, so the energy shows up in the right hours one day later
* The sensor's state is the total of the export's last 24 hours instead of today's total
* No myVAILLANT API requests are needed for energy data, which avoids "quota exceeded" errors
* If no export is available yet, the myVAILLANT API is used

Energy is counted in steps of 1 kWh, like on the device's display. The previous day's export is the baseline for the
first hour of a day. If days are missing, their energy is added to the first hour after the gap.

## Stored Exports

Exports are stored in `<config>/mypyllant/euda-data-<date>.json` (about 20 MB each). The newest seven are kept for
debugging, older ones are deleted. When you report an issue, you can include data of your own system with
[mypyllant.generate_test_data](../services.md#exporting-data).

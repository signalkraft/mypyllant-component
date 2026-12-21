---
description: Home Assistant services to control your myVAILLANT devices
hide:
  - navigation
  - toc
weight: 30
---

# Services

There are custom services for almost every functionality of the myVAILLANT app:

|                                                                             Name                                                                              |                                                                       Description                                                                       |    Target    |                   Fields                    |
| :------------------------------------------------------------------------------------------------------------------------------------------------------------ | :------------------------------------------------------------------------------------------------------------------------------------------------------ | :----------- | :------------------------------------------ |
| [Set quick veto](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_quick_veto)                                              | Sets quick veto temperature with optional duration                                                                                                      | climate      | Temperature, Duration                       |
| [Set manual mode setpoint](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_manual_mode_setpoint)                          | Sets temperature for manual mode                                                                                                                        | climate      | Temperature, Type                           |
| [Cancel quick veto](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.cancel_quick_veto)                                        | Cancels quick veto temperature and returns to normal schedule / manual setpoint                                                                         | climate      |                                             |
| [Set holiday](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_holiday)                                                    | Set holiday / away mode with start / end or duration                                                                                                    | climate      | Start Date, End Date, Duration, Setpoint    |
| [Cancel Holiday](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.cancel_holiday)                                              | Cancel holiday / away mode                                                                                                                              | climate      |                                             |
| [Set Cooling for Days](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_cooling_for_days)                                  | Enables manual cooling between start and end dates                                                                                                      | climate      | Start Date, End Date, Duration              |
| [Cancel Cooling for Days](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.cancel_cooling_for_days)                            | Cancel manual cooling                                                                                                                                   | climate      |                                             |
| [Sets Ventilation Boost](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_ventilation_boost)                               | Disables heating / cooling for 30min for a quick ventilation boost                                                                                      | climate      |                                             |
| [Cancel Ventilation Boost](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.cancel_ventilation_boost)                          | Cancels Ventilation Boost early                                                                                                                         | climate      |                                             |
| [Set Time Program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_time_program)                                          | Updates the time program for a zone or room                                                                                                             | climate      | Type, Time Program                          |
| [Set Zone Time Program (deprecated)](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_zone_time_program)                   | Deprecated, use "Set Time Program" instead                                                                                                              | climate      | Type, Time Program                          |
| [Set Zone Operating mode](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_zone_operating_mode)                            | Same as setting HVAC mode, but allows setting heating or cooling                                                                                        | climate      | Operating Mode, Operating Type              |
| [Set Water Heater Time Program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_dhw_time_program)                         | Updates the time program for a water heater                                                                                                             | water_heater | Time Program                                |
| [Set Water Heater Circulation Time Program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_dhw_circulation_time_program) | Updates the time program for the circulation pump of a water heater                                                                                     | water_heater | Time Program                                |
| [Set scf Schedule (iQconnect)](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.scf_set_schedule)                              | Writes a complete weekly time program to an scf/iQconnect schedule sensor (zone heating, DHW charging, or circulation pump)                             | sensor       | Schedule                                    |
| [Export Data](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.export)                                                         | Exports data from the mypyllant library                                                                                                                 |              | Data, Data Resolution, Start Date, End Date |
| [Generate Test Data](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.generate_test_data)                                      | Generates test data for the mypyllant library and returns it as YAML                                                                                    |              |                                             |
| [Export Yearly Energy Reports](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.report)                                        | Exports energy reports in CSV format per year                                                                                                           |              | Year                                        |
| [Export EU Data Act Data](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.data_act_export)                                    | Downloads the previous day's raw device data from Vaillant's EU Data Act portal into the mypyllant folder of your configuration (experimental, EU only) |              | Include Records                             |

Additionally, there are home assistant's built in services for climate controls, water heaters, and switches.

Search for "myvaillant" in [Developer tools :material-arrow-right: Actions](https://my.home-assistant.io/redirect/tools_actions/) in your Home Assistant instance to get the full list plus an
interactive UI.

![Services Screenshot](assets/services.png)

[![Open your Home Assistant instance and show your service developer tools with a specific service selected.](https://my.home-assistant.io/badges/developer_call_service.svg)](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_holiday)

## Exporting Data

* [mypyllant.report](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.report) for
  exporting yearly energy reports (in CSV format)
* [mypyllant.export](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.export) for
  exporting raw data of your system
* [mypyllant.data_act_export](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.data_act_export)
  for downloading the previous day's raw device data from Vaillant's
  [EU Data Act portal](https://www.eu-data-act.vaillant-group.com) into `<config>/mypyllant/euda-data-<date>.json`.
  It contains the 5-minute eBUS readings of your heat generator (return temperature, modulation, compressor
  frequency, ...). With [EU Data Act sensors](entities/data-act.md) enabled, the call also updates them, so you can use it
  in an automation for your own download schedule. Experimental and only available in EU countries
* [mypyllant.generate_test_data](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.generate_test_data)
  for generating test data to contribute to the [myPyllant library](https://github.com/signalkraft/mypyllant)

## Setting a Time Program

The following services can be used to set time programs:

* [mypyllant.set_time_program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_time_program)
  for climate temperature schedule (requires an additional `program_type` for zone climate)
* [mypyllant.set_dhw_time_program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_dhw_time_program)
  for water heater temperature schedule
* [mypyllant.set_dhw_circulation_time_program](https://my.home-assistant.io/redirect/developer_call_service/?service=mypyllant.set_dhw_circulation_time_program)
  for circulation pump schedule on water heaters

You can look up your current time programs in
the [developer states view](https://my.home-assistant.io/redirect/developer_states/)
under attributes for your zones and water heater.

Times in the time program are given in minutes since midnight in UTC.

You can also [use the calendar UI](entities/index.md#calendar-entities) to change time programs.

!!! note "Disabling a time window"

    You can delete all time windows on a day by sending an empty list, for example `monday: []`.

=== "Zone Climate"

    ```yaml
    service: mypyllant.set_time_program
    data:
      program_type: heating
      time_program:
        monday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        tuesday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        wednesday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        thursday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        friday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        saturday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
        sunday:
          - start_time: 420
            end_time: 1290
            setpoint: 20
    target:
      entity_id: climate.home_zone_1_circuit_0_climate
    ```

=== "Ambisense Climate"

    ```yaml
    service: mypyllant.set_time_program
    data:
      time_program:
        monday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        tuesday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        wednesday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        thursday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        friday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        saturday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
        sunday:
          - startTime: 0
            temperatureSetpoint: 20
          - startTime: 360
            temperatureSetpoint: 19
          - startTime: 1260
            temperatureSetpoint: 20
    target:
      entity_id: climate.home_room_1_climate
    ```

=== "Water Heater"

    ```yaml
    service: mypyllant.set_dhw_time_program
    data:
      time_program:
        monday:
          - start_time: 420
            end_time: 1290
        tuesday:
          - start_time: 420
            end_time: 1290
        wednesday:
          - start_time: 420
            end_time: 1290
        thursday:
          - start_time: 420
            end_time: 1290
        friday:
          - start_time: 420
            end_time: 1290
        saturday:
          - start_time: 420
            end_time: 1290
        sunday:
          - start_time: 420
            end_time: 1290
    target:
      entity_id: water_heater.home_domestic_hot_water_0
    ```

=== "Circulation Pump"

    ```yaml
    service: mypyllant.set_dhw_circulation_time_program
    data:
      time_program:
        monday:
          - start_time: 420
            end_time: 1290
        tuesday:
          - start_time: 420
            end_time: 1290
        wednesday:
          - start_time: 420
            end_time: 1290
        thursday:
          - start_time: 420
            end_time: 1290
        friday:
          - start_time: 420
            end_time: 1290
        saturday:
          - start_time: 420
            end_time: 1290
        sunday:
          - start_time: 420
            end_time: 1290
    target:
      entity_id: water_heater.home_domestic_hot_water_0
    ```

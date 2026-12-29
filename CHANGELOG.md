# Changelog

Newest release first. A new `## vX.Y.Z` section at the top is released automatically once CI passes on main
(see `.github/workflows/auto-release.yaml`); its text becomes the GitHub release notes.
Format: one sentence, then `*` bullets of user-visible changes with issue refs and thanks.

## v0.9.29

Bugfix release for daily EU Data Act values that covered two days.

* Energy sensors with `EU Data Act (previous day)` as source and the daily EU Data Act sensors (compressor starts and runtimes, frequency, temperatures, efficiency, faults, grid load limitation) only cover the last 24 hours of an export. Values that were added up over two days drop to about half (#555), thanks @pascalou7777 and @elbebass for reporting
* The automatic EU Data Act export is downloaded between 09:00 and 10:00 instead of 04:00 and 05:00, when the portal often times out (#561), thanks @samuele87 and @pascalou7777 for reporting
* Requires myPyllant 0.9.25

## v0.9.28

Bugfix release for error pages of the myVAILLANT login.

* The login form and logs show Vaillant's error message instead of "Could not reach the myVAILLANT login" or a whole HTML page. Setup is still retried automatically, without asking for a new password (#562), thanks @PaulC1965 and @mjtkeijsers for the details
* Requires myPyllant 0.9.24

## v0.9.27

Bugfix release for devices that are no longer in the heating system.

* Devices that are no longer provided, like removed AmbiSense thermostats, can now be deleted from the device page (#554), thanks @Hufi86 for reporting

## v0.9.26

Release with sensors and statistics from Vaillant's EU Data Act portal and clearer login errors.

* New service `mypyllant.data_act_export` downloads the previous day's raw data from the [EU Data Act portal](https://www.eu-data-act.vaillant-group.com) into `<config>/mypyllant/`, including the 5-minute return temperature, modulation and burner/compressor values the myVAILLANT API doesn't provide (#538), thanks @samuele87 for finding the data and testing, and @Misterzeh for testing
* New option "Enable EU Data Act sensors" adds lifetime energy meters, daily compressor runtime and starts (#327), compressor frequency, air inlet temperature, minimum water pressure (#533), compressor operating hours, faults, daily heating and hot water efficiency and grid load limitation (§14a EnWG). All values are from the previous day ([docs](https://signalkraft.com/mypyllant-component/entities/data-act/))
* eBUS readings (flow and return temperature, modulation of gas boilers, compressor frequency, air inlet temperature, pump PWM, water pressure) are imported as hourly long-term statistics with their original timestamps
* New option "Download the EU Data Act export nightly", or call `mypyllant.data_act_export` from an automation ([example](https://signalkraft.com/mypyllant-component/entities/data-act/#custom-schedule))
* New option "Source of energy sensors": with `EU Data Act (previous day)`, the existing energy sensors and their hourly statistics use the export's meter readings instead of myVAILLANT API requests
* The login form now shows the reason Vaillant's login page gave, i.e. a rejected e-mail address or password, a failed bot check (ALTCHA) or an action to complete in the myVAILLANT app first, instead of "Authentication failed" (#536)
* A rejected bot check no longer asks for a new password. It's retried later, like an outage of the login page
* Experimental and EU only: the portal isn't an official API and may change
* Requires myPyllant 0.9.23

## v0.9.26b3

Pre-release that says why the myVAILLANT login was rejected.

* The login form now shows the reason Vaillant's login page gave, i.e. a rejected e-mail address or password, a
  failed bot check (ALTCHA) or an action to complete in the myVAILLANT app first, instead of "Authentication failed"
  (#536). Reauthentication and the logs say the same
* A rejected bot check no longer asks for a new password. It's retried later, like an outage of the login page
* Requires myPyllant 0.9.23b3

## v0.9.26b2

Pre-release with sensors and statistics from Vaillant's EU Data Act portal.

* New option "Enable EU Data Act sensors" adds lifetime energy meters, daily compressor runtime and starts, compressor
  frequency, air inlet temperature, minimum water pressure, compressor operating hours, faults, daily heating and hot
  water efficiency and grid load limitation (§14a EnWG). All values are from the previous day ([docs](https://signalkraft.com/mypyllant-component/entities/data-act/))
* eBUS readings (compressor frequency, air inlet, flow and return temperature, pump PWM, water pressure) are imported
  as hourly long-term statistics with their original timestamps
* New option "Download the EU Data Act export nightly". There's no interval setting: for a different schedule, call
  `mypyllant.data_act_export` from an automation ([example](https://signalkraft.com/mypyllant-component/entities/data-act/#custom-schedule)),
  which now updates the sensors as well
* New option "Source of energy sensors": with `EU Data Act (previous day)`, the existing energy sensors and their
  hourly statistics use the export's meter readings instead of myVAILLANT API requests
* Only the newest seven exports are kept in `<config>/mypyllant/`
* Requires myPyllant 0.9.23b2

## v0.9.26b1

Pre-release with raw device data from Vaillant's EU Data Act portal.

* New service `mypyllant.data_act_export` downloads the previous day's raw data from the [EU Data Act portal](https://www.eu-data-act.vaillant-group.com) into `<config>/mypyllant/`, including the 5-minute return temperature, modulation and burner/compressor values the myVAILLANT API doesn't provide (#538), thanks @samuele87 for finding the data
* Experimental and EU only: the portal isn't an official API and may change
* Requires myPyllant 0.9.23b1

## v0.9.25

Maintenance release with myPyllant 0.9.22.

* Updates myPyllant to [0.9.22](https://github.com/signalkraft/myPyllant/releases/tag/v0.9.22). Holiday and cooling dates have been sent correctly since v0.9.23 (#501), so nothing changes for you
* Tested against Home Assistant 2026.12.2

## v0.9.24

Bugfix release for missing energy data after v0.9.23.

* The nightly energy data refresh at 00:30 is now an option ("Refresh energy data once per night"), off by default. In v0.9.23 it ran in addition to the documented refresh automations and could use up the myVAILLANT energy quota (#543), thanks @slauxtermann-de, @Patoche68190 and @Teldor1 for reporting
* The option can't be combined with seconds between energy data updates. If you rely on the nightly refresh, enable it in the integration options or keep your refresh automation
* Energy sensors return on their own once a quota block ends, no restart needed

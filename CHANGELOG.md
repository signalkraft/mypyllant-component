# Changelog

Newest release first. A new `## vX.Y.Z` section at the top is released automatically once CI passes on main
(see `.github/workflows/auto-release.yaml`); its text becomes the GitHub release notes.
Format: one sentence, then `*` bullets of user-visible changes with issue refs and thanks.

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

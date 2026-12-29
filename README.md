# Running Log for Home Assistant

Running Log is a local-first, manual journal for running and races. Log or correct past activities, track mileage and trends, and compare periods and personal records by runner. No external account, cloud sync, or build on your Home Assistant host is needed to use the journal.

**Access:** Every active Home Assistant user can view and change every runner's entries. Only administrators manage journal settings. Runner associations and dashboard visibility are conveniences, not privacy controls. Use this only on a trusted instance where that access model fits.

## Installation status

0.2.2 is a release candidate targeting Home Assistant **2026.12.4 or newer**. This is the intended minimum, not a compatibility claim for all later versions. The proposed source is `NabbLab/ha-running-log`; these instructions assume it has been published. Running Log is not listed in the Marketplace catalog, and end-to-end Marketplace installation and update have not yet been verified.

After a public full GitHub release exists, a Home Assistant administrator can connect GitHub in **Settings → Marketplace**, choose **Add from link**, enter the public repository URL, and select **Integration** if prompted. Install Running Log, then restart Home Assistant if prompted. The Marketplace installs the tagged source tree, not a separate ZIP asset. Keep GitHub connected for custom repository update checks.

## Set up the journal and dashboard

1. In **Settings → Devices & services → Add integration**, select **Running Log** and name a runner. Assigning the runner device to an Area is optional.
2. Enable **Advanced Mode** in your profile if necessary. In **Settings → Dashboards → ⋮ → Resources**, add `/running_log/ui/running-log.js` as a **JavaScript Module**, then refresh the browser. If resource management is not available through your configured dashboard mode, don't change it as a workaround without reviewing the impact on your existing dashboards.
3. Choose **Settings → Dashboards → Add dashboard → Community dashboards → Running Log**. Choose a runner in the strategy settings. The strategy adds Overview, History, Reports and Races. You can also use the individual cards. The integration does not edit your existing dashboards or resources.
4. In Quick entry, choose **Log a run**. Distance is the only required input for a standard training entry once a runner and date are selected. Use History to edit or delete entries. The Reports settings card lets administrators manage runners and journal defaults; integration configuration can associate a runner with an account without restricting access.

Each runner has six native, read-only sensors. For native writes, use an active logged-in HA user context, fetch the current `stream_epoch` with `running_log.get_write_context`, and give each new write a fresh request UUID. An uncertain retry must reuse the same intent and context; check History rather than automatically retrying with a new UUID or epoch. Home Assistant can retain action arguments in events and traces.

## Updates, backups and limitations

Before updating or switching a manually installed copy to Marketplace management, stop journal writes and make a Home Assistant backup that includes its configuration. Verify a clean restart can reopen the integration and see your entries before relying on that backup. Keep the known-good source version. Do not uninstall an existing integration or edit `.storage` to adopt it. Adoption and backup restoration should be rehearsed on a separate test instance. If the journal cannot be reopened, stop writes; do not reseed the journal or install old code against a newer store schema.

The [sample CSV](docs/templates/activities.csv) contains invented entries and is a manual recordkeeping template, not an importer. Workout file imports, calendar views, and external sync are not included. Final Surge is an optional exploration only; no integration or delivery date is committed.

## Development and reporting

See [Development](docs/development.md) for the local build, offline HA fixtures and release-source structure. For public issues, use only synthetic examples. Read [Security and privacy reporting](SECURITY.md) before sharing diagnostic material.

## License

Project-owned source, documentation, and artwork are under the [MIT License](LICENSE). Third-party development dependencies retain their own licenses and are not bundled into the integration.

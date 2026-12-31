# Running Log for Home Assistant

Running Log is a local-first, manual journal for running and races. Log or correct past activities, track mileage and trends, and compare periods and personal records by runner. No external account, cloud sync, or build on your Home Assistant host is needed to use the journal.

**Access:** Every active Home Assistant user can view and change every runner's entries. Only administrators manage journal settings. Runner associations and dashboard visibility are conveniences, not privacy controls. Use this only on a trusted instance where that access model fits.

## Installation status

Running Log targets Home Assistant **2026.12.4 or newer**. This is the intended minimum, not a compatibility claim for all later versions. The source is `NabbLab/ha-running-log`. Running Log is not listed in the Marketplace catalog, and end-to-end Marketplace installation and update have not yet been verified.

After a public full GitHub release exists, a Home Assistant administrator can connect GitHub in **Settings → Marketplace**, choose **Add from link**, enter the public repository URL, and select **Integration** if prompted. Install Running Log, then restart Home Assistant if prompted. The Marketplace installs the tagged source tree, not a separate ZIP asset. Keep GitHub connected for custom repository update checks.

## Set up the journal and dashboard

1. In **Settings → Devices & services → Add integration**, select **Running Log** and name a runner. Assigning the runner device to an Area is optional.
2. Enable **Advanced Mode** in your profile if necessary. In **Settings → Dashboards → ⋮ → Resources**, add `/running_log/ui/running-log.js` as a **JavaScript Module**, then refresh the browser. If resource management is not available through your configured dashboard mode, don't change it as a workaround without reviewing the impact on your existing dashboards.
3. Choose **Settings → Dashboards → Add dashboard → Community dashboards → Running Log**. Choose a runner in the strategy settings. The strategy adds Overview, History, Reports, Races, and Settings, with a **Home** shortcut above the cards on every view. Home opens the current user's default HA dashboard. You can also use the individual cards. The integration does not edit your existing dashboards or resources.
4. In Quick entry, choose **Log a run**. Distance is the only required input for a standard training entry once a runner and date are selected. Use History to edit or delete entries. Reports filters change what you see without changing journal settings. Use the Settings tab to manage runners and journal defaults (administrators only); integration configuration can associate a runner with an account without restricting access.

**Add navigation to a dashboard you control:** In each desired Sections view, choose **Edit dashboard → Add badge → Shortcut**. Set the text to **Home**, the icon to `mdi:home`, and the tap action to **Navigate** with path `/`. Dashboards already converted with **Take control** are manual and won't gain the badge automatically. If the dashboard editor expects a concrete destination in its picker, use the badge's code editor and enter this native configuration:

```yaml
type: shortcut
text: Home
icon: mdi:home
tap_action:
  action: navigate
  navigation_path: /
```

**Add the way back from your main dashboard:** Add another Shortcut badge (or a native Button card with **Navigate**) where that dashboard allows editing. Name it **Running Log**, use `mdi:run`, and select your Running Log dashboard/view or paste its actual local path from the browser address bar, including the leading `/`. Do not assume a fixed path: HA lets you pick the dashboard URL. If Running Log is itself your default, its generated Home shortcut opens Running Log's first available view rather than going to a different dashboard. To distinguish the two destinations, select a different default for that HA account or give a manually added shortcut a specific destination.

Each runner has six native, read-only sensors. For native writes, use an active logged-in HA user context, fetch the current `stream_epoch` with `running_log.get_write_context`, and give each new write a fresh request UUID. An uncertain retry must reuse the same intent and context; check History rather than automatically retrying with a new UUID or epoch. Home Assistant can retain action arguments in events and traces.

### Optional kiosk dashboard

Updating Running Log does not turn on kiosk mode or change your saved dashboards. After updating, reload the browser so it uses the new dashboard module. We recommend keeping a normal Running Log dashboard for Settings and using a separate generated kiosk dashboard for a shared screen. Both show the same journal.

- **New dashboard:** In **Settings → Dashboards → Add dashboard**, choose **Running Log** under **Community dashboards**. In the strategy settings, turn on **Kiosk mode**, enter the **Console Home path**, and choose **Next**. Give the dashboard its own name and URL, then save.
- **Existing generated dashboard:** Open Running Log itself as an administrator, choose **Edit dashboard** (pencil), turn on **Kiosk mode**, enter the **Console Home path**, and choose **Save**. Reload the dashboard so the optional plugin picks up the change. This keeps its URL, runner selection and generated strategy. Do not choose **Take control**: that converts the dashboard to a manual layout. A previously converted dashboard cannot be opted in through the strategy editor; create another generated dashboard instead.
- **Choose a way home:** Use an explicit path for a different Home Assistant dashboard or view, such as `/family-console/home`. Use a single leading slash and plain letters, numbers, hyphens or underscores in each segment. Do not use `/`, this Running Log dashboard, a full URL, encoded characters, query strings or fragments. If the field is missing or rejected, Running Log keeps its standard five-view layout and does not request hidden chrome. Check that the chosen destination opens for the kiosk account; Running Log validates the path format, not the destination's availability. Add a native **Navigate** shortcut on the console back to the actual kiosk URL if you want a round trip.

The kiosk layout provides **Home**, **Overview**, **History**, **Reports**, and **Races** shortcuts on every view and marks the current view. It does not include Settings. The [upstream Kiosk Mode plugin](https://github.com/NemesisRE/kiosk-mode) is optional and separately managed: only the plugin hides the Home Assistant header and sidebar. Running Log does not install or bundle it. Without it, the same four views and shortcuts work with normal Home Assistant chrome. Neither hiding chrome nor omitting Settings changes access permissions.

Kiosk Reports uses up to three columns for Detailed totals, Mileage trend, and Cumulative mileage, in that order. Period comparisons takes the full row below them; week, month, and year sit side by side when there is room and wrap on narrower screens. The standard dashboard layout is unchanged.

**Recovery:** With the upstream plugin active, open a known kiosk view directly with `?disable_km` and reload, for example `/your-kiosk/reports?disable_km`. This restores the Home Assistant controls on that load. To keep the standard layout, use **Edit dashboard**, turn off **Kiosk mode**, save, and reload the URL without `?disable_km`. You can also go directly to your regular dashboard or console URL. Avoid relying on cached kiosk query settings.

## Updates, backups and limitations

Before updating or switching a manually installed copy to Marketplace management, stop journal writes and make a Home Assistant backup that includes its configuration. Verify a clean restart can reopen the integration and see your entries before relying on that backup. Keep the known-good source version. Do not uninstall an existing integration or edit `.storage` to adopt it. Adoption and backup restoration should be rehearsed on a separate test instance. If the journal cannot be reopened, stop writes; do not reseed the journal or install old code against a newer store schema.

The [sample CSV](docs/templates/activities.csv) contains invented entries and is a manual recordkeeping template, not an importer. Workout file imports, calendar views, and external sync are not included. Final Surge is an optional exploration only; no integration or delivery date is committed.

## Development and reporting

See [Development](docs/development.md) for the local build, offline HA fixtures and release-source structure. For public issues, use only synthetic examples. Read [Security and privacy reporting](SECURITY.md) before sharing diagnostic material.

## License

Project-owned source, documentation, and artwork are under the [MIT License](LICENSE). Third-party development dependencies retain their own licenses and are not bundled into the integration.

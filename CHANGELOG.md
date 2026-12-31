# Changelog

## 0.2.8

- Period comparisons gets a full row at the bottom of kiosk Reports. Week, month, and year sit side by side when there is room and wrap on smaller screens. The standard dashboard and standalone cards are unchanged.

## 0.2.7

- Opt-in kiosk Reports can use up to three columns on wide screens. Cards keep their order and still stack on phones. The standard dashboard and other views are unchanged.

## 0.2.6

- Kiosk navigation highlights the active view without changing shortcut labels or widths. Kiosk Reports uses two columns where space allows and stacks in the same order on phones. The standard dashboard is unchanged.

## 0.2.5

- Adds an opt-in kiosk layout for new and existing generated dashboards, with in-page navigation and an explicit Console Home path. The standard layout is unchanged. Hiding the Home Assistant header and sidebar requires the separately managed Kiosk Mode plugin.

## 0.2.4

- Removes the extrapolated “Average per elapsed week” tile from Detailed totals on generated dashboards and standalone cards. Distance per activity, actual weekly mileage, and period comparisons are unchanged.
- Moves the Running Log Settings card from Reports to a dedicated Settings tab after Races on generated dashboards. Reporting cards and filters, standalone card support, and administrator permissions are unchanged.

## 0.2.3

- Adds a Home shortcut to all four generated dashboard views. Home Assistant opens the current user’s default dashboard. Manually customized dashboards are unchanged.

## 0.2.2

- Prepares the integration for distribution by custom repository link in Home Assistant Marketplace using the tagged source tree and a minimum Home Assistant version of 2026.12.4.
- Includes prebuilt dashboard modules and light, dark and high-density brand assets in the integration directory.
- Adds public setup, backup and security guidance and configures hosted validation. Publication, catalog inclusion and end-to-end Marketplace checks are pending.
- No change to the integration domain, journal schema, user-access model, sensor identities or runtime API from 0.2.1.

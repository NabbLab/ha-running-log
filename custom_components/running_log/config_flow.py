"""Configuration entry creation, safe reattach and management guidance."""

from uuid import UUID, uuid5

from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.selector import SelectSelector, SelectSelectorConfig, SelectSelectorMode
import voluptuous as vol

from . import DOMAIN, state
from .application import Problem
from .domain import Invalid, runner_fields
from .repository import JournalStore, StorageFault, new_snapshot


def seed(name):
    from uuid import uuid4

    runner = {"id": str(uuid4()), "revision": "1", **runner_fields({"name": name})}
    journal = new_snapshot(runner)
    namespace = UUID(journal["journal_id"])
    for label in ("Training", "Warm-up", "Cooldown"):
        key = str(uuid5(namespace, label))
        journal["categories"][key] = {"id": key, "revision": "1", "name": label, "archived": False}
    presets = {"track": [(str(d), "m") for d in (100, 200, 400, 800, 1500, 1600, 3000, 3200, 5000)] + [("1", "mi")],
               "cross_country": [("2", "mi"), ("5", "km")],
               "recreational": [("1", "mi"), ("5", "km"), ("10", "km")]}
    for sport, options in presets.items():
        for distance, unit in options:
            key = str(uuid5(namespace, f"{sport}:{distance}:{unit}"))
            journal["presets"][key] = {"id": key, "revision": "1", "name": f"{distance} {unit}",
                                       "sport": sport, "distance": distance, "unit": unit, "archived": False}
    return journal


class RunningLogConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return RunnerOptions()

    async def async_step_user(self, user_input=None):
        async with state(self.hass).setup_lock:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            repo = JournalStore(self.hass)
            try:
                existing = await repo.load()
            except StorageFault:
                return self.async_abort(reason="journal_unavailable")
            if existing:
                return await self._reattach(existing)
            if user_input is not None:
                try:
                    snapshot = seed(user_input["name"])
                    await repo.write(None, snapshot)
                except Invalid:
                    return self.async_show_form(step_id="user", data_schema=self._schema(), errors={"name": "invalid_name"})
                except StorageFault:
                    return self.async_abort(reason="journal_unavailable")
                return self.async_create_entry(title="Running Log", data={"journal_id": snapshot["journal_id"]})
        return self.async_show_form(step_id="user", data_schema=self._schema())

    @staticmethod
    def _schema():
        return vol.Schema({vol.Required("name"): str})

    async def async_step_reattach(self, user_input=None):
        async with state(self.hass).setup_lock:
            await self.async_set_unique_id(DOMAIN)
            self._abort_if_unique_id_configured()
            try:
                existing = await JournalStore(self.hass).load()
            except StorageFault:
                return self.async_abort(reason="journal_unavailable")
            if not existing:
                return self.async_abort(reason="journal_unavailable")
            return await self._reattach(existing, user_input)

    async def _reattach(self, existing, user_input=None):
        if user_input is not None and user_input.get("attach") is True:
            return self.async_create_entry(title="Running Log", data={"journal_id": existing["journal_id"]})
        return self.async_show_form(step_id="reattach", data_schema=vol.Schema({vol.Required("attach", default=False): bool}))


def picker(options):
    return SelectSelector(SelectSelectorConfig(
        options=[{"value": key, "label": label} for key, label in options.items()], mode=SelectSelectorMode.DROPDOWN))


class RunnerOptions(config_entries.OptionsFlow):
    """Admin-only HA config-entry Options UI; not a Running Log directory API."""

    async def async_step_init(self, user_input=None):
        self.journal = state(self.hass).journal
        if not self.journal:
            return self.async_abort(reason="unavailable")
        try:
            self.journal.ready()
        except (Problem, StorageFault):
            return self.async_abort(reason="unavailable")
        runners = self.journal.snapshot["runners"]
        if user_input is not None and user_input["runner"] in runners:
            self.runner = user_input["runner"]
            self.expected = self.journal.snapshot["associations"].get(self.runner)
            return await self.async_step_account()
        labels = {rid: row["name"] + (" (archived)" if row["archived"] else "") for rid, row in runners.items()}
        return self.async_show_form(step_id="init", data_schema=vol.Schema({vol.Required("runner"): picker(labels)}))

    async def async_step_account(self, user_input=None):
        if self.journal is not state(self.hass).journal:
            return self.async_abort(reason="stale")
        users = {user.id: user.name or "Unnamed account" for user in await self.hass.auth.async_get_users()
                 if active(user)}
        archived = self.journal.snapshot["runners"][self.runner]["archived"]
        options = {"none": "No association", **({} if archived else users)}
        selected = self.expected if self.expected in options else "none"
        if self.expected and self.expected not in options:
            options["keep"] = "Keep existing association (unavailable or archived)"
            selected = "keep"
        schema = vol.Schema({vol.Required("account", default=selected): picker(options)})
        errors = {}
        if user_input is not None:
            account = user_input["account"]
            if account not in options:
                errors["account"] = "invalid_account"
            else:
                try:
                    if account != "keep":
                        await self.journal.bind_from_admin_options(self.runner, None if account == "none" else account,
                                                                   self.expected, self._valid)
                except Invalid as err:
                    errors["account"] = "account_in_use" if str(err) == "account_in_use" else "invalid_account"
                except Problem:
                    return self.async_abort(reason="stale")
                except StorageFault:
                    return self.async_abort(reason="unavailable")
                else:
                    return self.async_create_entry(title="", data={})
        return self.async_show_form(step_id="account", data_schema=schema, errors=errors)

    async def _valid(self, account):
        return active(await self.hass.auth.async_get_user(account))


def active(user):
    return bool(user and user.is_active and not user.system_generated)

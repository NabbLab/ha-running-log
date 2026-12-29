"""Home Assistant-authenticated commands and native actions."""

from homeassistant.components import websocket_api
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import ServiceValidationError, Unauthorized
import voluptuous as vol

from . import DOMAIN, state
from .application import Problem, WRITES
from .domain import Invalid, shape
from .repository import StorageFault

QUERIES = ("activity/get", "history", "report", "suggestions", "analytics", "comparison", "races", "records")
NATIVE = {"add_activity": "activity/create", "update_activity": "activity/update", "delete_activity": "activity/delete"}


def user_allowed(user, admin=False):
    return bool(user and user.is_active and not user.system_generated and (not admin or user.is_admin))


async def authorized(hass, user_id, admin=False):
    return bool(user_id and user_allowed(await hass.auth.async_get_user(user_id), admin))


def runtime(hass):
    journal = state(hass).journal
    if journal is None:
        raise Problem("unavailable")
    journal.ready()
    return journal


def register(hass):
    for op in (*QUERIES, *sorted(WRITES), "bootstrap", "subscribe", "mutation_status"):
        websocket_api.async_register_command(hass, ws_handler(op))
    hass.services.async_register(DOMAIN, "get_write_context", context_handler(hass),
                                 schema=vol.Schema({}), supports_response=SupportsResponse.ONLY)
    for service_name, op in NATIVE.items():
        schema = {vol.Required("request_id"): str, vol.Required("stream_epoch"): str}
        if op != "activity/delete":
            schema[vol.Required("activity")] = dict
        if op != "activity/create":
            schema[vol.Required("activity_id")] = str
            schema[vol.Required("expected_revision")] = str
        hass.services.async_register(DOMAIN, service_name, service_handler(hass, op),
                                     schema=vol.Schema(schema), supports_response=SupportsResponse.OPTIONAL)


def context_handler(hass):
    async def handle(call):
        if not await authorized(hass, call.context.user_id):
            raise Unauthorized(context=call.context)
        try:
            return runtime(hass).metadata()
        except (Problem, StorageFault) as err:
            raise ServiceValidationError(_public(err)[1]) from None

    return handle


def service_handler(hass, op):
    async def handle(call):
        actor = call.context.user_id
        if not await authorized(hass, actor):
            raise Unauthorized(context=call.context)
        try:
            body = dict(call.data)
            epoch = body.pop("stream_epoch")
            result = await runtime(hass).mutate(actor, op, body, epoch=epoch, authorize=lambda: authorized(hass, actor))
        except (Invalid, StorageFault, Problem) as err:
            raise ServiceValidationError(_public(err)[1]) from None
        return result if call.return_response else None

    return handle


def _public(error):
    if isinstance(error, Invalid):
        return "invalid_input", f"Check the {str(error).replace('_', ' ')} field."
    messages = {
        "conflict": "This entry changed. Reload and review before saving.",
        "unavailable": "Running Log is not ready.",
        "save_failed": "The write did not save. Check storage and try again.",
        "capacity": "The journal storage limit was reached. The write did not save.",
        "commit_unknown": "Save status cannot be verified. Check History after recovery before entering it again.",
        "stale_session": "Running Log restarted. Refresh before editing.",
        "request_id_reused": "That save ID belongs to a different request.",
        "stale_cursor": "History changed. Reload the list.",
        "not_found": "The entry is no longer available.",
        "unauthorized": "You do not have access to this operation.",
    }
    return error.code, messages.get(error.code, "Running Log is not ready.")


def ws_handler(op):
    schema = {vol.Required("type"): f"{DOMAIN}/{op}", vol.Required("api_version"): vol.All(int, vol.In([1])),
              vol.Optional("body", default=dict): dict}
    if op in WRITES:
        schema[vol.Required("stream_epoch")] = str

    @websocket_api.websocket_command(schema)
    @websocket_api.async_response
    async def handle(hass, connection, msg):
        message_id = msg["id"]
        user = connection.user
        actor = user.id if user else None
        admin_required = op == "settings/mutate"
        try:
            if not user_allowed(user, admin_required) or not await authorized(hass, actor, admin_required):
                raise Problem("unauthorized")
            journal = runtime(hass)
            body = msg["body"]
            if op == "bootstrap":
                shape(body, ())
                result = journal.bootstrap(user.is_admin, actor)
            elif op == "subscribe":
                shape(body, ())
                subscribe(journal, connection, message_id)
                metadata = journal.metadata()
                connection.send_result(message_id, metadata)
                connection.send_event(message_id, {**metadata, "kind": "ready", "affected_runner_ids": []})
                return
            elif op == "mutation_status":
                shape(body, {"operation", "request_id"}, {"operation", "request_id"})
                result = {**journal.metadata(), "receipt": journal.status(actor, body["operation"], body["request_id"])}
            elif op in WRITES:
                receipt = await journal.mutate(
                    actor, op, body, admin=user.is_admin, epoch=msg["stream_epoch"],
                    authorize=lambda: authorized(hass, actor, admin_required))
                result = {**journal.metadata(), **receipt}
            else:
                result = await journal.query(op, body)
            connection.send_result(message_id, result)
        except (Invalid, Problem, StorageFault) as error:
            connection.send_error(message_id, *_public(error))

    return handle


@callback
def subscribe(journal, connection, message_id):
    if message_id in connection.subscriptions:
        raise Invalid("subscription")

    @callback
    def send(event):
        if not user_allowed(connection.user):
            close()
            return
        connection.send_event(message_id, event)
        if event["kind"] == "unavailable":
            close()

    unsubscribe = journal.listen(send)

    @callback
    def close():
        unsubscribe()
        connection.subscriptions.pop(message_id, None)

    connection.subscriptions[message_id] = close

from typing import Literal

from zmqtt._internal.packets.properties import ConnAckProperties


class MQTTError(Exception):
    """Base class for all zmqtt exceptions."""


# CONNACK codes for a refusal the broker may lift on its own, such as while it
# boots or sheds load. MQTT 3.1.1 codes are below 0x80 and MQTT 5 codes are
# 0x80 and above, so one set covers both versions. 0x9C (Use another server)
# and 0x9D (Server moved) are left out: MQTT 5 section 4.11 says to switch
# server rather than retry the same one.
_TRANSIENT_CONNACK_CODES = frozenset(
    {
        0x03,  # MQTT 3.1.1: Server unavailable
        0x88,  # MQTT 5: Server unavailable
        0x89,  # MQTT 5: Server busy
        0x97,  # MQTT 5: Quota exceeded
        0x9F,  # MQTT 5: Connection rate exceeded
    },
)


class MQTTConnectError(MQTTError):
    """CONNACK returned a non-zero return code."""

    def __init__(self, return_code: int, *, properties: ConnAckProperties | None = None) -> None:
        self.return_code = return_code
        self.properties = properties
        self.reason_string = properties.reason_string if properties is not None else None
        self.user_properties = properties.user_properties if properties is not None else ()
        self.server_reference = properties.server_reference if properties is not None else None
        super().__init__(f"Connection refused: return code {return_code}")

    @property
    def is_transient(self) -> bool:
        """Whether the broker may accept a later attempt without a config change.

        True for "server unavailable", "server busy", "quota exceeded" and
        "connection rate exceeded"; false for refusals such as bad credentials.
        """
        return self.return_code in _TRANSIENT_CONNACK_CODES


class MQTTProtocolError(MQTTError):
    """Unexpected or malformed packet received."""


class MQTTQoSExceededError(MQTTError):
    """A PUBLISH requested a QoS higher than the server's advertised Maximum QoS.

    Raised locally, before the packet is sent — the server would otherwise
    have to reject or drop it (MQTT 5.0 §3.2.2.3.4).
    """

    def __init__(self, requested: int, maximum: int) -> None:
        self.requested_qos = requested
        self.maximum_qos = maximum
        super().__init__(f"Requested QoS {requested} exceeds the server's Maximum QoS {maximum}")


class MQTTRetainNotAvailableError(MQTTError):
    """A retained PUBLISH was requested but the server does not support retained messages.

    Raised locally, before the packet is sent, when CONNACK set Retain Available
    to 0 (MQTT 5.0 §3.2.2.3.5). The connection stays open.
    """

    def __init__(self) -> None:
        super().__init__("The server does not support retained messages (Retain Available is 0)")


class MQTTDisconnectedError(MQTTError):
    """Connection lost unexpectedly."""


class MQTTTimeoutError(MQTTError):
    """An MQTT operation did not complete within the allotted time."""


class MQTTSubscribeError(MQTTError):
    """The broker rejected one or more filters in a SUBSCRIBE (SUBACK >= 0x80).

    Most commonly an authorization denial: without this error the subscription
    looks successful and silently never receives anything.
    """

    def __init__(self, failures: dict[str, int]) -> None:
        self.failures = failures
        rendered = ", ".join(f"{f!r} (0x{code:02X})" for f, code in failures.items())
        super().__init__(f"Broker rejected subscription: {rendered}")


class MQTTPublishError(MQTTError):
    """The broker rejected a QoS 1/2 publish.

    *reason_name* is the spec's name for *reason_code* (``None`` for a code
    zmqtt does not recognize). *reason_string* is the broker's optional Reason
    String property.
    """

    def __init__(
        self,
        reason_code: int,
        reason_name: str | None,
        reason_string: str | None,
    ) -> None:
        self.reason_code = reason_code
        self.reason_name = reason_name
        self.reason_string = reason_string
        named = f"0x{reason_code:02X} {reason_name}" if reason_name else f"0x{reason_code:02X}"
        detail = f": {reason_string}" if reason_string else ""
        super().__init__(f"Broker rejected publish ({named}){detail}")


class MQTTInvalidTopicError(MQTTError):
    """Topic string or topic filter failed MQTT validation."""


SubscriptionCapability = Literal[
    "wildcard_subscription",
    "subscription_identifier",
    "shared_subscription",
]

_CAPABILITY_DETAILS: dict[SubscriptionCapability, str] = {
    "wildcard_subscription": "Wildcard Subscription Available",
    "shared_subscription": "Shared Subscription Available",
    "subscription_identifier": "Subscription Identifier Available",
}


class MQTTSubscriptionNotAvailableError(MQTTError):
    """A SUBSCRIBE requested a capability the server advertised as unavailable.

    Raised locally, before the packet is sent (MQTT 5.0 3.2.2.3.11-13).
    """

    def __init__(
        self,
        capability: SubscriptionCapability,
        filters: tuple[str, ...] = (),
        *,
        subscription_identifier: int | None = None,
    ) -> None:
        self.capability = capability
        self.filters = filters
        self.subscription_identifier = subscription_identifier
        description = _CAPABILITY_DETAILS[capability]
        subject = ", ".join(repr(f) for f in filters)
        if subscription_identifier is not None:
            subject = str(subscription_identifier)
        detail = f": {subject}" if subject else ""
        super().__init__(f"The server does not support {capability} ({description} is 0){detail}")

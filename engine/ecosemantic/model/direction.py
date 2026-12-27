"""The one place that turns an exchange's words into a direction."""

from __future__ import annotations

from ecosemantic.errors import Invalid
from ecosemantic.model.entities import Exchange, ExchangeType, Process


def outgoing(type: ExchangeType, *, avoided: bool, treats_waste: bool) -> bool:
    """Whether the amount leaves the process: a production unless the process treats waste, a
    product only where avoided, a waste unless avoided. An elementary exchange's direction is
    its flow's."""
    match type:
        case "production":
            return not treats_waste
        case "product":
            return avoided
        case "waste":
            return not avoided
        case "elementary":
            raise Invalid("an elementary exchange carries its direction in its flow, not in a word")


def leaves(process: Process, exchange: Exchange) -> bool:
    """Whether the amount leaves the process."""
    return outgoing(exchange.type, avoided=exchange.avoided, treats_waste=process.treats_waste)


def signed(process: Process, exchange: Exchange) -> float:
    """The amount as the matrix holds it: as written where it leaves, negated where it enters."""
    return exchange.amount if leaves(process, exchange) else -exchange.amount


def agrees(type: ExchangeType, *, treats: bool) -> bool:
    """Whether an exchange's type agrees with a supplier that treats waste or does not."""
    if treats:
        return type == "waste"
    return type == "product"

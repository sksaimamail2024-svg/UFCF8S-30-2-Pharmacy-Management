"""Enumerations shared by the stock and order modules."""

from enum import StrEnum


class Role(StrEnum):
    MEDICINE_COUNTER_ASSISTANT = "MEDICINE_COUNTER_ASSISTANT"
    STOCK_MANAGER = "STOCK_MANAGER"
    FINANCE_MANAGER = "FINANCE_MANAGER"
    LEAD_PHARMACIST = "LEAD_PHARMACIST"
    SYSTEM_MANAGER = "SYSTEM_MANAGER"


class Permission(StrEnum):
    INVENTORY_READ = "inventory.read"
    INVENTORY_WRITE = "inventory.write"
    ORDER_READ = "order.read"
    ORDER_WRITE = "order.write"


class StockStatus(StrEnum):
    OUT = "OUT"
    LOW = "LOW"
    IN_STOCK = "IN_STOCK"


class OrderStatus(StrEnum):
    PLACED = "PLACED"
    PROCESSING = "PROCESSING"
    DISPATCHED = "DISPATCHED"
    RECEIVED = "RECEIVED"
    CANCELLED = "CANCELLED"


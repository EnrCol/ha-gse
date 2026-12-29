"""Sensors computed from the imported GSE lists."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import GseConfigEntry, GseCoordinator


@dataclass(frozen=True, kw_only=True)
class GseDescription(SensorEntityDescription):
    """How to read a sensor from the summary."""

    value: Callable[[dict[str, Any]], Any]
    attributes: Callable[[dict[str, Any]], dict[str, Any]] | None = None


def _money(key: str, icon: str, value: Callable, attributes: Callable | None = None) -> GseDescription:
    return GseDescription(
        key=key, translation_key=key, icon=icon, value=value, attributes=attributes,
        device_class=SensorDeviceClass.MONETARY, native_unit_of_measurement="EUR",
        suggested_display_precision=2,
    )


def _documents(last: dict[str, Any] | None) -> dict[str, Any] | None:
    return last and {"archiviati": last["saved"] + last["present"], "nuovi": last["saved"],
                     "non_scaricati": last["failed"], "archivio_disponibile": last["error"] is None}


DESCRIPTIONS = (
    _money("last_payment", "mdi:cash-check", lambda d: d["last"] and d["last"]["importo"],
           lambda d: {**(d["last"] or {}), "pagamenti": d["payments"]}),
    _money("next_payment", "mdi:cash-clock", lambda d: d["next"] and d["next"]["importo"],
           lambda d: d["next"] or {}),
    _money("received_year", "mdi:cash-plus", lambda d: d["received"], lambda d: {"anni": d["years"]}),
    _money("costs_year", "mdi:cash-minus", lambda d: d["costs"]),
    _money("pending", "mdi:cash-sync", lambda d: d["pending"],
           lambda d: {"in_pagamento": d["expected"], "da_pagare": d["waiting"]}),
    GseDescription(
        key="energy_year", translation_key="energy_year", icon="mdi:transmission-tower-import",
        value=lambda d: d["energy"], attributes=lambda d: {"anni": d["energy_years"], "mesi": d["months"]},
        device_class=SensorDeviceClass.ENERGY, native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=0,
    ),
    GseDescription(
        key="price_year", translation_key="price_year", icon="mdi:currency-eur", value=lambda d: d["price"],
        native_unit_of_measurement=f"EUR/{UnitOfEnergy.KILO_WATT_HOUR}", suggested_display_precision=3,
    ),
    GseDescription(
        key="last_import", translation_key="last_import", icon="mdi:database-import",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda d: d["imported"] and datetime.fromisoformat(d["imported"]),
        attributes=lambda d: {"fatture": d["invoices"], "documenti": _documents(d["documents"])},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GseConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the sensors."""
    async_add_entities(GseSensor(entry, description) for description in DESCRIPTIONS)


class GseSensor(CoordinatorEntity[GseCoordinator], SensorEntity):
    """One value of the summary; unknown until the first import."""

    entity_description: GseDescription
    _attr_has_entity_name = True
    _unrecorded_attributes = frozenset({"pagamenti", "anni", "mesi", "in_pagamento", "da_pagare"})

    def __init__(self, entry: GseConfigEntry, description: GseDescription) -> None:
        super().__init__(entry.runtime_data)
        self.entity_description = description
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)}, name="GSE", entry_type=DeviceEntryType.SERVICE,
            configuration_url="https://areaclienti.gse.it/",
        )

    @property
    def native_value(self) -> Any:
        """Return the value, or unknown before the first import."""
        if self.coordinator.data["imported"] is None:
            return None
        return self.entity_description.value(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return the details behind the value."""
        describe = self.entity_description.attributes
        return describe(self.coordinator.data) if describe else None

"""Sensors for imported GSE settlement reports."""

from homeassistant.components.sensor import (
    SensorDeviceClass, SensorEntity, SensorEntityDescription,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import GseConfigEntry

DESCRIPTIONS = (
    SensorEntityDescription(
        key="balance", translation_key="balance",
        device_class=SensorDeviceClass.MONETARY, native_unit_of_measurement="EUR",
        suggested_display_precision=2,
    ),
    SensorEntityDescription(key="contracts", translation_key="contracts"),
    SensorEntityDescription(key="statements", translation_key="statements"),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: GseConfigEntry, async_add_entities: AddEntitiesCallback,
) -> None:
    """Create the three archive sensors."""
    async_add_entities(GseSensor(entry, description) for description in DESCRIPTIONS)


class GseSensor(CoordinatorEntity, SensorEntity):
    """Read aggregate data from the local archive."""

    def __init__(self, entry: GseConfigEntry, description: SensorEntityDescription) -> None:
        super().__init__(entry.runtime_data)
        self.entity_description = description
        self._attr_has_entity_name = True
        self._attr_unique_id = f"{entry.entry_id}_{description.key}"

    @property
    def native_value(self):
        return self.coordinator.data[self.entity_description.key]

    @property
    def extra_state_attributes(self):
        if self.entity_description.key == "balance":
            return {
                "competence_years_eur": {
                    year: float(amount) for year, amount in self.coordinator.data["by_year"].items()
                }
            }
        return None

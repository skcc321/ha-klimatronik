"""Sensor platform for Klimatronik."""

from __future__ import annotations

from dataclasses import dataclass
import time
from typing import Any, Callable

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import PERCENTAGE, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .entity import KlimatronikEntity


try:
    from homeassistant.const import UnitOfRatio

    PARTS_PER_MILLION = UnitOfRatio.PARTS_PER_MILLION
    PARTS_PER_BILLION = UnitOfRatio.PARTS_PER_BILLION
except ImportError:  # Home Assistant before UnitOfRatio was introduced.
    from homeassistant.const import (
        CONCENTRATION_PARTS_PER_BILLION as PARTS_PER_BILLION,
        CONCENTRATION_PARTS_PER_MILLION as PARTS_PER_MILLION,
    )


ValueFn = Callable[[dict[str, Any]], Any]

# The device streams telemetry every few seconds and its measurements are
# noisy, so nearly every update is a new state. Writing each one floods the
# recorder; measurement sensors write at most this often instead.
MEASUREMENT_MIN_WRITE_INTERVAL = 60.0

DEFAULT_TEMP_PROBE_MAP = {
    "inflow_inlet": "jt3",
    "inflow_outlet": "jt2",
    "outflow_inlet": "inside",
    "outflow_outlet": "jt4",
}


def _decoded(data: dict[str, Any]) -> dict[str, Any]:
    return data.get("decoded", {})


def _decoded_value(data: dict[str, Any], key: str) -> Any:
    return _decoded(data).get(key)


def _first_value(data: dict[str, Any], *keys: str, default: Any = None) -> Any:
    decoded = _decoded(data)
    for key in keys:
        value = decoded.get(key)
        if value is not None:
            return value
    return default


def _temp_for_probe(decoded: dict[str, Any], probe: str) -> Any:
    if probe == "inside":
        return decoded.get("temp_inside_c")
    if probe == "jt2":
        return (
            decoded.get("temp_jt2_c")
            if decoded.get("temp_jt2_c") is not None
            else decoded.get("temp_outside_c")
        )
    if probe == "jt3":
        return (
            decoded.get("temp_jt3_c")
            if decoded.get("temp_jt3_c") is not None
            else _temp_for_probe(decoded, "jt2")
        )
    if probe == "jt4":
        return decoded.get("temp_jt4_c")
    if probe == "jt5":
        return decoded.get("temp_jt5_c")
    return None


def _mapped_temp(data: dict[str, Any], slot: str) -> Any:
    decoded = _decoded(data)
    semantic_key = f"temp_{slot}_c"
    if decoded.get(semantic_key) is not None:
        return decoded.get(semantic_key)
    probe = DEFAULT_TEMP_PROBE_MAP[slot]
    return _temp_for_probe(decoded, probe)


def _light_value(data: dict[str, Any]) -> Any:
    return _first_value(data, "light", "il1.ltr329", default=0)


def _turbo_duration_value(data: dict[str, Any]) -> Any:
    value = _first_value(data, "turbo_duration_s", "hduration")
    if value is not None:
        return value
    return data.get("turbo_duration")


@dataclass(frozen=True, slots=True, kw_only=True)
class KlimatronikSensorDescription(SensorEntityDescription):
    """Klimatronik sensor description."""

    value_fn: ValueFn


SENSORS: tuple[KlimatronikSensorDescription, ...] = (
    KlimatronikSensorDescription(
        key="mode",
        translation_key="mode",
        icon="mdi:tune-variant",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: data.get("mode"),
    ),
    KlimatronikSensorDescription(
        key="temp_inside_c",
        translation_key="temperature_inside",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _decoded_value(data, "temp_inside_c"),
    ),
    KlimatronikSensorDescription(
        key="temp_outside_c",
        translation_key="temperature_outside",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _mapped_temp(data, "inflow_inlet"),
    ),
    KlimatronikSensorDescription(
        key="humidity_inside_pct",
        translation_key="humidity_inside",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _decoded_value(data, "humidity_inside_pct"),
    ),
    KlimatronikSensorDescription(
        key="co2",
        translation_key="co2",
        native_unit_of_measurement=PARTS_PER_MILLION,
        device_class=SensorDeviceClass.CO2,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _decoded_value(data, "mq1.sgp30.eCO2"),
    ),
    KlimatronikSensorDescription(
        key="tvoc",
        translation_key="tvoc",
        icon="mdi:molecule",
        native_unit_of_measurement=PARTS_PER_BILLION,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _decoded_value(data, "mq1.sgp30.TVOC"),
    ),
    KlimatronikSensorDescription(
        key="fan_inflow_rpm",
        translation_key="fan_inflow_rpm",
        icon="mdi:fan",
        native_unit_of_measurement="rpm",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "ff1.rpm"),
    ),
    KlimatronikSensorDescription(
        key="fan_outflow_rpm",
        translation_key="fan_outflow_rpm",
        icon="mdi:fan",
        native_unit_of_measurement="rpm",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "ff2.rpm"),
    ),
    KlimatronikSensorDescription(
        key="temp_inflow_inlet_c",
        translation_key="inflow_inlet_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _mapped_temp(data, "inflow_inlet"),
    ),
    KlimatronikSensorDescription(
        key="temp_inflow_outlet_c",
        translation_key="inflow_outlet_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _mapped_temp(data, "inflow_outlet"),
    ),
    KlimatronikSensorDescription(
        key="temp_outflow_inlet_c",
        translation_key="outflow_inlet_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _mapped_temp(data, "outflow_inlet"),
    ),
    KlimatronikSensorDescription(
        key="temp_outflow_outlet_c",
        translation_key="outflow_outlet_temperature",
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _mapped_temp(data, "outflow_outlet"),
    ),
    KlimatronikSensorDescription(
        key="efficiency_coeff_pct",
        translation_key="efficiency_coeff",
        icon="mdi:percent-circle-outline",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda data: _decoded_value(data, "fcoeffi"),
    ),
    KlimatronikSensorDescription(
        key="fan_inflow_pwm",
        translation_key="fan_inflow_pwm",
        icon="mdi:fan-chevron-up",
        native_unit_of_measurement="pwm",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "ff1.pwm"),
    ),
    KlimatronikSensorDescription(
        key="fan_outflow_pwm",
        translation_key="fan_outflow_pwm",
        icon="mdi:fan-chevron-down",
        native_unit_of_measurement="pwm",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "ff2.pwm"),
    ),
    KlimatronikSensorDescription(
        key="light",
        translation_key="ambient_light",
        icon="mdi:brightness-6",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_light_value,
    ),
    KlimatronikSensorDescription(
        key="turbo_duration_s",
        translation_key="turbo_duration",
        icon="mdi:timer-outline",
        native_unit_of_measurement="s",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=_turbo_duration_value,
    ),
    KlimatronikSensorDescription(
        key="heater_state",
        translation_key="heater_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "heater_state"),
    ),
    KlimatronikSensorDescription(
        key="defroster_state",
        translation_key="defroster_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "defroster_state"),
    ),
    KlimatronikSensorDescription(
        key="alarm_state",
        translation_key="alarm_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "alarm_state"),
    ),
    KlimatronikSensorDescription(
        key="servo_state",
        translation_key="servo_state",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda data: _decoded_value(data, "servo_state"),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up sensor entities."""
    coordinator = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(
        KlimatronikSensor(coordinator, entry.entry_id, description)
        for description in SENSORS
    )


class KlimatronikSensor(KlimatronikEntity, SensorEntity):
    """Klimatronik telemetry sensor."""

    entity_description: KlimatronikSensorDescription

    def __init__(
        self,
        coordinator,
        entry_id: str,
        description: KlimatronikSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{entry_id}_{description.key}"
        self._last_write: float | None = None
        self._last_write_available: bool | None = None

    @callback
    def _handle_coordinator_update(self) -> None:
        """Write state, throttling measurement sensors (see constant above)."""
        if self.entity_description.state_class == SensorStateClass.MEASUREMENT:
            now = time.monotonic()
            available = self.available
            if (
                self._last_write is not None
                and available == self._last_write_available
                and now - self._last_write < MEASUREMENT_MIN_WRITE_INTERVAL
            ):
                return
            self._last_write = now
            self._last_write_available = available
        self.async_write_ha_state()

    @property
    def native_value(self) -> Any:
        data = self.coordinator.data or {}
        return self.entity_description.value_fn(data)

    @property
    def icon(self) -> str | None:
        key = self.entity_description.key
        value = self.native_value
        if key == "alarm_state":
            return "mdi:alert-circle" if value == "on" else "mdi:check-circle-outline"
        if key == "heater_state":
            return "mdi:radiator" if value == "on" else "mdi:radiator-disabled"
        if key == "defroster_state":
            return "mdi:snowflake-melt" if value == "on" else "mdi:snowflake-off"
        if key == "servo_state":
            return (
                "mdi:swap-horizontal-bold" if value == "on" else "mdi:swap-horizontal"
            )
        return self.entity_description.icon

    @property
    def available(self) -> bool:
        return super().available and bool(self.coordinator.data)

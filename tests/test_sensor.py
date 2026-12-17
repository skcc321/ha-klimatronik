"""Tests for sensor state-write throttling and units."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import sys
import types
import unittest
from unittest.mock import Mock, patch

# Loads the shared Home Assistant stubs and the coordinator module.
import test_config_flow_coordinator as base


def _install_sensor_stubs() -> None:
    if base._module_available("homeassistant.components.sensor"):
        return

    const_module = sys.modules["homeassistant.const"]
    const_module.PERCENTAGE = "%"
    const_module.CONCENTRATION_PARTS_PER_MILLION = "ppm"
    const_module.CONCENTRATION_PARTS_PER_BILLION = "ppb"

    class UnitOfTemperature:
        CELSIUS = "°C"

    const_module.UnitOfTemperature = UnitOfTemperature

    base._ensure_package("homeassistant.components")
    sensor_module = types.ModuleType("homeassistant.components.sensor")

    class SensorDeviceClass(str, Enum):
        CO2 = "carbon_dioxide"
        HUMIDITY = "humidity"
        TEMPERATURE = "temperature"

    class SensorStateClass(str, Enum):
        MEASUREMENT = "measurement"

    @dataclass(frozen=True, kw_only=True)
    class SensorEntityDescription:
        key: str
        name: str | None = None
        translation_key: str | None = None
        icon: str | None = None
        device_class: SensorDeviceClass | None = None
        state_class: SensorStateClass | None = None
        native_unit_of_measurement: str | None = None
        entity_category: str | None = None

    class SensorEntity:
        pass

    sensor_module.SensorDeviceClass = SensorDeviceClass
    sensor_module.SensorStateClass = SensorStateClass
    sensor_module.SensorEntityDescription = SensorEntityDescription
    sensor_module.SensorEntity = SensorEntity
    sys.modules["homeassistant.components.sensor"] = sensor_module

    entity_module = types.ModuleType("homeassistant.helpers.entity")

    class EntityCategory(str, Enum):
        DIAGNOSTIC = "diagnostic"

    entity_module.EntityCategory = EntityCategory
    sys.modules["homeassistant.helpers.entity"] = entity_module

    platform_module = types.ModuleType("homeassistant.helpers.entity_platform")
    platform_module.AddEntitiesCallback = object
    sys.modules["homeassistant.helpers.entity_platform"] = platform_module

    device_registry_module = types.ModuleType("homeassistant.helpers.device_registry")
    device_registry_module.DeviceInfo = dict
    sys.modules["homeassistant.helpers.device_registry"] = device_registry_module

    class CoordinatorEntity:
        def __class_getitem__(cls, _item):
            return cls

        def __init__(self, coordinator) -> None:
            self.coordinator = coordinator

        @property
        def available(self) -> bool:
            return self.coordinator.last_update_success

    sys.modules[
        "homeassistant.helpers.update_coordinator"
    ].CoordinatorEntity = CoordinatorEntity


_install_sensor_stubs()
base._load_module("custom_components.klimatronik.entity", "entity.py")
SENSOR_MODULE = base._load_module("custom_components.klimatronik.sensor", "sensor.py")
SENSORS = {description.key: description for description in SENSOR_MODULE.SENSORS}
INTERVAL = SENSOR_MODULE.MEASUREMENT_MIN_WRITE_INTERVAL


def _sensor(key: str):
    coordinator = Mock(last_update_success=True, data={"decoded": {}})
    sensor = SENSOR_MODULE.KlimatronikSensor(coordinator, "entry-1", SENSORS[key])
    sensor.async_write_ha_state = Mock()
    return sensor


class SensorWriteThrottleTests(unittest.TestCase):
    def _update_at(self, sensor, now: float) -> None:
        with patch.object(SENSOR_MODULE.time, "monotonic", return_value=now):
            sensor._handle_coordinator_update()

    def test_measurement_sensor_writes_at_most_once_per_interval(self) -> None:
        sensor = _sensor("co2")

        self._update_at(sensor, 1000.0)
        self._update_at(sensor, 1003.0)
        self._update_at(sensor, 1000.0 + INTERVAL - 1)
        self.assertEqual(sensor.async_write_ha_state.call_count, 1)

        self._update_at(sensor, 1000.0 + INTERVAL)
        self.assertEqual(sensor.async_write_ha_state.call_count, 2)

    def test_measurement_sensor_writes_immediately_when_availability_changes(
        self,
    ) -> None:
        sensor = _sensor("humidity_inside_pct")
        self._update_at(sensor, 1000.0)

        sensor.coordinator.last_update_success = False
        self._update_at(sensor, 1001.0)
        sensor.coordinator.last_update_success = True
        self._update_at(sensor, 1002.0)

        self.assertEqual(sensor.async_write_ha_state.call_count, 3)

    def test_state_sensor_is_not_throttled(self) -> None:
        sensor = _sensor("alarm_state")

        for now in (1000.0, 1001.0, 1002.0):
            self._update_at(sensor, now)

        self.assertEqual(sensor.async_write_ha_state.call_count, 3)

    def test_air_quality_units(self) -> None:
        self.assertEqual(SENSORS["co2"].native_unit_of_measurement, "ppm")
        self.assertEqual(SENSORS["tvoc"].native_unit_of_measurement, "ppb")


if __name__ == "__main__":
    unittest.main()

import pytest

from control_point.equipment import EquipmentClass
from control_point.equipment_matcher import match_equipment_class


@pytest.mark.parametrize("name, expected", [
    # Из госбазы
    ("Краны на автомобильном ходу, грузоподъемность 16 т", EquipmentClass.MOBILE_CRANE),
    ("Экскаваторы одноковшовые дизельные на гусеничном ходу, объем ковша 0,5 м3", EquipmentClass.EXCAVATOR),
    ("Автобетоносмесители, объем барабана 6 м3", EquipmentClass.MIXER_TRUCK),
    # Придуманные
    ("Экскаватор-погрузчик JCB", EquipmentClass.BACKHOE_LOADER),
    ("Автокран 25 тонн", EquipmentClass.MOBILE_CRANE),
    # Ничего не матчится
    ("Компрессор винтовой передвижной", None),
    ("", None),
])
def test_match_equipment_class(name, expected):
    assert match_equipment_class(name) == expected

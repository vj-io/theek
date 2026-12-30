import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("laptop_dock", Path(__file__).parents[1] / "tools/laptop_dock.py")
dock = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dock)


def supply(root, name, **files):
    (root / name).mkdir()
    for k, v in files.items():
        (root / name / k).write_text(f"{v}\n")


def test_negative_current_is_not_read_as_a_huge_one():
    assert dock.signed(18446744073709551615) == -1
    assert dock.signed(-176) == -176
    assert dock.signed(1500) == 1500


def test_linux_plugged_and_unplugged(tmp_path):
    supply(tmp_path, "AC", type="Mains", online=1)
    supply(tmp_path, "BAT0", type="Battery", status="Charging", current_now=1500000, voltage_now=12000000, capacity=62)
    r = dock.read_linux(tmp_path)
    assert (r["mains"], r["current_a"], r["voltage_v"], r["soc"]) == (True, 1.5, 12.0, 0.62)
    (tmp_path / "AC/online").write_text("0")
    (tmp_path / "BAT0/status").write_text("Discharging")
    r = dock.read_linux(tmp_path)
    assert (r["mains"], r["current_a"]) == (False, -1.5)


def test_linux_battery_that_reports_only_power(tmp_path):
    supply(tmp_path, "BAT0", type="Battery", status="Discharging", power_now=12000000, voltage_now=12000000, capacity=50)
    assert dock.read_linux(tmp_path)["current_a"] == -1.0

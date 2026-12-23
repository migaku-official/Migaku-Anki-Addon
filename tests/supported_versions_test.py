import importlib.util
from pathlib import Path

module_path = Path(__file__).parents[1] / "src" / "supported_versions.py"
spec = importlib.util.spec_from_file_location("supported_versions", module_path)
versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(versions)

assert versions.parse("26.09.5") == (26, 9, 5)
assert versions.parse("26.05") == (26, 5, 0)
assert versions.parse("26.11b1") == (26, 11, 0)
assert versions.parse("2.1.66") == (2, 1, 66)
assert versions.parse("") is None
assert versions.parse(None) is None
assert versions.parse("unknown") is None

assert versions.is_tested(versions.TESTED_FROM)
assert versions.is_tested(versions.TESTED_UNTIL)
assert versions.is_tested((25, 2, 7))
assert not versions.is_tested((23, 12, 0))
assert not versions.is_tested((26, 11, 1))
assert not versions.is_tested((2, 1, 66))
assert not versions.is_tested(None)

assert versions.display((26, 9, 5)) == "26.09.5"
assert versions.display((26, 5, 0)) == "26.05"
assert versions.display((26, 11, 0)) == "26.11"
assert versions.display((23, 12, 1)) == "23.12.1"
assert versions.display((2, 1, 66)) == "2.1.66"

print("supported_versions_test passed")

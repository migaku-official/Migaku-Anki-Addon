"""
Checks that CI loads the add-on in the first and last Anki of the tested range in src/supported_versions.py,
so changing the range without changing the CI matrix fails here.
"""

import importlib.util
import re
from pathlib import Path

root = Path(__file__).parents[1]
spec = importlib.util.spec_from_file_location("supported_versions", root / "src" / "supported_versions.py")
versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(versions)

workflow = (root / ".github" / "workflows" / "test.yml").read_text()
matrix = sorted(versions.parse(version) for version in re.findall(r'anki: "([^"]+)"', workflow))

assert matrix, "no Anki versions found in the CI matrix"
assert matrix[0] == versions.TESTED_FROM, f"CI's oldest Anki is {matrix[0]}, the range starts at {versions.TESTED_FROM}"
assert matrix[-1] == versions.TESTED_UNTIL, f"CI's newest Anki is {matrix[-1]}, the range ends at {versions.TESTED_UNTIL}"

print("ci_matrix_test passed")

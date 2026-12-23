import importlib.util
import json
import time
from pathlib import Path

path = Path(__file__).resolve().parents[1] / "src" / "languages" / "ja" / "__init__.py"
spec = importlib.util.spec_from_file_location("ja", path)
ja = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ja)

# Each text with Migaku's syntax and the text a reader should see. tests/card-readings.test.js checks that
# the card shows the same spaces.
cases = json.loads((Path(__file__).parent / "fixtures" / "japanese-syntax.json").read_text(encoding="utf-8"))
for text, expected in (case for group in cases.values() for case in group):
    actual = ja.remove_syntax(text)
    assert actual == expected, f"{text!r}\nexpected {expected!r}\nactual   {actual!r}"

# A bracket that never closes, before a long text
start = time.perf_counter()
long_text = "<div>街 [注：" + "日本語の文章です。<br>" * 3000
assert ja.remove_syntax(long_text) == long_text
assert time.perf_counter() - start < 1

print("Japanese syntax tests passed")

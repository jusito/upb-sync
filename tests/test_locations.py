"""OC15 part (plan operator-config §6.3, D176, OC-R4): `KNOWN_LOCATIONS` is generated from the own source.

`location_of` names a code location only when it is one of these versioned strings; the generator keeps the file and
the source equal (no drift), and every fixed `location=` literal in the code follows the grammar of the log field.
"""

import ast
import importlib.util
import re

from helpers.paths import ROOT

SCRIPT = ROOT / "scripts/dev/generate_locations.py"


def _generator():
    spec = importlib.util.spec_from_file_location("generate_locations", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_known_locations_match_the_source():
    from upb_sync_core.output.locations import KNOWN_LOCATIONS
    found = _generator().collect(ROOT)
    assert (sorted(found - KNOWN_LOCATIONS), sorted(KNOWN_LOCATIONS - found)) == ([], []), \
        "missing, superfluous: run scripts/dev/generate_locations.py --write"


def test_generator_check_is_clean_and_sees_nested_functions(tmp_path):
    generator = _generator()
    assert generator.main(["--check"]) == 0
    src = tmp_path / "packages/x/src/pkg"
    src.mkdir(parents=True)
    (src / "__init__.py").write_text("def top():\n    def inner():\n        return (i for i in ())\n    return lambda: 1\n")
    (src / "mod.py").write_text("class A:\n    def method(self):\n        pass\n    async def run(self):\n        pass\n")
    assert generator.collect(tmp_path) == {"pkg:<module>", "pkg:top", "pkg:inner", "pkg:<genexpr>", "pkg:<lambda>",
                                           "pkg.mod:<module>", "pkg.mod:method", "pkg.mod:run"}


def test_fixed_location_literals_follow_the_grammar():
    from upb_sync_core.output.log import _LOCATION
    literals = []
    for path in [*ROOT.glob("packages/*/src/**/*.py"), *ROOT.glob("services/*/src/**/*.py"),
                 *ROOT.glob("services/*/scripts/*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.keyword) and node.arg == "location" and isinstance(node.value, ast.Constant):
                literals.append((path.name, node.value.value))
    assert literals and all(isinstance(v, str) and _LOCATION.fullmatch(v) for _, v in literals), literals
    assert not [v for _, v in literals if re.search(r"[^A-Za-z0-9_.:<>]", v)]

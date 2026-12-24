"""unpack/pack round-trip and validation, on a synthetic vehicle file."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

LAB = Path(__file__).resolve().parents[1] / "enforcer_lab"
sys.path.insert(0, str(LAB))
from core import circuits  # noqa: E402

VEHICLE = (
    'PREFIX<vehicle><bodies><body unique_id="1"><components>'
    '<c><o><vp x="0"/>'
    '<microprocessor_definition name="Test One">'
    '<c type="56"><object id="1" script="function onTick() output.setNumber(1, &quot;a&quot;) end"/></c>'
    '<c type="10"><object id="2" e="x+1"/></c>'
    '</microprocessor_definition></o></c>'
    '<c><o><vp x="9"/>'
    '<microprocessor_definition name="Second">'
    '<c type="56"><object id="1" script="local s = \'hi\'"/></c>'
    '</microprocessor_definition></o></c>'
    '</components></body></bodies></vehicle>SUFFIX'
)


class TestCircuits(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.vehicle = self.dir / "v.xml"
        self.vehicle.write_text(VEHICLE, encoding="utf-8")
        self.folder = self.dir / "circuits"

    def tearDown(self):
        self.tmp.cleanup()

    def test_unpack(self):
        out = circuits.unpack(self.vehicle, self.folder)
        self.assertEqual(out, [("1_Test_One", 1, 1), ("2_Second", 1, 0)])
        self.assertIn('"a"', (self.folder / "1_Test_One_script1.lua").read_text(encoding="utf-8"))
        self.assertEqual(json.loads((self.folder / "1_Test_One_formulas.json").read_text(encoding="utf-8")), ["x+1"])

    def test_pack_edits_only_the_micro(self):
        circuits.unpack(self.vehicle, self.folder)
        (self.folder / "1_Test_One_script1.lua").write_text('output.setNumber(1, "b") -- <tag> & stuff', encoding="utf-8")
        (self.folder / "1_Test_One_formulas.json").write_text(json.dumps(["x+2"]), encoding="utf-8")
        target = self.dir / "out.xml"
        changed = circuits.pack(self.vehicle, self.folder, target)
        self.assertEqual(sorted(changed), ["1_Test_One formula 1", "1_Test_One script 1"])
        text = target.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("PREFIX<vehicle>"))
        self.assertTrue(text.endswith("SUFFIX"))
        self.assertIn("&lt;tag&gt;", text)
        self.assertIn("&quot;b&quot;", text)
        self.assertIn('e="x+2"', text)
        self.assertIn("local s = 'hi'", text)  # untouched micro stays as it was

    def test_pack_rejects_wrong_formula_count(self):
        circuits.unpack(self.vehicle, self.folder)
        (self.folder / "1_Test_One_formulas.json").write_text(json.dumps(["x+1", "x+2"]), encoding="utf-8")
        target = self.dir / "out.xml"
        with self.assertRaises(SystemExit):
            circuits.pack(self.vehicle, self.folder, target)
        self.assertFalse(target.exists())

    def test_pack_rejects_oversized_script(self):
        circuits.unpack(self.vehicle, self.folder)
        (self.folder / "1_Test_One_script1.lua").write_text("--" + "x" * 9000, encoding="utf-8")
        with self.assertRaises(SystemExit):
            circuits.pack(self.vehicle, self.folder, self.dir / "out.xml")

    def test_pack_rejects_syntax_error(self):
        from core.luacheck import compiles
        if compiles("probe", "return 1") is None and compiles("probe", "this is not lua(((") is None:
            self.skipTest("lupa is not installed (pip install lupa)")
        circuits.unpack(self.vehicle, self.folder)
        (self.folder / "1_Test_One_script1.lua").write_text("function onTick( broken", encoding="utf-8")
        with self.assertRaises(SystemExit):
            circuits.pack(self.vehicle, self.folder, self.dir / "out.xml")

    def test_unpack_refuses_to_overwrite_vehicle_folder(self):
        with self.assertRaises(SystemExit):
            circuits.unpack(self.vehicle, self.dir)


if __name__ == "__main__":
    unittest.main()

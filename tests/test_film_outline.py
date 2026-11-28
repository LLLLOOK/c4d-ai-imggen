"""四图白模提示词：用上宽下窄的轮廓验证接线与实际横截面。"""
import os
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "stub")]


class Bitmap:
    def GetBw(self):
        return 100

    def GetBh(self):
        return 100

    def GetPixel(self, x, y):
        head = 25 <= y <= 49 and 25 <= x <= 75
        handle = 49 <= y <= 85 and 45 <= x <= 55
        return (60,) * 3 if head or handle else (255,) * 3


class FilmOutlineTest(unittest.TestCase):
    def test_submission(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "ai_imggen.pyp"
            script.write_bytes((ROOT / script.name).read_bytes())
            dialog = runpy.run_path(os.fspath(script))["MainDialog"]
            owner = SimpleNamespace(free_mode=False, ref_paths=["film"],
                                    _ROLE_CN=dialog._ROLE_CN)
            compose = dialog._compose_ref_prompt
            with patch.dict(compose.__globals__, load_bmp=lambda path: Bitmap()):
                text, _ = compose(owner, "修剪毛衣", [0, 1, 2, 3])
                self.assertIn("从距顶约25%延伸至85%", text)
                self.assertIn("距顶37%处，左右边缘约在距左25%和75%", text)
                self.assertIn("距顶73%处，左右边缘约在距左45%和55%", text)
                self.assertLess(text.index("用户原文：修剪毛衣"), text.index("【图1白模轮廓】"))
                for subset in ([1, 2, 3], [0, 2, 3], [0, 1, 2]):
                    self.assertNotIn("【图1白模轮廓】", compose(owner, "", subset)[0])
                owner.free_mode = True
                self.assertEqual(compose(owner, "原文", [0, 1, 2, 3]), ("原文", ""))
            owner.free_mode = False
            with patch.object(Bitmap, "GetPixel", return_value=(30, 45, 60)):
                with patch.dict(compose.__globals__, load_bmp=lambda path: Bitmap()):
                    self.assertNotIn("【图1白模轮廓】", compose(owner, "", [0, 1, 2, 3])[0])


if __name__ == "__main__":
    unittest.main()

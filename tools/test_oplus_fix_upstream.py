import ast
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
OPLUS_FIX = ROOT / "scripts" / "oplus_fix.py"
BUILD_VENDOR = ROOT / "scripts" / "build_vendor.sh"
PATCH_FILE = ROOT / "patches" / "upstream-test95" / "a8859c89-charger-adsp-usb-type.patch"


class TestUpstreamChargerFix(unittest.TestCase):
    def test_patch_applies_and_works_on_mock_adsp(self):
        self.assertTrue(PATCH_FILE.is_file(), f"Missing patch file: {PATCH_FILE}")
        with tempfile.TemporaryDirectory() as td:
            tmp_root = pathlib.Path(td)
            (tmp_root / "scripts").mkdir(parents=True)
            tmp_oplus = tmp_root / "scripts" / "oplus_fix.py"
            tmp_bv = tmp_root / "scripts" / "build_vendor.sh"
            shutil.copy2(OPLUS_FIX, tmp_oplus)
            shutil.copy2(BUILD_VENDOR, tmp_bv)

            chk = subprocess.run(
                ["git", "apply", "--check", str(PATCH_FILE)],
                cwd=tmp_root,
                capture_output=True,
                text=True,
            )
            self.assertEqual(chk.returncode, 0, chk.stderr)
            subprocess.check_call(["git", "apply", str(PATCH_FILE)], cwd=tmp_root)

            src = tmp_oplus.read_text(encoding="utf-8")
            ast.parse(src, filename=str(tmp_oplus))
            self.assertIn("OP13_FW_USB_TYPE_APPLE_BRICK_ID", src)

            bv_src = tmp_bv.read_text(encoding="utf-8")
            self.assertIn("op13_fw_usb_type(resp_msg->value) : resp_msg->value;\t/* op13 */", bv_src)
            bchk = subprocess.run(["bash", "-n", str(tmp_bv)], capture_output=True, text=True)
            self.assertEqual(bchk.returncode, 0, bchk.stderr)

            mock = (
                '#include <../voocphy/oplus_adsp_voocphy.h>\n'
                '#define MODEL_DEBUG_BOARD\t"Debug_Board"\n'
                'static void handle_message(struct battery_chg_dev *bcdev, void *data,\n'
                '\tcase BC_USB_STATUS_GET:\n'
                '\t\tpst = &bcdev->psy_list[PSY_TYPE_USB];\n'
                '\t\tif (validate_message(bcdev, resp_msg, len) &&\n'
                '\t\t    resp_msg->property_id < pst->prop_count) {\n'
                '\t\t\tpst->prop[resp_msg->property_id] = resp_msg->value;\n'
                '\tcase OPLUS_OPCODE_GET_REQ:\n'
                '\t\tpst = &bcdev->oplus_psy;\n'
                '\t\tif (validate_message(bcdev, resp_msg, len) &&\n'
                '\t\t    resp_msg->property_id < pst->prop_count) {\n'
                '\t\t\tpst->prop[resp_msg->property_id] = resp_msg->value;\n'
            )
            mock_root = tmp_root / "mock_vendor"
            target = mock_root / "v2" / "charger_ic" / "oplus_hal_adsp.c"
            target.parent.mkdir(parents=True)
            target.write_text(mock, encoding="utf-8")

            res = subprocess.run(
                [sys.executable, "-I", str(tmp_oplus), str(mock_root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            out = target.read_text(encoding="utf-8")
            self.assertIn("static inline u32 op13_fw_usb_type(u32 v)", out)
            self.assertEqual(
                out.count("op13_fw_usb_type(resp_msg->value) : resp_msg->value;\t/* op13 */"),
                2,
            )

            # Idempotent check
            res2 = subprocess.run(
                [sys.executable, "-I", str(tmp_oplus), str(mock_root)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)
            out2 = target.read_text(encoding="utf-8")
            self.assertEqual(out2.count("static inline u32 op13_fw_usb_type(u32 v)"), 1)


if __name__ == "__main__":
    unittest.main()

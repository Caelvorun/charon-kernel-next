#!/usr/bin/env python3
"""Offline tests for walunt236/op13_kernel_6.18 (6485ec57) staged patches:
1. patches/upstream-walunt236/209073ea-mm-osvelte-rust-ashmem.patch (mm_osvelte Rust ashmem panic fix)
2. patches/upstream-walunt236/3d621493-qcacld-op13-618.patch (OP13 native qcacld 6.18 fix)
3. Security hardening baseline guard (kCFI / SHADOW_CALL_STACK / HARDENED_USERCOPY not disabled)
"""
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parent.parent
PATCH_OSVELTE = REPO / "patches" / "upstream-walunt236" / "209073ea-mm-osvelte-rust-ashmem.patch"
PATCH_QCACLD = REPO / "patches" / "upstream-walunt236" / "3d621493-qcacld-op13-618.patch"
OPLUS_FIX = REPO / "scripts" / "oplus_fix.py"
VENDOR_FIX618 = REPO / "scripts" / "vendor_fix618.py"
CONFIG_GKI = REPO / "tools" / "config_gki.sh"

MOCK_LOWMEM_DBG = """static int iter_ashmem(const void *p, struct file *file, unsigned fd)
{
\tstruct files_acct *acct = (struct files_acct*)p;
\tstruct ashmem_area *asma;

\tif (!file || !file->private_data || !is_ashmem_file(file))
\t\treturn 0;

\tasma = file->private_data;
\tif (!asma->size || !asma->file)
\t\treturn 0;

\tif (acct->show) {
\t\tosvelte_info("inode: %8ld sz: %8zu name: %s",
\t\t\t     file_inode(asma->file)->i_ino, asma->size / SZ_1K,
\t\t\t     asma->name[ASHMEM_NAME_PREFIX_LEN] != '\\0' ?
\t\t\t     asma->name + ASHMEM_NAME_PREFIX_LEN : ASHMEM_NAME_DEF);
\t\treturn 0;
\t}

\tacct->sz += asma->size;
\treturn 0;
}
"""

MOCK_PROC_MEMSTAT = """#ifdef CONFIG_ASHMEM
\tif (is_ashmem_file(file)) {
\t\tstruct ashmem_area *ashmem_data = file->private_data;

\t\tif (ashmem_data->file && ashmem_data->size)
\t\t\tms->ashmem += SIZE_TO_PAGES(ashmem_data->size);
\t\treturn 0;
\t}
#endif /* CONFIG_ASHMEM */
"""

MOCK_QDF_FRAG = """void __qdf_frag_cache_drain(qdf_frag_cache_t *pf_cache)
{
\tstruct page *page;

\tif (!pf_cache->va)
\t\treturn;

\tpage  = virt_to_page(pf_cache->va);
\t__page_frag_cache_drain(page, pf_cache->pagecnt_bias);
\tmemset(pf_cache, 0, sizeof(*pf_cache));
}
"""

MOCK_HDD_CFG80211 = """static int wlan_hdd_cfg80211_set_mon_ch(struct wiphy *wiphy,
\t\t\t\t       struct cfg80211_chan_def *chandef)
{
\treturn 0;
}
static int wrap_get_txpower(struct wiphy *wiphy, struct wireless_dev *wdev,
\t\t\t    unsigned int link_id, int *dbm)
{
\treturn wlan_hdd_cfg80211_get_txpower(wiphy, wdev, link_id, dbm);
}
"""

MOCK_HDD_POWER_H = """int wlan_hdd_cfg80211_get_txpower(struct wiphy *wiphy, struct wireless_dev *wdev, int *dbm);
"""


def apply_patches_in_temp(td: pathlib.Path) -> tuple[pathlib.Path, pathlib.Path]:
    sdir = td / "scripts"
    sdir.mkdir(parents=True)
    shutil.copy2(OPLUS_FIX, sdir / "oplus_fix.py")
    shutil.copy2(VENDOR_FIX618, sdir / "vendor_fix618.py")
    for patch in (PATCH_OSVELTE, PATCH_QCACLD):
        chk = subprocess.run(["git", "apply", "--check", str(patch)],
                             cwd=td, capture_output=True, text=True)
        if chk.returncode != 0:
            raise AssertionError(f"git apply --check failed for {patch.name}: {chk.stderr}")
        app = subprocess.run(["git", "apply", str(patch)],
                             cwd=td, capture_output=True, text=True)
        if app.returncode != 0:
            raise AssertionError(f"git apply failed for {patch.name}: {app.stderr}")
    return sdir / "oplus_fix.py", sdir / "vendor_fix618.py"


class TestWaluntWifiOsvelte(unittest.TestCase):
    def test_patches_apply_compile_and_fix_mocks(self):
        with tempfile.TemporaryDirectory() as td_str:
            td = pathlib.Path(td_str)
            oplus_fix, vendor_fix618 = apply_patches_in_temp(td)
            for p in (oplus_fix, vendor_fix618):
                res = subprocess.run([sys.executable, "-m", "py_compile", str(p)],
                                     capture_output=True, text=True)
                self.assertEqual(res.returncode, 0, res.stderr)

            # 1. Test mm_osvelte Rust ashmem panic fix + idempotency
            mock_tree = td / "mock"
            d = mock_tree / "mm_osvelte"
            d.mkdir(parents=True)
            lowmem = d / "lowmem-dbg.c"
            memstat = d / "proc-memstat.c"
            lowmem.write_text(MOCK_LOWMEM_DBG, encoding="utf-8")
            memstat.write_text(MOCK_PROC_MEMSTAT, encoding="utf-8")

            r1 = subprocess.run([sys.executable, str(oplus_fix), str(mock_tree)],
                                capture_output=True, text=True)
            self.assertEqual(r1.returncode, 0, r1.stderr)
            lowmem_after1 = lowmem.read_text(encoding="utf-8")
            memstat_after1 = memstat.read_text(encoding="utf-8")
            self.assertNotIn("asma = file->private_data", lowmem_after1)
            self.assertNotIn("ashmem_data = file->private_data", memstat_after1)
            self.assertIn("6.18 Rust ashmem private_data", lowmem_after1)
            self.assertIn("6.18 Rust ashmem private_data", memstat_after1)

            r2 = subprocess.run([sys.executable, str(oplus_fix), str(mock_tree)],
                                capture_output=True, text=True)
            self.assertEqual(r2.returncode, 0, r2.stderr)
            self.assertEqual(lowmem.read_text(encoding="utf-8"), lowmem_after1)
            self.assertEqual(memstat.read_text(encoding="utf-8"), memstat_after1)

            # 2. Test OP13 native qcacld 6.18 fix + idempotency
            qdf = mock_tree / "qdf/linux/src/qdf_nbuf_frag.c"
            hdd = mock_tree / "core/hdd/src/wlan_hdd_cfg80211.c"
            pwr = mock_tree / "core/hdd/inc/wlan_hdd_power.h"
            for p in (qdf, hdd, pwr):
                p.parent.mkdir(parents=True, exist_ok=True)
            qdf.write_text(MOCK_QDF_FRAG, encoding="utf-8")
            hdd.write_text(MOCK_HDD_CFG80211, encoding="utf-8")
            pwr.write_text(MOCK_HDD_POWER_H, encoding="utf-8")

            r3 = subprocess.run([sys.executable, str(vendor_fix618), str(mock_tree)],
                                capture_output=True, text=True)
            self.assertEqual(r3.returncode, 0, r3.stderr)
            qdf_after1 = qdf.read_text(encoding="utf-8")
            hdd_after1 = hdd.read_text(encoding="utf-8")
            self.assertIn("page_frag_cache_drain(pf_cache);", qdf_after1)
            self.assertIn("struct net_device *dev,", hdd_after1)
            self.assertIn("return wlan_hdd_cfg80211_get_txpower(wiphy, wdev, dbm);", hdd_after1)

            r4 = subprocess.run([sys.executable, str(vendor_fix618), str(mock_tree)],
                                capture_output=True, text=True)
            self.assertEqual(r4.returncode, 0, r4.stderr)
            self.assertEqual(qdf.read_text(encoding="utf-8"), qdf_after1)
            self.assertEqual(hdd.read_text(encoding="utf-8"), hdd_after1)

    def test_security_hardening_not_disabled(self):
        text = CONFIG_GKI.read_text(encoding="utf-8")
        for opt in ("-d CFI", "-d CFI_CLANG", "-d SHADOW_CALL_STACK", "-d HARDENED_USERCOPY"):
            self.assertNotIn(opt, text, f"hardening option disabled in config_gki.sh: {opt}")


if __name__ == "__main__":
    unittest.main()

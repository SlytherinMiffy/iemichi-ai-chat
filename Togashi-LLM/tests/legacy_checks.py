"""文ごとの裏付け確認・安全確認の再確認より前の呼び出し順を確かめるテスト用。"""
from unittest.mock import patch


def disable_new_checks(testcase):
    for name in ("pipeline.SUPPORT_CHECK", "pipeline.GUARD_RECHECK"):
        patcher = patch(name, False)
        patcher.start()
        testcase.addCleanup(patcher.stop)

"""Worker 模式选择不执行真实队列或模型调用。"""

from unittest.mock import patch

import pytest

from aicrypto.services import analysis_worker


@pytest.mark.parametrize("mode", ["single", "multi"])
def test_once_selects_explicit_processor(mode):
    with (
        patch.object(analysis_worker, "get_settings") as settings,
        patch.object(analysis_worker, "configure_logging"),
        patch.object(analysis_worker, "process_one", return_value=False) as single,
        patch.object(analysis_worker, "process_one_multi", return_value=False) as multi,
        patch.object(analysis_worker.time, "sleep") as sleep,
    ):
        analysis_worker.main(["--mode", mode, "--once"])
    chosen, unused = (single, multi) if mode == "single" else (multi, single)
    chosen.assert_called_once_with(settings.return_value)
    unused.assert_not_called()
    sleep.assert_not_called()


def test_default_stays_single_agent():
    with (
        patch.object(analysis_worker, "get_settings"),
        patch.object(analysis_worker, "configure_logging"),
        patch.object(analysis_worker, "process_one", return_value=True) as single,
        patch.object(analysis_worker, "process_one_multi") as multi,
    ):
        analysis_worker.main(["--once"])
    single.assert_called_once()
    multi.assert_not_called()


def test_invalid_mode_exits_before_loading_configuration():
    with (
        patch.object(analysis_worker, "get_settings") as settings,
        pytest.raises(SystemExit) as exc,
    ):
        analysis_worker.main(["--mode", "invalid"])
    assert exc.value.code == 2
    settings.assert_not_called()

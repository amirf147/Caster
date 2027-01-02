from unittest import TestCase
from unittest.mock import MagicMock, patch

from castervoice.lib.ctrl import configure_engine


class TestEngineConfigLateSleepTimer(TestCase):

    def _make_config(self, mic_sleep_timer_on=True, mic_sleep_timer=300, mic_mode="on"):
        engine = MagicMock()
        engine.name = "kaldi"
        timer = MagicMock()
        engine.create_timer.return_value = timer

        modes_manager = MagicMock()
        modes_manager.get_mic_mode.return_value = mic_mode

        fake_nexus = MagicMock()
        fake_nexus.engine_modes_manager = modes_manager

        fake_settings = {
            "engine": {
                "mic_sleep_timer_on": mic_sleep_timer_on,
                "mic_sleep_timer": mic_sleep_timer,
                "default_mic": False,
                "default_engine_mode": False,
            }
        }

        with patch.object(configure_engine, "get_current_engine", return_value=engine), \
             patch.object(configure_engine, "register_recognition_callback") as reg_cb, \
             patch.object(configure_engine, "Observer"), \
             patch.object(configure_engine.settings, "SETTINGS", fake_settings), \
             patch.object(configure_engine.time, "monotonic", return_value=100.0), \
             patch("castervoice.lib.control.nexus", return_value=fake_nexus):
            cfg = configure_engine.EngineConfigLate()

        return cfg, engine, timer, modes_manager, reg_cb

    def test_timer_uses_bounded_check_interval(self):
        cfg, engine, timer, _, reg_cb = self._make_config(mic_sleep_timer=300)
        engine.create_timer.assert_called_once_with(callback=cfg._sleep_timer, interval=5)
        timer.start.assert_called_once_with()
        reg_cb.assert_called_once_with(function=cfg._reset_sleep_timer)

    def test_small_timeout_uses_timeout_as_interval(self):
        cfg, engine, _, _, _ = self._make_config(mic_sleep_timer=2)
        engine.create_timer.assert_called_once_with(callback=cfg._sleep_timer, interval=2)

    def test_reset_updates_deadline_without_sleep_or_timer_restart(self):
        cfg, _, timer, _, _ = self._make_config(mic_sleep_timer=300)
        timer.reset_mock()

        with patch.object(configure_engine.time, "monotonic", return_value=250.0), \
             patch.object(configure_engine.time, "sleep") as mock_sleep:
            cfg._reset_sleep_timer(words=["test"])

        self.assertEqual(cfg._last_activity_time, 250.0)
        timer.stop.assert_not_called()
        timer.start.assert_not_called()
        mock_sleep.assert_not_called()

    def test_sleep_timer_waits_for_full_inactivity_window(self):
        cfg, _, _, modes_manager, _ = self._make_config(mic_sleep_timer=300)
        modes_manager.set_mic_mode.reset_mock()

        with patch.object(configure_engine.time, "monotonic", return_value=399.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_not_called()

        with patch.object(configure_engine.time, "monotonic", return_value=400.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_called_with("sleeping")

    def test_reset_extends_inactivity_deadline(self):
        cfg, _, _, modes_manager, _ = self._make_config(mic_sleep_timer=300)
        modes_manager.set_mic_mode.reset_mock()

        with patch.object(configure_engine.time, "monotonic", return_value=200.0):
            cfg._reset_sleep_timer()

        with patch.object(configure_engine.time, "monotonic", return_value=450.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_not_called()

        with patch.object(configure_engine.time, "monotonic", return_value=500.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_called_once_with("sleeping")

    def test_external_wake_starts_fresh_inactivity_window(self):
        cfg, _, _, modes_manager, _ = self._make_config(mic_sleep_timer=300)
        modes_manager.set_mic_mode.reset_mock()

        # Mic sleeps externally or via timer tick.
        modes_manager.get_mic_mode.return_value = "sleeping"
        with patch.object(configure_engine.time, "monotonic", return_value=500.0):
            cfg._sleep_timer()
        self.assertFalse(cfg._was_mic_on)

        # Mic wakes externally without a recognition callback.
        modes_manager.get_mic_mode.return_value = "on"
        with patch.object(configure_engine.time, "monotonic", return_value=600.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_not_called()
        self.assertTrue(cfg._was_mic_on)
        self.assertEqual(cfg._last_activity_time, 600.0)

        # Does not sleep until a full new window passes.
        with patch.object(configure_engine.time, "monotonic", return_value=899.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_not_called()

        with patch.object(configure_engine.time, "monotonic", return_value=900.0):
            cfg._sleep_timer()
        modes_manager.set_mic_mode.assert_called_once_with("sleeping")

    def test_disabled_sleep_timer_registers_nothing(self):
        cfg, engine, _, _, reg_cb = self._make_config(mic_sleep_timer_on=False)
        self.assertIsNone(cfg.sleep_timer)
        engine.create_timer.assert_not_called()
        reg_cb.assert_not_called()

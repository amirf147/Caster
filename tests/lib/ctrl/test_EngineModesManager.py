from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from castervoice.lib.ctrl.mgr.engine_manager import EngineModesManager


class mockExclusiveManager():
    def __init__(self, on_set_mode=None):
        self._on_set_mode = on_set_mode

    def set_mode(self, mode, modetype):
        if self._on_set_mode is not None:
            self._on_set_mode(mode, modetype)


class _FakeNatlink(object):
    def __init__(self, states=None, on_set=None):
        self._states = iter(states or [])
        self.set_calls = []
        self._on_set = on_set

    def getMicState(self):
        return next(self._states)

    def setMicState(self, mode):
        self.set_calls.append(mode)
        if self._on_set is not None:
            self._on_set(mode)


@contextmanager
def _natlink_env(fake_natlink):
    with patch(
        "castervoice.lib.ctrl.mgr.engine_manager.get_current_engine",
        return_value=SimpleNamespace(name="natlink"),
    ), patch("castervoice.lib.ctrl.mgr.engine_manager.natlink", fake_natlink):
        yield


class TestEngineModesManager(TestCase):
    def setUp(self):
        self._manager = EngineModesManager(mockExclusiveManager())

    def test_set_engine_mode(self):
        self._manager.set_engine_mode(mode="numbers", state=True)
        self.assertEqual("numbers", self._manager.get_engine_mode())

    def test_get_previous_engine_state(self):
        self._manager.set_engine_mode(mode="spell", state=True)
        self._manager.set_engine_mode(mode="dictation", state=True)
        self.assertEqual("spell", self._manager.previous_engine_state)

    def test_restore_previous_engine_mode(self):
        self._manager.set_engine_mode(mode="spell", state=True)
        self._manager.set_engine_mode(mode="dictation", state=True)
        self._manager.set_engine_mode(state=False)
        self.assertEqual("spell", self._manager.get_engine_mode())

    def test_fail_engine_mode_change(self):
        self._manager.set_engine_mode(mode="numbers", state=True)
        self._manager.set_engine_mode(state=True)
        self.assertEqual("numbers", self._manager.get_engine_mode())

    def test_fail_invalid_mode(self):
        self._manager.set_engine_mode(mode="invalid", state=True)
        self.assertNotEqual("invalid", self._manager.get_engine_mode())

    def test_set_mic_mode(self):
        self._manager.set_mic_mode(mode="sleeping")
        self.assertEqual("sleeping", self._manager.get_mic_mode())

    def test_mic_listener_lifecycle_and_validation(self):
        with self.assertRaises(TypeError):
            self._manager.add_mic_listener(None)
        with self.assertRaises(TypeError):
            self._manager.add_mic_listener("not_callable")

        events = []
        self._manager.add_mic_listener(events.append)
        self._manager.add_mic_listener(events.append)  # deduplicated

        self._manager.set_mic_mode("sleeping")
        self._manager.set_mic_mode("on")
        self._manager.set_mic_mode("on")
        self._manager.set_mic_mode("invalid")
        self._manager.set_mic_mode("off")  # invalid on non-natlink engines
        self.assertEqual(["sleeping", "on", "on"], events)

        self._manager.remove_mic_listener(events.append)
        self._manager.remove_mic_listener(events.append)  # idempotent
        self._manager.set_mic_mode("sleeping")
        self.assertEqual(["sleeping", "on", "on"], events)

    def test_mic_listener_isolation_and_reentrant_removal(self):
        events = []

        def broken(mode):
            raise RuntimeError("listener failure")

        def one_shot(mode):
            events.append(("one_shot", mode))
            self._manager.remove_mic_listener(one_shot)

        def persistent(mode):
            events.append(("persistent", mode))

        self._manager.add_mic_listener(broken)
        self._manager.add_mic_listener(one_shot)
        self._manager.add_mic_listener(persistent)

        self._manager.set_mic_mode("sleeping")
        self._manager.set_mic_mode("on")
        self.assertEqual("on", self._manager.get_mic_mode())
        self.assertEqual(
            [("one_shot", "sleeping"), ("persistent", "sleeping"), ("persistent", "on")],
            events,
        )

    def test_mic_listeners_notified_after_exclusivity_update(self):
        call_order = []
        exclusive = mockExclusiveManager(
            on_set_mode=lambda mode, modetype: call_order.append(("exclusive", mode))
        )
        manager = EngineModesManager(exclusive)
        manager.add_mic_listener(lambda mode: call_order.append(("listener", mode)))

        manager.set_mic_mode("sleeping")
        self.assertEqual([("exclusive", "sleeping"), ("listener", "sleeping")], call_order)

    def test_natlink_set_mic_mode_order_and_off_mode(self):
        call_order = []
        fake_natlink = _FakeNatlink(on_set=lambda mode: call_order.append(("natlink", mode)))
        exclusive = mockExclusiveManager(
            on_set_mode=lambda mode, modetype: call_order.append(("exclusive", mode))
        )

        with _natlink_env(fake_natlink):
            manager = EngineModesManager(exclusive)
            manager.add_mic_listener(lambda mode: call_order.append(("listener", mode)))
            manager.set_mic_mode("off")

        self.assertEqual(
            [("natlink", "off"), ("exclusive", "off"), ("listener", "off")],
            call_order,
        )

    def test_natlink_sync_mode_notifications(self):
        events = []
        fake_natlink = _FakeNatlink(states=["on", "on", "sleeping"])

        with _natlink_env(fake_natlink):
            manager = EngineModesManager(mockExclusiveManager())
            manager.add_mic_listener(events.append)

            # Initial sync notifies without writing back to natlink
            manager._sync_mode()
            self.assertEqual("on", manager.get_mic_mode())
            self.assertEqual(["on"], events)
            self.assertEqual([], fake_natlink.set_calls)

            # Unchanged poll does not re-notify; external change routes through set_mic_mode
            manager._sync_mode()
            self.assertEqual(["on"], events)
            manager._sync_mode()
            self.assertEqual("sleeping", manager.get_mic_mode())
            self.assertEqual(["on", "sleeping"], events)
            self.assertEqual(["sleeping"], fake_natlink.set_calls)

        # Initial "disabled" state is stored without notifying until a valid mode arrives
        disabled_events = []
        with _natlink_env(_FakeNatlink(states=["disabled", "on"])):
            manager = EngineModesManager(mockExclusiveManager())
            manager.add_mic_listener(disabled_events.append)

            manager._sync_mode()
            self.assertEqual("disabled", manager.get_mic_mode())
            self.assertEqual([], disabled_events)

            manager._sync_mode()
            self.assertEqual("on", manager.get_mic_mode())
            self.assertEqual(["on"], disabled_events)

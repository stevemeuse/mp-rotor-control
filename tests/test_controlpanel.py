import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFocusEvent  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from rotor_control.controlpanel import BearingEdit  # noqa: E402

app = QApplication.instance() or QApplication([])


def focus_in(box, reason=Qt.FocusReason.MouseFocusReason):
    box.focusInEvent(QFocusEvent(QEvent.Type.FocusIn, reason))


def focus_out(box):
    box.focusOutEvent(QFocusEvent(QEvent.Type.FocusOut, Qt.FocusReason.MouseFocusReason))


class BearingEditTests(unittest.TestCase):
    def test_click_empties_the_box_and_shows_the_old_bearing_greyed(self):
        b = BearingEdit()
        b.setValue(55)
        focus_in(b)
        self.assertEqual(b.text(), "")
        self.assertEqual(b.placeholderText(), "55°")
        self.assertEqual(b.value(), 55)          # empty still means the old bearing (Enter/Turn)

    def test_left_empty_the_old_bearing_comes_back(self):
        b = BearingEdit()
        b.setValue(55)
        focus_in(b)
        focus_out(b)
        self.assertEqual(b.text(), "55°")

    def test_typed_bearing_replaces_it(self):
        b = BearingEdit()
        b.setValue(55)
        focus_in(b, Qt.FocusReason.TabFocusReason)
        b.insert("270")
        self.assertEqual(b.value(), 270)
        focus_out(b)
        self.assertEqual(b.text(), "270°")

    def test_window_regaining_focus_does_not_clear(self):
        b = BearingEdit()
        b.setValue(55)
        focus_in(b, Qt.FocusReason.ActiveWindowFocusReason)
        self.assertEqual(b.text(), "55°")

    def test_arrows_step_from_the_old_bearing(self):
        b = BearingEdit()
        b.setValue(359)
        focus_in(b)
        b._step(1)
        self.assertEqual(b.text(), "0°")

    def test_click_on_focused_box_clears_a_finished_bearing_only(self):
        b = BearingEdit()
        b.show()
        b.setFocus(Qt.FocusReason.ActiveWindowFocusReason)   # focused without clearing, e.g. after Enter
        app.processEvents()
        if not b.hasFocus():
            self.skipTest("no focus on this platform")
        b.setValue(270)
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)
        self.assertEqual(b.text(), "")
        b.insert("27")
        QTest.mouseClick(b, Qt.MouseButton.LeftButton)       # mid-typing: just moves the cursor
        self.assertEqual(b.text(), "27")
        b.hide()


if __name__ == "__main__":
    unittest.main()

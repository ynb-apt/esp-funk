"""Small controls that Qt does not offer like this."""
from PySide6 import QtCore, QtGui, QtWidgets
from PySide6.QtCore import Qt

from . import i18n, look
from .i18n import tr
from .look import AMBER, BLACK, FAINT, LINE, RAISED, RED, SOFT, TEXT, icon, num


def label(text="", role=None, wrap=False):
    w = QtWidgets.QLabel(text, wordWrap=wrap)
    if role:
        w.setProperty("role", role)
    return w


class Elided(QtWidgets.QLabel):
    """Single-line label that ends in … when space is short."""

    def __init__(self, text="", role=None):
        super().__init__()
        if role:
            self.setProperty("role", role)
        self.setText(text)

    def setText(self, text):
        self.full = text
        self._fit()
        self.updateGeometry()

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._fit()

    def _fit(self):
        super().setText(self.fontMetrics().elidedText(self.full, Qt.TextElideMode.ElideRight, self.width()))

    def sizeHint(self):
        return QtCore.QSize(self.fontMetrics().horizontalAdvance(self.full) + 4, self.fontMetrics().height() + 2)

    def minimumSizeHint(self):
        return QtCore.QSize(10, self.fontMetrics().height() + 2)


def button(text="", kind=None, icon_name=None, tip="", on=None, checkable=False, color=TEXT):
    b = QtWidgets.QPushButton(text, checkable=checkable)
    if kind:
        b.setProperty("kind", kind)
    if icon_name:
        b.setIcon(icon(icon_name, color))
        b.setIconSize(QtCore.QSize(20, 20))
        if not text:
            b.setFixedSize(38, 38)
            b.setStyleSheet("padding: 0;")
            b.setAccessibleName(tip.split("\n")[0])
    b.setToolTip(tip)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)               # the frame should only appear when the keyboard is used
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if on:
        (b.toggled if checkable else b.clicked).connect(lambda *a: on(*a) if checkable else on())
    return b


def line(vertical=False):
    f = QtWidgets.QFrame()
    f.setProperty("role", "line")
    f.setFixedWidth(1) if vertical else f.setFixedHeight(1)
    return f


def row(*items, spacing=8, margins=(0, 0, 0, 0)):
    """Horizontal layout of widgets; numbers are gaps, None fills the rest."""
    box = QtWidgets.QHBoxLayout()
    box.setSpacing(spacing)
    box.setContentsMargins(*margins)
    for x in items:
        if x is None:
            box.addStretch(1)
        elif isinstance(x, int):
            box.addSpacing(x)
        elif isinstance(x, QtWidgets.QLayout):
            box.addLayout(x)
        else:
            box.addWidget(x)
    return box


class Flow(QtWidgets.QLayout):
    """Puts items side by side and wraps when there is not enough room."""

    def __init__(self, gap=22, line_gap=8):
        super().__init__()
        self.items, self.gap, self.line_gap = [], gap, line_gap

    def addItem(self, item):
        self.items.append(item)

    def count(self):
        return len(self.items)

    def itemAt(self, i):
        return self.items[i] if 0 <= i < len(self.items) else None

    def takeAt(self, i):
        return self.items.pop(i) if 0 <= i < len(self.items) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._place(QtCore.QRect(0, 0, width, 0), False)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._place(rect, True)

    def minimumSize(self):
        size = QtCore.QSize()
        for item in self.items:
            if not item.isEmpty():
                size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return size + QtCore.QSize(m.left() + m.right(), m.top() + m.bottom())

    sizeHint = minimumSize

    def _place(self, rect, move):
        m = self.contentsMargins()
        area = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x, y, tall = area.x(), area.y(), 0
        for item in self.items:
            if item.isEmpty():
                continue
            size = item.sizeHint()
            if x > area.x() and x + size.width() > area.right() + 1:
                x, y, tall = area.x(), y + tall + self.line_gap, 0
            if move:
                item.setGeometry(QtCore.QRect(QtCore.QPoint(x, y), size))
            x, tall = x + size.width() + self.gap, max(tall, size.height())
        return y + tall - rect.y() + m.bottom()


class Wrap(QtWidgets.QWidget):
    """A row of widgets that continues on the next line when it gets too wide."""

    def __init__(self, *widgets, gap=6):
        super().__init__()
        flow = Flow(gap, gap)
        flow.setContentsMargins(0, 0, 0, 0)
        for w in widgets:
            flow.addWidget(w)
        self.setLayout(flow)
        policy = QtWidgets.QSizePolicy(QtWidgets.QSizePolicy.Policy.Preferred, QtWidgets.QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)


class Field(QtWidgets.QWidget):
    """Control with a small caption above it."""

    def __init__(self, caption, *items, tip=""):
        super().__init__()
        self.caption = label(caption, "caption")
        self.caption.setToolTip(tip)
        box = QtWidgets.QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(3)
        box.addWidget(self.caption)
        inner = row(*items, None)
        inner.addStrut(38)                                  # sliders and buttons on one line
        inner.setSizeConstraint(QtWidgets.QLayout.SizeConstraint.SetMinimumSize)
        box.addLayout(inner, 1)


class Switch(QtWidgets.QAbstractButton):
    def __init__(self, on=None, checked=False, tip=""):
        super().__init__(checkable=True, checked=checked)
        self.setFixedSize(40, 24)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setToolTip(tip)
        if on:
            self.toggled.connect(on)

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        on = self.isChecked()
        p.setPen(QtGui.QPen(QtGui.QColor(AMBER if on or self.hasFocus() else "#5a5a5a"), 1.4))
        p.setBrush(QtGui.QColor(AMBER if on else BLACK))
        p.drawRoundedRect(QtCore.QRectF(1, 2, 38, 20), 10, 10)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(BLACK if on else SOFT))
        p.drawEllipse(QtCore.QPointF(29 if on else 11, 12), 6, 6)


class Segments(QtWidgets.QFrame):
    """Several choices side by side, exactly one is selected."""

    picked = QtCore.Signal(object)

    def __init__(self, options=(), on=None):
        super().__init__()
        self.setProperty("role", "parts")
        self.setSizePolicy(QtWidgets.QSizePolicy.Policy.Maximum, QtWidgets.QSizePolicy.Policy.Fixed)
        self.box = QtWidgets.QHBoxLayout(self)
        self.box.setContentsMargins(2, 2, 2, 2)
        self.box.setSpacing(1)
        self.group = QtWidgets.QButtonGroup(self)
        self.options = []
        self.set_options(options)
        if on:
            self.picked.connect(on)

    def set_options(self, options):
        options = [(*o, "")[:3] for o in options]           # (text, value, explanation)
        if options == self.options:
            return
        self.options = options
        for b in self.group.buttons():
            self.group.removeButton(b)
            self.box.removeWidget(b)
            b.deleteLater()
        for text, value, tip in options:
            b = button(text, "part", tip=tip, checkable=True)
            b.clicked.connect(lambda _=False, v=value: self.picked.emit(v))
            self.group.addButton(b)
            self.box.addWidget(b)

    def select(self, value):
        for b, (_, v, _) in zip(self.group.buttons(), self.options):
            if v == value:
                b.setChecked(True)


class Dial(QtWidgets.QWidget):
    """Large frequency display. The wheel or a click changes the digit under the pointer, “MHz” opens the input."""

    changed = QtCore.Signal(float)
    rejected = QtCore.Signal(str)

    def __init__(self):
        super().__init__()
        self.hz, self.low, self.high, self.fine, self.active = 2_437e6, 0.0, 1e10, False, True
        self.hover = None
        self.wheel = 0
        self.setMouseTracking(True)
        self.setToolTip(tr("The mouse wheel changes the digit under the pointer, and so does a click on its upper or "
                           "lower half.\nTo type a frequency, click “MHz” or press F."))
        self.big, self.small = self.font(), self.font()
        self.big.setPixelSize(46)
        self.big.setWeight(QtGui.QFont.Weight.Light)
        self.small.setPixelSize(28)
        self.small.setWeight(QtGui.QFont.Weight.Light)
        self.edit = QtWidgets.QLineEdit(self, visible=False, placeholderText=tr("e.g. 2437 or 1883.52"))
        self.edit.setStyleSheet("font-size: 26px; padding: 6px 12px;")
        self.edit.returnPressed.connect(self._commit)
        self.edit.editingFinished.connect(self.edit.hide)
        QtGui.QShortcut(Qt.Key.Key_Escape, self.edit, self.edit.hide, context=Qt.ShortcutContext.WidgetShortcut)
        self._cells()

    def set(self, hz, fine=None):
        fine = self.fine if fine is None else fine
        if (hz, fine) != (self.hz, self.fine):
            wide = fine != self.fine
            self.hz, self.fine = hz, fine
            self._cells()
            if wide:
                self.updateGeometry()
            self.update()

    def _cells(self):
        """One cell per character: (x, width, character, value of the place in Hz or None, small)."""
        text = num(self.hz / 1e6, 5 if self.fine else 3)
        whole = text.index(i18n.decimal)
        big, small = QtGui.QFontMetrics(self.big), QtGui.QFontMetrics(self.small)
        digit = max(big.horizontalAdvance(c) for c in "0123456789")
        tiny = max(small.horizontalAdvance(c) for c in "0123456789")
        self.cells, x = [], 0
        for i, c in enumerate(text):
            place = whole - i - (1 if i < whole else 0)     # power of ten in MHz
            is_small = i > whole + 3
            w = big.horizontalAdvance(c) if c == i18n.decimal else tiny if is_small else digit
            self.cells.append((x, w, c, None if c == i18n.decimal else 10.0 ** (place + 6), is_small))
            x += w
        self.unit_x = x + 10

    def sizeHint(self):
        return QtCore.QSize(self.unit_x + 44, 60)

    minimumSizeHint = sizeHint

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        base = 45
        for i, (x, w, c, _, small) in enumerate(self.cells):
            hot = i == self.hover and self.active
            p.setPen(QtGui.QColor(AMBER if hot else SOFT if small else TEXT))
            p.setFont(self.small if small else self.big)
            p.drawText(QtCore.QPointF(x + (w - p.fontMetrics().horizontalAdvance(c)) / 2, base), c)
            if hot:
                p.setBrush(QtGui.QColor(AMBER))
                p.setPen(Qt.PenStyle.NoPen)
                m = x + w / 2
                for y, d in ((5, -4), (54, 4)):
                    p.drawPolygon(QtGui.QPolygonF([QtCore.QPointF(m - 5, y), QtCore.QPointF(m + 5, y),
                                                   QtCore.QPointF(m, y + d)]))
        unit = QtGui.QFont(self.font())
        unit.setPixelSize(17)
        p.setFont(unit)
        p.setPen(QtGui.QColor(AMBER if self.hover == "unit" and self.active else SOFT))
        p.drawText(QtCore.QPointF(self.unit_x, base), "MHz")

    def _at(self, pos):
        if pos.x() >= self.unit_x - 4:
            return "unit" if pos.x() < self.unit_x + 44 else None
        return next((i for i, (x, w, _, weight, _) in enumerate(self.cells)
                     if weight and x <= pos.x() < x + w), None)

    def mouseMoveEvent(self, ev):
        at = self._at(ev.position())
        if at != self.hover:
            self.hover = at
            self.setCursor(Qt.CursorShape.PointingHandCursor if at is not None else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, _):
        self.hover = None
        self.update()

    def wheelEvent(self, ev):
        ev.accept()
        at = self._at(ev.position())
        self.wheel += ev.angleDelta().y()
        steps, self.wheel = int(self.wheel / 120), self.wheel - int(self.wheel / 120) * 120
        if steps and isinstance(at, int):
            self._step(steps * self.cells[at][3])

    def mousePressEvent(self, ev):
        at = self._at(ev.position())
        if at == "unit":
            self.enter()
        elif at is not None:
            self._step(self.cells[at][3] * (1 if ev.position().y() < 30 else -1))

    def _step(self, hz):
        if self.active and self.low <= self.hz + hz <= self.high:
            self.changed.emit(self.hz + hz)

    def enter(self):
        if not self.active:
            return
        self.edit.setGeometry(0, 4, self.width(), 48)
        self.edit.setText(num(self.hz / 1e6, 5 if self.fine else 3))
        self.edit.selectAll()
        self.edit.show()
        self.edit.setFocus()

    def _commit(self):
        hz = look.parse_mhz(self.edit.text())
        self.edit.hide()
        if hz is None:
            self.rejected.emit(tr("I did not understand that. Enter the frequency in MHz, for example 1883.52."))
        elif not self.low <= hz <= self.high:
            self.rejected.emit(tr("This receiver covers {low} to {high} MHz.", low=num(self.low / 1e6),
                                  high=num(self.high / 1e6)))
        else:
            self.changed.emit(hz)


class Meter(QtWidgets.QWidget):
    """Level of the chosen channel above the noise."""

    TOP = 50

    def __init__(self):
        super().__init__()
        self.value, self.overload = None, False
        self.setMinimumSize(110, 40)
        self.setMaximumSize(170, 40)
        self.setToolTip(tr("How far the signal on the chosen frequency rises above the noise.\n"
                           "10 dB more means ten times the power."))

    def sizeHint(self):
        return self.maximumSize()

    def set(self, value, overload=False):
        value = None if value is None else round(value)
        if (value, overload) != (self.value, self.overload):
            self.value, self.overload = value, overload
            self.update()

    def paintEvent(self, _):
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        box = QtCore.QRectF(0, 0, self.width(), 22)
        font = QtGui.QFont(self.font())
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QtGui.QColor(FAINT))
        p.drawText(box, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tr("Signal"))
        font.setPixelSize(15)
        p.setFont(font)
        p.setPen(QtGui.QColor(RED if self.overload else TEXT))
        text = "–" if self.value is None else tr("overload") if self.overload else f"{max(0, self.value)} dB"
        p.drawText(box, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, text)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor("#262626"))
        p.drawRoundedRect(QtCore.QRectF(0, 28, self.width(), 4), 2, 2)
        share = min(1.0, max(0, self.value or 0) / self.TOP)
        if share > 0.01:
            p.setBrush(QtGui.QColor(RED if self.overload else AMBER))
            p.drawRoundedRect(QtCore.QRectF(0, 28, self.width() * share, 4), 2, 2)


class RecordButton(QtWidgets.QPushButton):
    """Red dot; shows the elapsed time while recording."""

    def __init__(self, text):
        super().__init__(text, checkable=True)
        self.setIconSize(QtCore.QSize(14, 14))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumWidth(126)
        self.dots = []
        for square in (False, True):
            pix = QtGui.QPixmap(42, 42)
            pix.fill(Qt.GlobalColor.transparent)
            p = QtGui.QPainter(pix)
            p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(RED))
            p.drawRoundedRect(6, 6, 30, 30, 5, 5) if square else p.drawEllipse(3, 3, 36, 36)
            p.end()
            self.dots.append(QtGui.QIcon(pix))
        self.setIcon(self.dots[0])
        self.toggled.connect(lambda on: self.setIcon(self.dots[on]))


class Toast(QtWidgets.QFrame):
    """Short message at the bottom, with a button if wanted."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setStyleSheet(f"QFrame {{ background: #1c1c1c; border: 1px solid #3a3a3a; border-radius: 12px; }}"
                           f"QLabel {{ background: transparent; border: none; }}"
                           f"QPushButton {{ color: {AMBER}; background: transparent; font-weight: 600; }}")
        self.text = QtWidgets.QLabel(wordWrap=True)
        self.act = button("", "flat")
        self.act.clicked.connect(self._acted)
        self.setLayout(row(self.text, self.act, margins=(16, 9, 9, 9)))
        self.timer = QtCore.QTimer(self, singleShot=True, timeout=self.hide)
        self.run = None
        parent.installEventFilter(self)
        self.hide()

    def say(self, text, action="", run=None, seconds=5):
        self.text.setText(text)
        self.act.setText(action)
        self.act.setVisible(bool(action))
        self.run = run
        self.text.setMinimumWidth(min(520, self.text.fontMetrics().horizontalAdvance(text) + 6,
                                      max(200, self.parent().width() - 240)))
        self._place()
        self.show()
        self.raise_()
        self.timer.start(int(1000 * (seconds + (3 if action else 0))))

    def _acted(self):
        self.hide()
        if self.run:
            self.run()

    def _place(self):
        self.setMaximumWidth(max(240, self.parent().width() - 40))
        self.adjustSize()
        self.move((self.parent().width() - self.width()) // 2, self.parent().height() - self.height() - 18)

    def eventFilter(self, obj, ev):
        if ev.type() == QtCore.QEvent.Type.Resize and self.isVisible():
            self._place()
        return False


class SignalDelegate(QtWidgets.QStyledItemDelegate):
    """Row with name, frequency, details and a bar for the strength."""

    def sizeHint(self, *_):
        return QtCore.QSize(200, 62)

    def paint(self, p, option, index):
        d = index.data(Qt.ItemDataRole.UserRole)
        r = QtCore.QRectF(option.rect).adjusted(0, 1, 0, -1)
        p.save()
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        state = QtWidgets.QStyle.StateFlag
        if option.state & (state.State_MouseOver | state.State_Selected):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QtGui.QColor(RAISED))
            p.drawRoundedRect(r, 9, 9)
        box = r.adjusted(12, 8, -12, -8)
        font = QtGui.QFont(option.font)
        p.setFont(font)
        right = p.fontMetrics().horizontalAdvance(d["right"])
        p.setPen(QtGui.QColor(TEXT))
        top = Qt.AlignmentFlag.AlignTop
        name = p.fontMetrics().elidedText(d["title"], Qt.TextElideMode.ElideRight, int(box.width() - right - 12))
        p.drawText(box, top | Qt.AlignmentFlag.AlignLeft, name)
        p.setPen(QtGui.QColor(SOFT))
        p.drawText(box, top | Qt.AlignmentFlag.AlignRight, d["right"])
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QtGui.QColor(FAINT))
        p.drawText(box, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, d["sub"])
        x = box.right() - 70
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QtGui.QColor(LINE))
        p.drawRoundedRect(QtCore.QRectF(x, box.bottom() - 8, 70, 4), 2, 2)
        p.setBrush(QtGui.QColor(AMBER))
        p.drawRoundedRect(QtCore.QRectF(x, box.bottom() - 8, max(4, 70 * d["level"]), 4), 2, 2)
        p.restore()


class SignalList(QtWidgets.QListWidget):
    picked = QtCore.Signal(object)

    def __init__(self):
        super().__init__()
        self.setItemDelegate(SignalDelegate(self))
        self.setMouseTracking(True)
        self.setVerticalScrollMode(QtWidgets.QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemClicked.connect(lambda i: self.picked.emit(i.data(Qt.ItemDataRole.UserRole)["value"]))
        self.itemActivated.connect(lambda i: self.picked.emit(i.data(Qt.ItemDataRole.UserRole)["value"]))

    def show_rows(self, rows):
        while self.count() > len(rows):
            self.takeItem(self.count() - 1)
        while self.count() < len(rows):
            self.addItem(QtWidgets.QListWidgetItem())
        for i, d in enumerate(rows):
            self.item(i).setData(Qt.ItemDataRole.UserRole, d)
            self.item(i).setData(Qt.ItemDataRole.AccessibleTextRole, f"{d['title']}, {d['right']}")


class RowButton(QtWidgets.QPushButton):
    """Wide clickable row with two lines of text and small buttons on the right."""

    def __init__(self, title, sub, left=None, actions=(), on=None):
        super().__init__()
        self.setProperty("kind", "row")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumHeight(60)
        self.setAccessibleName(f"{title}, {sub}")
        self.title, self.sub = Elided(title), Elided(sub, "caption")
        texts = QtWidgets.QVBoxLayout()
        texts.setSpacing(2)
        for w in (self.title, self.sub):
            w.setStyleSheet("background: transparent;")
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            texts.addWidget(w)
        self.setLayout(row(*([left] if left else []), texts, *actions, spacing=6, margins=(12, 6, 6, 6)))
        self.layout().setStretch(1 if left else 0, 1)
        if on:
            self.clicked.connect(lambda: on())

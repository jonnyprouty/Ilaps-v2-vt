"""Manual editing of signal and background (blank) windows, one spot at a time.

Signal mode: drag the blue lines to move the start or end of the signal; with "Exclude interval" on,
drag across readings to leave them out (right-click restores). Background mode: drag the red lines to
set the blank used before and after the spot, untick a side to not use it; with "Reject blank" on,
drag across blank readings to reject them for every background and the detection limit (right-click
restores). Readings removed from a peak are used neither as signal nor as background (see imgMS
MSData.background_windows); the dashed line is the background under the spot for the chosen method.
"""
import os

import numpy as np
from PySide2.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)
from matplotlib.backends.backend_qt5agg import FigureCanvas, NavigationToolbar2QT as NavigationToolbar
from matplotlib.figure import Figure

SUM_LABEL = 'Sum of all isotopes'
GRAB_PIXELS = 7
SIDES = ('before', 'after')


class PeakEditor(QDialog):

    def __init__(self, parent, data, data_path='', bulk=None):
        super().__init__(parent)
        self.data = data
        self.data_path = data_path
        self.bulk = bulk  # Bulk analysis page: shares its Background setting
        self.time = np.asarray(data.time, dtype=float)
        self.changed = False
        self.peak = 0
        self._drag = None       # ('signal', 'start'/'end') or ('before'/'after', 0/1) while dragging
        self._span_from = None  # first reading of an interval being dragged
        self._rubber = None
        self.lines = {}

        self.setWindowTitle('Edit peaks')
        self.resize(1200, 800)
        layout = QVBoxLayout(self)

        row = QHBoxLayout()
        self.prevBtn = QPushButton('< Previous')
        self.prevBtn.clicked.connect(lambda: self.peakCombo.setCurrentIndex(max(self.peak - 1, 0)))
        self.peakCombo = QComboBox()
        self.nextBtn = QPushButton('Next >')
        self.nextBtn.clicked.connect(
            lambda: self.peakCombo.setCurrentIndex(min(self.peak + 1, len(self.data.laser_on) - 1)))
        self.modeCombo = QComboBox()
        self.modeCombo.addItems(['Signal', 'Background'])
        self.methodCombo = QComboBox()
        if bulk is not None:
            self.methodCombo.addItems([bulk.backgroundCombo.itemText(i) for i in range(bulk.backgroundCombo.count())])
            self.methodCombo.setCurrentIndex(bulk.backgroundCombo.currentIndex())
        else:
            self.methodCombo.addItems(['adjacent readings'])
        self.isotopeCombo = QComboBox()
        self.isotopeCombo.addItems([SUM_LABEL] + [str(i) for i in data.isotope_names])
        self.logBox = QCheckBox('log axis')
        self.logBox.setChecked(True)
        for w in (QLabel('Spot:'), self.prevBtn, self.peakCombo, self.nextBtn, QLabel('Edit:'), self.modeCombo,
                  QLabel('Background:'), self.methodCombo, QLabel('Show:'), self.isotopeCombo, self.logBox):
            row.addWidget(w)
        row.addStretch(1)
        layout.addLayout(row)

        # signal controls
        self.signalRow = QWidget()
        row = QHBoxLayout(self.signalRow)
        row.setContentsMargins(0, 0, 0, 0)
        self.startBox, self.endBox = self._time_box(), self._time_box()
        for w in (QLabel('Signal start (s):'), self.startBox, QLabel('end (s):'), self.endBox):
            row.addWidget(w)
        row.addStretch(1)
        # background controls
        self.blankRow = QWidget()
        row = QHBoxLayout(self.blankRow)
        row.setContentsMargins(0, 0, 0, 0)
        self.useBox, self.blankBoxes = {}, {}
        for side in SIDES:
            self.useBox[side] = QCheckBox(f'Blank {side} (s):')
            self.blankBoxes[side] = (self._time_box(), self._time_box())
            row.addWidget(self.useBox[side])
            row.addWidget(self.blankBoxes[side][0])
            row.addWidget(QLabel('to'))
            row.addWidget(self.blankBoxes[side][1])
        self.autoBlankBtn = QPushButton('Automatic blank')
        self.autoBlankBtn.setToolTip('Use the automatic blank windows for this spot.')
        row.addWidget(self.autoBlankBtn)
        row.addStretch(1)
        layout.addWidget(self.signalRow)
        layout.addWidget(self.blankRow)

        row = QHBoxLayout()
        self.excludeBtn = QPushButton('Exclude interval')
        self.excludeBtn.setCheckable(True)
        self.clearExcludeBtn = QPushButton('Clear exclusions')
        self.resetBtn = QPushButton('Reset spot')
        self.resetBtn.setToolTip('Automatic signal and blank windows for this spot (rejected blank is kept).')
        self.resetAllBtn = QPushButton('Reset all')
        self.saveBtn = QPushButton('Save edits...')
        self.loadBtn = QPushButton('Load edits...')
        self.closeBtn = QPushButton('Close')
        for w in (self.excludeBtn, self.clearExcludeBtn, self.resetBtn, self.resetAllBtn, self.saveBtn, self.loadBtn):
            row.addWidget(w)
        row.addStretch(1)
        row.addWidget(self.closeBtn)
        layout.addLayout(row)

        self.status = QLabel('')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        self.fig = Figure()
        self.ax = self.fig.subplots()
        self.canvas = FigureCanvas(self.fig)
        self.toolbar = NavigationToolbar(self.canvas, self)
        self.toolbar.setStyleSheet('QWidget {border: None; background-color: white; color: black}')
        layout.addWidget(self.toolbar)
        layout.addWidget(self.canvas, 1)

        self.peakCombo.currentIndexChanged.connect(self.show_peak)
        self.modeCombo.currentIndexChanged.connect(self._mode_changed)
        self.methodCombo.currentIndexChanged.connect(self._method_changed)
        self.isotopeCombo.currentIndexChanged.connect(lambda _: self.redraw())
        self.logBox.toggled.connect(lambda _: self.redraw())
        self.startBox.editingFinished.connect(self._signal_boxes_edited)
        self.endBox.editingFinished.connect(self._signal_boxes_edited)
        for side in SIDES:
            self.useBox[side].toggled.connect(lambda checked, s=side: self._use_toggled(s, checked))
            for box in self.blankBoxes[side]:
                box.editingFinished.connect(lambda s=side: self._blank_boxes_edited(s))
        self.autoBlankBtn.clicked.connect(self._automatic_blank)
        self.clearExcludeBtn.clicked.connect(self._clear_intervals)
        self.resetBtn.clicked.connect(self.reset_peak)
        self.resetAllBtn.clicked.connect(self.reset_all)
        self.saveBtn.clicked.connect(self.save_edits)
        self.loadBtn.clicked.connect(self.load_edits)
        self.closeBtn.clicked.connect(self.accept)
        self.canvas.mpl_connect('button_press_event', self.on_press)
        self.canvas.mpl_connect('motion_notify_event', self.on_motion)
        self.canvas.mpl_connect('button_release_event', self.on_release)

        self.refresh_labels()
        self._mode_changed()
        self.show_peak(0)

    # ------------------------------------------------------------------ helpers

    def background_mode(self):
        return self.modeCombo.currentIndex() == 1

    def method(self):
        """imgMS background method for the current Background setting."""
        if self.bulk is not None:
            return self.bulk.background_method()
        return 'all'

    def _time_box(self):
        box = QDoubleSpinBox()
        box.setDecimals(3)
        box.setRange(float(self.time[0]), float(self.time[-1]))
        box.setKeyboardTracking(False)
        box.setMinimumWidth(95)
        return box

    def _set_box(self, box, value):
        box.blockSignals(True)
        box.setValue(float(value))
        box.blockSignals(False)

    def _nearest(self, t):
        return int(np.abs(self.time - t).argmin())

    def _edited(self, peak):
        return peak in self.data.peak_edits or peak in self.data.bg_windows

    def _label(self, peak):
        names = self.data.names
        name = str(names[peak]) if names is not None and peak < len(names) else ''
        return f"{peak + 1}: {name}{' *' if self._edited(peak) else ''}"

    def refresh_labels(self):
        self.peakCombo.blockSignals(True)
        current = self.peak
        self.peakCombo.clear()
        self.peakCombo.addItems([self._label(i) for i in range(len(self.data.laser_on))])
        self.peakCombo.setCurrentIndex(current)
        self.peakCombo.blockSignals(False)

    def blank_window(self, side):
        """Window used for one side of the current spot: (a, b), or None when not used."""
        w = self.data.bg_windows.get(self.peak, {}).get(side, 'auto')
        if w == 'auto':
            return self.data.blank_windows(self.peak)[SIDES.index(side)]
        return w

    def _describe(self):
        d, p = self.data, self.peak
        used = sum(b - a for a, b in d.signal_segments(p))
        a, b = d.laser_on[p]
        bg = d.bg_windows.get(p, {})
        sides = ', '.join(f"{s} {'automatic' if bg.get(s, 'auto') == 'auto' else 'not used' if bg[s] is None else 'manual'}"
                          for s in SIDES)
        text = f'Spot {p + 1}: {used} signal readings of {b - a} in the automatic window; blank {sides}. '
        n = len(set(d.peak_edits) | set(d.bg_windows))
        text += f'{n} spot(s) edited (marked *). ' if n else 'No spots edited. '
        if d.bg_reject:
            text += f'{sum(y - x for x, y in d.bg_reject)} blank reading(s) rejected in total.'
        return text

    # ------------------------------------------------------------------ display

    def _mode_changed(self, *_):
        background = self.background_mode()
        self.signalRow.setVisible(not background)
        self.blankRow.setVisible(background)
        self.excludeBtn.setText('Reject blank' if background else 'Exclude interval')
        self.excludeBtn.setToolTip('On: drag across blank readings to reject them for every background and the '
                                   'detection limit. Right-click a rejected interval to restore it.' if background else
                                   'On: drag across the signal to leave those readings out. Right-click an excluded '
                                   'interval to restore it.')
        self.clearExcludeBtn.setText('Restore rejected blank' if background else 'Clear exclusions')
        self.excludeBtn.setChecked(False)
        self.redraw()

    def _method_changed(self, index):
        if self.bulk is not None:
            self.bulk.backgroundCombo.setCurrentIndex(index)
        self.redraw()

    def show_peak(self, peak):
        if peak < 0:
            return
        self.peak = peak
        self.redraw(reset_view=True)

    def _signal(self):
        name = self.isotopeCombo.currentText()
        if name == SUM_LABEL:
            return self.data.data.values.sum(axis=1).astype(float)
        return self.data.data[name].values.astype(float)

    def _span(self, edges, a, b, **kw):
        if b > a:
            self.ax.axvspan(edges[a], edges[b], lw=0, **kw)

    def redraw(self, reset_view=False):
        if not hasattr(self, 'ax'):
            return
        d, p = self.data, self.peak
        keep_view = not reset_view and self.ax.has_data()
        xlim, ylim = (self.ax.get_xlim(), self.ax.get_ylim()) if keep_view else (None, None)
        log = self.logBox.isChecked()
        was_log = self.ax.get_yscale() == 'log'

        start, end = d.peak_window(p)
        outer = d.background_windows()[0][p]
        before, after = (self.blank_window(s) for s in SIDES)
        lo = min([outer[0]] + [w[0] for w in (before, after) if w])
        hi = max([outer[1]] + [w[1] for w in (before, after) if w])
        pad = max((hi - lo) // 10, 3)
        lo, hi = max(lo - pad, 0), min(hi + pad, len(self.time) - 1)

        values = self._signal()
        method = self.method()
        step = float(np.median(np.diff(self.time)))
        edges = np.append(self.time - step / 2, self.time[-1] + step / 2)

        self.ax.clear()
        y = values[lo:hi + 1]
        self.ax.plot(self.time[lo:hi + 1], np.maximum(y, 0.5) if log else y, color='black', lw=1)
        if log:
            self.ax.set_yscale('log')
        # signal (green) and readings removed from the spot (grey)
        for a, b in d.signal_segments(p):
            self._span(edges, a, b, color='green', alpha=0.2)
        cursor = outer[0]
        for a, b in d.signal_segments(p) + [(outer[1], outer[1])]:
            self._span(edges, cursor, a, color='grey', alpha=0.4)
            cursor = max(cursor, b)
        # blank used for this spot (red) and rejected blank (hatched)
        # for 'all' shade the whole usable blank ('beginning' returns it unfiltered); the reading used is marked
        for side, idx in d.blank_readings(p, values, 'beginning' if method == 'all' else method).items():
            for i in idx:
                self._span(edges, i, i + 1, color='red', alpha=0.12)
        for a, b in d.bg_reject:
            if b > lo and a < hi:
                self._span(edges, max(a, lo), min(b, hi + 1), facecolor='none', edgecolor='dimgrey', hatch='///',
                           alpha=0.8)
        # background under the spot for the chosen method
        curve = d.background_curve(values, method)
        a, b = outer
        bg = curve[a:b]
        self.ax.plot(self.time[a:b], np.maximum(bg, 0.5) if log else bg, color='red', lw=1.5, ls='--')
        for i in (idx[0] for idx in d.blank_readings(p, values, 'all').values()) if method == 'all' else []:
            self.ax.plot(self.time[i], max(values[i], 0.5) if log else values[i], 'o', color='red', ms=5)

        self.lines = {}
        if self.background_mode():
            for side, w in (('before', before), ('after', after)):
                if w:
                    self.lines[(side, 0)] = self.ax.axvline(self.time[w[0]], color='red', lw=2)
                    self.lines[(side, 1)] = self.ax.axvline(self.time[w[1] - 1], color='red', lw=2)
        else:
            self.lines[('signal', 'start')] = self.ax.axvline(self.time[start], color='tab:blue', lw=2)
            self.lines[('signal', 'end')] = self.ax.axvline(self.time[end - 1], color='tab:blue', lw=2)

        self.ax.set_xlabel('Time (s)')
        self.ax.set_ylabel(f'{self.isotopeCombo.currentText()} (counts)')
        guide = ('red: blank used, hatched: rejected, dashed: background' if self.background_mode() else
                 'green: signal, grey: removed, dashed: background')
        self.ax.set_title(f'{self._label(p)}   {guide}; drag the lines to move', fontsize=10)
        if keep_view:
            self.ax.set_xlim(xlim)
            if was_log == log:
                self.ax.set_ylim(ylim)
        else:
            self.ax.set_xlim(self.time[lo], self.time[hi])
        self.canvas.draw_idle()

        self._set_box(self.startBox, self.time[start])
        self._set_box(self.endBox, self.time[end - 1])
        for side, w in (('before', before), ('after', after)):
            self.useBox[side].blockSignals(True)
            self.useBox[side].setChecked(w is not None)
            self.useBox[side].blockSignals(False)
            for box, i in zip(self.blankBoxes[side], (0, 1)):
                box.setEnabled(w is not None)
                if w:
                    self._set_box(box, self.time[w[0]] if i == 0 else self.time[w[1] - 1])
        self.status.setText(self._describe())

    # ------------------------------------------------------------------ edits

    def _do(self, action):
        try:
            changed = action()
        except ValueError as e:
            self.redraw()
            self.status.setText(f'Not applied. {e}')
            return False
        if changed:
            self.changed = True
            self.refresh_labels()
        self.redraw()
        return changed

    def apply(self, **edit):
        return self._do(lambda: self.data.set_peak_edit(self.peak, **edit))

    def apply_blank(self, **edit):
        return self._do(lambda: self.data.set_background_edit(self.peak, **edit))

    def _signal_boxes_edited(self):
        self.apply(start=self._nearest(self.startBox.value()), end=self._nearest(self.endBox.value()) + 1)

    def _blank_boxes_edited(self, side):
        a, b = (self._nearest(box.value()) for box in self.blankBoxes[side])
        self.apply_blank(**{side: (min(a, b), max(a, b) + 1)})

    def _use_toggled(self, side, checked):
        self.apply_blank(**{side: 'auto' if checked else None})

    def _automatic_blank(self):
        self._do(lambda: self.data.clear_background_edits(self.peak))

    def _visible_blank(self):
        """Readings of the automatic blank on both sides of the current spot."""
        (a, _), (_, b) = self.data.blank_windows(self.peak)
        return a, b

    def _clear_intervals(self):
        if self.background_mode():
            a, b = self._visible_blank()
            keep = [(x, y) for x, y in self.data.bg_reject if y <= a or x >= b]
            self._do(lambda: self.data.set_rejected_blank(keep))
        else:
            self.apply(exclude=[])

    def reset_peak(self):
        def action():
            return self.data.clear_peak_edits(self.peak) | self.data.clear_background_edits(self.peak)
        self._do(action)
        self.redraw(reset_view=True)

    def reset_all(self):
        d = self.data
        if not (d.peak_edits or d.bg_windows or d.bg_reject):
            return
        answer = QMessageBox.question(self, 'Reset all', 'Remove the signal and blank edits of all spots and '
                                      'restore all rejected blank?', QMessageBox.Yes | QMessageBox.No)
        if answer == QMessageBox.Yes:
            self._do(lambda: d.clear_peak_edits() | d.clear_background_edits() | d.set_rejected_blank([]))
            self.redraw(reset_view=True)

    def _default_path(self):
        return os.path.splitext(self.data_path)[0] + '_peak_edits.json' if self.data_path else ''

    def save_edits(self):
        path, _ = QFileDialog.getSaveFileName(self, 'Save peak edits', self._default_path(), 'Peak edits (*.json)')
        if not path:
            return
        if not path.lower().endswith('.json'):
            path += '.json'
        self.data.save_peak_edits(path)
        self.status.setText(f'Saved the edits to {path}.')

    def load_edits(self):
        path, _ = QFileDialog.getOpenFileName(self, 'Load peak edits', self._default_path(),
                                              'Peak edits (*.json);;All files (*)')
        if not path:
            return
        d = self.data
        before = (dict(d.peak_edits), dict(d.bg_windows), list(d.bg_reject))
        try:
            n = d.load_peak_edits(path)
        except (ValueError, OSError) as e:
            self.status.setText(str(e))
            return
        self.changed = self.changed or (d.peak_edits, d.bg_windows, d.bg_reject) != before
        self.refresh_labels()
        self.redraw(reset_view=True)
        self.status.setText(f'Loaded edits for {n} spot(s) from {path}.')

    # ------------------------------------------------------------------ mouse

    def _toolbar_busy(self):
        return bool(str(self.toolbar.mode))

    def _distance(self, line, event):
        return abs(self.ax.transData.transform((line.get_xdata()[0], 1))[0] - event.x)

    def on_press(self, event):
        if event.inaxes is not self.ax or event.xdata is None or self._toolbar_busy():
            return
        reading = self._nearest(event.xdata)
        if event.button == 3:  # restore an excluded or rejected interval
            if self.background_mode():
                keep = [(a, b) for a, b in self.data.bg_reject if not a <= reading < b]
                if len(keep) != len(self.data.bg_reject):
                    self._do(lambda: self.data.set_rejected_blank(keep))
            else:
                edit = self.data.peak_edits.get(self.peak)
                if edit:
                    remaining = [(a, b) for a, b in edit['exclude'] if not a <= reading < b]
                    if len(remaining) != len(edit['exclude']):
                        self.apply(exclude=remaining)
            return
        if event.button != 1:
            return
        if self.excludeBtn.isChecked():
            self._span_from = reading
            self._rubber = self.ax.axvspan(self.time[reading], self.time[reading], color='grey', alpha=0.4, lw=0)
            return
        near = [(self._distance(line, event), key) for key, line in self.lines.items()
                if self._distance(line, event) <= GRAB_PIXELS]
        if near:
            self._drag = min(near)[1]

    def on_motion(self, event):
        if event.xdata is None or event.inaxes is not self.ax:
            return
        if self._drag:
            t = float(self.time[self._nearest(event.xdata)])
            self.lines[self._drag].set_xdata([t, t])
            self.canvas.draw_idle()
        elif self._span_from is not None:
            a, b = sorted((float(self.time[self._span_from]), float(self.time[self._nearest(event.xdata)])))
            self._rubber.remove()
            self._rubber = self.ax.axvspan(a, b, color='grey', alpha=0.4, lw=0)
            self.canvas.draw_idle()

    def on_release(self, event):
        x = event.xdata if event.inaxes is self.ax else None
        if self._drag:
            key, self._drag = self._drag, None
            reading = self._nearest(x if x is not None else self.lines[key].get_xdata()[0])
            if key[0] == 'signal':
                self.apply(**({'start': reading} if key[1] == 'start' else {'end': reading + 1}))
            else:
                a, b = self.blank_window(key[0])
                a, b = (reading, b) if key[1] == 0 else (a, reading + 1)
                self.apply_blank(**{key[0]: (min(a, b - 1), max(a + 1, b))})
        elif self._span_from is not None:
            first, self._span_from = self._span_from, None
            self._rubber = None
            if x is None:
                self.redraw()
                return
            a, b = sorted((first, self._nearest(x)))
            if self.background_mode():
                self._do(lambda: self.data.set_rejected_blank(list(self.data.bg_reject) + [(a, b + 1)]))
            else:
                current = self.data.peak_edits.get(self.peak, {}).get('exclude', [])
                self.apply(exclude=list(current) + [(a, b + 1)])

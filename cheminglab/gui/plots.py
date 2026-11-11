"""Profile plots (matplotlib embedded in Qt) incl. McCabe-Thiele and T-x-y."""
from __future__ import annotations

import numpy as np
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
from matplotlib.figure import Figure
from PySide6.QtWidgets import QTabWidget, QVBoxLayout, QWidget

from ..unitops.shortcut import feed_q
from . import style
from .widgets import UnitManager

FIG_BG = style.GRAY
COLORS = ["#000080", "#a00000", "#006000", "#806000", "#600080"]


class PlotTab(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.fig = Figure(figsize=(5, 4), facecolor=FIG_BG, layout="constrained")
        self.canvas = FigureCanvasQTAgg(self.fig)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.addWidget(NavigationToolbar2QT(self.canvas, self))
        lay.addWidget(self.canvas, 1)

    def axes(self, n=1):
        self.fig.clear()
        axs = self.fig.subplots(1, n, squeeze=False)[0]
        for ax in axs:
            ax.set_facecolor("white")
            ax.grid(True, color="#c8c8c8", linewidth=0.6)
            ax.tick_params(labelsize=8)
        return axs

    def message(self, text):
        self.fig.clear()
        self.fig.text(0.5, 0.5, text, ha="center", va="center", fontsize=10, color="#404040")
        self.canvas.draw_idle()


class ProfilesPanel(QWidget):
    def __init__(self, um: UnitManager, parent=None):
        super().__init__(parent)
        self.um = um
        self.result = None
        self.names = []
        self.thermo = None
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        self.t_temp, self.t_comp, self.t_flow, self.t_mt, self.t_txy = (
            PlotTab(), PlotTab(), PlotTab(), PlotTab(), PlotTab())
        self.tabs.addTab(self.t_temp, "Temperature")
        self.tabs.addTab(self.t_comp, "Composition")
        self.tabs.addTab(self.t_flow, "Flows")
        self.tabs.addTab(self.t_mt, "McCabe-Thiele")
        self.tabs.addTab(self.t_txy, "T-x-y")
        lay.addWidget(self.tabs)
        um.changed.connect(lambda _: self.render())
        self.clear()

    def clear(self):
        self.result = None
        for t in (self.t_temp, self.t_comp, self.t_flow, self.t_mt, self.t_txy):
            t.message("Run the simulation to see profiles.")

    def set_result(self, result, names, thermo):
        self.result, self.names, self.thermo = result, list(names), thermo
        self.render()

    def render(self):
        if self.result is None:
            return
        self._temperature()
        self._composition()
        self._flows()
        self._mccabe()
        self._txy()

    # --------------------------------------------------------------- plots
    def _stage_axis(self, ax):
        r = self.result
        N = r.config.n_stages
        ax.set_ylim(N + 0.5, 0.5)
        ax.set_ylabel("Stage  (1 = condenser)", fontsize=9)
        ax.axhline(r.config.feed_stage, color="#808080", ls="--", lw=0.8)
        ax.text(ax.get_xlim()[1], r.config.feed_stage, " feed", va="center",
                ha="left", fontsize=8, color="#606060")

    def _temperature(self):
        r, um = self.result, self.um
        ax = self.t_temp.axes()[0]
        st = np.arange(1, r.config.n_stages + 1)
        ax.plot([um.show("temperature", t) for t in r.T], st, "o-", color=COLORS[0], ms=3)
        ax.set_xlabel(f"Temperature [{um.label('temperature')}]", fontsize=9)
        ax.set_title("Temperature profile", fontsize=10)
        self._stage_axis(ax)
        self.t_temp.canvas.draw_idle()

    def _composition(self):
        r = self.result
        ax1, ax2 = self.t_comp.axes(2)
        st = np.arange(1, r.config.n_stages + 1)
        for i, n in enumerate(self.names):
            ax1.plot(r.x[:, i], st, "o-", ms=3, color=COLORS[i % 5], label=n)
            yy = r.y[:, i].copy()
            if r.config.condenser == "total":
                yy[0] = np.nan
            ax2.plot(yy, st, "s-", ms=3, color=COLORS[i % 5], label=n)
        for ax, t in ((ax1, "Liquid  x"), (ax2, "Vapour  y")):
            ax.set_xlim(-0.02, 1.02)
            ax.set_xlabel("Mole fraction", fontsize=9)
            ax.set_title(t, fontsize=10)
            ax.legend(fontsize=8)
            self._stage_axis(ax)
        self.t_comp.canvas.draw_idle()

    def _flows(self):
        r, um = self.result, self.um
        ax = self.t_flow.axes()[0]
        st = np.arange(1, r.config.n_stages + 1)
        L = [um.show("molarflow", v) for v in r.L]
        V = [um.show("molarflow", v) for v in r.V]
        ax.plot(L, st, "o-", ms=3, color=COLORS[0], label="Liquid L (leaving stage)")
        ax.plot(V, st, "s-", ms=3, color=COLORS[1], label="Vapour V (leaving stage)")
        ax.set_xlabel(f"Molar flow [{um.label('molarflow')}]", fontsize=9)
        ax.set_title("Internal flows", fontsize=10)
        ax.legend(fontsize=8)
        self._stage_axis(ax)
        self.t_flow.canvas.draw_idle()

    def _light_index(self):
        return int(np.argmin(self.thermo.tb))

    def _eq_curve(self, P, i, n=101):
        th = self.thermo
        xs = np.linspace(0.0, 1.0, n)
        X = np.zeros((n, th.nc))
        X[:, i] = xs
        X[:, 1 - i] = 1.0 - xs
        T = th.bubble_T(X, np.full(n, P))
        Y = th.K(T, np.full(n, P), X) * X
        return xs, Y[:, i], T

    def _mccabe(self):
        r, th = self.result, self.thermo
        if th.nc != 2:
            self.t_mt.message("McCabe-Thiele is available for binary mixtures only.")
            return
        i = self._light_index()
        ax = self.t_mt.axes()[0]
        P_avg = float(np.mean(r.P))
        xs, ys, _ = self._eq_curve(P_avg, i)
        ax.plot(xs, ys, color=COLORS[0], lw=1.6, label=f"Equilibrium (P = {self.um.fmt('pressure', P_avg, 4)} {self.um.label('pressure')})")
        ax.plot([0, 1], [0, 1], color="black", lw=0.8)

        x, y = r.x[:, i], r.y[:, i]
        total = r.config.condenser == "total"
        js = list(range(1 if total else 0, r.config.n_stages))
        xD = r.distillate.z[i]
        xB = r.bottoms.z[i]
        zF = r.feed.z[i]

        # operating lines (constant molar overflow, for reference)
        R = r.R
        q = feed_q(th, r.feed)
        if abs(q - 1.0) < 1e-9:
            xi = zF
        else:
            # intersection of q-line and rectifying line
            m_q = q / (q - 1.0)
            xi = (xD / (R + 1) + zF / (q - 1.0)) / (m_q - R / (R + 1))
        yi = R / (R + 1) * xi + xD / (R + 1)
        ax.plot([xD, xi], [xD, yi], color=COLORS[2], lw=1.2, label="Rectifying line (CMO)")
        ax.plot([xi, xB], [yi, xB], color=COLORS[3], lw=1.2, label="Stripping line (CMO)")
        ax.plot([zF, xi], [zF, yi], color="#808080", lw=1.0, ls="--", label=f"q-line (q = {q:.3g})")

        # rigorous staircase
        sx, sy = [y[js[0]]], [y[js[0]]]
        for k, j in enumerate(js):
            sx.append(x[j]); sy.append(y[j])
            if k < len(js) - 1:
                sx.append(x[j]); sy.append(y[js[k + 1]])
            else:
                sx.append(x[j]); sy.append(x[j])
        ax.plot(sx, sy, color=COLORS[1], lw=1.1, label="Stages (rigorous solution)")
        for j in js:
            ax.annotate(str(j + 1), (x[j], y[j]), textcoords="offset points", xytext=(-3, 4),
                        fontsize=6.5, color=COLORS[1], ha="right")
        # rigorous operating points
        ax.plot(x[js[:-1]], y[js[1:]], ".", color="#404040", ms=3,
                label="Operating points (x_j, y_j+1)")
        for v, lbl in ((xB, "x_B"), (zF, "z_F"), (xD, "x_D")):
            ax.axvline(v, color="#b0b0b0", lw=0.6, ls=":")
            ax.text(v, -0.045, lbl, ha="center", fontsize=8)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1)
        ax.set_aspect("equal")
        n = self.names[i]
        ax.set_xlabel(f"x  ({n}, liquid)", fontsize=9)
        ax.set_ylabel(f"y  ({n}, vapour)", fontsize=9)
        ax.set_title("McCabe-Thiele diagram", fontsize=10)
        ax.legend(fontsize=7, loc="lower right")
        self.t_mt.canvas.draw_idle()

    def _txy(self):
        r, th, um = self.result, self.thermo, self.um
        if th.nc != 2:
            self.t_txy.message("T-x-y diagram is available for binary mixtures only.")
            return
        i = self._light_index()
        ax = self.t_txy.axes()[0]
        P = float(r.P[0])
        xs = np.linspace(0, 1, 101)
        X = np.zeros((101, 2)); X[:, i] = xs; X[:, 1 - i] = 1 - xs
        Tb = th.bubble_T(X, np.full(101, P))
        Td = th.dew_T(X, np.full(101, P))
        f = lambda T: [um.show("temperature", t) for t in T]
        ax.plot(xs, f(Tb), color=COLORS[0], label="Bubble line (sat. liquid)")
        ax.plot(xs, f(Td), color=COLORS[1], label="Dew line (sat. vapour)")
        ax.plot([r.feed.z[i]], [um.show("temperature", r.feed.T)], "kD", ms=5, label="Feed")
        ax.set_xlim(0, 1)
        ax.set_xlabel(f"Mole fraction {self.names[i]}", fontsize=9)
        ax.set_ylabel(f"Temperature [{um.label('temperature')}]", fontsize=9)
        ax.set_title(f"T-x-y at {um.fmt('pressure', P, 5)} {um.label('pressure')} (top pressure)",
                     fontsize=10)
        ax.legend(fontsize=8)
        self.t_txy.canvas.draw_idle()

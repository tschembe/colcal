"""Simulation case: all user inputs, (de)serialised to a JSON .clab file.

Every value is stored in internal SI units (K, kPa, kmol/h, kW).
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict

import numpy as np

from .core.stream import Stream
from .core import nrtl_data
from .core.thermo import IdealThermo, make_thermo
from .unitops.column import ColumnConfig, Spec
from .unitops.design import DesignTargets
from .unitops.exchangers import CondenserUtility, ReboilerUtility
from .unitops.sizing import SizingInput

FILE_VERSION = 4
THERMO_MODELS = ("ideal", "nrtl")


@dataclass
class FeedInput:
    flow: float = 100.0                 # kmol/h
    mode: str = "PVF"                   # "TP" or "PVF"
    T: float = 368.15                   # K   (used when mode == "TP")
    P: float = 101.325                  # kPa
    vf: float = 0.0                     # used when mode == "PVF"
    z: list = field(default_factory=lambda: [0.5, 0.5])


@dataclass
class ShortcutInput:
    rec_lk: float = 0.95
    rec_hk: float = 0.95
    r_factor: float = 1.3


@dataclass
class Case:
    components: list = field(default_factory=lambda: ["Benzene", "Toluene"])
    feed: FeedInput = field(default_factory=FeedInput)
    column: ColumnConfig = field(default_factory=ColumnConfig)
    specs: list = field(default_factory=lambda: [Spec("reflux_ratio", 2.0),
                                                 Spec("distillate_rate", 50.0)])
    shortcut: ShortcutInput = field(default_factory=ShortcutInput)
    units: str = "SI"
    title: str = "Untitled"
    thermo_model: str = "ideal"           # "ideal" | "nrtl"
    nrtl: dict = field(default_factory=nrtl_data.zero)   # a12, a21, b12, b21, alpha
    cond_util: CondenserUtility = field(default_factory=CondenserUtility)
    reb_util: ReboilerUtility = field(default_factory=ReboilerUtility)
    design: DesignTargets = field(default_factory=DesignTargets)
    sizing: SizingInput = field(default_factory=SizingInput)

    @classmethod
    def blank(cls) -> "Case":
        """New case with every required input empty (None)."""
        c = cls()
        c.feed = FeedInput(flow=None, mode="PVF", T=None, P=None, vf=None, z=[None, None])
        c.column.p_top = None
        c.specs = [Spec("reflux_ratio", None), Spec("distillate_rate", None)]
        return c

    def missing(self) -> list:
        """Required inputs not yet entered, as (page, description) pairs."""
        m = []
        fd = self.feed
        if fd.flow is None:
            m.append(("Feed", "feed molar flow"))
        if fd.P is None:
            m.append(("Feed", "feed pressure"))
        if fd.mode == "TP" and fd.T is None:
            m.append(("Feed", "feed temperature"))
        if fd.mode != "TP" and fd.vf is None:
            m.append(("Feed", "feed vapour fraction"))
        if any(v is None for v in fd.z):
            m.append(("Feed", "feed composition"))
        if self.column.p_top is None:
            m.append(("Column", "condenser (top) pressure"))
        for i, s in enumerate(self.specs):
            if s.value is None:
                m.append(("Specifications", f"value of specification {i + 1}"))
        return m

    def missing_for_design(self) -> list:
        """Inputs the Design tab needs: feed, column pressure and the targets."""
        m = [(p, d) for p, d in self.missing() if p != "Specifications"]
        d = self.design
        for v, what in ((d.top_value, "distillate target"), (d.bott_value, "bottoms target"),
                        (d.r_factor, "R / Rmin")):
            if v is None:
                m.append(("Design", what))
        return m

    def reset_nrtl(self) -> bool:
        """Load databank NRTL parameters for the current pair; False if none."""
        p = nrtl_data.lookup(*self.components)
        self.nrtl = p if p is not None else nrtl_data.zero()
        return p is not None

    # ------------------------------------------------------------ builders
    def thermo(self) -> IdealThermo:
        return make_thermo(self.thermo_model, self.components, self.nrtl)

    def feed_stream(self, thermo: IdealThermo | None = None) -> Stream:
        th = thermo or self.thermo()
        miss = [d for page, d in self.missing() if page == "Feed"]
        if miss:
            raise ValueError("Required input missing: " + ", ".join(miss) + ".")
        z = np.asarray(self.feed.z, dtype=float)
        if z.sum() <= 0 or np.any(z < 0):
            raise ValueError("Feed composition must be non-negative and not all zero.")
        if abs(z.sum() - 1.0) > 1e-6:
            raise ValueError(f"Feed mole fractions sum to {z.sum():.6f}, not 1. "
                             "Use 'Normalize' on the Feed page.")
        if self.feed.flow <= 0:
            raise ValueError("Feed flow must be positive.")
        if self.feed.P <= 0:
            raise ValueError("Feed pressure must be positive.")
        if self.feed.mode == "TP":
            return Stream.from_TP("F", th, self.feed.flow, z, self.feed.T, self.feed.P)
        if not 0.0 <= self.feed.vf <= 1.0:
            raise ValueError("Feed vapour fraction must be between 0 and 1.")
        return Stream.from_PVF("F", th, self.feed.flow, z, self.feed.P, self.feed.vf)

    # ------------------------------------------------------- serialisation
    def to_dict(self) -> dict:
        return {
            "version": FILE_VERSION,
            "title": self.title,
            "units": self.units,
            "components": list(self.components),
            "thermo": self.thermo_model,
            "nrtl": dict(self.nrtl),
            "feed": asdict(self.feed),
            "column": asdict(self.column),
            "specs": [asdict(s) for s in self.specs],
            "shortcut": asdict(self.shortcut),
            "condenser_utility": asdict(self.cond_util),
            "reboiler_utility": asdict(self.reb_util),
            "design": asdict(self.design),
            "sizing": asdict(self.sizing),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Case":
        return cls(
            components=list(d["components"]),
            feed=FeedInput(**d["feed"]),
            column=ColumnConfig(**d["column"]),
            specs=[Spec(**s) for s in d["specs"]],
            shortcut=ShortcutInput(**d.get("shortcut", {})),
            units=d.get("units", "SI"),
            title=d.get("title", "Untitled"),
            thermo_model=d.get("thermo", "ideal"),
            nrtl=dict(d.get("nrtl") or nrtl_data.lookup(*d["components"]) or nrtl_data.zero()),
            cond_util=CondenserUtility(**d.get("condenser_utility", {})),
            reb_util=ReboilerUtility(**d.get("reboiler_utility", {})),
            design=DesignTargets(**d.get("design", {})),
            sizing=SizingInput(**d.get("sizing", {})),
        )

    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_dict(), fh, indent=2)

    @classmethod
    def load(cls, path: str) -> "Case":
        with open(path, encoding="utf-8") as fh:
            return cls.from_dict(json.load(fh))

"""This fork compiles its engines here; the feed's ready-made engine packages are refused.

Upstream hands out engine binaries through the signed update feed. This PC builds them instead:
`terminal/build-q4lite-local.sh --all` compiles the q4_lite `strata` and the default-geometry `strata`
from `engine/`, installs each as a local package (`"local": true`) and pins it, so `setup` step 4 and
`strata launch` compare versions, read the engine as current, and fetch nothing (LOCAL.md).

There is one place where an engine is downloaded: `updater._download`. It asks here before it opens a
connection, so no caller, screen or app page can start an engine download by accident. Model files,
tokenizers, picture readers, Control and the app are not engines, and are never refused.

The switch, for upstream's own update tests and for the once-in-a-while package a person wants:
`STRATA_ENGINE_SOURCE=feed` turns the refusal off for that run.
"""
from __future__ import annotations

import os

ENV = "STRATA_ENGINE_SOURCE"
OFF = ("feed", "download")          # what turns the refusal off for one run
MAIN_STATE = "engine"               # updater._download's state name for the Strata engine (component `strata-engine`)


def refuses(state_name: str) -> bool:
    """Should the download of this component be refused? True for the Strata engine and for the engine of a
    model shape (`strata-q4-lite`, `strata-hy4`, `strata-inkling`, `strata-ling32`), False for Control
    (`control`), the app (`app`), and anything that is not an engine."""
    if os.environ.get(ENV, "").strip().lower() in OFF:
        return False
    if state_name == MAIN_STATE:
        return True
    from strata_control import shape_engine as se           # inside the call: shape_engine imports updater
    return se.shape_of_component(str(state_name)) is not None


def line(label: str) -> str:
    """The one plain sentence a person reads when an engine package was refused, with the way to build it here."""
    return (f"this Strata compiles its engines here, so {label} was not downloaded. "
            "Build them with `sh terminal/build-q4lite-local.sh --all` (the Qwen4 engine and the engine of every "
            "other model), or let setup compile the engine of the model's shape with `--build`. "
            "One download anyway: STRATA_ENGINE_SOURCE=feed")


def plan_line() -> str:
    """The sentence `strata launch --plan` adds when a model has no engine installed here: this fork does not
    promise a download, it names the build. (The download itself is refused in `updater._download`.)"""
    return ("No engine for this model is installed here, and this Strata does not fetch one: build it with "
            "`sh terminal/build-q4lite-local.sh --all`, or let setup compile the engine of the model's shape "
            "with `--build`. One download anyway: STRATA_ENGINE_SOURCE=feed")

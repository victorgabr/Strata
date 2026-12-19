"""The fork's own rule about tests (LOCAL.md): no test may reach for the screens, the interactive monitor, the
portable monitor bundle or the desktop app, because this fork deleted them.

A sync from upstream brings a deleted file back whenever upstream edited it, and it brings back the tests that
import or read those files too. Without this check that arrives as a dozen unrelated-looking failures ("No module
named 'strata_cli.dashboard'", "no such file app/host/...") some minutes into a run. This names the file and the
line in a second, and it runs in check-fork.sh step 1.

Only real coupling counts: an import, or a string the test hands to something (a path it reads, a mock target).
Prose in a docstring that merely mentions the app stays, so upstream's sentences about how the Terminal and the app
share one rule are not an error here.
"""
from __future__ import annotations

import ast
import importlib
import re
import unittest
import warnings
from pathlib import Path

TERMINAL = Path(__file__).resolve().parents[2]

DELETED_MODULES = ("strata_cli.dashboard", "strata_cli.monitor", "strata_cli.overview",
                   "strata_cli.detail_dashboard", "strata_cli.consoleinfo",
                   "strata_cli.launch.screens", "strata_cli.launch.app", "strata_cli.launch.widgets",
                   "strata_cli.launch.monitor_ext", "strata_control.app_policy")
SCREEN_LIBRARIES = ("textual", "rich")

# what a test may not name in a string or build as a path: the deleted files, the desktop app, the portable bundle
NAMED = (
    ("the screen wizard", re.compile(r"strata_cli\.launch\.(screens|app|widgets|monitor_ext)\b"
                                     r"""|["']strata_cli["'] / ["']launch["'] / ["'](screens|app|widgets|monitor_ext)\.py["']""")),
    ("the interactive monitor", re.compile(r"strata_cli\.(monitor|dashboard|overview|detail_dashboard|consoleinfo)\b"
                                           r"""|["']strata_cli["'] / ["'](monitor|overview|dashboard|detail_dashboard|consoleinfo)\.py["']""")),
    ("the app policy module", re.compile(r"strata_control\.app_policy\b")),
    ("the desktop app", re.compile(r"app[/\\](desktop|host)\b|src-tauri|native-resources\.mjs|native-settings\.mjs"
                                   r"""|control-runtime\.mjs|tauri\.conf|["']app["'] / ["'](desktop|host)["']""")),
    ("the portable monitor bundle", re.compile(r"monitor_bundle\.py|strata-monitor\.pyz")),
)

# this file states the rule; test_status_without_rich.py proves the plain views work with neither screen library
ALLOWED = {"test_fork_no_ui_tests.py", "test_status_without_rich.py"}


def each_test_file():
    yield from sorted((TERMINAL / "tests").rglob("test_*.py"))
    yield from sorted((TERMINAL / "serve").glob("test_*.py"))
    yield from sorted((TERMINAL.parent / "tools").glob("test_*.py"))      # the py-tools step runs these too


def docstring_nodes(tree):
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                out.add(id(node.body[0].value))
    return out


def imported_names(node):
    if isinstance(node, ast.Import):
        return [a.name for a in node.names]
    return [f"{node.module}.{a.name}" for a in node.names] if node.module else [a.name for a in node.names]


def subject_of(name):
    for prefix in SCREEN_LIBRARIES:
        if name == prefix or name.startswith(prefix + "."):
            return f"the screen library `{prefix}`"
    for mod in DELETED_MODULES:
        if name == mod or name.startswith(mod + "."):
            return f"the deleted module `{mod}`"
    return None


class NoUiCoupledTests(unittest.TestCase):
    def test_no_test_names_a_deleted_screen_monitor_or_app_file(self):
        offenders = []
        for path in each_test_file():
            if path.name in ALLOWED:
                continue
            source = path.read_text(encoding="utf-8")
            try:
                with warnings.catch_warnings():                # upstream's own escape-sequence slips are not this test's
                    warnings.simplefilter("ignore")
                    tree = ast.parse(source)
            except SyntaxError:                                # a broken file: pytest reports that itself
                continue
            prose = docstring_nodes(tree)
            relative = path.relative_to(TERMINAL.parent)
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
                    for what, pattern in NAMED:
                        if pattern.search(node.value):
                            offenders.append(f"{relative}:{node.lineno} names {what}: {node.value[:70]!r}")
                elif isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
                    # a path built with `/`: `ROOT.parent / "app" / "host" / "server" / "x.mjs"`
                    text = ast.unparse(node)
                    for what, pattern in NAMED:
                        if pattern.search(text):
                            offenders.append(f"{relative}:{node.lineno} builds a path to {what}: {text[:70]}")
                            break
                elif isinstance(node, (ast.Import, ast.ImportFrom)):
                    for name in imported_names(node):
                        subject = subject_of(name)
                        if subject:
                            offenders.append(f"{relative}:{node.lineno} imports {subject}: {name}")
        self.assertEqual(
            offenders, [],
            "a sync brought back a test that uses the screens, the interactive monitor or the desktop app; run "
            "`sh terminal/tools/fork-strip-ui.sh`, then delete or patch what it lists (LOCAL.md):\n  "
            + "\n  ".join(sorted(set(offenders))))

    def test_the_screen_and_monitor_modules_stay_gone(self):
        for name in DELETED_MODULES:
            with self.assertRaises(ModuleNotFoundError, msg=name):
                importlib.import_module(name)


if __name__ == "__main__":
    unittest.main()

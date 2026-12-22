#!/bin/sh
# fork-strip-ui.sh - keep the Terminal screens and the desktop app out of this fork.
#
# This PC runs `setup.py --host` and an agent over the network. It has no screen wizard, no interactive
# monitor and no desktop app: they are deleted here (the rule and the reasons are in LOCAL.md). A sync from
# upstream brings a deleted file back whenever upstream edited it, so this script removes them again and
# rebuilds the two generated files that name them.
#
#   sh terminal/tools/fork-strip-ui.sh            remove what a sync brought back; say what it removed
#   sh terminal/tools/fork-strip-ui.sh --check    only say what is there; change nothing
#
# It deletes nothing outside the list below. The small edits inside files that stay (the refusals, the
# requirements files, tools/check, the workflows) are printed at the end: they survive a merge on their own
# lines most of the time, and only a conflict in those lines needs putting back.
set -e
cd "$(dirname "$0")/../.."                                    # now in the checkout root
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1
PY=${PYTHON:-python}

PATHS='
app
terminal/strata_cli/consoleinfo.py
terminal/strata_cli/dashboard.py
terminal/strata_cli/detail_dashboard.py
terminal/strata_cli/monitor.py
terminal/strata_cli/overview.py
terminal/strata_cli/launch/app.py
terminal/strata_cli/launch/monitor_ext.py
terminal/strata_cli/launch/screens.py
terminal/strata_cli/launch/widgets.py
terminal/strata_control/app_policy.py
terminal/tests/desktop/test_app_version.py
terminal/tests/desktop/test_control_install.py
terminal/tests/desktop/test_fetch_node.py
terminal/tests/desktop/test_nsis_app_state.py
terminal/tests/desktop/test_nsis_layout.py
terminal/tests/desktop/test_tester_readme.py
terminal/tests/snapshot/allowlist.py
terminal/tests/snapshot/app_driver.mjs
terminal/tests/snapshot/control_shim.py
terminal/tests/snapshot/test_entry_points_agree.py
terminal/tests/snapshot/test_ling32_app_snapshot.py
terminal/tests/snapshot/test_strix_app_reserve.py
terminal/tests/terminal/launch_previews.py
terminal/tests/terminal/test_access_cursor_key.py
terminal/tests/terminal/test_app_policy.py
terminal/tests/terminal/test_custom_tui_0223.py
terminal/tests/terminal/test_feed_models_screens.py
terminal/tests/terminal/test_fix2_tui_0216.py
terminal/tests/terminal/test_fix_tui_0216.py
terminal/tests/terminal/test_guitui_0217.py
terminal/tests/terminal/test_hy4_tui_ux.py
terminal/tests/terminal/test_inkling_drafting_help_0225.py
terminal/tests/terminal/test_key_reveal_hint.py
terminal/tests/terminal/test_launch_advanced_latency.py
terminal/tests/terminal/test_launch_engine_check_per_key.py
terminal/tests/terminal/test_launch_listen.py
terminal/tests/terminal/test_launch_monitor.py
terminal/tests/terminal/test_launch_tui.py
terminal/tests/terminal/test_launch_tui_walk.py
terminal/tests/terminal/test_launch_worker_closed_app.py
terminal/tests/terminal/test_mixed_vendors.py
terminal/tests/terminal/test_monitor_bundle.py
terminal/tests/terminal/test_monitor_classic.py
terminal/tests/terminal/test_monitor_help_0213_qafix.py
terminal/tests/terminal/test_overview.py
terminal/tests/terminal/test_pass2_tui_cli_fixes.py
terminal/tests/terminal/test_qwen4_v3_tui.py
terminal/tests/terminal/test_release_config.py
terminal/tests/terminal/test_save_screen_engine_update_0225.py
terminal/tests/terminal/test_stage_bar_width.py
terminal/tests/terminal/test_track5a_tui_cli.py
terminal/tests/terminal/test_tui_0217.py
terminal/tests/terminal/test_tui_stress_screens.py
terminal/tests/terminal/test_tuiqa_launch.py
terminal/tests/terminal/test_tuiqa_version.py
terminal/tests/terminal/test_tuiqa_monitor.py
terminal/tests/terminal/test_tuiqa_wizard.py
terminal/tests/terminal/test_update_notice.py
terminal/tests/terminal/test_visual_detail.py
terminal/tools/monitor_soak.py
terminal/tools/portable_monitor_pty_smoke.py
terminal/tools/portable_monitor_smoke.py
terminal/tools/test_appimage_elf.py
tools/packaging/monitor_bundle.py
tools/release/app_mode_install_gate.py
tools/test_app_mode_install_gate.py
.github/workflows/terminal-portable-monitor.yml
docs/terminal-previews
'

found=0
for path in $PATHS; do
    [ -e "$path" ] || continue
    found=$((found + 1))
    if [ "$CHECK" -eq 1 ]; then echo "back from upstream: $path"; continue; fi
    # -f: a sync also brings files upstream CREATED under a deleted path (24 under app/ on 2026-12-21);
    # those are staged as new additions, and `git rm` refuses a staged file without it.
    git rm -r -q -f --ignore-unmatch "$path"
    echo "removed: $path"
done

if [ "$CHECK" -eq 1 ]; then
    [ "$found" -eq 0 ] && echo "nothing of the list is in the checkout: the fork is stripped"
    exit 0
fi

if [ "$found" -gt 0 ]; then
    # the two generated files name where each setting is read and what each entry point hands the engine
    echo
    echo "== regenerating the settings register (it lists where each setting is read)"
    "$PY" tools/settings_register.py
    echo "== regenerating the config snapshot goldens (they hold one record per entry point)"
    (cd terminal && STRATA_SNAPSHOT_UPDATE=1 "$PY" -m pytest tests/snapshot -q -p no:cacheprovider) || {
        echo "the snapshot update failed: fix it before committing the strip"; exit 1; }
    echo
    echo "== then check these by hand (a merge usually keeps them; a conflict in these lines does not)"
    cat <<'EOF'
  terminal/requirements.txt                no `textual`, no `rich`
  terminal/requirements-dev.txt            no `requirements-monitor.txt` in the install line
  terminal/requirements-monitor.txt        deleted (the rich monitor is gone)
  terminal/setup.py                        runtime_packages(): no screen extra, no monitor extra
  terminal/strata_cli/__init__.py          the plain refusal where the screens used to start
  terminal/strata_cli/launch/cmd.py        the same, for `strata launch` with no flags
  terminal/strata_cli/monitor_commands.py  the same, for the interactive monitor
  terminal/strata_control/fork_engine_source.py   the refusal also covers the desktop app
  tools/check                              no host-typecheck / host-test / host-build / app-gate steps
  tools/settings_register.py               LAUNCH_PATHS without "app/host/server"
  tools/release_manifest.py                no app version lines
  tools/check_no_ggml.py, tools/ggml_similarity.py   "app" out of the tops they scan
  .github/workflows/check.yml, snapshot.yml          no host jobs, no Node setup
  terminal/tests/snapshot/{matrix,driver,test_config_snapshot,report}.py and README.md   two entry points: setup, launch
  terminal/data/settings-register.json     committed with the regenerated file
  terminal/data/settings-register.json     its hand-kept `launch_settings` rows are kept as they are in the
                                           file, so a row upstream added for the app host (`"where": {"app/host/..."}`)
                                         stays and turns `python tools/settings_register.py --check` red: run that
                                         check after the regeneration and drop the app row (`where` files are read
                                         and must hold the cited text)
  terminal/tests/terminal/*                a test that imports a deleted module or reads a file under app/ is
                                           deleted or patched here; `pytest tests/terminal/test_fork_no_ui_tests.py`
                                           names every one of them after a sync
EOF
    echo
    echo "prove it: sh terminal/tools/check-fork.sh   (then python tools/check before a merge)"
else
    echo "nothing to remove: the fork is stripped"
fi

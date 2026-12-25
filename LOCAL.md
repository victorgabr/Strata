# LOCAL.md - notes for this fork only

This file is tracked by the fork. Upstream has nothing at this path, so a sync never touches it.
It explains how this fork stays in step with upstream. It also explains how the Qwen4-35B-A3B engine is
built here instead of downloaded. Nothing here writes outside the checkout and Strata's own data folder
(`~/.local/share/strata/`). It does not write to `~/.local/bin`. It does not put scripts in the home folder.

## The remotes

    origin   https://github.com/victorgabr/Strata.git   the fork
    upstream https://github.com/Niko1221/Strata.git     the release

## Keeping the fork in step: one command

    git sync

The alias fetches upstream. It merges `upstream/main`. It pushes to the fork. If the merge changed
anything under `engine/`, the alias also rebuilds and re-installs EVERY engine of this checkout from source.
That is the `--all` build: the Qwen4 shape engine and the one the other models use. Read the section below.

Aliases live in `.git/config`. That file holds this checkout's settings. It is not a file in the repository.
The aliases exist only inside this checkout. Git ignores them in another clone. A fresh clone starts without
them. Set them again in a fresh clone, or use the plain commands under this heading:

    git config alias.sync '!f() { before=$(git rev-parse HEAD); git fetch upstream --prune && git merge upstream/main && git push origin && git push origin --tags; after=$(git rev-parse HEAD); if [ "$before" != "$after" ] && git diff --name-only "$before" "$after" | grep -q "^engine/"; then echo "engine/ changed: rebuilding every engine from source"; sh terminal/build-local.sh --all; else echo "engine/ unchanged: the installed engines are still the ones built from this checkout"; fi; }; f'
    git config alias.buildall '!sh terminal/build-local.sh --all'
    git config alias.q4  '!sh terminal/build-local.sh'
    git config alias.q4check '!sh terminal/build-local.sh --status'

The same thing without aliases, from anywhere inside the checkout:

    git fetch upstream --prune && git merge upstream/main && git push origin
    sh terminal/build-local.sh --all      # only when the merge touched engine/

`git buildall` (or the plain line above) builds whether or not anything changed. This answers "build
everything every time I take the latest changes". Ninja is incremental. An unchanged checkout finishes in
seconds instead of a second compile.

Tags ride along with every push. A fetch takes every upstream tag:

    git config remote.origin.tagOpt --tags
    git config remote.upstream.tagOpt --tags

Do not use `git config --add remote.origin.push ...`. A push refspec on the remote replaces the branch push.
Then `git push origin` carries tags only and never updates `main`. It answers "Everything up-to-date" while
the fork falls behind. That happened here on 2026-12-09.

`tagOpt --tags` does not do what people trusted it to do. Measured 2026-12-21, git 2.55: with
`remote.origin.tagOpt=--tags` set, `git push origin` printed "Everything up-to-date". It left a tag off the
fork. The tag was created minutes earlier. `git push origin --tags` pushed it. After the v0.2.37 sync the
fork was missing 9 tags (`v0.2.30` .. `v0.2.37`, `main-v0.2.29`) that `git push origin` had just
"updated". So the push is two commands. The alias above now carries both:

    git push origin && git push origin --tags

93 tags were mirrored on 2026-12-08. Upstream has 102 (unpeeled) on 2026-12-21. The fork now has the same
set. The GitHub "Sync fork" button copies no tags. The push above is what keeps them on the fork. If
upstream retires a tag, run `git push --prune origin`. After any sync, make sure that the fork really got the
commits and the tags:

    git rev-list --count origin/main..HEAD      # 0
    comm -13 <(git ls-remote --tags origin | sed 's|.*refs/tags/||' | grep -v '\^{}' | sort) \
             <(git tag | sort)                  # empty

## The engine is built here, never downloaded

Setup already carries the route, and it is the one to reach for first: `--build` ("compile the engine instead
of using the ready-made one"). It is upstream's own flag (#6588), not a patch of this fork. With it, setup's
step 4 compiles the engine from `engine/` and never reaches the fetch. For this model the package that is
avoided is 718 MB and named `strata-q4-lite`.

    sh setup.sh --build --yes --family qwen4-35b-a3b --model UD-IQ4_XS \
        --data-dir /home/vl8fn/gitRepos/Strata-data --vision no

The flags that keep a setup from fetching anything but the weights: `--family` and `--model` choose the model,
`--data-dir` names the folder that already holds them, `--vision no` skips the 0.9 GB picture reader
(`mmproj…gguf` - model data, not an engine), and `--yes` accepts the recommended answers. `sh setup.sh --help`
lists the rest. The token is `--vision no`: argparse refuses `off` (`terminal/setup.py:17498` offers `yes`,
`no`, `none`, `gpu`, `cpu`).

A fresh checkout builds the shape engine of any family the same way: `build_shape_engine` takes `hy4`,
`inkling2`, `ling32`, `glimmer`, `nemochonk` and the q4_lite geometry. One run with `STRATA_ENGINE_SOURCE=feed`
takes the signed package instead, for a PC that wants the feed's engine rather than the local build.

After a setup, when the engines must be rebuilt but setup is not wanted again, the fork's script does the same
compile plus the install and the pin in one command. It is a tracked file of the fork and finds its own
checkout, so it works from any folder inside it.

    sh terminal/build-local.sh              # build, install, choose
    sh terminal/build-local.sh --all        # also the engine of every other model
    sh terminal/build-local.sh --no-build   # install and choose the build that is already there
    sh terminal/build-local.sh --status     # what setup and `strata launch` will use
    git q4                                         # the same as the first line (alias, see above)
    git buildall                                   # the same as --all
    git q4check                                    # the same as --status

The script compiles `terminal/engine-q4_lite` with `-DSTRATA_GEOMETRY=q4_lite`. It writes an engine package at
`~/.local/share/strata/components/shapes/q4_lite/engine/<version>-linux-x86_64-cuda-local/`. It then chooses
that package. The choice is a pin in that shape's own `.updates/state.json`. No change to `terminal/setup.py`
is needed. Nothing here conflicts with an upstream merge:

- `terminal/strata_control/shape_engine.py` reads a shape's engine from that folder. Its
  `hand_install_note` names the place.
- The script accepts a package marked `"local": true` and unsigned. It refuses one only when
  `STRATA_REQUIRE_SIGNED_COMPONENTS` is set. That variable is not set.
- The script uses such a package only while it is chosen. That is why the script pins it.
- `shape_engine.ensure()` runs at setup step 4 and at `strata launch`. It downloads only when the feed's version
  is newer than the newest installed one. The version built from the merged source equals the feed's version.
  So `ensure()` answers "current" and fetches nothing.

The checkout must keep two things for the build to work:

1. `engine/cmake/strata_gpu_engine.cmake` links `strata_kernels_cpu` into `strata_core`. Upstream links
   it into the program targets and into `strata_engine`, not into `strata_core`. On this tree a CUDA
   build at `-DSTRATA_GEOMETRY=q4_lite` failed to link without the line. The error was `undefined reference to
   strata::kernels::cpu::expert_layout()`. Upstream's own recipe for this shape is
   [docs/QWEN4_35B.md](docs/QWEN4_35B.md) (CUDA, `-DSTRATA_GEOMETRY=q4_lite`, target `strata`). The script's
   configure line mirrors that recipe. The CI q4_lite job builds the Intel SYCL package
   (`.github/ci/intel0178/build_pkg.sh`), not a CUDA one. This link stays a fork commit. No pull request
   is opened. The rule is at the top of `AGENTS.md`.
2. `CMAKE_CUDA_ARCHITECTURES` must name this PC's card. The card is `sm_75`, a TITAN RTX. Otherwise the
   installed package is refused as built for other cards.

## The engine of every other model: `--all`

`--all` adds a second build folder, `terminal/engine-main`. It compiles at the default geometry. That is the
engine Qwen3.8-Flash-Next and every other model runs on. The idea is the same, and it uses upstream's own code.
`strata_control/local_engine.py` `add_build` copies the build into
`~/.local/share/strata/components/engine/<version>-linux-x86_64-cuda-local/` as a local, unsigned package.
`strata components add-build` is the same call. Then `engine_library.use_engine` pins it as the "qwen"
family engine. `git q4check` lists both engines, the pin of each, and what is in use. A rebuild of the
same version replaces the local package. The script never deletes a downloaded package. This model does not need
the second engine. It is there so that one command after a sync leaves no engine downloaded at all.

## A new shape needs a build here, not a download

The refusal is a rule, not a list. `fork_engine_source.refuses()` says yes for anything
`shape_engine.shape_of_component()` recognises. So every shape's engine feed entry is closed here without
editing the fork. For a shape that `build-local.sh --all` does not compile, the model is offered and
then stopped with the build line. It is never downloaded.

v0.2.37 brings one such shape: NemoChonk. Its family file is `terminal/strata_control/nemochonk_family.py`.
Its shape is `nemochonk`, its component is `strata-nemochonk`, and its program is `strata-nemochonk`. Its engine
is in the tree (`engine/src/nemochonk`, CMake target `strata-nemochonk`), built standalone the way glimmer is:
`build-local.sh --nemochonk` (and `--all`) compiles it into `terminal/engine-nemochonk` and installs +
pins it as a `shape:nemochonk` local package, and setup's `build_shape_engine` compiles it when the engine is
missing and the download is refused. Its own CUDA list names `sm_75`, so the TITAN RTX builds it: `strata-nemochonk
0.1.94` for sm_75, 52s, pinned at `shapes/nemochonk/engine/0.1.94-linux-x86_64-cuda-local`. Serving it also needs
`STRATA_NEMOCHONK_BACKENDS=cuda`. `nemochonk_family.engine_offered()` asks the loaded feed for a
`strata-nemochonk` row of this platform and backend; the row is worth nothing here because the download of it is
refused, and the local build is what fills that gap. Not measured: no NemoChonk model run on this PC yet.

The refusal is one call, and it covers all of them. Run it in `terminal/`:

    cd terminal && python -c "from strata_control import fork_engine_source as f; print([f.refuses(s) for s in ('engine','app','strata-q4-lite','strata-inkling','strata-hy4','strata-ling32','strata-nemochonk','control')])"
    # [True, True, True, True, True, True, True, False]

`sh setup.sh --build` is the route the refusal line offers, and it reaches every shape above (the lead section
at the top of this file). What is left in this section is the one shape the two build folders used to miss.

`q4_mid`, `q4_big` and `q4_deep` geometry headers exist under `engine/include/strata/core/geometries/`.
`shape_engine.SHAPE_RE` names `q4_mid` as an example. But no Control family or feed model uses them in v0.2.37.
So there is nothing extra to build for them yet.

## No screens, no desktop app

This PC runs `sh setup.py --host ...` once and answers agents over the network. It serves the server's
OpenAI- and Anthropic-compatible API, the server's web page, and the Terminal's commands with flags. It has
no screen wizard, no interactive monitor and no desktop app. So this fork deletes those parts of upstream
(v0.2.37 base):

    app/                                              the desktop app and its Node host (1,519 files)
    terminal/strata_cli/launch/{screens,app,widgets,monitor_ext}.py
    terminal/strata_cli/{monitor,overview,dashboard,detail_dashboard,consoleinfo}.py
    terminal/strata_control/app_policy.py             the app's copy of the settings rules
    terminal/tools/{portable_monitor_smoke,portable_monitor_pty_smoke,monitor_soak,test_appimage_elf}.py
    tools/packaging/monitor_bundle.py                 the portable monitor bundle
    tools/release/app_mode_install_gate.py            the desktop app's install mode
    .github/workflows/terminal-portable-monitor.yml   its CI job
    49 test files under terminal/tests                the screens, the bundle, the app installer, the app's
                                                      two Load entry points of the config snapshot
    docs/terminal-previews/                           the text and picture captures of the screens

What stays is what this PC uses: `setup.py`, `strata launch` with flags, `serve/` (API, web page, the same
key), `strata status`, `strata logs`, `strata components`, the Control plane, the engine build and its tests.

The screens were weighed again on 2026-12-25 and stay out. Bringing them back means 44 test files, the
portable monitor chain (`tools/packaging/monitor_bundle.py`, its smoke tools, its CI job) and `textual` in the
runtime, and the check does not finish: driving the config snapshot's TUI steps hung - 13 minutes in this
checkout, 15 in a clean `upstream/main` worktree, no answer from
`terminal/tests/snapshot/test_drafting_round_trip.py`. Nothing in this PC's path needs a screen: setup's
`--build`, `strata launch` with flags and `strata monitor --once` are the same decisions in lines.

The fork edited the files that stay. It did not delete them:

- `terminal/requirements.txt` installs no `textual` and no `rich`. The file
  `terminal/requirements-monitor.txt` stays but setup never reads it: `runtime_packages()` does not load it, so
  `textual` is never installed here and the fork's runtime carries no screen wheels. The pin remains so
  upstream's packaging inputs and `tools/packaging/locks/` still resolve.
- `strata launch` with no flags asks in plain lines. This is the path upstream itself takes with `--no-tui`, on a
  machine with no `textual`, or with nobody at the keyboard. The interactive `strata monitor` says what to use
  instead (`strata monitor --once`, `strata status --json`, `strata logs`, the server's web page) and stops.
  Nothing else changed. So upstream's plain-path tests still pass.
- The feed refuses the desktop-app package like an engine. `fork_engine_source.refuses("app")` is true, because
  this fork has no app to update.
- `tools/check` has no `host-typecheck` / `host-test` / `host-build` / `app-gate` step. The files `check.yml` and
  `snapshot.yml` no longer install Node. The config snapshot has two entry points (`setup`, `launch`). The fork
  regenerated its golden files with `STRATA_SNAPSHOT_UPDATE=1`. It removed 5,328 lines and added none. So the
  `launch` and `setup` records are byte-identical to upstream's.
- The fork regenerated `terminal/data/settings-register.json`. `LAUNCH_PATHS` in `tools/settings_register.py` has no
  `app/host/server`. The hand-kept entries that cited the host's `.mjs`/`.ts` files now cite
  `terminal/strata_control/qwen4_family.py` and `ling32_fit.py`. The logo moved from
  `app/host/public/brand/` to `docs/brand/`, so `README.md` and `docs/MEDIA_KIT.md` still resolve.
  The `launch_settings` rows of that file are hand-kept. The generator copies them. It never scans them. So a
  row upstream adds for the app host survives a regeneration and turns
  `python tools/settings_register.py --check` red. The check opens every `where` file, and the file must contain the cited
  text. Run that check after every sync and drop the `app/...` row. On 2026-12-21 that row was
  `--expert-skip LEVEL` citing `app/host/server/ling32.mjs`.

A sync brings a deleted file back whenever upstream edited it. It also brings files upstream CREATED under a
deleted path. Those merge in with no conflict at all (24 under `app/` on 2026-12-21). The command `git rm` refuses a
staged new file. That is why the script now passes `-f`. Make sure what came back is stripped again:

    sh terminal/tools/fork-strip-ui.sh --check     what is there now
    sh terminal/tools/fork-strip-ui.sh             remove it, regenerate the register and the goldens
    python tools/settings_register.py --check      the register's hand-kept rows still name only files here

The script holds the paths it works from. It prints the handful of in-file edits to re-check by hand.
A merge keeps those lines on their own unless it stopped in exactly those lines.

The fork also edited the tests that stay, not only deleted them. About forty of them checked the Terminal against a file of
the app (`src/locales/*-en.json`, `native-resources.mjs`, `native-settings.mjs`, `control-runtime.mjs`,
`tauri.conf.json`, `Cargo.toml`), drove a screen or the rich dashboard, or built the portable monitor bundle.
The fork dropped those halves and kept the rest of each test. So a Terminal rule is still checked where it can be:
`test_drafting.py` keeps the reason table and the log mapping but no longer compares the nine app catalogs.
`test_connections.py` keeps the CLI and the plain-proxy checks without the `monitor.pyz` halves.
`test_status_without_rich.py` expects the fork's own refusal line for `strata monitor`. Whole tests went only
where the subject was the deleted thing (the app's release config in `test_release_config.py`, the app's version
in `test_tuiqa_version.py`, the `Access` screen in `test_access_cursor_key.py`, the rich detail page in
`test_visual_detail.py`). The packaging tests under `tools/` followed the same story: `tools/test_app_mode_install_gate.py`
went with the gate it tested, `test_check_harness_bundle.py` lost the half that read the app's `harness-pin.json`, and
`test_appimage_build.py` no longer compares the AppImage manifest with the app's Node and harness pins (it checks the
manifest's own fields). The AppImage chain itself (`tools/packaging/appimage/`) builds the desktop app's AppImage from
Tauri output, so nothing on this PC runs it. The scripts stay for reading. Three server tests were the same: the
run-config words test no longer reads the app's `run-config-check.mjs` (it compares the server's refusal sentence with
its own parser), the average-speed test no longer reads the deleted Terminal Overview, and the VRAM-hit-rate test lost
the half that read the app's `Monitor.tsx`. To find that kind of coupling after a sync, without reading a page of
failures:

    python -m pytest terminal/tests/terminal/test_fork_no_ui_tests.py    # also step 1 of check-fork.sh

It scans every test under `terminal/tests`, `terminal/serve` and `tools` (691 files here). It fails with the file and
line of any test that imports a deleted module or names a deleted path. It also catches a path built with `/`
(`ROOT / "app" / "desktop" / "harness-pin.json"`). And it fails if one of the deleted modules ever becomes importable.

## Why setup can still ask for the 718 MB

The rule in `shape_engine.ensure()` (setup step 4, and `strata launch`) is one comparison. It compares the newest
package of the shape that is installed against the feed's newest for this PC. It fetches when nothing is
installed, or the feed is newer. The pin does not change that choice, and neither does `--build`. Numbers from 2026-12-09: the feed offers `0.1.77` (717,974,995 bytes), this PC has `0.1.78`. So the answer is
"current" and 0 bytes.

Since 2026-12-17 that comparison is the least of it: the fork refuses the package before a byte is
asked for. `terminal/strata_control/fork_engine_source.py` decides. The function `updater._download` is the one
place where an engine download starts. It refuses the package before it opens a connection and says why.
The message is "this Strata compiles its engines here", with the build command. The fork refuses the Strata engine
(its state name `engine`), the engine of every shape (`strata-q4-lite`, `strata-hy4`, `strata-inkling`,
`strata-ling32`) and the desktop app (`app`, which this fork does not carry). It refuses them whatever asked:
`setup`, `strata launch`, `strata update` or `strata install`. The fork does not refuse Control, model files,
tokenizers and picture readers. Those are not engines and not the app. A run that wants a package anyway says so:
`STRATA_ENGINE_SOURCE=feed`. The test session sets it, so upstream's own update tests keep theirs.

After the guard, a run cannot start that download. It stops with the refusal line instead, and the
installed engine keeps serving. So a 718 MB request means one of:

- the guard is gone, which is what a sync can do to it: the three lines at the top of
  `updater._download`, or `STRATA_ENGINE_SOURCE=feed` is set in the environment.
- the component folder was emptied: `~/.local/share/strata/components/shapes/q4_lite/engine`.
- the run looked in a different folder: `STRATA_COMPONENTS_DIR` set, or setup started by another user
  (`sudo ./setup.sh` reads that user's folder).

Both build routes are in the section at the top of this file: `sh setup.sh --build ...` (setup's own step 4)
and `sh terminal/build-local.sh` (the script, for a rebuild with no setup run). Either one is enough,
and neither leaves a fetch behind: with `--build`, `shape_engine_step` returns the build and never reaches
`shape_engine_fetch`.

What `--build` does not cover: it compiles the engine of the model's shape and stops before the component
path, so it is the Unsloth GGUF tiers (`UD-*`, `q2_0` .. `q8_0`) it serves. A `.strata` tier (`Compact`,
`Balanced`, `Ultra`) goes through the component instead. Since v0.2.33 that costs nothing here: the owner's one-engine
decision (2026-12-14) runs every `.strata` tier on the q4_lite `strata` on CUDA, SYCL and Metal. That
package holds `strata` alone (`qwen4_family.PACKAGE_PROGRAMS`). Since v0.2.34 (2026-12-16) the same is
true of AMD and of every other Qwen4 case: the standalone host `strata-q4-lite` is in no package on any
backend (`qwen4_family.Q4LITE_BACKENDS = ()`, `tools/packaging/package_engine.py`
`Q4LITE_PACKAGE_BACKENDS = ()`, and a q4_lite package that carries it is refused).
`shape_engine.EXTRA_PROGRAMS` keeps the name only so an older installed package still resolves. So this
fork builds nothing extra for the `.strata` tiers: the pinned local `strata` is the engine those tiers
run on. A saved run config that still names `strata-q4-lite` is moved to the main engine before it
starts (`serve/qwen4_kind.move_before_start`). This fork's own config is on the GGUF route (`--pack` plus
a `.gguf`, `exe` a path into `terminal/engine-q4_lite/`). The move leaves it alone. Measured 2026-12-21:
`needs_move_before_start` is False for it. Measured on the TITAN RTX on 2026-12-17 with the
0.1.83 build pinned:

    sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model Balanced
      download  About 37.7 GB to download: the model (37.7 GB). ...

No engine line, and no offer of one.

See what a run will pick, without downloading anything:

    git q4check
    sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model UD-IQ4_XS   # an engine line here means it would fetch

## After every sync

    git sync
    sh terminal/tools/fork-strip-ui.sh --check     # then the same without --check if anything came back
    python tools/settings_register.py --check      # the register's hand-kept rows must name files that exist
    git q4check

What to expect:

    $ git q4check
    pinned: 0.1.89-linux-x86_64-cuda-local
    setup and `strata launch` will use: 0.1.89  .../shapes/q4_lite/engine/0.1.89-linux-x86_64-cuda-local/strata

    $ sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model UD-IQ4_XS
      download  About 0.9 GB to download: the picture reader (0.9 GB). ...

No engine in that line: the download is gone. `sh terminal/bin/strata components engines` lists the
shape engine as a local build in use. Measured on the TITAN RTX on 2026-12-08: the installed package is
86 MB, and `ensure()` answered in 0.6 s with nothing fetched. On 2026-12-17 the whole `--all` (both
engines of the v0.2.33 source, `-j 12`) took 17m52s and left both pinned at `0.1.83-linux-x86_64-cuda-local`.
On 2026-12-23 the whole `--all` (all three engines of the v0.2.41 source, `-j 12`) took 27m26s and left all
three pinned at `0.1.93-linux-x86_64-cuda-local`: the q4_lite shape, the default-geometry engine and the
Muse-Glimmer shape (`strata-glimmer 0.1.93 (muse-glimmer)`).
On 2026-12-24 the whole `--all` (all three engines of the v0.2.42 source) took 30m56s and left all three pinned at `0.1.94-linux-x86_64-cuda-local`.
On 2026-12-25 the whole `--all` (all four engine packages of the v0.2.43 source — the q4_lite shape, the default-geometry engine, Muse-Glimmer and NemoChonk) took 31m28s and left all four pinned at `0.1.95-linux-x86_64-cuda-local`. The fourth package and the hy4flash additions cost almost no wall time at this job count: v0.2.42's three engines took 30m56s.
On 2026-12-25 the whole `--all` (all four engine packages of the v0.2.44 source — the q4_lite shape, the default-geometry engine, Muse-Glimmer and NemoChonk) completed (exit 0) and left all four pinned at `0.1.96-linux-x86_64-cuda-local`. This sync did not record the build's wall time.

If upstream moves the engine version and you have not merged or rebuilt yet, the feed looks newer than
the pinned build. Nothing is fetched: `ensure()` is refused the package and the pinned engine keeps
running, with the build line in its place. Rebuild (`git q4`, or `git buildall` for both engines), or
stay ahead of the feed:

    VERSION=0.1.99 sh terminal/build-local.sh --no-build

## The run config

`terminal/strata-qwen4-35b-a3b-ud-iq4_xs.json` names the build folder as its engine
(`"exe": ".../terminal/engine-q4_lite/strata"`). So the server runs the build itself. The component
under `~/.local/share/strata/components/` is what setup and `strata launch` check. `git q4` keeps both
from the same build.

## When something is wrong

- `git q4check` prints why nothing usable is found. It gives the same reasons `resolve()` gives.
- The choice is lost, or the package was pruned: run `sh terminal/build-local.sh --no-build`. It installs and
  chooses the package again. `shape_engine._prune` keeps the two newest packages of a shape. So remove fetched
  ones: `sh terminal/bin/strata components remove <version> --family shape:q4_lite`.
- The `.strata` tiers and the GGUF builds run on the same `strata` here since v0.2.33 (one-engine
  decision, 2026-12-14), on AMD as well since v0.2.34: no package holds the second program
  `strata-q4-lite` any more. So there is nothing extra to build for any backend.
- A sync moved the engine version past your build: nothing is fetched (the refusal), and the pinned build
  keeps serving. `git buildall` catches up, and `sh terminal/tools/check-fork.sh` says the rest is fine.
- `docs` and `py-tools` report one red line, "bench results index". `tools/bench_results_index.py --check`
  counts the result folders under `docs/bench-results/`. This checkout keeps ten of its own TITAN RTX
  runs there that git does not track (measured 2026-12-18: 193 folders counted against the tracked 183).
  At v0.2.37 the count here is 194 folders and 2,633 files against the committed index's 183 and 2,610: ten
  are this PC's untracked runs, and one is upstream's own. Its committed index was already behind its own
  tree before anything of this fork was added. The same check in a clean `upstream/main` worktree says
  `FAIL docs/bench-results/README.md is out of date`, 183 against 184. Do not "fix" it by regenerating the
  index. Regenerating it commits local figures.
- `py-tools` carries one more red line at v0.2.37, also upstream's. `tools/test_check_links.py` runs the link
  checker with `--anchors`. The link `docs/AMD_HIP.md:39` points at `#community-and-older-card-notes`, which is
  no heading of that page. Its headings are `## Community-validated cards` at line 542 and
  `### Community-made AMD changes` at line 892. `docs/AMD_HIP.md` is byte-identical to upstream's
  (`git diff upstream/main -- docs/AMD_HIP.md` is empty), and the same test fails in a clean
  `upstream/main` worktree. The `docs` step does not see it: its link line runs `check_links.py` without
  `--anchors`. So the page is green there and red only in `py-tools`.
- A sync restored a screen or app file: `sh terminal/tools/fork-strip-ui.sh --check` names it. The screen
  tests are gone from this fork. So upstream's `textual` failures on this box's Python (measured 2026-12-17
  on a clean `v0.2.33` worktree: 6488 passed, 8 failed) are no longer anyone's problem here.
- `py-tests` reports two red lines, both in `tests/terminal/test_drafting_sycl_paths.py`. This PC keeps a work
  folder beside the checkout (`../Strata-data/`, with its `models/` and `dflash2/`). The function
  `drafting._sycl_host_path` takes the first root that already holds the default mount. So it answers `../Strata-data/...`
  while the test expects the folder above the checkout. Measured 2026-12-18: the same file passes 5/5 in a clean worktree of the
  same engine (`/tmp/v0233`, no sibling). It is this folder, not the code. Nothing here reads it wrongly.
- v0.2.37 adds two red `py-tests` lines that are upstream's, not this fork's. Both fail the same way in a
  clean worktree of `upstream/main` (`git worktree add --detach /tmp/up0237 upstream/main`, 2026-12-21,
  no fork file present. 2 failed, 56 passed there).
  - `tests/terminal/test_no_debugger_children.py::EverySpawnSiteIsListed` says `{'serve/telemetry.py': 4,
    'setup.py': 22} != {}`. Its hand-kept list says 3 and 21. Counting with the test's own AST walk over
    each release's own sources: `v0.2.32`..`v0.2.36` are 21 and 3, `v0.2.37` is 22 and 4. The release added
    the sites and left its own list behind. Both new sites are safe to list: `setup.py:9453`
    (`refresh_untouched_config`) re-runs setup itself (`sys.executable setup.py --setup --yes --no-start ...`)
    and inherits the variable, because setup's `main()` calls `quiet_crash_env()` for its own process
    (setup.py:16581-16583). The site `serve/telemetry.py:1877` (`_windows_hip_device_names`, Windows only) runs
    `python -c` over `amdhip64.dll` through ctypes and starts nothing of Strata's. The fork patches nothing here
    (the rule at the top of `AGENTS.md`). The counts stay upstream's to correct. So `py-tests` stays red on
    these two lines until it does.
  - `tests/terminal/test_qwen4_route_move.py::TheMove::test_pictures_stay_on_with_the_reader_of_the_engine_and_the_1024_budget`
    gives the move `vram_gib=12.0`. The v0.2.37 card rule (#10504: `qwen4_family.main_reader_kind` ->
    `vision_reader.default_mode`, `GPU_MIN_VRAM_GB = 23.0` in `strata_control/vision_reader.py:38`) answers `cpu`
    under 23 GB. So the moved config writes `"gpu": false` and the case still asserts `True`. It is not this PC's
    card: the figure is an argument, so the case is red everywhere.
  The same worktree hangs in the serve suite where this fork used to: `serve/test_vision_workdir.py:111`
  stops at the same `serve/server.py:3835` / `serve/server.py:4051` pair (dump after 60 s). So upstream's
  own `py-serve` cannot finish either. The fork's one line there (the fake reader's `RLock`) is the only
  reason the step is green here.
- v0.2.41 brings fifteen red `py-serve` lines that are upstream's, not this fork's. The suite finishes here
  (21m59s, 3600 passed, 36 skipped, 37313 subtests passed — the RLock fix above holds and the v0.2.37 hang
  does not come back), but 15 fail. Three are whole tests:
  `test_expert_heat.py::Page::test_the_tab_shows_only_when_the_model_saves_its_profile` (the served page
  no longer carries the `tab-btn-experts` markup the test's regex wants),
  `test_monitor.py::Monitor::test_page_and_relative_assets_are_served` (`innerHTML` now appears in the
  served `web/app.js`), `test_web_history.py::HistoryInNode::test_messages_titles_branches_and_the_browser_store`
  (a Node `deepStrictEqual` answers 1 != 0). The other twelve are the subtests of
  `test_vision_elastic_http.py::EncoderFailureHTTP::test_real_encoder_failure_retries_and_reaps_each_child`
  (3 API paths x stream on/off x retry 0/1, each answering `400` where the test wants `503`). Measured
  2026-12-23 in a clean `upstream/main` worktree (`/tmp/up0241` at `b931c3063`): the same four files fail
  the same fifteen (`3 failed, 34 passed, 1 skipped` for the first three; `15 failed` for the four together).
  The fork's whole serve divergence is four test files (`git diff --stat upstream/main -- terminal/serve/`:
  the run-config words, the average speed, the hit rate and the RLock), so the server and the web assets
  are byte-identical to upstream's. Nothing here to fix; the counts stay upstream's to correct.
- v0.2.42 (2026-12-24) keeps the same four serve reds: `check-fork.sh`'s serve step answered 4 failed of 3666 (3626 passed, 36 skipped, 22m16s) — `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, `test_web_history` — and the same four entries fail the same way in a clean worktree of `64056e7d7` (15 failed, 1 passed), the fifteen of v0.2.41. Upstream's, carried.
- v0.2.43 (2026-12-25) keeps the same four serve reds and nothing new: `check-fork.sh`'s serve step answered 4 failed — `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, `test_web_history` — the same four of v0.2.41/42, this time under `-n 10`. Upstream's, carried.
- v0.2.44 (2026-12-25) keeps the same four serve reds and nothing new: `check-fork.sh`'s serve step answered 4 failed — `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, `test_web_history` — the same four of v0.2.41/42/43, this time under parallel `-n`. Upstream's, carried.
- v0.2.41 brings ten red `py-tests` lines that are upstream's, not this fork's. Measured 2026-12-23: each
  fails the same way in a clean `upstream/main` worktree (`/tmp/up0241` at `b931c3063`) as in this checkout.
  `test_no_debugger_children.py::EverySpawnSiteIsListed` is the v0.2.37 red that stays (upstream added spawn
  sites, `serve/telemetry.py` among them, and left its list behind). Nine are new in v0.2.41:
  `test_glimmer_family.py::test_shape_engine_and_serve_adapters` (`is_glimmer_model_path` answers False for
  `"C:\\models\\glimmer\\2.5.gguf"`), `test_intel_app_install.py::CardList::test_only_linux_and_windows_with_ling_and_only_when_the_engine_is_the_intel_one`,
  `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow`,
  `test_ling32_gui.py::OnAMac::test_the_mac_paths_of_setup_go_to_the_ling_installer`,
  `test_mac_pre26_metal_env.py::EngineReading::test_those_libraries_and_the_probe_are_compiled_at_the_known_sites_only`,
  `test_no_acquisition.py::ImportGraphTests::test_static_imports_of_the_installer_are_explicit_commands_only`,
  `test_qwen4_launch.py::Flags::test_bad_values_are_refused_in_plain_words` and
  `test_unsloth_gpu_fit_0213.py::TheTerminalMenu::test_the_v100_screenshot`. The tenth is a design red of
  upstream's suite: `test_engine_deps.py::Rule::test_windows_archive_uncovered_flags_missing_amdhip64_and_glimmer_verify_enforces_zero_blas`.
  `test_ling32_package.py` imports `verify_pkg` at module level (line 19, after its `sys.path.insert` of
  `tools/packaging/ling32`), so collecting the full suite caches the ling32 module under that name before any
  test runs, and the glimmer test then checks its own archive against the ling32 naming rule and is REFUSED
  (`1 != 0`). It passes alone (16 passed) and fails in any full-suite run; measured in the clean worktree the
  same way (1 failed, 32 passed). `test_nemochonk_packaging.py` loads its module under an alias and is clean.
  The v0.2.37 red
  `test_qwen4_route_move.py::TheMove::test_pictures_stay_on_with_the_reader_of_the_engine_and_the_1024_budget`
  now passes: upstream fixed it between v0.2.37 and v0.2.41.
- v0.2.42 (2026-12-24) carries the `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red from v0.2.41: `check-fork.sh` step 2 answered 1 failed of 819 (the quantization-set assertion, now listing the v0.2.42 CHiPS/GSQ-RCO/NVFP4 rows), and the same test fails identically (1 failed) in a clean worktree of `64056e7d7`. Upstream's. The other nine v0.2.41 `py-tests` reds were not re-measured this sync (`check-fork` does not run the whole suite); they stand as recorded.
- v0.2.43 (2026-12-25) carries the same `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red: `check-fork.sh` step 2 answered 1 failed of 822 (the quantization-set assertion, now listing the v0.2.43 CHiPS-Compact / CHiPS-UD-Q4_K_XL / CHiPS-UD-Q5_K_XL / Q8_0 / BF16 rows). The test is byte-identical to upstream's and the fork's only divergence on `test_launch.py` is two screen-test deletions elsewhere in the file, so it is upstream's, carried — no worktree run needed to say so. The other v0.2.41 `py-tests` reds were not re-measured (`check-fork` does not run the whole suite); they stand as recorded.
- v0.2.44 (2026-12-25) carries the same `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red: `check-fork.sh` step 2 answered 823 passed, 12 skipped, 122 subtests and 1 failed (the quantization-set assertion, now listing the v0.2.44 CHiPS / GSQ-RCO / Q8_0 / BF16 / NVFP4 / IQ2_CH / IQ2_AH / INT4-Q4_K / Q4_K_M rows; SQ-64 and SQ-128 dropped). The test is byte-identical to upstream's, so it is upstream's, carried. The other v0.2.41 `py-tests` reds were not re-measured (`check-fork` does not run the whole suite); they stand as recorded.
- v0.2.44 (2026-12-25) introduces one new upstream red that `check-fork` does not run (it does not collect the nemochonk tests): `tests/terminal/test_nemochonk_catalog_resolve.py::Resolve::test_the_community_sizes_of_a_file_the_person_has` fails. Upstream's v0.2.44 added a `gsq_short` dict to `Catalog.resolve` in `terminal/strata_cli/launch/catalog.py` that maps `iq2_xxs` to `GSQ-RCO-IQ2_XXS` before the community-size fallback, so the community size `IQ2_XXS` no longer resolves to itself. The fork's `catalog.py`, `nemochonk_family.py` and the test are byte-identical to `upstream/main`, so it is upstream's, carried; the fork does not patch it, which would diverge `catalog.py` from upstream. Running the nemochonk tests by hand: 298 passed, 1 failed.
- `tools/test_settings_register.py::SettingsRegister::test_every_entry_has_a_valid_status` is red, and pre-existing, not from this sync: 66 entries of `terminal/data/settings-register.json` carry an empty status. The v0.2.43 register cleanup (`5048074ea`) regenerated the register from 2583 to 2647 entries and left those 66 unlabeled. `check-fork` does not run the `tools/` tests, so this does not block a sync. The other register tests pass, so the register still covers what the 0.1.96 engine reads. Fixing it means hand-assigning a status to 66 settings — a dedicated task, out of scope for a version sync. Left as recorded.
- Two more `py-tests` lines are red here and green in a clean worktree, from the owner's own files: this
  checkout keeps ten run configs in `terminal/` (`strata-*.json`, untracked), and v0.2.38's epoch-refresh
  step scans the checkout itself. `test_qwen4_route_move.py::TheUpdateStep::test_run_update_runs_the_step_after_the_shape_engine_steps_and_before_control`
  and `test_updater.py::EngineUpdate::test_update_downloads_verifies_test_starts_then_switches` expect no
  `config-refresh` row, but `updater._epoch_refresh_steps` finds the five stale untouched configs there and
  announces a refresh for each (an extra row; five `refresh` phases after `done`; the refresh itself does not
  complete in the test context — the configs keep their mtimes and epochs, measured). Measured 2026-12-23: both pass in
  `/tmp/up0241` (2 passed in 3.21s) and fail here. The session conftest isolates the remembered and app
  folders (`XDG_CONFIG_HOME` and friends to a temp home) but not the checkout's own folder; the configs are
  the owner's and stay. The two `test_drafting_sycl_paths.py` lines above are the same family: local state
  beside the checkout the tests read.
- `cmake-cpu` reports one red test, `direct_file_async_test`. It writes its file to `/tmp`, and `/tmp` is
  tmpfs on this PC. There `DirectFile` cannot open with `O_DIRECT` (errno 22, measured). Measured
  2026-12-18: the same source with the temp file on the ext4 disk passes ("passed queued reads, short
  EOF, wake, close drain, reopen"), and `DirectFile` reads 4096 bytes fine there. So it is the machine's
  `/tmp`, not the code. Fixing it for real means the test honouring `TMPDIR`. That is upstream's file to change.
- `cmake-cpu` brings a second red from v0.2.37. `arch_defaults_test` fails two checks:
  `FAIL line 553: std::getenv("STRATA_PF_FUSED") == nullptr` and the same at line 555. The engine's gfx12
  table sets that switch (`engine/include/strata/core/gfx12_extra.hpp:71`, `{"STRATA_PF_FUSED", "1"}` inside
  `gfx12_value_changing_env`). But the test's block at `engine/src/core/arch_defaults_test.cpp:546-555`
  applies `gfx1201` (discrete) and `gfx1152` (integrated) and still expects nothing. It is not this PC and
  not this fork: the test binary fails the same two lines with an empty environment (`env -i`). The same
  two tests fail in a clean worktree of `upstream/main` (`99% tests passed, 2 tests failed out of 280`,
  `168 - arch_defaults_test (Failed)`, `262 - direct_file_async_test (Failed)`). The preset went from 220
  tests at v0.2.33 to 280 at v0.2.37. The CPU build itself compiles clean here. This fork's CUDA builds
  (the two geometries of `git buildall`) are the ones this PC runs.

## What this fork changes in tracked files

    AGENTS.md                                      the rule below              keep: this fork's rule
    LOCAL.md                                       these notes                 keep: this fork's notes
    engine/cmake/strata_gpu_engine.cmake           the link fix above          keep: needed to build
    engine/src/kernels/cuda/qsa_decode_attn.cu     the pre75 probe's args      keep: nvcc 13.3 needs them
    terminal/build-local.sh                 build, install, pin         keep: how the engine is built here
    terminal/strata_control/fork_engine_source.py  the fork's own rule         keep: nothing to resolve, no upstream file
    terminal/strata_control/updater.py             the guard in `_download`    keep: where an engine download starts
    terminal/conftest.py                           `STRATA_ENGINE_SOURCE=feed`  keep: upstream's update tests need their downloads
    terminal/tools/check-fork.sh                   the short check             keep: what to run after a sync
    terminal/tools/fork-strip-ui.sh                the strip list              keep: what a sync brings back
    terminal/requirements.txt (-dev, no -monitor)  no textual, no rich         keep: what this PC installs
    terminal/strata_cli/monitor_commands.py        the plain refusal           keep: the monitor's entry point
    terminal/strata_cli/launch/cmd.py              plain questions instead     keep: the launch entry point
    tools/check, .github/workflows/{check,snapshot}.yml   no app or host steps  keep: what the checks run
    terminal/tests/snapshot/{matrix,driver,test_config_snapshot,report}.py     two entry points, no Node
    terminal/data/settings-register.json           regenerated                 keep: the register names the code
    docs/brand/, docs/README.md, docs/MEDIA_KIT.md, README.md, docs/lang/*      the logo's new place
    terminal/setup.py                              `--build` for the shapes    optional now
    terminal/tests/terminal/test_q4_programs.py    the tests of that           optional now
    terminal/tests/terminal/ (about 40 files)      app and screen halves out   keep: what is left still checks it
    terminal/tests/terminal/test_fork_no_ui_tests.py  a sync's coupling guard  keep: it names what came back

Nothing goes back to upstream (see the rule below), so a sync only has to keep these. The last two are
covered by `terminal/build-local.sh`, which needs no change to `setup.py`. Dropping them
leaves eight tracked files: the rule, these notes, the cmake fix, the build script, the check script, the
policy file, the guard and the test line.

## Tracking what the fork carries that upstream does not

The fork's divergence from upstream is the commits reachable from `main` but not from `upstream/main`.
List them, old and new:

    git forklocal                          # the alias; this checkout has it, a fresh clone does not
    git log --oneline upstream/main..main  # the same range without the alias

Put the alias in this checkout's `.git/config`, beside the sync and build ones:

    git config alias.forklocal 'log --oneline upstream/main..main'

The range is the whole divergence: the strip and its follow-ups, the engine build and check scripts, the
docs notes, and any pull request this fork merges. The merge commits in it are the syncs carrying upstream
in, not new work. Add `--no-merges` for only the fork's own edits. At v0.2.39 it is 28 commits
(2026-12-22), the newest two the v0.2.39 merge and its cleanup. At v0.2.41 it is 39 as of `9f1058e68`
(2026-12-23, `git rev-list --count upstream/main..main`), the newest four the v0.2.41 merge, its register
cleanup and two notes commits: the sync facts and the suite-reds record.
At v0.2.42 it is 43 as of `b495c18ad` (2026-12-24, `git rev-list --count upstream/main..main`), the newest two the v0.2.42 merge and its cleanup.
At v0.2.43 it is 51 (2026-12-25, `git rev-list --count upstream/main..main`): 50 at the parallel-check commit `900810930`, the newest three the v0.2.43 merge (`2d80610dd`), its cleanup (`5048074ea`) and that commit; this note is the fifty-first.
At v0.2.44 it is 53 (2026-12-25, `git rev-list --count upstream/main..main`): 52 at the v0.2.44 merge (`0776b2f65`); this note is the fifty-third.

A pull request this fork merges while upstream has not taken it is fork-local by definition. The rule
in `AGENTS.md` (never open or offer a pull request from here) keeps it a local commit. Keep a ledger of
those so a later sync or reader knows it is deliberate:

| pull request | what it adds | state | why |
|---|---|---|---|
| #10847 | NemoChonk opt-in sm_70/75 FP16 WMMA tensor-core path, `engine/src/nemochonk` | not merged, 2026-12-22 | Open upstream, absent from v0.2.39. Its `nc_engine.cu` still reads that tensor-core kernels exist only for NVIDIA sm_80+. It conflicts with v0.2.39 in 4 of its 8 files. NemoChonk is not built or served here (the shape above), and this PC's Qwen4 runs never touch it. So the gain is latent. Revisit if a NemoChonk build is added. Otherwise let upstream merge it and the next `git sync` carries it. |
| #7983 | opt-in `--kv nvfp4` (NVFP4-G16 KV cache) for Qwen4-35B-A3B `q4_lite` CUDA: `kv_nvfp4.hpp` + `kv_nvfp4.cu` + `kv_nvfp4_parity.cpp`, KV wiring in layer/verify/mtp/prefill/generate/kv_stream/conversation_snapshot, Metal link stubs | merged into main (fork-local), 2026-12-22 | Carried from stdray/Strata `7e81707da` (their rebase of PR #7983 by EscobozaEstrada, tracked in issue #10950). Upstream has not merged it, and #10950 is still an open question. Verified here (TITAN RTX sm_75, CUDA 13.3, q4_lite): build + `kv_nvfp4_parity` + `kv_q4_parity` pass. The SM80+ TC prefill (`KV_MODE 6`) is not exercisable on Turing, which falls back to the decode kernel (`KV_MODE 4`). The v0.2.41 sync (2026-12-23) did not conflict on these 18 files: upstream edited `generate.cpp` (+269 lines), `window.cpp`, `verify.cpp` and `strata_gpu_engine.cmake` (+7) around the nvfp4 wiring, not on it, and the merge took both sides. The rebuilt 0.1.93 q4_lite engine passes the build; the KV parity tests were not re-run after the sync. If a later sync conflicts here, resolve then, or drop this commit for upstream's. The v0.2.42 sync (2026-12-24) did not conflict on these files either: the merge took both sides and the wiring stayed in layer/verify/prefill/generate/window.cpp; the rebuilt 0.1.94 q4_lite engine passes the build; the KV parity tests were not re-run. |
| #10883 | glimmer: sm_75 (Turing) Tensor Core FlashAttention, `tc16`, BF16 `cond_loop`, 264 MiB prefill pool, in `engine/src/glimmer` (5 files) | merged into main (fork-local), 2026-12-23 | This PC's card is sm_75. Upstream turns the glimmer Tensor Core paths off below sm_80. This PR opens them for sm_75. The request is still open upstream. On this TITAN RTX (sm_75, CUDA 13.3), `strata-glimmer` builds and `--version` runs. The author measured speedup and greedy parity on RTX 2080 Ti. The v0.2.41 sync (2026-12-23) conflicted in 2 of the 5 files (`glimmer_engine.cu`, `glimmer_tc16_wide.cuh`; 4 hunks): upstream rewrote the same functions (sm_86 tiled dequant, a new smeta/sqs staging layout, strict-sm_70 Volta files) while the fork's sm_75 paths stayed. Resolved keeping both sides: the fork's 264 MiB single-pass pool and single-panel prefill chained with upstream's sm_86 branch and its full dequant dispatch; upstream's staging rewrite took the conflict where the fork's old layout no longer existed. Measured after the rebuild (0.1.93, same box and config as the 2026-12-23 baseline): decode 38.5 -> 46.2 tok/s (+20%), 4K prompt 656 -> 1347 tok/s (+105%), 16K prompt 455 -> 1284 tok/s (+182%), agent decode 29.9 -> 42.1 tok/s (corpus changed, not directly comparable); `docs/bench-results/2026-12-23-community-titan-rtx-glimmer-gsq-rco-iq3-s-2/`. The v0.2.42 sync (2026-12-24) conflicted in the same two files (`glimmer_engine.cu`, `glimmer_flash_attn_tc.cuh`; 4 hunks): upstream's `template <bool SEG>` bm128 prefill signature and its `d_min_pos` parameter won the hunks where the fork's old layout no longer existed; the fork's sm_75 enablement survived in full (`available(sm_major, sm_minor)`, the `GLIMMER_FATC_SM75` macro, the m16n8k8/ldg fallbacks, `sm_minor` at the four launcher call sites, the tc16 `bf16x2_sm75` path, the unit-test `has_tc16`). Rebuilt 0.1.94: `strata-glimmer` builds and `--version` runs; greedy parity and the new segmented-prefill path on sm_75 were not re-measured. |

## What to check after a sync

`python tools/check` used to run everything: 6,662 Terminal cases, 2,844 server cases, the host (the app) and
three engine compiles. That was well over an hour. After the strip there is no host step and no screen case left to
wait for. Measured 2026-12-18 on the TITAN RTX box at v0.2.33, then again on 2026-12-21 at v0.2.37 (the
merge of 924 upstream commits) on the same box:

    py-tests   5,946 cases   22m12s   5,874 passed, 70 skipped, 2 failed (the `../Strata-data` line above)
               36m26s             4 failed: the same two lines, plus upstream's own two from v0.2.37
                                      (the second bullet of "When something is wrong")
    py-serve   2,862 cases   20m00s   2,843 passed, 19 skipped, 0 failed
             3,317 cases   30m03s   3,293 passed, 24 skipped, 0 failed, the step FAILED: the suite hung at
                                      94% (the two paragraphs below), until the fork fixed the fake's lock
               21m50s             1 step passed, after that line (the suite fits its 1800 s again)
    py-tools   2,923 cases   11m23s   2,890 passed, 32 skipped, 1 failed: the bench-results index (above)
              2,993 cases   10m55s   2,961 passed, 30 skipped, 2 failed: the index again, and upstream's
                                      dead anchor in docs/AMD_HIP.md (both above; 1,403 subtests passed)
    docs       7 lines        0m12s   6 pass, the same bench-results index line
               7 lines        0m14s   6 pass: the same bench-results index line, after `capability_table.py
                                      --write` (upstream's committed docs/CAPABILITIES.md still said v0.2.36
                                      while docs/data/release.json said v0.2.37; `capability_table.py --check`
                                      answers `capability table: ok` once it is regenerated)
    snapshot     63 cases      5m01s   the two entry points, goldens unchanged from upstream's
    cmake-cpu   220 tests       -     219 pass, 1 failed: `/tmp` being tmpfs (above; measured 2026-12-18)
              280 tests     4m13s   2 failed out of 280 (5 skipped): that one, and upstream's own
                                      `arch_defaults_test` (above); the step includes configure and build

`py-serve` has the shortest ceiling of the long steps in `tools/check` (1800 s, `TIMEOUTS` in that file).
At v0.2.37 it never reached the ceiling at all: the suite stopped at about 94% of its cases with no
failed test, and the step was killed. The log said `FAILED ... timed out after 1803 s` (30m03s, 3,293 passed, 0
failed). A run without a ceiling hung in the same place for over half an hour. `--timeout-scale 2` changes
nothing, because the suite is hung, not slow.

`pytest-timeout` is not installed here. So a hung case is named with pytest's own faulthandler (pytest
9.1.1): `-o faulthandler_timeout=240 -o faulthandler_exit_on_timeout=true`. That is what named this one:
`serve/test_vision_workdir.py::RunningReader::test_a_picture_is_read_after_the_folder_of_a_running_reader_returns`.
It was blocked at `serve/server.py:3835` (`restart`, `with self.lock:`) entered from `serve/server.py:4051`
(`encode`, which already holds that lock). The deadlock is in the test, not in the server.
The case builds its reader with `server.Vision.__new__` and gives it `v.lock = threading.Lock()`. But
`Vision.__init__` (serve/server.py:3556) makes an `RLock` precisely because `encode` calls `restart` under
the lock. The fake's plain lock cannot be re-entered, so the case waits on itself. The real server, with
the RLock, does not. The fork's fix (this commit) gives the fake an `RLock`. That file answers
5 passed in 0.38 s, and the whole `serve/` suite finishes. Two more fakes build a `Vision` with a plain
`threading.Lock()` (serve/test_vision_cache.py:54, serve/test_vision_tool_image.py:68). Their cases do not
remove the reader's folder, so they pass. The same trap waits there if a future case does.

This PC runs a server and an agent, not the screen. So `sh terminal/tools/check-fork.sh` covers its
surface in 27m46s (measured 2026-12-18, every step green): this fork's own rules and the coupling guard,
the plan/feed/pin/engine-component paths (785 cases), the Control plane with lifecycle and process
handling (92), and the whole server suite (2,843). It skips the compiles. Run the whole check before a
merge. Run this one to know the machine you use is fine. Neither replaces building the engine after a
sync that touched `engine/` (`git buildall`). Measured 2026-12-21 at v0.2.37: steps 1-3 (this fork's own
tests, the plan/feed/pin/engine-component paths, the Control plane) all passed. The run ended
`check-fork: 1 step(s) failed`. The one red step was the serve suite, which hung at 94% of its cases with
no failed test in the log: the fake-lock deadlock below.

At v0.2.43 (2026-12-25) the same check ran in 507 s against 2039 s sequential, about four times faster, and ended `check-fork: 2 step(s) failed` — both carried: step 2's Mac-catalog quantization red (1 of 822) and the serve suite's same four upstream reds. The speed is `-n`. `check-fork.sh` runs the plan/feed and Control-plane steps with `-n $JOBS` (JOBS is nproc//2, capped at 16; `JOBS=1` runs them one at a time) and passes `--jobs` to the serve step, where `tools/check` now hands `-n` to its pytest steps as well. That is safe because the serve suite binds ephemeral ports (`serve(svc, port=0)`) and conftest gives every xdist worker its own temp XDG folder, so workers do not collide; measured, steps 1-3 give the same results under `-n` (step 2 171 s against 632 s, step 3 34.5 s against 248 s) and serve the same four reds. `--jobs 1` puts a `tools/check` step back on one worker.
At v0.2.44 (2026-12-25) the same check ran in 618 s under `-n` and ended `check-fork: 2 step(s) failed` — both carried: step 2's Mac-catalog quantization red (1 failed of 823 passed) and the serve suite's same four upstream reds. Nothing new.

The full check's snapshot step runs the same way (pytest-xdist 3.9.0 is installed in `terminal/.venv`; each test gets a private temp HOME and the goldens are read-only), and it is far heavier than at v0.2.37: the three slowest drafting cases run 293-302 s each (measured 2026-12-25), against the whole 63-case suite taking 5m01s there. A faulthandler ceiling under 300 s kills them (`Timeout (0:05:00)` dumps, a worker "crash" that is not a test failure); rerun those cases with no ceiling.

A sync that touches `engine/` must build, and the build can be the thing that breaks. At v0.1.89 the
q4_lite CUDA build stopped on an upstream template argument nvcc 13.3 refuses (see the
`qsa_decode_attn.cu` line in the table above). `git buildall` is the check for that. It is the step
that turns a merged release into the engine this PC runs.

`AGENTS.md` is a file upstream edits (it carries the release and engine versions). So expect a stop
there on some syncs. Take upstream's file and paste the rule back:

    git checkout --theirs AGENTS.md
    # then add this block after the "## Contributing a change or report" heading:

    **Never open an issue or a pull request from this checkout, and never offer upstream a fix.** This fork
    follows upstream: it takes upstream's releases, versioning and defaults, and the sync runs one way
    only, upstream to fork (`git sync`, see [LOCAL.md](LOCAL.md)). Do not prepare a PR branch, do not push
    a branch for review, and do not spend work on what upstream would accept: a change this fork needs
    stays in this fork's own commits. CONTRIBUTING.md still says how a change here is written, checked and
    measured.

The cmake file, the `setup.py` hunk and the `updater._download` guard rarely meet an upstream edit in
the same lines. If one does stop the merge, keep the fork's side (`git checkout --ours <file>`) and
rebuild. The guard is three lines at the top of the function. When upstream rewrites `_download`, move
them back to the top of the new one. Otherwise every engine feed is open again.

# LOCAL.md - notes for this fork only

This file is tracked by the fork. Upstream contains nothing at this path. A sync never touches it. This file explains how the fork stays in step with upstream. It also explains how the Qwen4-35B-A3B engine is built here instead of downloaded. Nothing here writes outside the checkout and the Strata data folder (`~/.local/share/strata/`). Nothing here writes to `~/.local/bin`. Nothing here puts scripts in the home folder.

The terms upstream and fork have a fixed meaning here. Upstream is the main Strata repository. The fork is your local copy of Strata.

## The remotes

These remotes point to the fork and the release.

    origin   https://github.com/victorgabr/Strata.git   the fork
    upstream https://github.com/Niko1221/Strata.git     the release

## Keeping the fork in step: one command

Run `git sync` to update the fork from upstream.

    git sync

The alias fetches upstream. It merges `upstream/main`. It pushes to the fork. If the merge changed anything under `engine/`, the alias also rebuilds and reinstalls every engine of this checkout from source. That is the `--all` build. It builds the Qwen4 shape engine and the engine that other models use. Read the next section for details.

Aliases live in `.git/config`. That file holds the configuration for this checkout. It is not a file in the repository. The aliases exist only inside this checkout. Git ignores them in another clone. A fresh clone starts without them. Set them again in a fresh clone, or use the plain commands under this heading:

    git config alias.sync '!f() { before=$(git rev-parse HEAD); git fetch upstream --prune && git merge upstream/main && git push origin && git push origin --tags; after=$(git rev-parse HEAD); if [ "$before" != "$after" ] && git diff --name-only "$before" "$after" | grep -q "^engine/"; then echo "engine/ changed: rebuilding every engine from source"; sh terminal/build-local.sh --all; else echo "engine/ unchanged: the installed engines are still the ones built from this checkout"; fi; }; f'
    git config alias.buildall '!sh terminal/build-local.sh --all'
    git config alias.q4  '!sh terminal/build-local.sh'
    git config alias.q4check '!sh terminal/build-local.sh --status'

The same update without aliases works from anywhere inside the checkout:

    git fetch upstream --prune && git merge upstream/main && git push origin
    sh terminal/build-local.sh --all      # only when the merge touched engine/

`git buildall` or the plain line above builds everything every time you take the latest changes. Ninja is incremental. An unchanged checkout finishes in seconds instead of a second compile.

Tags ride along with every push. A fetch takes every upstream tag:

    git config remote.origin.tagOpt --tags
    git config remote.upstream.tagOpt --tags

Do not use `git config --add remote.origin.push ...`. A push refspec on the remote replaces the branch push. Then `git push origin` carries tags only and never updates `main`. It answers 'Everything up-to-date' while the fork falls behind. That happened here on 2026-12-09.

`tagOpt --tags` does not do what people trusted it to do. On 2026-12-21 with git 2.55, `remote.origin.tagOpt=--tags` was set. `git push origin` printed 'Everything up-to-date'. It left a tag off the fork. The tag was created minutes earlier. `git push origin --tags` pushed it. After the v0.2.37 sync, the fork was missing 9 tags (`v0.2.30` .. `v0.2.37`, `main-v0.2.29`). `git push origin` reported those tags as updated. So the push is two commands. The alias above carries both:

    git push origin && git push origin --tags

The sync mirrored 93 tags on 2026-12-08. Upstream had 102 tags (unpeeled) on 2026-12-21. The fork now has the same set. The GitHub 'Sync fork' button copies no tags. The push above keeps the tags on the fork. If upstream retires a tag, run `git push --prune origin`. After any sync, make sure that the fork contains the commits and the tags:

    git rev-list --count origin/main..HEAD      # 0
    comm -13 <(git ls-remote --tags origin | sed 's|.*refs/tags/||' | grep -v '\^{}' | sort) \
             <(git tag | sort)                  # empty

## The engine is built here, never downloaded

Use `--build` first. The flag means 'compile the engine instead of using the ready-made one'. This flag comes from upstream issue #6588. It is not a patch of this fork. With `--build`, setup step 4 compiles the engine from `engine/` and skips the fetch. The package that this route avoids is 718 MB and named `strata-q4-lite`.

    sh setup.sh --build --yes --family qwen4-35b-a3b --model UD-IQ4_XS \
        --data-dir /home/vl8fn/gitRepos/Strata-data --vision no

The flags `--family` and `--model` choose the model. The flag `--data-dir` names the folder that already holds the weights. The flag `--vision no` skips the 0.9 GB picture reader, which reads images for the model. The reader file is `mmproj…gguf`. It is model data, not an engine. The flag `--yes` accepts the recommended answers. Run `sh setup.sh --help` for the other flags. The token is `--vision no`. Argparse refuses `off`. `terminal/setup.py:17498` offers `yes`, `no`, `none`, `gpu`, and `cpu`.

A fresh checkout builds the shape engine of any family the same way. `build_shape_engine` takes `hy4`, `inkling2`, `ling32`, `glimmer`, `nemochonk`, and the q4_lite geometry. Use one run with `STRATA_ENGINE_SOURCE=feed` for a PC that wants the engine from the feed. That run uses the feed engine instead of the local build. That run takes the signed package.

If you need to rebuild the engines after a setup, run the fork script without another setup. The script compiles, installs, and pins in one command. A pin selects one package for that shape. The script is a tracked file of the fork. It finds its own checkout. It works from any folder inside the checkout.

    sh terminal/build-local.sh              # build, install, choose
    sh terminal/build-local.sh --all        # also the engine of every other model
    sh terminal/build-local.sh --no-build   # install and choose the build that is already there
    sh terminal/build-local.sh --status     # what setup and `strata launch` will use
    git q4                                         # the same as the first line (alias, see above)
    git buildall                                   # the same as --all
    git q4check                                    # the same as --status

The script compiles `terminal/engine-q4_lite` with `-DSTRATA_GEOMETRY=q4_lite`. It writes an engine package at `~/.local/share/strata/components/shapes/q4_lite/engine/<version>-linux-x86_64-cuda-local/`. It then chooses that package. The choice is a pin in the `.updates/state.json` file for that shape. No change to `terminal/setup.py` is needed. Nothing here conflicts with an upstream merge.

The script accepts a package marked `"local": true` and unsigned. It refuses one only when `STRATA_REQUIRE_SIGNED_COMPONENTS` is set. That variable is not set.

The script uses such a package only while the pin selects it. That is why the script pins it.

`shape_engine.ensure()` runs at setup step 4 and at `strata launch`. It downloads only when the feed version is newer than the newest installed version. The version built from the merged source equals the feed version. So `ensure()` answers 'current' and fetches nothing.

The checkout must keep one file for the build to work. `engine/cmake/strata_gpu_engine.cmake` links `strata_kernels_cpu` into `strata_core`. Upstream links it into the program targets and into `strata_engine`, not into `strata_core`. On this tree, a CUDA build at `-DSTRATA_GEOMETRY=q4_lite` failed to link without the line. The error was `undefined reference to strata::kernels::cpu::expert_layout()`. Upstream has its own recipe for this shape in [docs/QWEN4_35B.md](docs/QWEN4_35B.md). That recipe uses CUDA, `-DSTRATA_GEOMETRY=q4_lite`, and target `strata`. The script configure line mirrors that recipe. The CI q4_lite job builds the Intel SYCL package (`.github/ci/intel0178/build_pkg.sh`), not a CUDA one. This link stays a fork commit. No pull request is opened. The rule is at the top of `AGENTS.md`.

The checkout must also set `CMAKE_CUDA_ARCHITECTURES` to the card for this PC. The card is `sm_75`, a TITAN RTX. The system refuses the package as built for other cards.

## The engine of every other model: `--all`

`--all` adds a second build folder, `terminal/engine-main`. It compiles at the default geometry. This is the engine that Qwen3.8-Flash-Next and every other model runs on. The idea is the same, and it uses the code from upstream.

`strata_control/local_engine.py` `add_build` copies the build into `~/.local/share/strata/components/engine/<version>-linux-x86_64-cuda-local/` as a local, unsigned package. `strata components add-build` is the same call. Then `engine_library.use_engine` pins it as the 'qwen' family engine. A rebuild of the same version replaces the local package. The script never deletes a downloaded package. The second engine lets one command after a sync leave no engine downloaded. This model does not need the second engine.

## A new shape needs a build here, not a download

The refusal is a rule, not a list. `fork_engine_source.refuses()` says yes for anything that `shape_engine.shape_of_component()` recognizes. This rule closes the engine feed entry for every shape without an edit to the fork. If `build-local.sh --all` does not compile a shape, the system offers the model. The system then stops it with the build line. The system never downloads it.

v0.2.37 adds the NemoChonk shape. The family file is `terminal/strata_control/nemochonk_family.py`. The shape is `nemochonk`. The component is `strata-nemochonk`. The program is `strata-nemochonk`. The engine is in the tree at `engine/src/nemochonk`. The CMake target is `strata-nemochonk`. The build is standalone, as glimmer is. Run `build-local.sh --nemochonk` or `--all` to compile it into `terminal/engine-nemochonk`. The script installs and pins it as a `shape:nemochonk` local package. The `build_shape_engine` step in setup compiles it when the engine is missing and the download is refused. The CUDA list names `sm_75`. The TITAN RTX builds `strata-nemochonk 0.1.94` for `sm_75` in 52 seconds. The package is pinned at `shapes/nemochonk/engine/0.1.94-linux-x86_64-cuda-local`. Serving also needs `STRATA_NEMOCHONK_BACKENDS=cuda`. `nemochonk_family.engine_offered()` asks the loaded feed for a `strata-nemochonk` row of this platform and backend. This row is worth nothing here because the download is refused. The local build fills that gap. No NemoChonk model ran on this PC as of this note. The performance is not measured.

The refusal is one call, and it covers all of them. Run it in `terminal/`:

    cd terminal && python -c "from strata_control import fork_engine_source as f; print([f.refuses(s) for s in ('engine','app','strata-q4-lite','strata-inkling','strata-hy4','strata-ling32','strata-nemochonk','control')])"
    # [True, True, True, True, True, True, True, False]

Use `sh setup.sh --build` for the route that the refusal line offers. It reaches every shape above in the lead section. This section covers the one shape that the two build folders used to miss.

The geometry headers for `q4_mid`, `q4_big`, and `q4_deep` exist under `engine/include/strata/core/geometries/`. `shape_engine.SHAPE_RE` names `q4_mid` as an example. No Control family or feed model used these geometries in v0.2.37. Build nothing extra for them yet.

## No screens, no desktop app

A screen is an interactive interface in a terminal. This PC runs `sh setup.py --host ...` once. It answers agents over the network. It serves the OpenAI- and Anthropic-compatible API, the web page, and the Terminal commands with flags. It has no screen wizard, no interactive monitor, and no desktop app. So this fork deleted those parts of upstream from the v0.2.37 base:

- `app/` the desktop app and its Node host (1,519 files)
- `terminal/strata_cli/launch/{screens,app,widgets,monitor_ext}.py` the screen files
- `terminal/strata_cli/{monitor,overview,dashboard,detail_dashboard,consoleinfo}.py` the monitor and dashboard files
- `terminal/strata_control/app_policy.py` the app copy of the configuration rules
- `terminal/tools/{portable_monitor_smoke,portable_monitor_pty_smoke,monitor_soak,test_appimage_elf}.py` the monitor and AppImage tests
- `tools/packaging/monitor_bundle.py` the portable monitor bundle
- `tools/release/app_mode_install_gate.py` the desktop app install mode
- `.github/workflows/terminal-portable-monitor.yml` the CI job for that monitor
- 49 test files under `terminal/tests` the screen, bundle, app installer, and two Load entry points of the configuration snapshot
- `docs/terminal-previews/` the text and picture captures of the screens

This PC keeps the API, web page, and key in `serve/`. It keeps `setup.py` and `strata launch` with flags. It also keeps `strata status`, `strata logs`, and `strata components`. It keeps the Control plane, the engine build, and the engine tests.

The screens stayed out on 2026-12-25. A TUI is a text-based user interface. Bringing the screens back required 44 test files. It also required the portable monitor chain (`tools/packaging/monitor_bundle.py`, its smoke tools, and its CI job). It also required `textual` in the runtime. The configuration snapshot test did not finish. Driving the TUI steps hung for 13 minutes in this checkout and 15 minutes in a clean `upstream/main` worktree. `terminal/tests/snapshot/test_drafting_round_trip.py` gave no answer. Nothing in the path of this PC needs a screen. The `--build` option in setup, `strata launch` with flags, and `strata monitor --once` make the same decisions in plain lines.

The fork edited the files that stay. It did not delete them:

- The file `terminal/requirements.txt` installs no `textual` and no `rich`. The file `terminal/requirements-monitor.txt` stays, but setup never reads it. `runtime_packages()` does not load it. `textual` is never installed here. The runtime of this fork carries no screen wheels. The pin remains so the packaging inputs of upstream and `tools/packaging/locks/` still resolve.
- `strata launch` with no flags asks in plain lines. This is the path that upstream itself takes with `--no-tui`, on a machine with no `textual`, or with nobody at the keyboard. The interactive `strata monitor` says what to use instead: `strata monitor --once`, `strata status --json`, `strata logs`, and the web page of the server. It then stops. Nothing else changed. The plain-path tests of upstream still pass.
- The feed refuses the desktop app package like an engine. `fork_engine_source.refuses("app")` is true because this fork has no app to update.

`tools/check` has no `host-typecheck`, `host-test`, `host-build`, or `app-gate` step. The files `check.yml` and `snapshot.yml` no longer install Node. The configuration snapshot has two entry points (`setup`, `launch`). Golden files are expected outputs for comparison. The fork regenerated the golden files with `STRATA_SNAPSHOT_UPDATE=1`. It removed 5,328 lines and added none. So the `launch` and `setup` records are byte-identical to upstream.

The fork regenerated `terminal/data/settings-register.json`. `LAUNCH_PATHS` in `tools/settings_register.py` has no `app/host/server`. The hand-kept entries that cited the `.mjs` and `.ts` files of the host now cite `terminal/strata_control/qwen4_family.py` and `ling32_fit.py`. The logo moved from `app/host/public/brand/` to `docs/brand/`. `README.md` and `docs/MEDIA_KIT.md` still resolve. The `launch_settings` rows of that file are hand-kept. The generator copies them. It never scans them. So a row that upstream adds for the app host survives a regeneration and turns `python tools/settings_register.py --check` red. The command opens every `where` file. Each file must contain the cited text. Run `python tools/settings_register.py --check` after every sync. If the `app/...` row appears, drop it. On 2026-12-21, that row was `--expert-skip LEVEL` and cited `app/host/server/ling32.mjs`.

A sync brings a deleted file back whenever upstream edited it. It also brings files that upstream created under a deleted path. Those files merge in with no conflict at all. There were 24 under `app/` on 2026-12-21. The command `git rm` refuses a staged new file. That is why the script now passes `-f`. Make sure that what came back is stripped again:

    sh terminal/tools/fork-strip-ui.sh --check     what is there now
    sh terminal/tools/fork-strip-ui.sh             remove it, regenerate the register and the goldens
    python tools/settings_register.py --check      the register's hand-kept rows still name only files here

The script holds the paths that it works from. It prints the few in-file edits that you must inspect by hand. A merge keeps those lines on their own unless the merge stopped in exactly those lines.

The fork also edited the tests that stay. It did not only delete them. About forty tests compared the Terminal with files in the app. Those files were `src/locales/*-en.json`, `native-resources.mjs`, `native-settings.mjs`, `control-runtime.mjs`, `tauri.conf.json`, and `Cargo.toml`. The tests also drove a screen or the rich dashboard. They also built the portable monitor bundle. The fork dropped those halves and kept the rest of each test. The tests still cover Terminal rules where they can.

- `test_drafting.py` keeps the reason table and the log mapping. It no longer compares the nine app catalogs.
- `test_connections.py` keeps the CLI and plain-proxy tests. It drops the `monitor.pyz` halves.
- `test_status_without_rich.py` expects the refusal line of this fork for `strata monitor`.

Whole tests went only where the subject was the deleted thing. `test_release_config.py` lost the app release configuration. `test_tuiqa_version.py` lost the app version. `test_access_cursor_key.py` lost the `Access` screen. `test_visual_detail.py` lost the rich detail page.

The packaging tests under `tools/` followed the same pattern. `tools/test_app_mode_install_gate.py` went with the gate it tested. `test_check_harness_bundle.py` lost the half that read the app `harness-pin.json`. `test_appimage_build.py` no longer compares the AppImage manifest with the Node and harness pins of the app. It compares the fields of the manifest itself. The AppImage chain in `tools/packaging/appimage/` builds the AppImage for the desktop app from Tauri output. Nothing on this PC runs it. The scripts stay for reading.

Three server tests followed the same pattern. The test for run configuration words no longer reads the app `run-config-check.mjs`. It compares the refusal sentence of the server with its own parser. The average-speed test no longer reads the deleted Terminal Overview. The VRAM-hit-rate test lost the half that read the app `Monitor.tsx`.

To find this kind of dependency after a sync without reading a page of failures, run:

    python -m pytest terminal/tests/terminal/test_fork_no_ui_tests.py    # also step 1 of check-fork.sh

It scans every test under `terminal/tests`, `terminal/serve`, and `tools`. There are 691 files here. It fails with the file and line of any test that imports a deleted module or names a deleted path. It also catches a path built with `/`, as in `ROOT / "app" / "desktop" / "harness-pin.json"`. It fails if any deleted module becomes importable.

## Why setup can still ask for the 718 MB

The rule in `shape_engine.ensure()` runs at setup step 4 and at `strata launch`. It makes one comparison. It compares the newest installed package for the shape with the newest feed package for this PC. It fetches when nothing is installed or the feed is newer. The pin and `--build` do not change that choice. On 2026-12-09, the feed offered `0.1.77` (717,974,995 bytes), and this PC had `0.1.78`. The answer was 'current' and 0 bytes.

Since 2026-12-17, the fork refuses the package before it requests a byte. `terminal/strata_control/fork_engine_source.py` decides. The function `updater._download` is the only place where an engine download starts. It refuses the package before it opens a connection. It also gives the reason. The message is 'this Strata compiles its engines here', with the build command. The fork refuses the Strata engine (state name `engine`), the engine for every shape (`strata-q4-lite`, `strata-hy4`, `strata-inkling`, `strata-ling32`), and the desktop app (`app`). This fork does not carry the desktop app. The fork refuses these packages for `setup`, `strata launch`, `strata update`, and `strata install`. The fork does not refuse Control, model files, tokenizers, and picture readers. They are not engines or the app. A run can request a package with `STRATA_ENGINE_SOURCE=feed`. The test session sets it so the update tests of upstream keep their downloads.

After the guard, a run cannot start that download. The run stops with the refusal line. The installed engine keeps serving. A 718 MB request means one of these causes:

- The guard can be gone because a sync removed its three lines at the top of `updater._download`.
- The environment can also set `STRATA_ENGINE_SOURCE=feed`.
- The component folder is empty: `~/.local/share/strata/components/shapes/q4_lite/engine`.
- The run used a different folder. `STRATA_COMPONENTS_DIR` can be set. Setup can also start under another user. `sudo ./setup.sh` reads the folder of that user.

The top section lists both build routes. Use `sh setup.sh --build ...` for setup step 4. Use `sh terminal/build-local.sh` for a rebuild without another setup run. Either route is enough. Neither route leaves a fetch behind. With `--build`, `shape_engine_step` returns the build and never reaches `shape_engine_fetch`.

The flag `--build` compiles the engine for the model shape and stops before the component path. It serves the Unsloth GGUF tiers (`UD-*`, `q2_0` .. `q8_0`). A `.strata` tier (`Compact`, `Balanced`, `Ultra`) uses the component instead. Since v0.2.33, the one-engine decision from 2026-12-14 runs every `.strata` tier on the q4_lite `strata` with CUDA, SYCL, and Metal. That package holds `strata` alone (`qwen4_family.PACKAGE_PROGRAMS`). Since v0.2.34 on 2026-12-16, the same is true for AMD and every other Qwen4 case. The standalone host `strata-q4-lite` is in no package on any backend. `qwen4_family.Q4LITE_BACKENDS = ()` and `tools/packaging/package_engine.py` `Q4LITE_PACKAGE_BACKENDS = ()` also refuse a q4_lite package that carries it. The system refuses a q4_lite package that carries `strata-q4-lite`. The name in `shape_engine.EXTRA_PROGRAMS` only lets an older installed package resolve. This fork builds nothing extra for the `.strata` tiers. The pinned local `strata` is the engine for those tiers.

The system moves a saved run configuration that still names `strata-q4-lite`. It moves the configuration to the main engine before start (`serve/qwen4_kind.move_before_start`). The run configuration of this fork uses the GGUF route (`--pack` plus a `.gguf`, with `exe` a path into `terminal/engine-q4_lite/`). The move leaves it alone. On 2026-12-21, `needs_move_before_start` was False for it. On the TITAN RTX on 2026-12-17 with the 0.1.83 build pinned:

    sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model Balanced
      download  About 37.7 GB to download: the model (37.7 GB). ...

No engine line appeared, and no offer of one appeared.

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

No engine appears in that line. The download is gone. `sh terminal/bin/strata components engines` lists the shape engine as a local build in use. On 2026-12-08, the installed package was 86 MB on the TITAN RTX. `ensure()` answered in 0.6 seconds and fetched nothing. On 2026-12-17, the full `--all` build for both engines of the v0.2.33 source with `-j 12` took 17m52s. The build pinned both engines at `0.1.83-linux-x86_64-cuda-local`. On 2026-12-23, the full `--all` build for all three engines of the v0.2.41 source with `-j 12` took 27m26s. The build pinned all three at `0.1.93-linux-x86_64-cuda-local`: the q4_lite shape, the default-geometry engine, and the Muse-Glimmer shape (`strata-glimmer 0.1.93 (muse-glimmer)`). On 2026-12-24, the full `--all` build for all three engines of the v0.2.42 source took 30m56s. The build pinned all three at `0.1.94-linux-x86_64-cuda-local`. On 2026-12-25, the full `--all` build for all four engine packages of the v0.2.43 source took 31m28s. The build pinned all four at `0.1.95-linux-x86_64-cuda-local`: the q4_lite shape, the default-geometry engine, Muse-Glimmer, and NemoChonk. The fourth package and the hy4flash additions cost almost no wall time at this job count. The three engines of v0.2.42 took 30m56s. On 2026-12-25, the full `--all` build for all four engine packages of the v0.2.44 source completed with exit 0. The build pinned all four at `0.1.96-linux-x86_64-cuda-local`. The sync did not record the build time.

If upstream moves the engine version and you have not merged or rebuilt, the feed is newer. It is newer than the pinned build. The system fetches nothing. `ensure()` refuses the package, and the pinned engine keeps running. The build line replaces the fetch. Run `git q4` to rebuild one engine, or `git buildall` to rebuild both. You can also stay ahead of the feed:

    VERSION=0.1.99 sh terminal/build-local.sh --no-build

## The run configuration

`terminal/strata-qwen4-35b-a3b-ud-iq4_xs.json` names the build folder as its engine (`"exe": ".../terminal/engine-q4_lite/strata"`). So the server runs the build itself. Setup and `strata launch` make sure that the component under `~/.local/share/strata/components/` is present. `git q4` keeps both from the same build.

## When something is wrong

- `git q4check` prints why nothing usable is found. It gives the same reasons `resolve()` gives.
- If the choice is lost or the package was pruned, run `sh terminal/build-local.sh --no-build`. The command installs and chooses the package again. `shape_engine._prune` keeps the two newest packages of a shape. Remove fetched packages with `sh terminal/bin/strata components remove <version> --family shape:q4_lite`.
- Since v0.2.33, the `.strata` tiers and GGUF builds run on the same `strata` here. The one-engine decision was on 2026-12-14. Since v0.2.34, AMD uses the same engine. No package holds the second program `strata-q4-lite`. Build nothing extra for any backend.
- If a sync moved the engine version past your build, nothing is fetched. The refusal keeps the pinned build serving. Run `git buildall` to catch up. Run `sh terminal/tools/check-fork.sh` to make sure that the rest is fine.
- `docs` and `py-tools` report one red line, 'bench results index'. `tools/bench_results_index.py --check` counts the result folders under `docs/bench-results/`. This checkout keeps ten TITAN RTX runs there that git does not track. On 2026-12-18, the command counted 193 folders against the tracked 183. At v0.2.37, the count here was 194 folders and 2,633 files. The committed index had 183 folders and 2,610 files. Ten folders were untracked runs on this PC. One folder was an upstream run. The committed index was already behind its own tree before anything of this fork was added. The same command in a clean `upstream/main` worktree reported `FAIL docs/bench-results/README.md is out of date`, 183 against 184. Do not regenerate the index to fix this line. Regenerating it commits local figures.
- `py-tools` carries one more red line at v0.2.37, also from upstream. `tools/test_check_links.py` runs the link test with `--anchors`. The link `docs/AMD_HIP.md:39` points at `#community-and-older-card-notes`, which is not a heading of that page. The headings are `## Community-validated cards` at line 542 and `### Community-made AMD changes` at line 892. `docs/AMD_HIP.md` is byte-identical to upstream. `git diff upstream/main -- docs/AMD_HIP.md` is empty. The same test fails in a clean `upstream/main` worktree. The `docs` step runs `check_links.py` without `--anchors`, so it does not see this line. The page is green in `docs` and red only in `py-tools`.
- If a sync restores a screen or app file, `sh terminal/tools/fork-strip-ui.sh --check` names it. The fork removed the screen tests. The `textual` failures of upstream on the Python of this PC no longer affect this checkout. On 2026-12-17, a clean `v0.2.33` worktree had 6488 passed and 8 failed.
- `py-tests` reports two red lines in `tests/terminal/test_drafting_sycl_paths.py`. This PC keeps a work folder beside the checkout at `../Strata-data/`, with `models/` and `dflash2/`. `drafting._sycl_host_path` takes the first root that already holds the default mount. It returns `../Strata-data/...`, but the test expects the folder above the checkout. On 2026-12-18, the same file passed 5/5 in a clean worktree of the same engine at `/tmp/v0233` with no sibling folder. The folder causes the failure, not the code. Nothing here reads it wrongly.
- v0.2.37 adds two red `py-tests` lines that are from upstream. Both fail the same way in a clean worktree of `upstream/main`. The worktree command was `git worktree add --detach /tmp/up0237 upstream/main` on 2026-12-21. No fork file was present. The clean worktree had 2 failed and 56 passed. Upstream must correct the counts.
  - `tests/terminal/test_no_debugger_children.py::EverySpawnSiteIsListed` says `{'serve/telemetry.py': 4, 'setup.py': 22} != {}`. The hand-kept list says 3 and 21. The test uses its own AST walk over the sources of each release. In `v0.2.32`..`v0.2.36`, the counts are 21 and 3. In `v0.2.37`, the counts are 22 and 4. The release added the sites and left its own list behind. Both new sites are safe to list. `setup.py:9453` (`refresh_untouched_config`) re-runs setup itself (`sys.executable setup.py --setup --yes --no-start ...`) and inherits the variable. The setup `main()` function calls `quiet_crash_env()` for its own process (`setup.py:16581-16583`). The site `serve/telemetry.py:1877` (`_windows_hip_device_names`, Windows only) runs `python -c` over `amdhip64.dll` through ctypes. It starts no Strata process. The fork patches nothing here (the rule at the top of `AGENTS.md`). `py-tests` stays red on these two lines until upstream corrects the counts.
  - `tests/terminal/test_qwen4_route_move.py::TheMove::test_pictures_stay_on_with_the_reader_of_the_engine_and_the_1024_budget` gives the move `vram_gib=12.0`. The v0.2.37 card rule (#10504: `qwen4_family.main_reader_kind` -> `vision_reader.default_mode`, `GPU_MIN_VRAM_GB = 23.0` in `strata_control/vision_reader.py:38`) answers `cpu` under 23 GB. So the moved run configuration writes `"gpu": false` and the case still asserts `True`. The figure is an argument, not the card for this PC. The case is red everywhere.
  - The same worktree hangs in the serve suite. `serve/test_vision_workdir.py:111` stops at `serve/server.py:3835` and `serve/server.py:4051` after a 60 s dump. Upstream `py-serve` cannot finish either. This fork changed the fake reader to use `RLock` (a lock that one thread can re-enter). That change is the only reason this step is green here.
- v0.2.41 adds fifteen red `py-serve` lines that are from upstream. The suite finishes here in 21m59s with 3600 passed, 36 skipped, and 37313 subtests passed. The RLock fix keeps the suite from hanging. The v0.2.37 hang does not return. Fifteen lines fail. Three are whole tests:
  - `test_expert_heat.py::Page::test_the_tab_shows_only_when_the_model_saves_its_profile` fails because the served page no longer carries the `tab-btn-experts` markup that the test regex wants.
  - `test_monitor.py::Monitor::test_page_and_relative_assets_are_served` fails because `innerHTML` now appears in the served `web/app.js`.
  - `test_web_history.py::HistoryInNode::test_messages_titles_branches_and_the_browser_store` fails because a Node `deepStrictEqual` answers `1 != 0`.
  The other twelve are subtests of `test_vision_elastic_http.py::EncoderFailureHTTP::test_real_encoder_failure_retries_and_reaps_each_child`. The cases cover 3 API paths, stream on/off, and retry 0/1. Each answers `400` where the test wants `503`. On 2026-12-23, a clean `upstream/main` worktree at `/tmp/up0241` (`b931c3063`) showed the same four files fail the same fifteen. The first three reported `3 failed, 34 passed, 1 skipped`. All four files together reported `15 failed`. The serve divergence of this fork is four test files. `git diff --stat upstream/main -- terminal/serve/` lists the run configuration words test, the average speed test, the hit rate test, and the RLock fix. The server and web assets are byte-identical to upstream. Nothing here must be fixed. Upstream must correct the counts.
- v0.2.42 keeps the same four serve reds. On 2026-12-24, the serve step of `check-fork.sh` reported 4 failed of 3666 (3626 passed, 36 skipped, 22m16s). The failing files were `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, and `test_web_history`. The same four entries fail the same way in a clean worktree of `64056e7d7` (15 failed, 1 passed). This sync carried these upstream failures.
- v0.2.43 keeps the same four serve reds and nothing new. On 2026-12-25, the serve step of `check-fork.sh` reported 4 failed. The failing files were `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, and `test_web_history`. These are the same four failures as in v0.2.41 and v0.2.42, this time under `-n 10`. This sync carried these upstream failures.
- v0.2.44 keeps the same four serve reds and nothing new. On 2026-12-25, the serve step of `check-fork.sh` reported 4 failed. The failing files were `test_expert_heat`, `test_monitor`, `test_vision_elastic_http`, and `test_web_history`. These are the same four failures as in v0.2.41, v0.2.42, and v0.2.43, this time under parallel `-n`. This sync carried these upstream failures.
- v0.2.41 adds ten red `py-tests` lines that are from upstream. On 2026-12-23, each failed the same way in a clean `upstream/main` worktree at `/tmp/up0241` (`b931c3063`) and in this checkout. `test_no_debugger_children.py::EverySpawnSiteIsListed` is the v0.2.37 red that stayed. Upstream added spawn sites, including `serve/telemetry.py`, and left its list behind. Nine are new in v0.2.41:
  - `test_glimmer_family.py::test_shape_engine_and_serve_adapters` (`is_glimmer_model_path` answers False for `"C:\\models\\glimmer\\2.5.gguf"`)
  - `test_intel_app_install.py::CardList::test_only_linux_and_windows_with_ling_and_only_when_the_engine_is_the_intel_one`
  - `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow`
  - `test_ling32_gui.py::OnAMac::test_the_mac_paths_of_setup_go_to_the_ling_installer`
  - `test_mac_pre26_metal_env.py::EngineReading::test_those_libraries_and_the_probe_are_compiled_at_the_known_sites_only`
  - `test_no_acquisition.py::ImportGraphTests::test_static_imports_of_the_installer_are_explicit_commands_only`
  - `test_qwen4_launch.py::Flags::test_bad_values_are_refused_in_plain_words`
  - `test_unsloth_gpu_fit_0213.py::TheTerminalMenu::test_the_v100_screenshot`
  - `test_engine_deps.py::Rule::test_windows_archive_uncovered_flags_missing_amdhip64_and_glimmer_verify_enforces_zero_blas`
  `test_ling32_package.py` imports `verify_pkg` at module level (line 19, after its `sys.path.insert` of `tools/packaging/ling32`). When the full suite collects tests, it caches the ling32 module under that name before any test runs. The glimmer test then compares its own archive with the ling32 naming rule and is REFUSED (`1 != 0`). It passes alone (16 passed) and fails in any full-suite run. The clean worktree measured the same way (1 failed, 32 passed). `test_nemochonk_packaging.py` loads its module under an alias and is clean. Upstream fixed `test_qwen4_route_move.py::TheMove::test_pictures_stay_on_with_the_reader_of_the_engine_and_the_1024_budget` between v0.2.37 and v0.2.41. That test now passes.
- v0.2.42 carries the `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red from v0.2.41. On 2026-12-24, step 2 of `check-fork.sh` reported 1 failed of 819. The failure was the quantization-set assertion, now listing the v0.2.42 CHiPS/GSQ-RCO/NVFP4 rows. The same test failed identically in a clean worktree of `64056e7d7` (1 failed). This failure is from upstream. This sync did not re-measure the other nine v0.2.41 `py-tests` failures. `check-fork` does not run the whole suite. They stand as recorded.
- v0.2.43 carries the same `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red. On 2026-12-25, step 2 of `check-fork.sh` reported 1 failed of 822. The quantization-set assertion listed the v0.2.43 CHiPS-Compact / CHiPS-UD-Q4_K_XL / CHiPS-UD-Q5_K_XL / Q8_0 / BF16 rows. The test is byte-identical to upstream. The only divergence of this fork on `test_launch.py` is two screen-test deletions elsewhere in the file. You did not need a worktree run to establish this fact. This sync did not re-measure the other v0.2.41 `py-tests` failures. `check-fork` does not run the whole suite. They stand as recorded.
- v0.2.44 carries the same `test_launch.py::CatalogRules::test_a_mac_is_judged_by_unified_memory_and_the_words_follow` red. On 2026-12-25, step 2 of `check-fork.sh` reported 823 passed, 12 skipped, 122 subtests, and 1 failed. The quantization-set assertion listed the v0.2.44 CHiPS / GSQ-RCO / Q8_0 / BF16 / NVFP4 / IQ2_CH / IQ2_AH / INT4-Q4_K / Q4_K_M rows. SQ-64 and SQ-128 dropped. The test is byte-identical to upstream, so this sync carried this upstream failure. This sync did not re-measure the other v0.2.41 `py-tests` failures. `check-fork` does not run the whole suite. They stand as recorded.
- v0.2.44 adds one new upstream failure that `check-fork` does not run. This command does not collect the NemoChonk tests. The failure is `tests/terminal/test_nemochonk_catalog_resolve.py::Resolve::test_the_community_sizes_of_a_file_the_person_has`. Upstream v0.2.44 added a `gsq_short` dict to `Catalog.resolve` in `terminal/strata_cli/launch/catalog.py`. The dict maps `iq2_xxs` to `GSQ-RCO-IQ2_XXS` before the community-size fallback. The community size `IQ2_XXS` no longer resolves to itself. The `catalog.py`, `nemochonk_family.py`, and test files of this fork are byte-identical to `upstream/main`. The failure is from upstream. The fork does not patch it. A patch diverges `catalog.py` from upstream. Running the NemoChonk tests by hand gave 298 passed and 1 failed.
- `tools/test_settings_register.py::SettingsRegister::test_every_entry_has_a_valid_status` is red. It was pre-existing, not from this sync. 66 entries of `terminal/data/settings-register.json` carry an empty status. The v0.2.43 register cleanup (`5048074ea`) regenerated the register from 2583 to 2647 entries and left those 66 unlabeled. `check-fork` does not run the `tools/` tests, so this does not block a sync. The other register tests pass, so the register still covers what the 0.1.96 engine reads. Fixing it means hand-assigning a status to 66 configuration entries. This is a separate task outside a version sync. It stays as recorded.
- Two more `py-tests` lines are red here and green in a clean worktree. The files of the owner cause them. This checkout keeps ten run configurations in `terminal/` (`strata-*.json`, untracked). The v0.2.38 epoch-refresh step scans the checkout itself. `test_qwen4_route_move.py::TheUpdateStep::test_run_update_runs_the_step_after_the_shape_engine_steps_and_before_control` and `test_updater.py::EngineUpdate::test_update_downloads_verifies_test_starts_then_switches` expect no `config-refresh` row. `updater._epoch_refresh_steps` finds five stale untouched configurations there and announces a refresh for each. This adds an extra row and five `refresh` phases after `done`. The refresh does not complete in the test context. The configurations keep their mtimes and epochs, as measured. On 2026-12-23, both tests passed in `/tmp/up0241` (2 passed in 3.21s) and failed here. The session `conftest` isolates the remembered and app folders with `XDG_CONFIG_HOME` and related variables in a temporary home. It does not isolate the folder of the checkout. The configurations of the owner stay. The two `test_drafting_sycl_paths.py` lines belong to the same family. Local state beside the checkout causes them.
- `cmake-cpu` reports one red test, `direct_file_async_test`. It writes its file to `/tmp`, which is tmpfs on this PC. `DirectFile` cannot open with `O_DIRECT` there (errno 22, measured). On 2026-12-18, the same source passed with the temporary file on an ext4 disk. The output was 'passed queued reads, short EOF, wake, close drain, reopen'. `DirectFile` read 4096 bytes correctly there. The `/tmp` filesystem causes the failure, not the code. Fixing it requires the test to honor `TMPDIR`. Upstream must change that file.
- `cmake-cpu` also carries a second red from v0.2.37. `arch_defaults_test` fails two assertions. It reports `FAIL line 553: std::getenv("STRATA_PF_FUSED") == nullptr` and the same at line 555. The gfx12 table of the engine sets that switch at `engine/include/strata/core/gfx12_extra.hpp:71` with `{"STRATA_PF_FUSED", "1"}` inside `gfx12_value_changing_env`. The test block at `engine/src/core/arch_defaults_test.cpp:546-555` applies `gfx1201` (discrete) and `gfx1152` (integrated) and still expects nothing. This failure is not specific to this PC or this fork. The test binary fails the same two lines with an empty environment (`env -i`). The same two tests fail in a clean `upstream/main` worktree. The output was `99% tests passed, 2 tests failed out of 280`, `168 - arch_defaults_test (Failed)`, and `262 - direct_file_async_test (Failed)`. The preset grew from 220 tests at v0.2.33 to 280 tests at v0.2.37. The CPU build compiles cleanly here. This PC runs the CUDA builds of this fork for the two geometries of `git buildall`.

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

Nothing returns to upstream. See the rule below. A sync only has to keep these files. `terminal/build-local.sh` covers the last two without a change to `setup.py`. Dropping them leaves eight tracked files. Those files are the rule, these notes, the cmake fix, and the build script. They are also the `check-fork.sh` script, the policy file, the guard, and the test line.

## Tracking what the fork carries that upstream does not

The divergence of this fork from upstream is the commits reachable from `main` but not from `upstream/main`. List them, old and new:

    git forklocal                          # the alias; this checkout has it, a fresh clone does not
    git log --oneline upstream/main..main  # the same range without the alias

Put the alias in `.git/config` for this checkout, beside the sync and build ones:

    git config alias.forklocal 'log --oneline upstream/main..main'

The range covers the whole divergence. It includes the strip and its follow-ups. It includes the engine build scripts and the `check-fork.sh` script. It includes the docs notes. It includes any pull request that this fork merges. The merge commits are syncs that carry upstream in. They are not new work. Add `--no-merges` for only the edits of this fork. At v0.2.39, the range had 28 commits on 2026-12-22. The newest two were the v0.2.39 merge and its cleanup. At v0.2.41, the range had 39 commits as of `9f1058e68` on 2026-12-23 (`git rev-list --count upstream/main..main`). The newest four were the v0.2.41 merge, its register cleanup, and two notes commits. Those notes covered the sync facts and the suite-reds record. At v0.2.42, the range had 43 commits as of `b495c18ad` on 2026-12-24 (`git rev-list --count upstream/main..main`). The newest two were the v0.2.42 merge and its cleanup. At v0.2.43, the range had 51 commits on 2026-12-25 (`git rev-list --count upstream/main..main`). Fifty were at the parallel-check commit `900810930`. The newest three were the v0.2.43 merge (`2d80610dd`), its cleanup (`5048074ea`), and that commit. This note is the fifty-first. At v0.2.44, the range had 53 commits on 2026-12-25 (`git rev-list --count upstream/main..main`). Fifty-two were at the v0.2.44 merge (`0776b2f65`). This note is the fifty-third.

A pull request that this fork merges while upstream has not taken it is fork-local by definition. The rule in `AGENTS.md` (never open or offer a pull request from here) keeps it a local commit. Keep a ledger of those so a later sync or reader knows it is deliberate. A KV cache stores key and value tensors for attention.

| pull request | what it adds | state | why |
|---|---|---|---|
| #10847 | NemoChonk opt-in sm_70/75 FP16 WMMA tensor-core path in `engine/src/nemochonk` | not merged, 2026-12-22 | Open upstream and absent from v0.2.39. The `nc_engine.cu` file still reads that tensor-core kernels exist only for NVIDIA sm_80+. This PR conflicts with v0.2.39 in 4 of its 8 files. NemoChonk is not built or served here (the shape above). The Qwen4 runs on this PC never touch it. So the gain is latent. If a NemoChonk build is added, revisit it. Otherwise let upstream merge it and the next `git sync` carries it. |
| #7983 | Opt-in `--kv nvfp4` for Qwen4-35B-A3B `q4_lite` CUDA. The NVFP4-G16 KV cache adds `kv_nvfp4.hpp`, `kv_nvfp4.cu`, and `kv_nvfp4_parity.cpp`. KV wiring appears in layer/verify/mtp/prefill/generate/kv_stream/conversation_snapshot. The change includes Metal link stubs | merged into main (fork-local), 2026-12-22 | Carried from stdray/Strata `7e81707da`. That is the rebase of PR #7983 by EscobozaEstrada, tracked in issue #10950. Upstream has not merged it, and #10950 is still an open question. On this TITAN RTX with sm_75, CUDA 13.3, and q4_lite, the build passed. `kv_nvfp4_parity` passed. `kv_q4_parity` passed. The SM80+ TC prefill (`KV_MODE 6`) is not exercisable on Turing. Turing falls back to the decode kernel (`KV_MODE 4`). The v0.2.41 sync on 2026-12-23 did not conflict on these 18 files. Upstream edited `generate.cpp` (+269 lines), `window.cpp`, `verify.cpp`, and `strata_gpu_engine.cmake` (+7) around the nvfp4 wiring, not on it. The merge took both sides. The rebuilt 0.1.93 q4_lite engine passed the build. You did not rerun the KV parity tests after the sync. If a later sync conflicts here, resolve then or drop this commit for the upstream version. The v0.2.42 sync on 2026-12-24 did not conflict on these files either. The merge took both sides. The wiring stayed in layer/verify/prefill/generate/window.cpp. The rebuilt 0.1.94 q4_lite engine passed the build. You did not rerun the KV parity tests. |
| #10883 | Glimmer adds sm_75 (Turing) Tensor Core FlashAttention in `engine/src/glimmer` (5 files). It uses `tc16`, BF16 `cond_loop`, and a 264 MiB prefill pool | merged into main (fork-local), 2026-12-23 | The card for this PC is sm_75. Upstream turns off the glimmer Tensor Core paths below sm_80. This PR opens them for sm_75. The request is still open upstream. On this TITAN RTX with sm_75 and CUDA 13.3, `strata-glimmer` builds and `--version` runs. The author measured speedup and greedy parity on RTX 2080 Ti. The v0.2.41 sync on 2026-12-23 conflicted in 2 of the 5 files. Those files were `glimmer_engine.cu` and `glimmer_tc16_wide.cuh`, with 4 hunks. Upstream rewrote the same functions. Those functions were sm_86 tiled dequant, a new smeta/sqs staging layout, and strict-sm_70 Volta files. The sm_75 paths of this fork stayed. You resolved the conflicts by keeping both sides. You kept the 264 MiB single-pass pool and single-panel prefill chain of this fork. You kept the sm_86 branch and full dequant dispatch of upstream. The staging rewrite of upstream took the conflict where the old layout of this fork no longer existed. After the rebuild of 0.1.93, the same box and configuration as the 2026-12-23 baseline gave these results. Decode rose from 38.5 to 46.2 tok/s (+20%). The 4K prompt rose from 656 to 1347 tok/s (+105%). The 16K prompt rose from 455 to 1284 tok/s (+182%). Agent decode rose from 29.9 to 42.1 tok/s. The corpus changed, so agent decode is not directly comparable. The results are in `docs/bench-results/2026-12-23-community-titan-rtx-glimmer-gsq-rco-iq3-s-2/`. The v0.2.42 sync on 2026-12-24 conflicted in the same two files. Those files were `glimmer_engine.cu` and `glimmer_flash_attn_tc.cuh`, with 4 hunks. Upstream won those hunks with the `template <bool SEG>` bm128 prefill signature. Upstream won those hunks with its `d_min_pos` parameter. The old layout of this fork no longer existed in those places. The sm_75 enablement of this fork survived in full. `available(sm_major, sm_minor)` stayed. The `GLIMMER_FATC_SM75` macro stayed. The m16n8k8/ldg fallbacks stayed. `sm_minor` stayed at the four launcher call sites. The tc16 `bf16x2_sm75` path stayed. The unit test `has_tc16` stayed. The 0.1.94 rebuild built `strata-glimmer`, and `--version` ran. You did not measure greedy parity or the new segmented-prefill path on sm_75 again. |

## The full test run after a sync

`python tools/check` used to run everything. It ran 6,662 Terminal cases, 2,844 server cases, the host app (the desktop application), and three engine compiles. That took well over an hour. After the strip, no host step or screen case remained. On 2026-12-18, the TITAN RTX box ran v0.2.33. On 2026-12-21, the same box ran v0.2.37, which merged 924 upstream commits. The output follows:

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

The `py-serve` step has the shortest timeout for the long steps in `tools/check`. `TIMEOUTS` in that file sets 1800 s. At v0.2.37, the suite stopped at about 94% of its cases with no failed test. The timeout killed the step before it reached the ceiling. The log said `FAILED ... timed out after 1803 s` (30m03s, 3,293 passed, 0 failed). A run without a timeout hung in the same place for over half an hour. `--timeout-scale 2` changes nothing because the suite is hung, not slow.

`pytest-timeout` is not installed here. Pytest 9.1.1 uses its own faulthandler to name a hung case. Use `-o faulthandler_timeout=240 -o faulthandler_exit_on_timeout=true`. This named `serve/test_vision_workdir.py::RunningReader::test_a_picture_is_read_after_the_folder_of_a_running_reader_returns`. The case stopped at `serve/server.py:3835` (`restart`, `with self.lock:`). `serve/server.py:4051` (`encode`) entered `restart` while it already held that lock. The test has a deadlock, which is a wait that cannot finish. The server does not have this deadlock. The case builds its reader with `server.Vision.__new__` and gives it `v.lock = threading.Lock()`. `Vision.__init__` at `serve/server.py:3556` makes an `RLock` because `encode` calls `restart` under the lock. The fake plain lock cannot be re-entered. The case waits on itself. The real server with the `RLock` does not. This commit gives the fake an `RLock`. That file reported 5 passed in 0.38 s, and the whole `serve/` suite finished. Two more fakes build a `Vision` with a plain `threading.Lock()` at `serve/test_vision_cache.py:54` and `serve/test_vision_tool_image.py:68`. Their cases do not remove the reader folder. They pass. A future case can hit the same trap if it removes that folder.

This PC runs a server and an agent, not a screen. `sh terminal/tools/check-fork.sh` covers this surface. On 2026-12-18, it took 27m46s and every step was green. It covered the rules of this fork and the coupling guard. It covered the plan/feed/pin/engine-component paths (785 cases). It covered the Control plane with lifecycle and process handling (92). It covered the whole server suite (2,843). It skips the compiles. Run `python tools/check` before a merge. Run this script to make sure that the machine is fine. Neither script replaces the engine build after a sync that touched `engine/`. Run `git buildall` for that build. On 2026-12-21 at v0.2.37, steps 1-3 passed. They covered the tests of this fork, the plan/feed/pin/engine-component paths, and the Control plane. The run ended `check-fork: 1 step(s) failed`. The serve suite hung at 94% of its cases with no failed test in the log. That was the fake-lock deadlock described above.

At v0.2.43 on 2026-12-25, the same test run took 507 s against 2039 s sequentially. It was about four times faster. It ended `check-fork: 2 step(s) failed`. This run carried both failures. Step 2 had the Mac-catalog quantization failure (1 of 822). The serve suite had the same four upstream failures. The speed came from `-n`. `check-fork.sh` runs the plan/feed and Control-plane steps with `-n $JOBS`. `JOBS` is `nproc//2`, capped at 16. `JOBS=1` runs them one at a time. The script passes `--jobs` to the serve step. `tools/check` also hands `-n` to its pytest steps. This is safe because the serve suite binds ephemeral ports (`serve(svc, port=0)`). `conftest` gives every xdist worker (parallel pytest workers) its own temporary XDG folder. Workers do not collide. The measured steps 1-3 gave the same results under `-n`. Step 2 took 171 s against 632 s. Step 3 took 34.5 s against 248 s. The serve step gave the same four failures. `--jobs 1` puts a `tools/check` step back on one worker.

At v0.2.44 on 2026-12-25, the same test run took 618 s under `-n`. It ended `check-fork: 2 step(s) failed`. This run carried both failures. Step 2 had the Mac-catalog quantization red (1 failed of 823 passed). The serve suite had the same four upstream reds. Nothing new.

The snapshot step of the full test run works the same way. `pytest-xdist` 3.9.0 is installed in `terminal/.venv`. Each test gets a private temporary `HOME`. The golden files are read-only. This step is much heavier than at v0.2.37. The three slowest drafting cases took 293-302 s each on 2026-12-25. The whole 63-case suite took 5m01s there. A faulthandler timeout under 300 s kills those cases. The output includes `Timeout (0:05:00)` dumps and a worker 'crash' that is not a test failure. If a case hits this timeout, rerun it with no ceiling.

A sync that touches `engine/` must be followed by a build. The build can fail. At v0.1.89, the q4_lite CUDA build stopped on an upstream template argument that nvcc 13.3 refused. See the `qsa_decode_attn.cu` line in the table above. Run `git buildall` to test that build. This step turns a merged release into the engine that this PC runs.

`AGENTS.md` is a file that upstream edits. It carries the release and engine versions. Expect a merge stop there on some syncs. Take the upstream file and paste the rule back:

    git checkout --theirs AGENTS.md
    # then add this block after the "## Contributing a change or report" heading:

    **Never open an issue or a pull request from this checkout, and never offer upstream a fix.** This fork
    follows upstream: it takes upstream's releases, versioning and defaults, and the sync runs one way
    only, upstream to fork (`git sync`, see [LOCAL.md](LOCAL.md)). Do not prepare a PR branch, do not push
    a branch for review, and do not spend work on what upstream would accept: a change this fork needs
    stays in this fork's own commits. CONTRIBUTING.md still says how a change here is written, checked and
    measured.

The cmake file, the `setup.py` hunk, and the `updater._download` guard rarely meet an upstream edit on the same lines. If one stops the merge, keep the side of this fork (`git checkout --ours <file>`) and rebuild. The guard is three lines at the top of the function. If upstream rewrites `_download`, move those lines back to the top of the new function. Otherwise, every engine feed is open again.

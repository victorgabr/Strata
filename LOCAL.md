# LOCAL.md - notes for this fork only

A tracked file of the fork: upstream has nothing at this path, so a sync never touches it. It says how
this fork stays in step with upstream, and how the Qwen4-35B-A3B engine is built here instead of
downloaded. Nothing here writes outside the checkout and Strata's own data folder
(`~/.local/share/strata/`): no `~/.local/bin`, no scripts hidden in the home folder.

## The remotes

    origin   https://github.com/victorgabr/Strata.git   the fork
    upstream https://github.com/Niko1221/Strata.git     the release

## Keeping the fork in step: one command

    git sync

The alias fetches upstream, merges `upstream/main`, and pushes to the fork. When the merge changed
anything under `engine/`, it also rebuilds and re-installs EVERY engine of this checkout from source
(`--all`: the Qwen4 shape engine and the one the other models use; see below).

Aliases live in `.git/config`, which is this checkout's settings, not a file in the repository. They
exist only inside this checkout (git ignores them in another clone), and a fresh clone starts without
them. Set them again there, or use the plain commands under this heading:

    git config alias.sync '!f() { before=$(git rev-parse HEAD); git fetch upstream --prune && git merge upstream/main && git push origin; after=$(git rev-parse HEAD); if [ "$before" != "$after" ] && git diff --name-only "$before" "$after" | grep -q "^engine/"; then echo "engine/ changed: rebuilding every engine from source"; sh terminal/build-q4lite-local.sh --all; else echo "engine/ unchanged: the installed engines are still the ones built from this checkout"; fi; }; f'
    git config alias.buildall '!sh terminal/build-q4lite-local.sh --all'
    git config alias.q4  '!sh terminal/build-q4lite-local.sh'
    git config alias.q4check '!sh terminal/build-q4lite-local.sh --status'

The same thing without aliases, from anywhere inside the checkout:

    git fetch upstream --prune && git merge upstream/main && git push origin
    sh terminal/build-q4lite-local.sh --all      # only when the merge touched engine/

`git buildall` (or the plain line above) builds whether or not anything changed: the answer to "build
everything every time I take the latest changes". Ninja is incremental, so an unchanged checkout
finishes in seconds instead of a second compile.

Tags ride along with every push, and a fetch takes every upstream tag:

    git config remote.origin.tagOpt --tags
    git config remote.upstream.tagOpt --tags

Not `git config --add remote.origin.push ...`: a push refspec on the remote replaces the branch push,
so `git push origin` carries tags only and never updates `main` — it answers "Everything up-to-date"
while the fork falls behind, which is what happened here on 2026-12-09. `tagOpt --tags` on the remote
adds the tags to the normal branch push instead.

93 tags were mirrored on 2026-12-08 and the tag sets are identical to upstream. GitHub's "Sync fork"
button copies no tags; the push above is what keeps them on the fork. If upstream retires a tag:
`git push --prune origin`. After any sync, prove the fork really got the commits:

    git rev-list --count origin/main..HEAD      # 0

## The Qwen4-35B-A3B engine: built here, never downloaded

Setup would download the engine for this model (718 MB, `strata-q4-lite`). This PC builds it from
`engine/` instead. The tool is `terminal/build-q4lite-local.sh`, a tracked file of the fork, and it
finds its own checkout, so it works from any folder inside it.

    sh terminal/build-q4lite-local.sh              # build, install, choose
    sh terminal/build-q4lite-local.sh --all        # also the engine of every other model
    sh terminal/build-q4lite-local.sh --no-build   # install and choose the build that is already there
    sh terminal/build-q4lite-local.sh --status     # what setup and `strata launch` will use
    git q4                                         # the same as the first line (alias, see above)
    git buildall                                   # the same as --all
    git q4check                                    # the same as --status

It compiles `terminal/engine-q4_lite` with `-DSTRATA_GEOMETRY=q4_lite`, writes an engine package at
`~/.local/share/strata/components/shapes/q4_lite/engine/<version>-linux-x86_64-cuda-local/`, and
chooses it (a pin in that shape's own `.updates/state.json`). No change to `terminal/setup.py` is
needed, and nothing here conflicts with an upstream merge:

- `terminal/strata_control/shape_engine.py` reads a shape's engine from that folder; its
  `hand_install_note` names the place.
- A package marked `"local": true` and unsigned is accepted, unless
  `STRATA_REQUIRE_SIGNED_COMPONENTS` is set (it is not).
- Such a package is only used while it is chosen, which is why the script pins it.
- `shape_engine.ensure()` (setup step 4, and `strata launch`) downloads only when the feed's version
  is newer than the newest installed one. The version built from the merged source equals the feed's,
  so it answers "current" and fetches nothing.

Two things the checkout must keep for the build to work:

1. `engine/cmake/strata_gpu_engine.cmake` links `strata_kernels_cpu` into `strata_core`. Upstream links
   it into the program targets and into `strata_engine`, not into `strata_core`; on this tree a CUDA
   build at `-DSTRATA_GEOMETRY=q4_lite` failed to link without it (`undefined reference to
   strata::kernels::cpu::expert_layout()`). Upstream's own recipe for this shape is
   [docs/QWEN4_35B.md](docs/QWEN4_35B.md) (CUDA, `-DSTRATA_GEOMETRY=q4_lite`, target `strata`), which is
   what the script's configure line mirrors; the CI q4_lite job builds the Intel SYCL package
   (`.github/ci/intel0178/build_pkg.sh`), not a CUDA one. This link stays a fork commit: no pull request
   is opened, the rule is at the top of `AGENTS.md`.
2. `CMAKE_CUDA_ARCHITECTURES` must name this PC's card (`sm_75`, TITAN RTX). Otherwise the installed
   package is refused as built for other cards.

## The engine of every other model: `--all`

`--all` adds a second build folder, `terminal/engine-main`, compiled at the default geometry: the engine
Qwen3.8-Flash-Next and every other model runs on. Same idea, upstream's own code:
`strata_control/local_engine.py` `add_build` copies the build into
`~/.local/share/strata/components/engine/<version>-linux-x86_64-cuda-local/` as a local, unsigned package
(`strata components add-build` is the same call), and `engine_library.use_engine` pins it as the "qwen"
family engine. `git q4check` lists both engines, the pin of each, and what is in use. A rebuild of the
same version replaces the local package (a downloaded package is never deleted). This model does not need
it — it is there so that one command after a sync leaves no engine downloaded at all.

## Why setup can still ask for the 718 MB

The rule in `shape_engine.ensure()` (setup step 4, and `strata launch`) is one comparison: the newest
**installed** package of the shape against the feed's newest for this PC. It fetches when nothing is
installed, or the feed is newer. The pin does not change that choice, and neither does the fork's
`--build` hunk. Numbers from 2026-12-09: the feed offers `0.1.77` (717,974,995 bytes), this PC has
`0.1.78`, so the answer is "current" and 0 bytes.

So a 718 MB request means one of:

- the component folder was emptied: `~/.local/share/strata/components/shapes/q4_lite/engine`;
- the run looked in a different folder: `STRATA_COMPONENTS_DIR` set, or setup started by another user
  (`sudo ./setup.sh` reads that user's folder);
- upstream released a newer engine than the last build here, which is the normal case: rebuild, then
  run setup again.

Two ways to build it here, either is enough:

    sh terminal/build-q4lite-local.sh      # the script; needs no change to setup.py
    sh setup.sh --build ...                # setup's own step 4 (the fork's setup.py hunk)

Set up in one line, with nothing fetched but the model weights:

    sh setup.sh --build --yes --family qwen4-35b-a3b --model UD-IQ4_XS \
        --data-dir /home/vl8fn/gitRepos/Strata-data --vision off

`--build` compiles the Strata engine and, for this shape, the q4_lite `strata` from `engine/`
(`build_shape_engine` and `shape_engine_step` in `terminal/setup.py`: with `--build`, step 4 returns
the build and never reaches `shape_engine_fetch`). `--data-dir` names the folder that already holds the
weights, so the model is not fetched either; without `--vision off` setup also asks for the 0.9 GB
picture reader (`mmproj…gguf`) — model data, not an engine.

`--build` covers the Unsloth GGUF tiers (`UD-*`, `q2_0` .. `q8_0`) only. A `.strata` tier (`Compact`,
`Balanced`, `Ultra`) runs on a second host program, `strata-q4-lite`, and the main `engine/CMakeLists.txt`
never builds it, so that tier keeps fetching the component and setup says why. That program has its own
CMake project (`engine/src/q4lite/CMakeLists.txt`), so it can be built here too:

    cmake -S engine/src/q4lite -B terminal/engine-q4lite -DQ4LITE_CUDA_ARCH=75 -G Ninja
    cmake --build terminal/engine-q4lite -j

Nothing installs it as the shape's component today, and that is the one download this fork has not
closed: the script's package holds `strata` only, and setup's `--build` branch skips the `.strata`
tiers on purpose. To close it, put that program in the package beside `strata` — `shape_engine.EXTRA_PROGRAMS`
names it, `shape_engine.check_program` runs `<program> --version` and expects it to answer with its own
name — and drop the skip in `shape_engine_step`. Not built or run as of 2026-12-09 (this PC sets up the
GGUF tier), so the recipe above is read from the CMake file, not measured.

See what a run would pick, without downloading anything:

    git q4check
    sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model UD-IQ4_XS   # an engine line here means it would fetch

## After every sync

    git sync
    git q4check

What to expect:

    $ git q4check
    pinned: 0.1.78-linux-x86_64-cuda-local
    setup and `strata launch` will use: 0.1.78  .../shapes/q4_lite/engine/0.1.78-linux-x86_64-cuda-local/strata

    $ sh terminal/bin/strata launch --plan --family qwen4-35b-a3b --model UD-IQ4_XS
      download  About 0.9 GB to download: the picture reader (0.9 GB). ...

No engine in that line: the download is gone. `sh terminal/bin/strata components engines` lists
`q4_lite 0.1.78 86 MB cuda in use, newest, local build, not signed`. Measured on the TITAN RTX on
2026-12-08: the installed package is 86 MB, and `ensure()` answered in 0.6 s with nothing fetched.

If upstream moves the engine version and you have not merged or rebuilt yet, the feed looks newer and
setup would fetch it. Rebuild first (`git q4`), or stay ahead of the feed:

    VERSION=0.1.99 sh terminal/build-q4lite-local.sh --no-build

## The run config

`terminal/strata-qwen4-35b-a3b-ud-iq4_xs.json` names the build folder as its engine
(`"exe": ".../terminal/engine-q4_lite/strata"`), so the server runs the build itself. The component
under `~/.local/share/strata/components/` is what setup and `strata launch` check. `git q4` keeps both
from the same build.

## When something is wrong

- `git q4check` prints why nothing usable is found (the same reasons `resolve()` gives).
- The choice is lost, or the package was pruned: `sh terminal/build-q4lite-local.sh --no-build` installs and
  chooses it again. `shape_engine._prune` keeps the two newest packages of a shape, so remove fetched
  ones: `sh terminal/bin/strata components remove <version> --family shape:q4_lite`.
- The .strata tiers need a second program, `strata-q4-lite` (`shape_engine.EXTRA_PROGRAMS`). The main
  CMake builds only `strata`, so those tiers still say "needs a newer engine". The GGUF builds
  (Unsloth `UD-*`, `q2_0` .. `q8_0`) run on what is installed here.

## What this fork changes in tracked files

    AGENTS.md                                      the rule below              keep: this fork's rule
    LOCAL.md                                       these notes                 keep: this fork's notes
    engine/cmake/strata_gpu_engine.cmake           the link fix above          keep: needed to build
    terminal/build-q4lite-local.sh                 build, install, pin         keep: how the engine is built here
    terminal/setup.py                              `--build` for q4_lite       optional now
    terminal/tests/terminal/test_q4_programs.py    the two tests of that       optional now

Nothing goes back to upstream (see the rule below), so a sync only has to keep these. The last two are
covered by `terminal/build-q4lite-local.sh`, which needs no change to `setup.py`; dropping them would
leave four tracked files: the rule, these notes, the cmake fix and the script.

`AGENTS.md` is a file upstream edits (it carries the release and engine versions), so expect a stop
there on some syncs. Take upstream's file and paste the rule back:

    git checkout --theirs AGENTS.md
    # then add this block after the "## Contributing a change or report" heading:

    **Never open an issue or a pull request from this checkout, and never offer upstream a fix.** This fork
    follows upstream: it takes upstream's releases, versioning and defaults, and the sync runs one way
    only, upstream to fork (`git sync`, see [LOCAL.md](LOCAL.md)). Do not prepare a PR branch, do not push
    a branch for review, and do not spend work on what upstream would accept: a change this fork needs
    stays in this fork's own commits. CONTRIBUTING.md still says how a change here is written, checked and
    measured.

The cmake file and the setup.py hunk rarely meet an upstream edit in the same lines; if one does stop
the merge, keep the fork's side (`git checkout --ours <file>`) and rebuild.

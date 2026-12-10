# LOCAL.md - notes for this fork only

Local to this checkout. Git ignores this file (`.git/info/exclude`), so an upstream merge never
touches it and it is never pushed. It says how this fork stays in step with upstream, and how the
Qwen4-35B-A3B engine is built here instead of downloaded.

## The remotes

    origin   https://github.com/victorgabr/Strata.git   the fork
    upstream https://github.com/Niko1221/Strata.git     the release

## Keeping the fork in step: one command

    git sync

The alias fetches upstream, merges `upstream/main`, and pushes to the fork. When the merge changed
anything under `engine/`, it also rebuilds and re-installs the Qwen4 engine (see below). Alias text,
for a new clone:

    !f() { before=$(git rev-parse HEAD); git fetch upstream --prune && git merge upstream/main && git push origin; after=$(git rev-parse HEAD); if [ "$before" != "$after" ] && git diff --name-only "$before" "$after" | grep -q "^engine/"; then echo "engine/ changed: rebuilding the q4_lite engine from source"; strata-q4lite-local.sh; else echo "engine/ unchanged: the installed q4_lite engine is still the one built from this checkout"; fi; }; f

The release tags ride along with every push, and a fetch takes every upstream tag:

    git config --add remote.origin.push '+refs/tags/*:refs/tags/*'
    git config remote.upstream.tagOpt --tags

93 tags were mirrored on 2026-12-08 and the tag sets are identical to upstream. GitHub's "Sync fork"
button copies no tags; the push above is what keeps them on the fork. If upstream retires a tag:
`git push --prune origin`.

## The Qwen4-35B-A3B engine: built here, never downloaded

Setup would download the engine for this model (718 MB, `strata-q4-lite`). This PC builds it from
`engine/` instead. The tool is `~/.local/bin/strata-q4lite-local.sh`, kept outside the checkout so a
new clone or a `git clean` cannot lose it.

    strata-q4lite-local.sh              # build, install, choose
    strata-q4lite-local.sh --no-build   # install and choose the build that is already there
    strata-q4lite-local.sh --status     # what setup and `strata launch` will use
    git q4                              # the same as the first line
    git q4check                         # the same as --status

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

    git q4                                  # the script outside the checkout; needs no setup.py change
    sh setup.sh --build                     # the fork's setup.py hunk, step 4 builds it during setup

`--build` covers the Unsloth GGUF tiers only. A `.strata` tier runs on the separate `strata-q4-lite`
program, which the main CMake does not build, so that tier keeps fetching the component and says why.
`--build` also compiles the Strata engine itself instead of fetching it.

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

    VERSION=0.1.99 strata-q4lite-local.sh --no-build

## The run config

`terminal/strata-qwen4-35b-a3b-ud-iq4_xs.json` names the build folder as its engine
(`"exe": ".../terminal/engine-q4_lite/strata"`), so the server runs the build itself. The component
under `~/.local/share/strata/components/` is what setup and `strata launch` check. `git q4` keeps both
from the same build.

## When something is wrong

- `git q4check` prints why nothing usable is found (the same reasons `resolve()` gives).
- The choice is lost, or the package was pruned: `strata-q4lite-local.sh --no-build` installs and
  chooses it again. `shape_engine._prune` keeps the two newest packages of a shape, so remove fetched
  ones: `sh terminal/bin/strata components remove <version> --family shape:q4_lite`.
- The .strata tiers need a second program, `strata-q4-lite` (`shape_engine.EXTRA_PROGRAMS`). The main
  CMake builds only `strata`, so those tiers still say "needs a newer engine". The GGUF builds
  (Unsloth `UD-*`, `q2_0` .. `q8_0`) run on what is installed here.

## What this fork changes in tracked files

    AGENTS.md                                      the rule below              keep: this fork's rule
    LOCAL.md                                       these notes                 keep: this fork's notes
    engine/cmake/strata_gpu_engine.cmake           the link fix above          keep: needed to build
    terminal/setup.py                              `--build` for q4_lite       optional now
    terminal/tests/terminal/test_q4_programs.py    the two tests of that       optional now

Nothing goes back to upstream (see the rule below), so a sync only has to keep these. The last two are
covered by `strata-q4lite-local.sh`; dropping them would leave three tracked files: the rule, these
notes and the cmake fix.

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

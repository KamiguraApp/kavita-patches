# Kavita: EPUB ComicInfo + aborted-request cache fix

Two small patches for [Kavita](https://github.com/Kareadita/Kavita) **v0.9.2**. They are not part of
Kavita and are not endorsed by its developers. There is no prebuilt binary or image here: you build
Kavita yourself with the patches applied, by hand or by handing [PROMPT.md](PROMPT.md) to your coding
agent.

| Patch | What it does |
|---|---|
| `0001` EPUB ComicInfo | Reads a `ComicInfo.xml` embedded in an EPUB, so EPUBs can carry Tags, Imprint, AgeRating, Characters and the other fields an OPF cannot express. |
| `0002` Cache fix | Stops an abandoned image request from deleting the chapter cache, which makes the reader serve the wrong page. |

The patches are independent; apply either or both.

## 0001: ComicInfo.xml inside EPUB

A library that mixes comic archives with EPUBs cannot be browsed by Tags, Imprint, AgeRating or
Characters, because an EPUB's OPF has no way to say them. With this patch, if an EPUB contains a
`ComicInfo.xml` anywhere in its container, every field that file sets overrides the value Kavita built
from the OPF. Fields it leaves empty keep the OPF's value. EPUBs without one behave exactly as before,
and a `ComicInfo.xml` that cannot be parsed is logged as a warning and ignored.

Things to know:

- A scan applies these values like any other metadata, so they overwrite fields you edited in the UI
  unless you locked them.
- The override runs before Kavita's `ApplySeriesFallbacks`, which guesses Series and Volume from the
  title when Volume is empty. That guess therefore sees your embedded `<Title>`: a volume number there
  (`Vol. 2`, `2巻`, …) can turn into a Volume and split the series. Put the number in `<Number>` and
  keep it out of `<Title>`.

## 0002: abandoned image requests deleted the chapter cache

`GetImage` (reader and OPDS) deletes the chapter's cache on any exception, including the
`OperationCanceledException` raised when the client abandons the request. Readers prefetch and cancel
image requests routinely. When the cache is deleted while the same reader's other requests are still
looking pages up in it, those requests return the wrong page or fail. The patch skips the cleanup for
cancellations and keeps it for real failures.

Measured with [tools/abort-race-repro.py](tools/abort-race-repro.py) on a fresh linux-x64 build:
a synthetic 40-page CBZ, 300 rounds of 12 page reads plus 4 requests reset after 0–3 ms, every
response checked against the expected page by SHA-256.

| Build | Run | Correct | Wrong page | Error |
|---|---|---:|---:|---:|
| Official v0.9.2 | 1 | 3,213 | 308 | 79 |
| Official v0.9.2 | 2 | 3,148 | 419 | 33 |
| Patched | 1 | 3,600 | 0 | 0 |
| Patched | 2 | 3,600 | 0 | 0 |

Without abandoned requests both builds served 360 of 360 pages correctly. The issue was first noticed
with [Kamigura](https://github.com/KamiguraApp/Kamigura), an Android reader that prefetches and cancels
pages; whether Kavita's own web reader triggers it has not been tested.

Side effect: the cancellation now reaches Kavita's exception middleware, so an abandoned request can
appear in the log as an error with a 500 response. The client has already gone; nobody receives it.

## Applying

**With a coding agent:** give it [PROMPT.md](PROMPT.md) and the `patches/` folder.

**By hand** (paths relative to a Kavita checkout):

```sh
git clone https://github.com/Kareadita/Kavita.git && cd Kavita
git checkout v0.9.2
git am /path/to/patches/*.patch          # or: patch -p1 < each file
dotnet test Kavita.Services.Tests --filter EpubComicInfoTests
cd UI/Web && npm ci --legacy-peer-deps && npm run prod && cd ../..
cd Kavita.Server && rm -rf obj ../Kavita.*/obj
dotnet publish -c Release --self-contained -r linux-x64 -o ../_output/Kavita
mv ../_output/Kavita/Kavita.Server ../_output/Kavita/Kavita
tar -czf ../_output/kavita-linux-x64.tar.gz -C ../_output Kavita
cd ..
```

Clear the `obj` folders: an incremental publish can reuse a stale `Kavita.Server.deps.json` that
names an older version. The publish step names the executable `Kavita.Server`; Kavita's own packages
and the Docker entrypoint expect `Kavita`.

- **Bare metal:** back up your `config` folder, stop Kavita, move the old program files out (keep
  `config`), extract the tarball in their place, start Kavita.
- **Docker (untested):** with the tarball at `_output/kavita-linux-x64.tar.gz`, Kavita's own
  `Dockerfile` builds an image from it. From the repository root:
  `docker buildx build --platform linux/amd64 -t kavita-patched:0.9.2 --load .` Then point your
  compose file at that image and keep your existing `config` volume.

Back up `config` before switching builds. The patches change no database schema, so moving between
this build and the official build of the **same** Kavita version needs no migration either way.

## What has been tested

- Both patches apply cleanly to the `v0.9.2` tag with `git am` and `patch -p1`.
- `Kavita.Services.Tests`: 3,807 tests, 3,801 passed, 6 skipped by upstream, 0 failed (.NET 10).
- The cache-fix measurements above (linux-x64, Debian 13).
- One self-hosted linux-x64 install runs both patches (0001 since v0.9.1.11, 0002 since v0.9.1.14).

Not tested: the Docker build, ARM builds, Windows and macOS hosts, and other Kavita versions.

## Upstream

Please don't submit these patches to Kavita. They were written with an AI assistant, and Kavita's
contribution policy does not accept AI-generated pull requests or issues. If the cache bug affects you,
reporting it upstream in your own words is welcome.

## License

GPL-3.0, the same as Kavita. See [LICENSE](LICENSE).

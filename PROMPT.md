# Prompt: apply the Kavita patches

Copy everything below the line into your coding agent, together with this whole folder (`README.md` and `patches/`).

---

Build Kavita with the two patches in `patches/` applied, for the server I run.

1. Ask me which Kavita version my server runs and how it is installed (Docker, or which OS and
   architecture). Clone https://github.com/Kareadita/Kavita and check out that version's tag.
2. Apply the patches with `git am -3`. They were written against `v0.9.2`.
3. Build and package it the way README.md describes (section "Applying"), for my platform.
4. Tell me how to install it, but do not stop, restart or modify my server yourself.

Rules:

- Change only what the patches change. Do not refactor, reformat or "improve" Kavita's code.
- If a patch does not apply, adapt it to the new code only where the intent is unambiguous:
  - `0001`: in `BookService.GetEpubComicInfo`, the line `ReadEmbeddedComicInfo(filePath).ApplyOver(info);`
    goes after `ApplyCreators(...)` and **before** `ApplySeriesFallbacks(...)`. Never move it after.
  - `0002`: each `catch (Exception)` that calls `cacheService.CleanupChapters([chapterId])` in the
    `GetImage` actions of `ReaderController` and `OPDSController` becomes
    `catch (Exception ex) when (ex is not OperationCanceledException)`. Nothing else changes.
  Otherwise stop and show me the conflict instead of guessing.
- If the tests in `EpubComicInfoTests` no longer compile because Kavita's own APIs changed, fix the
  tests, never the production code. They must pass before you build.
- Delete every `obj` folder before `dotnet publish`, then check that `Kavita.Server.deps.json` names
  the version I asked for.
- Never open a pull request or issue on Kavita's repository.

When done, report: the version built, whether each patch applied cleanly or how you adapted it,
the test result, and the package's path and SHA-256.

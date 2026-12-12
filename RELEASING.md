# Releasing Night City Restore

Night City Restore uses [Semantic Versioning](https://semver.org/). Change `__version__` in `src/night_city_restore/version.py` and add a matching `## X.Y.Z` section to `CHANGELOG.md`. The package and `ncr --version` read the same value. Cyberpunk patches and snapshot schemas have separate versioning.

## Validate a release

From the project directory, run the synthetic tests, check syntax, and build the wheel and source distribution in a build environment.

```powershell
python -B -m unittest -v
python -m compileall -q . .github/scripts
.\ncr.cmd --version
python -m pip install build
python -m build
```

Check the versioned changelog before committing. For the first release, this writes the notes to a temporary file.

```powershell
python .github/scripts/release_notes.py v1.0.0 (Join-Path $env:TEMP 'ncr-v1.0.0-notes.md')
```

## Export the first public repository

When preparing a release from the parent development repository, export the reviewed and committed `night-city-rollback` subtree. A standalone initial commit keeps the parent repository's history and development files private. Start in the parent repository root. Set `$ReviewedCommit` to the approved commit if it differs from HEAD.

```powershell
$ReviewedCommit = (git rev-parse HEAD).Trim()
$PublicDir = Join-Path (Split-Path (Get-Location).Path -Parent) 'night-city-restore-public'
$Archive = Join-Path $env:TEMP ('ncr-public-' + [guid]::NewGuid() + '.zip')
if (Test-Path -LiteralPath $PublicDir) { throw "Choose a new public checkout directory" }
git archive --format=zip --output=$Archive "${ReviewedCommit}:night-city-rollback"
if ($LASTEXITCODE -ne 0) { throw "Could not export the reviewed subtree" }
Expand-Archive -LiteralPath $Archive -DestinationPath $PublicDir
Set-Location -LiteralPath $PublicDir
git init -b main
git add -- .
git diff --cached --check
git diff --cached --stat
git ls-files
```

The staged tree should contain only the tool's source, synthetic tests, documentation, and workflow files. Review `git diff --cached` before committing. Use a Git author name and email you intend to publish.

```powershell
git commit -m "Release Night City Restore 1.0.0"
git tag -a v1.0.0 -m "Night City Restore 1.0.0"
git show --stat v1.0.0
```

## Send the approved commit and tag

Create an empty GitHub repository for the project. The example uses `ar1th0r/night-city-restore` as the destination and assumes the GitHub CLI is authenticated as the repository owner. If the empty repository already exists, start at `git remote add`. Run these commands after the final diff is approved.

```powershell
gh repo create ar1th0r/night-city-restore --public
git remote add origin https://github.com/ar1th0r/night-city-restore.git
git push --atomic -u origin main refs/tags/v1.0.0
```

The tag runs the Windows test matrix, checks that the tag matches the package version and changelog, builds both distributions, and creates a **draft** GitHub Release. Review the draft, attached artifacts, and release notes in GitHub before publishing.

For later releases, work in the public checkout. Review and commit the version and changelog changes, create the annotated `vX.Y.Z` tag on that commit, and push the branch and tag after approval. Keep published tags fixed.

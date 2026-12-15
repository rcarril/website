# Rodrigo Carril’s website

GitHub Pages serves the root of `gh-pages` at [rcarril.com](https://rcarril.com/). Use this branch even if a clone opens on `master`. The old `/home/` address redirects to the homepage.

## What to edit

| Change | Edit |
|---|---|
| Paper, status, byline, citation, research link | `papers.json` |
| Talk, teaching, grant, contact or CV layout | The private `carrilCV.tex` or `resume.cls` |
| Bio or website contact | `index.html` outside the generated research markers |
| Styling or images | `style.css` or `assets/` |
| New draft or citation download | A public PDF or text file at the project root and its link in the catalog |

One build updates the research area in the homepage and writes `research.tex` beside the private CV master. It compiles the master once, then installs identical copies of `carrilCV.pdf` in both places. The private master also compiles directly with its sibling files. That standalone compilation leaves the website unchanged.

## Local build

Use Python 3.8+, Make, Git, Ghostscript (`gs`) and TeX Live with `latexmk`, pdfLaTeX and `texlua`. The tests use disposable local repositories. Publication also requires Git push access. Verification uses HTTPS and the authenticated GitHub CLI (`gh`) for Pages status.

```sh
git clone --branch gh-pages https://github.com/rcarril/website.git
cd website
make test
make build
```

The build looks under the current user’s home directory for the private CV. For another installation, set `CV_DIR` to an absolute path outside the site containing `carrilCV.tex` and `resume.cls`. Keep that setting for publication. The build needs no network. It changes local files even on a different branch or in a second checkout.

**For a preview**, copy the current site inputs and both private sources into separate temporary directories. Use a disposable Git clone of the local checkout with no external remote. Include relevant uncommitted inputs and new downloads. Set `CV_DIR` to the temporary private directory **before** running the build in that clone. Remove only your own temporary copies afterwards.

## Catalog

Use UTF-8 plain text, an immutable lowercase ID per work and ordered full names in `authors`, including Rodrigo Carril. The renderer shows the remaining authors in that order. The optional `people` entries map a name to its `url` and website-only `short` form. Keep presentation rules in the renderer.

| State | Required beyond id, title, authors and state | Result |
|---|---|---|
| `in-progress` | None | Work in progress, curated order |
| `working` | draft, link | Working papers, newest draft first |
| `conditional` | draft, link, journal, decision | Working papers with a conditional label, sorted by draft |
| `accepted` | journal, decision | Forthcoming above dated publications, newest decision first |
| `published` | journal, published | Publications, newest publication first |
| `other` | journal, published | Other writing, newest publication first |

Use `YYYY-MM` for each date and the ID to break ties. Keep a draft’s date distinct from a decision or publication. Supply known volume, issue, pages or article number, DOI, report, publisher and ISSN as strings. `link` is the title destination. `resources` maps labels to URLs in display order. Use HTTPS or simple local PDF and TXT filenames. A website-only `note` can record a public award. Omit unknowns. Keep existing BibTeX keys and check the linked files separately.

## Release and recovery

Read [AGENTS.md](AGENTS.md) for scope and review checks. These commands apply only to an authorized release from a checkout based directly on the current publishing tip.

1. Run `make build`. Review the complete changes and both rendered outputs. The printed `REVIEW` value identifies this exact build. Its private record is disposable and stays in Git’s local metadata.
2. Run `make publish REVIEW=<value>` with the printed value. The publisher accepts the homepage, catalog, CV and linked PDF or TXT downloads only. It stops on unrelated changes, staging, a new base or changed inputs. Other site maintenance requires a separate reviewed Git change. A clean candidate verifies the existing release.
3. For an interrupted push, inspect `git status -sb`, `git log -1` and `git ls-remote origin refs/heads/gh-pages`. If the authorized commit is still awaiting push, use `make publish RETRY=<full-commit-id>`. This retries the recorded commit even if the private CV has since changed. If the branch diverged, reconcile first. Keep unrelated work intact.
4. Once pushed, use `make verify SHA=<full-commit-id>` to resume checking without a new commit. The verifier checks the matching Pages run, homepage, legacy redirect, CV and changed downloads against Git for up to ten minutes. Keep the SHA and run link if pending, failed, unverified or superseded.

If the build is interrupted, compare the two PDFs and the fragment, inspect for conflicts, recover from the last good local copies where necessary and rebuild. A Git revert cannot restore the private CV. Correct a public mistake with a reviewed follow-up commit that accounts for intervening edits.

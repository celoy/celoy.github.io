# celoy.github.io

Source of Christophe Eloy's homepage, **https://celoy.github.io**.

Built with Jekyll and the [al-folio](https://github.com/alshedivat/al-folio) theme (v1.2).
Pushing to `main` runs the *Deploy site* workflow, which builds the site into the `gh-pages` branch;
GitHub Pages serves that branch. Do not edit `gh-pages` by hand.

## Where things are

| What                       | File                                                         |
| -------------------------- | ------------------------------------------------------------ |
| Name, description, options | `_config.yml`                                                |
| About page (home)          | `_pages/about.md`                                            |
| Publications               | `_bibliography/papers.bib` (PDFs in `assets/pdf/`)           |
| Contact and profile links  | `_data/socials.yml`                                          |
| Repositories page          | `_data/repositories.yml`                                     |
| News items                 | `_news/*.md`                                                 |
| Volume/pages on venue line | `_includes/hook/bib.liquid`                                  |
| Migration scripts          | `_migration/` (not published)                                |

To add a paper, add an entry to `papers.bib` (with `abbr`, `doi`, `pdf = {File.pdf}`, `bibtex_show = {true}`,
and `selected = {true}` to show it on the home page) and put the PDF in `assets/pdf/`.
`python3 _migration/check_pdfs.py` checks that links and files agree.

## Local preview

Requires Homebrew Ruby (`brew install ruby`); gems install into `vendor/bundle`.

```bash
export PATH=/opt/homebrew/opt/ruby/bin:$PATH
bundle install
bundle exec jekyll serve      # http://localhost:4000
```

## Licence

Theme code: MIT licence (see `LICENSE`, © al-folio contributors).
Content (text, PDFs): © Christophe Eloy, all rights reserved.
Profile photo (`assets/img/ChEloy.jpg`): © Laurent Duchemin (PMMH, ESPCI).

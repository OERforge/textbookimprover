# Installation

How to get the tools, what they need, and how to check the result. There's no initial configuration step for the tools themselves: `convert.py` finds its filters, schemas, and the shared library by path relative to itself, so they work from wherever you put them.

This version is developed and tested on Ubuntu 24.04 with Pandoc 3.15, the release to install, and tested with 3.14 and 3.13 as well: on Windows under WSL 2, which is what the maintainer runs, and in an Ubuntu container, which is where the test suites run before a release, both with the Python packages Ubuntu 24.04 ships (Python 3.12, pypdf 4.0.2, pikepdf 8.7.1) and with newer ones (pypdf 5.9, pikepdf 10.13). Its suites pass too with Ubuntu 22.04's Python (3.10) and the versions of its packages that 22.04 ships, pypdf aside ([Which Ubuntu you have](#which-ubuntu-you-have)). Nothing here is Windows-specific or WSL-specific, and the same commands work on a Linux machine or on macOS with Homebrew in place of `apt`.

## On Windows: WSL first

The tools are Linux command-line programs. On Windows they run under the Windows Subsystem for Linux, which gives you Ubuntu inside Windows with your Windows drives visible under `/mnt/c`. Microsoft's [Set up a WSL development environment](https://learn.microsoft.com/en-us/windows/wsl/setup/environment) covers installing it and opening a terminal; its default distribution, Ubuntu, is the one these instructions assume.

Once you have an Ubuntu terminal, bring it up to date before installing anything:

```bash
sudo apt update && sudo apt upgrade
```

A book kept on the Windows side works (`cd /mnt/c/Users/you/Documents/book`), but a conversion of a large book is noticeably faster with the sources under your Linux home directory. With a terminal open, carry on below.

## Which Ubuntu you have

These instructions are for Ubuntu 24.04 or later. To see which you have, run this in the Ubuntu terminal:

```bash
grep PRETTY_NAME /etc/os-release
```

If it says 24.04 or later, go on to [Getting the tools](#getting-the-tools). If it says 22.04, the tools work there too, but there's a choice to make first. The three ways, best first:

**1. Upgrade it to 24.04.** Everything you have comes along: your files, your settings, and what you've installed. It can take an hour or more, most of it downloading. Under WSL, make a backup first that you can go back to. Open PowerShell from the Windows Start menu (it's a Windows program, not the Ubuntu terminal) and run:

```powershell
wsl --list --verbose
wsl --export Ubuntu-22.04 "$HOME\ubuntu-22.04-backup.tar"
```

The first command lists your Linux installations by name; if yours isn't called `Ubuntu-22.04` (it may be just `Ubuntu`), use the name it shows in the second. The backup is one file in your Windows home folder (`C:\Users\you`), as large as everything in the installation, often several gigabytes. If the upgrade goes wrong, `wsl --import` makes a working installation from it again ([Microsoft's list of WSL commands](https://learn.microsoft.com/en-us/windows/wsl/basic-commands) has both).

Canonical's [instructions for upgrading Ubuntu on WSL](https://ubuntu.com/wsl/docs/stable/howto/upgrade-ubuntu/) say the upgrade needs systemd, the program that starts Linux's services. To check, in the Ubuntu terminal:

```bash
ps -p 1 -o comm=
```

If that prints `systemd`, go on. If it prints anything else, open WSL's settings file with `sudo nano /etc/wsl.conf`, add these two lines at the end, and save (Ctrl+O, then Enter, then Ctrl+X to leave):

```ini
[boot]
systemd=true
```

Then close the Ubuntu terminal, run `wsl --shutdown` in PowerShell, and open Ubuntu again; `ps -p 1 -o comm=` should now print `systemd` ([Microsoft's page on systemd in WSL](https://learn.microsoft.com/en-us/windows/wsl/systemd)).

Now the upgrade itself, in the Ubuntu terminal:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo do-release-upgrade
```

It asks a few questions as it goes. Answer `y` to start the upgrade and to remove packages it no longer needs; where it asks whether to replace a settings file you changed, press Enter for the default, which keeps yours. When it asks at the end whether to restart, answer `N`: under WSL, close the terminal, run `wsl --shutdown` in PowerShell, and open Ubuntu again instead. `grep PRETTY_NAME /etc/os-release` should then say 24.04. Run `do-release-upgrade` just the once: from 24.04 it may offer the next release, which these tools haven't been tested on. The installation keeps its old name, `Ubuntu-22.04` say, which does no harm: it's the same installation, so it stays your default and nothing else needs changing. On a Linux machine that isn't WSL, it's the same two commands, with your usual backup first and a real restart at the end.

**2. Install 24.04 beside it** (WSL only). WSL can hold more than one Ubuntu. A new one starts empty, so you'd install the tools there from the top of this page, while the old one carries on as it was. In PowerShell:

```powershell
wsl --list --online
wsl --install -d Ubuntu-24.04
```

The first command lists what can be installed; if 24.04's name there isn't `Ubuntu-24.04`, use the one it shows. The new Ubuntu asks you to choose a user name and password the first time it starts, as the first one did; after that it's in the Start menu.

Then make the new one your default. Until you do, typing `wsl`, and anything else that opens "your" Ubuntu without naming one, still opens the old 22.04, and it's easy to go on working there without noticing. In PowerShell:

```powershell
wsl --set-default Ubuntu-24.04
wsl --list --verbose
```

In the list, the default has a `*` before its name; it should now be `Ubuntu-24.04`. Windows Terminal keeps a separate setting: each Ubuntu has its own profile there, and the one a new tab opens is chosen under Settings, Startup, Default profile. Whichever terminal you use, `grep PRETTY_NAME /etc/os-release` says which Ubuntu you're in.

The old installation's files stay where they were; Windows File Explorer reaches them at `\\wsl$\` followed by its name (`\\wsl$\Ubuntu-22.04`, say), so you can copy a book across.

**3. Stay on 22.04.** Everything on this page works there with one change. Ubuntu 22.04 has no `python3-pypdf` package, so `sudo apt install python3-pypdf` stops with `Unable to locate package`; install pypdf with Python's own installer instead:

```bash
sudo apt install python3-pip
pip3 install --user pypdf
```

On 22.04 that's the right way: unlike 24.04, it lets pip install into your home folder (the `--user`), leaving Ubuntu's own Python alone. Every other package on this page comes from `apt` as written.

## Getting the tools

Two ways, and nothing to build either way. A release is a fixed set of files you can point a book at; a clone is the same files plus the history, and `git pull` updates them.

**The latest release.** Download and unpack it anywhere:

```bash
mkdir -p ~/tools && cd ~/tools
curl -L -o textbookimprover-0.11.tar.gz \
  https://github.com/OERforge/textbookimprover/archive/refs/tags/v0.11.tar.gz
tar xzf textbookimprover-0.11.tar.gz        # gives ~/tools/textbookimprover-0.11
```

The [releases page](https://github.com/OERforge/textbookimprover/releases) lists every version with its changelog; replace `v0.11` and `0.11` above to take a different one. A `.zip` of the same files is there too, for unpacking on the Windows side.

**Or a clone**, if you'd rather follow the project or send a patch:

```bash
sudo apt install git
git clone https://github.com/OERforge/textbookimprover.git ~/tools/textbookimprover
```

Either way, the directory you now have is what the rest of the documentation calls `$T`, and setting that in your shell makes every command here copy-and-pasteable:

```bash
export T=~/tools/textbookimprover-0.11      # or ~/tools/textbookimprover for a clone
python3 $T/bin/convert.py --help
```

Put that `export` line in `~/.bashrc` (see [below](#optional-the-full-validators) for what that file is and how to edit it) and it's set in every terminal. The scripts in `bin/`, `util/`, and `tests/` are executable in both the release archives and a clone, so `$T/bin/convert.py` works as well as `python3 $T/bin/convert.py`; the `python3` form is what these pages use, because it works no matter how the files arrived.

### Checking a download

Each file this page downloads from another project is followed by a line that checks the file before it's unpacked or run:

```bash
echo "<digest>  <file>" | sha256sum -c -
```

`sha256sum` computes the file's SHA-256 digest and compares it with the one in the line. It prints `<file>: OK` where the two are the same and `<file>: FAILED` where they differ. A file that fails isn't the file this page was written with, so don't unpack or run it: download it again, and if it fails again, [open an issue](https://github.com/OERforge/textbookimprover/issues).

Each digest was computed from the file as it was downloaded on 2026-11-29, the Nu checker's on 2026-12-28, and Pandoc's on 2026-12-19. The digests of the two packages from the npm registry, the Nu checker and reveal.js, were compared with the registry's own. epubcheck's, TinyTeX's, Noto Sans Math's, and those of veraPDF's installer and modules were the same on an earlier download; Pandoc's is the one GitHub shows for the file on the release's page, and nvm's was computed from that one download. Two installers are checked against their projects' signatures: veraPDF's, as well as against a digest, and TeX Live's, which changes daily and so has no digest here. A signature check needs `gpg` and `gpgv` (`sudo apt install gnupg gpgv`), and each begins by checking that the downloaded key is the project's, by its fingerprint.

Where the commands need a place for a download, they make one with `mktemp -d` and use it as `$D` or as the current folder. `mktemp -d` makes a new, empty folder that only you can read and write, under a name chosen at random. A fixed name in `/tmp` is open to anyone else who uses the machine: they could make a file of that name first, or replace it between the check and the command that unpacks or runs it. Each folder stays after its commands have run, and can be deleted then.

A digest is one file's. A command changed to download another release has no digest here, so take that release's from its project: the npm registry gives a package's as `dist.integrity` at `https://registry.npmjs.org/<package>/<version>`, a SHA-512 in base64, which `openssl dgst -sha512 -binary <file> | base64 -w0` computes for a downloaded file.

## Requirements

| Tool | Needed for | Install |
|---|---|---|
| `pandoc` | Everything but a PowerPoint deck's checks and copy ([Slides](slides.md)). **Version 3.9 or later**; see below, because Ubuntu's own package is older. | from Pandoc's release page |
| `python3` | Required, 3.9 or later. Runs the driver and every script. | present on Ubuntu |
| bubblewrap | Required, or Landlock in its place. `convert.py` converts in its sandbox, so that a book can't make the programs it starts read your files or reach the network ([The sandbox](layout.md#the-sandbox)), and the unpackers read what they're given in one; without it the run uses the kernel's Landlock, which is weaker, and warns, and with neither it stops | `sudo apt install bubblewrap`; on Ubuntu 24.04, AppArmor's profile for it too ([below](#bubblewrap-on-ubuntu-2404)) |
| PyYAML | Reading configuration | `sudo apt install python3-yaml` |
| `file` | Detecting real image types | present on Ubuntu |
| `html5lib` | Recommended. Parsing pages saved from the web (`unpack-site.py`), the way a browser does; without it `lxml` is used, and without either `unpack-site.py` stops. `convert.py --active-content refuse` and `--active-content strip` read a page's markup as a browser does with it, and without it treat every raw fragment as a finding | `sudo apt install python3-html5lib` |
| `lxml` | Optional. Full schema validation of the manifest; without it a smaller set of checks runs. | `sudo apt install python3-lxml` |
| `pypdf` | `--toc` with a PDF, and checking a PDF the run builds or the audit reads; an EPUB needs nothing | `sudo apt install python3-pypdf`; on Ubuntu 22.04, `pip3 install --user pypdf` ([above](#which-ubuntu-you-have)) |
| pikepdf | A `pdf` target, whose PDF's tags are repaired with it once LaTeX has written them, and any PDF among a book's files, whose metadata a run takes out and which `--active-content refuse` and `strip` read with it; without it each stays as it is, or stops the run ([below](#what-each-is-for)) | `sudo apt install python3-pikepdf` |
| Pillow | Optional. Making images smaller: scaling down those much wider than they're shown, and writing JPEGs again at a lower quality ([`images.compress` and `images.downsample`](configuration.md#images-larger-than-theyre-shown)); without it a run with either set stops and says what to install, the warning at the defaults leaves out JPEGs' quality, and nothing else needs it | `sudo apt install python3-pil` |
| LuaLaTeX | A `pdf` target only; see [below](#for-a-pdf-target-lualatex) | TeX Live 2026, with LaTeX 2026-06-01 or later |
| The `ltx-talk`, `lua-unicode-math`, and `newcomputermodern` packages | A `pdf` target for decks written in Markdown ([Slides](slides.md#the-pdf)), which also needs LaTeX 2026-06-01 or later; without them, the run says what to install | `tlmgr install ltx-talk lua-unicode-math newcomputermodern` |
| pdfLaTeX or LuaLaTeX, LaTeX's `preview` package, and poppler-utils' `pdftocairo`, `pdfinfo`, and `pdfseparate`; for an EPS image, `epstopdf` and Ghostscript too | A LaTeX source with drawings or with PDF or EPS images. Each drawing or image becomes an SVG for the pages, its PDF is kept for a PDF built from those pages, and an image sized with `scale` is given the width that works out to, from the image's own size ([LaTeX sources](latex.md)). Without them, the drawings and images are left out of the pages, and the run says what to install | TeX Live (`tlmgr install preview epstopdf` where they're missing); `sudo apt install poppler-utils ghostscript` |
| TeX's `latex-tagging-status` package | A LaTeX source's copy made for tagging, whose class and packages are checked against the tagging project's status list ([LaTeX sources](latex.md#the-source-target)); without it, the run says how to install it and checks nothing | `tlmgr install latex-tagging-status`; MiKTeX installs it on demand |
| reveal.js 6 | A `revealjs` target for decks written in Markdown ([Slides](slides.md#the-revealjs-presentation)), which also needs Pandoc 3.12 or later | nothing: the repository has a copy, and `REVEALJS_DIR` can name another; see [below](#for-a-revealjs-target-revealjs) |
| LibreOffice Impress | Optional. Saving a deck in ODP or PowerPoint 97-2003's format (`.odp`, `.ppt`) as PowerPoint, which a slides run reads ([Slides](slides.md#decks-in-other-formats)); without it, the run says how to save one by hand, and the slides suite's case that uses it skips | `sudo apt install libreoffice-impress`, or `LIBREOFFICE` naming it, as a path or a command |
| Python's Playwright and its Chromium | Optional. `--wcag` on pages, presentations, and EPUBs, with axe-core, which the repository has ([Checking](checking.md#axe-cores-wcag-checks)), and the suites' checks in a browser; without them, `--wcag` says so and checks the rest, and those checks skip | in a virtual environment; see [below](#optional-playwright-and-its-chromium) |
| DAISY's Ace | Optional. `--wcag` on EPUBs, Ace's checks of each one's package (its language and the accessibility metadata EPUB Accessibility 1.1 asks for) and of the roles and page breaks in its pages ([Checking](checking.md#daisys-ace)), in Playwright's Chromium; without it, `--wcag` says so and checks the rest | Node 20 or later, from nvm, then npm, neither with `sudo`; see [below](#optional-ace-by-daisy) |
| fontTools | Optional, and for the test suites only: the PDF suite uses it to make the variable fonts, in the CFF2 form, that some of its checks set text in, and skips those checks without it | `sudo apt install python3-fonttools` |
| strace | Optional, and for the test suites and contributors only: `util/check-inputs.py` runs a conversion under it to hold the inventory of inputs to what the run reads, and the convert suite's `case_inputs_traced` skips without it | `sudo apt install strace` |
| bagit-python and rocrate-validator | Optional, and for the test suites only: the archive suite checks the bags packing makes with bagit-python, and the crates with rocrate-validator (a build's against Process Run Crate 0.6 too, from its version 0.14.0), and skips each without it. Neither is an Ubuntu package, so both come from pip, in the environment [Playwright's section](#optional-playwright-and-its-chromium) makes (`python3 -m venv --system-site-packages ~/.local/opt/textbookimprover-venv`), which `run-all.sh` finds. `--only-binary=:all:` takes only packages pip needn't build: bagit 1.9.0 comes as source alone, whose build needs a newer `packaging` than Ubuntu 22.04's, and 1.8.1, which it takes instead, checks them as well. rocrate-validator fetches RO-Crate's context from w3id.org, so its cache wants filling once with the network | `~/.local/opt/textbookimprover-venv/bin/pip install --only-binary=:all: bagit roc-validator`, then `~/.local/opt/textbookimprover-venv/bin/rocrate-validator cache warm` |
| Git | Fetching a Git repository's commit, for a part's `from` or an entry of `project.fetch` that names one ([Project archives](archives.md#where-a-projects-files-are-fetched-from)), and the suites' checks of it, which skip without it. Git 2.37 or later (Ubuntu 24.04 has 2.43) is held to the addresses its host was checked at; an older one fetches without that, with a note | `sudo apt install git` |

**Pandoc has to come from Pandoc.** `sudo apt install pandoc` on Ubuntu 24.04 gives 3.1.3, which this project refuses to run with: Pandoc 3.6 and older write tables without cell spans, so a table with merged cells loses them silently, and several things the filter relies on arrived later. Install the `.deb` from [Pandoc's releases](https://github.com/jgm/pandoc/releases) instead:

```bash
curl -L -O https://github.com/jgm/pandoc/releases/download/3.15/pandoc-3.15-1-amd64.deb
echo "8cb01c687bb34322bbd52e8f159ef91132cba729030f047ffcb4a9cc8b2f35e4  pandoc-3.15-1-amd64.deb" | sha256sum -c -
sudo apt install ./pandoc-3.15-1-amd64.deb
pandoc --version | head -1
```

Pandoc 3.9 is a hard requirement for a book, checked before the book is read; a folder of PowerPoint decks needs none unless a target converts them, a deck's PowerPoint file (a `pptx` target) needs 3.10.1, whose PowerPoint writer keeps a table and the text around it on one slide, and a deck's reveal.js presentation (a `revealjs` target) needs 3.12, whose template loads reveal.js 6's plugins. Each Pandoc is asked for MathML in the form it takes: 3.9 and 3.10 with `--mathml`, and 3.11 and later, which replaced that option with `--math-method` and made MathML the default, with `--math-method=mathml`. The project is developed with 3.15, which is the release to install, and its suites pass with 3.14 and 3.13 too, the two releases before it; an older release than those is supported only as far as this paragraph says, and not everything described in these pages works with one. For a book unpacked from OpenStax's CNXML ([A CNXML book as the source](cnx-input.md)), Pandoc 3.9 isn't officially supported, and the latest release is recommended. Support for Pandoc 3.9 was checked by reading 3.9's source, and by running every test suite with a stand-in for it: a script that runs a newer Pandoc (3.13, for this check) but accepts only 3.9's options, writes math as text unless MathML is asked for, as 3.9 does, and gives Lua filters only 3.9's functions (`tests/pandoc39/`, [Testing](testing.md#running-as-pandoc-39-would)). It hasn't been run with 3.9 itself, whose output can differ in ways no test has seen. Some differences are known: 3.9 reads a row of a Word table whose repeat-as-header setting is turned off (`w:tblHeader w:val="0"`) as a header row, which 3.10 fixed; and it drops the language of a block of code whose `<pre>` has an attribute of its own (`<pre id="x"><code class="python">`), so the block isn't highlighted. Versions above 3.9 still differ in ways that show up here — newer releases read Word caption paragraphs into table captions, older ones don't, 3.13 writes a list item's later paragraphs in a Word file another way ([Word output](formats.md#word-output)) and reads YAML as YAML 1.2 ([The PDF's page](configuration.md#the-pdfs-page)), and 3.14 writes a note in a table's cell or a caption with commands of its own in a book's LaTeX, which a `latex` target's files then hold — so the same document can produce different reports on machines with different Pandocs. Neither report is wrong, and a sidecar's rows apply under either.

**Python packages come from `apt`, not `pip`.** Ubuntu 24.04 manages its Python installation, so `pip3 install pypdf` stops with `error: externally-managed-environment` (and on a fresh WSL install `pip3` isn't there to begin with). The `python3-*` packages in the table are the ones to use. Ubuntu 22.04 doesn't stop pip, and its one gap, pypdf, comes from pip there, as [above](#which-ubuntu-you-have). If you need a version newer than Ubuntu ships, or a package it doesn't ship at all, put it in a virtual environment that sees Ubuntu's packages as well, the one [Playwright's section](#optional-playwright-and-its-chromium) makes (its first three lines, then `~/.local/opt/textbookimprover-venv/bin/pip install pypdf`), and run the tools with that interpreter (`~/.local/opt/textbookimprover-venv/bin/python $T/bin/convert.py`). The one package anything here takes from pip is Playwright, which `--wcag` on pages and the suites' checks in a browser use, and nothing needs ([below](#optional-playwright-and-its-chromium)).

### bubblewrap on Ubuntu 24.04

Ubuntu 24.04 lets a program make a user namespace, which bubblewrap needs, only when an AppArmor profile allows it, and its `bubblewrap` package has none, so the run says bubblewrap doesn't work and falls back to Landlock. The profile comes with AppArmor's extra profiles:

```bash
sudo apt install apparmor-profiles
sudo install -m 0644 /usr/share/apparmor/extra-profiles/bwrap-userns-restrict /etc/apparmor.d/
sudo apparmor_parser -r /etc/apparmor.d/bwrap-userns-restrict
```

Ubuntu 25.04 and later have it already. WSL doesn't run AppArmor, so bubblewrap works there as it's installed. (These steps follow Ubuntu's own notes; the sandbox was measured on another system.)

## Optional: the full validators

Every run [checks its output](checking.md) with nothing but Python. Two validators know the specifications in full and are used as well when they're present; both are Java, and the Nu checker needs **Java 17 or later** (its own classes are built for 11, but it bundles a Jetty library built for 17, and Java 11 fails on that with `UnsupportedClassVersionError`). epubcheck is happy on 11. The line below installs Java 21, which Ubuntu 22.04, 24.04, and 26.04 and Debian 13 all package, where Debian 13 has no Java 17. Nothing else in the project needs Java, and a run without the validators loses only their findings.

```bash
sudo apt install openjdk-21-jre-headless       # Java 21, about 50 MB

mkdir -p ~/tools
D=$(mktemp -d)
curl -L -o "$D/epubcheck.zip" https://github.com/w3c/epubcheck/releases/download/v5.4.0/epubcheck-5.4.0.zip
echo "33350c61038e71dfb3d45a76aed04bf5481e6d5500cb780f6e98db8bbd15a28c  $D/epubcheck.zip" | sha256sum -c -
unzip -o "$D/epubcheck.zip" -d ~/tools          # gives ~/tools/epubcheck-5.4.0/epubcheck.jar

curl -L -o "$D/vnu-jar.tgz" https://registry.npmjs.org/vnu-jar/-/vnu-jar-26.12.22.tgz
echo "1350f94d396a5efef624a887a7292737e37eb9b68fcdb4e09fcd32eec4ee984f  $D/vnu-jar.tgz" | sha256sum -c -
mkdir -p ~/tools/vnu-26.12.22
tar xzf "$D/vnu-jar.tgz" -C ~/tools/vnu-26.12.22 --strip-components=3 package/build/dist/vnu.jar    # gives ~/tools/vnu-26.12.22/vnu.jar
```

The Nu checker's jar is taken from the checker's package in the npm registry, [`vnu-jar`](https://www.npmjs.com/package/vnu-jar), which keeps each release as one file; unpacking it needs no Node.js. The `latest` jar among the checker's [GitHub releases](https://github.com/validator/validator/releases) is replaced as the checker is rebuilt, so no digest holds for it.

Then tell the run where they are. The two lines below go in `~/.bashrc`, the file bash reads every time you open a terminal, so you don't have to set them again. Open it with a text editor — `nano ~/.bashrc` is the easiest if you don't already have a preference; `vi` and `vim` are there too — scroll to the end, add the lines, and save (in `nano`, Ctrl+O then Enter to write, Ctrl+X to leave):

```bash
export EPUBCHECK_JAR="$HOME/tools/epubcheck-5.4.0/epubcheck.jar"
export VNU_JAR="$HOME/tools/vnu-26.12.22/vnu.jar"
```

Open a new terminal (or run `source ~/.bashrc` in this one) and check:

```bash
java -jar "$EPUBCHECK_JAR" --version
java -jar "$VNU_JAR" --version
```

The next `convert.py` reports `epubcheck ran on 1 EPUB(s)` and `The Nu HTML checker ran on N page(s)`. If `java -version` still reports 11 after installing 17 (Ubuntu keeps both), `sudo update-alternatives --config java` picks the one the run sees. A `vnu:failed` finding carries the checker's own exception, which names the cause.

Two notes on versions. Ubuntu packages `epubcheck` as well (`sudo apt install epubcheck`), which the run finds on the path with no variable set; it's 4.2.6 on 24.04, several years behind, and it checks EPUB 3 well enough that either works. And the Nu checker installed above is release 26.12.22, which is the version it prints and the one to note if a finding needs discussing. A later release is installed by the same commands with its version in the address, the folder's name, and `VNU_JAR`, and with its own digest ([Checking a download](#checking-a-download)).

## For a PDF target: LuaLaTeX

A `pdf` target writes the book through Pandoc's LaTeX writer and LuaLaTeX, with LaTeX's tagging switched on, so it needs a TeX distribution recent enough to tag. The LaTeX Project's [tagging project](https://latex3.github.io/tagging-project/) describes tagging as usable in production since the LaTeX release of 2025-11-01, for documents that keep to packages that support it. A build here needs 2026-06-01 or later, which TeX Live 2026 has had since its June update: with 2025-11-01, a PDF/UA-1 book and a LaTeX book using enumitem's settings stop, and some formulas, figures, and lists are tagged wrong. What's verified here is LaTeX 2026-11-01, with tagpdf 1.0i and latex-lab's block module of 2026-10-27 (TinyTeX, updated in November 2026), and LaTeX 2026-06-01, with latex-lab's block module of 2026-06-10 and tagpdf 1.0i (TinyTeX's TeX Live 2026 of September 2026) or 1.0c (Debian's TeX Live 2026 of July 2026). Each release has changed how LaTeX tags a PDF, and the run fixes some of what LaTeX's tagging gets wrong, so a release newer than 2026-11-01 builds with a warning that the run hasn't been tested with it: check its PDFs ([Checking the output](checking.md)). A LaTeX source needs TeX too, for its drawings and its own PDF. Nothing else in the project does, and a book without a `pdf` target or LaTeX in it never looks for it.

**What you have now.** In the Ubuntu terminal:

```bash
which lualatex
lualatex --version | head -1
```

- Nothing found: there's no TeX yet. Install one of the two below.
- A path under your home folder, `~/.TinyTeX/bin/...`, and TeX Live 2026: TinyTeX, as below. Go on to [`tlmgr` and `sudo`](#tlmgr-and-sudo).
- A path under `/usr/local/texlive/`, and TeX Live 2026: a TeX Live from its own installer. Go on to [`tlmgr` and `sudo`](#tlmgr-and-sudo), which says what to do if it was installed with `sudo`. TeX Live 2025 there is too old: its LaTeX stopped at 2025-11-01, so install 2026 as below.
- `/usr/bin/lualatex` and "TeX Live 2023/Debian" (2021 on Ubuntu 22.04): Ubuntu's own `texlive` packages, too old to tag a book. A build stops on anything older than LaTeX 2026-06-01, saying which release it found. Install one of the two below; you can leave Ubuntu's in place, since whichever comes first on your path is the one used, and the installation steps put the new one first. The `tlmgr` that comes with Ubuntu's packages can't add to them: it runs in a user mode that isn't set up, and installs nothing.

**Installing one.** Two ways, both TeX Live 2026:

- **TinyTeX**, which is what's tested here: a small TeX Live in your home folder, which you add packages to as you need them, without `sudo`. Use this bundle, the one the command below downloads: TinyTeX's own install script installs a smaller one, TinyTeX-1, which lacks much a book is likely to load.

  ```bash
  D=$(mktemp -d)
  curl -L -o "$D/TinyTeX.tar.xz" https://github.com/rstudio/tinytex-releases/releases/download/v2026.11/TinyTeX-linux-x86_64-v2026.11.tar.xz
  echo "50e68059058db770a28bcca44d5a323cb57fc10d470017c858404aafeaac9dd7  $D/TinyTeX.tar.xz" | sha256sum -c -
  tar xJf "$D/TinyTeX.tar.xz" -C ~       # gives ~/.TinyTeX
  export PATH="$HOME/.TinyTeX/bin/x86_64-linux:$PATH"    # and add this line to ~/.bashrc
  tlmgr update --self --all
  lualatex --version | head -1
  ```

- **TeX Live 2026 from its own installer**, [as the TeX Live project describes it](https://tug.org/texlive/quickinstall.html): everything in TeX Live, several gigabytes, so it needs none of the packages below. It goes in `/usr/local/texlive`, which the second line makes yours first, so that you install it as yourself, as the TeX Live project recommends, and its `tlmgr` needs no `sudo`, as TinyTeX's doesn't. The download and installation can take an hour or more.

  ```bash
  cd "$(mktemp -d)"
  sudo mkdir -p /usr/local/texlive && sudo chown -R "$USER" /usr/local/texlive
  for f in install-tl-unx.tar.gz install-tl-unx.tar.gz.sha512 install-tl-unx.tar.gz.sha512.asc; do
      curl -L -O "https://mirror.ctan.org/systems/texlive/tlnet/$f"
  done
  curl -L -o texlive.asc https://tug.org/texlive/files/texlive.asc
  [ "$(gpg --show-keys --with-colons texlive.asc | grep -A1 '^pub:' | grep '^fpr:')" = "fpr:::::::::C78B82D8C79512F79CC0D7C80D5E5D9106BAB6BC:" ] && echo "key: OK" || echo "key: FAILED"
  gpg --yes --dearmor -o texlive.gpg texlive.asc
  gpgv --keyring ./texlive.gpg install-tl-unx.tar.gz.sha512.asc install-tl-unx.tar.gz.sha512
  sha512sum -c install-tl-unx.tar.gz.sha512
  zcat < install-tl-unx.tar.gz | tar xf -
  cd install-tl-*
  perl ./install-tl --no-interaction
  export PATH="/usr/local/texlive/2026/bin/x86_64-linux:$PATH"    # and add this line to ~/.bashrc
  lualatex --version | head -1
  ```

  The installer is rebuilt daily, so it's checked against TeX Live's own checksum file, and that file against TeX Live's signature. Go on to `zcat` only if the three checks passed: `key: OK`, which says the downloaded file holds one key, whose fingerprint is TeX Live's; `Good signature` from `gpgv`, which says TeX Live signed the checksum file; and `install-tl-unx.tar.gz: OK` from `sha512sum`. `mirror.ctan.org` sends each request to a mirror it chooses, and where two of the three files come from mirrors a day apart the checks can fail on files that are each genuine: download the three again.

Either way, `which lualatex` should now name the one you installed, and `lualatex --version` say TeX Live 2026. A TeX Live 2026 installed before June 2026 has LaTeX 2025-11-01 until `tlmgr update --self --all` brings it up to date; the run checks the release itself and says which it found.

### `tlmgr` and `sudo`

`tlmgr` is TeX Live's package manager, which installs the packages below. TinyTeX, in your home folder, and a TeX Live installed as above are yours, so their `tlmgr` needs no `sudo`, and this page writes the commands that way.

A TeX Live installed with `sudo` (`sudo perl ./install-tl`) belongs to root, so its `tlmgr` can't change it without `sudo`. And `sudo tlmgr` fails too: `sudo` looks for programs in a list of folders of its own (Ubuntu's `secure_path`), which TeX Live's isn't in, so it answers `sudo: tlmgr: command not found`, or runs Ubuntu's own `tlmgr` where Ubuntu's `texlive` packages are installed as well. Either of these works:

- Make it yours, once, and every command on this page works as written:

  ```bash
  sudo chown -R "$USER" /usr/local/texlive
  ```

- Or keep it root's, and give `sudo` the path to `tlmgr` each time: `sudo "$(which tlmgr)" update --self --all` where this page says `tlmgr update --self --all`. That's all it needs, since `tlmgr` puts its own folder first on the path for the programs it runs; `sudo env "PATH=$PATH" tlmgr update --self --all` works as well. The commands the run itself suggests are written this way, with the path, where your TeX needs `sudo`.

Before installing anything, bring `tlmgr` itself up to date, since it refuses to install once TeX Live has released a newer version of it:

```bash
tlmgr update --self
```

`tlmgr` downloads from the repository the installation was set up with: TinyTeX's bundle names one of its own, `https://tlnet.yihui.org` (measured for v2026.09 and v2026.11, November 2026), and TeX Live's own installer a CTAN mirror chosen for you. Either way `tlmgr` checks what it downloads against TeX Live's signature, where `gpg` works; without a working `gpg` it prints `(not verified: gpg unavailable)` and installs all the same (measured 2026-11-19), so look for that line. On a network that only allows named hosts, set a fixed one first, since the chooser redirects: `tlmgr option repository https://ctan.math.illinois.edu/systems/texlive/tlnet` is the one used here.

### Everything at once

This installs every TeX package and program anything in the project uses, the test suites' books included, so nothing below has to be installed piece by piece. A full TeX Live, from its own installer, has every one of the TeX packages already, so it needs only the last line; TinyTeX needs them all, and so does a TeX Live installed with the medium scheme or a smaller one.

```bash
tlmgr install latex-lab tagpdf luamml luatexbase selnolig luacolor lua-ul footnotehyper xurl nameref multirow cancel pict2e placeins setspace geometry koma-script plex noto noto-emoji josefin junicodevf
tlmgr install luatex85 preview epstopdf latex-tagging-status hanging
tlmgr install ltx-talk lua-unicode-math newcomputermodern
tlmgr install amsfonts amsmath babel-english caption fancyhdr framed grfext mdframed
tlmgr install pgf soul tabto-ltx tex-gyre titlesec tools ulem wasysym wrapfig
sudo apt install librsvg2-bin poppler-utils ghostscript fonts-dejavu-core fonts-noto-core python3-pikepdf
```

The rest of this section says what each is for.

### What each is for

The first five TeX packages are the tagging code and what Pandoc's template loads for every book. (Here and below, "the PDF suite's book", "its notes book", and the like are small books the [test suites](testing.md) build, so a package they need matters only if you run the suites.) `luacolor` and `lua-ul` are for underlined or struck-out text, a book's links on the [page for WCAG's AAA](configuration.md#wcag-148-aaa) among it (the statistics book, *Introductory Business Statistics 2e*, has some, and so do the PDF suite's notes book and one of the decks suite's decks), and `xurl` lets a long address break anywhere, which the template uses when it's installed. Pandoc 3.11's template also loads `footnotehyper` when it's there; 3.12's writes notes in tables itself and doesn't. `nameref` is hyperref's: Pandoc's template loads hyperref for every book, and ltx-talk for every deck, and hyperref loads `nameref`, which hyperref 7.01t, in TeX Live since November 2026, leaves to a package of its own. `tlmgr update --self --all` doesn't install it where an older hyperref was installed, as it is in the TinyTeX bundle above, and without it every PDF stops on `nameref.sty` not found. `multirow` is for a table with a cell spanning rows, which Pandoc's template loads only when a book has one; the PDF suite's book does. `pict2e` draws LaTeX's picture mode as paths in every PDF, where LaTeX would draw it with a font that maps its lines and circles to no character ([PDF](formats.md#pdf)), and `cancel` is for a formula that strikes a term out, which Pandoc's template loads it for, its strokes drawn by pict2e; neither is in TinyTeX or in TeX Live's medium scheme or a smaller one, and when either is missing, the run's advice names both. The PDF suite's notes book, one of the decks suite's decks, and one of the LaTeX suite's small books strike terms out. `pdf.figures: section` needs `placeins`. The PDF target's default page needs `geometry` for its margins and `setspace` for its line spacing, which Pandoc's template loads for them, and a type size the book class hasn't, `fontsize: 13.5pt` say, needs `koma-script`, whose `scrextend` sets it ([The PDF's page](configuration.md#the-pdfs-page)); the PDF suite's sized book has one. A book's PDF is set in IBM Plex, which TeX Live's `plex` has, its text in Plex Serif and its formulas in IBM Plex Math, unless its `pdf.metadata` file names other faces; without `plex`, the book is set in Latin Modern, and the run warns ([The faces](configuration.md#the-faces)). On Debian's and Ubuntu's own TeX Live, `texlive-fonts-extra` has Plex. An OpenStax book's PDF is set in its design's face ([Typefaces](cnx-input.md#typefaces)): IBM Plex Serif or IBM Plex Sans, with IBM Plex Math, or Noto Sans, which TeX Live's `noto` has, and which Debian's and Ubuntu's TeX Live leave to `fonts-noto-core`, with Noto Sans Math for its formulas, installed on its own ([below](#noto-sans-math)). When TeX lacks any of the first five, or of `nameref`, `luacolor`, `lua-ul`, `multirow`, `cancel`, `pict2e`, `geometry`, `setspace`, `koma-script`, and `plex`, the PDF suite names them, with the line that installs them, and skips; its fancy book is set in Plex Serif. Josefin Sans (`josefin`) is for the PDF and LaTeX suites' checks of how a face with a STAT table that isn't a variable font is embedded, and Junicode VF (`junicodevf`) for the PDF suite's check of a variable font's empty glyphs; each check skips without its font. The decks and slides suites name the tagging code and `luamml` among what their decks load, and skip their checks of a deck's PDF without them.

A book or a deck with SVG images needs `rsvg-convert` for its PDF, and a deck for its PowerPoint file too (`librsvg2-bin`); the run stops and says so if it's missing. DejaVu Sans, which most Linux desktops have already (`fonts-dejavu-core`), supplies characters the faces and Latin Modern Math lack, such as the circled digits of an AsciiDoc book's code callouts, and `newcomputermodern`, installed for decks, the circled letters of OpenStax's math books; `noto-emoji` has Noto Emoji, the last of them, for an emoji in a book's text (*Principles of Marketing* has two in a link's words), which without it is a blank glyph veraPDF's PDF/UA-2 profile rejects; `noto` and `noto-emoji` are needed only for OpenStax's books and the PDF suite's checks ([Optional: fonts for OpenStax's books](#optional-fonts-for-openstaxs-books)). For the PDF's table captions and empty paragraph elements, and a deck's links on the earlier steps of a slide shown in steps, `pikepdf` (`python3-pikepdf`); without it the run says so and leaves them as LaTeX tags them, and the PDF suite skips. A LaTeX book's PDF images and drawings need it too: where one of their fonts has a glyph with a name but no text mapped to it, the glyph is given the text its name stands for, since PDF/UA requires every glyph to map to text ([LaTeX sources](latex.md)). Without it they're kept as they are, and veraPDF, in the output check, reports such a glyph. And a run with no `pdf` target needs it where the book links to a PDF of its own: it takes the metadata out of the copy in the output ([What a picture's file says about its people](configuration.md#what-a-pictures-file-says-about-its-people)) and reads it for what can run ([A file that can do more than be read](layout.md#a-file-that-can-do-more-than-be-read)). Without it the PDF keeps its metadata, the run warning of it by name and `metadata-stripped.csv` listing it, and `--active-content refuse` and `--active-content strip` stop at any PDF, since none can be read.

A LaTeX book's PDF is built from the book's own LaTeX ([LaTeX sources](latex.md#the-pdf-target)), by `latexmk`, which TinyTeX and TeX Live include, and with the packages the book itself loads. The copy loads `unicode-math` for its formulas' MathML, which TinyTeX has; `luatex85` for a book that uses pdfTeX's own commands or tests for pdfTeX by `\pdfoutput`; and `pict2e` for its drawings in picture mode and a term it strikes out with `cancel`. A LaTeX book's drawings are each made a page of LaTeX's `preview` package, and its PDF images and drawings become SVG through `pdftocairo` (`poppler-utils`), an EPS image made a PDF first by TeX Live's `epstopdf`, which runs Ghostscript. Its PDF figures that don't embed their fonts, as R's plots don't, are rewritten in the copy with them embedded, which PDF/UA requires: by Ghostscript where it's installed, and otherwise by `pdftocairo`. `latex-tagging-status` lets the run check a book's packages against the tagging project's list of what tagging supports.

`hanging` is for `hangparas`, the hanging indent a book written in Markdown often sets its references in with raw LaTeX (`\begin{hangparas}{1em}{1}` before them, `\end{hangparas}` after).

`ltx-talk`, `lua-unicode-math`, and `newcomputermodern` are for a deck's PDF: ltx-talk is the presentation class a deck written in Markdown is built with, and it loads the other two, the math and the fonts it sets a deck in, which TinyTeX doesn't install with it. It needs LaTeX 2026-06-01 or later, TeX Live 2026 ([Slides](slides.md#the-pdf)). A deck's PDF needs `pict2e` as a book's does, and one that strikes a term out `cancel` too, and one with struck-out, underlined, or highlighted text `luacolor` and `lua-ul`; when they're missing, the decks and slides suites name them and skip their checks of a deck's PDF.

The TeX packages in the last two `tlmgr` lines are what the LaTeX suite's small books load (`tests/run-latex-tests.py`), with `luatex85`, `preview`, `geometry`, `cancel`, and `pict2e`. When LaTeX is too old for the PDF target, or one of these packages is missing, or one of the first five on the first `tlmgr` line above, which the suite's tagged copies and PDFs load, the suite's first line of output says which, with the command that installs them, and its checks that build with TeX skip. Another line names a missing `rsvg-convert`, and the checks that need it skip too. It has one check of Ghostscript's way of embedding fonts, which skips without Ghostscript.

Two more kinds of package, depending on the book. A book in a language other than English, or with passages in one, needs TeX's support for that language: babel's definition of it, in the language's `babel-` package, without which LuaLaTeX stops with babel's `Unknown option` and the language's name, and its hyphenation patterns, in its `hyphen-` package, without which babel hyphenates the language as another one, saying so only in LaTeX's log. The lines above give English alone, and when LuaLaTeX stops for a language, the run says how to find its package. For a book in Spanish (`language: es` in its `project.yaml`, as an OpenStax book in Spanish has):

```bash
tlmgr install babel-spanish hyphen-spanish
```

Where TeX Live is the distribution's own, Debian's or Ubuntu's, `sudo apt install texlive-lang-spanish` installs both. Most languages' packages are named the same way, German's `babel-german` and `hyphen-german`, though not all: Portuguese's are `babel-portuges` and `hyphen-portuguese`. The run's advice gives the commands that find a missing language's package, with `tlmgr` or with `apt-file`, and a full TeX Live, from its own installer, has every language.

And whatever a `pdf.metadata` file's `header-includes` loads, and whatever else a book of your own loads, has to be installed too (`tcolorbox`, say). When LuaLaTeX stops on `File 'something.sty' not found`, `tlmgr search --global --file /something.sty` names the package to install, and the run says so.

### Optional: fonts for OpenStax's books

These are for books unpacked from OpenStax's CNXML ([A CNXML book as the source](cnx-input.md)). No other book needs them, and an OpenStax book's PDF builds without them, with a warning. Each OpenStax design's own face comes with the packages above: IBM Plex in `plex`, and Noto Sans in `noto`, or on Debian's and Ubuntu's own TeX Live in `fonts-noto-core` ([Typefaces](cnx-input.md#typefaces)). Two more fonts complete them:

- **Noto Sans Math**, version 3.000, for the formulas of a book OpenStax sets in Noto Sans. Without it, they're set in Latin Modern Math, and the run warns and says how to install it. The steps are [below](#noto-sans-math).
- **Noto Emoji**, black and white, for an emoji in a book's text (*Principles of Marketing* has two, in a link's words). Without it, an emoji is a blank glyph, which veraPDF's PDF/UA-2 profile rejects, and the run names the character it couldn't draw. It's TeX Live's `noto-emoji` package, which the first line under [Everything at once](#everything-at-once) installs too:

  ```bash
  tlmgr install noto-emoji
  ```

  On Debian's or Ubuntu's own TeX Live, it's in `texlive-fonts-extra` (`sudo apt install texlive-fonts-extra`), as Ubuntu 24.04's package list has it.

#### Noto Sans Math

OpenStax sets each book in one of four designs, and the two it calls cardboard and corn use Noto Sans: 24 books, its math books, *Introduction to Python Programming*, and its business books among them. Such a book names Noto Sans Math for its formulas, whose letters are Noto Sans's ([Typefaces](cnx-input.md#typefaces)). LaTeX sets a formula by a math font's table of measurements, which Noto Sans Math has in its version 3.000, and TeX Live doesn't have it for LuaLaTeX, nor do Debian's and Ubuntu's `fonts-noto-core`, whose copy is version 2.001. Without it the formulas are set in Latin Modern Math, and the run warns, with these steps. On Ubuntu:

```bash
mkdir -p ~/Downloads && cd ~/Downloads
curl -L -O https://github.com/notofonts/math/releases/download/NotoSansMath-v3.000/NotoSansMath-v3.000.zip
echo "ac351837b41f8a897f020b97fb0f075ad574c1e9669fb5839ada1f92fd748356  NotoSansMath-v3.000.zip" | sha256sum -c -
unzip NotoSansMath-v3.000.zip NotoSansMath/hinted/ttf/NotoSansMath-Regular.ttf
mkdir -p ~/.local/share/fonts
cp NotoSansMath/hinted/ttf/NotoSansMath-Regular.ttf ~/.local/share/fonts/
luaotfload-tool --update
luaotfload-tool --find="file:NotoSansMath-Regular.ttf"
```

The first four lines download [notofonts' release](https://github.com/notofonts/math/releases), check it, and take the font out of it; the next two copy it into your own fonts folder; and `luaotfload-tool --update` has luaotfload list its fonts again, for the `--find` that follows and for your own LaTeX. A run of TextbookImprover makes its list again once the fonts change ([TeX's variable tree is the run's own](layout.md#texs-variable-tree)). The zip has other copies of the font too, in other formats. Take this one: the book asks for the font by this file's name, and the zip's `otf` copies are named differently.

The last line says which copy LuaTeX uses, and should name the one in `~/.local/share/fonts`. Where `fonts-noto-core` is installed, it may name that package's 2.001 instead, `/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf`, however often the list is made again: luaotfload looks in the system's font folders before your own, and of two files with one name it keeps the first it finds. Then tell it to pass over that copy, with a blacklist in your own TeX folder, and make the list again from the start:

```bash
texmfhome="$(kpsewhich -var-value=TEXMFHOME)"
mkdir -p "$texmfhome/tex/luatex/luaotfload"
echo /usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf >> "$texmfhome/tex/luatex/luaotfload/luaotfload-blacklist.cnf"
if [ -f "$texmfhome/ls-R" ]; then mktexlsr "$texmfhome"; fi
luaotfload-tool --update --force
luaotfload-tool --find="file:NotoSansMath-Regular.ttf"
```

Where the first `--find` named some other copy, put that path in the `echo` line instead. A plain `--update` doesn't read a new blacklist, so `--force` is needed once; later updates keep it. TinyTeX's own folder for this (`~/.TinyTeX/texmf-local`) has a file list of its own (`ls-R`), which TeX reads instead of the folder, so `mktexlsr` adds the new file to it; a full TeX Live's `~/texmf` usually has none, and the `if` line then does nothing. The blacklist leaves TeX Live's own in force, and names one file, so nothing else of `fonts-noto-core` changes.

What's verified here: with TinyTeX 2026 (luaotfload 3.29) on Ubuntu 24.04, `fonts-noto-core` 20201225-2 installed and 3.000 in `~/.local/share/fonts`, `luaotfload-tool --find` named the 2.001 after `--update` and after `--update --force`, and LuaLaTeX set a formula in Latin Modern Math; with the blacklist, in a folder of its own and in TinyTeX's `texmf-local` once `mktexlsr` had run, it named 3.000, and LuaLaTeX set the formula in it with no warning, through a later plain `--update` and from an empty font cache (2026-11-22). On Ubuntu 26.10's own TeX Live 2026, `--update` alone was enough, a copy in `~/.local/share/fonts`, `~/.fonts`, or `~/texmf/fonts/truetype/` being the one LuaTeX used once the list was made again (2026-11-11); the blacklist wasn't tried there. Other systems weren't tried; wherever the font is, `luaotfload-tool --find` says whether LuaTeX finds it.

## Optional: veraPDF

[veraPDF](https://verapdf.org) checks a PDF against PDF/UA and PDF/A. When it's installed, the output check runs it on every PDF a run builds, and the [audit](auditing.md) on every PDF it's given. It's Java, like the other validators, and installs from its own site. The commands download release 1.30.4's installer and veraPDF's signature of it, and check the installer three ways before it's unpacked: against its digest; `key: OK`, which says the downloaded file holds one key, whose fingerprint is the one [veraPDF's documentation](https://docs.verapdf.org/install/) gives; and `Good signature` from `gpgv`. Go on to `unzip` only if all three passed:

```bash
cd "$(mktemp -d)"
curl -L -o verapdf.zip https://software.verapdf.org/releases/1.30/verapdf-greenfield-1.30.4-installer.zip
curl -L -o verapdf.zip.asc https://software.verapdf.org/releases/1.30/verapdf-greenfield-1.30.4-installer.zip.asc
echo "04415ef3f149526a3048b9889723e81320ddf013bd891bcc7f0f297f3eadcc23  verapdf.zip" | sha256sum -c -
curl -L -o verapdf-key.asc https://software.verapdf.org/keys/KEY
[ "$(gpg --show-keys --with-colons verapdf-key.asc | grep -A1 '^pub:' | grep '^fpr:')" = "fpr:::::::::13DD102B4DD69354D12DE5A83184863278B17FE7:" ] && echo "key: OK" || echo "key: FAILED"
gpg --yes --dearmor -o verapdf-key.gpg verapdf-key.asc
gpgv --keyring ./verapdf-key.gpg verapdf.zip.asc verapdf.zip
unzip verapdf.zip -d verapdf
java -DINSTALL_PATH="$HOME/tools/verapdf" -jar verapdf/verapdf-greenfield-1.30.4/verapdf-izpack-installer-1.30.4.jar -options-system
export VERAPDF="$HOME/tools/verapdf/verapdf"    # and add this line to ~/.bashrc
"$VERAPDF" --version
```

The run finds it through `VERAPDF` or as `verapdf` on the path. veraPDF chooses its profiles from what the file claims: for a PDF claiming PDF/UA-2 and PDF/A-4f, veraPDF 1.30 applies PDF/UA-2 with Tagged PDF, PDF/A-4f, and both WTPDF 1.0 profiles.

**Upgrading.** Run the same commands with the new release's version in the two addresses and in the installer's path. The [releases folder](https://software.verapdf.org/releases/) has each release's installer and its signature, in a folder per minor version (`1.30/verapdf-greenfield-1.30.4-installer.zip`). The digest above is 1.30.4's alone, so leave the `sha256sum` line out for another release; the signature is the check that remains. The installer, given the folder it installed into, replaces the old version there, keeping veraPDF's settings (its `config` folder); `VERAPDF` needn't change, since the path is the same. The installer also empties `bin` as it goes, files it didn't put there included, so nothing of your own belongs in it.

## Optional: veraPDF's WCAG modules

veraPDF has profiles for the parts of [WCAG 2.2](https://www.w3.org/TR/WCAG22/) a program can check in a PDF, but its release can't check their own rules. They need two more of veraPDF's modules, `wcag-validation` and `wcag-algorithms`, and the libraries those use, and veraPDF looks for the modules when it's given such a profile and quietly does without them ([`GFCosDocument`](https://github.com/veraPDF/veraPDF-validation/blob/v1.30.3/validation-model/src/main/java/org/verapdf/gf/model/impl/cos/GFCosDocument.java#L451-L470)): it checks the PDF/UA rules in the profile and passes the rest without checking them. There's nothing to build, though. veraPDF publishes the modules on Maven Central, as it does its other parts, and its launcher loads whatever `CLASSPATH_PREFIX` names ahead of its own jar, so veraPDF's installation stays as it is. With them, `--wcag` adds the profile's checks to the output check and the audit; [Checking the output](checking.md#verapdfs-wcag-22-checks) says what they check, how they're reported, and why what they find is information, not a verdict.

The jars below are for veraPDF 1.30.4, the version on the first line of `"$VERAPDF" --version`. If it names an earlier one, upgrade veraPDF first, which the commands [above](#optional-verapdf) do when they're run again. The jars go in a folder of their own, with the two machine profiles, one for PDF 2.0, which a PDF/UA-2 build is, and one for PDF 1.x, which a PDF/UA-1 build is; about 5.7 MB in all:

```bash
mkdir -p ~/tools/verapdf-wcag && cd ~/tools/verapdf-wcag
for jar in \
    org/verapdf/wcag-validation/1.30.4/wcag-validation-1.30.4.jar \
    org/verapdf/wcag-algorithms/1.30.3/wcag-algorithms-1.30.3.jar \
    org/apache/pdfbox/pdfbox/3.0.4/pdfbox-3.0.4.jar \
    org/apache/pdfbox/pdfbox-io/3.0.4/pdfbox-io-3.0.4.jar \
    org/apache/pdfbox/fontbox/3.0.4/fontbox-3.0.4.jar \
    org/apache/pdfbox/jbig2-imageio/3.0.3/jbig2-imageio-3.0.3.jar \
    commons-logging/commons-logging/1.3.4/commons-logging-1.3.4.jar \
    com/github/jai-imageio/jai-imageio-core/1.4.0/jai-imageio-core-1.4.0.jar \
    com/github/jai-imageio/jai-imageio-jpeg2000/1.3.0/jai-imageio-jpeg2000-1.3.0.jar
do
    curl -fsSLO "https://repo1.maven.org/maven2/$jar" || echo "Not downloaded: $jar"
done
for profile in WCAG-2-2-Machine-PDF20.xml WCAG-2-2-Machine.xml; do
    curl -fsSLO "https://raw.githubusercontent.com/veraPDF/veraPDF-validation-profiles/8be0c882c7915978482eb4beb0b49c113a30d6d6/PDF_UA/$profile" \
        || echo "Not downloaded: $profile"
done
sha256sum -c - <<'EOF'
3df85668b2479b6bb4c0337fc4fc3f936840c64e992e9cf3b2b2e4f50f27458e  wcag-validation-1.30.4.jar
dbc0b4e41b22570a747cee8977a6f75ee2945034910308d93bd30e576c6d00c8  wcag-algorithms-1.30.3.jar
09a0ff27d6f84a1dc40060cb0a01decf2ad4ef91c36bc91b9836c254be8aae45  pdfbox-3.0.4.jar
7a9d4746f2e13a1e22f4efe47fbaf999763caea41748535af93a01eedc50f554  pdfbox-io-3.0.4.jar
2deec6232f5d6d3b31276592d31680ae9722af57d24cb0f76da70e2ba0e99e12  fontbox-3.0.4.jar
c80110fda57128563d3d0656bff78da8bf35a934cf54edfa10e8b76fc6389929  jbig2-imageio-3.0.3.jar
bc2dfe32f1ef06509e6a065144c1adf7b420eabf11a87f30bd127f8faa332016  commons-logging-1.3.4.jar
8ad3c68e9efffb10ac87ff8bc589adf64b04a729c5194c079efd0643607fd72a  jai-imageio-core-1.4.0.jar
d7e1bc92ff198db14469826f1328802da0ef34e3d301fdb74eeb57bcf183e0f3  jai-imageio-jpeg2000-1.3.0.jar
c42653ab2eb8717b3c76289917985ec18ecfa650266bf1cf2974b65e873a9bfa  WCAG-2-2-Machine-PDF20.xml
7535aad8c6dac35b647cd2cccce4c6660de62cc0ff30c6fcc3e386b5a9492e3f  WCAG-2-2-Machine.xml
EOF
```

`sha256sum` should print `OK` for each of the nine jars and the two profiles; delete any file it reports as `FAILED` or missing, and download it again. The profiles are taken at one commit of veraPDF's profiles repository, the head of its branch for 1.30 on 2026-11-19, since the branch itself changes. PDFBox reads the file again and draws each page with text on it, for the contrast check ([`ContrastRatioConsumer`](https://github.com/veraPDF/veraPDF-wcag-algs/blob/v1.30.3/src/main/java/org/verapdf/wcag/algorithms/semanticalgorithms/consumers/ContrastRatioConsumer.java)), and the image libraries let it read JPEG 2000 and JBIG2 pictures. On _Introduction to Sociology 3e_'s PDF, 953 pages and 51 MB, `check-output.py --wcag` took 2 minutes 53 seconds in all, veraPDF's usual checks included (measured on Windows, under WSL). Then tell the run where they are, with this line in `~/.bashrc`, as for the [validators](#optional-the-full-validators):

```bash
export VERAPDF_WCAG="$HOME/tools/verapdf-wcag"
```

In a new terminal, `check-output.py --wcag` with nothing to check runs veraPDF with the modules on a one-page PDF of its own, made to fail one of the profile's rules, 1.3.1-1, five or more of one character in a row, and says whether they loaded:

```bash
python3 $T/bin/check-output.py --wcag
```

```
Output check: 0 page(s), nothing found.
  veraPDF 1.30.4 loaded its WCAG modules from /home/you/tools/verapdf-wcag (wcag-validation 1.30.4, wcag-algorithms 1.30.3), so its WCAG 2.2 machine checks run on PDF 2.0 and PDF 1.x files alike; veraPDF's WCAG checks are experimental and may be wrong.
```

If they didn't, a warning says what it found: no folder, a module's jar or a profile missing from it, or modules veraPDF didn't load, which veraPDF itself never says. With one profile of the two, the line says the checks run on a PDF 2.0 file and not a PDF 1.x file, or the other way round, and a warning names the profile missing; the loop above downloads it.

Another veraPDF needs other jars, since `wcag-validation` must be veraPDF's own version: for veraPDF 1._x_._y_, `wcag-validation` 1._x_._y_ and the newest `wcag-algorithms` whose version starts 1._x_ ([its versions](https://repo1.maven.org/maven2/org/verapdf/wcag-algorithms/)), which isn't always 1._x_._y_ (for 1.30.4 it's 1.30.3, which its POM's range `[1.30.0,1.31.0)` takes), the rest at the versions in `wcag-algorithms`'s POM file and PDFBox's, and the profiles from the profiles repository's branch for that release (`rel/1.30` for 1.30). Nothing more. veraPDF's own jar has what else the modules use (its parser and validation model, and Jackson), and the POM files' other entries, test tools and a coverage plugin, aren't needed at all; a second copy of veraPDF's own, which a tool that gathers a module's dependencies would add (Maven's `dependency:copy-dependencies`, say), would be loaded ahead of it. Empty the folder before filling it with another version's jars: Java loads one of two copies of a class, and [which one it doesn't specify](https://docs.oracle.com/javase/8/docs/technotes/tools/unix/classpath.html), so `--wcag` warns of a module there twice.

To run the profile by hand, as `--wcag` does:

```bash
W=~/tools/verapdf-wcag
CLASSPATH_PREFIX="$W/*" "$VERAPDF" --loglevel 0 -p $W/WCAG-2-2-Machine-PDF20.xml --format text -v book.pdf
```

The text names each rule that failed; `--format xml` gives each failed check as well, with its page, counted from 0, and the rectangles it covers, though only a rule's first 100 unless `--maxfailuresdisplayed` asks for more (`--wcag` asks for 10,000). The `/*` is what has Java load every jar in the folder: without it, veraPDF quietly passes the profile's own rules. `--loglevel 0` turns veraPDF's log off. The modules otherwise write `SEVERE: Undefined property /Artifact in a content stream` for each artifact in the file, over 16,000 times for a 1,015-page book: they take the tag in an artifact's `/Artifact BMC` for the name of a property list, which `BMC` doesn't have ([`getMCID`](https://github.com/veraPDF/veraPDF-validation/blob/v1.30.3/wcag-validation/src/main/java/org/verapdf/gf/model/factory/chunks/ChunkParser.java#L936-L951)), and the file isn't at fault. veraPDF's integration branch stopped doing that in August 2026 ([f71fb2bc](https://github.com/veraPDF/veraPDF-validation/commit/f71fb2bc0b6098f3706afd9c3d7c1ed472825053)), so its next release shouldn't write the line: built here, 1.30.3's module with that change logged none for a PDF of two such artifacts, and veraPDF's findings were the same. veraPDF's launcher passes `JAVA_OPTS` to Java, so `JAVA_OPTS=-Xmx4g` before the command gives it more memory if a long book needs it.

## For a revealjs target: reveal.js

Nothing to install. A deck's reveal.js presentation loads reveal.js from a copy beside it, which the run takes from the repository's own copy of reveal.js 6.0.2, in `vendor/reveal.js`: the release the script that makes the presentations readable with a screen reader is written against and tested with. The README there says where it came from and how it's updated.

Another release of reveal.js 6, one with a fix the repository's copy doesn't have yet, say, takes its place when `REVEALJS_DIR` names its folder. That's its package from the npm registry, unpacked, which needs no Node.js (with the release you want in place of 6.0.2, and that release's digest in place of the one below, which is 6.0.2's: [Checking a download](#checking-a-download)):

```bash
mkdir -p ~/tools && cd ~/tools
curl -L -o reveal.js-6.0.2.tgz https://registry.npmjs.org/reveal.js/-/reveal.js-6.0.2.tgz
echo "2f0c20bfb02447a198a1ebe8a8c097a5437d035caa38f2820bf4ba887a3eac91  reveal.js-6.0.2.tgz" | sha256sum -c -
mkdir -p reveal.js-6.0.2
tar xzf reveal.js-6.0.2.tgz -C reveal.js-6.0.2 --strip-components=1    # gives ~/tools/reveal.js-6.0.2
```

and then this line in `~/.bashrc`, as for the validators ([above](#optional-the-full-validators)), or before a run:

```bash
export REVEALJS_DIR="$HOME/tools/reveal.js-6.0.2"
```

With `npm`, `npm install reveal.js@6` in a folder of your own does the same, `REVEALJS_DIR` then being that folder's `node_modules/reveal.js`. The run checks that it's reveal.js 6, with the files it copies, and notes a release other than the repository's, since the presentations' script relies on reveal.js's workings, which a release can change; unset, the repository's copy is used again. reveal.js is MIT-licensed, and the font its white theme embeds is under the SIL Open Font License: both licenses go with each copy.

## Optional: Playwright and its Chromium

Two things use these: `--wcag`, which checks each page, presentation, and EPUB's content document with axe-core in a browser ([Checking](checking.md#axe-cores-wcag-checks)), and the suites' checks that open a page in a browser, twelve of the decks suite's (focus moving to a slide's title, slides fitted, a narrow window's page) and the check suite's of axe-core. Without them, `--wcag` says so in a line and checks the rest, and those checks skip, saying so. axe-core itself is in the repository (`vendor/axe-core`), so there's nothing more to install for it. Together they take about 570 MB. `--wcag` needs Playwright 1.48 or later, which brought `route_web_socket`, how the check takes a page's WebSockets; with an older one, a line says so. The suites pass with Playwright 1.63.0 and 1.64.1.

Ubuntu doesn't package Playwright, and Ubuntu 24.04's Python won't take a package from pip ([above](#requirements)), so it goes in a virtual environment that sees Ubuntu's own packages too (`--system-site-packages`), and the tools and the suites run with that environment's Python:

```bash
sudo apt install python3-venv libatomic1
mkdir -p ~/.local/opt
python3 -m venv --system-site-packages ~/.local/opt/textbookimprover-venv
~/.local/opt/textbookimprover-venv/bin/pip install playwright
~/.local/opt/textbookimprover-venv/bin/python -m playwright install --with-deps --only-shell chromium
```

`--only-shell` installs only the Chromium that runs without a window, which is all `--wcag` and the suites use: about 320 MB, in `~/.cache/ms-playwright`, where Chromium in full would add 600 MB. `--with-deps` installs the libraries and fonts it needs with `apt`, which asks for your password, about 110 MB of them where none is installed yet; Playwright itself is about 130 MB (sizes measured with Playwright 1.56 and its Chromium 141). `libatomic1` is a library that Playwright's own program needs in order to start, so the `playwright install` line needs it too, and `--with-deps` doesn't install it for Chromium (read in Playwright 1.65.3: its program's list of the libraries it loads, and its lists of packages for Ubuntu 22.04, 24.04, and 26.04 and Debian 13). A minimal system, such as a container's image, lacks it; where it's already installed, `apt` says so and changes nothing. Then check the setup:

```bash
python3 $T/bin/check-output.py --wcag
```

Its first line says it's running under the environment. With nothing to check, it checks a probe page and a probe presentation of axe-core's own, and a line says what it found, and whether Chromium's sandbox was on and the check off the network:

```
  axe-core 4.14.1 ran its 63 rules for WCAG 2.1 AA on a probe page of its own and a probe presentation, in Playwright 1.63.0's Chromium 153, sandboxed and off the network: it found the probe's problems, the probe's script didn't run, its requests elsewhere were refused, and its refresh canceled, so pages can be checked, and presentations TextbookImprover wrote too.
```

(veraPDF's lines follow, saying whether its WCAG checks can run, [above](#optional-verapdfs-wcag-modules).) A line after it says why when either wasn't, and the check goes on without it, every page's own scripts still blocked and nothing served but its folder ([Checking](checking.md#axe-cores-wcag-checks)). The sandbox can't start for root, so run the tools as yourself; on Ubuntu 24.04, AppArmor may refuse it to a Chromium no profile of its covers, which [Chromium's notes on it](https://chromium.googlesource.com/chromium/src/+/main/docs/security/apparmor-userns-restrictions.md) describe, and the same restriction may keep the check from making the namespaces that take it off the network. Under WSL 2, as yourself, both were on, with Playwright 1.64.1's Chromium 156, as they were in a container without AppArmor; neither has been tried on Ubuntu 24.04 outside WSL, where AppArmor is on.

There's no environment to activate for TextbookImprover. Where the Python they run with has no Playwright, `convert.py`, `check-output.py`, and `audit.py` start again under the Python of `~/.local/opt/textbookimprover-venv` when given `--wcag`, and say so on one line, and `tests/run-all.sh` puts it first on the `PATH` for its run. [`textbookimprover-ansible`](https://github.com/OERforge/textbookimprover-ansible) makes its own there too. It's used only if it holds Playwright and each package TextbookImprover uses that the Python it's found from has, as one made with `--system-site-packages` does (without pikepdf, say, a run leaves a PDF's metadata in), its Python is that one's release (3.12 for 3.12), it's yours or root's and no one else can write in it, or in any file or folder of it, nor in the Python its own is a link to or a link on the way to that, nor in a folder any of them is in, up to your home folder (or to the top, for one outside it), and it neither holds what the program is given nor is in it. A folder your group can write in counts as yours alone where the group is: the one Ubuntu makes for each person, of their own name and with no one else in it. Where it has Playwright and isn't used, a line says why, naming the file or folder, the first found, from your home folder where it's in it; the lines that close it to others, and whatever else of it is open, are [below](#closing-the-environment-to-others). A link there, or a folder above it that's a link, has to be yours or root's as well as what it leads to; and where there's no Python in it, as with a link to an environment since moved, a line says that. For an environment made as `~/venv`, as this page had it through release 0.11, see [below](#upgrading-an-environment-made-as-venv).

Playwright's Chromium is asked the same before a run starts it. The folder Playwright keeps its browsers in (`~/.cache/ms-playwright`, or where `PLAYWRIGHT_BROWSERS_PATH` or `XDG_CACHE_HOME` puts it), every file and folder in it, and the folders it's in have to be yours or root's, with no one else able to write in them. Where they aren't, axe-core's checks don't run, nor Ace's where Ace is given that Chromium ([below](#optional-ace-by-daisy)), and a line says why, naming the first file or folder found so; the [same lines](#closing-the-environment-to-others) close it. What's in a folder you may not go into isn't asked, there or in the environment, since nothing you run can open it; another folder that can't be read keeps it from being used, and the line names that. `TEXTBOOKIMPROVER_BROWSERS`, set to that folder (`TEXTBOOKIMPROVER_BROWSERS=~/.cache/ms-playwright`), has a run start its Chromium all the same, as `TEXTBOOKIMPROVER_VENV` has an environment used: it's your word for that one folder, it doesn't change where Playwright looks, and set to any other folder, or to nothing, it does nothing. Neither variable is for a service that takes books from strangers, where the folders should be closed.

`TEXTBOOKIMPROVER_VENV` names an environment kept anywhere, of any release, whose missing packages a warning names, and set to nothing (`TEXTBOOKIMPROVER_VENV= bash tests/run-all.sh`) has none looked for, as a service that takes books from strangers may want. No setting of a project's names one, since it's a program that runs. A test suite run by itself runs with the Python that starts it: `~/.local/opt/textbookimprover-venv/bin/python tests/run-decks-tests.py`.

The tools run the same with the environment active (`source ~/.local/opt/textbookimprover-venv/bin/activate`), since its Python is Ubuntu's, with Playwright added. Playwright supports Ubuntu 22.04 and 24.04 and WSL ([its system requirements](https://playwright.dev/python/docs/intro#system-requirements)); on Ubuntu 22.04, `pip3 install --user playwright` and then `python3 -m playwright install --with-deps --only-shell chromium` work as well, without the environment, as pypdf does there.

When these are missing, the suites say what and how to install them, and `run-all.sh` counts what was skipped and lists why at its end: without Playwright, or with a Chromium that doesn't start, the decks suite's twelve checks in a browser skip, in one line saying how many it stands for, and so do the check suite's of axe-core, the line for `--wcag` saying why it didn't run.

### Upgrading: an environment made as `~/venv`

Through release 0.11 this page made the environment as `~/venv` and had you activate it. One there isn't looked for, or started: a book from elsewhere can come with a folder of that name, which would then be run because of where it was extracted. With `~/venv` active, as before, the tools and the suites run as they did, since the Python they're run with has Playwright. To have it found without activating it, make the environment anew with [this section's lines](#optional-playwright-and-its-chromium), and install in it whatever else you'd put in `~/venv` (bagit-python and rocrate-validator, [above](#requirements)); `~/venv` can then go. Or, as a workaround that installs nothing again, keep `~/venv` and link it at the new place, once:

```bash
mkdir -p ~/.local/opt
ln -s ~/venv ~/.local/opt/textbookimprover-venv
```

A run that would have looked for the environment, and finds a `~/venv` and nothing at the new place, says both ways. Moving `~/venv` there with `mv` isn't a third: its `pip` and `activate` go on naming the old folder.

### Closing the environment to others

A run uses the environment only where no one but you and root can write in it, in any file or folder of it, or in a folder it's in ([above](#optional-playwright-and-its-chromium)). On Ubuntu as it comes there's nothing to do: your group is yours alone, and what it can write counts as yours. Where your group is one others are in and your umask lets it write (`umask` prints `0002`), everything `mkdir`, `python3 -m venv`, and `pip` make is open to that group, and a run's line names the first of it that it finds. These close all of it, the folders the environment is in and every file and folder of its own, whether it was made at the place or is linked there from `~/venv`, and the same for the folder Playwright keeps Chromium in:

```bash
umask 022
chmod go-w ~ ~/.local ~/.local/opt ~/.cache
chmod -R go-w ~/.local/opt/textbookimprover-venv/ ~/.cache/ms-playwright/
```

The two `chmod` lines take away only others' leave to write: yours stays, and so does everyone's to read and run. The slash that ends each folder of the last has `chmod` go into it where it's a link, as the environment's place may be. Where `PLAYWRIGHT_BROWSERS_PATH` or `XDG_CACHE_HOME` puts Playwright's browsers elsewhere, give that folder, and the one it's in, in place of `~/.cache/ms-playwright` and `~/.cache`. `umask 022` is for what comes after, in that terminal: without it, what `pip` installs into the environment later is open again, and so is a folder Python makes there for a module it compiles, and the two `chmod` lines close them again, as they do a Chromium installed later if a run's line names it. Playwright itself writes a file beside a browser the first time one is started: a run, and the suites, start it so that the file is closed to others whatever your umask, and one written by a browser you start with Playwright yourself, in a terminal without `umask 022`, is closed by the same two lines. A file or folder in the environment that's someone else's, not yours or root's, isn't mended by any of them: make the environment anew. For a Chromium that's someone else's, install one of your own, in a folder `PLAYWRIGHT_BROWSERS_PATH` names where the cache's isn't yours either, or give your word for theirs with `TEXTBOOKIMPROVER_BROWSERS` ([above](#optional-playwright-and-its-chromium)).

The umask that opened the environment opens whatever else you make, your copy of TextbookImprover among it, which a run doesn't ask about: `chmod -R go-w $T` closes that, and `umask 022` as a line of `~/.bashrc` has every terminal you open from then on make things closed.

## Optional: Ace by DAISY

With `--wcag`, the output check and the audit run DAISY's [Ace](https://daisy.github.io/ace/) on each EPUB too when it's installed ([Checking](checking.md#daisys-ace)). Set up as below, Ace checks in the headless Chromium that Playwright installs for `--wcag` ([above](#optional-playwright-and-its-chromium)), so install that first. Ace runs in a sandbox made with bubblewrap ([Requirements](#requirements)), and without one isn't run ([Checking](checking.md#daisys-ace)). Ace is a Node.js program, and Ace 1.4.6 needs Node 20 or later, where Ubuntu 24.04 packages Node 18.19 ([`nodejs`](https://packages.ubuntu.com/noble/nodejs)). It asks for npm 10 or later too, and the `npm` package of Ubuntu 26.04 and of Debian 13 is 9.2.0 (measured 2026-11-20), so Node and npm come from nvm on those as well, whatever Node the system packages. So there are three steps: a later Node, from nvm; Ace, from npm; and a line in `~/.bashrc` that gives Ace Playwright's Chromium. None of them needs `sudo`.

**Node, from nvm.** [nvm](https://github.com/nvm-sh/nvm) keeps Node in your home folder, where `npm install -g` can write without `sudo`, and it's what Microsoft's [guide to Node.js on WSL](https://learn.microsoft.com/en-us/windows/dev-environment/javascript/nodejs-on-wsl) recommends. Its installer is a script, which [its README](https://github.com/nvm-sh/nvm#install-script) pipes from `curl` into `bash`. The commands below download release v0.41.0's script to a file instead, check the file, and run it only if the check passes. The check covers the script alone, not what the script and nvm then download. nvm publishes no checksum for the script, so for a later release than v0.41.0 the digest below doesn't apply, and the script is yours to read before it's run:

```bash
D=$(mktemp -d)
curl -L -o "$D/nvm-install.sh" https://raw.githubusercontent.com/nvm-sh/nvm/v0.41.0/install.sh
echo "045932fe05f0d4247c946f2ec0ec4026dbfd8ce88a5f67ea28d8ea833227f48b  $D/nvm-install.sh" | sha256sum -c - && bash "$D/nvm-install.sh"
```

That puts nvm in `~/.nvm` and adds the lines that load it to `~/.bashrc`. Open a new terminal (or run `source ~/.bashrc` in this one); `command -v nvm` then says `nvm`. Install Node's current long-term-support release, Node 26 since October 2026, and check it:

```bash
nvm install --lts
node --version
```

The first Node nvm installs becomes its default, the one each new terminal has; `node --version` says which, and Ace needs `v20` or later.

**Ace, from npm.** A package from npm can have an install script, which npm runs as you while it installs the package. Of the packages Ace 1.4.6 installs, two have one, Puppeteer and Electron, and each script downloads a browser. Ace is to use Playwright's Chromium instead, so `--ignore-scripts` installs Ace with no package's install script run:

```bash
npm install -g --ignore-scripts @daisy/ace
```

It takes about 110 MB and installs four commands. The one to use is `ace-puppeteer`, which checks in Chromium without a window; `ace` itself runs Electron, which wants a display. npm's warnings of deprecated packages Ace uses, and its notice of a newer npm, don't matter here. This page's command was `ELECTRON_SKIP_BINARY_DOWNLOAD=1 PUPPETEER_SKIP_DOWNLOAD=1 npm install -g @daisy/ace` before, which runs the two scripts and has each skip its download. The two commands install the same files (compared file by file with npm 10.9.9 and 11.21.3 on 2026-12-10), so an Ace installed that way needs nothing done. With the variables, npm 11.21 ends with a warning that the two scripts aren't covered by `allowScripts`, without which npm 12 won't run them; with `--ignore-scripts` it doesn't.

If the command stops with `EACCES` on `/usr/local/lib/node_modules`, usually after warnings of `EBADENGINE` that name npm 9, the `npm` that ran is the system's and not nvm's: `command -v npm` names `/usr/bin/npm`. Don't run it again with `sudo`, as npm's message suggests, which would install Ace as root with the system's Node and npm, older than Ace asks for. Put nvm's first in that terminal instead: where `command -v nvm` says nothing, nvm isn't loaded there, and `source ~/.bashrc` loads it, its default Node first; where nvm is loaded, `nvm use --lts` puts its Node and npm first. Then run the command again.

**Ace given Playwright's Chromium.** Add this line to `~/.bashrc`, as the validators' lines go in ([above](#optional-the-full-validators)):

```bash
export PUPPETEER_EXECUTABLE_PATH="$(ls -dv ~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell 2>/dev/null | tail -1)"
```

What's in `$(...)` runs as each terminal opens, naming the newest headless Chromium Playwright has installed, so Ace follows Playwright when it's upgraded. A run that doesn't start that Chromium, someone else being able to change it ([above](#closing-the-environment-to-others)), doesn't run Ace with it either, and says so.

**Checking it.** Open a new terminal and run:

```bash
command -v node npm ace-puppeteer
ace-puppeteer --version
echo "$PUPPETEER_EXECUTABLE_PATH"
python3 $T/bin/check-output.py --wcag
```

The first names three files under `~/.nvm/versions/node/`. Under WSL, the folders of the Windows path come after Linux's on the path, so a Node installed on the Windows side can have its `npm` found there, under `/mnt/c`, wherever nvm's isn't loaded. The second says `1.4.6`, and the third names a `chrome-headless-shell` under `~/.cache/ms-playwright`, where an empty line means Playwright's headless Chromium isn't installed (its `playwright install` line [above](#optional-playwright-and-its-chromium) installs it). The check's Ace line comes after axe-core's, saying Ace found what its probe EPUB lacks, so EPUBs can be checked:

```
  Ace by DAISY 1.4.6 checked a probe EPUB of its own and found what it lacks (metadata-accessmode), so EPUBs can be checked: what it finds is a note, never a failure.
```

Name an EPUB, and Ace checks it too, its findings after axe-core's, each `ace:` and Ace's rule; an audit's cache keeps them for its next run while the EPUB is unchanged:

```bash
python3 $T/bin/check-output.py --wcag --epub book.epub
python3 $T/bin/audit.py --wcag book.epub
```

Ace belongs to the Node it was installed with: a Node nvm installs later has no Ace until the `npm install -g` line runs with it. The run finds `ace-puppeteer` on the path; `ACE` names another command, or Ace's `bin/ace.js`, which runs with `node`. Ace 1.4.6 ran so under WSL 2 on _Principles of Marketing_'s EPUB, and with Node 26.13.0 and 22.23.4 and Playwright 1.63's headless Chromium in an Ubuntu 24.04 container, installed each time with the two variables. Installed with `--ignore-scripts`, by npm 11.21.3 with Node 26.15.0, it checked its probe EPUB in its sandbox, in Playwright 1.63.0's headless Chromium (2026-12-10).

## Optional: manual pages

Each program has a manual page, whose source is a Markdown file in [`man/`](../man/), readable there as it is. To read the pages with `man`, build them with Pandoc into a folder `man` searches:

```bash
python3 $T/util/man-pages.py --build ~/.local/share/man
man textbookimprover            # the overview, which lists every page
man textbookimprover-convert    # convert.py's
```

`--build` writes `man1/` and `man7/` under the folder it's given, replacing the pages an earlier build wrote there. On Debian and Ubuntu, `man` searches `~/.local/share/man` when `~/.local/bin` is on the path; `man -M FOLDER textbookimprover` reads from any folder. Build them again after updating TextbookImprover, since a page describes the options of the version it was built from. A link in a page to the documentation points to GitHub; `--docs-url file://$T/` points it to the clone.

## Checking the whole setup

From the directory you cloned into:

```bash
bash tests/run-all.sh
```

Twenty-three suites run, side by side, and two checks, that the settings pages and the manual pages' sources are current. Each prints a letter a check under its name, `P` for one that passed, `S` for one skipped, and `F` for one that failed, and then its count, as `60 passed, 0 failed, 0 skipped` (`--verbose` prints a line for every check). A check that needs something not installed prints `skip` with the reason and what to install, a validator whose jar isn't set, say, or the checks that open a page in a browser, without the optional Playwright, and `run-all.sh` lists every skip at its end, so a pass without Java means the pipeline is sound and the validators are simply absent.

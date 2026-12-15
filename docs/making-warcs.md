# Making a WARC of a book's website

A WARC holds every URL a crawl fetched with the bytes the server sent, before any script ran. It's the best thing to give [`unpack-site.py`](site-input.md): the links are the site's own, nothing was renamed, and math written for MathJax is still TeX. A browser's "Save page as" keeps the page as it stood after its scripts ran, and an `.mhtml` save keeps no scripts at all, so a page's equations can be lost.

Look for the book's source first. A book built from Markdown, AsciiDoc, or LaTeX in a public repository converts better from that than from any copy of its website.

Two ways to make one follow. Use wget unless the site builds its pages with JavaScript: a crawler that runs a browser is slower, needs Docker, and records the same bytes for a static site.

## wget

wget fetches pages the way a script does, without running the page's JavaScript, and writes a WARC as it goes. It's on most Linux systems and in WSL's Ubuntu.

```bash
wget --version | head -1        # anything from 1.14 writes WARCs
sudo apt install wget           # if that said "command not found"
```

The two commands below are examples: they're the ones used for the two books these instructions were tested on. For another book, change the URL, the working directory, and the WARC's name. What matters is where the crawl starts, since `--no-parent` keeps it inside the directory of its starting URL: start at the directory that holds the book, its home page or, for a site that keeps several editions, the edition's own contents page.

Make a working directory, then crawl. For *CS 168*:

```bash
mkdir -p ~/warcs/cs168 && cd ~/warcs/cs168
wget --recursive --level=inf --no-parent --page-requisites \
     --wait=0.5 --random-wait --no-verbose \
     --warc-file=cs168 \
     https://textbook.cs168.io/
```

For *A Data-Centric Introduction to Computing*, start at the edition's contents page, so `--no-parent` keeps the crawl inside that edition's directory:

```bash
mkdir -p ~/warcs/dcic && cd ~/warcs/dcic
wget --recursive --level=inf --no-parent --page-requisites \
     --wait=0.5 --random-wait --no-verbose \
     --warc-file=dcic \
     https://dcic-world.org/2025-08-27/index.html
```

What the options do:

- `--recursive --level=inf` follows links to every page it can reach, and `--no-parent` stops it climbing above the directory it started in.
- `--page-requisites` fetches what each page needs to show itself: images and stylesheets.
- `--wait=0.5 --random-wait` pauses between requests, which is the polite way to crawl someone else's site.
- `--warc-file=cs168` writes `cs168.warc.gz` beside the copy of the site wget also writes (in a directory named for the host). The copy can be deleted afterwards; the WARC is what counts.

Don't use `--mirror`. It turns on timestamping, which wget can't combine with a WARC, and it says so and turns it off again.

wget stays on the host it started on. `--page-requisites` fetches what a page needs from that host and records a reference to anything elsewhere without fetching it. A browser's save fetches everything a page shows, wherever it lives, which is why the two can differ. *CS 168*'s front page shows the Creative Commons license badge from `i.creativecommons.org`, so its save has the badge and its crawl doesn't. `unpack-site.py` reports such a file as `resource-not-held`; the book's HTML then points at the badge online, and its EPUB, which can't hold an image from another server, links to it by its alt text instead. To fetch images from another host as well, let wget leave the starting host and name the hosts it may go to:

```bash
wget --recursive --level=inf --no-parent --page-requisites \
     --span-hosts --domains=textbook.cs168.io,i.creativecommons.org \
     --wait=0.5 --random-wait --no-verbose \
     --warc-file=cs168 \
     https://textbook.cs168.io/
```

List only the hosts that serve the book's own files: `--span-hosts` applies to the links wget follows as well as to what pages show, and `--domains` is what keeps it from wandering. Run against *CS 168*, it held the badge and changed nothing else: the same 62 pages, 61 of them byte-identical to the first crawl's once unpacked, and the front page differing only in the badge's address, now local.

wget obeys the site's `robots.txt`. If the crawl stops after the first page and the site's rules forbid crawlers, ask the site's owners before adding `-e robots=off`.

If wget stops at once with `ERROR 403: Forbidden`, the site is refusing it: some sites, or the services in front of them, turn away anything that doesn't identify itself as a browser. wget could claim to be one (`--user-agent`), but that's getting around a choice the site's owners made, as ignoring `robots.txt` is. What to try instead, in order:

- **The publisher's own exports.** A platform like Pressbooks offers EPUB and PDF, and often XHTML or HTMLBook, in a book's "Download this book" menu. An EPUB goes to [`unpack-epub.py`](epub-input.md) and is usually the cleaner source anyway.
- **A capture in a real browser**, with ArchiveWeb.page ([below](#archivewebpage-recording-as-you-read)) or Browsertrix Crawler. A site that serves its readers serves these too.
- **The site's owners**, for a copy or for permission to crawl.

Two sites these instructions were tested against refused wget this way. For the Pressbooks one, its EPUB was the source used; for the OER Commons one, whose EPUB had no images, ArchiveWeb.page was.

To see what the crawl got:

```bash
ls -lh *.warc.gz
zcat cs168.warc.gz | grep -c '^WARC-Type: response'
```

## ArchiveWeb.page, recording as you read

[ArchiveWeb.page](https://github.com/webrecorder/archiveweb.page) is a browser extension from Webrecorder, the makers of Browsertrix. While it's recording, it keeps every request the browser makes and every response it gets, and it saves them as a WACZ. It's the tool for a site that refuses wget, one that builds its pages with JavaScript, or one that shows its content only to someone signed in, because what it records is exactly what a reader's browser receives.

It runs in Chrome and in browsers built on Chrome's engine (Edge, Brave). Install it from the Chrome Web Store (search for ArchiveWeb.page, published by Webrecorder) and pin it to the toolbar so its icon is at hand. It needs nothing else: no Docker, no command line.

**Before you record, turn off the extension's "Archive cookies" setting and open a private window.** An archive keeps the cookies the browser sends, and a browser that's signed in somewhere sends its sign-in with them, to that site and to the services and trackers a book's pages load. So an archive recorded in the browser you use every day can let whoever has it into your accounts until you sign out of them. [Signing in while recording](#signing-in-while-recording) says how to keep them out.

1. **Open the book's first page** in that window. Sign in only if the site shows the book to no one who isn't signed in, and then as [Signing in while recording](#signing-in-while-recording) says.
2. **Start recording** from the extension's icon. It records the tab you're in, into an archive that it names "My Archiving Session" unless you give it another name.
3. **Visit every page of the book.** Follow the book's own menu page by page rather than jumping around, and let each page finish loading. Scroll to the bottom of a long page, since many sites fetch an image only when it comes into view. Videos don't need to be played: a frame keeps pointing at the video wherever it lives, so the player isn't needed in the archive.
4. **Stop recording**, then open the extension's list of archives, select the one you recorded, and download it as a WACZ.
5. **Unpack it** as you would a WARC (next section), and read `unpack-report.csv`. The `order` row says how many of the book's pages the menu reached, and a `resource-not-held` row names anything a page showed that the archive doesn't hold. Record a page again, in a new session, to fill a gap.

A site that fetches its sections into one page by script, as OER Commons does, is still one page per section after unpacking: the unpacker takes each section's HTML from the data the page fetched. *Business Communication* on OER Commons came out as its 16 chapters and its title page, with 213 of the pages' 214 images held. The one missing, the title page's cover, has no response in the archive at all, and was missing when the site was viewed as well. Its publisher's EPUB had none of the images: 121 of its "images" are a web server's refusal.

A LibreTexts book ([LibreTexts](site-input.md#libretexts)) asks for two things more. An exercise's answer is hidden until it's opened, and the browser fetches its images only then, so open each Answer before moving on: of the 538 images *Instrumental Analysis*'s pages show, the five missing from its first recording were all in answers left closed. And three pages are drawn by script from data the browser fetches, Table of Contents, Index, and Detailed Licensing: visit each and let it finish drawing, since the unpacker makes the Index and Detailed Licensing from that data.

### Signing in while recording

A request carries the cookies the browser holds for the site it's sent to, and a signed-in browser's cookies are its sign-in: whoever has them is signed in as you, with no password, until the sign-in expires or you sign out. ArchiveWeb.page keeps them twice unless you turn that off, in each request and in a header it adds to the response so that replay can send them again. One course recorded with ArchiveWeb.page 0.17.1 in an everyday browser, from a learning management system, held three accounts' sign-ins this way. The Google account's went to every Google service the course's pages showed (documents, forms, YouTube videos). A Facebook account's went to the Facebook tracking script the course's site loaded, though the course has nothing to do with Facebook. And the site's own sign-in was there both as a cookie and in the body of the response that signed in, which held its access and refresh tokens. A browser sends a site only that site's own cookies, so an archive holds the sign-ins of the sites its pages called, not of every site you're signed in to. But a page calls more of them than it shows.

To record without giving those away:

- **Turn off "Archive cookies"** before you record. It's in the extension's settings, which open from its list of archives, among the privacy settings, and it's on until you turn it off. With it off, the extension takes the cookies out of each request it records and adds none to the response (as its source reads in versions 0.17.1 to 0.17.3). Leave "Archive local storage" off, as it is unless you've turned it on, since local storage is often where a site keeps its sign-in. `unpack-site.py` reads neither.
- **Record in a private window**: an Incognito window in Chrome, an InPrivate window in Edge, a private window in Brave. It starts signed in to nothing, so the services a page embeds and the trackers it loads get no account of yours, and the cookies of your earlier visits stay out too. An extension doesn't run in a private window until you allow it: on the extension's details page, in the browser's list of extensions, turn on "Allow in Incognito" (in Edge, "Allow in InPrivate"). Download the archive before you close the window. These instructions weren't tested in a private window. If the extension won't record in one, a browser profile kept for archiving does the same job: a second profile, with ArchiveWeb.page installed and signed in to nothing, the browser's own sign-in included.
- **Sign in only to the book's own site, and only if it shows the book to no one else.** Use an account made for archiving, if the site allows one, rather than one you use for anything else.
- **Sign out when you've finished, before closing the window.** Signing out ends the sign-in on the site's side, so the cookies and tokens the archive holds stop working; closing the window only throws away the browser's copy. A site's access token may keep working until it expires; the course's above was issued for 20 minutes.

Keep an archive recorded while signed in to yourself, even so. What the site sent back is in it, whatever the settings: the response that signed you in holds the tokens it issued, and the pages may show your name, your email address, or other people's posts. `unpack-site.py` gives the project's `upstream/` a copy of the archive without the requests the browser sent, the cookies the responses set or carried, and the records that hold a token, but the pages as the site sent them, with whatever they show of you, and a session's id a page's own script repeats, which it counts and, with `--blank-cookies`, overwrites. It says when an archive holds cookies, an authorization header, or a token, with how many and for which hosts, but never their values ([What a browser's archive holds](site-input.md#what-a-browsers-archive-holds)). An archive you put in a project's `upstream/` yourself is left as it is, and a project archive packed with `--with-upstream` holds it ([Project archives](archives.md)).

If you've already recorded in your everyday browser, sign out of each account it was signed in to, on each site; that ends those sign-ins, and the copies in the archive with them.

### What an archive records about you

A browser's archive records what the browser sent as well as what it received, so a WACZ is worth a look before it's shared. In the two that ArchiveWeb.page 0.17.1 wrote of *Instrumental Analysis*, no IP address was recorded, neither in a record's headers nor in any response, and the site saw an anonymous reader. But every request's headers are there, with the browser's user agent, its client hints, and its `Accept-Language`; every cookie the browser sent is there twice, in the request and in a header ArchiveWeb.page adds to the response, Google Analytics' client ID among them, with the time of an earlier visit in it; the analytics beacons are recorded whole, screen and window sizes included; and the archive is signed with a key ArchiveWeb.page keeps for the installation, so two archives from one browser can be told to be from one browser. Turning off "Archive cookies" leaves every cookie out, and a private window the earlier visits' ([Signing in while recording](#signing-in-while-recording)).

These steps say what to do rather than quoting the extension's buttons, whose wording changes between versions; the test capture was made with version 0.17.1.

## Browsertrix Crawler, for a site built by JavaScript

[Browsertrix Crawler](https://github.com/webrecorder/browsertrix-crawler) runs a real browser in a Docker container and records everything it fetched, into a WACZ: WARCs in a zip, which `unpack-site.py` reads as well. It's what to use when a page's content only appears once its scripts run.

It needs Docker. On Windows, install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) and turn on its WSL integration for your Ubuntu distribution (Settings, Resources, WSL integration). On Ubuntu itself:

```bash
sudo apt install docker.io
sudo usermod -aG docker "$USER"   # then log out and back in
docker run hello-world            # checks that Docker works
```

Then crawl, which downloads the crawler's image the first time:

```bash
mkdir -p ~/warcs/browsertrix && cd ~/warcs/browsertrix
docker run -v "$PWD/crawls:/crawls/" -it webrecorder/browsertrix-crawler \
  crawl --url https://textbook.cs168.io/ --scopeType prefix \
  --collection cs168 --generateWACZ --workers 2
```

The WACZ is written to `crawls/collections/cs168/cs168.wacz`. `--scopeType prefix` keeps the crawl to URLs that begin with the starting one; `--limit 20` stops it after twenty pages, which is a sensible first try.

The crawler's options are from its documentation, and the command wasn't run for these instructions: if one of them has been renamed, `docker run webrecorder/browsertrix-crawler crawl --help` lists the current ones.

## What a WARC gave that a save didn't

Both books were crawled with the wget commands above and compared with the browser saves of the same sites.

*A Data-Centric Introduction to Computing*: 80 pages either way, but the crawl's HTML still holds the TeX of 397 formulas that the `.mhtml` save had only as MathJax's rendering, so the EPUB has real MathML. The crawl is also smaller: 12 MB of responses against the save's 22 MB (8.7 MB against 11 MB compressed), since a save stores its own copy of an image in every page that shows it.

*CS 168*: the same 62 pages with the same names and the same order, one asset fewer (the license badge from another host, described above), and the order read from the site's real `<ul>` rather than what its scripts had built. Nine pages differ in their text, images, and formulas, because the book itself changed between the save and the crawl: a page that read "there are $p$ nodes" now reads "$D$".

## Converting it

Unpack the WARC as a new project with `unpack-site.py`, then run `convert.py` in the project's folder:

```bash
python3 $T/bin/unpack-site.py ~/warcs/cs168/cs168.warc.gz -o ~/books/cs168
cd ~/books/cs168
python3 $T/bin/convert.py
```

The unpacker writes the pages to `src/book/` with their images once each, a `project.yaml` with the site's title and the order its menus gave, and a copy of the WARC's responses in `upstream/`, which `project.yaml` names as the book's `from` ([A book saved from the web](site-input.md), [A project's folders](layout.md)). A WACZ from Browsertrix works the same way, and the file is recognized by what it holds, whatever it's called. The unpacker also takes the options a run can't guess: a generator's profile, or whole pages for an offline copy.

A run can do the unpacking instead. Put the WARC in a project's `upstream/`, name it as the book's `from` in a `project.yaml` of your own, and run `convert.py`: finding `src/book/` empty, it unpacks the archive there, then converts the pages. The archive stays in `upstream/` as you put it there, requests and all, where `unpack-site.py` would have written a copy without them ([A book that arrives as an archive](first-run.md#a-book-that-arrives-as-an-archive)). `--check-only` says what it would unpack without doing it. Your `project.yaml` is kept as it is, so the title and the order the unpacker read from the site are written to `output/reports/book/project-unpacked.yaml`, for you to copy across.

The project is the book from then on, and it's where your corrections go: `project.yaml`, the sidecars in `sidecars/book/`, a `_pt/` of finished pages in `src/book/`. Converting again reads `src/book/`, not the WARC: once there are pages, they're the sources, so a correction to one is never overwritten, and each run says how many files differ from what was unpacked (`convert.py --src-status` lists them). Keep the WARC as the record of what was fetched and when. To start from a newer crawl, unpack it as a new project and copy your `project.yaml` and `sidecars/` across; `table-headers.csv` and `image-alt.csv` are keyed on a table's content and an image's path, so their rows still apply wherever those are unchanged.

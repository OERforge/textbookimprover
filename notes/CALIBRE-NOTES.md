# Calibre notes

What Calibre does with a plug-in, a book's formats, and the programs it starts, and what `wsl.exe` does on the way from Calibre on Windows to TextbookImprover in WSL. Read in Calibre's source at 9.21.0 and in [WSL's](https://github.com/microsoft/WSL) at `0629695` (2026-12-24) unless an entry says otherwise, and measured in Calibre 9.21 on Linux, under a display of its own (2026-12-29).

## Plug-ins

**A plug-in of more than one file imports its own modules as `calibre_plugins.<name>`**, the name being the one an empty file at the zip's top gives, `plugin-import-name-<name>.txt` ([Calibre's manual](https://manual.calibre-ebook.com/creating_plugins.html)). The class Calibre finds in `__init__.py` names the one that adds to the window as a string, `actual_plugin`, so that Calibre's command-line tools read the plug-in without Qt.

**A job in a thread is told to stop by an event, and what its function raises after that is a traceback of Calibre's own.** `ThreadedJob.kill` sets the event, marks the job killed, and drops the job's log at once, and the function goes on till it looks at the event. Where it then raises, `start_work` writes the exception to a log that's gone: `AttributeError: 'NoneType' object has no attribute 'exception'` on the console (measured). So the plug-in's returns. The callback is called either way, so it looks at `killed` first.

**A plug-in loaded from a zip stays as it was when it was loaded.** Calibre copies the zip into its own settings and looks no further, and its plug-in updater knows only those of its own index, so nothing tells a person that TextbookImprover has a newer one. The set-up's check does: `remediate-epub.py` says the version that's in its folder (`plug_in`), and the plug-in compares it with its own (`talk.plug_in_said`).

**What a job reports is read as markup.** The text given `proceed_question`, `error_dialog`, and `info_dialog` goes into a `QLabel` that takes HTML, and the log into a viewer that does. A title with `<img src=...>` in it is a picture there, so the plug-in escapes everything that isn't its own words (`talk.as_html`), and its own window's labels are set to plain text.

**Calibre's pop-up for a finished job can't be reached by keyboard** (`gui.proceed_question`, `gui2/proceed.py`, read at 9.21.0). It's a part of the main window, and it and each thing in it is set to take no focus (`NoFocus`), so Tab passes it by and a screen reader says nothing when it comes. The plug-in asked its question there at first, and someone trying it with NVDA on Windows couldn't get to it (Rob, 2026-12-31). It opens a window of its own now (`done.py`), on its words. Where another program is in use when a job ends, the window only shows, and has the focus once the person comes back to Calibre; over another of Calibre's windows that's modal it waits, since one opened then can be seen and not used (each tried in 9.21, under a window manager, 2026-12-31).

**Calibre's toolbar is out of Tab's way**, its buttons taking no focus (measured, 6.0 and 9.21), so an action on it alone wants a key. Alt+Shift+R is free in 6.0's and 9.21's own shortcuts (`gui.keyboard.keys_map`). The main toolbar's last button is hidden behind a mark at the right end where the window is narrower than all of them, 1,390 pixels in 9.21 with the plug-in's among them.

**A plug-in's settings are written to disk as each is set by its name**, `prefs[name] = value`, or as a `with prefs:` block ends, and never by `prefs.update(...)`, which is `dict`'s own (`XMLConfig` and `JSONConfig`, `utils/config.py`, read at 9.21.0). Settings updated so are right until Calibre is closed, and gone the next time.

**`save_original_format` writes over an `ORIGINAL_EPUB` that's there** (`db/cache.py`). Polishing a book with Calibre's own tool does that each time it's asked to keep the original. The plug-in saves one only where the book has none, since the second time around the EPUB in the library is one TextbookImprover made.

**Calibre's Convert books and Polish books read a book's `ORIGINAL_EPUB`, and not its `EPUB`, where it has both** (measured in 9.21, 2027-01-01, by the digest of the file that each one hands its job). Convert books takes the format through `db.original_fmt` (`gui2/tools.py`). Polish books drops `EPUB` from a book's list of formats where `ORIGINAL_EPUB` is there, and then writes the polished file over `EPUB`, after it asks the person to confirm (`get_supported_books` and `get_books_for_polishing`, `gui2/actions/polish.py`). So a remediated book that keeps its `ORIGINAL_EPUB` is converted from the EPUB that wasn't remediated. Calibre asks for no confirmation when it converts one.

**Calibre gives a screen reader nothing to announce when the number of running jobs changes.** The **Jobs** button at the window's bottom right is a plain widget that holds a label and a drawn spinner (`JobsButton`, `gui2/jobs.py`, read at 9.21.0), and Calibre changes the label's text and nothing else. NVDA announces nothing there (Rob, 2027-01-01). Alt+Shift+J opens the list of jobs (tried in 9.21). NVDA does announce the notification that Calibre shows for a message in its status bar, which the plug-in gives as it starts on a book (`status_bar.show_message`; Rob, 2027-01-01).

**A person took the word "copy" in the plug-in's menu and settings to mean that the library would get a second book** (2027-01-01). The menu had "Remediate a copy of the publisher's EPUB", and the finished window asked whether to put the EPUB "in the library, in place of the one there now", without saying where the old one goes. The menu and the settings now name the two kinds of remediation by whose styles the book has, and the window says what happens to the old EPUB before the person chooses (`book.replacing`).

**Calibre's Qt draws an SVG given it as a picture, in Calibre's own process** (`QImage.fromData`, which goes by the bytes; 6.0 and 9.21, measured 2026-12-30), and an SVG from a stranger's book is markup for a renderer to read with everything of the person's in reach. Given the kind to read, Qt makes nothing of any other. So the plug-in names one of four, PNG, JPEG, GIF, and WebP, by the picture's first bytes (`book.raster`), and an SVG comes to it as a PNG, drawn by `rsvg-convert` in a sandbox of its own (`Job.draw` in `bin/remediate-epub.py`).

**Calibre sets variables for its own libraries that another program would take for its own**: `LD_LIBRARY_PATH` and `OPENSSL_MODULES` in its Linux build, and others on Windows and macOS (`constants.sanitize_env_vars_in`). `calibre.gui2.sanitize_env_vars` takes them out for as long as it's held, and is there in 6.0 and 7.0 too (tried).

**The plug-in runs whole in Calibre 6.0, 7.0, and 9.21**: loaded with `calibre-customize -a`, a book remediated from the button, its questions answered, and the EPUB put in the library (measured with a script that works the window, `calibre-debug -e`).

## The EPUBs it makes

**A cover is an SVG that frames the picture**, in a page of its own, `titlepage.xhtml`, with `width="100%"` and `height="100%"`, and nothing names the picture: no `alt`, no `<title>`. `htmlrepair.svg_pictures` finds one.

**A chapter over 260 KB is cut into several files**, `<name>_split_000.html` and on, and the contents name the first alone ([PANDOC-NOTES](PANDOC-NOTES.md) has what that did to a book's order; `unpacking.place_unnamed`). It cuts where a page break comes in the styles, too, and then the pieces are often chapters, each named (`epub_output.py`, `flow_size` and `dont_split_on_page_breaks`, read at 9.21.0). A piece the contents don't name is joined to the one before it unless it begins as a chapter would (`epubsource.cut_from`). Measured on a book of three chapters cut into five files (9.21, 2026-12-31): the two cut for their length, each in the middle of a section, came back whole.

**An ISBN is one to Calibre only as `urn:isbn:`, `isbn:`, or under EPUB 2's `opf:scheme`**: it doesn't look at the type an EPUB 3 gives an identifier by a refinement, so bare digits typed ISBN-13 are no ISBN (`parse_identifier`, `ebooks/metadata/opf3.py`, read at 9.21.0). `build-epub.py` writes the URN.

## Through WSL

**After `--exec`, `wsl.exe` splits the rest of its command line as Windows' C programs do and hands Linux the pieces**, with no shell (`CommandLineToArgvW`, `WslClient.cpp`). Without it, the rest goes whole to the person's shell as `$SHELL -c`. Python's `subprocess` quotes a list of arguments by the same rules, so a list reaches Linux as it was given. Read, and then used: the plug-in finds TextbookImprover and remediates a book from Calibre 9.21 on Windows 11 (10.0.26300), through WSL 3.0.5 and Ubuntu 22.04.5 (Rob, 2026-12-31).

**`wsl.exe`'s own messages are in UTF-16 unless `WSL_UTF8` is `1`** in its environment (`WslClient.cpp`), so what it says of a distribution that isn't there reads as every other byte a NUL. The plug-in sets it, and reads both (`talk.readable`).

**Ending `wsl.exe` isn't taken to end what it started.** The plug-in ends the work by closing the program's input, which reaches the program wherever it is, and `remediate-epub.py` ends what it started itself (`frontend.attend`).

**A program's output needn't end with it, nor its input close when it's asked to** (measured, 2026-12-29). Something a shell's startup file left running in the background can hold the output open for as long as it lives. And a write to a program that has stopped reading holds the pipe, so closing the pipe from another thread waits for the write, which waits for the program. A job stopped then hung until the program ended by itself. The plug-in reads, writes, and closes each in a thread of its own, and goes by whether the program has ended (`talk.Talk`).

**An interactive shell with no terminal says so twice** (`bash: cannot set terminal process group`, `bash: no job control in this shell`) and goes on. One is started all the same, since Ubuntu's `~/.bashrc` returns at its first lines in any other, before the variables a person has added. In a session of its own, it can't reach for the terminal Calibre was started from, which would stop it.

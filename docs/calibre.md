# Remediating an EPUB from Calibre

The Calibre plug-in puts TextbookImprover behind a button in [Calibre](https://calibre-ebook.com/)'s library. It takes a book's EPUB, has TextbookImprover write in what a screen reader or a reading system needs and the book already says, asks you what only a person can answer (what a picture shows, which cells of a table are its headers), and, when you choose **Replace the EPUB**, replaces the book's EPUB in the library with the remediated one. Calibre keeps the old EPUB in the same book ([What happens to the original EPUB](#what-happens-to-the-original-epub)).

The plug-in holds none of TextbookImprover, which has to be [installed](installation.md) on the same computer: on Windows in WSL, and elsewhere as it is.

## What you get

**The publisher's EPUB with corrections written into it**, unless you ask for the other kind. The book is the publisher's own, with its styles, fonts, page numbers, and narration, and every page nobody decided anything about is the same to the byte. What's written into the pages is what you decide, and three things the book says somewhere else already: each page's language, a title for a page that has none, and the book's title as the cover's description. The package document gets the accessibility metadata that stores and libraries show, made from a count of what's in the book, where the publisher gives none. It never says that the book meets a standard, since nobody has evaluated that. [The publisher's EPUB, remediated](epub-input.md#the-publishers-epub-remediated) has the details.

**The book rebuilt**, if you choose that: its text, pictures, formulas, and notes in TextbookImprover's own markup and styles, as [the EPUB it makes of any book](epub.md). The publisher's styles, fonts, and narration are left behind. It's for a book whose own markup is past mending.

Neither one is a certificate. Whether each description is a good one, and whether the headings match the book, is for a person to judge.

## Setting it up

1. Install TextbookImprover, with Pandoc, Python, and PyYAML, as [Installation](installation.md) has it, and epubcheck if you can, which checks the book before and after. Where that page has you put `export T=...` in your shell's startup file, do: it's how the plug-in finds TextbookImprover without being told.
2. Find the plug-in's zip, `integrations/calibre/textbookimprover-calibre.zip` in TextbookImprover's folder. On Windows, copy it from the Ubuntu terminal to where Calibre can open it, with your own name in place of `you`:

   ```bash
   cp $T/integrations/calibre/textbookimprover-calibre.zip /mnt/c/Users/you/Downloads/
   ```

   The one for the newest TextbookImprover can also be [downloaded](https://github.com/OERforge/textbookimprover/raw/main/integrations/calibre/textbookimprover-calibre.zip), but the two go together, so one from TextbookImprover's own folder is the safer choice.
3. In Calibre, open **Preferences**, then **Plugins**, and **Load plugin from file**, and choose the zip. Calibre warns that a plug-in can be a security risk, as it does for any it didn't come with. Let it put the button on the main toolbar, and restart Calibre.
4. Choose **Settings…** from the arrow beside the **Remediate EPUB** button, and press **Check the set-up**. It says which version of TextbookImprover, Pandoc, and Python it found, or what's missing.

The plug-in may change between TextbookImprover's releases. After you update TextbookImprover, press **Check the set-up** again: it says when a newer plug-in is in TextbookImprover's folder, which you load as you did the first. Your settings are kept.

The plug-in needs Calibre 6.0 or later. It has been used on Windows 11 with Calibre 9.21 and Ubuntu 22.04 in WSL 3.0.5 (Rob, 2026-12-31), and tried in Calibre 6.0, 7.0, and 9.21 on Linux. **It hasn't been tried on macOS**, though it was written for it. Calibre from Flathub runs in a sandbox of its own and can't start a program outside it, so there it won't work; Calibre's own installer for Linux has no such limit.

### The settings

- **WSL distribution** (on Windows): which Linux to look in, where you have more than one.
- **TextbookImprover's folder**: the one that holds its `bin` and `lib`, named as Linux names it (`~/tools/textbookimprover`). Left empty, it's `$T`.
- **Books' projects**: where each book's project is kept, `~/epub-projects` unless you say otherwise ([below](#where-the-work-is-kept)).
- **Your name or initials**: kept beside each answer you give, with the day, in the `Reviewed` column of the book's [sidecars](sidecars.md).
- **Kind of remediation**: which of [the two kinds of EPUB](#what-you-get) the **Remediate EPUB** button makes. The menu beside the button has both.
- **When replacing an EPUB, keep the old one in the same book**: on by default. [What happens to the original EPUB](#what-happens-to-the-original-epub) describes what Calibre does with the old EPUB.
- **Take scripts and other active content out**: off by default, so a quiz or an animation that needs a script still works. An EPUB that TextbookImprover remediates with this setting off holds the scripts that the publisher put in it, and no others. Turn the setting on for a book whose source you don't know. TextbookImprover then does what `convert.py --active-content strip` does, and anything in the book that needs a script stops working.
- **Take private details out of pictures**: on, as in every format TextbookImprover writes. What a picture's, a video's, or a sound's file says of where and when it was made, by whom, and with what is taken out; the rights, the credit, and what's seen or heard stay ([Private information in files](file-metadata.md)). Turned off, each file stays as the publisher made it.
- **Convert in TextbookImprover's sandbox**: on, unless this computer can't have one. Turn it off only for books you trust ([The sandbox](layout.md#the-sandbox)).

## Using it

Select a book, or several, and press **Remediate EPUB**, or **Alt+Shift+R**. Each is one of Calibre's jobs, which you can watch, or stop, from **Jobs** at the bottom right. A long book takes a few minutes the first time.

The button is the last on Calibre's toolbar. In a window too narrow for all of them, it's behind the mark at the toolbar's right end.

When a job is done, a window says what changed, what a check found in the book before and finds now, and how much is left for you to decide. It opens in front of Calibre, or waits for you to come back to it if you're in another program. Nothing in the library has changed yet:

- **Decide what's left…** opens a window with the book's pictures, tables, and links that need a person. When you're done, the book is remediated again with your answers.
- **Replace the EPUB** replaces the book's EPUB in the library with the remediated one. The window states whether Calibre will keep the old EPUB.
- **Leave the library as it is** changes nothing in the library, and neither does closing the window. TextbookImprover keeps your answers either way.
- **View what changed** lists every file changed, every statement written in the metadata, and what the check found.

In the window, choose an entry in the list and answer beside it. **Ctrl+Enter** goes to the next one with no answer. You don't have to do them all: what you leave is left as it is in the book, and asked about the next time.

- **Pictures** that have no description, or one that says nothing of them (`IMG_2041`, a file's name), and videos and sounds that have none. Write what the picture shows a reader at that place in the book, or mark it decorative, or say that what it says now is right.
- **Tables** whose header cells the book doesn't mark. TextbookImprover makes a guess at each and says why; take it, change it, or take every guess at once. A table with no caption can be given a line that says what it shows.
- **Links** whose text is a web address, which a screen reader reads out a letter at a time. Give the words to show instead.

Remediate the same book again whenever you like: with the remediated EPUB in the library, the plug-in goes on from the original it was made from, with every answer you've given. That's also how to turn a copy into the book rebuilt, or the other way around. An EPUB you've changed since, in Calibre's editor or with **Polish books**, is a new one to the plug-in, and gets a project of its own: what you decided before is in the file already.

### What happens to the original EPUB

The remediated EPUB goes into the same book in Calibre, not into a new one. The first time you choose **Replace the EPUB** for a book:

- The remediated EPUB becomes the book's `EPUB` format. Calibre opens that format when you read the book.
- Calibre keeps the old EPUB as the book's `ORIGINAL_EPUB` format, and lists both under **Formats** in the book's details.

The next time, the plug-in replaces the `EPUB` format again and doesn't change `ORIGINAL_EPUB`. If a book has an `ORIGINAL_EPUB` before you first remediate it, because you used **Polish books**, for example, the library doesn't keep the EPUB that the plug-in replaces. The publisher's EPUB, as you first gave it to the plug-in, is also in [the book's project folder](#where-the-work-is-kept).

To go back to the old EPUB, right-click `ORIGINAL_EPUB` in the book's details and choose **Restore the ORIGINAL_EPUB format**. Calibre then deletes the remediated EPUB.

**While a book has an `ORIGINAL_EPUB`, two of Calibre's tools read that format and not the remediated EPUB** (Calibre 9.21):

- **Convert books** makes the new format, AZW3 for a Kindle, for example, from `ORIGINAL_EPUB`. The result has none of the corrections. Calibre does the same when you send the book to a device that doesn't take EPUB, because it converts the book first.
- **Polish books** polishes `ORIGINAL_EPUB` and replaces the remediated EPUB with the result. Calibre asks you to confirm this first, unless you've turned that question off.

To convert or polish the remediated EPUB, first delete the book's `ORIGINAL_EPUB` format: right-click it in the book's details, or press **E** to edit the book's metadata and remove the format there. Before you delete it, save it to disk if you want to keep a copy outside the book's project folder.

### By keyboard, and with a screen reader

Everything the plug-in does can be done without a mouse. Tab never reaches Calibre's toolbar, so the button has a key, **Alt+Shift+R**, which **Shortcuts** in Calibre's preferences changes. The settings are there too, without the toolbar: **Ctrl+P** opens the preferences, and under **Plugins**, **TextbookImprover** is one of the user interface actions, with **Customize plugin** below the list.

The window that says a book is done takes the focus when it opens, on its words, so that a screen reader reads them, and Tab goes from there to its buttons. In the window that asks what's left, Tab goes from the list to what's asked of the entry chosen, and **Ctrl+Enter** to the next that has no answer. Each thing to fill in is described by what's asked and where it is in the book.

Calibre's **Jobs** button, at the bottom right of its window, counts the jobs that are running. Calibre doesn't make a screen reader announce a change in that count, and Tab doesn't reach the button. Press **Alt+Shift+J** to open the list of jobs. When the plug-in starts on a book, Calibre shows a notification, unless you've turned off its notifications.

NVDA reads the plug-in's settings, the notification that a book has been started, and the window that says a book is done (on Windows 11, Rob, 2027-01-01). **The window that asks what's left hasn't been tried with a screen reader**, only with a program that reads what each control gives one. All the windows have been worked by keyboard alone in Calibre 6.0, 7.0, and 9.21 on Linux. If a screen reader doesn't read something, or reads it badly, [report it](https://github.com/OERforge/textbookimprover/issues).

## Where the work is kept

Each book has a project in `~/epub-projects`, a folder named after the book and the start of its EPUB's digest. It holds the original EPUB, your answers in `sidecars/book/`, the reports, and the last EPUB made. It's [an ordinary project](layout.md): open it, work on its sidecars in a spreadsheet, set a page's language in `languages.csv`, or change `conversion.yaml`, and press the button again. Delete the folder when you're done with a book. On Windows, File Explorer reaches it at `\\wsl$\Ubuntu\home\you\epub-projects`.

The plug-in sends the EPUB to TextbookImprover and gets the new one back through the program's own input and output, so neither has to read the other's folders, and nothing goes over the network. TextbookImprover converts it in its sandbox, since a book may be anyone's ([The sandbox](layout.md#the-sandbox)), and draws the book's SVG pictures for the window in one too, so that Calibre reads none of them; without bubblewrap and `rsvg-convert`, the window says that such a picture can't be shown. A book a store has locked with DRM can't be read, and is refused.

## When something's wrong

| What Calibre says | What to do |
|---|---|
| The shell has no `T` | Give TextbookImprover's folder in the settings, or set `T` in `~/.bashrc` (`~/.zshrc` on macOS) as [Installation](installation.md) has it. |
| There's no `bin/remediate-epub.py` in the folder | The folder isn't TextbookImprover's, or holds a version older than the plug-in. |
| PyYAML isn't installed, or Pandoc isn't on the path | The plug-in runs TextbookImprover with what a new terminal has. An environment you activate by hand isn't active there, so install what's missing for the `python3` it names, as [Installation](installation.md#requirements) has it. |
| TextbookImprover wasn't there after 90 seconds | Something in your shell's startup files is waiting for an answer. Open a terminal and see what it asks. |
| There's no sandbox | Install bubblewrap ([The sandbox](installation.md#requirements)), or turn the sandbox off for a book you trust. |
| Another run is going in this project | The same book is being converted somewhere else. Wait for that to end. |
| Media references could not be resolved | A page shows a picture the EPUB hasn't got, so the book can't be rebuilt. Ask for the copy, which is given back without it, or put the picture in with Calibre's editor. |
| Files aren't what their names say | A picture in the EPUB is empty, or is a web page or something else under a picture's name, and nothing opens it. Take it out, or put the right one in, with Calibre's editor. |

Anything else is in the job's own details, and the job can be run by hand, with the same result, by [`remediate-epub.py`](epub-input.md#in-one-step).

## A front end of your own

The plug-in talks with `bin/remediate-epub.py --front-end`, and another program can too. It starts the program, waits for its first line, and writes a request: one line of JSON, and then, where the request gives a file's size, the file in base64, in lines of at most 65,536 characters. The program answers in lines of JSON, each beginning with `{"textbookimprover": 1, "event": `. A line that doesn't is something else's, a shell's greeting say. Keep the program's input open until it's done: closing it stops the work and everything the program started.

The request is the front end's own. `sandbox` and `active_content` decide how far a book is trusted, as `convert.py`'s options do, so a program that takes books or answers from other people sets those two itself and never passes on what someone sent.

```json
{"textbookimprover": 1, "do": "remediate", "title": "A Small Economics Book", "size": 12460, "sha256": "a8db...", "form": "copy", "by": "RS", "answers": {"pictures": [{"key": "images/curve.png", "alt": "Demand slopes down"}]}}
```

| In a request | What it is |
|---|---|
| `do` | `remediate`, or `hello`, which only asks what's installed |
| `title` | The book's, which names its project |
| `size`, `sha256` | The EPUB's, in bytes, and its digest. One that differs from what's sent is refused |
| `form` | `copy` or `rebuilt` |
| `answers` | What a person decided: `pictures` (`key`, `alt`, which may be `[decorative]`, or blank to keep what's there), `tables` (`key` and `headers`, one of `first-row`, `first-column`, `both`, `none`, and `layout`; `caption_key` and `caption`), and `links` (`url`, `replacement`, `title`) |
| `by` | Who answered |
| `active_content` | `allow`, `strip`, or `refuse`, as [`convert.py --active-content`](layout.md#the-presets) has it |
| `metadata` | `strip`, unless it's given, to take out what a picture's, a video's, or a sound's file says of the people who made it, as `project.strip_metadata` does at its default; or `keep`, to leave it. A project whose `project.yaml` a person has given a `strip_metadata` of its own goes by that |
| `sandbox` | `true`, or `false` to go without one |

| An event | What it says |
|---|---|
| `ready` | The program is there, and its `version` |
| `setup` | For `hello`: what's installed, what's missing (`problems`), and the version of the Calibre plug-in in TextbookImprover's folder (`plug_in`) |
| `step`, `said` | What it's doing now, and each line a program of TextbookImprover's prints |
| `changed` | Each file and statement changed in a copy, as `epub-copy.csv` has them |
| `checked` | What the output check found in the EPUB `before` and `after`, which is `null` where the check didn't finish |
| `asked` | What's left to decide, with what it takes to decide it: a picture's file and the words around it, and its `kind`, since a `video` and an `audio` need a description too; a table's first rows, the guess at its headers and why. A picture that can't be shown from the EPUB you sent has `drawn`, in base64: an SVG's as a PNG, drawn in a sandbox, and one the EPUB holds in a page itself, or under another name, as it is |
| `book`, `data` | The remediated EPUB's size and digest, and then the file, in base64 |
| `done`, `failed` | The last: the project's folder, or why there's no EPUB |

What an event says of a book is the book's own text, and a book may be anyone's. Show it as plain text, never as markup, and draw none of its SVGs yourself.

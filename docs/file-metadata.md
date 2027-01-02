# Private information in files

Images, videos, and documents often contain information that readers don't see: where a photograph was taken, the camera's serial number, its owner's name, or who last edited a Word file. TextbookImprover removes this information from every output, so that you don't publish it by accident. It doesn't change your own files unless you ask it to.

[Metadata](metadata.md) explains the information about the book itself, such as its author and license.

- [Choose what to remove](#choose-what-to-remove)
- [What's removed and what's kept](#whats-removed-and-whats-kept)
- [Check what was removed](#check-what-was-removed)
- [Files that TextbookImprover can't clean](#files-that-textbookimprover-cant-clean)
- [Clean a project's own files](#clean-a-projects-own-files)
- [Clean other files](#clean-other-files)

## Choose what to remove

Set `strip_metadata` in `project.yaml`, in the project's root folder:

```yaml
project:
  strip_metadata: private
  keep_metadata: [timestamps]
```

| `strip_metadata` | What it does |
|---|---|
| `private` (the default) | Removes private information. Keeps what a reader or a person who reuses the file needs, such as the creator, the license, and descriptions. |
| `bare` | Removes everything except what's needed to show or play the file correctly. |
| `report` | Removes nothing, and lists what `private` would remove. |

With `private`, `keep_metadata` lists other information to keep: `gps`, `software`, `timestamps`, or `device`, or the name that ExifTool gives to one field, such as `Make` or `LensModel`.

## What's removed and what's kept

With `private`:

| Kind of file | Removed | Kept |
|---|---|---|
| Images (JPEG, PNG, GIF, WebP) | Location, device and serial numbers, owner, software, dates, thumbnails, editing history, comments | Creator, rights, license, credit, descriptions, color profile, orientation, resolution |
| Videos and sounds (MP4, QuickTime, WebM, Matroska, MP3, Ogg, FLAC, WAV) | The same, and cover pictures, comments, and a camera's or a drone's track of its positions | Title, creators, album, track, description, lyrics, chapters, language, rights, license, credit |
| Word, PowerPoint, and Excel files | Last editor, revision count, dates, company, manager, template, editing time, program | Title, subject, language, creator, and your own custom properties |
| OpenDocument files | Last editor, printer, editing count and time, template, dates, program | Title, author, and your own properties |
| PDFs from the sources | Program, dates, data stored by an editor such as Illustrator, and earlier versions saved inside the file | Title, subject, keywords, author, language, rights, and PDF/UA and PDF/A identification |

- **The content doesn't change.** Images, video, and sound aren't compressed again. Comments and tracked changes in a Word file stay, so check for them yourself.
- **What people can see and hear stays too**, such as a name badge in a photograph.
- **The creator's name stays** with `private`, because a credit needs it. If a name must not be published, use `bare`, or remove it from your own file.
- **Files inside other files** are cleaned in the same way: images in an EPUB, a Word file, a PDF, or a cartridge.
- **Files that TextbookImprover makes** keep the date of the build.

## Check what was removed

`output/reports/<part>/metadata-stripped.csv` lists each file, the target, and what TextbookImprover removed from it. The run prints how many files it cleaned.

## Files that TextbookImprover can't clean

The run prints a warning for each of these files, and copies it as it is:

- PDFs that are encrypted or signed, because a change would break the signature
- TIFF images
- AVI, Windows Media, AIFF, AAC, and MPEG files
- any PDF, if pikepdf isn't installed
- damaged files, and files with an unusually large amount of metadata

For a video or a sound in one of those formats, FFmpeg can make a clean copy:

```bash
ffmpeg -i clip.avi -map_metadata -1 -c copy clean.avi
```

## Clean a project's own files

TextbookImprover cleans its outputs, but your files in `src/` still contain the private information, and so does a [project archive](archives.md) made from them. The first time that you convert a project of your own, TextbookImprover checks those files. If it finds private information, it lists the files in `output/reports/<part>/source-metadata.csv` and prints a message.

To clean them:

```bash
python3 $T/bin/convert.py --strip-sources
```

In this command, `$T` is TextbookImprover's folder. Run it in the project's root folder, before you start to fill in sidecars. It uses the level `private` and your `keep_metadata` setting. For the level `bare`, use `--strip-sources=bare`.

- **Your original files are kept** in `originals/<part>/`. They still contain the private information, so don't publish that folder.
- **`originals/<part>/strip-record.csv`** lists every change.
- **Sidecars for slides** are updated if they name a picture that changed.
- **If the part came from an upstream file** (it has a `from` setting), the run stops, because the part would no longer match that file.

## Clean other files

`util/strip-metadata.py` cleans files that aren't in a project:

```bash
python3 $T/util/strip-metadata.py --level report photos/
python3 $T/util/strip-metadata.py photos/ -o stripped/
python3 $T/util/strip-metadata.py cover.jpg talk.pptx --in-place
```

The first command only lists what would be removed. The second writes clean copies in another folder, and never replaces a file there. The third replaces the files themselves. `--level` takes the same values as `strip_metadata`, and `--keep` the same values as `keep_metadata`.

The program skips links and files whose names begin with a period. It opens each file in a [sandbox](layout.md#the-sandbox), and stops if it can't set one up, unless you add `--no-sandbox`. Its limits on memory, time, and file size are the same as a run's ([What a run may use](layout.md#what-a-run-may-use)).

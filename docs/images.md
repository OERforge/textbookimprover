# Images

This page explains the settings that handle images: removing images that are only spacers, limiting the length of alt text, and making image files smaller. They go in `conversion.yaml`, in the project's root folder, under `defaults:` or inside one target. [Conversion settings](conversion-settings.md) lists every image setting.

To write alt text, see [Filling in sidecars](sidecars.md#describe-images). To take private information such as GPS coordinates out of images, see [Private information in files](file-metadata.md).

- [Remove spacer images](#remove-spacer-images)
- [Limit the length of alt text](#limit-the-length-of-alt-text)
- [Make images smaller](#make-images-smaller)
- [Photographs stored on their side](#photographs-stored-on-their-side)

## Remove spacer images

Some Word documents use a tiny image to add space or to stand in for a bullet. A spacer needs no alt text, but TextbookImprover would otherwise list it as an image without any.

```yaml
defaults:
  images:
    spacer_below: 0.3
    strip_spacer: true
```

- **`spacer_below`** is a width in inches. TextbookImprover treats any narrower image as a spacer. `0` turns this off.
- **`strip_spacer: true`** removes spacers. `false` keeps them and marks them as decorative, so that screen readers skip them.

`output/reports/<part>/spacer-images.csv` lists the spacers, and any image whose width TextbookImprover couldn't read. If `spacer_below` is `0`, the run still counts the images that look like spacers and prints the number.

## Limit the length of alt text

```yaml
defaults:
  images:
    alt_max_chars: 120
```

TextbookImprover lists any longer alt text in `image-alt-missing.csv`, so that a person can shorten it. Put long descriptions in the text instead, where every reader can use them. Raising the number only hides the long ones from the report.

## Make images smaller

Images are often much larger than the page shows them, which makes an EPUB, PDF, or Word file larger than it needs to be. By default, TextbookImprover keeps every image as it is, and prints a warning if some are larger than they need to be.

To make them smaller, choose a level:

```yaml
defaults:
  images:
    compress: screen
```

| Level | Maximum width, in pixels | Maximum JPEG quality | Good for |
|---|---|---|---|
| `none` (the default) | No limit | No limit | Keeping the original files |
| `print` | 4 times the width shown | 90 | Printing: at least 354 pixels per inch in a PDF |
| `screen` | 2 times | 85 | Reading on screen, including high-resolution screens |
| `small` | The width shown | 75 | The smallest files |

For example, a PDF of OpenStax's *Principles of Marketing* was 61.3 MB with the original images, 36.3 MB at `print`, 23.9 MB at `screen`, and 13.4 MB at `small`.

Each target can have its own level. TextbookImprover makes smaller copies and never changes your files. It needs Pillow, a Python package, for this ([Installation](installation.md#requirements)).

### Set the limit yourself

`downsample` sets only the first limit, as a number of times the width shown:

```yaml
defaults:
  images:
    downsample: 3
```

- **With a level**, `downsample` replaces the level's width limit, and the level's quality still applies. To limit only the quality, set a large number, such as `downsample: 100`.
- **Without a level**, JPEGs that are made narrower are saved at a quality of 90 at most, and the others don't change.
- **`0`**, the default, leaves the limit to `compress`.

### Which outputs have the smaller copies

- **Smaller copies:** `html`, `epub3`, `docx`, `pdf`, `revealjs`, and `pptx` targets.
- **Original files:** `source`, `markdown`, `asciidoc`, and `latex` targets, because those are the author's files, and PDFs built from a LaTeX book's own files (`pdf.from: book`).

The run prints how many images it made smaller, and their total size before and after.

### How TextbookImprover measures the width

The width shown is the width that the page gives the image, or the image's own width if the page gives none. It's never more than the width of the column of text, which is 576 pixels. `images.responsive`, which is on by default, makes the page ignore an image's height, so an image with only a height is measured at its own width.

These images are never made smaller: SVGs, animated images, and images in raw HTML inside a Markdown page. TextbookImprover also keeps the original if the copy would be a larger file.

### What changes in a copy

A copy keeps the file's name, format, color profile, and printed size. Drawings in PNG format are limited to 256 colors, which keeps them small, and photographs keep all their colors. A JPEG is never saved at a higher quality than it had.

## Photographs stored on their side

Some cameras store a photograph on its side, with a note in the file about which way to turn it. Browsers and EPUB readers turn it, but LaTeX, Word, and PowerPoint don't.

In `pdf`, `docx`, and `pptx` targets, TextbookImprover therefore uses a copy that is already turned. It doesn't change your file. This needs Pillow. Without it, the photograph appears on its side.

TextbookImprover doesn't turn photographs in these places:

- a PDF built from a LaTeX book's own files;
- a `source` target's copy of a PowerPoint deck; and
- WebP images, because browsers don't turn them either.

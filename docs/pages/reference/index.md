---
description: Every public name of tgrtmp on one page, with links to its options.
---

# API reference

Everything is imported from `tgrtmp`:

```python
import tgrtmp
```

## Functions

| Name | What it does |
| --- | --- |
| [`publish()`](publish.md#publish) | Start a livestream in the background and control it |
| [`stream()`](publish.md#stream) | Publish one video and wait until it is over |
| [`needs_transcode()`](publish.md#needs-transcode) | Say whether a file has to be converted first |
| [`connect()`](low-level.md#connect) | Open a connection for frames of your own |

## Classes

| Name | What it is |
| --- | --- |
| [`Player`](player.md#player) | A running livestream with its controls |
| [`SourceError`](publish.md#sourceerror) | What `stream()` raises when a video can not be published |
| [`Client`](low-level.md#client) | A connection to the server |
| [`Publisher`](low-level.md#publisher) | Takes frames and sends each one in time |
| [`Source`](low-level.md#source) | Takes the bytes of a file and finds the frames |

`tgrtmp.__version__` is the version as text.

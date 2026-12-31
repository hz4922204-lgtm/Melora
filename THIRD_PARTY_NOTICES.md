# Third-party notices

## Metabox-Nexus-PlayerCap

Melora's version-gated Kuwo PlayerCore reader and its optional CDP notes were
adapted from this project's read-only reverse-engineering notes. No Go binary
or source file is bundled.

Source: https://github.com/VTB-LINK/Metabox-Nexus-PlayerCap

```text
MIT License

Copyright (c) 2026 VTB-LINK

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## NetEase playback-time signature reference

Melora's read-only NetEase engine-clock reader was informed by the publicly
documented x86-64 instruction signature and reverse-engineering notes in
[extrant/163MusicMemLyrics](https://github.com/extrant/163MusicMemLyrics).
That repository does not include a license file. No source files from it are
bundled or copied; the documented instruction signature was re-verified
against the installed NetEase Cloud Music 3.1.45.205680 build, and Melora's
Python implementation in `player_local.py` was written for this project. The
reader opens the player process with read-only access, never writes to it and
never injects code.

## Inno Setup

The Windows installer is compiled with Inno Setup 6.7.4.

Copyright (C) 1997-2026 Jordan Russell. Portions Copyright (C) 2000-2026
Martijn Laan. Inno Setup is distributed under its own license:
https://jrsoftware.org/isinfo.php

## PyAV and FFmpeg (screen recording encoder)

Melora's built-in recorder uses PyAV (https://github.com/PyAV-Org/PyAV,
BSD-3-Clause) to encode H.264 video and AAC audio into MP4. The PyAV wheel
bundles FFmpeg shared libraries and external codec libraries, including
libx264 and libx265 (GPL), plus LGPL libraries such as libvpx, libdav1d,
libopus and Svt-AV1. Those libraries are used unmodified for local encoding
of the user's own recordings; no FFmpeg binary is downloaded at runtime.

FFmpeg source: https://github.com/FFmpeg/FFmpeg
libx264 source: https://code.videolan.org/videolan/x264
x265 source: https://bitbucket.org/multicoreware/x265_git
PyAV source and wheel build notes: https://github.com/PyAV-Org/PyAV

The FFmpeg license and the licenses of the individual bundled libraries
apply to those components. Melora's own source remains under the MIT
License in LICENSE.

## windows-capture

Screen frames are captured through the Windows Graphics Capture API using
the windows-capture Python package.

Copyright (c) 2023 NiiightmareXD

MIT License

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to
deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER
DEALINGS IN THE SOFTWARE.

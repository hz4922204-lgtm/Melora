# Native galaxy frame builder

`gl_fast.c` is a float32 translation of the OpenGL galaxy vertex builder in
`gl_viz.py`.  It only replaces the CPU work that fills the vertex staging
buffers; shaders, draw order, particle counts, colours, animation curves and
all HUD/UI code stay in their original files.

The DLL is optional.  If it is missing or cannot be loaded, `GLViz` silently
uses the original Python implementation.  A built copy is shipped with the
Windows package at `_internal/gl_fast.dll`.

## Build

The full-featured build uses GCC with OpenMP:

```powershell
.\native\build_native.ps1 -Compiler "C:\path\to\gcc.exe"
```

Equivalent command:

```text
gcc -O3 -fopenmp -ffast-math -shared -static-libgcc -o native/gl_fast.dll native/gl_fast.c -lm
```

The produced DLL depends only on Windows system DLLs; no MinGW/OpenMP runtime
DLL needs to be shipped.

By default the builder uses at most three OpenMP workers, which keeps a
60 Hz frame budget comfortably while leaving CPU for the audio thread and
other desktop apps.  Set `MELORA_NATIVE_THREADS=1..32` before launch to tune
it for a specific machine.

## Verify

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python native/verify_native.py
```

The check runs the native and Python builders on the same deterministic
sequence of visual states.  It compares every vertex attribute and the trail
buffer, including every layer-isolation mode, then prints a median build-time
comparison.

The Python code has a long-standing closure quirk: the spark layer reuses the
local name `sr` that the `project` closure captured as `sin(roll)`.  The
native translation deliberately keeps that exact behaviour so the rendered
output is unchanged.

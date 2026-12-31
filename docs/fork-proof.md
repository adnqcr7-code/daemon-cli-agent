# Fork playground and resource measurements

Run this from the checkout with the desktop extra installed. The optional
movie requires FFmpeg with libx264rgb. Choose a new filename for each run.

```sh
QT_QPA_PLATFORM=offscreen python scripts/fork-proof.py /tmp/fork-proof.zip --movie
```

The script creates a temporary home and an empty project, opens the desktop
window, then uses its Fork playground. No model request is sent. Each PNG is
a Qt grab of the dialog paused at a representative frame. The sheet collects
the same poses from the stage. The optional silent movie steps through each
frame from the actual dialog and uses its scheduled display time rounded
to 24 fps. It shows the animation design, not a benchmark of real-time
playback. Selecting “spawn” or “merge” here demonstrates the sprites only.
It does not demonstrate agent orchestration.

## Resource sample

The script measures the entire Python process before opening the playground.
It selects idle and sleeping directly on the main widget, lets each run for
half a second, then samples with the Qt event loop active. CPU is process
time divided by elapsed time, expressed as a percentage of one logical CPU.
RSS is the resident set from Linux /proc/self/status at each interval end.

One run on Debian 13, Qt offscreen, PySide6 6.12.1 and Python 3.12.14
produced the following values.

| State | Wall seconds | Process seconds | CPU | RSS |
| --- | ---: | ---: | ---: | ---: |
| Idle | 10.062 | 0.2910 | 2.892% | 102.0 MiB |
| Sleeping | 10.500 | 0.3267 | 3.111% | 102.6 MiB |

The run generated 23 dialog PNGs, one contact sheet, a 78.54-second
playground movie and metrics.json. I checked the full sheet and the coding
dialog. The studio poses are crisp at the captured integer scale. The CPU
sample exceeds the near-zero target for the app. These figures do not isolate
Fork from other work in the window and cannot predict the cost of a Wayland
or X11 compositor on the Dell. Rerun under both display servers on the laptop.

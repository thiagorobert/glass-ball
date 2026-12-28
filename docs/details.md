# Details

## The Wi-Fi

The ball makes a Wi-Fi of its own and has no other way in; the USB cable only charges it. It keeps this Wi-Fi on for less than a minute after it was switched on, or after the last word to it.
So somebody has to stay in it and say something now and then. `ball live` does that with a ping every 10 seconds.

- **A computer in the ball's Wi-Fi has no internet through it.** Good places are a computer with a network cable, or a second Wi-Fi adapter. So that the computer doesn't try to reach the internet
  through the ball: `nmcli connection modify MEB_XXXX ipv4.never-default yes`.
- **Another computer can be in it.** `ball --via NAME ...`, or `BALL_VIA=NAME`, goes through that one with ssh. It needs ssh with a key, and `ping`; nothing is installed on it. This is how ours runs.
- **Joining again after the ball was off** is the job of the computer's own network settings; `ball live` only waits. Ours uses a small script that looks for the network every few seconds. Whether
  NetworkManager alone is quick enough was not tried.
- **One connection at a time.** All commands of this tool wait for each other. The maker's app on a phone doesn't: close it first, or the two cut each other off.

## Moods

A mood is a film in a folder: `thinking.mp4` is the mood `thinking`. `ball mood NAME` says which one is to be seen.

- **With `ball live` running** it only leaves a note, and `ball live` changes the film within a second or two. `--for 30` goes back to `idle` after 30 seconds.
- **Without it** `ball mood` sends the film itself, and the ball's Wi-Fi goes off a little later.
- **New first, old afterwards.** The new film is sent, then the one before is deleted. So one mood is on the ball at a time, and never none.
- **Calm.** At least 4 seconds between two changes; then it shows what is true at that moment. What was said in between is not caught up on.
- **A daily limit** of 150 MB, because nobody knows how often the ball's memory can be written (`BALL_MB_A_DAY`). Beyond it there is only `idle` until midnight.
- **When it ends**, it shows `idle` first, unless the ball sleeps already. A question mark must not stay there when nobody takes it back.
- **Other files on the ball get in the way.** When a film is deleted, the ball jumps to any other file it has, also to those it came with. For moods it should have no others. This tool never
  deletes what it didn't send, unless you give the whole name, and never everything at once; the maker's app has a button for that. **Look first whether you have copies: nothing can be
  copied back from the ball.** Afterwards `ball forget all` corrects this tool's list.

The list, the note and the daily count are in `~/.local/state/glass-ball/`.

### As a service

`examples/glass-ball.service` keeps `ball live` running; the first lines say how.

### Claude Code

`examples/claude-code-hooks.json` shows what [Claude Code](https://claude.com/claude-code) is doing: thinking, working, a question, done. Copy its `hooks` into `~/.claude/settings.json`;
`ball` must be in the PATH, and `ball live` running. Two things matter if you write your own:

- `--tell` says nothing and never talks to the ball itself, so a hook takes about 50 ms.
- `|| true` at the end: a hook that ends with code 2 forbids Claude Code what it was about to do.

With several sessions, the last one that says something wins. `asleep`, `listening`, `speaking` and `trouble` have no hook there; say them from your own programs, for example
`0 23 * * * ~/.local/bin/ball mood asleep --tell` in a crontab.

## The films

The old computer is drawn by `films/computer.py`, picture by picture; `films/motion.py` says how the face moves. Needs numpy and Pillow (10.1 or newer).

    python3 films/draw.py ~/my-films --badge HELLO        # another word on it: 1 to 10 letters, digits, - and .
    export BALL_FILMS=~/my-films                          # for `ball mood` and `ball live`

All nine take about two minutes with three processes, and 25 to 65 kB each. A film of your own goes into the same folder. If it is already in the ball's format it is sent as it is, so make it with
`ball show FILE --save ~/my-films/NAME.mp4`, which sends nothing.

**Why it looks like that:** while its Wi-Fi is on, the ball writes its Wi-Fi's name and a battery over every picture, in pure green. In front of the same green nobody sees them. So the top of the
computer is pure green, and the label on its front edge is where the battery goes ([where exactly](protocol.md#what-it-does-with-them-real)). `asleep` is dark, because people may sleep in that room: there, three small lamps do it.

After a change, look at a film as the ball will show it: `python3 films/sign.py FILM OUT.mp4`.

## Settings

| Variable | |
|---|---|
| `BALL_VIA` | the computer that is in the ball's Wi-Fi, as ssh knows it |
| `BALL_FILMS` | the folder with the moods |
| `BALL_MB_A_DAY` | the daily limit for moods, 150 |
| `BALL_BADGE` | the word on the computer, when films are drawn |
| `BALL_HOST`, `BALL_PORT` | another address, for the pretend ball |

## Tests and the pretend ball

    python3 -m unittest discover tests

They talk to a pretend ball (`tests/pretend.py`), never to the real one. It is written from the notes in [protocol.md](protocol.md) with code of its own, and where the real ball is odd, it is odd too: it hangs up
instead of answering, drops both of two connections, and crashes at `loop mode` without a file. To play with it: `python3 tests/pretend.py`, and in another terminal
`./ball --host 127.0.0.1 show cat.jpg`.

## What it uses

| | Licence | |
|---|---|---|
| Python's own library | PSF | all commands |
| [ffmpeg](https://ffmpeg.org), with x264 | GPL (or LGPL, as it was built) | called as a program, nothing of it is in here |
| [numpy](https://numpy.org), [Pillow](https://python-pillow.org) | BSD, MIT-CMU | only for drawing the films and their tests |

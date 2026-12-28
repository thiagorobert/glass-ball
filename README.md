# glass-ball

Puts pictures, clips and moods on a **glass ball with a small round screen**, from the command line of a Linux computer and without the maker's app.

![Nine moods: an old computer with a little face on its screen](docs/moods.png)

    ball show cat.jpg           a picture or a clip
    ball mood thinking          one of the nine above, or a film of your own
    ball live                   stays with the ball, and shows each mood as soon as a program says it

## Why

The ball is sold as a frame for photos, and pictures get into it through a phone app only. It looked like a good place for something else: what is the AI assistant on the
desk computer doing right now? Is it listening, is it at work, does it wait for an answer? For that, a computer had to be able to talk to the ball. So this is a small program that can: plain
Python and ffmpeg, no packages, no phone, no account.

## How it was useful

- One look across the desk says whether the assistant is still at work or has a question. No window has to be open for it.
- A change takes about **1.2 seconds** (half of 304 changes were quicker, nine of ten took at most 1.5), through a second computer that is in the ball's Wi-Fi. On its first two days ours changed 114 and 197 times,
  17 and 19 MB a day.
- **The ball writes its Wi-Fi's name and a battery over every picture, and nothing switches that off.** But they are pure green, and in front of the same green they vanish. That is why
  the computer above has a bright green top. [How that works](docs/protocol.md#what-it-does-with-them-real).
- The notes on [how the ball talks](docs/protocol.md) say for each statement whether it was seen on the real ball. We found no other tool or description when we looked.

The numbers are from the private program that this one was made from.

## Is it your ball?

These balls are sold under many names. It is probably the right one if

- the maker's app is called **iHanfo**,
- it has a Wi-Fi of its own whose name begins with `MEB_`, shown on its screen for a moment after it was switched on,
- its picture is round, 480 pixels wide, and a small switch on the back goes to the next one.

`ball status` only says hello and changes nothing. Try that first.

## What you need

- The ball, and Linux with Python 3.11 or newer (tested with 3.11 and 3.12), `ffmpeg` and `ping`.
- A computer that can be in the ball's Wi-Fi all the time. There is no internet in it, so: one with a network cable, or a second Wi-Fi adapter. It can also be another computer that you reach with ssh.

## Start

    git clone https://github.com/thiagorobert/glass-ball && cd glass-ball
    mkdir -p ~/.local/bin && ln -s "$PWD/ball" ~/.local/bin/ball      # must be in your PATH; keep this folder

Switch the ball off and on. Its Wi-Fi is there for less than a minute, so join it at once; the password is in the maker's leaflet:

    nmcli --ask device wifi connect MEB_XXXX        # the name that the ball shows
    ball live                                       # holds the Wi-Fi on, until Ctrl-C

And in another terminal:

    ball status
    ball show cat.jpg                               # --whole: with borders; --sound: a clip with its sound
    ball list                                       # what this tool has sent, with numbers
    ball delete NUMBER                              # take the cat off again before you go on with moods
    ball mood working
    ball mood done --for 30                         # then back to idle

Also: `clock`, `face`, `bright + | -`, `volume + | -`, `mode loop | switch`; `ball --help` lists all. If another computer is in the ball's Wi-Fi: `ball --via NAME status`, or set `BALL_VIA`.

[docs/details.md](docs/details.md) has the rest: a service, [hooks for Claude Code](docs/details.md#claude-code), another word on the computer, films of your own.

## It is careful with your pictures

- It deletes only what it sent itself, unless you give another file's whole name. It can't delete everything, and it doesn't know the words for reset, format, update or switching off.
- It never says "play all in turn" to a ball on which it knows of no file: that crashes the ball until somebody switches it off and on. If you empty the ball with the maker's app, say `ball forget all`.
- **For moods, the ball should have no other files:** when a film is taken off, it jumps to any other that it has.

## What it can't do

- Stream live pictures, list what is on the ball, or copy anything back from it. The ball has no way for that.
- Work while the ball's Wi-Fi is off. After less than a minute of silence it goes off, and only the switch on the ball brings it back.
- Hide the battery sign while the cable is in: then it is white.
- Promise anything about your ball. All this was learned on **one ball with one version of its software**. The tests talk to a pretend ball
  (`python3 -m unittest discover tests`, no ball needed). On the real one this public version has had one run of a minute and a half, through a second computer (`--via`):
  `status`, `mood`, `show` with a picture, `list`, `delete` and `live`. The ball accepted everything, and each of the six changes by `live` took 1.0 to 1.2 seconds.
  Not tried there yet: a direct connection, clips with `show`, `clock`, `face`, `bright`, `volume` and `mode`. The private program it was made from runs on the real one.

Written with Claude (Anthropic's AI), which did most of the typing. **Not made, supported or approved by the maker of the ball or of iHanfo; use it at your own risk.** The names belong to their owners.
MIT license, see [LICENSE](LICENSE).

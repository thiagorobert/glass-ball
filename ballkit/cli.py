"""The command `ball`; `ball --help` lists what it can do."""
import argparse
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path

from . import client, faces, media, moods, wire
from .files import Refused, remove, say, send
from .ledger import Busy, Ledger, only_one


@contextmanager
def connect(args):
    with only_one(wait=20):         # `ball live` holds it for a second or two at a time
        with client.Ball(*client.dial(args.host, args.port, args.via)) as ball:
            yield ball


def deliver(args, data, file_type, what):
    if args.save:
        Path(args.save).write_bytes(data)
        say(f"written to {args.save} ({len(data)} bytes), nothing sent")
        return
    with connect(args) as ball:
        send(ball, Ledger(), data, file_type, what)
        time.sleep(0.5)             # not to hang up at once: the app waits a moment too


def do_status(args):
    with connect(args) as ball:
        say(f"The ball answers after {ball.heartbeat():.0f} ms.")
    ledger = Ledger()
    say(f"{len(ledger.on_ball())} files from this tool, {ledger.bytes_on_ball() / 1000:.0f} kB. "
        "The ball can't be asked about others.")


def do_show(args):
    if not Path(args.file).is_file():
        raise Refused(f"no such file: {args.file}")
    moving, seconds = media.look(args.file)
    if moving:
        if seconds and seconds > media.LONGEST and not args.seconds:
            say(f"Only the first {media.LONGEST} s of {seconds:.0f} s.")
        deliver(args, media.clip(args.file, args.whole, args.sound, args.seconds), wire.VIDEO, Path(args.file).name)
    else:
        deliver(args, media.still(args.file, args.whole), wire.IMAGE, Path(args.file).name)


def do_list(_args):
    rows = Ledger().on_ball()
    for r in rows:
        say(f"{r['n']:>4}  {r['time']}  {r['size'] / 1000:>7.0f} kB  {r['state']:<11}  {r['what']}")
    say("Sent by this tool; the ball itself can't list its files." if rows else "Nothing from this tool is on the ball.")


def do_delete(args):
    ledger = Ledger()
    row = ledger.find(args.id)
    if not row and not args.any:
        raise Refused(f"{args.id} is not a file that this tool sent (ball list). "
                      "Another file: its whole name with --any")
    if not row and "." not in args.id:
        raise Refused("--any needs the whole file name, such as image_20250131163005123.jpg")
    name = row["name"] if row else args.id
    wire.delete_body(name)          # refuses "all" before there is a connection
    with connect(args) as ball:
        try:
            if row:
                ledger = Ledger()   # it may have changed while we waited
                remove(ball, ledger, ledger.find(row["name"]) or row)
            else:
                ball.delete(name)
        except client.Lost as e:
            hint = f" If it is gone already: ball forget {row['n']}" if row else ""
            raise client.Lost(f"{e}. The ball also hangs up when it doesn't have the file.{hint}") from None
    say(f"deleted: {row['what'] if row else name}")


def do_forget(args):
    """Talks to nobody. For a ball that was emptied with the maker's app."""
    with only_one(wait=20):
        ledger = Ledger()
        rows = ledger.on_ball() if args.id == "all" else [ledger.find(args.id)]
        if rows == [None]:
            raise Refused(f"{args.id} is not in the list (ball list)")
        for row in rows:
            ledger.update(row, state="deleted", note="forgotten")
    say(f"{len(rows)} taken off the list. Nothing was deleted on the ball.")


def do_bright(args):
    with connect(args) as ball:
        ball.param("brightness " + args.way)
    say("asked for one step " + ("brighter" if args.way == "+" else "darker"))


def do_volume(args):
    with connect(args) as ball:
        ball.param("volume " + args.way)
    say("asked for one step " + ("louder" if args.way == "+" else "quieter"))


def do_mode(args):
    if args.way == "loop" and not Ledger().certain():
        raise Refused("this tool knows of no file on the ball, and `loop` crashes an empty one. Send something first: ball show FILE")
    with connect(args) as ball:
        ball.param(wire.LOOP if args.way == "loop" else "mode switch", files=Ledger().certain())
        time.sleep(0.5)
    say("It plays all its files in turn." if args.way == "loop" else "It stays on one file; the switch on its back goes to the next.")


def do_face(args):
    if args.still:
        deliver(args, media.drawn_still(faces.face(args.state, 0)), wire.IMAGE, f"face {args.state}, still")
        return
    deliver(args, media.drawn_clip(faces.face_frames(args.state)), wire.VIDEO, f"face {args.state}")


def do_clock(args):
    """A still dial, renewed every minute: the new one goes there first, then the old one is deleted."""
    if args.save or args.once:
        deliver(args, media.drawn_still(faces.clock(faces.now_of_day())), wire.IMAGE, "clock")
        return
    with connect(args) as ball:
        ledger, old = Ledger(), None
        say("The clock runs until Ctrl-C; the last dial stays on the ball.")
        while True:
            minute = int(time.time() + args.ahead) // 60 * 60
            lt = time.localtime(minute)
            dial = media.drawn_still(faces.clock(lt.tm_hour * 3600 + lt.tm_min * 60))
            new = send(ball, ledger, dial, wire.IMAGE, f"clock {lt.tm_hour}:{lt.tm_min:02d}")
            if old:
                remove(ball, ledger, old)
            old = new
            while time.time() + args.ahead < minute + 60:
                time.sleep(max(0.05, min(5, minute + 60 - args.ahead - time.time())))
                ball.keep_awake()


def do_mood(args):
    if not args.name:
        with moods.alone() as free:
            say(f"mood: {moods.told() or 'none said yet'}; `ball live` is {'not ' * free}running")
        day = moods.today(time.time())
        say(f"today: {day['changes']} changes, {day['bytes'] / 1e6:.1f} of {moods.limit() / 1e6:.0f} MB")
        say(f"there are: {', '.join(moods.names())}")
        return
    if args.seconds is not None and args.seconds <= 0:
        raise Refused("--for needs seconds, more than 0")
    moods.film(args.name)
    with moods.alone() as free:
        if free and args.seconds and not args.tell:
            raise Refused("--for needs `ball live`, which goes back to idle afterwards")
        moods.tell(args.name, args.seconds)
        if args.tell:
            return                  # says nothing: a hook of another program may pass on what it hears
        warn_of_others()
        if not free:
            return say(f"told: {args.name}; `ball live` shows it in a moment")
        with connect(args) as ball:
            size = moods.change(ball, Ledger(), args.name, time.time())
            time.sleep(0.5)
    say(f"{args.name}, {size / 1000:.0f} kB. The ball's Wi-Fi goes off in less than a minute; `ball live` holds it.")


def warn_of_others():
    if many := moods.others(Ledger()):
        say(f"{len(many)} other file(s) from this tool are on the ball. It may jump to one of them when a film goes: ball list, ball delete N")


def do_live(args):
    with moods.alone() as free:
        if not free:
            raise Refused("`ball live` is running already")
        warn_of_others()
        say(f"Looking for the ball, {'through ' + args.via if args.via else 'from this computer'}. At most {moods.limit() / 1e6:.0f} MB a day. "
            "Ctrl-C ends it.")
        moods.Live(lambda: client.dial(args.host, args.port, args.via), moods.Pings(args.host, args.via)).run()


def parser():
    env = os.environ.get
    p = argparse.ArgumentParser(prog="ball", description="Puts pictures, clips and moods on a glass ball with a round screen.")
    p.add_argument("--host", default=env("BALL_HOST") or client.HOST, help="the ball's address, if it is another than usual")
    p.add_argument("--port", type=int, default=int(env("BALL_PORT") or client.PORT))
    p.add_argument("--via", default=env("BALL_VIA"), metavar="SSH-HOST",
                   help="go through this computer, which is in the ball's Wi-Fi (or set BALL_VIA)")
    sub = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, action, text, saves=False):
        c = sub.add_parser(name, help=text, description=text)
        c.set_defaults(action=action, save=None)
        if saves:
            c.add_argument("--save", metavar="FILE", help="write the finished file here instead of sending it")
        return c

    command("status", do_status, "is the ball there? (one heartbeat, changes nothing)")
    c = command("show", do_show, "send a picture or a clip", True)
    c.add_argument("file")
    c.add_argument("--whole", action="store_true", help="black borders instead of cutting it to a square")
    c.add_argument("--sound", action="store_true", help="keep the sound of a clip (otherwise silent)")
    c.add_argument("--seconds", type=float, help="only the first seconds of a clip")
    c = command("mood", do_mood, "show a mood; without a name: what there is")
    c.add_argument("name", nargs="?")
    c.add_argument("--for", dest="seconds", type=float, metavar="SECONDS", help="then back to idle (with `ball live`)")
    c.add_argument("--tell", action="store_true", help="only tell `ball live`, never talk to the ball itself, say nothing: for hooks")
    command("live", do_live, "stay with the ball: hold its Wi-Fi on and show each mood as soon as it is said")
    c = command("clock", do_clock, "a clock, renewed every minute", True)
    c.add_argument("--once", action="store_true", help="send the time once and stop")
    c.add_argument("--ahead", type=float, default=2.0, help="seconds to start before the full minute")
    c = command("face", do_face, "a simple face: a loop of 4 seconds", True)
    c.add_argument("state", choices=faces.STATES)
    c.add_argument("--still", action="store_true", help="one picture instead of the loop")
    command("list", do_list, "what this tool has sent")
    c = command("delete", do_delete, "take one file off again")
    c.add_argument("id", help="number from ball list")
    c.add_argument("--any", action="store_true", help="also a file that this tool did not send, by its whole name")
    c = command("forget", do_forget, "the ball was emptied with the maker's app: correct the list, delete nothing")
    c.add_argument("id", help="number from ball list, or all")
    c = command("mode", do_mode, "play all files in turn, or stay on one")
    c.add_argument("way", choices=["loop", "switch"])
    c = command("bright", do_bright, "one step brighter or darker")
    c.add_argument("way", choices=["+", "-"])
    c = command("volume", do_volume, "one step louder or quieter")
    c.add_argument("way", choices=["+", "-"])
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        args.action(args)
    except (client.Lost, client.BallError, media.Unusable, Busy) as e:
        print(f"ball: {e}", file=sys.stderr)
        return 1
    except (Refused, ValueError, moods.Unknown, moods.Enough) as e:
        print(f"ball: {e}", file=sys.stderr)
        return 1 if getattr(args, "tell", False) else 2         # for Claude Code, 2 from a hook means: forbid it
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    return 0

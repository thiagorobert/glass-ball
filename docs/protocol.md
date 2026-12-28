# How the ball talks

**Where this comes from.** The maker publishes no description. These are notes from reading the maker's Android app (iHanfo 1.0.1), made for one purpose: that one's own ball can
be used from other computers too. They are in our own words; nothing of the app is in this repo, neither code nor text nor pictures. Afterwards nearly everything
this tool uses was tried on a real ball; the marks below say what wasn't. That was **one ball with one version of its software**; another may differ.

Every statement has a mark:

- **code**: read in the app
- **real**: the real ball did it
- **guess**: neither; don't build on it

## Connection

| | | |
|---|---|---|
| Wi-Fi | its own network, WPA2, 2.4 GHz only. The name begins with `MEB_`, the password is as in the maker's leaflet | real |
| Address | TCP `192.168.169.1`, port `10023`; no other TCP port is open | code, real |
| Order | one packet, wait for the answer with the same number, then the next | code, real |
| Patience | the app waits 10 s for an answer, 15 s after a command in words | code |
| Heartbeat | the app sends one every 30 s while it is connected | code |
| How many at a time | **one connection.** A second one makes the ball drop both, at once; it takes the next one right after | real |
| What keeps its Wi-Fi on | any word to it: a ping every 10 s is enough, no connection needed. **After less than a minute of silence it switches its Wi-Fi off**, even with a computer still in it, and it stays off until the ball is switched off and on | real |
| How it says no | it hangs up: at a word it doesn't know, and when it is to delete a file that it doesn't have. It answers again at once. It has never sent an error packet (type 8) | real |

## Every packet: 16 bytes, then the body

All numbers are little-endian and unsigned.

| Offset | Size | Field | |
|---|---|---|---|
| 0 | 4 | magic number `0x43434350`, on the wire `50 43 43 43` | code, real |
| 4 | 2 | version `0x0100` | code, real |
| 6 | 2 | type | code, real |
| 8 | 4 | length of the whole packet, these 16 bytes included | code, real |
| 12 | 2 | number: 1 for the first packet of a connection, 0 after 65535; the answer repeats it | code, real |
| 14 | 2 | CRC-16 over the whole packet with these two bytes 0: polynomial `0x1021`, start 0, not reflected, no final XOR ("XMODEM") | code, real |

A heartbeat with number 1, and the ball's answer, byte for byte the same (real): `50 43 43 43 00 01 ff 00 10 00 00 00 01 00 2a ab`.

What the ball does with a packet whose checksum is wrong: probably nothing (guess).

## Types

| Type | Direction | What | |
|---|---|---|---|
| 1 | to the ball | ask for a status, by its number (4 bytes). The app never does. The answer is a type 6: number (4) · length (2) · value. For all 20 numbers tried, the value was the number times 100, so there is nothing to read | code, real |
| 2, 4 | to the ball | set a status, ask for a file. The app never does; not tried, the bodies are not known | code |
| 3 | to the ball | announce a file | code, real |
| 5 | to the ball | a piece of the file | code, real |
| 7 | from the ball | success | code, real |
| 8 | from the ball | error | code |
| 9 | to the ball | delete a file | code, real |
| 10 | to the ball | a command in words | code, real |
| 255 | both | heartbeat, no body | code, real |

### 3: announce a file

| Size | Field | |
|---|---|---|
| 2 | length of the name in bytes | code, real |
| n | name, UTF-8 | code, real |
| 8 | size of the file | code, real |
| 2 | kind: 1 picture, 2 sound, 3 GIF, 4 video. Only 1 and 4 were tried | code, real |
| 4 | CRC-32 of the whole file, the one that zip uses | code, real |

The success answer holds a file ID of 4 bytes. It is needed for the pieces and says nothing afterwards: two files got the same one (real). **Later the name counts.**

This tool names its files as the app does: `image_` or `video_`, the time as 17 digits (down to milliseconds), `.jpg` or `.mp4`. A name that is already there is taken without complaint (real);
whether the old file is replaced is not known.

### 5: a piece

`file ID (4) · number from 0 (4) · size (4) · data`, at most 6144 bytes of data; only the last piece is shorter. Each one is answered. Nothing closes the file: the ball knows its size (code, real).

### 7: success

`type of the command (2) · length (2) · data`. The data are the file ID after type 3, and a number of 4 bytes after type 10. That number is 0, or senseless after `battery show`; it is not the charge (real).

### 8: error

`type of the command (2) · error code (2) · length of the text (2) · text` (code).

### 9: delete

`length of the name (2) · name · six zero bytes`. By name, not by ID (code, real).

> **The name `all` deletes every file on the ball** (code, real). `ballkit/wire.py` refuses to build this packet.

### 10: a command in words

The words in a field of 256 bytes filled up with zeros, then their length (2), then the words once more (code, real).

| Words | What it does | |
|---|---|---|
| `brightness +`, `brightness -` | one step | code |
| `volume +`, `volume -` | known to the ball, but not in the app; one step louder or quieter is a guess | real |
| `mode switch` | stays on one file; the switch on its back goes to the next | code, real |
| `loop mode` | plays all files in turn. **With no file on the ball it crashes:** it hangs up and its Wi-Fi goes off until it is switched off and on | code, real |
| `battery show` | no effect to be seen | code, real |

About 300 other words were tried, one by one: the ball hung up on each. Words that sound like reset, format, update or switching off were left out on purpose, and this tool can't send them.

## Files

| | | |
|---|---|---|
| Picture | 480 x 480, baseline JPEG with all three colours at full resolution | code, real |
| Video | 480 x 480, H.264 Main, 24 pictures a second, MP4; sound as AAC. One key frame at the beginning is enough for a loop of 6 s | code, real |
| Limits in the app | 300 s for a video, 100 MiB for all files together, counted on the phone. What the ball itself can take is not known | code |

There is no way to ask for a list of files or the free space, to show a certain file, or to send live pictures (code: the app has none).

## What it does with them (real)

- A new file shows by itself as soon as it has arrived. 1.3 MB took about 4 s.
- When the file that is showing is deleted, the ball jumps to any other that it has.
- While its Wi-Fi is on, it draws three things over every picture: a Wi-Fi sign, the name of its Wi-Fi, and the battery. No command takes them away.

![Left: what the ball draws over a picture. Right: the same signs over pure green](green.png)

| In pixels of the film: left, top, right, bottom | | |
|---|---|---|
| Wi-Fi sign | 136, 113, 165, 135 | pure green |
| its name | 189, 119, 314, 138 | pure green |
| battery, without the cable | 220, 147, 260, 167 | green |
| battery, with the cable in | the same place | a white pill; inside it a green part grows from the left in 5 s, again and again |

Over a still picture they are about 9 pixels higher. All of this was measured on photos of one ball.

**Pure green in the picture hides them:** (0, 255, 0) behind the signs, written with BT.709 colours. With other colours it may arrive too dark, and then the letters show. Only the white pill
can't be hidden by any picture; without the cable it is gone. `films/sign.py` draws these signs over a film, to see beforehand how it will look.

## Not known

1. What the ball does when it is really full, and what it keeps of a file that was sent by half.
2. Whether a file with a name it already has replaces the old one.
3. In which order the switch on its back goes through the files.
4. How often its memory can be written. This tool has a daily limit for that reason.
5. Whether balls for KEPIFO, a newer app of the same maker, talk the same way.

# Webcam

The phone's camera over Wi-Fi: 30 pictures a second as H.264, for any browser
and for VLC, OBS or Home Assistant.

    tools/app.sh install webcam

Open Webcam on the phone, switch it on, and type the address above the picture,
or let another phone scan it: the small QR code shows it large, with the address
for players. The round arrow makes a new address. The screen shows what the
camera sees; a tap takes the controls away and brings them back. An eye with a
number says that somebody watches.

It goes on with the display dark; the camera itself runs only while somebody
watches, or the app is on the screen.

The page can change the camera and the quality, take a photo and switch the
phone's microphone on, as the app can. The microphone is off at first, and runs
only while a page listens (the speaker beside it); the app is lit then. The
picture stands upright however the phone is held; the round arrow adds a quarter
turn by hand. Players take `rtsp://PHONE/CODE` or `http://PHONE/CODE/live.mp4`;
they show the camera's picture as it is, which lies on its side when the phone
stands upright.

Sound is for the page and for `http://PHONE/CODE/live.mp4?sound`; the RTSP stream
has none yet.

| Quality | Back | Front |
|---|---|---|
| 360p | 640x360, 0.8 Mbit/s | the same |
| 720p | 1280x720, 3 Mbit/s | the same |
| 1080p (front: 960p) | 1920x1080, 7 Mbit/s | 1280x960, 5 Mbit/s |

Who has the address can watch, listen and change the settings; a new address sends
everybody away. The stream is not encrypted: it is for a Wi-Fi you trust, not
for a port open to the internet.

It needs a kernel with the A8's encoder (`apple-ave`) and its firmware
(`tools/encoder-fw.sh`). Without them the app says so.

## How it works

`src/video.c` hands the camera's buffers straight to the encoder (dma-buf), so
no picture passes through the CPU. `src/main.c` keeps the last four seconds and
sends them to up to eight viewers; `src/pack.c` wraps them as fragmented MP4 or
RTP. A viewer that cannot keep up goes on at the next key frame. `main.py` is
the app: a switch, the address and its QR code (`qr.py`).

`src/sound.c` reads the microphone beside the camera in a thread of its own,
evens out its level and makes AAC of it (64 kbit/s, Fraunhofer's encoder, see
LICENSES). Microphones and camera run off one clock, so the two stay together.

While the app is on the screen, `src/preview.c` makes a copy of every other
frame for it, which the app reads from `/run/webcam/preview`.

The app hears from the system which side of the phone is up (the topic `side`)
and tells the server, which tells the pages.

`build/webcam/webcam -c CODE -f FILE.h264` serves a recorded file instead of the
camera, to try the page without a phone. `build/webcam/bench` measures the
camera, the encoder and the network.

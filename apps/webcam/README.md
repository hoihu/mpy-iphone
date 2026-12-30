# Webcam

The phone's camera over Wi-Fi: 30 pictures a second as H.264, for any browser
and for VLC, OBS or Home Assistant.

    tools/app.sh install webcam

Open Webcam on the phone, switch it on, and scan the code or type the address.
Beside the code the app shows what the camera sees; a tap fills the screen with it. It goes on with the display
dark; the camera itself runs only while somebody watches, or the app is on the
screen. The page can change the camera and the quality and
take a photo, and its picture stands upright however the phone is held (Turn
adds a quarter turn by hand). Players take `rtsp://PHONE/CODE` or `http://PHONE/CODE/live.mp4`;
they show the camera's picture as it is, which lies on its side when the phone
stands upright.

| Quality | Rear | Front |
|---|---|---|
| Low | 640x360, 0.8 Mbit/s | the same |
| Medium | 1280x720, 3 Mbit/s | the same |
| High | 1920x1080, 7 Mbit/s | 1280x960, 5 Mbit/s |

Who has the address can watch and change the settings; "New address" sends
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

While the app is on the screen, `src/preview.c` makes a small copy of every
other frame, which the app reads from `/run/webcam/preview`.

The app hears from the system which side of the phone is up (the topic `side`)
and tells the server, which tells the pages.

`build/webcam/webcam -c CODE -f FILE.h264` serves a recorded file instead of the
camera, to try the page without a phone. `build/webcam/bench` measures the
camera, the encoder and the network.

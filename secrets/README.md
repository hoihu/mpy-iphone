Local secrets, never committed. `tools/wifi.sh` writes `wpa_supplicant.conf`
here (the Wi-Fi passphrase only as its WPA PSK hash); `tools/stage.sh` bakes it
into the RAM image so Wi-Fi comes up on boot.

# INSA Queue Management System

A visitor queue appliance that runs on one **Raspberry Pi 4** plugged into a TV. The operating
system is a custom Linux image built from source with **Buildroot**, so it contains only what the
product needs. It works offline over a local Wi-Fi hotspot and speaks **Amharic and English**.

![The Pi driving the TV lobby display](docs/photos/hardware-pi-and-tv.jpg)

## What it does

1. The Pi boots with no text on the TV.
2. The INSA logo fills the screen for 6 seconds.
3. The live lobby appears: five windows, the called ticket, next in line, average wait and a QR code.
4. A visitor scans the QR code, picks a service and gets a ticket on their phone. The phone turns
   amber when the visitor is called.
5. A receptionist uses a PIN-protected admin page with two buttons per window:
   *Finished, want next customer* and *Customer received, giving service*.
6. The TV shows the ticket and window and the Pi announces it in Amharic and English.

| Lobby (TV) | Admin page |
|---|---|
| ![](docs/photos/lobby-screen.jpg) | ![](docs/photos/admin-page.jpg) |

Visitor phone pages (welcome, service choice, ticket status, called screen) are in `docs/photos/`.

## How it works

| Layer | What it is |
|---|---|
| Display client | Cog (WPE WebKit) drawing straight to HDMI through DRM/KMS. No desktop. |
| Application | `server.py` (Python standard library) plus HTML/JS pages |
| Root filesystem | BusyBox, eudev, Python 3, Mesa, fonts, our overlay |
| Kernel | Raspberry Pi Linux 6.6.x with vc4 and v3d drivers |
| Firmware | `config.txt` and `cmdline.txt` on the boot partition |
| Hardware | Raspberry Pi 4, onboard Wi-Fi, HDMI to the TV |

Measured on the live Pi: about 290 MB of the 1 GB root partition used, about 788 MB of RAM in use
at 1080p, 304 Amharic and 304 English voice clips.

## Repository layout

```
overlay/   files copied into the image
  etc/         start-up scripts (S29wifi, S99insa, S99kiosk), network settings, sound settings
  opt/insa-queue/   the app: server.py, lobby.html, join.html, admin.html, splash.html,
                    qrcode.js, logo and the voice clips
  usr/share/   Amharic fonts (Noto Sans Ethiopic) and keyboard data the browser needs
  root/insa-check.sh   a diagnostic script to run on the Pi
boot/      config.txt and cmdline.txt (boot partition)
docs/      design report, slides, beginner guide, photos
```

## Build the image

Use Ubuntu (for example WSL on Windows) with **Buildroot 2025.02.1**, target `raspberrypi4_64`.

1. Copy `overlay/` to `board/insa/overlay/` and `boot/` files to `board/insa/` in the Buildroot folder.
2. Copy `overlay/etc/wpa_supplicant.conf.example` to `board/insa/overlay/etc/wpa_supplicant.conf` and
   put the real hotspot password in it. Set the admin PIN (see below).
3. In the Buildroot configuration enable:

| Option | Why |
|---|---|
| `BR2_PACKAGE_PYTHON3` | runs `server.py` |
| `BR2_ROOTFS_DEVICE_CREATION_DYNAMIC_EUDEV` | udev, needed by the browser |
| `BR2_PACKAGE_MESA3D_GALLIUM_DRIVER_V3D`, `_VC4`, `_OPENGL_EGL`, `_OPENGL_ES` | GPU and display drivers |
| `BR2_PACKAGE_WPEWEBKIT`, `BR2_PACKAGE_WPEWEBKIT_MULTIMEDIA` | the web engine and media support |
| `BR2_PACKAGE_COG`, `BR2_PACKAGE_COG_PLATFORM_DRM` | kiosk launcher drawing on HDMI |
| `BR2_PACKAGE_DEJAVU` | Latin font |
| `BR2_TARGET_ROOTFS_EXT2_SIZE="1G"` | root filesystem size |
| `BR2_ROOTFS_OVERLAY="board/insa/overlay"` | adds our files |

4. Buildroot rejects spaces in `PATH`, which WSL adds from Windows. Remove them for the build session:
   ```bash
   export PATH=$(echo "$PATH" | tr ':' '\n' | grep -v ' ' | paste -sd:)
   ```
5. If your host GCC is 15 or newer, `host-unifdef` fails (C23 keyword `constexpr`). Use an older compiler:
   ```bash
   sudo apt install gcc-13 g++-13
   make HOSTCC=gcc-13 HOSTCXX=g++-13
   ```
6. Run `make olddefconfig`, check that the options above are still enabled (Buildroot silently drops an
   option whose dependency is missing), then run `make`. The first build takes hours because of WebKit.
7. The result is `output/images/sdcard.img`.

## Admin PIN

The default PIN in `overlay/opt/insa-queue/server.py` and `overlay/etc/init.d/S99insa` is `1234`.
**Change it before real use** (environment variable `ADMIN_PIN`).

## Flash and first boot

1. Turn on the phone hotspot: name `Mercy`, WPA2, 2.4 GHz.
2. Write the image to an SD card of 4 GB or more with Raspberry Pi Imager (Choose OS, Use custom).
3. Connect HDMI to the TV first, then power the Pi, and wait about 30 seconds.
4. Pages: `http://<pi-address>/join` for visitors, `http://<pi-address>/admin` for staff.
   The address is shown under the QR code on the TV.
5. If the TV stays black, connect by SSH and read `/tmp/kiosk.log` and `/tmp/insa.log`, or run `/root/insa-check.sh`.

## Problems solved during development

| Problem | Fix |
|---|---|
| Black screen instead of the logo (default renderer and DMA-BUF failed on a 4K TV) | Disable DMA-BUF rendering, use the GLES renderer |
| "Welcome to Buildroot" login on the TV | Removed the tty1 login from `inittab` |
| Voice clips silent (no MP3 parser, autoplay block, ALSA busy) | WAV clips played by a server-side worker |
| Laggy display (4K default, heavy animations) | Forced 1080p60, lighter page |
| Clock resets on power loss (no RTC battery) | Documented; DS3231 module planned |
| Build errors (GCC C23, PATH spaces, pipefail) | gcc-13, clean PATH, `\|\| true` |

## Known gaps in this snapshot (remove this section once fixed)

This folder is the overlay from the build PC. Some final edits were made directly on the Pi during testing
and still need to be copied back here from `/opt/insa-queue` and `/etc` on the Pi:

- the final `server.py` (server-side WAV voice playback)
- the final `S99kiosk` (GLES renderer and DMA-BUF settings)
- the `/etc/inittab` change that removes the tty1 login
- `insa-setup.sh`, the one-command build script

## Known limitations

- The admin PIN travels over plain HTTP with no attempt limit.
- The Wi-Fi password is stored in plain text in the image.
- The browser sandbox is disabled and SSH logs in as root.
- WebKit is heavy: use a Pi 4 with 2 GB or more (tested on 8 GB).
- No RTC battery, and the logo is only 512 px.
- Acceptance tests still to run: 24-hour soak, power-cut recovery, browser-kill restart, wrong-PIN rejection.

## Future work

Higher-resolution logo, hashed Wi-Fi key and PIN attempt limiting, hardware watchdog, DS3231 clock
module, call button or ticket printer, the Pi as its own access point, read-only root filesystem,
queue statistics.

## Documentation

- `docs/design-report.pdf`: the embedded design report (written before the final hardware tests, so its status section is out of date)
- `docs/presentation-slides.pdf`: the presentation
- `docs/beginner-build-guide.pdf`: a step-by-step beginner guide to the build

## Team

- Betel Yohannes
- Etsub Dessalegn
- Mihret Seifu
- Sara Feresebhat


INSA embedded systems team.
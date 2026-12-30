# mpy-iphone's UI: a shell and its apps.
#
#   shell.py      the loop: screen, touch, buttons, which app is in front
#   appkit.py     what an app is (the interface every app in apps/ follows)
#   bus.py        messages between apps and services
#   services.py   time, battery, Wi-Fi, GPS, system: published on the bus
#   look.py       the home screen's picture and colours; letters.py its lettering
#   ui.py         palette and widgets of the older panes
#   apps/         the apps, one module each; loaded when first shown
#   sim.py        scripted fingers and buttons for tools/sim.sh
#
# The home screen (apps/home.py) has the open apps; from it down for the status
# shade, up for all apps. Home: the home screen, twice: the app before.
# Power: sleep and wake, held 2 s power off.
import shell

shell.main()

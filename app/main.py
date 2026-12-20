# mpy-iphone's UI: a shell and its apps.
#
#   shell.py      the loop: screen, touch, buttons, which app is in front
#   appkit.py     what an app is (the interface every app in apps/ follows)
#   bus.py        messages between apps and services
#   services.py   time, battery, Wi-Fi, GPS, system: published on the bus
#   ui.py         the system panes' palette and widgets
#   apps/         the apps, one module each; loaded when first shown
#   sim.py        scripted fingers and buttons for tools/sim.sh
#
# Swipe sideways between the panes of the strip, down for the status shade,
# up for the launcher (hold an app there and drag it to arrange the strip).
# Power: sleep and wake, held 2 s power off. Home: the home pane.
import shell

shell.main()

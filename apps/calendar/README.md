# Calendar

What day it is comes first: the number and the weekday, large, stay at the top
whatever month is looked at below. Today, and nothing else, is red.

- **Month**: swipe it, tap a day. The top then says that day's weekday and how
  far away it is; a tap there, or on *Today*, leads back. Week numbers are ISO's.
- **List**: the chosen day's events, then what comes after them.
- **Year**: twelve months; tap one, swipe for the next year.
- **+**: a new event. A tap on an event changes or deletes it.
- **Icon**: today's weekday and number (`day` and `weekday` in
  `system/icons.py`; a system without them shows a plain tile).

Events are in `/data/var/calendar.json` on the phone (`store.py` says how).
The keyboard has no umlauts, and nothing reminds of an event. There is no
sync with another calendar yet.

```sh
apps/calendar/tests/test_store.py    # days, weeks and repeats, against Python's own
apps/calendar/bake/words.py          # draws words.bin anew: the large weekdays, the small numbers
```

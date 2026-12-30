# The message bus: how apps and services talk to each other. Everything runs
# in one process, so a message is a Python value handed to a callback.
#
#   import bus
#   bus.publish("gps", fix)                 # kept as the topic's last value
#   bus.publish("photo", path, retain=False)   # an event: nothing is kept
#   sub = bus.subscribe("gps", on_fix)      # on_fix(value); the last value at once
#   bus.unsubscribe(sub)
#   bus.last("gps")                         # the last value, or None
#
# - A topic keeps its last value: a subscriber that comes late (an app loaded
#   on demand) is told at once where things stand.
# - Callbacks are never called from inside publish() or subscribe(): messages
#   wait in a queue that the shell empties between two frames (pump()). A
#   callback may publish; that message is delivered in the same pump().
# - Subscriptions say who needs what. bus.demand(topic, wanted) is called
#   when a topic gets its first subscriber or loses its last one; services.py
#   starts and stops the hardware behind a topic with it.
#
# Apps subscribe through their context (appkit.py), which also pauses the
# subscriptions of an app that is not on the screen.
#
# From outside the process: the shell reads /run/bus, one message a line, the
# topic and then JSON or plain text (see shell.py).
#   echo 'shell reload' > /run/bus

_subs = {}       # topic -> [Sub]
_last = {}       # topic -> the last value published
_queue = []      # (Sub, value) waiting for pump()

demand = None    # demand(topic, wanted): set by services.py
on_error = None  # on_error(sub, exc): set by the shell; a callback failed

PUMP_MAX = 500   # messages one pump() delivers: two apps answering each
                 # other for ever must not stop the frames


class Sub:
    """One subscription: who is told what."""

    def __init__(self, topic, cb, owner=None):
        self.topic = topic
        self.cb = cb
        self.owner = owner    # whose it is (the shell names an app here)
        self.active = True


def subscribe(topic, cb, owner=None, replay=True):
    """Call cb(value) for every message on the topic from now on, and (unless
    replay is False) for the topic's last value. Returns the subscription."""
    sub = Sub(topic, cb, owner)
    subs = _subs.get(topic)
    if subs is None:
        subs = _subs[topic] = []
    subs.append(sub)
    if replay and topic in _last:
        _queue.append((sub, _last[topic]))
    if len(subs) == 1 and demand:
        demand(topic, True)
    return sub


def unsubscribe(sub):
    if not sub.active:
        return
    sub.active = False
    subs = _subs.get(sub.topic)
    if subs and sub in subs:
        subs.remove(sub)
        if not subs and demand:
            demand(sub.topic, False)


def publish(topic, value=None, retain=True):
    """Send value to the topic's subscribers. A retained message stays the
    topic's last value; an event (retain=False) is gone once delivered."""
    if retain:
        _last[topic] = value
    for sub in _subs.get(topic, ()):
        _queue.append((sub, value))


def forget(topic):
    """Drop the topic's last value: it would mislead who subscribes later."""
    _last.pop(topic, None)


def last(topic, default=None):
    return _last.get(topic, default)


def wanted(topic):
    """True while the topic has a subscriber."""
    return bool(_subs.get(topic))


def pending():
    return bool(_queue)


def pump():
    """Deliver what is waiting. Returns the number of messages delivered."""
    n = 0
    while _queue and n < PUMP_MAX:
        sub, value = _queue.pop(0)
        if not sub.active:
            continue
        n += 1
        try:
            sub.cb(value)
        except Exception as e:
            if on_error is None:
                raise
            on_error(sub, e)
    return n

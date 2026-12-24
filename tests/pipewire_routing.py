"""Run by pipewire.sh: does the card notice when PipeWire connects its streams to other devices?"""
import os
import subprocess
import sys
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from rfsound import audio_pulse  # noqa: E402

audio_pulse.WATCH_S = 1
pactl, popen = audio_pulse._pactl, subprocess.Popen
fails = 0


def check(name, ok, detail=""):
    global fails
    fails += not ok
    print("%-6s %s  %s" % ("ok" if ok else "FAILED", name, detail), flush=True)


def recorder(card):
    """Where what we transmit comes from"""
    numbers = dict(line.split("\t")[:2] for line in pactl("list", "short", "sources").splitlines())
    streams = audio_pulse._streams(pactl("list", "source-outputs"))
    return [numbers.get(d) for k, d in streams if k == ("pid", str(card._rec.pid))]


def links():
    """The same from PipeWire's own links, not from pactl, on which rfsound relies"""
    out, ours = set(), False
    for line in subprocess.run(["pw-link", "-l"], capture_output=True, text=True).stdout.splitlines():
        if not line.startswith(" "):
            ours = line.startswith("rfsound:input")
        elif ours and "|<-" in line:
            out.add(line.split("|<-")[1].strip().split(":")[0] + ".monitor")
    return sorted(out)


OURS = ["rfsound_tx.monitor"]
card = audio_pulse.PulseCard()
card.open()
check("connected to our own device", recorder(card) == links() == OURS, links())
time.sleep(4)
check("and stays open", card.alive())

number = [b.split("\n")[0] for b in pactl("list", "source-outputs").split("Source Output #")
          if 'process.id = "%d"' % card._rec.pid in b][0]
for tries in range(1, 9):                       # on a busy PC the session manager ignores a move now and then
    pactl("move-source-output", number, "desktop.monitor")
    time.sleep(0.3)
    if links() != OURS or not card.alive():
        break
    print("       move %d had no effect; pactl says %s, the links %s" % (tries, recorder(card), links()))
time.sleep(4)
check("moved to the desktop's sound: the card ends", not card.alive())
card.close()
card.open()
check("opened again, right", recorder(card) == OURS, recorder(card))
card.close()


# While a desktop starts, the session manager may see our recorder before the device it wants. WirePlumber 0.4 then
# connects it to the default device and leaves it there. Here the device really comes later
def late_pactl(*args):
    if args[0] == "load-module" and "sink_name=rfsound_tx" in args:
        args = ("load-module", "module-null-sink", "sink_name=other")
    return "" if args[:2] == ("set-sink-volume", "rfsound_tx") else pactl(*args)


def late_popen(cmd, **kw):
    p = popen(cmd, **kw)
    if cmd[0] == "parec":
        time.sleep(0.6)
        card._modules.append(pactl("load-module", "module-null-sink", "sink_name=rfsound_tx").strip())
    return p


audio_pulse._pactl, subprocess.Popen = late_pactl, late_popen
try:
    card.open()
    check("device comes late: ready only if right", recorder(card) == OURS, recorder(card))
except audio_pulse.AudioError as e:
    check("device comes late: not ready", True, e)
audio_pulse._pactl, subprocess.Popen = pactl, popen
card.close()
card.open()
check("the next try is right", recorder(card) == OURS, recorder(card))
card.close()
sys.exit(fails > 0)

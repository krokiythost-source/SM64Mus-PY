#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
sm64mus.py - MIDI <-> M64 converter (Super Mario 64 music sequences)

Python version of the SM64Mus idea (+ m64lab): no external dependencies, standard library only.

Examples:
    python sm64mus.py test_music.mid test_music_converted.m64
    python sm64mus.py test_music.mid out.m64 --style 34
    python sm64mus.py test.m64 test.mid --m64tomid
    python sm64mus.py bob.m64 bob.mp3 --m64tomp3 --style 34
    python sm64mus.py 03_level_grass.m64 grass.mp3 --sound-dir path/to/sound
    python sm64mus.py --list-styles
    python sm64mus.py --list-instruments 34

The direction is determined by the input file extension (.mid/.midi -> .m64,
.m64 -> .mid), or explicitly with the flags --mid2m64 / --m64tomid.
"""

import argparse
import array
import heapq
import json
import math
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import wave

# --------------------------------------------------------------------------
# Format constants
# --------------------------------------------------------------------------
TATUMS = 48            # ticks per quarter note in SM64 sequences
NOTE_BIAS = 21         # engine note index 0 = MIDI note 21 (A0)
PERC_INSTR = 0x7F      # "instrument" for percussion
MAX_LAYERS = 4         # layers (voices) per channel
MAX_CHANNELS = 16      # channels per sequence
MAX_VAR = 0x7FFF       # maximum for compressed u16 (delays)
DEFAULT_BEND_RANGE = 2     # standard General MIDI pitch bend range (semitones)
DEFAULT_VELOCITY_MAX = 100  # as in m64lab: velocity 0..127 -> 0..100

# --------------------------------------------------------------------------
# Styles (level instrument sets) - from NLSTUtils.cs (SM64Mus)
# key = NLST number (bank), value = (name, [instruments by index])
# --------------------------------------------------------------------------
STYLES = {
    11: ('Snow', ['Acoustic Guitar', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'French Horn', 'French Horn', 'French Horn', 'French Horn', 'Cymbal', 'Jingles']),
    12: ('[Unused]', ['Acoustic Guitar', 'Acoustic Guitar', 'Acoustic Guitar', 'Acoustic Guitar', 'Acoustic Guitar', 'Acoustic Guitar', 'Low Instrument?', 'Recorder', 'Recorder', 'Recorder', 'Recorder', 'Crash Cymbal', 'Snare Drum', 'Triangle and Cabasa', 'Triangle and Cabasa', 'Celesta']),
    13: ('Koopa the Quick, Slide levels', ['Banjo', 'Banjo', 'Fiddle', 'Fiddle', 'Whistle with vibrato', 'Piano', 'Acoustic Bass', 'Acoustic Bass', 'Acoustic Bass', 'Acoustic Bass', 'Cymbal', 'Crash Cymbal', 'Hand Clap and Snare Drum']),
    14: ('Inside the castle walls', ['Strings', 'Strings', 'Strings', 'Pizzicato String', 'Cello', 'Electric Piano', 'Electric Piano']),
    15: ('Shifting Sand Land/Lethal Lava Land', ['Percussion Loop', "Choir Ooh's", 'Sitar Drone notes', 'Sitar']),
    16: ('Haunted House', ['Low Haunting Wind', 'Low Haunting Wind', 'Low Cowbell', 'Low Cowbell', 'High Cowbell', 'High Cowbell', 'High Cowbell', 'High Cowbell', 'High Cowbell', 'High Cowbell']),
    17: ('Title Screen', ['Drum Machine Kick/Snare Split', 'Lead 8 (bass+lead)', 'Lead 8 (bass+lead)', 'Percussive Organ', 'Steel Drum', 'Brass', 'Slap Bass', 'Synth Voice', 'Electric Guitar (Clean)', 'Electric Guitar (Clean)', 'Closed/Open Hi-Hat', 'Crash Cymbal and Ride Cymbal', 'Snare Drum', 'Triangle and Cabasa']),
    18: ('Bowser Battle', ['Charang (Lead 5)', 'Overdriven Guitar', 'Overdriven Guitar', 'Orchestra Hit', 'Recorder', 'Recorder', 'Strings', 'Strings', 'Drum Sample', 'Drum Sample', 'Closed/Open Hi-Hat', 'Crash Cymbal and Ride Cymbal']),
    19: ('Jolly Roger Bay/Dire Dire Docks', ['Strings', 'Strings', 'Strings', 'Strings', 'Strings', 'Strings', 'Electric Bass', 'Electric Bass', 'Electric Bass', 'Electric Bass', 'Closed/Open Hi-Hat', 'Crash Cymbal and Ride Cymbal', 'Crash Cymbal and Ride Cymbal', 'Crash Cymbal and Ride Cymbal', 'Electric Piano', 'Electric Piano']),
    20: ("Piranha Plant's Sleeping Melody", ['Music Box', 'Music Box', 'Music Box', 'Music Box', 'Music Box']),
    21: ('Hazy Maze Cave', ['Melodic Tom', 'Triangle', 'Electric Bass', 'Slap Bass', 'Electric Bass (same as 2)', 'Acoustic Steel Guitar', 'Melodic Tom', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh']),
    22: ('Star Select', ['Pah', 'Pah']),
    23: ('Wing Cap', ['Acoustic Bass', 'Banjo', 'Strings', 'Strings', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Crash Cymbal', 'Cymbal', 'Triangle and Cabasa']),
    24: ('Metal Cap', ['Organ', 'Synth Bass', 'Saw Wave', 'Orchestra Hit', 'Orchestra Hit', 'Orchestra Hit', 'Orchestra Hit', 'Orchestra Hit', 'Orchestra Hit', 'Orchestra Hit', 'Cymbal', 'Cymbal', 'Triangle and Cabasa', 'Orchestral percussion', 'Drum Machine Kick and Snare split']),
    25: ('Bowser Course', ['Choir ooh', 'Trumpet', 'Strings', 'Siltar Drone note', 'Orchestra Hit', 'Percussion Loop', 'Trumpet', 'Choir ooh', 'Choir ooh', 'Choir ooh', 'Drum Sample', 'Crash Cymbal', 'Timpani']),
    26: ('Fanfares', ['Trumpet', 'Cello or low woodwind', 'French horn', 'Strings (Low?)', 'Trumpet', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Electric Piano', 'Timpani', 'Crash Cymbal', 'Drum Sample']),
    27: ('Boss Fight', ['Strings', 'Strings', 'French Horn', 'Trumpet', 'Strings', 'Strings', 'Strings', 'Timpani', 'Drum Sample', 'Drum Sample', 'Cymbal', 'Crash Cymbal']),
    28: ('Looping Stairs', ['Xylophone', 'Xylophone', 'Xylophone', 'Xylophone', 'Strings', 'Strings', 'Strings']),
    29: ('Final Bowser Battle', ['Church Organ', 'Church Organ', 'Church Organ', 'Church Organ', 'Church Organ', 'Choir ooh']),
    30: ('Unknown', ['Acoustic Guitar', 'Acoustic Guitar', 'Strings', 'Strings']),
    31: ('Star Catch?', ['Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Accordion', 'Bells', 'Snare Drum']),
    32: ('Toad', ['French Horn', 'French Horn', 'French Horn', 'French Horn', 'French Horn', 'French Horn', 'French Horn', 'French Horn', 'Strings']),
    33: ('Ghost Merry-Go-Round', ['Accordion', 'Accordion', 'Accordion', 'Electric piano']),
    34: ('Bob-Omb Battlefield', ['Brass', 'Brass', 'Brass', 'Brass', 'Brass', 'Brass', 'Slap Bass', 'Synth Voice', 'Electric Guitar (Muted)', 'Electric Guitar (Muted)', 'Open/Closed Hi-Hat', 'Crash Cymbal and Ride Cymbal']),
    35: ('Unknown', ['Strings', 'Strings', 'Strings', 'Strings', 'Strings', 'Electric Piano', 'Electric Piano', 'Acoustic Guitar']),
    36: ('File Select', ['Pan Flute', 'Pan Flute', 'Strings', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh', 'Choir Ooh']),
    37: ('Ending Credits', ['Accordion', 'Slap Bass', 'Electric Guitar (Jazz)', 'Electric Piano', 'Grand Piano', 'French Horn', 'Pan Flute', 'Strings', 'Electric Piano', 'Electric Piano', 'Closed/Open Hi-Hat', 'Crash Cymbal and Ride Cymbal', 'Triangle and Cabasa', 'Triangle and Cabasa', 'Accordion', 'Grand Piano']),
}

# SM64 percussion table (indices = notes of the 0x7F percussion "instrument")
PERC_NAMES = (["Kick Drum"] + ["Kick Drum +%d" % i for i in range(1, 37)]
              + ["Drum Stick", "Snare", "Snare", "Snare"]
              + ["Tom Drum"] + ["Tom Drum +%d" % i for i in range(1, 13)]
              + ["Tambourine"] + ["Tambourine +%d" % i for i in range(1, 8)]
              + ["Low Bongo"] + ["Low Bongo +%d" % i for i in range(1, 8)]
              + ["High Bongo", "High Bongo +1"]
              + ["Conga"] + ["Conga +%d" % i for i in range(1, 12)]
              + ["Claves"])

GM_NAMES = [
    "Acoustic Grand Piano", "Bright Acoustic Piano", "Electric Grand Piano", "Honky-tonk Piano",
    "Electric Piano 1", "Electric Piano 2", "Harpsichord", "Clavinet",
    "Celesta", "Glockenspiel", "Music Box", "Vibraphone", "Marimba", "Xylophone", "Tubular Bells", "Dulcimer",
    "Drawbar Organ", "Percussive Organ", "Rock Organ", "Church Organ", "Reed Organ", "Accordion", "Harmonica",
    "Tango Accordion",
    "Acoustic Guitar (nylon)", "Acoustic Guitar (steel)", "Electric Guitar (jazz)", "Electric Guitar (clean)",
    "Electric Guitar (muted)", "Overdriven Guitar", "Distortion Guitar", "Guitar Harmonics",
    "Acoustic Bass", "Electric Bass (finger)", "Electric Bass (pick)", "Fretless Bass", "Slap Bass 1",
    "Slap Bass 2", "Synth Bass 1", "Synth Bass 2",
    "Violin", "Viola", "Cello", "Contrabass", "Tremolo Strings", "Pizzicato Strings", "Orchestral Harp", "Timpani",
    "String Ensemble 1", "String Ensemble 2", "Synth Strings 1", "Synth Strings 2", "Choir Aahs", "Voice Oohs",
    "Synth Voice", "Orchestra Hit",
    "Trumpet", "Trombone", "Tuba", "Muted Trumpet", "French Horn", "Brass Section", "Synth Brass 1",
    "Synth Brass 2",
    "Soprano Sax", "Alto Sax", "Tenor Sax", "Baritone Sax", "Oboe", "English Horn", "Bassoon", "Clarinet",
    "Piccolo", "Flute", "Recorder", "Pan Flute", "Blown Bottle", "Shakuhachi", "Whistle", "Ocarina",
    "Lead 1 (square)", "Lead 2 (sawtooth)", "Lead 3 (calliope)", "Lead 4 (chiff)", "Lead 5 (charang)",
    "Lead 6 (voice)", "Lead 7 (fifths)", "Lead 8 (bass + lead)",
    "Pad 1 (new age)", "Pad 2 (warm)", "Pad 3 (polysynth)", "Pad 4 (choir)", "Pad 5 (bowed)", "Pad 6 (metallic)",
    "Pad 7 (halo)", "Pad 8 (sweep)",
    "FX 1 (rain)", "FX 2 (soundtrack)", "FX 3 (crystal)", "FX 4 (atmosphere)", "FX 5 (brightness)",
    "FX 6 (goblins)", "FX 7 (echoes)", "FX 8 (sci-fi)",
    "Sitar", "Banjo", "Shamisen", "Koto", "Kalimba", "Bagpipe", "Fiddle", "Shanai",
    "Tinkle Bell", "Agogo", "Steel Drums", "Woodblock", "Taiko Drum", "Melodic Tom", "Synth Drum",
    "Reverse Cymbal",
    "Guitar Fret Noise", "Breath Noise", "Seashore", "Bird Tweet", "Telephone Ring", "Helicopter", "Applause",
    "Gunshot",
]

# --------------------------------------------------------------------------
# Mapping "SM64 instrument name" -> General MIDI programs
# (rules are checked in order; the first match wins)
# --------------------------------------------------------------------------
_R = range
_GM_RULES = [
    ("charang", [84]),
    ("lead", list(_R(80, 88))),
    ("saw", [81]),
    ("electric guitar (muted)", [28]),
    ("electric guitar (clean)", [27]),
    ("electric guitar (jazz)", [26]),
    ("overdriven guitar", [29, 30]),
    ("steel guitar", [25]),
    ("acoustic guitar", [24, 25]),
    ("guitar", list(_R(24, 32))),
    ("slap bass", [36, 37]),
    ("synth bass", [38, 39]),
    ("electric bass", [33, 34, 35]),
    ("acoustic bass", [32]),
    ("bass", list(_R(32, 40))),
    ("electric piano", [4, 5]),
    ("grand piano", [0, 1, 2, 3]),
    ("piano", list(_R(0, 8))),
    ("celesta", [8]),
    ("music box", [10]),
    ("xylophone", [13]),
    ("bells", [14, 9, 11]),
    ("steel drum", [114]),
    ("jingles", [112, 113]),
    ("percussive organ", [17]),
    ("church organ", [19, 20]),
    ("organ", list(_R(16, 21))),
    ("accordion", [21, 22, 23]),
    ("pizzicato", [45]),
    ("cello", [42]),
    ("fiddle", [40, 110]),
    ("strings", [48, 49, 50, 51, 44, 40, 41, 42, 43, 46]),
    ("choir", [52, 53, 54]),
    ("synth voice", [54, 53, 52]),
    ("orchestra hit", [55]),
    ("french horn", [60]),
    ("trumpet", [56, 59]),
    ("brass", [61, 62, 63, 57, 58]),
    ("pan flute", [75]),
    ("recorder", [74]),
    ("whistle", [78]),
    ("flute", [73, 72, 74]),
    ("banjo", [105]),
    ("sitar", [104]),
    ("timpani", [47]),
    ("melodic tom", [117]),
    ("cowbell", [113, 115]),
    ("wind", list(_R(122, 128))),
    ("triangle", [112]),
    ("cymbal", [119]),
    ("hi-hat", [119]),
    ("snare", [118, 115]),
    ("drum", [115, 116, 117, 118]),
    ("percussion", [47, 112, 113, 114, 115, 116, 117, 118]),
]

# If there is no exact match: preferred words for each GM family (program // 8)
_FAMILY_PREF = [
    ["piano", "celesta", "music box", "bells"],                         # 0 piano
    ["music box", "xylophone", "bells", "celesta", "triangle"],         # 1 chromatic percussion
    ["organ", "accordion"],                                              # 2 organs
    ["guitar"],                                                          # 3 guitars
    ["bass"],                                                            # 4 basses
    ["strings", "cello", "fiddle"],                                      # 5 strings
    ["strings", "choir", "orchestra hit", "brass"],                      # 6 ensembles
    ["brass", "trumpet", "french horn"],                                 # 7 brass
    ["accordion", "recorder", "flute", "french horn"],                   # 8 reeds
    ["flute", "recorder", "pan flute", "whistle"],                       # 9 pipes
    ["lead", "saw", "brass", "electric piano", "piano"],                 # 10 synth leads
    ["strings", "choir", "organ", "synth voice"],                        # 11 synth pads
    ["choir", "synth voice", "wind", "strings"],                         # 12 synth effects
    ["banjo", "sitar", "accordion", "fiddle", "guitar"],                 # 13 ethnic
    ["music box", "xylophone", "bells", "steel drum", "triangle"],       # 14 percussive
    ["wind"],                                                            # 15 sound effects
]


def gm_set(name):
    n = name.lower()
    for key, progs in _GM_RULES:
        if key in n:
            return progs
    return []


def pick_instrument(style_id, program):
    """Picks the style instrument index for a General MIDI program."""
    names = STYLES[style_id][1]
    sets = [gm_set(n) for n in names]
    cands = [(len(s), i) for i, s in enumerate(sets) if program in s]
    if cands:
        return min(cands)[1]
    fam = program // 8
    cands = [(min(abs(program - p) for p in s), i) for i, s in enumerate(sets)
             if s and any(p // 8 == fam for p in s)]
    if cands:
        return min(cands)[1]
    for kw in _FAMILY_PREF[fam]:
        for i, n in enumerate(names):
            if kw in n.lower():
                return i
    return 0


def representative_program(style_id, inst):
    """GM program for a style instrument (reverse mapping for m64 -> mid)."""
    names = STYLES[style_id][1]
    if inst < len(names):
        s = gm_set(names[inst])
        if s:
            return s[0]
    return 0


# GM percussion -> SM64 percussion table indices (approximate)
GM_DRUM = {
    35: 0, 36: 0, 37: 37, 38: 39, 39: 38, 40: 40,
    41: 41, 43: 43, 45: 46, 47: 48, 48: 50, 50: 52,
    42: 54, 44: 55, 46: 56, 51: 57, 53: 58, 49: 59, 57: 60, 52: 60, 59: 57, 55: 61,
    54: 54, 56: 72, 58: 61, 60: 70, 61: 62, 62: 74, 63: 72, 64: 76,
    65: 62, 66: 64, 67: 71, 68: 70, 69: 54, 70: 54, 71: 54, 72: 54, 73: 54, 74: 54,
    75: 84, 76: 84, 77: 84, 80: 54, 81: 54,
}
DEFAULT_DRUM = 54


def _build_perc_reverse():
    rev = {}
    keys = sorted(GM_DRUM)
    for idx in range(len(PERC_NAMES)):
        best = min(keys, key=lambda k: (abs(GM_DRUM[k] - idx), k))
        rev[idx] = best
    rev[0] = 36
    return rev


PERC_TO_GM = _build_perc_reverse()


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def var_bytes(v):
    """Engine compressed u16: <128 - one byte, otherwise two bytes (0x8000 | v)."""
    v = max(0, min(int(v), MAX_VAR))
    if v < 0x80:
        return bytes([v])
    return bytes([0x80 | (v >> 8), v & 0xFF])


def delay_cmd(v):
    """Delay command 0xFD (several if necessary)."""
    out = bytearray()
    while v > 0:
        d = min(v, MAX_VAR)
        out.append(0xFD)
        out += var_bytes(d)
        v -= d
    return bytes(out)


def print_styles():
    print("Available styles (number = NLST bank number):")
    for sid in sorted(STYLES):
        print("  %2d  %s" % (sid, STYLES[sid][0]))


def print_instruments(style_id):
    name, insts = STYLES[style_id]
    print("Style %d: %s" % (style_id, name))
    for i, n in enumerate(insts):
        print("  [%2d] %s" % (i, n))


def ask_style(allow_skip=False):
    print_styles()
    while True:
        try:
            s = input("\nEnter the style number%s and press Enter: "
                      % (" (or just Enter - no style)" if allow_skip else "")).strip()
        except EOFError:
            raise SystemExit("\nNo style selected (no input). Use the --style N option.")
        if not s and allow_skip:
            return None
        if s.isdigit() and int(s) in STYLES:
            return int(s)
        print("No such style: %r" % s)


# --------------------------------------------------------------------------
# Reading / writing MIDI
# --------------------------------------------------------------------------
class MidiData(object):
    def __init__(self):
        self.ppq = 480
        self.events = []     # (tick, prio, kind, ch, a, b)
        self.end_tick = 0
        self.names = {}


def read_midi(path):
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"MThd":
        raise SystemExit("Error: %s is not a MIDI file" % path)
    hlen = struct.unpack(">I", data[4:8])[0]
    fmt, ntrk, div = struct.unpack(">HHH", data[8:14])
    if div & 0x8000:
        raise SystemExit("Error: MIDI with SMPTE timing is not supported")
    md = MidiData()
    md.ppq = div or 480
    pos = 8 + hlen
    order = 0
    for t in range(ntrk):
        if data[pos:pos + 4] != b"MTrk":
            break
        ln = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        p = pos + 8
        end = min(p + ln, len(data))
        pos = p + ln
        tick = 0
        running = None
        try:
            while p < end:
                d = 0
                while True:
                    b = data[p]
                    p += 1
                    d = (d << 7) | (b & 0x7F)
                    if not b & 0x80:
                        break
                tick += d
                b = data[p]
                if b >= 0x80:
                    status = b
                    p += 1
                    if status < 0xF0:
                        running = status
                else:
                    status = running
                    if status is None:
                        break
                if status == 0xFF:
                    mtype = data[p]
                    p += 1
                    ln2 = 0
                    while True:
                        b = data[p]
                        p += 1
                        ln2 = (ln2 << 7) | (b & 0x7F)
                        if not b & 0x80:
                            break
                    payload = data[p:p + ln2]
                    p += ln2
                    if mtype == 0x51 and len(payload) == 3:
                        us = (payload[0] << 16) | (payload[1] << 8) | payload[2]
                        order += 1
                        md.events.append((tick, 1, "tempo", 0, us, order))
                    elif mtype == 0x2F:
                        md.end_tick = max(md.end_tick, tick)
                    elif mtype == 0x03 and t not in md.names:
                        md.names[t] = payload.decode("latin-1", "replace")
                elif status in (0xF0, 0xF7):
                    ln2 = 0
                    while True:
                        b = data[p]
                        p += 1
                        ln2 = (ln2 << 7) | (b & 0x7F)
                        if not b & 0x80:
                            break
                    p += ln2
                    running = None
                else:
                    kind = status & 0xF0
                    ch = status & 0x0F
                    if kind in (0xC0, 0xD0):
                        a = data[p]
                        p += 1
                        bb = 0
                    else:
                        a = data[p]
                        bb = data[p + 1]
                        p += 2
                    order += 1
                    if kind == 0x90 and bb > 0:
                        md.events.append((tick, 2, "on", ch, a, bb))
                    elif kind == 0x80 or kind == 0x90:
                        md.events.append((tick, 0, "off", ch, a, 0))
                    elif kind == 0xB0:
                        md.events.append((tick, 1, "cc", ch, a, bb))
                    elif kind == 0xC0:
                        md.events.append((tick, 1, "pc", ch, a, 0))
                    elif kind == 0xE0:
                        md.events.append((tick, 1, "pb", ch, a | (bb << 7), 0))
        except IndexError:
            pass
        md.end_tick = max(md.end_tick, tick)
    md.events.sort(key=lambda e: (e[0], e[1]))
    return md


def _vlq(v):
    out = [v & 0x7F]
    v >>= 7
    while v:
        out.append(0x80 | (v & 0x7F))
        v >>= 7
    return bytes(reversed(out))


class MidiTrackWriter(object):
    def __init__(self):
        self.ev = []   # (tick, order, bytes)
        self.n = 0

    def add(self, tick, data, prio=1):
        self.n += 1
        self.ev.append((tick, prio, self.n, bytes(data)))

    def meta(self, tick, mtype, payload):
        self.add(tick, bytes([0xFF, mtype]) + _vlq(len(payload)) + payload, 0)

    def render(self, end_tick):
        self.ev.sort(key=lambda e: (e[0], e[1], e[2]))
        out = bytearray()
        last = 0
        for tick, _, _, data in self.ev:
            out += _vlq(tick - last) + data
            last = tick
        out += _vlq(max(0, end_tick - last)) + b"\xFF\x2F\x00"
        return b"MTrk" + struct.pack(">I", len(out)) + bytes(out)


def write_midi(path, ppq, tracks, end_tick):
    body = b"".join(t.render(end_tick) for t in tracks)
    hdr = b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), ppq)
    with open(path, "wb") as f:
        f.write(hdr + body)


# --------------------------------------------------------------------------
# MIDI -> M64
# --------------------------------------------------------------------------
class Note(object):
    __slots__ = ("start", "end", "idx", "vel")

    def __init__(self, start, end, idx, vel):
        self.start, self.end, self.idx, self.vel = start, end, idx, vel


class ChanData(object):
    def __init__(self, ch):
        self.ch = ch
        self.notes = []        # (start, end, midi_note, vel) in ticks of 48
        self.prog = []         # (tick, program)
        self.cc7 = []
        self.cc10 = []
        self.cc91 = []
        self.bend = []


def assign_layers(notes, warn):
    """Distributes notes across layers (up to 4 voices per channel)."""
    layers = [[] for _ in range(MAX_LAYERS)]
    dropped = 0
    for n in sorted(notes, key=lambda x: (x.start, -x.idx)):
        placed = False
        for lay in layers:
            if not lay or lay[-1].end <= n.start:
                lay.append(n)
                placed = True
                break
        if placed:
            continue
        # no free layer: truncate the note that started earliest
        cand = min((l for l in layers if l and l[-1].start < n.start),
                   key=lambda l: l[-1].start, default=None)
        if cand is not None:
            cand[-1].end = max(cand[-1].start + 1, n.start)
            if cand[-1].end <= n.start:
                cand.append(n)
                continue
        dropped += 1
    if dropped:
        warn("  notes lost due to exceeding %d voices per channel: %d" % (MAX_LAYERS, dropped))
    return [l for l in layers if l]


def encode_layer(layer, vel_max):
    b = bytearray()
    pos = 0
    last_delay = -1
    group = 0
    for k, n in enumerate(layer):
        gap = n.start - pos
        while gap > 0:
            d = min(gap, MAX_VAR)
            b.append(0xC0)
            b += var_bytes(d)
            gap -= d
            pos += d
        nxt = layer[k + 1].start if k + 1 < len(layer) else n.end
        slot = max(1, min(nxt - n.start, MAX_VAR))
        length = max(1, min(n.end - n.start, slot))
        gate = int(round((slot - length) * 256.0 / slot))
        if length < slot and gate == 0:
            gate = 1
        gate = min(gate, 255)
        grp = 64 if n.idx >= 64 else 0
        if grp != group:
            b += bytes([0xC2, grp])
            group = grp
        nb = n.idx - grp
        vel = max(1, min(127, int(round(n.vel / 127.0 * vel_max))))
        if slot == last_delay:
            b += bytes([0x80 | nb, vel, gate])
        elif gate == 0:
            b += bytes([0x40 | nb]) + var_bytes(slot) + bytes([vel])
        else:
            b += bytes([nb]) + var_bytes(slot) + bytes([vel, gate])
        last_delay = slot
        pos += slot
    b.append(0xFF)
    return bytes(b)


def midi_to_m64(in_path, out_path, style, overrides, opt, log):
    md = read_midi(in_path)
    ppq = md.ppq

    def conv(t):
        return (t * TATUMS + ppq // 2) // ppq

    chans = {}
    open_notes = {}
    tempos = {}
    last_note_end = 0
    for tick, _, kind, ch, a, b in md.events:
        t = conv(tick)
        if kind == "tempo":
            tempos[t] = int(round(60000000.0 / a)) if a else 120
            continue
        c = chans.setdefault(ch, ChanData(ch))
        if kind == "on":
            open_notes.setdefault((ch, a), []).append((t, b))
        elif kind == "off":
            lst = open_notes.get((ch, a))
            if lst:
                s, v = lst.pop(0)
                e = max(t, s + 1)
                c.notes.append((s, e, a, v))
                last_note_end = max(last_note_end, e)
        elif kind == "cc":
            if a == 7:
                c.cc7.append((t, b))
            elif a == 10:
                c.cc10.append((t, b))
            elif a == 91:
                c.cc91.append((t, b))
        elif kind == "pc":
            c.prog.append((t, a))
        elif kind == "pb":
            c.bend.append((t, a))
    end_conv = conv(md.end_tick)
    for (ch, a), lst in open_notes.items():
        for s, v in lst:
            e = max(end_conv, s + 1)
            chans.setdefault(ch, ChanData(ch)).notes.append((s, e, a, v))
            last_note_end = max(last_note_end, e)
    total = max(end_conv, last_note_end, 1)

    used = [c for c in chans.values() if c.notes]
    if not used:
        raise SystemExit("No notes in the MIDI.")
    used.sort(key=lambda c: c.ch)
    if len(used) > MAX_CHANNELS:
        keep = sorted(sorted(used, key=lambda c: -len(c.notes))[:MAX_CHANNELS], key=lambda c: c.ch)
        log("Warning: %d channels, M64 fits %d - extra ones dropped." % (len(used), MAX_CHANNELS))
        used = keep

    # ----- tempo -----
    tempo_list = sorted((t, max(1, min(255, bpm))) for t, bpm in tempos.items() if t < total)
    if not tempo_list or tempo_list[0][0] > 0:
        tempo_list.insert(0, (0, 120))

    # ----- channels -----
    m64_channels = []
    info = []
    shifted = 0
    for ci, c in enumerate(used):
        is_drum = (c.ch == 9)
        first_start = min(n[0] for n in c.notes)
        progs = sorted(c.prog)
        prog0 = 0
        if progs:
            before = [p for t, p in progs if t <= first_start]
            prog0 = before[-1] if before else progs[0][1]

        forced = overrides["midi"].get(c.ch + 1)
        if is_drum:
            inst = PERC_INSTR
            label = "Percussion (GM) -> SM64 percussion"
        else:
            inst = forced if forced is not None else pick_instrument(style, prog0)
            names = STYLES[style][1]
            label = "GM %d %s -> [%d] %s" % (prog0, GM_NAMES[prog0], inst,
                                             names[inst] if inst < len(names) else "?")
        info.append((c.ch + 1, len(c.notes), label))

        notes = []
        for s, e, midi_note, v in c.notes:
            if is_drum:
                idx = GM_DRUM.get(midi_note, DEFAULT_DRUM)
            else:
                idx = midi_note - NOTE_BIAS
                while idx < 0:
                    idx += 12
                    shifted += 1
            notes.append(Note(s, e, idx, v))
        layers = assign_layers(notes, log)

        ev = {}

        def put(t, code, val):
            if t < total:
                ev.setdefault(t, {})[code] = val

        for t, v in c.cc7:
            put(t, 0xDF, min(127, v))
        for t, v in c.cc10:
            put(t, 0xDD, int(round(v / 127.0 * 126)) + 1)
        for t, v in c.cc91:
            put(t, 0xD4, min(127, v))
        scale = opt.bend_range / 12.0
        for t, v in c.bend:
            sb = int(round((v - 8192) / 8192.0 * scale * 127))
            put(t, 0xD3, max(-127, min(127, sb)) & 0xFF)
        if not is_drum and forced is None:
            for t, p in progs:
                if t > first_start:
                    put(t, 0xC1, pick_instrument(style, p))
        m64_channels.append((inst, layers, ev))

    if shifted:
        log("Warning: %d notes below A0 were raised by octave(s) (format limitation)." % shifted)

    # ----- file assembly -----
    out = bytearray()
    n = len(m64_channels)
    out += bytes([0xD3, opt.mute_bhv & 0xFF])
    out += bytes([0xD7, ((1 << n) - 1) >> 8, ((1 << n) - 1) & 0xFF])
    chan_ptr = []
    for i in range(n):
        out.append(0x90 | i)
        chan_ptr.append(len(out))
        out += b"\x00\x00"
    out += bytes([0xDB, opt.master_volume & 0xFF])
    last = 0
    for t, bpm in tempo_list:
        if t > last:
            out += delay_cmd(t - last)
            last = t
        out += bytes([0xDD, bpm])
    if total > last:
        out += delay_cmd(total - last)
    out.append(0xFF)

    layer_blocks = []   # (pointer position, layer bytes)
    for i, (inst, layers, ev) in enumerate(m64_channels):
        struct.pack_into(">H", out, chan_ptr[i], len(out))
        out.append(0xC4)  # large notes: notes have velocity and gate
        for l, lay in enumerate(layers):
            out.append(0x90 | l)
            layer_blocks.append((len(out), encode_layer(lay, opt.velocity_max)))
            out += b"\x00\x00"
        init = {0xC1: inst, 0xD4: 0, 0xD3: 0, 0xDD: 0x40, 0xDF: 127}
        init.update(ev.pop(0, {}))
        for code in (0xC1, 0xD4, 0xD3, 0xDD, 0xDF):
            out += bytes([code, init[code]])
        state = dict(init)
        last = 0
        for t in sorted(ev):
            cmds = [(c_, v_) for c_, v_ in ev[t].items() if state.get(c_) != v_]
            if not cmds:
                continue
            if t > last:
                out += delay_cmd(t - last)
                last = t
            for c_, v_ in cmds:
                out += bytes([c_, v_])
                state[c_] = v_
        if total > last:
            out += delay_cmd(total - last)
        out.append(0xFF)
    for ptr_pos, blob in layer_blocks:
        struct.pack_into(">H", out, ptr_pos, len(out))
        out += blob

    if len(out) > 0xFFFF:
        raise SystemExit("Error: the resulting M64 is larger than 64 KB (%d bytes)." % len(out))
    with open(out_path, "wb") as f:
        f.write(out)

    log("\nChannels:")
    for mch, cnt, label in info:
        log("  MIDI channel %2d  notes: %4d  %s" % (mch, cnt, label))
    log("\nDone: %s (%d bytes, %d channels, %d ticks = %.1f bars of 4/4)"
        % (out_path, len(out), n, total, total / 192.0))


# --------------------------------------------------------------------------
# M64 -> MIDI
# --------------------------------------------------------------------------
class _Script(object):
    def __init__(self, kind, pc, level, ch=0, idx=0):
        self.kind = kind
        self.pc = pc
        self.level = level
        self.ch = ch
        self.idx = idx
        self.stack = []
        self.loops = []
        self.value = 0
        self.done = False
        # layer
        self.trans = 0
        self.short_vel = 100
        self.note_dur = 0
        self.pp = 0
        self.short_pp = 0
        self.inst = None


class _ChanState(object):
    def __init__(self):
        self.inst = 0
        self.large = False
        self.trans = 0
        self.layers = {}
        self.events = []    # (tick, kind, value)
        self.notes = []     # [start, end, idx, vel, inst]
        self.script = None
        self.end = None


def parse_m64(data, opt, warn):
    n = len(data)
    chans = {}
    tempos = []
    heap = []
    counter = [0]
    state = {"end": None, "seq_trans": 0}
    loops_warned = set()

    def push(t, s):
        counter[0] += 1
        heapq.heappush(heap, (t, s.level, counter[0], s))

    def rd8(s):
        if s.pc >= n:
            raise IndexError
        v = data[s.pc]
        s.pc += 1
        return v

    def rd16(s):
        return (rd8(s) << 8) | rd8(s)

    def rdvar(s):
        v = rd8(s)
        if v & 0x80:
            v = ((v & 0x7F) << 8) | rd8(s)
        return v

    def common(s, cmd, start, now):
        """Common flow-control commands. Returns True if the command was handled."""
        if cmd == 0xFC:
            a = rd16(s)
            s.stack.append(("c", s.pc))
            s.pc = a
        elif cmd == 0xF8:
            cnt = rd8(s) or 256
            s.stack.append(("l", s.pc, cnt))
        elif cmd == 0xF7:
            if s.stack and s.stack[-1][0] == "l":
                _, ret, cnt = s.stack[-1]
                cnt -= 1
                if cnt:
                    s.stack[-1] = ("l", ret, cnt)
                    s.pc = ret
                else:
                    s.stack.pop()
        elif cmd == 0xFB:
            a = rd16(s)
            if a <= start and not s.stack:
                if (s.kind, s.ch, s.idx) not in loops_warned:
                    loops_warned.add((s.kind, s.ch, s.idx))
                    warn("  loop found (backward jump) in script '%s' - played once" % s.kind)
                s.done = True
            else:
                s.pc = a
        elif cmd in (0xFA, 0xF9, 0xF5):
            a = rd16(s)
            if (cmd == 0xFA and s.value == 0) or (cmd == 0xF9 and s.value < 0) \
                    or (cmd == 0xF5 and s.value >= 0):
                if a > start:
                    s.pc = a
        elif cmd == 0xF6:
            if s.stack:
                s.stack.pop()
        elif cmd == 0xFF:
            if s.stack:
                kind = s.stack.pop()
                if kind[0] == "c":
                    s.pc = kind[1]
                else:
                    s.done = True
            else:
                s.done = True
        else:
            return False
        return True

    def step_seq(s, now):
        while not s.done:
            if s.pc >= n:
                s.done = True
                break
            start = s.pc
            cmd = rd8(s)
            if cmd == 0xFE:
                return now + 1
            if cmd == 0xFD:
                d = rdvar(s)
                if d:
                    return now + d
                continue
            if common(s, cmd, start, now):
                continue
            if cmd == 0xDD:
                tempos.append((now, rd8(s)))
            elif cmd in (0xD3, 0xDB, 0xD9, 0xD5, 0xD0, 0xCC, 0xC9, 0xC8, 0xDC, 0xF2, 0xF3, 0xF4):
                rd8(s)
            elif cmd == 0xDF:
                v = rd8(s)
                state["seq_trans"] = v - 256 if v > 127 else v
            elif cmd == 0xDE:
                v = rd8(s)
                state["seq_trans"] += v - 256 if v > 127 else v
            elif cmd in (0xD7, 0xD6, 0xD2, 0xD1):
                rd16(s)
            elif cmd == 0xDA:
                rd8(s)
                rd16(s)
            elif cmd == 0xC7:
                rd8(s)
                rd16(s)
            elif cmd in (0xD4, 0xF0, 0xF1):
                pass
            elif 0x90 <= cmd <= 0x9F:
                addr = rd16(s)
                c = chans.setdefault(cmd & 0xF, _ChanState())
                cs = _Script("chan", addr, 1, cmd & 0xF)
                c.script = cs
                push(now, cs)
            elif 0xA0 <= cmd <= 0xAF or (cmd & 0xF0) in (0x10, 0x20, 0x40, 0x60):
                pass
            elif (cmd & 0xF0) in (0x00, 0x50, 0x70, 0x80):
                pass
            elif (cmd & 0xF0) == 0xB0:
                rd8(s)
                rd16(s)
            else:
                warn("  unknown sequence command 0x%02X at address 0x%04X - parsing stopped" % (cmd, start))
                s.done = True
        return None

    def close_channel(c, now):
        for nt in c.notes:
            if nt[1] > now:
                nt[1] = max(nt[0] + 1, now)

    def step_chan(s, now):
        c = chans[s.ch]
        while not s.done:
            if s.pc >= n:
                s.done = True
                break
            start = s.pc
            cmd = rd8(s)
            if cmd == 0xFE:
                return now + 1
            if cmd == 0xFD:
                d = rdvar(s)
                if d:
                    return now + d
                continue
            if common(s, cmd, start, now):
                continue
            if cmd == 0xC1:
                c.inst = rd8(s)
                c.events.append((now, "inst", c.inst))
            elif cmd == 0xC4:
                c.large = True
            elif cmd == 0xC3:
                c.large = False
            elif cmd == 0xDF:
                c.events.append((now, "vol", rd8(s)))
            elif cmd == 0xDD:
                c.events.append((now, "pan", rd8(s)))
            elif cmd == 0xD3:
                v = rd8(s)
                c.events.append((now, "bend", v - 256 if v > 127 else v))
            elif cmd == 0xD4:
                c.events.append((now, "rev", rd8(s)))
            elif cmd == 0xDB:
                c.trans = rd8(s)
            elif 0x90 <= cmd <= 0x9F:
                addr = rd16(s)
                li = cmd & 0xF
                if li < MAX_LAYERS:
                    ls = _Script("layer", addr, 2, s.ch, li)
                    c.layers[li] = ls
                    push(now, ls)
            elif (cmd & 0xF0) == 0xA0:
                c.layers.pop(cmd & 0xF, None)
            elif cmd in (0xE0, 0xDC, 0xD9, 0xD8, 0xD7, 0xE3, 0xD6, 0xC6, 0xC8, 0xC9, 0xCA, 0xCC,
                         0xCD, 0xD0, 0xD1, 0xD2, 0xE5, 0xE9, 0xF2):
                rd8(s)
            elif cmd in (0xC2, 0xDA, 0xDE, 0xCB, 0xCE, 0xCF):
                rd16(s)
            elif cmd == 0xC7:
                rd8(s)
                rd16(s)
            elif cmd in (0xE2, 0xE1):
                rd8(s)
                rd8(s)
                rd8(s)
            elif cmd in (0xC0, 0xC5, 0xF0, 0xF1):
                pass
            elif cmd < 0xC0:
                hi = cmd & 0xF0
                if hi == 0x10:
                    rd16(s)
                elif hi in (0x30, 0x40):
                    rd8(s)
            else:
                warn("  unknown channel command 0x%02X (channel %d, address 0x%04X) - channel stopped"
                     % (cmd, s.ch, start))
                s.done = True
        c.end = now
        close_channel(c, now)
        return None

    def step_layer(s, now):
        c = chans[s.ch]
        while not s.done:
            if c.layers.get(s.idx) is not s or (c.end is not None and now >= c.end):
                s.done = True
                break
            if s.pc >= n:
                s.done = True
                break
            start = s.pc
            cmd = rd8(s)
            if cmd == 0xC0:
                d = rdvar(s)
                if d:
                    return now + d
                continue
            if cmd < 0xC0:
                sem = cmd & 0x3F
                typ = cmd & 0xC0
                if c.large:
                    if typ == 0x00:
                        d = rdvar(s)
                        vel = rd8(s)
                        dur = rd8(s)
                        s.pp = d
                    elif typ == 0x40:
                        d = rdvar(s)
                        vel = rd8(s)
                        dur = 0
                        s.pp = d
                    else:
                        d = s.pp
                        vel = rd8(s)
                        dur = rd8(s)
                    s.note_dur = dur
                else:
                    if typ == 0x00:
                        d = rdvar(s)
                        s.pp = d
                    elif typ == 0x40:
                        d = s.short_pp
                    else:
                        d = s.pp
                    vel = s.short_vel
                    dur = s.note_dur
                if vel >= 0x80:
                    vel = 0x7F
                idx = sem + s.trans + c.trans + state["seq_trans"]
                if 0 <= idx < 0x80 and d > 0:
                    sounding = d - ((dur * d) >> 8)
                    sounding = max(1, sounding)
                    inst = s.inst if s.inst is not None else c.inst
                    c.notes.append([now, now + sounding, idx, vel, inst])
                if d:
                    return now + d
                continue
            if common(s, cmd, start, now):
                continue
            if cmd == 0xC1:
                s.short_vel = rd8(s)
            elif cmd == 0xC2:
                s.trans = rd8(s)
            elif cmd == 0xC9:
                s.note_dur = rd8(s)
            elif cmd == 0xCA:
                rd8(s)
            elif cmd == 0xC3:
                s.short_pp = rdvar(s)
            elif cmd in (0xC4, 0xC5, 0xC8):
                pass
            elif cmd == 0xC6:
                s.inst = rd8(s)
            elif cmd == 0xC7:
                mode = rd8(s)
                rd8(s)
                if mode & 0x80:
                    rd8(s)
                else:
                    rdvar(s)
            elif 0xD0 <= cmd <= 0xEF:
                pass
            else:
                warn("  unknown layer command 0x%02X (channel %d, layer %d, address 0x%04X)"
                     % (cmd, s.ch, s.idx, start))
                s.done = True
        return None

    seq = _Script("seq", 0, 0)
    push(0, seq)
    limit = opt.max_ticks
    truncated = False
    while heap:
        t, _, _, s = heapq.heappop(heap)
        if state["end"] is not None and t >= state["end"]:
            break
        if t > limit:
            truncated = True
            break
        try:
            if s.kind == "seq":
                nxt = step_seq(s, t)
                if nxt is None:
                    state["end"] = t
                    for c in chans.values():
                        if c.end is None:
                            c.end = t
                        close_channel(c, t)
                    break
            elif s.kind == "chan":
                nxt = step_chan(s, t)
            else:
                nxt = step_layer(s, t)
        except IndexError:
            warn("  out of file bounds in script '%s' - stopped" % s.kind)
            s.done = True
            nxt = None
        if nxt is not None and not s.done:
            push(nxt, s)
    if truncated:
        warn("Warning: --max-ticks=%d limit reached, the rest was discarded." % limit)
        for c in chans.values():
            close_channel(c, limit)
    return chans, tempos, state["end"]


def m64_to_midi(in_path, out_path, style, opt, log):
    with open(in_path, "rb") as f:
        data = f.read()
    if len(data) < 4:
        raise SystemExit("Error: the file is too short for an M64.")
    chans, tempos, end_tick = parse_m64(data, opt, log)

    notes_total = sum(len(c.notes) for c in chans.values())
    if not notes_total:
        raise SystemExit("No notes found in the M64 (the format may not be supported).")

    last_note = max(nt[1] for c in chans.values() for nt in c.notes)
    end_tick = max(last_note, end_tick or 0)

    tracks = []
    t0 = MidiTrackWriter()
    t0.meta(0, 0x03, b"SM64 tempo")
    seen = {}
    if not tempos or tempos[0][0] > 0:
        seen[0] = 120
    for t, bpm in tempos:
        seen[t] = bpm or 120
    for t in sorted(seen):
        us = int(round(60000000.0 / max(1, seen[t])))
        t0.meta(t, 0x51, struct.pack(">I", us)[1:])
    tracks.append(t0)

    free_midi = [c for c in range(16) if c != 9]
    mi = 0
    log("\nChannels:")
    scale = 12.0 / opt.bend_range
    clipped = False
    for chi in sorted(chans):
        c = chans[chi]
        if not c.notes:
            continue
        # a channel whose main instrument is 0x7F is percussion
        perc = any(nt[4] == PERC_INSTR for nt in c.notes)
        if perc:
            mch = 9
        else:
            if mi >= len(free_midi):
                log("  channel %d: no free MIDI channels, skipped" % chi)
                continue
            mch = free_midi[mi]
            mi += 1
        tw = MidiTrackWriter()
        first_inst = c.notes[0][4]
        if perc:
            nm = "SM64 ch%d percussion" % chi
        else:
            nm = "SM64 ch%d inst %d" % (chi, first_inst)
            if style is not None and first_inst < len(STYLES[style][1]):
                nm += " (%s)" % STYLES[style][1][first_inst]
        tw.meta(0, 0x03, nm.encode("latin-1", "replace"))

        def prog_for(inst):
            if style is None:
                return 0
            return representative_program(style, inst)

        if not perc:
            tw.add(0, bytes([0xC0 | mch, prog_for(first_inst)]), 0)
            # RPN 0: pitch bend range
            for d in ((101, 0), (100, 0), (6, opt.bend_range), (38, 0), (101, 127), (100, 127)):
                tw.add(0, bytes([0xB0 | mch, d[0], d[1]]), 0)
        # control events
        for t, kind, v in c.events:
            if kind == "vol":
                tw.add(t, bytes([0xB0 | mch, 7, min(127, v)]), 1)
            elif kind == "pan":
                tw.add(t, bytes([0xB0 | mch, 10, max(0, min(127, int(round((v - 1) / 126.0 * 127))))]), 1)
            elif kind == "bend":
                val = int(round(8192 + v / 127.0 * scale * 8192))
                if val < 0 or val > 16383:
                    clipped = True
                val = max(0, min(16383, val))
                tw.add(t, bytes([0xE0 | mch, val & 0x7F, val >> 7]), 1)
            elif kind == "rev":
                tw.add(t, bytes([0xB0 | mch, 91, min(127, v)]), 1)
            elif kind == "inst" and not perc and t > 0:
                tw.add(t, bytes([0xC0 | mch, prog_for(v)]), 1)
        cur_inst = first_inst
        for s, e, idx, vel, inst in sorted(c.notes, key=lambda x: (x[0], x[2])):
            if inst == PERC_INSTR:
                midi_note = PERC_TO_GM.get(idx, 38)
            else:
                midi_note = idx + NOTE_BIAS
            if midi_note > 127:
                midi_note -= 12 * ((midi_note - 116) // 12)
            mvel = max(1, min(127, int(round(vel * 127.0 / opt.velocity_max))))
            if not perc and inst != cur_inst and inst != PERC_INSTR:
                tw.add(s, bytes([0xC0 | mch, prog_for(inst)]), 0)
                cur_inst = inst
            tw.add(s, bytes([0x90 | mch, midi_note, mvel]), 2)
            tw.add(e, bytes([0x80 | mch, midi_note, 0]), 0)
        tracks.append(tw)
        if perc:
            lab = "SM64 percussion -> GM percussion (channel 10)"
        else:
            iname = ""
            if style is not None and first_inst < len(STYLES[style][1]):
                iname = STYLES[style][1][first_inst]
            lab = "instrument [%d] %s -> GM %d %s" % (first_inst, iname, prog_for(first_inst),
                                                      GM_NAMES[prog_for(first_inst)])
        log("  channel %2d -> MIDI channel %2d  notes: %4d  %s" % (chi, mch + 1, len(c.notes), lab))
    if clipped:
        log("Warning: pitch bend exceeded the range of %d semitones; try --bend-range 12."
            % opt.bend_range)
    write_midi(out_path, TATUMS, tracks, end_tick)
    log("\nDone: %s (%d notes, %d tracks)" % (out_path, notes_total, len(tracks)))


# --------------------------------------------------------------------------
# M64 -> MP3 / WAV: synthesis using real samples from sound/samples
# (simplified re-implementation of the SM64 sound engine, US version)
# --------------------------------------------------------------------------
OUT_RATE = 32000          # in-game sample rate
UPDATE_RATE = 240         # engine updates per second (4 per frame)
TEMPO_THRESHOLD = 14360   # gTempoInternalToExternal

SHORT_VEL = [12, 25, 38, 51, 57, 64, 71, 76, 83, 89, 96, 102, 109, 115, 121, 127]
SHORT_DUR = [229, 203, 177, 151, 139, 126, 113, 100, 87, 74, 61, 48, 36, 23, 10, 0]
DEFAULT_ENV = [(4, 32000), (1000, 32000), (-1, 0)]

# sequence file (by number prefix) -> bank(s), from sequences.json
SEQ_BANKS = ("00 22 11 22 0E 13 0F 12 0B 0D 10,21 14 15 16 17 18 12 19 1F 21 1A 0E 1B 1A "
             "1C 1D 25 14 20 1E 1B 1A 23 24 1B").split()


def _strip_comments(text):
    return re.sub(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/',
                  lambda m: m.group(1) or "", text, flags=re.S)


def _resolve_ifdef(v):
    if isinstance(v, dict):
        if "ifdef" in v and "then" in v:
            return _resolve_ifdef(v["then"] if "VERSION_US" in v["ifdef"] else v.get("else"))
        return dict((k, _resolve_ifdef(x)) for k, x in v.items() if k != "ifdef")
    if isinstance(v, list):
        return [_resolve_ifdef(x) for x in v]
    return v


def find_sound_dir(explicit, input_path):
    here = os.path.dirname(os.path.abspath(__file__))
    if explicit:
        cands = [explicit]
    else:
        cands = ["sound", ".", os.path.join(here, "sound"), here,
                 os.path.join(os.path.dirname(os.path.abspath(input_path)), "..", "..")]
    for c in cands:
        if os.path.isdir(os.path.join(c, "samples")) and os.path.isdir(os.path.join(c, "sound_banks")):
            return c
    raise SystemExit("The sound folder was not found (samples/ and sound_banks/ are needed inside). "
                     "Specify the path: --sound-dir path/to/sound")


def read_aiff(path):
    """Reads .aifc (VADPCM) or .aiff (16-bit). Returns (samples, rate, loop)."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"FORM" or data[8:12] not in (b"AIFC", b"AIFF"):
        raise SystemExit("Not an AIFF/AIFC file: %s" % path)
    pos = 12
    ssnd = book = loop = None
    rate, frames, comp = 32000.0, 0, b"NONE"
    markers, inst_loop = {}, None
    while pos + 8 <= len(data):
        cid = data[pos:pos + 4]
        size = struct.unpack(">I", data[pos + 4:pos + 8])[0]
        body = data[pos + 8:pos + 8 + size]
        pos += 8 + size + (size & 1)
        if cid == b"COMM":
            frames = struct.unpack(">I", body[2:6])[0]
            exp, mant = struct.unpack(">HQ", body[8:18])
            rate = mant * 2.0 ** ((exp & 0x7FFF) - 16383 - 63)
            if len(body) >= 22:
                comp = body[18:22]
        elif cid == b"SSND":
            off = struct.unpack(">I", body[:4])[0]
            ssnd = body[8 + off:]
        elif cid == b"APPL" and body[:4] == b"stoc":
            n = body[4]
            name = body[5:5 + n]
            p = 4 + ((n + 2) & ~1)
            if name == b"VADPCMCODES":
                _, order, npred = struct.unpack(">hhh", body[p:p + 6])
                vals = struct.unpack(">%dh" % (order * npred * 8), body[p + 6:p + 6 + order * npred * 16])
                book = [[vals[(i * order + k) * 8:(i * order + k) * 8 + 8] for k in range(order)]
                        for i in range(npred)]
            elif name == b"VADPCMLOOPS":
                _, cnt = struct.unpack(">HH", body[p:p + 4])
                if cnt:
                    loop = struct.unpack(">III", body[p + 4:p + 16])
        elif cid == b"MARK":
            p = 2
            for _ in range(struct.unpack(">H", body[:2])[0]):
                mid, mpos = struct.unpack(">HI", body[p:p + 6])
                markers[mid] = mpos
                p += 6 + ((body[p + 6] + 2) & ~1)
        elif cid == b"INST" and len(body) >= 14:
            mode, a, b = struct.unpack(">hHH", body[8:14])
            if mode:
                inst_loop = (a, b)
    if ssnd is None:
        raise SystemExit("No audio data in the file: %s" % path)
    if comp == b"VAPC":
        if book is None:
            raise SystemExit("No VADPCM table: %s" % path)
        pcm = decode_vadpcm(ssnd, book)
    elif comp == b"NONE":
        pcm = list(struct.unpack(">%dh" % (len(ssnd) // 2), ssnd[:len(ssnd) // 2 * 2]))
    else:
        raise SystemExit("Unknown compression %r: %s" % (comp, path))
    if frames:
        del pcm[frames:]
    if loop is None and inst_loop:
        loop = (markers.get(inst_loop[0], 0), markers.get(inst_loop[1], 0), 0xFFFFFFFF)
    lp = None
    if loop and loop[2] != 0 and 0 <= loop[0] < min(loop[1], len(pcm)):
        lp = (loop[0], min(loop[1], len(pcm)))
    return pcm, rate, lp


def decode_vadpcm(raw, book):
    order = len(book[0])
    out = []
    hist = [0] * 8
    for f in range(0, len(raw) - 8, 9):
        head = raw[f]
        scale, table = head >> 4, book[head & 15]
        res = []
        for byte in raw[f + 1:f + 9]:
            for nib in (byte >> 4, byte & 15):
                res.append((nib - 16 if nib > 7 else nib) << scale)
        for half in (0, 8):
            ix = res[half:half + 8]
            new = []
            last = table[order - 1]
            for i in range(8):
                acc = ix[i] << 11
                for k in range(order):
                    acc += table[k][i] * hist[8 - order + k]
                for j in range(i):
                    acc += last[i - 1 - j] * ix[j]
                acc >>= 11
                new.append(32767 if acc > 32767 else (-32768 if acc < -32768 else acc))
            out += new
            hist = new
    return out


class Sample(object):
    def __init__(self, path):
        pcm, self.rate, self.loop = read_aiff(path)
        if not pcm:
            pcm = [0]
        if self.loop:
            start, end = self.loop
            pcm = pcm[:end] + [pcm[start]]     # extra sample for interpolation
            self.end = end
        else:
            self.end = len(pcm)
            pcm = pcm + [0]
        self.data = pcm


class Bank(object):
    def __init__(self, sound_dir, bank_id):
        bdir = os.path.join(sound_dir, "sound_banks")
        files = [f for f in sorted(os.listdir(bdir))
                 if f.lower().endswith(".json") and f.split(".")[0].split("_")[0].upper() == bank_id]
        if not files:
            raise SystemExit("Bank %s not found in %s" % (bank_id, bdir))
        with open(os.path.join(bdir, files[0]), encoding="utf-8") as f:
            js = _resolve_ifdef(json.loads(_strip_comments(f.read())))
        self.name = files[0]
        self.dir = os.path.join(sound_dir, "samples", js["sample_bank"])
        self.envs = {}
        for name, env in js["envelopes"].items():
            steps = []
            for e in env:
                if isinstance(e, list):
                    steps.append((e[0], e[1]))
                else:
                    steps.append(({"stop": 0, "hang": -1, "restart": -3}.get(e, -1), 0))
            self.envs[name] = steps
        self.cache = {}
        insts = js["instruments"]
        self.instruments = [insts.get(n) if n else None for n in js["instrument_list"]]
        self.drums = insts.get("percussion", [])

    def sound(self, spec):
        """spec -> (Sample, tuning)"""
        if isinstance(spec, dict):
            name, tuning = spec["sample"], spec.get("tuning")
        else:
            name, tuning = spec, None
        smp = self.cache.get(name)
        if smp is None:
            for ext in (".aifc", ".aiff"):
                p = os.path.join(self.dir, name + ext)
                if os.path.isfile(p):
                    smp = self.cache[name] = Sample(p)
                    break
            else:
                raise SystemExit("Sample not found: %s" % os.path.join(self.dir, name + ".aifc"))
        return smp, tuning if tuning is not None else smp.rate / OUT_RATE


# ---- engine state ----------------------------------------------------
class _Ctx(object):
    def __init__(self, pc):
        self.pc = pc
        self.stack = []          # [return address, loop counter or None]
        self.delay = 0


class _Chan(_Ctx):
    def __init__(self, pc, bank):
        _Ctx.__init__(self, pc)
        self.bank = bank
        self.inst = None         # None | 0x7F (percussion) | index
        self.large = False
        self.trans = 0
        self.volume = 1.0
        self.volscale = 1.0
        self.freqscale = 1.0
        self.pan = 0.5
        self.panweight = 1.0
        self.reverb = 0
        self.release = 0x20
        self.env = DEFAULT_ENV
        self.vib_rate = [0x800, 0x800, 0]      # start, target, transition time
        self.vib_ext = [0, 0, 0]
        self.vib_delay = 0
        self.layers = {}
        self.value = 0
        self.dyn = 0
        self.hang = False
        self.io = [-1] * 8
        self.on = False


class _Layer(_Ctx):
    def __init__(self, pc):
        _Ctx.__init__(self, pc)
        self.inst = None
        self.env = None
        self.release = 0
        self.trans = 0
        self.vel = 0.0
        self.pan = 0.5
        self.note_dur = 0x80
        self.pp = 0
        self.short_pp = 0
        self.duration = 0
        self.continuous = False
        self.porta = None
        self.note = None


class _Voice(object):
    def __init__(self):
        self.pos = 0.0
        self.cur = 0.0           # envelope 0..32767
        self.step = 0.0
        self.left = 0
        self.idx = 0
        self.state = "loop"
        self.fade = 0.0
        self.layer = None
        self.porta = None
        self.porta_pos = 0.0
        self.vib_time = 0
        self.vib_wait = 0
        self.vib_age = 0
        self.gl = self.gr = 0.0

    def release(self, rate):
        self.fade = max(rate, 1) * 24.0
        self.state = "release"
        self.layer = None

    def envelope(self):
        if self.state == "release":
            self.cur -= self.fade
            if self.cur < 100:
                self.cur, self.state = 0.0, "dead"
            return
        if self.state == "loop":
            for _ in range(8):
                delay, arg = self.env[self.idx] if self.idx < len(self.env) else (-1, 0)
                if delay == -2:
                    self.idx = arg
                elif delay == -3:
                    self.idx = 0
                else:
                    break
            if delay == 0:
                self.state = "dead"
                return
            if delay < 0:
                self.state = "hang"
                return
            self.step, self.left = (arg - self.cur) / delay, delay
            self.idx += 1
            self.state = "fade"
        if self.state == "fade":
            self.cur += self.step
            self.left -= 1
            if self.left <= 0:
                self.state = "loop"


def render_m64(data, banks, sound_dir, opt, log):
    """Plays the sequence and returns the (left, right) channels."""
    loaded = [Bank(sound_dir, b) for b in banks]
    for b in loaded:
        log("Instrument bank: %s" % b.name)
    seq = _Ctx(0)
    chans = {}
    voices = []
    g = {"tempo": 120 * 48, "acc": 0, "trans": 0, "vol": 1.0, "value": 0, "loops": 0,
         "end": False, "veltab": SHORT_VEL, "durtab": SHORT_DUR, "notes": 0, "budget": 0}
    skipped = set()
    trace = []

    def u8():
        v = data[g["ctx"].pc]
        g["ctx"].pc += 1
        g["budget"] += 1
        if g["budget"] > 20000:
            raise SystemExit("The sequence looped without delays (corrupted M64?)")
        return v

    def s8():
        v = u8()
        return v - 256 if v > 127 else v

    def u16():
        return (u8() << 8) | u8()

    def var():
        v = u8()
        return ((v & 0x7F) << 8) | u8() if v & 0x80 else v

    def word(addr):
        return (data[addr] << 8) | data[addr + 1]

    def flow(c, cmd):
        """Jumps, calls and loops. None - not our command, False - end of script."""
        if cmd == 0xFF:
            while c.stack:
                addr, count = c.stack.pop()
                if count is None:
                    c.pc = addr
                    return True
            return False
        if cmd == 0xFC:
            a = u16()
            c.stack.append([c.pc, None])
            c.pc = a
        elif cmd == 0xF8:
            count = u8() or 256
            c.stack.append([c.pc, count])
        elif cmd == 0xF7:
            if c.stack and c.stack[-1][1] is not None:
                c.stack[-1][1] -= 1
                if c.stack[-1][1]:
                    c.pc = c.stack[-1][0]
                else:
                    c.stack.pop()
        elif cmd == 0xF6:
            if c.stack:
                c.stack.pop()
        else:
            return None
        return True

    def cond(cmd, value):
        return not ((cmd == 0xFA and value != 0) or (cmd == 0xF9 and value >= 0)
                    or (cmd == 0xF5 and value < 0))

    def stop_layer(ly):
        if ly.note is not None and ly.note.layer is ly:
            ly.note.release(ly.release or ly.chan.release)
        ly.note = None

    def new_layer(ch, i, addr):
        if i in ch.layers:
            stop_layer(ch.layers[i])
        ly = ch.layers[i] = _Layer(addr)
        ly.chan = ch

    def stop_chan(i):
        ch = chans.get(i)
        if ch:
            for ly in ch.layers.values():
                stop_layer(ly)
            ch.layers = {}
            ch.on = False

    def start_chan(i, addr, bank=0):
        stop_chan(i)
        ch = chans.get(i)
        if ch is None:
            ch = chans[i] = _Chan(addr, bank)
        ch.pc, ch.delay, ch.stack, ch.hang, ch.on = addr, 0, [], False, True

    def set_inst(ch, n):
        if n == 0x7F:
            ch.inst = 0x7F
        elif n < 0x7F:
            bank = loaded[ch.bank]
            if n < len(bank.instruments) and bank.instruments[n]:
                it = bank.instruments[n]
                ch.inst = n
                ch.env = bank.envs[it["envelope"]]
                ch.release = it["release_rate"]
            else:
                skipped.add("instrument %d is missing from bank %s" % (n, bank.name))
        else:
            skipped.add("synthetic wave 0x%02X is not supported" % n)

    def seq_tick():
        if seq.delay > 1:
            seq.delay -= 1
            return
        g["ctx"], g["budget"] = seq, 0
        while True:
            cmd = u8()
            if cmd == 0xFF and not seq.stack:
                g["end"] = True
                return
            if cmd == 0xFD:
                seq.delay = var()
                return
            if cmd == 0xFE:
                seq.delay = 1
                return
            if flow(seq, cmd):
                continue
            if cmd in (0xFB, 0xFA, 0xF9, 0xF5):
                a = u16()
                if cond(cmd, g["value"]):
                    if a < seq.pc and cmd == 0xFB:       # loop of the whole melody
                        g["loops"] += 1
                        if g["loops"] >= opt.loops:
                            g["end"] = True
                            return
                    seq.pc = a
            elif cmd == 0xF2:
                u8()
            elif cmd == 0xF1:
                pass
            elif cmd == 0xDF:
                g["trans"] = s8()
            elif cmd == 0xDE:
                g["trans"] += s8()
            elif cmd == 0xDD:
                g["tempo"] = max(1, min(u8() * 48, TEMPO_THRESHOLD))
            elif cmd == 0xDC:
                g["tempo"] = max(1, min(g["tempo"] + s8() * 48, TEMPO_THRESHOLD))
            elif cmd == 0xDB:
                g["vol"] = u8() / 127.0
            elif cmd == 0xDA:
                u8()
                u16()
            elif cmd in (0xD7, 0xD6):
                bits = u16()
                for i in range(16):
                    if bits >> i & 1:
                        stop_chan(i)
                        if cmd == 0xD7:
                            chans[i] = _Chan(0, 0)
                        else:
                            chans.pop(i, None)
            elif cmd == 0xD2:
                a = u16()
                g["veltab"] = data[a:a + 16]
            elif cmd == 0xD1:
                a = u16()
                g["durtab"] = data[a:a + 16]
            elif cmd == 0xCC:
                g["value"] = u8()
            elif cmd == 0xC9:
                g["value"] &= u8()
            elif cmd == 0xC8:
                g["value"] -= u8()
            elif cmd in (0xD9, 0xD5, 0xD3, 0xD0):
                u8()
            elif cmd == 0xC7:
                v = u8()
                a = u16()
                data[a] = (g["value"] + v) & 0xFF
            elif cmd >= 0xC0:
                pass
            elif cmd & 0xF0 == 0x90:
                a = u16()
                i = cmd & 15
                start_chan(i, a)
                if len(trace) < 40:
                    trace.append("channel %d started, address 0x%04X: %s" % (i, a, bytes(data[a:a + 16]).hex(" ")))
            elif cmd & 0xF0 == 0x00:
                c = chans.get(cmd & 15)
                g["value"] = 0 if c and c.on else 1

    def chan_tick(i, ch):
        if ch.hang:
            return
        if ch.delay:
            ch.delay -= 1
        if ch.delay:
            return
        g["ctx"], g["budget"] = ch, 0
        while True:
            start = ch.pc
            cmd = u8()
            if cmd == 0xFE:
                return
            if cmd == 0xFD:
                ch.delay = var()
                if ch.delay:
                    return
                continue
            r = flow(ch, cmd)
            if r is False:
                stop_chan(i)
                return
            if r:
                continue
            if cmd in (0xFB, 0xFA, 0xF9, 0xF5):
                a = u16()
                if cond(cmd, ch.value):
                    ch.pc = a
            elif cmd == 0xF2:
                u8()
            elif cmd == 0xF1:
                pass
            elif cmd in (0xF3, 0xEA):
                ch.hang = True
                return
            elif cmd == 0xC1:
                set_inst(ch, u8())
            elif cmd in (0xC6, 0xEB):
                b = u8()
                if b < len(loaded):
                    ch.bank = b
                if cmd == 0xEB:
                    set_inst(ch, u8())
            elif cmd == 0xC4:
                ch.large = True
            elif cmd == 0xC3:
                ch.large = False
            elif cmd == 0xDF:
                ch.volume = u8() / 127.0
            elif cmd == 0xE0:
                ch.volscale = u8() / 128.0
            elif cmd == 0xDE:
                ch.freqscale = u16() / 32768.0
            elif cmd == 0xD3:
                ch.freqscale = 2.0 ** (s8() / 127.0)
            elif cmd == 0xDD:
                ch.pan = u8() / 127.0
            elif cmd == 0xDC:
                ch.panweight = u8() / 127.0
            elif cmd == 0xDB:
                ch.trans = s8()
            elif cmd == 0xDA:
                a = u16()
                env = []
                for k in range(16):
                    d, v = struct.unpack(">hh", bytes(data[a + 4 * k:a + 4 * k + 4]))
                    env.append((d, v))
                    if d <= 0:
                        break
                ch.env = env
            elif cmd == 0xD9:
                ch.release = u8()
            elif cmd == 0xD8:
                v = u8() * 8
                ch.vib_ext = [v, v, 0]
            elif cmd == 0xD7:
                v = u8() * 32
                ch.vib_rate = [v, v, 0]
            elif cmd == 0xE2:
                ch.vib_ext = [u8() * 8, u8() * 8, u8() * 16]
            elif cmd == 0xE1:
                ch.vib_rate = [u8() * 32, u8() * 32, u8() * 16]
            elif cmd == 0xE3:
                ch.vib_delay = u8() * 16
            elif cmd == 0xD4:
                ch.reverb = u8()
            elif cmd == 0xCC:
                ch.value = s8()
            elif cmd == 0xC9:
                ch.value &= u8()
            elif cmd == 0xC8:
                ch.value -= s8()
            elif cmd == 0xCB:
                a = u16()
                ch.value = data[(a + ch.value) & 0xFFFF]
                ch.value -= 256 if ch.value > 127 else 0
            elif cmd == 0xC7:
                v = u8()
                a = u16()
                data[a] = (ch.value + v) & 0xFF
            elif cmd == 0xC2:
                ch.dyn = u16()
            elif cmd == 0xC5:
                if ch.value != -1:
                    ch.dyn = word(ch.dyn + 2 * ch.value)
            elif cmd == 0xE4:
                if ch.value != -1:
                    ch.stack.append([ch.pc, None])
                    ch.pc = word(ch.dyn + 2 * ch.value)
            elif cmd in (0xD6, 0xD2, 0xD1, 0xD0, 0xCA, 0xCD, 0xE5, 0xE6, 0xE9):
                u8()
            elif cmd in (0xF0, 0xEC):
                if cmd == 0xEC:
                    ch.vib_ext, ch.vib_rate, ch.freqscale = [0, 0, 0], [0, 0, 0], 1.0
            elif cmd >= 0xC0:
                skipped.add("channel command 0x%02X" % cmd)
                stop_chan(i)
                return
            else:
                hi, lo = cmd & 0xF0, cmd & 15
                if hi == 0x00:
                    ly = ch.layers.get(lo)
                    if ly is not None:
                        ch.value = 0
                elif hi == 0x90:
                    new_layer(ch, lo, u16())
                elif hi == 0xA0:
                    if lo in ch.layers:
                        stop_layer(ch.layers.pop(lo))
                elif hi == 0xB0:
                    if ch.value != -1:
                        new_layer(ch, lo, word(ch.dyn + 2 * ch.value))
                elif hi == 0x10:
                    a = u16()
                    start_chan(lo, a, ch.bank)
                elif hi == 0x20:
                    stop_chan(lo)
                    if lo == i:
                        return
                elif hi in (0x30, 0x40):
                    u8()
                elif hi == 0x70:
                    ch.io[lo & 7] = ch.value
                elif hi in (0x50, 0x80):
                    v = ch.io[lo & 7]
                    ch.value = v if hi == 0x80 else ch.value - v
                    if hi == 0x80 and lo < 4:
                        ch.io[lo] = -1

    def note_on(ch, ly, semi):
        bank = loaded[ch.bank]
        inst = ly.inst if ly.inst is not None else ch.inst
        if inst is None:
            return
        semi += ch.trans + ly.trans
        porta = None
        if inst == 0x7F:
            if not 0 <= semi < len(bank.drums) or not bank.drums[semi]:
                return
            drum = bank.drums[semi]
            smp, freq = bank.sound(drum["sound"])
            env, rel = bank.envs[drum["envelope"]], drum["release_rate"]
            ly.env, ly.release, ly.pan = env, rel, min(drum.get("pan", 64), 127) / 127.0
        else:
            semi += g["trans"]
            if not 0 <= semi < 0x80:
                return
            it = bank.instruments[inst]
            pick = semi
            if ly.porta and ly.porta[1] + 0 > semi:
                pick = ly.porta[1]
            spec = it["sound"]
            if pick < it.get("normal_range_lo", 0):
                spec = it["sound_lo"]
            elif pick > it.get("normal_range_hi", 127):
                spec = it["sound_hi"]
            smp, tuning = bank.sound(spec)
            freq = tuning * 2.0 ** ((semi - 39) / 12.0)
            env = ly.env if ly.release else ch.env
            if ly.porta:
                mode, target, time = ly.porta
                other = tuning * 2.0 ** ((target - 39) / 12.0)
                kind = mode & 0x7F
                if kind in (1, 3, 5):
                    start, base = freq, other
                elif kind in (2, 4):
                    start, base = other, freq
                else:
                    start = base = freq
                if mode & 0x80:
                    speed = 32512.0 * g["tempo"] / (max(ly.delay, 1) * TEMPO_THRESHOLD * max(time, 1))
                else:
                    speed = 127.0 / max(time, 1)
                porta = (start / base - 1.0, speed)
                freq = base
                if kind == 5:
                    ly.porta = (mode, semi, time)
        ly.freq = freq
        old = ly.note
        if ly.continuous and old is not None and old.layer is ly and old.smp is smp \
                and old.state != "dead":
            old.porta, old.porta_pos = porta, 0.0
            return
        stop_layer(ly)
        v = _Voice()
        v.smp, v.env, v.layer, v.porta = smp, env, ly, porta
        v.ch, v.freq, v.vel, v.lpan = ch, freq, ly.vel, ly.pan
        v.vib_wait = ch.vib_delay
        ly.note = v
        voices.append(v)
        g["notes"] += 1
        if len(voices) > 48:
            voices.pop(0)

    def layer_tick(ch, i, ly):
        if ly.delay > 1:
            ly.delay -= 1
            if not ly.continuous and ly.delay <= ly.duration:
                stop_layer(ly)
            return
        if not ly.continuous:
            stop_layer(ly)
        g["ctx"], g["budget"] = ly, 0
        while True:
            cmd = u8()
            if cmd <= 0xC0:
                break
            r = flow(ly, cmd)
            if r is False:
                stop_layer(ly)
                if ch.layers.get(i) is ly:
                    del ch.layers[i]
                return
            if r:
                continue
            if cmd == 0xFB:
                ly.pc = u16()
            elif cmd == 0xF4:
                off = s8()
                ly.pc += off
            elif cmd == 0xC1:
                ly.vel = (u8() / 127.0) ** 2
            elif cmd == 0xCA:
                ly.pan = u8() / 127.0
            elif cmd == 0xC2:
                ly.trans = s8()
            elif cmd == 0xC9:
                ly.note_dur = u8()
            elif cmd in (0xC4, 0xC5):
                ly.continuous = cmd == 0xC4
                stop_layer(ly)
            elif cmd == 0xC3:
                ly.short_pp = var()
            elif cmd == 0xC6:
                n = u8()
                bank = loaded[ch.bank]
                if n == 0x7F:
                    ly.inst = 0x7F
                elif n < len(bank.instruments) and bank.instruments[n]:
                    ly.inst = n
                    ly.env = bank.envs[bank.instruments[n]["envelope"]]
                    ly.release = bank.instruments[n]["release_rate"]
            elif cmd == 0xC7:
                mode = u8()
                target = (u8() + ch.trans + ly.trans + g["trans"]) & 0x7F
                ly.porta = (mode, target, u8() if mode & 0x80 else var())
            elif cmd == 0xC8:
                ly.porta = None
            elif cmd == 0xCB:
                u16()
                ly.release = u8()
            elif cmd == 0xCD:
                u8()
            elif cmd & 0xF0 == 0xD0:
                ly.vel = (g["veltab"][cmd & 15] / 127.0) ** 2
            elif cmd & 0xF0 == 0xE0:
                ly.note_dur = g["durtab"][cmd & 15]
        if cmd == 0xC0:
            ly.delay = var()
            stop_layer(ly)
            return
        kind, semi = cmd & 0xC0, cmd & 0x3F
        if ch.large:
            if kind == 0x00:
                ly.pp = var()
                vel = u8()
                ly.note_dur = u8()
            elif kind == 0x40:
                ly.pp = var()
                vel = u8()
                ly.note_dur = 0
            else:
                vel = u8()
                ly.note_dur = u8()
            ly.vel = (min(vel, 127) / 127.0) ** 2
            delay = ly.pp
        elif kind == 0x00:
            delay = ly.pp = var()
        else:
            delay = ly.short_pp if kind == 0x40 else ly.pp
        ly.delay = delay
        ly.duration = (ly.note_dur * delay) >> 8
        note_on(ch, ly, semi)

    # ---- main loop -----------------------------------------------------
    left, right = [], []
    wet_l, wet_r = [], []
    samples_done = 0
    update = 0
    tail = 0
    max_updates = int(opt.max_seconds * UPDATE_RATE)
    while update < max_updates:
        update += 1
        if not g["end"]:
            g["acc"] += g["tempo"]
            if g["acc"] >= TEMPO_THRESHOLD:
                g["acc"] -= TEMPO_THRESHOLD
                seq_tick()
                if g["end"]:
                    for i in list(chans):
                        stop_chan(i)
                for i in sorted(chans):
                    ch = chans.get(i)
                    if ch is None or not ch.on:
                        continue
                    chan_tick(i, ch)
                    for k in sorted(ch.layers):
                        ly = ch.layers.get(k)
                        if ly is not None and chans.get(i) is ch and ch.on:
                            layer_tick(ch, k, ly)
        else:
            tail += 1
            if not voices or tail > UPDATE_RATE * 4:
                break
        n = update * OUT_RATE // UPDATE_RATE - samples_done
        samples_done += n
        bl, br = [0.0] * n, [0.0] * n
        sl, sr = [0.0] * n, [0.0] * n
        alive = []
        for v in voices:
            ch = v.ch
            v.envelope()
            if v.state == "dead":
                continue
            if v.layer is not None:       # while the note is not released, follow the channel
                pan = ch.pan * ch.panweight + v.lpan * (1.0 - ch.panweight)
                vol = v.vel * ch.volume * ch.volscale * g["vol"]
                pan = min(max(pan, 0.0), 1.0) * math.pi / 2
                v.gl, v.gr = vol * math.cos(pan), vol * math.sin(pan)
                v.bend = ch.freqscale
            freq = v.freq * getattr(v, "bend", 1.0)
            if v.porta:
                extent, speed = v.porta
                v.porta_pos = min(v.porta_pos + speed, 127.0)
                freq *= 1.0 + extent * (2.0 ** (int(v.porta_pos) / 127.0) - 1.0)
            if ch.vib_ext[0] or ch.vib_ext[1]:
                if v.vib_wait > 0:
                    v.vib_wait -= 1
                else:
                    v.vib_age += 1
                    a, b, t = ch.vib_rate
                    rate = b if v.vib_age >= t else a + (b - a) * v.vib_age / t
                    a, b, t = ch.vib_ext
                    ext = b if v.vib_age >= t else a + (b - a) * v.vib_age / t
                    v.vib_time += int(rate)
                    wave_v = math.sin((v.vib_time >> 10 & 63) * math.pi / 32)
                    freq *= 1.0 + ext / 4096.0 * (2.0 ** wave_v - 1.0)
            step = min(freq, 3.9999)
            env = v.cur / 32767.0
            d, pos, end, lp = v.smp.data, v.pos, v.smp.end, v.smp.loop
            seg = []
            need = n
            while need > 0:
                if pos >= end:
                    if not lp:
                        v.state = "dead"
                        break
                    pos = lp[0] + (pos - lp[0]) % (lp[1] - lp[0])
                count = min(need, int((end - pos) / step) + 1) if step > 0 else need
                if pos + (count - 1) * step >= end:
                    count -= 1
                seg += [d[i] + (d[i + 1] - d[i]) * (p - i)
                        for p in (pos + k * step for k in range(count)) for i in (int(p),)]
                pos += count * step
                need -= count
            v.pos = pos
            gl, gr, m = v.gl * env, v.gr * env, len(seg)
            bl[:m] = [a + s * gl for a, s in zip(bl, seg)]
            br[:m] = [a + s * gr for a, s in zip(br, seg)]
            if ch.reverb and not opt.no_reverb:
                send = ch.reverb / 127.0
                sl[:m] = [a + s * gl * send for a, s in zip(sl, seg)]
                sr[:m] = [a + s * gr * send for a, s in zip(sr, seg)]
            if v.state != "dead":
                alive.append(v)
        voices[:] = alive
        left += bl
        right += br
        wet_l += sl
        wet_r += sr
        if update % (UPDATE_RATE * 15) == 0:
            log("  processed %d sec..." % (update // UPDATE_RATE))

    if not opt.no_reverb:                  # simple echo, like the N64 reverb
        delay, gain = 3072, 0.37
        for out, wet, other in ((left, wet_l, wet_r), (right, wet_r, wet_l)):
            echo = [0.0] * len(out)
            for i in range(delay, len(out)):
                echo[i] = (wet[i - delay] + echo[i - delay]) * gain
                out[i] += echo[i]
    for s in sorted(skipped):
        log("Warning: %s" % s)
    log("Notes played: %d, duration: %.1f sec" % (g["notes"], len(left) / float(OUT_RATE)))
    if not g["notes"]:
        for line in trace:
            log("  " + line)
        raise SystemExit("No notes were played. Start of the file: %s\n"
                         "Please send this output or the .m64 itself." % bytes(data[:64]).hex(" "))
    return left, right


def save_audio(left, right, out_path, bitrate, log):
    peak = max(max(map(abs, left)), max(map(abs, right))) or 1.0
    k = 0.95 * 32767 / peak
    pcm = array.array("h", [0]) * (len(left) * 2)
    pcm[0::2] = array.array("h", [int(x * k) for x in left])
    pcm[1::2] = array.array("h", [int(x * k) for x in right])
    if sys.byteorder == "big":
        pcm.byteswap()

    def write_wav(path):
        with wave.open(path, "wb") as w:
            w.setnchannels(2)
            w.setsampwidth(2)
            w.setframerate(OUT_RATE)
            w.writeframes(pcm.tobytes())

    if out_path.lower().endswith(".wav"):
        write_wav(out_path)
        return out_path
    fd, tmp = tempfile.mkstemp(suffix=".wav")
    os.close(fd)
    try:
        write_wav(tmp)
        if shutil.which("ffmpeg"):
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", tmp,
                   "-codec:a", "libmp3lame", "-b:a", "%dk" % bitrate, "-f", "mp3", out_path]
        elif shutil.which("lame"):
            cmd = ["lame", "--quiet", "-b", str(bitrate), tmp, out_path]
        else:
            alt = os.path.splitext(out_path)[0] + ".wav"
            shutil.copy(tmp, alt)
            log("ffmpeg/lame not found - saved as WAV. Install ffmpeg for MP3.")
            return alt
        if subprocess.call(cmd):
            raise SystemExit("MP3 encoding error")
    finally:
        os.remove(tmp)
    return out_path


def m64_to_audio(in_path, out_path, style, sound_dir_opt, opt, log):
    sound_dir = find_sound_dir(sound_dir_opt, in_path)
    m = re.match(r"([0-9A-Fa-f]{2})_", os.path.basename(in_path))
    auto = []
    if m and 0 < int(m.group(1), 16) < len(SEQ_BANKS):
        auto = SEQ_BANKS[int(m.group(1), 16)].split(",")
    if style is None:
        if auto:
            log("Style determined from the file name: %d" % int(auto[0], 16))
            banks = auto
        else:
            banks = ["%02X" % ask_style()]
    else:
        banks = ["%02X" % style]
        if banks[0] in auto:
            banks = auto
    with open(in_path, "rb") as f:
        data = bytearray(f.read())
    if len(data) < 4:
        raise SystemExit("Error: the file is too short for an M64.")
    try:
        left, right = render_m64(data, banks, sound_dir, opt, log)
    except IndexError:
        raise SystemExit("Error: out of data bounds - the M64 is corrupted or the wrong style was selected.")
    result = save_audio(left, right, out_path, opt.bitrate, log)
    log("Done: %s" % result)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def parse_overrides(items):
    ov = {"midi": {}}
    for it in items or []:
        try:
            a, b = it.split("=")
            ov["midi"][int(a)] = int(b)
        except ValueError:
            raise SystemExit("Invalid --inst format %r (expected CHANNEL=INDEX, e.g. 3=5)" % it)
    return ov


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="MIDI <-> M64 converter (Super Mario 64).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__.split("Examples:")[1] if "Examples:" in __doc__ else "")
    ap.add_argument("input", nargs="?", help="input file (.mid or .m64)")
    ap.add_argument("output", nargs="?", help="output file (.m64 or .mid)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--mid2m64", action="store_true", help="force MIDI -> M64")
    g.add_argument("--m64tomid", action="store_true", help="force M64 -> MIDI")
    g.add_argument("--m64tomp3", action="store_true", help="M64 -> MP3 (or .wav) using the game's samples")
    ap.add_argument("--sound-dir", metavar="PATH", help="sound folder (with samples/ and sound_banks/)")
    ap.add_argument("--loops", type=int, default=1, metavar="N",
                    help="how many times to play the looped melody (default 1)")
    ap.add_argument("--max-seconds", type=float, default=600, metavar="SEC", help="audio length limit")
    ap.add_argument("--bitrate", type=int, default=192, metavar="KBIT", help="MP3 bitrate")
    ap.add_argument("--no-reverb", action="store_true", help="no reverb")
    ap.add_argument("--style", type=int, metavar="N",
                    help="style number (level instrument set); if not given, it will be prompted for")
    ap.add_argument("--list-styles", action="store_true", help="show the list of styles and exit")
    ap.add_argument("--list-instruments", type=int, metavar="N",
                    help="show the instruments of style N and exit")
    ap.add_argument("--inst", action="append", metavar="CHANNEL=INDEX",
                    help="manually set the instrument for a MIDI channel (1-16); can be given multiple times")
    ap.add_argument("--bend-range", type=int, default=DEFAULT_BEND_RANGE, metavar="SEMITONES",
                    help="pitch bend range (default %d, maximum 12)" % DEFAULT_BEND_RANGE)
    ap.add_argument("--master-volume", type=int, default=100, metavar="0-127",
                    help="overall sequence volume (MIDI -> M64, default 100)")
    ap.add_argument("--velocity-max", type=int, default=DEFAULT_VELOCITY_MAX, metavar="N",
                    help="velocity value in M64 corresponding to MIDI 127 (default %d)"
                    % DEFAULT_VELOCITY_MAX)
    ap.add_argument("--mute-bhv", type=int, default=0, metavar="N",
                    help="mute behavior byte in the M64 header (default 0)")
    ap.add_argument("--max-ticks", type=int, default=72000, metavar="N",
                    help="length limit for M64 -> MIDI in ticks of 48 per quarter (default 72000)")
    opt = ap.parse_args(argv)

    if opt.list_styles:
        print_styles()
        return 0
    if opt.list_instruments is not None:
        if opt.list_instruments not in STYLES:
            raise SystemExit("No style %d (see --list-styles)" % opt.list_instruments)
        print_instruments(opt.list_instruments)
        return 0
    if not opt.input or not opt.output:
        ap.error("input and output files are required")
    if not os.path.isfile(opt.input):
        raise SystemExit("File not found: %s" % opt.input)
    if not 1 <= opt.bend_range <= 12:
        raise SystemExit("--bend-range must be between 1 and 12")
    if not 1 <= opt.velocity_max <= 127:
        raise SystemExit("--velocity-max must be between 1 and 127")

    ext = os.path.splitext(opt.input)[1].lower()
    out_ext = os.path.splitext(opt.output)[1].lower()
    if opt.m64tomp3 or (ext == ".m64" and out_ext in (".mp3", ".wav")
                        and not (opt.m64tomid or opt.mid2m64)):
        direction = "audio"
    elif opt.m64tomid:
        direction = "m64"
    elif opt.mid2m64:
        direction = "mid"
    elif ext == ".m64":
        direction = "m64"
    elif ext in (".mid", ".midi"):
        direction = "mid"
    else:
        raise SystemExit("Could not determine the direction; specify --mid2m64 or --m64tomid")

    if opt.style is not None and opt.style not in STYLES:
        raise SystemExit("No style %d (see --list-styles)" % opt.style)

    def log(msg):
        print(msg)

    if direction == "audio":
        m64_to_audio(opt.input, opt.output, opt.style, opt.sound_dir, opt, log)
    elif direction == "mid":
        style = opt.style if opt.style is not None else ask_style()
        print("\nStyle: %d - %s" % (style, STYLES[style][0]))
        midi_to_m64(opt.input, opt.output, style, parse_overrides(opt.inst), opt, log)
    else:
        style = opt.style
        if style is None and sys.stdin.isatty():
            style = ask_style(allow_skip=True)
        if style is not None:
            print("\nStyle: %d - %s" % (style, STYLES[style][0]))
        m64_to_midi(opt.input, opt.output, style, opt, log)
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
bank.py - shows which bank (json) and style an SM64 sequence needs.

    python bank.py 17_cutscene_collect_key.m64
    python bank.py puzzle          (part of the name)
    python bank.py 1B              (sequence number)
    python bank.py                 (whole table)

The .m64 file itself is not needed: the table is taken from sound/sequences.json.
"""
import os
import sys

# sequence -> banks
SEQUENCES = {
    "01_cutscene_collect_star": "22", "02_menu_title_screen": "11",
    "03_level_grass": "22", "04_level_inside_castle": "0E",
    "05_level_water": "13", "06_level_hot": "0F",
    "07_level_boss_koopa": "12", "08_level_snow": "0B",
    "09_level_slide": "0D", "0A_level_spooky": "10 21",
    "0B_event_piranha_plant": "14_piranha_music_box",
    "0C_level_underground": "15", "0D_menu_star_select": "16_course_start",
    "0E_event_powerup": "17", "0F_event_metal_cap": "18",
    "10_event_koopa_message": "12", "11_level_koopa_road": "19",
    "12_event_high_score": "1F", "13_event_merry_go_round": "21",
    "14_event_race": "1A", "15_cutscene_star_spawn": "0E",
    "16_event_boss": "1B", "17_cutscene_collect_key": "1A",
    "18_event_endless_stairs": "1C_endless_stairs",
    "19_level_boss_koopa_final": "1D_bowser_organ",
    "1A_cutscene_credits": "25",
    "1B_event_solve_puzzle": "14_piranha_music_box",
    "1C_event_toad_message": "20", "1D_event_peach_message": "1E",
    "1E_cutscene_intro": "1B", "1F_cutscene_victory": "1A",
    "20_cutscene_ending": "23", "21_menu_file_select": "24",
    "22_cutscene_lakitu": "1B",
}


def find(query):
    q = os.path.basename(query.replace("\\", "/")).lower()
    if q.endswith(".m64"):
        q = q[:-4]
    for name in SEQUENCES:                      # full name or number
        if q in (name.lower(), name[:2].lower()):
            return [name]
    words = [w for w in q.replace("-", "_").split("_") if w]
    # all words of the name in any order: puzzle_solved -> solve_puzzle
    return [n for n in SEQUENCES
            if words and all(w.rstrip("d") in n.lower() for w in words)]


def show(name):
    print(name + ".m64")
    banks = SEQUENCES[name].split()
    for b in banks:
        print("  bank: %s.json   style: --style %d" % (b, int(b[:2], 16)))
    if len(banks) > 1:
        print("  (two banks; the first is the default)")


def main():
    if len(sys.argv) < 2:
        for name in SEQUENCES:
            show(name)
        return 0
    found = find(sys.argv[1])
    if not found:
        print("This is not an original sequence: the bank cannot be determined from the name.")
        return 1
    for name in found:
        show(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())

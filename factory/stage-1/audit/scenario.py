#!/usr/bin/env python3
"""Auditor scenario re-run: python scenario.py <base_url> <seed> <orders> <couriers>
Run with the kickoff .venv python.  Prints the Result the simulator saw (black box)."""
import sys
sys.path.insert(0, "/home/guy/src/tlv-buildathon-2026/challenges/dispatch/test")
import world
url, seed, orders, couriers = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4])
day = world.make_day(seed, stage=1, orders=orders, couriers=couriers)
res = world.World(day, world.Http(url), stage=1).play()
print(res)

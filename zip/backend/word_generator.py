from __future__ import annotations

import random


PASSAGES = (
    "Great things are done by a series of small things brought together.",
    "The secret of getting ahead is getting started.",
    "What we learn with pleasure we never forget.",
    "Success is the sum of small efforts, repeated day in and day out.",
    "Every moment is a fresh beginning.",
    "The future depends on what you do today.",
    "Make each day your masterpiece.",
    "It always seems impossible until it is done.",
)


def random_passage(rng: random.Random | None = None) -> str:
    return (rng or random).choice(PASSAGES)

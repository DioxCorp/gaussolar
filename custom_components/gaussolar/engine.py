"""Pure-Python decision engine. MUST NOT import homeassistant.

All the rules (start margin, delays, LIFO shutdown, priorities, 1/10 cutoff,
battery gating) live here so they can be unit tested without Home Assistant.
See docs/DECISIONES.md.
"""

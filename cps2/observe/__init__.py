"""Live observation: read a stream written by probes/nbneo/lib/observe.lua and derive facts from it.

    from cps2.observe import stream, facts
    s = stream.read(path)            # raises stream.Refused on a VOID stream or a schema mismatch
    row = facts.ground_row(s)        # the frame-data cells, each by one named fact function

The stream is the game's bytes per tick plus the registered instructions that ran; every number a fact reports is
derived here, by one function per fact, with its unit (tick | frame | input) declared beside its definition.
Stdlib only.
"""

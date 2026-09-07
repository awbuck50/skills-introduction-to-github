"""aimovie: a stage-based pipeline that turns a logline into a finished feature film.

Stages (each resumable, each writes into productions/<slug>/):

    develop    logline -> story bible -> scene outline -> screenplay
    breakdown  screenplay -> shot list with image / motion / dialogue specs
    storyboard shot list -> one keyframe image per shot
    shoot      keyframe + motion prompt -> video clip per shot
    voice      dialogue lines -> speech audio
    score      scenes -> music cues
    assemble   everything -> title card, scenes, credits, subtitles, final MP4
"""

__version__ = "0.1.0"

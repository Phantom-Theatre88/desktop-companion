# Step 0.2: directed single steps on AKARI's own body

The approved original room GLB and the existing AKARI human VRM are
unchanged. Private assets are not redistributed here. In the original-room
run, send Japanese intent to the existing Brain using the :体 input.
For example, “前に一歩進んで。” and “後ろに一歩下がって。” express an
end goal through the existing Ghost/NERVA handoff. No self-directed
learning or prerecorded walk is claimed by this check.

## Borrowed learned result and its limits

The small JSON reference is measured contact timing from
[the pinned Humanoid-v5 SAC policy](https://huggingface.co/tdoublee2002/sac-Humanoid-v5/tree/7f1f8b1fec2ed2ec6f83b7babe55de4da5c4d273).
Six independent local teacher runs stayed upright through 6.75 s. Filtering
alternating ground contacts after startup produced 36 intervals, with a
median interval of 0.15 s. NERVA borrows that interval only as a minimum time
to verify the AKARI support foot during transfer. It does not borrow the
teacher's body, weights, poses, stride, speed, path, or a claim that the
teacher's fast gait is naturally human. Every phase remains conditional on
measured geometry and contact on AKARI.

Before issuing a step, the low foot sweep and torso sweep are checked
separately. At a floorboard seam, if the centre probe misses, both flanking
probes must see a height-consistent, nearby floor. A missing side or
different floor height still blocks the step. Only measured release,
retained support, landing and movement can produce an achieved receipt.
Floor contact is a geometrical observation, not measured pressure or force.

## Evidence in the restored AKARI room

The actual local Gemma 2 interpreted two Japanese instructions. The same
human VRM performed one supported step in each direction: forward foot
13.06 cm / hips 6.59 cm / supporting foot drift 0.01 cm; backward foot
13.06 cm / hips 6.59 cm / no measurable support drift. Both measured
results were returned to the same Ghost. This verifies these two supported
instructions, not arbitrary gestures, sustained gait, or human likeness.

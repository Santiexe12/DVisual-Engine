# SPDX-License-Identifier: GPL-3.0-or-later
"""Pure cue selection; demonstrations never change capture acceptance or state."""
def issue_cue(issues):
    keys = set(issues)
    if keys & {"hands", "multiple_faces", "multiple"}:
        return "setup.clear"
    if keys & {"light", "blur"}:
        return "setup.light"
    if keys & {"outside", "small", "no_face", "face_missing"}:
        return "setup.frame"
    return None


def face_cue(slot, tab=0, camera=False, count=None, photo_pending=False, hands=False,
             paint_region=None, paint_state=None, adjust=False, rejection=None,
             recording_seconds=None):
    if tab == 2:
        if recording_seconds is not None and recording_seconds >= 2:
            return "motion.fingers"
        return "motion.neutral"
    if tab != 0:
        return "paint.save"
    if paint_region:
        if paint_state in {"lost", "align", "gap", "blocked", "anchors"}:
            return "paint.recover"
        if paint_state == "limit":
            return "paint.edge"
        if paint_state == "adjusted":
            return "paint.save"
        if paint_state == "saved" and adjust:
            return "paint.adjust"
        if paint_region == "forehead":
            return "paint.forehead"
        if adjust:
            return "paint.adjust"
    if rejection:
        return rejection
    if camera and count == 0:
        return "setup.frame"
    if camera and (count is not None and count > 1 or photo_pending and hands):
        return "setup.clear"
    return "face." + slot


def motion_cue(state, reference=None, elapsed=0, body=None, hands=None):
    if reference:
        return "face." + reference
    if state in ("RECORDING", "PAUSED"):
        return "motion.neutral" if elapsed < 2 else "motion.fingers"
    if state == "LIVE":
        if body is not None and not body:
            return "motion.body"
        if hands == 0:
            return "motion.sides"
        return "motion.neutral"
    return "motion.body"

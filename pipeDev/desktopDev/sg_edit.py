"""
Publish an edit: pipingHot's Edit tab, without the window (plain Python 3,
no Qt, no Maya), so the student app can share it.

The editor exports an EDL (CMX 3600) and saves the edit project. Publishing
(spec "The edit", user: "sounds good"; DECIDED 2026-12-02: EDLs are the
desktop tool's job):
  1. copies both to H, versioned, into the editing software's cuts folder:
     <film>\\premiere\\cuts\\<login>\\<FILM>_<login>_edit_v###.edl (+ .prproj)
     (or davinciResolve\\, by the project file). Add only, never replaces;
  2. records the picture cut on ShotGrid: one Cut, on the Sequence the
     editor picks (user 2026-12-07: they must pick; a Cut links to one
     Sequence, and an edit can hold shots from others), with a CutItem per
     shot in edit order, which is where Publish and
     renderSub read each shot's edit range (the newest Cut holding it,
     publishTool_camera.shot_edit_range). The shots' own cut in/out/duration
     fields follow (what ShotGrid's own importer does);
  3. links each CutItem to its shot's most finished movie (sg_movies.pick,
     the rule the movie pull uses), so RV plays the Cut (user 2026-12-09:
     it didn't; nothing was linked). Relink (link_movies) brings an
     existing Cut up to the newest movies without publishing again.
Frames: source in/out as the EDL gives them (the shot movies start at 0,
like the shots' existing cut fields); edit in/out count from 1 at the
start of the edit. Clips that aren't shots (music, titles, slates) are
listed and left out.
"""

import os
import re
import shutil
import stat

import sg_movies

EDITORS = {".prproj": "premiere", ".drp": "davinciResolve"}
DEFAULT_EDITOR = "premiere"
EDIT_CODE = "edit"
_TC = r"(\d{1,2}[:;.]\d{2}[:;.]\d{2}[:;.]\d{2})"
_EVENT = re.compile(r"^\s*(\d+)\s+(\S+)\s+(\S+)\s+(C|D|W\d+|K\s*B?|K\s*O?)\s*(\d+)?\s+"
                    + r"\s+".join([_TC] * 4) + r"\s*$", re.IGNORECASE)
_CLIP = re.compile(r"^\*\s*(?:FROM CLIP NAME|SOURCE FILE|CLIP NAME)\s*:\s*(.+?)\s*$",
                   re.IGNORECASE)


def tc_frames(tc, fps):
    """Frames from 'hh:mm:ss:ff' (';' drop-frame read the same: the pipe is 24/25 fps)."""
    h, m, s, f = (int(p) for p in re.split(r"[:;.]", tc))
    return ((h * 60 + m) * 60 + s) * int(round(fps)) + f


def frames_tc(frames, fps):
    rate = int(round(fps))
    f, s = frames % rate, frames // rate
    return "%02d:%02d:%02d:%02d" % (s // 3600, (s // 60) % 60, s % 60, f)


def parse_edl(text, fps):
    """{"title", "events": [{"event", "reel", "track", "clip", "src_in",
    "src_out", "rec_in", "rec_out"}]}: picture events only (track V...),
    frames as the EDL counts them, out frames exclusive (as in an EDL).
    A dissolve's outgoing half (no length) is left out."""
    title, events, last = "", [], None
    for line in text.splitlines():
        if line.upper().startswith("TITLE:"):
            title = line.split(":", 1)[1].strip()
            continue
        m = _EVENT.match(line)
        if m:
            event, reel, track = m.group(1), m.group(2), m.group(3).upper()
            src_in, src_out, rec_in, rec_out = (tc_frames(m.group(i), fps) for i in (6, 7, 8, 9))
            last = None
            if track.startswith("V") and rec_out > rec_in:
                last = {"event": int(event), "reel": reel, "track": track, "clip": "",
                        "src_in": src_in, "src_out": src_out, "rec_in": rec_in,
                        "rec_out": rec_out}
                events.append(last)
            continue
        m = _CLIP.match(line)
        if m and last is not None and not last["clip"]:
            last["clip"] = m.group(1)
    return {"title": title, "events": events}


def match_shots(events, shot_codes):
    """(matched [(event, shot code)], unmatched [event]): a clip is a shot
    when its clip name (else reel) holds the shot's code, longest code
    first, so SEQ010_0100 isn't read as SEQ010_010."""
    codes = sorted(shot_codes, key=len, reverse=True)
    patterns = [(c, re.compile(r"(?<![A-Za-z0-9])%s(?![0-9])" % re.escape(c), re.IGNORECASE))
                for c in codes]
    matched, unmatched = [], []
    for event in events:
        names = [event.get("clip") or "", event.get("reel") or ""]
        code = next((c for c, p in patterns for n in names if p.search(n)), None)
        if code:
            matched.append((event, code))
        else:
            unmatched.append(event)
    return matched, unmatched


def plan_cuts(matched, shots, fps, sequence):
    """[{"sequence": sequence, "items": [...]}]: the whole edit as one Cut on
    the Sequence picked ({type, id, code}), every shot in edit order, from
    whichever sequence. shots: {code: {id, code, sg_sequence}}."""
    if not matched:
        return []
    start = min(e["rec_in"] for e, _ in matched)
    items = []
    for order, (event, code) in enumerate(sorted(matched, key=lambda m: m[0]["rec_in"]), 1):
        shot = shots[code]
        items.append({"shot": shot, "code": shot["code"], "cut_order": order,
                      "cut_item_in": event["src_in"], "cut_item_out": event["src_out"] - 1,
                      "cut_item_duration": event["src_out"] - event["src_in"],
                      "edit_in": event["rec_in"] - start + 1, "edit_out": event["rec_out"] - start,
                      "timecode_cut_item_in_text": frames_tc(event["src_in"], fps),
                      "timecode_cut_item_out_text": frames_tc(event["src_out"], fps),
                      "timecode_edit_in_text": frames_tc(event["rec_in"], fps),
                      "timecode_edit_out_text": frames_tc(event["rec_out"], fps),
                      "clip": event.get("clip") or event.get("reel")})
    return [{"sequence": sequence, "items": items}]


def shot_sequences(matched, shots):
    """The sequences the edit's shots belong to, in edit order, once each."""
    names = []
    for event, code in sorted(matched, key=lambda m: m[0]["rec_in"]):
        name = (shots[code].get("sg_sequence") or {}).get("name") or "?"
        if name not in names:
            names.append(name)
    return names


def repeated_shots(cuts):
    """Shot codes used more than once in the edit (each use is a CutItem;
    the shot's own cut fields take its first)."""
    seen, repeats = set(), []
    for cut in cuts:
        for item in cut["items"]:
            if item["code"] in seen and item["code"] not in repeats:
                repeats.append(item["code"])
            seen.add(item["code"])
    return repeats


# ---------------------------------------------------------------------------
# Files on H
# ---------------------------------------------------------------------------

def editor_for(project_file):
    """The software folder an edit goes in: by its project file, else Premiere."""
    if project_file:
        return EDITORS.get(os.path.splitext(project_file)[1].lower(), DEFAULT_EDITOR)
    return DEFAULT_EDITOR


def cuts_folder(h_root, film, editor, login):
    return os.path.join(h_root, film, editor, "cuts", login)


def next_version(folder, film, login):
    pattern = re.compile(r"^%s_%s_%s_v(\d{3,})\." % (re.escape(film), re.escape(login),
                                                     EDIT_CODE), re.IGNORECASE)
    used = [int(m.group(1)) for m in (pattern.match(n) for n in
                                      (os.listdir(folder) if os.path.isdir(folder) else [])) if m]
    return max(used) + 1 if used else 1


def publish_names(h_root, film, login, edl_path, project_file=None):
    """{"folder", "version", "base", "edl", "project"}: where the files go."""
    editor = editor_for(project_file)
    folder = cuts_folder(h_root, film, editor, login)
    version = next_version(folder, film, login)
    base = "%s_%s_%s_v%03d" % (film, login, EDIT_CODE, version)
    names = {"folder": folder, "version": version, "base": base, "editor": editor,
             "edl": os.path.join(folder, base + ".edl"), "project": None}
    if project_file:
        names["project"] = os.path.join(folder, base + os.path.splitext(project_file)[1].lower())
    return names


def _lock(path):
    # "Locked" = read-only, as the pipe's publishes (publishTool_api._lock).
    try:
        os.chmod(path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
    except OSError:
        pass


def copy_to_h(names, edl_path, project_file=None, log=print):
    """Copy the EDL (and project file) to H. Never replaces a file."""
    os.makedirs(names["folder"], exist_ok=True)
    pairs = [(edl_path, names["edl"])] + ([(project_file, names["project"])]
                                          if project_file else [])
    for _, dst in pairs:
        if os.path.exists(dst):
            raise RuntimeError("%s is already on H: nothing was copied." % dst)
    for src, dst in pairs:
        shutil.copy2(src, dst)
        _lock(dst)
        log("Copied to H: %s" % dst)


# ---------------------------------------------------------------------------
# ShotGrid
# ---------------------------------------------------------------------------

def project_sequences(sg, project_id):
    """The film's Sequences, by code."""
    seqs = sg.find("Sequence", [["project", "is", {"type": "Project", "id": project_id}]],
                   ["code"])
    return sorted(seqs, key=lambda q: q.get("code") or "")


def project_shots(sg, project_id):
    """{code: Shot} for the project."""
    shots = sg.find("Shot", [["project", "is", {"type": "Project", "id": project_id}]],
                    ["code", "sg_sequence"])
    return dict((s["code"], s) for s in shots)


def record_cuts(sg, project_id, cuts, names, fps, title="", login="", update_shots=True,
                log=print):
    """Each Cut (one: the Sequence picked) with its CutItems; the EDL attached.
    Returns the Cuts made."""
    project = {"type": "Project", "id": project_id}
    made = []
    for cut in cuts:
        seq = cut["sequence"]
        seq_code = seq.get("code") or seq.get("name") or "seq"
        items = cut["items"]
        code = names["base"] if len(cuts) == 1 else "%s_%s" % (names["base"], seq_code)
        data = {"project": project, "code": code, "fps": float(fps),
                "revision_number": names["version"],
                "duration": items[-1]["edit_out"] - items[0]["edit_in"] + 1,
                "timecode_start_text": items[0]["timecode_edit_in_text"],
                "timecode_end_text": items[-1]["timecode_edit_out_text"],
                "description": "%s from %s (%s), files on H: %s" % (
                    title or "Edit", login, os.path.basename(names["edl"]), names["folder"])}
        if seq.get("id"):
            data["entity"] = {"type": "Sequence", "id": seq["id"]}
        new = sg.create("Cut", data)
        batch = []
        for item in items:
            fields = dict((k, item[k]) for k in (
                "code", "cut_order", "cut_item_in", "cut_item_out", "cut_item_duration",
                "edit_in", "edit_out", "timecode_cut_item_in_text", "timecode_cut_item_out_text",
                "timecode_edit_in_text", "timecode_edit_out_text"))
            fields.update(project=project, cut={"type": "Cut", "id": new["id"]},
                          shot={"type": "Shot", "id": item["shot"]["id"]})
            batch.append({"request_type": "create", "entity_type": "CutItem", "data": fields})
        sg.batch(batch)
        try:
            link_movies(sg, project_id, [new], log=log)
        except Exception as e:      # noqa: BLE001 (Relink on the Edit tab tries again)
            log("  (the shots' movies weren't linked for RV: %s; use Relink movies)" % e)
        try:
            sg.upload("Cut", new["id"], names["edl"], field_name="attachments")
        except Exception as e:      # the Cut is what matters; the EDL is on H anyway
            log("  (the EDL wasn't attached to the Cut: %s)" % e)
        log("ShotGrid Cut %s: %d shot(s) in %s" % (code, len(items), seq_code))
        made.append(new)
    if update_shots:
        first = {}
        for cut in cuts:
            for item in cut["items"]:
                first.setdefault(item["shot"]["id"], item)
        sg.batch([{"request_type": "update", "entity_type": "Shot", "entity_id": sid,
                   "data": {"sg_cut_in": i["cut_item_in"], "sg_cut_out": i["cut_item_out"],
                            "sg_cut_duration": i["cut_item_duration"],
                            "sg_cut_order": i["cut_order"]}}
                  for sid, i in sorted(first.items())])
        log("Updated %d shot(s)' cut in/out." % len(first))
    return made


def link_movies(sg, project_id, cuts, log=print):
    """Link each CutItem of these Cuts to its shot's most finished movie
    (sg_movies.pick), so RV plays the Cut. Items already on that Version
    are left alone; a shot with no movie stays a gap. A linked Version's
    local paths (frames / movie, written by publishes before 2026-12-09)
    are cleared: RV tries them before ShotGrid's movie, and they only
    exist on one machine. Returns {"linked": [shot], "current": [shot],
    "no_movie": [shot], "cleared": [version code]}."""
    items = sg.find("CutItem", [["cut", "in", [{"type": "Cut", "id": c["id"]} for c in cuts]]],
                    ["code", "shot", "version", "cut_order"],
                    order=[{"field_name": "cut_order", "direction": "asc"}])
    shot_ids = sorted(set(i["shot"]["id"] for i in items if i.get("shot")))
    by_shot = {}
    if shot_ids:
        for v in sg.find("Version", [["project", "is", {"type": "Project", "id": project_id}],
                                     ["entity", "in", [{"type": "Shot", "id": sid}
                                                       for sid in shot_ids]]],
                         ["code", "entity", "sg_task", "sg_uploaded_movie", "created_at",
                          "sg_path_to_frames", "sg_path_to_movie"]):
            by_shot.setdefault(v["entity"]["id"], []).append(v)
    result, updates = {"linked": [], "current": [], "no_movie": [], "cleared": []}, []
    for item in items:
        shot = (item.get("shot") or {}).get("name") or item["code"]
        version = sg_movies.pick(by_shot.get((item.get("shot") or {}).get("id"), []))
        if not version:
            result["no_movie"].append(shot)
            continue
        if ((version.get("sg_path_to_frames") or version.get("sg_path_to_movie"))
                and version["code"] not in result["cleared"]):
            result["cleared"].append(version["code"])
            updates.append({"request_type": "update", "entity_type": "Version",
                            "entity_id": version["id"],
                            "data": {"sg_path_to_frames": None, "sg_path_to_movie": None}})
        if (item.get("version") or {}).get("id") == version["id"]:
            result["current"].append(shot)
        else:
            result["linked"].append("%s: %s" % (shot, version["code"]))
            updates.append({"request_type": "update", "entity_type": "CutItem",
                            "entity_id": item["id"],
                            "data": {"version": {"type": "Version", "id": version["id"]}}})
    if updates:
        sg.batch(updates)
    log("Movies for RV: %d linked, %d already current, %d shot(s) with no movie yet%s" % (
        len(result["linked"]), len(result["current"]), len(result["no_movie"]),
        (" (%s)" % ", ".join(result["no_movie"])) if result["no_movie"] else ""))
    for line in result["linked"]:
        log("  " + line)
    if result["cleared"]:
        log("Cleared old local paths from %d movie(s), so RV streams them from ShotGrid."
            % len(result["cleared"]))
    if result["linked"] or result["current"]:
        log("To play the cut in RV, set RV's ShotGrid media to Streaming.")
    return result


def newest_edit(sg, project_id):
    """The Cuts of the newest edit published to this project (one, or one
    per sequence for an edit published before 2026-12-07), or []."""
    cuts = sg.find("Cut", [["project", "is", {"type": "Project", "id": project_id}],
                           ["code", "contains", "_%s_v" % EDIT_CODE]],
                   ["code", "revision_number", "created_at"],
                   order=[{"field_name": "created_at", "direction": "desc"}])
    if not cuts:
        return []
    def edit_of(cut):       # NWF_SHF_e131988_edit_v001_SEQ010 -> NWF_SHF_e131988_edit_v001
        return re.sub(r"(_v\d+).*$", r"\1", cut["code"])
    return [c for c in cuts if edit_of(c) == edit_of(cuts[0])]


def publish_edit(sg, project_id, h_root, film, login, edl_path, cuts, fps, project_file=None,
                 title="", update_shots=True, log=print):
    """Copy to H, then record on ShotGrid (H first, like the pipe's
    publishes: a ShotGrid failure leaves the files on H and is reported)."""
    names = publish_names(h_root, film, login, edl_path, project_file)
    copy_to_h(names, edl_path, project_file, log=log)
    record_cuts(sg, project_id, cuts, names, fps, title=title, login=login,
                update_shots=update_shots, log=log)
    return names

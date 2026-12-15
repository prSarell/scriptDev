"""
Scout's worker: publishes one render from outside the artist's Maya, in its
own mayapy (renderSub's publish needs Maya's settings: the H drive location,
the artist's login, ShotGrid). The Scout window starts it with a request
file and reads the result file when it's done (scout_api.start_worker).

    mayapy scout_worker.py <request.json>

request: {"action": "publish", "folder", "notes", "movie_only", "result"}
result:  {"ok", "message", "dest", "sg_version_id", "sg_error", "warnings"}
"""

import os
import sys
import json
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def publish(request):
    import scout_api as api
    rs = api.rs
    result = rs.publish({}, request["folder"], request.get("notes", ""),
                        running=api.queued_folders(), movie_only=request.get("movie_only"))
    info = rs.read_info(request["folder"]) or {}
    if result.get("movie_only"):
        lines = ["%s: the movie went to ShotGrid (a test render: nothing on the H drive)."
                 % info.get("version", "")]
        if result.get("frames_deleted"):
            lines.append("Its %d frame file(s) were deleted from scratch; the movie stays."
                         % result["frames_deleted"])
    else:
        lines = ["%s published: %s" % (info.get("version", ""), result["dest"])]
    if result.get("partial"):
        lines.append("(the frames that finished: %s)" % info.get("status"))
    if result.get("sg_error"):
        lines.append("ShotGrid upload failed: %s\n%s; Publish again to retry the upload."
                     % (result["sg_error"], "The frames are still on scratch"
                        if result.get("movie_only") else "The frames are on the H drive"))
    lines += result.get("warnings") or []
    return {"ok": not result.get("sg_error"), "message": "\n".join(lines), "dest": result["dest"],
            "movie_only": bool(result.get("movie_only")),
            "sg_version_id": (result.get("sg_version") or {}).get("id"),
            "sg_error": result.get("sg_error"), "warnings": result.get("warnings") or []}


def delete_sent(request):
    """Take a stopped render upload's frames off H (Kill > Delete). Only
    for a render that isn't published, and only its own version folder."""
    import scout_api as api
    rs = api.rs
    folder, dest = request["folder"], request.get("dest") or ""
    info = rs.read_info(folder) or {}
    if info.get("published"):
        return {"ok": False, "message": "%s is published: nothing was taken off the H drive."
                                        % info.get("version", "")}
    if os.path.basename(os.path.normpath(dest)) != os.path.basename(os.path.normpath(folder)):
        return {"ok": False, "message": "That upload's H folder (%s) isn't its version's, so "
                                        "nothing was taken off the H drive." % dest}
    gone = rs.hfs.take_back_folder(dest)
    progress = request.get("progress")
    live = api._read_json(progress) if progress else None
    if live:
        live.update(status=rs.hfs.KILLED, kept=False)
        api._write_json(progress, live)
    return {"ok": True, "message": "%s: %s" % (info.get("version", ""), "the frames it had sent "
            "were taken off the H drive." if gone else "nothing of it was on the H drive.")}


def main(path):
    with open(path) as f:
        request = json.load(f)
    try:
        import maya.standalone
        maya.standalone.initialize()
        import publishTool_handoff
        publishTool_handoff.mark_worker()       # may wait on ShotGrid (thumbnail border)
        if request.get("action") == "publish":
            out = publish(request)
        elif request.get("action") == "delete_sent":
            out = delete_sent(request)
        else:
            raise ValueError("unknown action %r" % request.get("action"))
    except Exception as e:
        import renderSub_api as rs
        known = isinstance(e, rs.PublishError)
        out = {"ok": False, "message": str(e) if known else traceback.format_exc()}
    with open(request["result"] + ".tmp", "w") as f:
        json.dump(out, f, indent=2)
    os.replace(request["result"] + ".tmp", request["result"])
    try:
        os.remove(path)
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

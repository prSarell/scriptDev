"""A pretend Google Drive for the pipe's tests: folders and files in a
dict, the same calls as gdrive.Drive that hfs.CloudH uses, and switches to
make things go wrong (a bad checksum, a failed upload, a twin file)."""
import hashlib
import os

import hfs


class FakeDriveStore(object):
    def __init__(self, root_id="ROOT"):
        self.items = {root_id: {"id": root_id, "name": "H", "mimeType": hfs.FOLDER,
                                "parents": []}}
        self.data = {}
        self.next = 1
        self.root_id = root_id
        self.bad_checksum = set()     # names whose upload comes back with a wrong md5
        self.fail_upload = set()      # names whose upload fails
        self.twin = set()             # names someone else uploads at the same moment
        self.calls = []

    def _new(self, **item):
        self.next += 1
        item["id"] = "id%d" % self.next
        # Each new item a second later than the last, like real uploads.
        item.setdefault("createdTime", "2026-12-03T10:%02d:%02d.000Z"
                        % divmod(self.next % 3600, 60))
        self.items[item["id"]] = item
        return item

    def children(self, folder_id):
        self.calls.append(("children", folder_id))
        return [dict(i) for i in self.items.values() if folder_id in i.get("parents", [])]

    def search(self, q, fields=None):
        """The two searches hfs.CloudH.tree makes: every folder, or every
        file with one name."""
        self.calls.append(("search", q))
        if q.startswith("mimeType = '%s'" % hfs.FOLDER):
            return [dict(i) for i in self.items.values()
                    if i["mimeType"] == hfs.FOLDER and i["id"] != self.root_id]
        if q.startswith("name = '"):
            name = q[len("name = '"):].split("'")[0]
            return [dict(i) for i in self.items.values()
                    if i["name"] == name and i["mimeType"] != hfs.FOLDER]
        raise ValueError("fake Drive can't search: %s" % q)

    def make_folder(self, parent_id, name):
        self.calls.append(("make_folder", name))
        return dict(self._new(name=name, mimeType=hfs.FOLDER, parents=[parent_id]))

    def upload(self, local, parent_id, name):
        self.calls.append(("upload", name))
        if name in self.fail_upload:
            raise RuntimeError("network gone")
        with open(local, "rb") as f:
            data = f.read()
        md5 = hashlib.md5(data).hexdigest()
        item = self._new(name=name, mimeType="application/octet-stream", parents=[parent_id],
                         md5Checksum="0" * 32 if name in self.bad_checksum else md5,
                         size=str(len(data)))
        self.data[item["id"]] = data
        if name in self.twin:
            twin = self._new(name=name, mimeType="application/octet-stream",
                             parents=[parent_id], md5Checksum=md5, size=str(len(data)))
            self.data[twin["id"]] = data
        return dict(item)

    def read(self, file_id):
        return self.data[file_id]

    def download(self, file_id, local):
        with open(local, "wb") as f:
            f.write(self.data[file_id])
        return local

    def delete(self, file_id):
        self.calls.append(("delete", self.items[file_id]["name"]))
        self.items.pop(file_id)
        self.data.pop(file_id, None)

    def lock(self, file_id):
        self.items[file_id]["locked"] = True

    # -- for tests --
    def put(self, path_names, data=b""):
        """Make folders and a file: put(['NWF_SHF', 'pipeline.json'], b'{}')."""
        parent = self.root_id
        for name in path_names[:-1]:
            found = [i for i in self.items.values() if parent in i.get("parents", [])
                     and i["name"] == name and i["mimeType"] == hfs.FOLDER]
            parent = found[0]["id"] if found else self._new(
                name=name, mimeType=hfs.FOLDER, parents=[parent])["id"]
        item = self._new(name=path_names[-1], mimeType="application/octet-stream",
                         parents=[parent], md5Checksum=hashlib.md5(data).hexdigest())
        self.data[item["id"]] = data
        return item

    def names(self):
        """Every file as a path under the root, for checks."""
        def path(item):
            bits = [item["name"]]
            while item.get("parents") and item["parents"][0] != self.root_id:
                item = self.items[item["parents"][0]]
                bits.insert(0, item["name"])
            return os.sep.join(bits)
        return sorted(path(i) for i in self.items.values()
                      if i["mimeType"] != hfs.FOLDER and i["id"] != self.root_id)
